from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone

from .models import Participant, Team
from .tests import fixture


@override_settings(
    DEMO=False,
    SHASTHRA_RATE_LIMIT=True,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class LiveIsolationTests(TestCase):
    def setUp(self):
        fixture(self)
        cache.clear()
        self.user = User.objects.create_user("team-internal", password="test-only-password")
        self.team.login_user = self.user
        self.team.save()
        self.other_team = Team.objects.create(event=self.event, name="Private other", track="Open")
        self.client.force_login(self.user)

    def test_scope_and_conditional_response(self):
        first = self.client.get("/live/")
        self.assertEqual(first.status_code, 200)
        self.assertIn("no-store", first["Cache-Control"])
        self.assertNotContains(first, "Private other")
        self.assertNotContains(first, "Example")
        version = first.json()["revision"]
        self.assertEqual(
            self.client.get("/live/", HTTP_IF_NONE_MATCH=first["ETag"]).status_code, 304
        )
        self.other_team.project = "Another project"
        self.other_team.submitted_at = timezone.now()
        self.other_team.save()
        cache.clear()
        self.assertEqual(self.client.get("/live/").json()["revision"], version)
        self.team.project = "Own changed project"
        self.team.submitted_at = timezone.now()
        self.team.save()
        cache.clear()
        self.assertNotEqual(self.client.get("/live/").json()["revision"], version)
        self.event.announcement = "Round two starts soon"
        self.event.save()
        self.assertEqual(self.client.get("/live/").json()["announcement"], self.event.announcement)

    @patch("operations.guard.time")
    def test_permissions_and_rate_limit(self, clock):
        # Keep all 37 requests inside one fixed rate-limit window.
        clock.time.return_value = 1200
        for _ in range(36):
            self.assertEqual(self.client.get("/live/").status_code, 200)
        response = self.client.get("/live/")
        self.assertEqual(response.status_code, 429)
        self.assertIn("Retry-After", response)
        self.client.force_login(User.objects.create_user("without-role"))
        self.assertEqual(self.client.get("/live/").status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get("/live/").status_code, 302)

    def test_persistent_cookie_and_logout(self):
        self.client.logout()
        response = self.client.post(
            "/login/team/", {"username": self.team.name, "password": "test-only-password"}
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(int(response.cookies["s27_event_session"]["max-age"]), 7 * 86400)
        self.assertTrue(response.cookies["s27_event_session"]["httponly"])
        self.assertEqual(response.cookies["s27_event_session"]["samesite"], "Lax")
        self.client.post("/logout/")
        self.assertEqual(self.client.get("/live/").status_code, 302)

    def test_roster_delta(self):
        self.client.force_login(self.coordinator.user)
        state = self.client.get("/attendance/manual/?status=1").json()
        self.assertIn("people", state)
        revision = state["roster_revision"]
        state = self.client.get("/attendance/manual/", {"status": 1, "roster": revision}).json()
        self.assertNotIn("people", state)
        Participant.objects.create(
            event=self.event, team=self.team, name="New", registration="A200"
        )
        cache.clear()
        state = self.client.get("/attendance/manual/", {"status": 1, "roster": revision}).json()
        self.assertNotEqual(state["roster_revision"], revision)
        self.assertEqual(len(state["people"]), 2)
