import re
from datetime import timedelta
from unittest.mock import patch

from django.core import mail
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from .models import Team
from .tests import fixture


@override_settings(
    DEMO=False,
    TEAM_EMAIL_ENABLED=True,
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    DEFAULT_FROM_EMAIL="event@example.org",
    PUBLIC_PORTAL_URL="https://portal.example.org",
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class TeamInvitationTests(TestCase):
    def setUp(self):
        fixture(self)
        cache.clear()
        self.data = dict(
            name="Fireflies", captain="Test Lead", email="lead@example.org", track="Open"
        )
        self.staff = Client()
        self.staff.force_login(self.admin.user)

    def register(self):
        response = self.client.post("/register/", self.data)
        self.assertEqual(response.status_code, 200)
        self.new_team = Team.objects.get(name=self.data["name"])
        self.access_url = f"/accounts/team/{self.new_team.pk}/"
        return response

    def login(self, password):
        return self.client.post(
            "/login/team/", {"username": self.new_team.name, "password": password}
        )

    def change(self, password):
        return self.client.post(
            "/activate-team/", {"new_password1": password, "new_password2": password}
        )

    def retry(self):
        return self.staff.post(
            self.access_url, {"email": "correct@example.org", "active": "on", "send_email": "on"}
        )

    def password(self):
        return re.search(r"Temporary password: (\S+)", mail.outbox[-1].body)[1]

    def test_lead_receives_a_one_time_password(self):
        response = self.register()
        self.assertContains(response, "Check your inbox")
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["lead@example.org"])
        self.assertIn("Username (team name): Fireflies", message.body)
        self.assertIn("https://portal.example.org/login/team/", message.body)
        self.assertIn("24 hours", message.body)
        password = self.password()
        self.assertNotContains(response, password)
        self.assertTrue(self.new_team.login_user.check_password(password))
        self.assertNotEqual(self.new_team.login_user.password, password)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertRedirects(self.login(password), "/activate-team/")
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(self.change(password).status_code, 200)
        fresh = "Quartz-bicycle-823-lantern"
        self.assertRedirects(self.change(fresh), "/my-team/")
        self.new_team.refresh_from_db()
        self.assertIsNone(self.new_team.temporary_until)
        self.assertEqual(self.new_team.mail_status, "used")
        self.client.logout()
        self.assertEqual(self.login(password).status_code, 200)
        self.assertRedirects(self.login(fresh), "/my-team/")
        self.assertEqual(len(mail.outbox), 1)

    def test_expired_password_and_expired_activation_session(self):
        self.register()
        password = self.password()
        self.login(password)
        self.new_team.temporary_until = timezone.now() - timedelta(seconds=2)
        self.new_team.save()
        self.assertRedirects(self.change("Quartz-bicycle-823-lantern"), "/login/team/")
        self.assertRedirects(self.login(password), "/login/team/")
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertContains(
            self.staff.get("/accounts/?role=participant&delivery=attention"), "Fireflies"
        )

    def test_resend_invalidates_previous_password_and_activation(self):
        self.register()
        password = self.password()
        self.login(password)
        self.assertRedirects(self.retry(), self.access_url)
        self.assertEqual(mail.outbox[-1].to, ["correct@example.org"])
        self.assertNotEqual(self.password(), password)
        self.assertRedirects(self.change("Quartz-bicycle-823-lantern"), "/login/team/")
        self.assertEqual(self.login(password).status_code, 200)
        self.assertRedirects(self.login(self.password()), "/activate-team/")

    @patch("operations.team_mail.send_mail", side_effect=OSError("SMTP unavailable"))
    def test_delivery_failure_is_recoverable(self, send):
        response = self.register()
        self.assertContains(response, "Your team is saved")
        self.assertEqual(self.new_team.mail_status, "failed")
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertContains(self.staff.get("/"), "need")
        self.assertContains(
            self.staff.get("/accounts/?role=participant&delivery=attention"), "Fireflies"
        )
        send.side_effect = None
        send.return_value = 1
        self.assertRedirects(self.retry(), self.access_url)
        self.new_team.refresh_from_db()
        self.assertEqual(self.new_team.mail_status, "sent")
        self.assertNotContains(
            self.staff.get("/accounts/?role=participant&delivery=attention"), "Fireflies"
        )

    def test_invalid_duplicate_and_unauthorised_requests_do_not_send(self):
        for bad in ("", "missing-domain"):
            self.client.post("/register/", {**self.data, "email": bad})
        self.assertFalse(Team.objects.filter(name="Fireflies").exists())
        self.register()
        self.client.post("/register/", self.data)
        response = self.staff.post(
            self.access_url,
            {
                "email": "lead@example.org",
                "send_email": "on",
                "active": "on",
                "team_id": "private-honeydew-987",
            },
        )
        self.assertContains(response, "automatically generated")
        self.staff.force_login(self.coordinator.user)
        self.assertEqual(self.retry().status_code, 403)
        self.assertEqual(len(mail.outbox), 1)

    @override_settings(TEAM_EMAIL_ENABLED=False)
    def test_offline_mode_and_project_filter(self):
        self.assertContains(self.register(), 'id="secret"')
        self.assertIsNone(self.new_team.temporary_until)
        self.assertFalse(mail.outbox)
        self.assertNotContains(self.staff.get(self.access_url), 'name="send_email"')
        self.assertContains(self.staff.get("/teams/?projects=pending"), "Fireflies")
        self.assertNotContains(self.staff.get("/teams/?projects=submitted"), "Fireflies")

    def test_admin_can_email_a_new_team_without_resetting_on_edit(self):
        data = {"name": "Lilacs", "track": "Art", "lead_email": "lead@example.org"}
        self.assertRedirects(self.staff.post("/teams/add/", data), "/teams/")
        team = Team.objects.get(name="Lilacs")
        self.assertTrue(team.login_user.check_password(self.password()))
        self.assertEqual(mail.outbox[0].to, ["lead@example.org"])
        self.assertRedirects(self.staff.post(f"/teams/{team.pk}/edit/", data), "/teams/")
        self.assertEqual(len(mail.outbox), 1)
        self.assertNotContains(self.staff.get(f"/teams/{team.pk}/edit/"), 'name="lead_email"')
