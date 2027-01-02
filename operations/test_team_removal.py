from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import IntegrityError, connections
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
    Evaluation,
    GoogleIdentity,
    Membership,
    MentorNote,
    Participant,
    Team,
)
from .test_staff_google import OPTIONS
from .tests import fixture


@override_settings(**OPTIONS)
class TeamRemovalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        fixture(cls)
        cls.user = User.objects.create_user(Team.login_key(cls.event.pk, "alpha"))
        cls.team.login_user = cls.user
        cls.team.save()
        GoogleIdentity.objects.create(user=cls.user, subject="sample-id", email="lead@example.org")
        cls.old = Participant.all_objects.create(
            event=cls.event,
            team=cls.team,
            name="Removed",
            registration="A2",
            deleted_at=timezone.now(),
        )
        Attendance.objects.create(
            participant=cls.person,
            checkpoint=cls.gate,
            operator=cls.coordinator,
            method="manual",
            reason="Test visit",
        )
        Evaluation.objects.create(assignment=cls.a, innovation=8, impact=7, execution=6)
        MentorNote.objects.create(assignment=cls.b, body="Private notes")
        cls.keep = Team.objects.create(event=cls.event, name="Unrelated")
        cls.foreign = Team.objects.create(event=cls.other, name=cls.team.name)
        cls.url = reverse("delete_team", args=[cls.team.pk])

    def setUp(self):
        cache.clear()
        self.client.force_login(self.admin.user)

    def confirmation(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["counts"]["Members"], 2)
        self.assertNotContains(response, "Private notes")
        return {"proof": response.context["proof"], "team_name": self.team.name}

    def test_delete_one_complete_team_and_free_login(self):
        data = self.confirmation()
        self.assertTrue(Team.objects.filter(pk=self.team.pk).exists())
        self.assertContains(self.client.get(reverse("teams")), self.url)
        key = f"live:v1:{self.event.pk}:judge:{self.judge.pk}"
        cache.set(key, "old")
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(self.url, data)
        self.assertRedirects(response, reverse("teams"))
        self.assertIsNone(cache.get(key))
        self.assertFalse(Team.objects.filter(pk=self.team.pk).exists())
        self.assertTrue(Team.objects.filter(pk=self.keep.pk).exists())
        self.assertTrue(Team.objects.filter(pk=self.foreign.pk).exists())
        self.assertEqual(list(Participant.all_objects.all()), [self.outsider])
        for model in (Assignment, Attendance, Evaluation, MentorNote, GoogleIdentity):
            self.assertFalse(model.objects.exists())
        self.assertFalse(User.objects.filter(pk=self.user.pk).exists())
        self.assertTrue(User.objects.filter(pk=self.admin.user_id).exists())
        self.assertTrue(Membership.objects.filter(pk=self.judge.pk).exists())
        self.assertTrue(Audit.objects.filter(actor=self.admin, action="Deleted team").exists())
        self.assertEqual(self.client.post(self.url, data).status_code, 404)
        Team.objects.create(
            event=self.event,
            name=self.team.name,
            login_user=User.objects.create_user(self.user.username),
        )

    def test_requires_admin_and_same_event(self):
        data = self.confirmation()
        self.assertEqual(
            self.client.get(reverse("delete_team", args=[self.foreign.pk])).status_code, 404
        )
        self.assertEqual(
            self.client.post(reverse("delete_team", args=[self.keep.pk]), data).status_code, 409
        )
        for role in (self.coordinator, self.mentor, self.judge):
            self.client.force_login(role.user)
            self.assertEqual(self.client.get(self.url).status_code, 403)
            self.assertEqual(self.client.post(self.url, data).status_code, 403)
        self.assertTrue(Team.objects.filter(pk=self.team.pk).exists())

    def test_refuses_staff_account_or_cross_event_member(self):
        self.team.login_user = self.mentor.user
        self.team.save()
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.team.login_user = None
        self.team.save()
        Participant.objects.filter(pk=self.outsider.pk).update(team=self.team)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_proof_csrf_and_exact_name(self):
        data = self.confirmation()
        secure = Client(enforce_csrf_checks=True)
        secure.force_login(self.admin.user)
        self.assertEqual(secure.post(self.url, data).status_code, 403)
        self.assertEqual(self.client.post(self.url, {"team_name": self.team.name}).status_code, 400)
        self.assertEqual(
            self.client.post(self.url, {**data, "team_name": "team a"}).status_code, 400
        )
        MentorNote.objects.filter(assignment=self.b).update(body="Changed")
        self.assertEqual(self.client.post(self.url, data).status_code, 409)
        data = self.confirmation()
        Participant.objects.create(event=self.event, team=self.team, registration="A3", name="New")
        self.assertEqual(self.client.post(self.url, data).status_code, 409)
        self.assertTrue(Attendance.objects.exists())

    def test_rolls_back_everything_if_audit_fails(self):
        data = self.confirmation()
        with patch("operations.team_removal.log", side_effect=IntegrityError):
            self.assertEqual(self.client.post(self.url, data).status_code, 409)
        for model in (Attendance, Evaluation, MentorNote, GoogleIdentity):
            self.assertTrue(model.objects.exists())
        self.assertEqual(Participant.all_objects.filter(team=self.team).count(), 2)
        self.assertTrue(Team.objects.filter(pk=self.team.pk, login_user=self.user).exists())

    def test_team_without_login_or_members(self):
        url = reverse("delete_team", args=[self.keep.pk])
        proof = self.client.get(url).context["proof"]
        self.assertEqual(
            self.client.post(url, {"proof": proof, "team_name": self.keep.name}).status_code, 302
        )
        self.assertFalse(Team.objects.filter(pk=self.keep.pk).exists())


@override_settings(**OPTIONS)
class ConcurrentTeamRemoval(TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update_nowait")
    def test_two_admins_can_only_delete_once(self):
        cache.clear()
        fixture(self)
        path = reverse("delete_team", args=[self.team.pk])
        second = User.objects.create_user("second-admin")
        Membership.objects.create(user=second, role="admin", event=self.event)
        barrier = Barrier(2)

        # Capture each admin's signed review separately, before racing the two POSTs.
        requests = []
        for user in [self.admin.user, second]:
            client = Client()
            client.force_login(user)
            proof = client.get(path).context["proof"]
            requests.append((client, proof))
        self.assertNotEqual(requests[0][1], requests[1][1])

        def remove(review):
            try:
                client, proof = review
                barrier.wait(timeout=10)
                return client.post(path, {"proof": proof, "team_name": self.team.name}).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = sorted(pool.map(remove, requests))
        self.assertEqual(results[0], 302, results)
        self.assertIn(results[1], (404, 409))
        self.assertEqual(Audit.objects.filter(action="Deleted team").count(), 1)
