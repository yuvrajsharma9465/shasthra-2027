"""Isolated leader registration tests. No external services or real users."""

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.db import IntegrityError, connections
from django.test import (
    Client,
    SimpleTestCase,
    TestCase,
    TransactionTestCase,
    override_settings,
    skipUnlessDBFeature,
)
from django.utils import timezone

from .leader import PENDING
from .models import GoogleIdentity, MailJob, Team
from .tests import fixture

User = get_user_model()
GOOGLE = "test-only.apps.googleusercontent.com"
SECRET = "Shine-Tree88"
FORM = dict(
    name="Open Circuit",
    username="Circuits_27",
    password=SECRET,
    password_confirm=SECRET,
    captain="Lead Name",
    track="Education",
    members="Member One\nMember Two",
)
FAST = {
    "DEMO": False,
    "GOOGLE_CLIENT_ID": GOOGLE,
    "PASSWORD_HASHERS": ["django.contrib.auth.hashers.MD5PasswordHasher"],
}


def proof(client, email="lead@gmail.com", subject="leader-1", **changes):
    first = client.get("/register/")
    assert first.status_code == 200
    nonce = client.session["google_register"]
    claims = dict(
        email=email, sub=subject, email_verified=True, nonce=nonce, exp=int(time.time()) + 3600
    )
    claims.update(changes)
    with patch("google.oauth2.id_token.verify_oauth2_token", return_value=claims) as verify:
        response = client.post("/google/register/", {"credential": "sample"})
        assert response.status_code == 302
        assert verify.call_args.args[2] == GOOGLE
    return client.session.get(PENDING, {}).get("proof", "")


def submit(client, **changes):
    return client.post(
        "/register/", {**FORM, "registration_proof": client.session[PENDING]["proof"], **changes}
    )


