"""Verified registration state. The browser never chooses a Google subject or email."""

import secrets
import time

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from django.utils.crypto import constant_time_compare

from .models import Event, GoogleIdentity, Participant, Team

User = get_user_model()
PENDING = "registration_leader"
LEADER = "leader_identity"


def remember_leader(request, event, client_id, claims):
    request.session.cycle_key()
    request.session[PENDING] = {
        "event": event.pk,
        "client": client_id,
        "subject": claims["sub"],
        "email": claims["email"],
        "until": min(time.time() + 900, claims["exp"]),
        "proof": secrets.token_urlsafe(24),
    }


def registration_leader(request, event):
    leader = request.session.get(PENDING)
    if not leader or (
        leader["event"] != event.pk
        or leader["client"] != (settings.GOOGLE_CLIENT_ID or event.google_client_id)
        or leader["until"] <= time.time()
        or not event.registration_open
    ):
        request.session.pop(PENDING, None)
        return None
    if request.method == "POST" and not constant_time_compare(
        request.POST.get("registration_proof", ""), leader["proof"]
    ):
        return None
    return leader


def is_leader(request):
    return (
        bool(request.session.get(LEADER))
        and GoogleIdentity.objects.filter(pk=request.session[LEADER], user=request.user).exists()
    )


def account_taken(leader):
    return (
        GoogleIdentity.objects.filter(subject=leader["subject"]).exists()
        or GoogleIdentity.objects.filter(email__iexact=leader["email"]).exists()
        or User.objects.filter(email__iexact=leader["email"]).exists()
    )


def team_user(event, username):
    """Use a stable, event-scoped key. Legacy logins still use their exact team name."""
    key = Team.login_key(event.pk, username)
    logins = Team.objects.filter(event=event, login_user__isnull=False)
    users = logins.values_list("login_user__username", flat=True)
    current = users.filter(login_user__username=key).first()
    if current:
        return current
    return (
        users.filter(name=username)
        .exclude(login_user__username__startswith=Team.login_prefix(event.pk))
        .first()
    )


def register(event, leader, data):
    # Hash outside the transaction. No remote identity requests inside the lock.
    encoded = make_password(data["password"])
    username = Team.login_key(event.pk, data["username"])
    with transaction.atomic():
        if connection.vendor == "postgresql":
            # Many registrations can share this lock. Closing registration waits for
            # in-flight registrations. Only competing case variants of a name or email serialize.
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT registration_open, active, google_client_id FROM operations_event "
                    "WHERE id = %s FOR SHARE",
                    [event.pk],
                )
                row = cursor.fetchone()
                if not row or not all(row[:2]):
                    raise PermissionDenied
                client_id = row[2]
                cursor.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(upper(%s), %s))",
                    [data["name"], event.pk],
                )
                cursor.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(upper(%s), 0))",
                    [leader["email"]],
                )
        else:
            locked = Event.objects.select_for_update().get(pk=event.pk, active=True)
            if not locked.registration_open:
                raise PermissionDenied
            client_id = locked.google_client_id
        if (settings.GOOGLE_CLIENT_ID or client_id) != leader["client"] or time.time() >= leader[
            "until"
        ]:
            raise ValidationError("Google verification expired. Please verify again.")
        teams = Team.objects.filter(event=event)
        if teams.filter(name__iexact=data["name"]).exists():
            raise ValidationError({"name": "This team name is taken. Choose another."})
        if (
            User.objects.filter(username=username).exists()
            or teams.exclude(login_user__username__startswith=Team.login_prefix(event.pk))
            .filter(name__iexact=data["username"])
            .exists()
        ):
            raise ValidationError({"username": "This username is taken. Choose another."})
        if account_taken(leader):
            raise ValidationError(
                "This Google account already has access. Sign in or contact the organiser."
            )
        user = User.objects.create(username=username, email=leader["email"], password=encoded)
        identity = GoogleIdentity.objects.create(
            user=user, subject=leader["subject"], email=leader["email"]
        )
        team = Team.objects.create(
            event=event, name=data["name"], track=data["track"], login_user=user
        )
        Participant.objects.bulk_create(
            [
                Participant(
                    event=event,
                    team=team,
                    name=name,
                    registration="SH-" + secrets.token_hex(6).upper(),
                )
                for name in [data["captain"], *data["members"]]
            ]
        )
    return identity
