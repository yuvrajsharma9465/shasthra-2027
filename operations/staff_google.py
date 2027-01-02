"""Explicit, event-specific Google approval for non-admin staff."""

import secrets

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from django.db.models import Exists, OuterRef

from .models import GoogleIdentity, Membership, Team
from .services import log

User = get_user_model()
ROLES = (Membership.Role.JUDGE, Membership.Role.MENTOR, Membership.Role.COORDINATOR)


def group_name(event):
    # A permissionless Django group records the organiser's explicit opt-in.
    # The actual role and permissions always come from the event membership.
    return f"shasthra.google.staff.{event.pk}"


def managed(user, event):
    return user.groups.filter(name=group_name(event)).exists()


def with_google_status(rows, event):
    approved = User.groups.through.objects.filter(
        user_id=OuterRef("user_id"), group__name=group_name(event)
    )
    return rows.annotate(google_direct=Exists(approved))


def eligible(user, event):
    return (
        not user.is_superuser
        and not user.is_staff
        and not Membership.all_objects.filter(user=user).exclude(event=event).exists()
        and not Team.objects.filter(login_user=user).exists()
    )


def lock_address(email):
    # Match the leader registration lock so two tabs cannot reserve one address.
    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(upper(%s), 0))", [email])


def taken(email, user_id=None):
    return (
        User.objects.filter(email__iexact=email).exclude(pk=user_id).exists()
        or GoogleIdentity.objects.filter(email__iexact=email).exclude(user_id=user_id).exists()
    )


def reserved(email, user_id=None):
    return (
        User.objects.filter(email__iexact=email, groups__name__startswith="shasthra.google.staff.")
        .exclude(pk=user_id)
        .exists()
    )


def require_free_email(email, user_id=None):
    if not email:
        raise ValidationError({"email": "Enter the staff member’s Google email."})
    lock_address(email)
    if taken(email, user_id):
        raise ValidationError(
            {"email": "This email is in use. Check Accounts & roles, including Deleted staff."}
        )


def approve(user, event):
    if not eligible(user, event):
        raise PermissionDenied
    group, _ = Group.objects.get_or_create(name=group_name(event))
    if group.permissions.exists():
        raise PermissionDenied
    user.groups.add(group)


@transaction.atomic
def save_google_staff(actor, data, item=None):
    event = actor.event
    role = data["role"]
    if role not in ROLES or actor.role != Membership.Role.ADMIN:
        raise PermissionDenied
    if item is None:
        email = data["email"].lower()
        require_free_email(email)
        user = User(
            username="s27g_" + secrets.token_hex(12),
            email=email,
            first_name=email.split("@", 1)[0][:150],
        )
        user.set_unusable_password()
        user.save()
        item = Membership.objects.create(event=event, user=user, role=role)
        approve(user, event)
        log(actor, "Approved Google staff", f"{user.email} · {role}")
        return user
    lock_address(data["email"])
    user = User.objects.select_for_update().get(pk=item.user_id)
    item = Membership.objects.select_for_update().filter(pk=item.pk, event=event, user=user).first()
    if item is None:
        raise ValidationError("This member was removed. Refresh the staff list.")
    if (
        not (managed(user, event) and eligible(user, event) and item.role in ROLES)
        or user == actor.user
    ):
        raise PermissionDenied
    # A previous login cannot be transferred to a different address.
    if user.email.lower() != data["email"].lower():
        if GoogleIdentity.objects.filter(user=user).exists() or user.has_usable_password():
            raise ValidationError(
                {"email": "A linked address cannot be replaced. Disable this account instead."}
            )
        require_free_email(data["email"], user.pk)
        user.email = data["email"].lower()
    if item.role != role or not data["active"]:
        item.room_duties.filter(room__event=event).delete()
    if item.role != role:
        item.assignments.filter(active=True).update(active=False)
        item.role = role
        item.save(update_fields=["role"])
    user.first_name = data["first_name"]
    user.is_active = data["active"]
    if data.get("password_only"):
        if not user.has_usable_password():
            raise PermissionDenied
        user.groups.remove(Group.objects.get(name=group_name(event)))
        GoogleIdentity.objects.filter(user=user).delete()
    if not user.has_usable_password():
        # Rotate Django's session authentication hash to invalidate old cookies.
        user.set_unusable_password()
    user.save()
    log(
        actor,
        "Updated staff access" if user.is_active else "Disabled staff access",
        f"{user.email} · {role}",
    )
    return user


def google_hosted(claims):
    hd = claims.get("hd")
    return claims.get("email_verified") is True and (
        claims["email"].lower().endswith("@gmail.com") or (isinstance(hd, str) and bool(hd.strip()))
    )


@transaction.atomic
def staff_identity(event, claims):
    """Called only after Google signature, audience, expiry, email and nonce checks."""
    subject = claims["sub"]
    email = claims["email"].lower()
    existing = GoogleIdentity.objects.select_related("user").filter(subject=subject).first()
    if existing and not managed(existing.user, event):
        # Preserve pre-existing subject-based sign-in. Never find a legacy user
        # by email or use a direct approval from a different event.
        if existing.user.groups.filter(name__startswith="shasthra.google.staff.").exists():
            return None
        return existing
    if not google_hosted(claims):
        return None
    lock_address(email)
    # In case of legacy duplicate emails, never guess which person to sign in.
    users = list(User.objects.select_for_update().filter(email__iexact=email).order_by("pk")[:2])
    if len(users) != 1:
        return None
    user = users[0]
    if (
        not user.is_active
        or not managed(user, event)
        or not eligible(user, event)
        or (existing and existing.user_id != user.pk)
    ):
        return None
    member = (
        Membership.objects.select_for_update()
        .filter(event=event, user=user, role__in=ROLES, event__active=True)
        .first()
    )
    if not member or taken(email, user.pk):
        return None
    identity = GoogleIdentity.objects.filter(user=user).first()
    if identity:
        if identity.subject != subject or identity.email.lower() != email:
            return None
        return identity
    if existing or GoogleIdentity.objects.filter(subject=subject).exists():
        return None
    identity = GoogleIdentity.objects.create(user=user, subject=subject, email=email)
    log(member, "Linked staff Google account", member.get_role_display())
    return identity
