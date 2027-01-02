from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Evaluation, GoogleIdentity, Membership, Team
from .test_leader import GOOGLE, SECRET, proof, submit
from .tests import fixture

User = get_user_model()


@override_settings(
    GOOGLE_CLIENT_ID=GOOGLE,
    DEMO=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class PortalTests(TestCase):
    def setUp(self):
        fixture(self)
        cache.clear()
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        files = override_settings(MEDIA_ROOT=temp.name)
        files.enable()
        self.addCleanup(files.disable)

    def join(self):
        proof(self.client)
        response = submit(self.client, role="admin")
        self.assertEqual(response.status_code, 302)
        team = Team.objects.get(name="Open Circuit")
        secret = SECRET
        self.assertEqual(team.members.count(), 3)
        self.assertTrue(team.login_user.check_password(secret))
        self.assertFalse(team.login_user.is_staff)
        self.assertFalse(team.login_user.membership_set.exists())
        self.assertIn("no-store", response["Cache-Control"])
        return team, secret

    def test_owner_bootstrap_is_local_and_repeatable(self):
        with (
            patch(
                "operations.management.commands.setup_owner.getpass",
                return_value="Test-Phrase7-Strong!",
            ),
            patch("builtins.input", return_value="test-owner"),
        ):
            call_command("setup_owner")
            call_command("setup_owner")
        owner = User.objects.get(username="test-owner")
        self.assertTrue(owner.is_superuser and owner.is_staff)
        self.assertEqual(owner.membership_set.get().role, "admin")
        self.assertRedirects(
            self.client.post(
                "/login/staff/", {"username": owner.username, "password": "Test-Phrase7-Strong!"}
            ),
            "/",
        )
        self.assertContains(self.client.get("/accounts/"), "Owner console")

    def test_team_separation_and_login(self):
        team, secret = self.join()
        self.assertContains(self.client.get("/my-team/"), team.name)
        self.assertRedirects(self.client.get("/"), "/my-team/")
        for path in [
            "/accounts/",
            "/participants/",
            "/teams/",
            "/results/",
            "/event/settings/",
            "/activity/",
            f"/project/{self.team.pk}/",
        ]:
            self.assertEqual(self.client.get(path).status_code, 403, path)
        self.client.logout()
        data = dict(username=team.login_user.username, password=secret)
        self.assertContains(self.client.post("/login/staff/", data), "Sign-in failed")
        data["username"] = team.shared_username
        self.assertRedirects(self.client.post("/login/team/", data), "/my-team/")
        self.client.logout()
        self.client.post(
            "/register/",
            {
                "name": team.name.lower(),
                "email": "e@example.org",
                "captain": "Fake",
                "track": "Open",
            },
        )
        self.assertEqual(Team.objects.filter(name__iexact=team.name).count(), 1)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_existing_team_issue_and_rotate(self):
        self.client.force_login(self.admin.user)
        url = reverse("team_access", args=[self.team.pk])
        response = self.client.post(url, {"active": "on"})
        first = response.context["secret"]
        self.assertNotContains(self.client.get(url), first)
        newer = self.client.post(url, {"active": "on", "issue": "on"}).context["secret"]
        self.client.logout()
        self.assertContains(
            self.client.post("/login/team/", {"username": self.team.name, "password": first}),
            "Sign-in failed",
        )
        self.assertRedirects(
            self.client.post("/login/team/", {"username": self.team.name, "password": newer}),
            "/my-team/",
        )

    def test_staff_access_controls(self):
        self.client.force_login(self.admin.user)
        data = dict(
            username="jury2",
            first_name="Jay",
            role="judge",
            active="on",
            password="JustA-TestPhrase9%",
            is_superuser=True,
        )
        self.assertRedirects(self.client.post("/accounts/new/", data), "/accounts/")
        staff = Membership.objects.get(user__username="jury2")
        self.assertFalse(staff.user.is_staff or staff.user.is_superuser)
        self.assertNotContains(self.client.get("/accounts/"), data["password"])
        self.assertNotContains(self.client.get("/accounts/"), staff.user.password)
        self.assertEqual(
            self.client.post(
                f"/accounts/staff/{staff.pk}/", {**data, "role": "mentor", "password": ""}
            ).status_code,
            302,
        )
        self.client.logout()
        self.assertRedirects(self.client.post("/login/staff/", data), "/")
        self.assertContains(self.client.get("/"), "Mentor dashboard")
        self.assertEqual(self.client.get("/accounts/").status_code, 403)
        self.assertEqual(self.client.get("/my-team/").status_code, 403)
        self.client.force_login(self.admin.user)
        del data["active"]
        self.client.post(f"/accounts/staff/{staff.pk}/", data)
        self.client.logout()
        self.assertContains(self.client.post("/login/staff/", data), "Sign-in failed")

    def test_scoped_project_and_reviews(self):
        team, _ = self.join()
        url = reverse("project", args=[team.pk])
        download = reverse("project_file", args=[team.pk])
        self.assertEqual(list(self.client.get(url).context["form"].fields), ["submission", "website"])
        data = {
            "website": "https://example.github.io/project/",
            "submission": "https://github.com/example/project",
        }
        for invalid in ("", "https://localhost:8000", data["submission"], "javascript:alert(1)"):
            response = self.client.post(url, {**data, "website": invalid})
            self.assertIn("website", response.context["form"].errors)
        self.assertEqual(self.client.post(url, {**data, "submission": ""}).status_code, 200)
        self.assertContains(
            self.client.post(url, {**data, "submission": "javascript:alert(1)"}), "valid URL"
        )
        self.assertContains(
            self.client.post(url, {**data, "submission": "http://example.org"}), "HTTPS"
        )
        self.assertRedirects(self.client.post(url, data), "/my-team/")
        team.refresh_from_db()
        self.assertEqual(team.website, data["website"])
        self.assertEqual(team.project, "project")
        self.assertEqual(team.submission, data["submission"])
        self.assertFalse(team.project_file)
        # Previously uploaded files remain protected and available to allowed reviewers.
        team.project_file.save("pitch.pdf", SimpleUploadedFile("pitch.pdf", b"%PDF-1.7\n%Test"))
        self.assertEqual(b"".join(self.client.get(download).streaming_content), b"%PDF-1.7\n%Test")
        self.assertIn("attachment", self.client.get(download)["Content-Disposition"])
        self.client.force_login(self.judge.user)
        self.assertEqual(self.client.get(download).status_code, 404)
        self.client.force_login(self.coordinator.user)
        self.assertEqual(self.client.get(download).status_code, 404)
        self.client.force_login(self.admin.user)
        detail = reverse("team", args=[team.pk])
        for actor in (self.mentor, self.judge):
            self.client.post(detail, {"staff": actor.pk})
        self.client.force_login(self.mentor.user)
        self.assertEqual(self.client.get(download).status_code, 200)
        self.client.post(detail, {"body": "Test the ramp detector"})
        self.client.force_login(self.judge.user)
        self.assertContains(self.client.get(detail), "Test the ramp detector")
        self.assertContains(self.client.get(detail), data["website"])
        self.assertContains(self.client.get(detail), data["submission"])
        self.assertEqual(self.client.get(download).status_code, 200)
        self.client.post(
            detail, dict(mode="submit", version=0, innovation=9, execution=8, impact=10)
        )
        score = Evaluation.objects.get()
        self.assertEqual(score.total, 27)
        self.client.force_login(team.login_user)
        self.assertEqual(self.client.post(url, data).status_code, 403)
        self.assertNotContains(self.client.get("/my-team/"), "Test the ramp detector")
        self.client.force_login(self.admin.user)
        self.client.post(f"/assignments/{score.assignment_id}/reopen/")
        self.client.post(f"/assignments/{score.assignment_id}/remove/")
        self.client.force_login(self.judge.user)
        self.assertEqual(self.client.get(detail).status_code, 404)
        self.assertEqual(self.client.get(download).status_code, 404)
        self.client.force_login(team.login_user)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.logout()
        proof(self.client, email="other@gmail.com", subject="other")
        submit(self.client, name="Other Team", username="other-team")
        self.assertEqual(self.client.get(download).status_code, 404)

    def test_closed_windows(self):
        team, _ = self.join()
        self.event.registration_open = self.event.submissions_open = False
        self.event.save()
        self.assertEqual(self.client.get(f"/project/{team.pk}/").status_code, 403)
        self.client.logout()
        self.assertContains(
            self.client.post(
                "/register/",
                {"name": "Late team", "track": "Open", "captain": "One", "email": "e@sample.com"},
            ),
            "Registration is closed",
        )
        self.assertFalse(Team.objects.filter(name="Late team").exists())

    @override_settings(GOOGLE_CLIENT_ID="demo.apps.googleusercontent.com")
    @patch("google.oauth2.id_token.verify_oauth2_token")
    def test_google_requires_binding_nonce_and_role(self, verify):
        team = self.team
        secret = SECRET
        team.login_user = User.objects.create_user("legacy", email="g@gmail.com", password=secret)
        team.save()
        self.client.force_login(team.login_user)
        self.client.get("/my-account/")
        verify.return_value = {
            "sub": "example-sub",
            "email_verified": True,
            "email": "g@gmail.com",
            "nonce": self.client.session["google_link"],
        }
        self.client.post("/google/link/", {"credential": "test", "current_password": secret})
        self.assertEqual(GoogleIdentity.objects.get().user, team.login_user)
        self.client.logout()
        for purpose in ("staff", "team"):
            self.client.get(f"/login/{purpose}/")
            verify.return_value["nonce"] = self.client.session["google_" + purpose]
            self.client.post(f"/google/{purpose}/", {"credential": "test"})
            if purpose == "staff":
                self.assertNotIn("_auth_user_id", self.client.session)
            else:
                self.assertEqual(self.client.session["_auth_user_id"], str(team.login_user_id))
        self.client.logout()
        self.client.get("/login/team/")
        self.client.post("/google/team/", {"credential": "replayed"})
        self.assertNotIn("_auth_user_id", self.client.session)
        verify.return_value["nonce"] = self.client.get("/login/team/").context["nonce"]
        verify.return_value["email_verified"] = False
        self.client.post("/google/team/", {"credential": "unverified"})
        self.assertNotIn("_auth_user_id", self.client.session)