@override_settings(**FAST)
class LeaderRegistration(TestCase):
    def setUp(self):
        fixture(self)
        cache.clear()
        self.member = Client()
        self.staff = Client()
        self.staff.force_login(self.admin.user)

    def signup(self):
        proof(self.client)
        response = submit(self.client, email="spoof@example.org", role="admin", is_staff="on")
        self.assertRedirects(response, "/my-team/")
        return Team.objects.get(name=FORM["name"])

    def login(self, username="CIRCUITS_27", password=SECRET):
        return self.member.post("/login/team/", dict(username=username, password=password))

    def test_size_includes_lead_and_requires_complete_roster(self):
        proof(self.client)
        incomplete = submit(self.client, team_size="4")
        self.assertContains(incomplete, "Enter one full name")
        self.assertFalse(Team.objects.filter(name=FORM["name"]).exists())
        self.assertRedirects(submit(self.client, team_size="3"), "/my-team/")
        team = Team.objects.get(name=FORM["name"])
        self.assertEqual(list(team.members.order_by("pk").values_list("name", flat=True)),
                         ["Lead Name", "Member One", "Member Two"])

    def test_registration_boundaries(self):
        proof(self.client)
        for password in ("Qz7!ty", "Qz7!typenow45", "1234567"):
            response = submit(self.client, password=password, password_confirm=password)
            self.assertIn("password", response.context["form"].errors)
        response = submit(self.client, members="A\nB\nC\nD\nE")
        self.assertIn("members", response.context["form"].errors)
        result = submit(self.client, team_size="5", members="A\nB\nC\nD",
                        password="Rk7!tyZ", password_confirm="Rk7!tyZ")
        self.assertRedirects(result, "/my-team/")
        self.assertEqual(Team.objects.get(name=FORM["name"]).members.count(), 5)

    def test_register_and_member_access(self):
        team = self.signup()
        user = team.login_user
        self.assertEqual(team.shared_username, "circuits_27")
        self.assertTrue(user.check_password(SECRET))
        self.assertNotEqual(user.password, SECRET)
        self.assertEqual(user.google_identity.subject, "leader-1")
        self.assertEqual(user.email, "lead@gmail.com")
        self.assertFalse(user.is_staff or user.is_superuser or user.membership_set.exists())
        self.assertEqual(team.members.count(), 3)
        self.assertNotIn(PENDING, self.client.session)
        self.assertNotIn(SECRET, str(dict(self.client.session)))
        self.assertNotContains(self.client.get("/my-team/"), SECRET)
        self.assertContains(self.client.get("/my-account/"), "Change password")
        self.assertContains(self.login(username=user.username), "Sign-in failed")
        self.assertContains(self.login(username=team.name), "Sign-in failed")
        self.assertRedirects(self.login(), "/my-team/")
        self.assertContains(self.member.get("/my-team/"), team.shared_username)
        self.assertNotContains(self.member.get("/my-account/"), user.email)
        self.assertNotContains(self.member.get("/my-account/"), 'name="old_password"')
        self.assertEqual(self.member.post("/my-account/", dict(action="unlink")).status_code, 403)
        self.assertEqual(
            self.member.post(
                "/my-account/",
                dict(
                    old_password=SECRET,
                    new_password1="some-passphrase-42",
                    new_password2="some-passphrase-42",
                ),
            ).status_code,
            403,
        )
        self.assertEqual(self.member.get("/accounts/").status_code, 403)
        self.assertEqual(
            self.member.post("/google/link/", {"credential": "invalid"}).status_code, 302
        )
        self.assertEqual(GoogleIdentity.objects.get().subject, "leader-1")
        self.assertFalse(MailJob.objects.exists())
        self.assertEqual(len(mail.outbox), 0)

    def test_google_login_strict_role_subject(self):
        team = self.signup()
        self.client.logout()
        for kind, sub, ok in (
            ("team", "unknown", False),
            ("staff", "leader-1", False),
            ("team", "leader-1", True),
        ):
            self.client.get("/login/" + kind + "/")
            claims = dict(
                nonce=self.client.session["google_" + kind],
                email_verified=True,
                email="lead@gmail.com",
                sub=sub,
            )
            with patch("google.oauth2.id_token.verify_oauth2_token", return_value=claims):
                self.client.post("/google/" + kind + "/", {"credential": "test"})
            self.assertEqual("_auth_user_id" in self.client.session, ok)
        self.assertEqual(self.client.session["_auth_user_id"], str(team.login_user_id))
        self.assertContains(self.client.get("/my-account/"), "Change password")

    def test_password_rotation(self):
        self.signup()
        self.assertRedirects(self.login(), "/my-team/")
        new = "Zq9-tRe"
        response = self.client.post(
            "/my-account/", dict(old_password=SECRET, new_password1=new, new_password2=new)
        )
        self.assertRedirects(response, "/my-account/")
        self.assertEqual(self.member.get("/my-team/").status_code, 302)
        self.assertContains(self.login(), "Sign-in failed")
        self.assertRedirects(self.login(password=new), "/my-team/")
        self.assertTrue(GoogleIdentity.objects.exists())

    def test_missing_invalid_and_expired_proof(self):
        self.assertContains(self.client.post("/register/", FORM), "Verify your Google account")
        for fail in (
            {"email_verified": False},
            {"nonce": "other"},
            {"exp": time.time() - 10},
            {"subject": ""},
        ):
            self.assertFalse(proof(self.client, **fail))
        proof(self.client)
        self.assertContains(
            submit(self.client, registration_proof="wrong"), "Verify your Google account"
        )
        sess = self.client.session
        sess[PENDING]["until"] = 0
        sess.save()
        self.client.post("/register/", FORM)
        self.assertNotIn(PENDING, self.client.session)
        self.assertFalse(GoogleIdentity.objects.exists())
        self.assertFalse(Team.objects.filter(name=FORM["name"]).exists())

    def test_switch_and_nonce_reuse(self):
        first = proof(self.client)
        self.client.post("/register/", {"change_account": "1"})
        self.assertNotIn(PENDING, self.client.session)
        with patch("google.oauth2.id_token.verify_oauth2_token") as mock:
            self.client.post("/google/register/", {"credential": "replay"})
            mock.assert_not_called()
        self.assertNotEqual(first, proof(self.client, email="next@gmail.com", subject="leader-2"))
        submit(self.client, registration_proof=first)
        self.assertFalse(GoogleIdentity.objects.exists())

    def test_csrf_both_steps(self):
        c = Client(enforce_csrf_checks=True)
        c.get("/register/")
        self.assertEqual(c.post("/google/register/", {"credential": "bogus"}).status_code, 403)
        self.assertEqual(c.post("/register/", FORM).status_code, 403)

    def test_invalid_form_retry_and_uniqueness(self):
        proof(self.client)
        for bad in (
            dict(username="a b"),
            dict(username="ab"),
            dict(password_confirm="other"),
            dict(password="1234567891234", password_confirm="1234567891234"),
            dict(password="short", password_confirm="short"),
            dict(name="TEAM A"),
        ):
            response = submit(self.client, **bad)
            self.assertTrue(response.context["form"].errors)
            self.assertNotContains(response, SECRET)
            self.assertFalse(GoogleIdentity.objects.exists())
        self.assertRedirects(submit(self.client), "/my-team/")
        self.assertFalse(proof(self.member, email="other@gmail.com"))
        self.assertFalse(proof(self.member, email="LEAD@gmail.com", subject="second"))
        proof(self.member, email="next@gmail.com", subject="other")
        self.assertContains(
            submit(self.member, name="Another Team", username="circuits_27"), "username is taken"
        )
        self.assertEqual(GoogleIdentity.objects.count(), 1)
        self.assertFalse(Team.objects.filter(name="Another Team").exists())

    def test_atomic_rollback_and_no_worker(self):
        proof(self.client)
        with patch(
            "operations.leader.Participant.objects.bulk_create", side_effect=IntegrityError()
        ):
            self.assertContains(submit(self.client), "Check your details")
        self.assertFalse(User.objects.filter(email="lead@gmail.com").exists())
        self.assertFalse(GoogleIdentity.objects.exists())
        self.assertFalse(Team.objects.filter(name=FORM["name"]).exists())
        self.assertEqual(len(mail.outbox), 0)

    def test_closed_and_no_client(self):
        proof(self.client)
        self.event.registration_open = False
        self.event.save()
        self.assertContains(submit(self.client), "Registration is closed")
        self.event.registration_open = True
        self.event.save()
        with override_settings(GOOGLE_CLIENT_ID=""):
            self.assertContains(self.client.get("/register/"), "Google sign-in is not configured")
            self.assertEqual(self.client.post("/google/register/").status_code, 404)
        self.assertFalse(GoogleIdentity.objects.exists())

    def test_admin_reset_and_no_sending(self):
        team = self.signup()
        url = f"/accounts/team/{team.pk}/"
        for page in ["/accounts/?role=participant", url, "/teams/add/", "/event/settings/", "/"]:
            response = self.staff.get(page)
            self.assertNotContains(response, "SMTP")
            self.assertNotContains(response, "send_email")
            self.assertNotContains(response, "Email off")
        self.assertContains(self.staff.get("/accounts/?role=participant"), "circuits_27")
        self.assertContains(self.staff.post(url, {"send_email": "on", "active": "on"}), "outdated")
        result = self.staff.post(url, {"active": "on", "issue": "on"})
        self.assertContains(result, "circuits_27")
        self.assertContains(self.login(), "Sign-in failed")
        self.assertRedirects(self.login(password=result.context["secret"]), "/my-team/")
        self.assertEqual(self.client.get("/my-team/").status_code, 302)
        self.assertTrue(GoogleIdentity.objects.filter(user=team.login_user).exists())
        self.assertFalse(MailJob.objects.exists())
        self.assertEqual(len(mail.outbox), 0)

    def test_expired_legacy_password_never_revived(self):
        team = self.team
        team.login_user = User.objects.create_user("legacy-user", password=SECRET)
        team.temporary_until = timezone.now() - timedelta(minutes=1)
        team.save()
        self.assertRedirects(self.login(username=team.name), "/login/team/")
        self.assertNotIn("_auth_user_id", self.member.session)
        team.temporary_until = timezone.now() + timedelta(hours=2)
        team.save()
        self.assertRedirects(self.login(username=team.name), "/my-team/")
        team.refresh_from_db()
        self.assertIsNone(team.temporary_until)

    def test_shared_login_budget(self):
        self.signup()
        for i in range(5):
            self.assertContains(self.login(password="incorrect"), "Sign-in failed")
        self.assertEqual(self.login(password="incorrect").status_code, 429)

    def test_cannot_register_existing_staff_identity(self):
        GoogleIdentity.objects.create(
            user=self.admin.user, subject="leader-1", email="owner@gmail.com"
        )
        self.assertFalse(proof(self.client))
        self.assertFalse(proof(self.client, email="owner@gmail.com", subject="different"))
        self.assertEqual(GoogleIdentity.objects.count(), 1)


