from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

from django.conf import settings
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import connections
from django.test import (
    Client,
    TestCase,
    TransactionTestCase,
    override_settings,
    skipUnlessDBFeature,
)
from django.urls import reverse
from django.utils import timezone

from .models import (
    Assignment,
    Attendance,
    Audit,
    Checkpoint,
    Evaluation,
    Event,
    Membership,
    MentorNote,
    Participant,
    Team,
)
from .services import check_in, import_roster, issue_badge


def fixture(obj):
    obj.event = Event.objects.create(name="Shasthra", slug=settings.EVENT_SLUG)
    obj.other = Event.objects.create(name="Another", slug="another")
    now = timezone.now()
    obj.gate = Checkpoint.objects.create(
        event=obj.event, opens=now - timedelta(days=1), closes=now + timedelta(days=1)
    )
    for role in Membership.Role.values:
        membership = Membership.objects.create(
            event=obj.event, role=role, user=User.objects.create_user(role)
        )
        setattr(obj, role, membership)
    obj.team = Team.objects.create(event=obj.event, name="Team A", track="Open", project="Test")
    obj.person = Participant.objects.create(
        name="Example", event=obj.event, team=obj.team, registration="A1"
    )
    obj.outsider = Participant.objects.create(event=obj.other, registration="B1", name="Hidden")
    obj.a = Assignment.objects.create(staff=obj.judge, team=obj.team)
    obj.b = Assignment.objects.create(staff=obj.mentor, team=obj.team)


