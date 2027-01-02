"""Google-only staff provisioning and account separation, with synthetic ID claims."""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.db import connections
from django.test import (
    Client,
    TestCase,
    TransactionTestCase,
    override_settings,
    skipUnlessDBFeature,
)

from .models import GoogleIdentity, MailJob, Membership
from .staff_google import managed, staff_identity
from .tests import fixture

User = get_user_model()
ADDRESS = "volunteer.27@gmail.com"
APPROVE = "/accounts/google/"
LOGIN = "/login/staff/"
OPTIONS = {
    "GOOGLE_CLIENT_ID": "local-only.apps.googleusercontent.com",
    "DEMO": False,
    "PASSWORD_HASHERS": ["django.contrib.auth.hashers.MD5PasswordHasher"],
}


def claims(email=ADDRESS, sub="test-subject", **overrides):
    return dict(
        {"email": email, "sub": sub, "exp": time.time() + 300, "email_verified": True}, **overrides
    )


def login_as(client, purpose="staff", **kwargs):
    client.get(f"/login/{purpose}/")
    token = claims(**kwargs)
    token.setdefault("nonce", client.session["google_" + purpose])
    with patch("google.oauth2.id_token.verify_oauth2_token", return_value=token) as verify:
        response = client.post(f"/google/{purpose}/", {"credential": "mock", "role": "admin"})
        assert verify.call_args.args[2] == OPTIONS["GOOGLE_CLIENT_ID"]
    return response


