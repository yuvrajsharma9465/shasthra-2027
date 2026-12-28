import csv
import io
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth.models import User
from django.db import DatabaseError, connections
from django.test import Client, TestCase, TransactionTestCase, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone

from .models import Attendance, Audit, Membership, Participant, Team
from .services import MAX_ROLL_CALL, issue_badge
from .tests import fixture


class ManualDeskTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        fixture(cls)

    def setUp(self):
        self.url = reverse("roll_call")
        self.client.force_login(self.coordinator.user)

    def save(self, *ids):
        return self.client.post(self.url, {"participant": ids, "checkpoint": self.gate.pk})

    def test_coordinator_lands_on_manual_attendance(self):
        self.client.logout()
        pwd = "a test phrase for this login only"
        self.coordinator.user.set_password(pwd)
        self.coordinator.user.save()
        response = self.client.post(
            reverse("sign_in", args=["staff"]), {"username": "coordinator", "password": pwd}
        )
        self.assertRedirects(response, self.url)
        desk = self.client.get(self.url)
        self.assertContains(desk, "Team A")
        self.assertContains(desk, "Example")
        self.assertContains(desk, reverse("scanner"))
        self.assertNotContains(desk, "Hidden")
        self.assertNotContains(desk, "<video")

    def test_permissions_and_csrf(self):
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.coordinator.user)
        self.assertEqual(
            strict.post(
                self.url, {"participant": [self.person.pk], "checkpoint": self.gate.pk}
            ).status_code,
            403,
        )
        for staff in (self.judge, self.mentor, self.admin):
            self.client.force_login(staff.user)
            self.assertEqual(self.client.get(self.url).status_code, 403)
            self.assertEqual(self.client.get(self.url, {"status": 1}).status_code, 403)
            self.assertEqual(self.save(self.person.pk).status_code, 403)
        self.assertFalse(Attendance.objects.exists())

    def test_mixed_methods_and_resubmission_preserve_first_arrival(self):
        other = Participant.objects.create(event=self.event, name="Second", registration="A2")
        token1 = issue_badge(self.admin, self.person.pk)
        token2 = issue_badge(self.admin, other.pk)
        self.assertEqual(self.client.post(reverse("scan"), {"token": token1}).status_code, 201)
        original = Attendance.objects.values().get()
        response = self.save(other.pk, self.person.pk, other.pk)
        self.assertEqual(response.json(), {"added": [other.pk], "existing": [self.person.pk]})
        self.assertEqual(self.save(other.pk).json(), {"added": [], "existing": [other.pk]})
        self.assertFalse(self.client.post(reverse("scan"), {"token": token2}).json()["new"])
        self.assertEqual(Attendance.objects.values().get(participant=self.person), original)
        self.assertEqual(Attendance.objects.get(participant=other).method, "manual")
        self.assertEqual(Audit.objects.filter(action__startswith="Checked in").count(), 2)
        state = self.client.get(self.url, {"status": 1}).json()
        self.assertCountEqual(state["present"], [other.pk, self.person.pk])
        self.assertTrue(state["open"])

    def test_reject_invalid_or_closed_batch_without_partial_check_in(self):
        for ids in (
            [],
            [self.person.pk, self.outsider.pk],
            ["abcd"],
            ["9" * 25],
            [self.person.pk] * (MAX_ROLL_CALL + 1),
        ):
            self.assertEqual(self.save(*ids).status_code, 400)
        self.assertEqual(
            self.client.post(
                self.url, {"checkpoint": "stale", "participant": [self.person.pk]}
            ).status_code,
            409,
        )
        self.gate.closes = timezone.now() - timedelta(minutes=5)
        self.gate.save()
        self.assertEqual(self.save(self.person.pk).status_code, 400)
        self.assertFalse(self.client.get(self.url, {"status": 1}).json()["open"])
        self.assertFalse(Attendance.objects.exists())
        self.assertFalse(Audit.objects.exists())

    def test_failed_audit_rolls_back_attendance_and_can_retry(self):
        with patch.object(Audit.objects, "bulk_create", side_effect=DatabaseError):
            self.assertEqual(self.save(self.person.pk).status_code, 503)
        self.assertFalse(Attendance.objects.exists())
        self.assertEqual(self.save(self.person.pk).json()["added"], [self.person.pk])

    def test_paper_roster_groups_teams_and_shows_confirmed_arrivals(self):
        second = Team.objects.create(event=self.event, name="Team B", track="Open")
        Participant.objects.create(event=self.event, team=second, registration="000", name="Second")
        self.save(self.person.pk)
        download = self.client.get(reverse("export", args=["paper"]))
        rows = list(csv.DictReader(io.StringIO(download.content.decode("utf-8-sig"))))
        self.assertEqual(
            [(row["Team"], row["Registration"], row["Status at export"]) for row in rows],
            [("Team A", "A1", "Present"), ("Team B", "000", "Waiting")],
        )
        self.assertEqual(rows[1]["Arrival IST"], "")
        self.assertEqual(rows[1]["Operator"], "")

    def test_live_note_optional_but_required_for_transcription(self):
        url = reverse("manual", args=[self.person.pk])
        earlier = (timezone.localtime() - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M")
        self.assertContains(self.client.post(url, {"arrived_at": earlier}), "Add a reason")
        self.assertFalse(Attendance.objects.exists())
        self.assertRedirects(self.client.post(url, {}), reverse("people"))
        self.assertEqual(Attendance.objects.get().reason, "In-person roll call")


@skipUnlessDBFeature("has_select_for_update")
class ConcurrentManualDeskTests(TransactionTestCase):
    def setUp(self):
        fixture(self)
        second = Membership.objects.create(
            event=self.event,
            user=User.objects.create_user("second_coordinator"),
            role="coordinator",
        )
        self.desks = []
        for staff in (self.coordinator, second):
            client = Client(enforce_csrf_checks=True)
            client.force_login(staff.user)
            client.get(reverse("roll_call"))
            self.desks.append(client)

    def run_desks(self, jobs):
        start = Barrier(2, timeout=15)

        def submit(index):
            client = self.desks[index]
            try:
                results = []
                for path, data in jobs[index]:
                    start.wait()
                    response = client.post(
                        path, data, HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value
                    )
                    self.assertIn(response.status_code, (200, 201), response.content[:180])
                    results.append(response.json())
                return results
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            return list(pool.map(submit, [0, 1]))

    def batch(self, ids):
        return reverse("roll_call"), {"checkpoint": self.gate.pk, "participant": ids}

    def test_parallel_roll_call_and_qr(self):
        badge = issue_badge(self.admin, self.person.pk)
        manual, scan = self.run_desks(
            [[self.batch([self.person.pk])], [(reverse("scan"), {"token": badge})]]
        )
        self.assertEqual(len(manual[0]["added"]) + int(scan[0]["new"]), 1)
        self.assertEqual(Attendance.objects.count(), 1)
        self.assertEqual(Audit.objects.filter(action__startswith="Checked in").count(), 1)

    def test_two_coordinators_1000_arrivals_with_overlap(self):
        teams = Team.objects.bulk_create(
            [Team(event=self.event, name=f"Group {i}", track="Open") for i in range(200)]
        )
        participants = Participant.objects.bulk_create(
            [
                Participant(
                    event=self.event, team=teams[i // 5], registration=f"T{i}", name=f"Guest {i}"
                )
                for i in range(1000)
            ]
        )
        ids = [p.pk for p in participants]
        jobs = [[], []]
        for offset in range(0, 1000, 50):
            # Each coordinator takes five teams, plus one person from the other desk.
            wave = ids[offset : offset + 50]
            jobs[0].append(self.batch(wave[:26]))
            jobs[1].append(self.batch(wave[24:][::-1]))
        results = [r for desk in self.run_desks(jobs) for r in desk]
        self.assertEqual(len(results), 40)
        self.assertCountEqual([pk for r in results for pk in r["added"]], ids)
        self.assertEqual(sum(len(r["existing"]) for r in results), 40)
        self.assertCountEqual(
            Attendance.objects.filter(checkpoint=self.gate, method="manual").values_list(
                "participant_id", flat=True
            ),
            ids,
        )
        self.assertEqual(Audit.objects.filter(action="Checked in by Manual").count(), 1000)