@override_settings(DEMO=False)
class Workflows(TestCase):
    @classmethod
    def setUpTestData(cls):
        fixture(cls)

    def test_authentication_and_csrf(self):
        self.assertRedirects(self.client.get("/"), "/login/?next=/")
        self.admin.user.set_password("a full length test passphrase")
        self.admin.user.save()
        self.assertRedirects(
            self.client.post(
                "/login/staff/", {"username": "admin", "password": "a full length test passphrase"}
            ),
            "/",
        )
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.coordinator.user)
        self.assertEqual(strict.post(reverse("scan"), {"token": "dummy"}).status_code, 403)
        self.assertEqual(self.client.post("/demo/admin/").status_code, 404)
        self.assertEqual(self.client.get("/logout/").status_code, 405)

    def test_role_matrix(self):
        paths = {
            "dashboard": set(Membership.Role.values),
            "people": {"admin", "coordinator"},
            "attendance": {"admin", "coordinator"},
            "teams": {"admin", "mentor", "judge"},
            "scanner": {"coordinator"},
            "rankings": {"admin"},
            "audit": {"admin"},
            "upload": {"admin"},
            "add_person": {"admin"},
            "add_team": {"admin"},
        }
        for role in Membership.Role.values:
            self.client.force_login(getattr(self, role).user)
            for name, allowed in paths.items():
                with self.subTest(role=role, page=name):
                    self.assertEqual(
                        self.client.get(reverse(name)).status_code, 200 if role in allowed else 403
                    )
        self.client.force_login(User.objects.create_user("no_role"))
        self.assertEqual(self.client.get("/").status_code, 403)

    def test_search_suggestions(self):
        params = {"suggest": "1", "q": "Team A"}
        url = reverse("people")
        for role in [self.admin, self.coordinator]:
            self.client.force_login(role.user)
            self.assertEqual(
                self.client.get(url, params).json()["matches"],
                [{"name": "Example", "id": "A1", "team": "Team A", "present": False}],
            )
            for query in ["", "Hidden"]:
                response = self.client.get(url, {"suggest": "1", "q": query})
                self.assertEqual(response.json()["matches"], [])
        for role in [self.judge, self.mentor]:
            self.client.force_login(role.user)
            self.assertEqual(self.client.get(url, params).status_code, 403)

    def test_overview_hourly_data(self):
        self.client.force_login(self.admin.user)
        Attendance.objects.create(
            method="qr", participant=self.person, checkpoint=self.gate, operator=self.coordinator
        )
        overview = self.client.get(reverse("dashboard"))
        series = overview.context["chart"]
        self.assertEqual(len(series), 24)
        self.assertEqual(sum(item["count"] for item in series), 1)
        self.assertContains(overview, 'data-visit="qr"')
        self.assertContains(overview, 'data-hours="24"')

    def test_scope(self):
        self.client.force_login(self.judge.user)
        for event in (self.event, self.other):
            t = Team.objects.create(event=event, name="Not assigned", track="Other")
            path = reverse("team", args=[t.id])
            self.assertEqual(self.client.get(path).status_code, 404)
            self.assertEqual(self.client.post(path, {}).status_code, 404)
        self.client.force_login(self.admin.user)
        self.assertNotContains(self.client.get("/participants/"), "Hidden")
        self.assertEqual(
            self.client.post(reverse("badge", args=[self.outsider.id])).status_code, 404
        )
        self.client.force_login(self.coordinator.user)
        self.assertEqual(
            self.client.post(reverse("manual", args=[self.outsider.id])).status_code, 404
        )
        self.assertEqual(self.client.get("/download/results/").status_code, 403)

    def test_admin_creates_and_assigns_team(self):
        self.client.force_login(self.admin.user)
        self.client.post(reverse("add_team"), {"name": "Team B", "track": "Test", "project": "X"})
        team = Team.objects.get(name="Team B")
        self.client.post(reverse("team", args=[team.pk]), {"staff": self.mentor.pk})
        self.assertTrue(team.assignments.filter(staff=self.mentor).exists())
        data = {"name": "New user", "registration": "abc", "team": team.pk}
        self.client.post(reverse("add_person"), data)
        self.assertTrue(team.members.filter(registration="ABC").exists())
        self.assertContains(self.client.post(reverse("add_person"), data), "already exists")

    def test_reissued_badge_and_duplicates(self):
        self.client.force_login(self.admin.user)
        badge = self.client.post(reverse("badge", args=[self.person.pk]))
        self.assertContains(badge, "data:image/png;base64,iVBOR")
        self.assertContains(badge, "Download QR")
        old = issue_badge(self.admin, self.person.id)
        token = issue_badge(self.admin, self.person.id)
        self.assertNotEqual(token, old)
        self.person.refresh_from_db()
        self.assertNotEqual(self.person.badge_digest, token)
        self.client.force_login(self.coordinator.user)
        for bad in [old, "", "xx"]:
            self.assertEqual(self.client.post(reverse("scan"), {"token": bad}).status_code, 400)
        for status in [201, 200]:
            r = self.client.post(reverse("scan"), {"token": token})
            self.assertEqual(r.status_code, status)
            self.assertEqual(r.json()["new"], status == 201)
        self.client.post(reverse("manual", args=[self.person.pk]), {"reason": "camera failed"})
        self.assertEqual(Attendance.objects.count(), 1)
        self.assertEqual(Audit.objects.filter(action__startswith="Checked").count(), 1)
        self.assertEqual(Attendance.objects.get().method, "qr")
        self.assertFalse(Audit.objects.filter(subject__contains=token).exists())

    def test_post_only_and_role_on_scanner(self):
        self.client.force_login(self.coordinator.user)
        self.assertEqual(self.client.get(reverse("scan")).status_code, 405)
        self.client.force_login(self.judge.user)
        self.assertEqual(self.client.post(reverse("scan"), {"token": "x"}).status_code, 403)
        self.assertEqual(Attendance.objects.count(), 0)

    def test_reconcile_and_window(self):
        token = issue_badge(self.admin, self.person.pk)
        self.gate.closes = timezone.now() - timedelta(minutes=5)
        self.gate.save()
        for kwargs in [
            {"token": token},
            {"person_id": self.person.pk, "reason": ""},
            {"person_id": self.person.pk, "reason": "Outage", "arrived_at": timezone.now()},
        ]:
            with self.assertRaises(ValidationError):
                check_in(self.coordinator, self.gate, **kwargs)
        actual = timezone.now() - timedelta(hours=1)
        item, new = check_in(
            self.coordinator,
            self.gate,
            person_id=self.person.pk,
            reason="Outage",
            arrived_at=actual,
        )
        self.assertTrue(new)
        self.assertEqual(item.arrived_at, actual)
        self.assertGreater(item.recorded_at, actual)

    def test_score_draft_and_final(self):
        self.client.force_login(self.judge.user)
        url = reverse("team", args=[self.team.id])
        data = dict(innovation=8, execution=7, impact=11, version=0, mode="draft")
        self.client.post(url, data)
        self.assertFalse(Evaluation.objects.exists())
        data["impact"] = 10
        self.assertRedirects(self.client.post(url, data), url)
        self.assertContains(self.client.post(url, data), "another tab")
        self.client.force_login(self.admin.user)
        self.assertNotContains(self.client.get("/results/"), "Team A")
        self.client.force_login(self.judge.user)
        data.update(version=1, mode="submit")
        self.assertRedirects(self.client.post(url, data), url)
        data.update(innovation=0, version=2)
        self.client.post(url, data)
        self.assertEqual(Evaluation.objects.get().total, 25)
        self.client.force_login(self.admin.user)
        self.assertContains(self.client.get("/results/"), "25.00")

    def test_mentor_note_is_scoped(self):
        url = reverse("team", args=[self.team.pk])
        self.client.force_login(self.mentor.user)
        self.assertRedirects(self.client.post(url, {"body": "Testing note"}), url)
        self.assertEqual(MentorNote.objects.get().assignment, self.b)
        self.client.force_login(self.judge.user)
        self.assertContains(self.client.get(url), "Testing note")

    def test_import_rollback_and_export(self):
        def sheet(lines):
            return SimpleUploadedFile("data.csv", ("registration,name,team\n" + lines).encode())

        for lines in ["R2,Sam,\nA1,Duplicate,", "R2,Sam,Unknown"]:
            with self.assertRaises(ValidationError):
                import_roster(self.admin, sheet(lines))
        self.assertFalse(Participant.objects.filter(registration="R2").exists())
        self.assertEqual(import_roster(self.admin, sheet("R2,=Formula,Team A")), 1)
        self.client.force_login(self.admin.user)
        out = self.client.get("/download/attendance/").content.decode()
        self.assertIn("'=Formula", out)
        self.assertNotIn("Hidden", out)