@override_settings(**OPTIONS)
class StaffGoogle(TestCase):
    def setUp(self):
        fixture(self)
        cache.clear()
        self.owner = Client()
        self.owner.force_login(self.admin.user)

    def add(self, email=ADDRESS, role="judge"):
        response = self.owner.post(
            APPROVE, dict(email=email, role=role, is_staff="true", password="neverused")
        )
        self.assertRedirects(response, "/accounts/")
        item = Membership.objects.select_related("user").get(user__email__iexact=email)
        self.assertTrue(managed(item.user, self.event))
        self.assertFalse(
            item.user.is_staff or item.user.is_superuser or item.user.has_usable_password()
        )
        return item

    def refused(self, **claims):
        self.assertRedirects(login_as(self.client, **claims), LOGIN, fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_first_login_all_roles_no_credentials_no_mail(self):
        page = self.owner.get(APPROVE)
        self.assertEqual(list(page.context["form"].fields), ["email", "role"])
        self.assertContains(self.owner.get("/accounts/"), "Add Google staff")
        for role, route, label in (
            ("judge", "/", "Judging desk"),
            ("mentor", "/", "Mentor dashboard"),
            ("coordinator", "/attendance/manual/", "Manual attendance"),
        ):
            email = f"{role}@gmail.com"
            item = self.add(email.upper(), role)
            self.assertContains(self.owner.get("/accounts/"), "Approved")
            self.assertRedirects(login_as(self.client, email=email, sub=role), route)
            self.assertContains(self.client.get(route), label)
            self.assertEqual(self.client.session["_auth_user_id"], str(item.user_id))
            self.assertEqual(self.client.get("/accounts/").status_code, 403)
            self.assertEqual(self.client.get("/my-team/").status_code, 403)
            self.assertContains(self.owner.get("/accounts/"), "Linked")
            profile = self.client.get("/my-account/")
            self.assertNotContains(profile, "Disconnect Google")
            self.assertNotContains(profile, "Change password")
            self.assertEqual(
                self.client.post("/my-account/", {"action": "unlink"}).status_code, 403
            )
            self.assertEqual(self.client.post("/google/link/", {}).status_code, 403)
            self.client.logout()
            self.assertRedirects(login_as(self.client, email=email, sub=role), route)
            self.client.logout()
        self.assertEqual(GoogleIdentity.objects.count(), 3)
        self.assertFalse(MailJob.objects.exists())
        self.assertFalse(mail.outbox)

    def test_must_be_explicit_and_non_admin(self):
        self.refused()
        for member in (self.mentor, self.admin):
            member.user.email = ADDRESS
            member.user.save()
            self.refused()
            member.user.email = ""
            member.user.save()
        for role in ("admin", "participant", "fake", ""):
            self.assertEqual(
                self.owner.post(APPROVE, dict(role=role, email=ADDRESS)).status_code, 200
            )
        self.assertFalse(User.objects.filter(email=ADDRESS).exists())
        self.assertFalse(GoogleIdentity.objects.exists())

    def test_form_authorization_and_csrf(self):
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.admin.user)
        self.assertEqual(strict.post(APPROVE, dict(email=ADDRESS, role="judge")).status_code, 403)
        strict.get(LOGIN)
        self.assertEqual(strict.post("/google/staff/", {"credential": "mock"}).status_code, 403)
        self.client.force_login(self.mentor.user)
        self.assertEqual(
            self.client.post(APPROVE, dict(email=ADDRESS, role="judge")).status_code, 403
        )
        self.assertFalse(User.objects.filter(email=ADDRESS).exists())

    def test_unverified_nonce_wrong_role_and_subject_replacement(self):
        item = self.add()
        self.refused(email_verified=False)
        self.refused(nonce="stale")
        self.refused(email="another@gmail.com")
        self.assertRedirects(login_as(self.client, "team"), "/login/team/")
        self.assertFalse(GoogleIdentity.objects.exists())
        self.assertRedirects(login_as(self.client), "/")
        self.client.logout()
        self.refused(sub="different")
        self.refused(email="another@gmail.com")
        self.assertEqual(GoogleIdentity.objects.get(user=item.user).subject, "test-subject")

    def test_workspace_requires_hosted_domain(self):
        email = "judge@college.example"
        self.add(email)
        self.refused(email=email)
        self.refused(email=email, hd="")
        self.assertRedirects(login_as(self.client, email=email, hd="college.example"), "/")

    def test_ambiguous_email_and_participant_conflicts(self):
        self.add()
        self.assertContains(
            self.owner.post(APPROVE, dict(email=ADDRESS.upper(), role="coordinator")), "in use"
        )
        self.team.login_user = User.objects.create_user("other-member", email="member@gmail.com")
        self.team.save()
        self.assertContains(
            self.owner.post(APPROVE, dict(email="member@gmail.com", role="judge")), "in use"
        )
        GoogleIdentity.objects.create(
            user=self.team.login_user, subject="other-id", email="another@gmail.com"
        )
        self.assertContains(
            self.owner.post(APPROVE, dict(email="another@gmail.com", role="judge")), "in use"
        )
        self.refused(sub="other-id")
        User.objects.create_user("duplicate-contact", email=ADDRESS.upper())
        self.refused()
        self.assertEqual(GoogleIdentity.objects.count(), 1)

    def test_event_scope_inactive_and_privileged(self):
        item = self.add()
        with override_settings(SHASTHRA_EVENT="another", EVENT_SLUG="another"):
            self.refused()
        item.user.is_active = False
        item.user.save()
        self.refused()
        item.user.is_active = True
        item.user.is_staff = True
        item.user.save()
        self.refused()
        self.assertFalse(GoogleIdentity.objects.exists())

    def test_disable_revoke_and_reenable(self):
        item = self.add()
        url = f"/accounts/staff/{item.pk}/"
        self.assertRedirects(login_as(self.client), "/")
        data = {"email": "stolen@gmail.com", "role": "mentor", "first_name": "Lead"}
        self.assertRedirects(self.owner.post(url, data), "/accounts/")
        item.user.refresh_from_db()
        self.assertEqual(item.user.email, ADDRESS)
        self.assertFalse(item.user.is_active)
        # A disabled user is anonymous even while a stale session ID exists.
        self.assertRedirects(self.client.get("/"), "/login/?next=/")
        visitor = Client()
        self.assertRedirects(login_as(visitor), LOGIN)
        self.assertNotIn("_auth_user_id", visitor.session)
        self.assertRedirects(self.owner.post(url, {**data, "active": "on"}), "/accounts/")
        self.assertRedirects(self.client.get("/"), "/login/?next=/")
        self.assertRedirects(login_as(self.client), "/")
        self.assertContains(self.client.get("/"), "Mentor dashboard")

    def test_existing_account_opt_in_and_revert(self):
        u = self.judge.user
        u.set_password("Test-only-password-77")
        u.email = ADDRESS
        u.save()
        url = f"/accounts/staff/{self.judge.pk}/"
        self.refused()
        data = dict(
            role="judge",
            username=u.username,
            first_name="Test",
            email=ADDRESS,
            active="on",
            direct_google="on",
        )
        self.assertRedirects(self.owner.post(url, data), "/accounts/")
        self.assertRedirects(login_as(self.client), "/")
        self.assertRedirects(self.owner.post(url, {**data, "password_only": "on"}), "/accounts/")
        self.assertFalse(GoogleIdentity.objects.filter(user=u).exists())
        self.assertFalse(managed(u, self.event))
        self.client.logout()
        self.refused()
        self.assertRedirects(
            self.client.post(LOGIN, dict(username=u.username, password="Test-only-password-77")),
            "/",
        )

    def test_reserved_address_and_revoke(self):
        self.add()
        self.assertContains(
            self.owner.post(f"/accounts/team/{self.team.pk}/", dict(email=ADDRESS, active="on")),
            "reserved for Google staff",
        )
        self.team.refresh_from_db()
        self.assertIsNone(self.team.login_user_id)
        self.assertEqual(
            self.client.post(
                "/login/staff/", {"username": ADDRESS, "password": "neverused"}
            ).status_code,
            200,
        )
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_local_signed_tokens_use_the_real_google_verifier(self):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from google.auth import crypt, jwt

        self.add()
        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        public = (
            private_key.public_key()
            .public_bytes(
                serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
            )
            .decode()
        )
        signer = crypt.RSASigner(private_key, key_id="offline")
        response = SimpleNamespace(status=200, data=json.dumps({"offline": public}).encode())
        with patch("operations.google_keys.certificates", return_value=response):
            for changes in (
                {"aud": "wrong"},
                {"iss": "https://example.org"},
                {"exp": int(time.time()) - 500},
                {},
            ):
                self.client.get(LOGIN)
                payload = claims(
                    nonce=self.client.session["google_staff"],
                    iss="https://accounts.google.com",
                    aud=OPTIONS["GOOGLE_CLIENT_ID"],
                    iat=int(time.time()) - 600,
                )
                payload.update(changes)
                credential = jwt.encode(signer, payload).decode()
                result = self.client.post("/google/staff/", {"credential": credential})
                if changes:
                    self.assertRedirects(result, LOGIN, fetch_redirect_response=False)
                    self.assertFalse(GoogleIdentity.objects.exists())
                else:
                    self.assertRedirects(result, "/")
                    self.assertEqual(GoogleIdentity.objects.get().email, ADDRESS)
                    self.client.logout()
                    self.assertRedirects(
                        self.client.post("/google/staff/", {"credential": credential}), LOGIN
                    )
                    self.assertNotIn("_auth_user_id", self.client.session)

    def test_existing_admin_google_still_works(self):
        GoogleIdentity.objects.create(user=self.admin.user, email=ADDRESS, subject="test-subject")
        self.assertRedirects(login_as(self.client), "/")
        self.assertContains(self.client.get("/accounts/"), "Accounts &amp; roles")
        self.assertNotContains(self.owner.get(f"/accounts/staff/{self.admin.pk}/"), "direct_google")


@override_settings(**OPTIONS)
class StaffGoogleRace(TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_concurrent_first_sign_in(self):
        fixture(self)
        cache.clear()
        admin = Client()
        admin.force_login(self.admin.user)
        self.assertEqual(admin.post(APPROVE, dict(email=ADDRESS, role="judge")).status_code, 302)
        barrier = Barrier(2)

        def bind(subject):
            try:
                barrier.wait(timeout=10)
                return bool(staff_identity(self.event, claims(sub=subject)))
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(bind, ["one", "two"])), [False, True])
        self.assertEqual(GoogleIdentity.objects.count(), 1)
