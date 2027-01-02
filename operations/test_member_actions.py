from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import connections
from django.test import (
    Client,
    TestCase,
    TransactionTestCase,
    override_settings,
    skipUnlessDBFeature,
)

from .models import (
    Assignment,
    Attendance,
    Audit,
    Evaluation,
    GoogleIdentity,
    Membership,
    Participant,
)
from .services import check_in, mark_present, save_scores
from .test_staff_google import ADDRESS, APPROVE, OPTIONS, login_as
from .tests import fixture


def url(member, action="delete"):
    kind = "staff" if isinstance(member, Membership) else "participant"
    return f"/members/{kind}/{member.pk}/{action}/"


def perform(client, item, action="delete", **data):
    path = url(item, action)
    response = client.get(path)
    assert response.status_code == 200, response.status_code
    return client.post(path, {"proof": response.context["proof"], **data})


@override_settings(**OPTIONS)
class AdminMembers(TestCase):
    def setUp(self):
        cache.clear()
        fixture(self)
        self.client.force_login(self.admin.user)

    def test_staff_delete_history_and_restore(self):
        save_scores(
            self.judge, self.a.pk, version=0, final=True, innovation=8, execution=7, impact=9
        )
        previous = Client()
        previous.force_login(self.judge.user)
        self.assertContains(previous.get("/"), "Judging desk")
        self.assertRedirects(perform(self.client, self.judge), "/accounts/")
        self.assertEqual(previous.get("/").status_code, 403)
        self.assertEqual(previous.get("/live/").status_code, 403)
        self.assertFalse(Membership.objects.filter(pk=self.judge.pk).exists())
        self.assertTrue(
            Membership.all_objects.filter(pk=self.judge.pk, deleted_at__isnull=False).exists()
        )
        self.assertFalse(Assignment.objects.get(pk=self.a.pk).active)
        self.assertEqual(Evaluation.objects.get().total, 24)
        self.assertContains(self.client.get("/results/"), "Team A")
        self.assertContains(self.client.get("/members/staff/deleted/"), "judge")
        self.assertNotContains(self.client.get("/accounts/"), url(self.judge))
        self.assertRedirects(perform(self.client, self.judge, "restore"), "/accounts/")
        self.assertFalse(Assignment.objects.get(pk=self.a.pk).active)
        self.assertEqual(previous.get("/").status_code, 403)
        self.assertTrue(Audit.objects.filter(action="Deleted staff").exists())
        self.assertTrue(Audit.objects.filter(action="Restored staff").exists())

    def test_restored_password_user_needs_new_login(self):
        user = self.mentor.user
        user.set_password("test-long-secret-27")
        user.save()
        c = Client()
        data = {"username": user.username, "password": "test-long-secret-27"}
        self.assertRedirects(c.post("/login/staff/", data), "/")
        perform(self.client, self.mentor)
        blocked = Client()
        self.assertNotEqual(blocked.post("/login/staff/", data).status_code, 302)
        self.assertEqual(c.get("/my-account/").status_code, 403)
        perform(self.client, self.mentor, "restore")
        self.assertEqual(c.get("/live/").status_code, 403)
        self.assertRedirects(c.post("/login/staff/", data), "/")

    def test_google_staff_revocation_and_new_login(self):
        self.client.post(APPROVE, {"email": ADDRESS, "role": "coordinator"})
        item = Membership.objects.get(user__email=ADDRESS)
        c = Client()
        self.assertRedirects(login_as(c), "/attendance/manual/")
        perform(self.client, item)
        self.assertEqual(c.get("/attendance/manual/").status_code, 403)
        self.assertRedirects(login_as(Client()), "/login/staff/")
        perform(self.client, item, "restore")
        self.assertEqual(c.get("/live/").status_code, 403)
        self.assertRedirects(login_as(Client()), "/attendance/manual/")
        self.assertEqual(GoogleIdentity.objects.count(), 1)

    def test_admin_only_and_owner_protection(self):
        owner = Membership.objects.create(
            event=self.event, user=User.objects.create_superuser("owner"), role="admin"
        )
        for member in (self.admin, owner):
            self.assertEqual(self.client.get(url(member)).status_code, 403)
            self.assertNotContains(self.client.get("/accounts/"), url(member))
        outside = Membership.objects.create(
            event=self.other, user=User.objects.create_user("visitor"), role="mentor"
        )
        for entry in (outside, self.outsider):
            self.assertEqual(self.client.get(url(entry)).status_code, 404)
        token = self.client.get(url(self.mentor)).context["proof"]
        for role in (self.coordinator, self.judge, self.mentor):
            other = Client()
            other.force_login(role.user)
            for path in (
                url(self.person),
                url(self.mentor),
                "/members/staff/deleted/",
                "/members/participant/deleted/",
                "/participants/add/",
            ):
                self.assertEqual(other.get(path).status_code, 403)
                self.assertEqual(other.post(path, {"proof": token}).status_code, 403)
        self.assertEqual(Membership.objects.filter(event=self.event).count(), 5)

    def test_post_confirmation_csrf_and_stale_forms(self):
        path = url(self.person)
        proof = self.client.get(path).context["proof"]
        self.assertEqual(self.client.post(path).status_code, 400)
        self.assertEqual(self.client.post(url(self.mentor), dict(proof=proof)).status_code, 409)
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.admin.user)
        self.assertEqual(strict.post(path, dict(proof=proof)).status_code, 403)
        Participant.objects.filter(pk=self.person.pk).update(name="Changed")
        self.assertEqual(self.client.post(path, dict(proof=proof)).status_code, 409)
        self.assertEqual(Participant.objects.get(pk=self.person.pk).name, "Changed")

    def test_add_to_team_auto_id_and_remove_from_counts(self):
        path = f"/participants/add/?team={self.team.pk}"
        self.assertContains(self.client.get(f"/teams/{self.team.pk}/"), path)
        self.assertRedirects(
            self.client.post(path, dict(name="Riya", team=self.team.pk)), f"/teams/{self.team.pk}/"
        )
        person = Participant.objects.get(name="Riya")
        self.assertTrue(person.registration.startswith("SH-"))
        self.assertEqual(person.team_id, self.team.pk)
        self.assertEqual(self.client.get("/participants/add/?team=99999").status_code, 404)
        self.assertEqual(self.client.get("/teams/").context["rows"][0].size, 2)
        self.assertRedirects(perform(self.client, person), "/participants/")
        self.assertEqual(self.client.get("/teams/").context["rows"][0].size, 1)
        self.assertNotContains(self.client.get(f"/teams/{self.team.pk}/"), "Riya")
        self.assertNotContains(self.client.get("/download/paper/"), "Riya")
        self.assertContains(self.client.get("/members/participant/deleted/?q=Riya"), "Riya")
        self.assertContains(
            self.client.post(
                "/participants/add/", dict(name="Other", registration=person.registration)
            ),
            "Deleted participants",
        )

    def test_existing_attendance_survives_removal(self):
        check_in(self.coordinator, self.gate, person_id=self.person.pk, reason="Desk")
        self.assertEqual(self.client.get("/").context["present"], 1)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertRedirects(perform(self.client, self.person), "/participants/")
        page = self.client.get("/")
        self.assertEqual((page.context["present"], page.context["n"]), (0, 0))
        self.assertTrue(Attendance.objects.filter(participant=self.person).exists())
        self.assertContains(self.client.get("/attendance/"), "Removed from roster")
        self.assertNotContains(self.client.get("/download/attendance/"), "Example")
        with self.assertRaises(ValidationError):
            mark_present(self.coordinator, self.gate, [self.person.pk])
        self.assertRedirects(perform(self.client, self.person, "restore"), "/participants/")
        self.assertEqual(self.client.get("/").context["present"], 1)
        self.assertEqual(Attendance.objects.count(), 1)

    def test_optional_rotation_revokes_shared_session(self):
        team_user = User.objects.create_user("oldteam", password="Valid-password-27")
        self.team.login_user = team_user
        self.team.save()
        GoogleIdentity.objects.create(
            user=team_user, subject="leader-account", email="lead@gmail.com"
        )
        c = Client()
        c.force_login(team_user)
        self.assertEqual(c.get("/my-team/").status_code, 200)
        response = perform(self.client, self.person, rotate="yes")
        self.assertEqual(response.status_code, 200)
        secret = response.context["secret"]
        team_user.refresh_from_db()
        self.assertFalse(team_user.check_password("Valid-password-27"))
        self.assertTrue(team_user.check_password(secret))
        self.assertEqual(c.get("/my-team/").status_code, 302)
        self.assertTrue(GoogleIdentity.objects.filter(user=team_user).exists())
        self.assertFalse(Audit.objects.filter(subject__contains=secret).exists())
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(self.client.post(url(self.person), {"proof": "x"}).status_code, 400)

    def test_plain_delete_preserves_team_login(self):
        self.team.login_user = User.objects.create_user("testteam", password="sample-team-27")
        self.team.save()
        c = Client()
        c.force_login(self.team.login_user)
        perform(self.client, self.person)
        self.assertNotContains(c.get("/my-team/"), "Example")
        self.assertTrue(self.team.login_user.check_password("sample-team-27"))


@override_settings(**OPTIONS)
class RemovalConcurrency(TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_admins_cannot_delete_each_other_simultaneously(self):
        fixture(self)
        second = Membership.objects.create(
            event=self.event, role="admin", user=User.objects.create_user("second")
        )
        clients = [Client(), Client()]
        pairs = [(self.admin, second), (second, self.admin)]
        proofs = []
        for c, (actor, target) in zip(clients, pairs):
            c.force_login(actor.user)
            proofs.append(c.get(url(target)).context["proof"])
        barrier = Barrier(2)

        def run(i):
            try:
                barrier.wait(timeout=10)
                return clients[i].post(url(pairs[i][1]), dict(proof=proofs[i])).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(run, [0, 1]))
        self.assertEqual(results.count(302), 1)
        self.assertIn(next(r for r in results if r != 302), (403, 404))
        self.assertEqual(Membership.objects.filter(event=self.event, role="admin").count(), 1)