@override_settings(DEMO=True, DEBUG=True)
class LocalDemo(TestCase):
    def test_seed_and_paginate(self):
        for _ in range(2):
            call_command("seed_demo", verbosity=0)
        self.assertEqual(Participant.objects.count(), 1500)
        self.assertEqual(Team.objects.count(), 300)
        with self.assertLogs("django.request", level="WARNING"):
            self.assertEqual(
                self.client.post("/demo/admin/", REMOTE_ADDR="192.0.2.1").status_code, 404
            )
        self.assertEqual(self.client.post("/demo/admin/").status_code, 404)
        self.client.force_login(User.objects.get(username="demo_admin"))
        overview = self.client.get(reverse("dashboard"))
        methods = [item.method for item in overview.context["recent"]]
        self.assertEqual(methods.count("manual"), 6)
        self.assertEqual(methods.count("qr"), 6)
        page = self.client.get("/participants/?page=100")
        self.assertEqual(len(page.context["rows"]), 15)
        self.assertContains(page, "SH-1500")
        self.assertEqual(len(self.client.get("/download/attendance/").content.splitlines()), 1501)
        with override_settings(DEMO=False), self.assertLogs("django.request", level="WARNING"):
            self.assertEqual(self.client.get("/").status_code, 403)


class Races(TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_eight_simultaneous_scans(self):
        fixture(self)
        token = issue_badge(self.admin, self.person.pk)
        sync = Barrier(8, timeout=20)

        def scan(_):
            try:
                actor = Membership.objects.select_related("event").get(pk=self.coordinator.pk)
                gate = Checkpoint.objects.select_related("event").get(pk=self.gate.pk)
                sync.wait()
                return check_in(actor, gate, token=token)[1]
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(sum(pool.map(scan, range(8))), 1)
        self.assertEqual(Attendance.objects.count(), 1)
        self.assertEqual(Audit.objects.filter(action__startswith="Checked").count(), 1)