@override_settings(**FAST)
class ParallelRegistration(TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_simultaneous_registration_collision(self):
        self.race(False)

    @skipUnlessDBFeature("has_select_for_update")
    def test_different_subjects_same_email(self):
        self.race(True)

    def race(self, same_email):
        fixture(self)
        cache.clear()
        clients = [Client(), Client()]
        for i, c in enumerate(clients):
            proof(
                c,
                email="leader@gmail.com" if same_email else f"leader{i}@gmail.com",
                subject=f"leader{i}",
            )
        barrier = Barrier(2)

        def run(i):
            try:
                barrier.wait(timeout=10)
                return submit(
                    clients[i],
                    username=f"pilot{i}",
                    name=["Test Team", "Other Pilot" if same_email else "TEST TEAM"][i],
                ).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(run, range(2))), [200, 302])
        self.assertEqual(Team.objects.filter(login_user__isnull=False).count(), 1)
        self.assertEqual(GoogleIdentity.objects.count(), 1)


class PublicCertificateCache(SimpleTestCase):
    url = "https://www.googleapis.com/oauth2/v1/certs"

    def test_caches_only_unexpired_public_certificates(self):
        from . import google_keys

        reply = Mock(status=200, headers={"Cache-Control": "public, max-age=20", "Age": "5"})
        with (
            patch.object(google_keys, "_public", None),
            patch.object(google_keys, "_retry_at", 0),
            patch.object(google_keys, "Request") as request,
            patch.object(google_keys, "monotonic", return_value=60) as clock,
        ):
            send = request.return_value
            send.return_value = reply
            self.assertIs(google_keys.certificates(self.url), reply)
            clock.return_value = 74
            self.assertIs(google_keys.certificates(self.url), reply)
            self.assertEqual(send.call_count, 1)
            clock.return_value = 75
            google_keys.certificates(self.url)
            self.assertEqual(send.call_count, 2)

    def test_outage_fails_closed_without_repeated_upstream_timeouts(self):
        from . import google_keys

        with (
            patch.object(google_keys, "_public", None),
            patch.object(google_keys, "_retry_at", 0),
            patch.object(google_keys, "Request") as request,
            patch.object(google_keys, "monotonic", return_value=60) as clock,
        ):
            send = request.return_value
            send.side_effect = google_keys.TransportError("offline")
            for _ in range(3):
                with self.assertRaises(google_keys.TransportError):
                    google_keys.certificates(self.url)
            self.assertEqual(send.call_count, 1)
            clock.return_value = 66
            with self.assertRaises(google_keys.TransportError):
                google_keys.certificates(self.url)
            self.assertEqual(send.call_count, 2)
