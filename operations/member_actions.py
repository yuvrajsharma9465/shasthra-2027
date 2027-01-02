"""Event-scoped, reversible member removal with a separate confirmation step."""

import secrets
import uuid
from functools import partial

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core import signing
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods

from .access import staff, valid_staff_session
from .models import Assignment, Event, Membership, Participant, Team
from .services import log
from .views import page, paginate

SALT = "shasthra.member-confirm.v1"


def refresh_roster(gate):
    keys = [f"desk-roster:{gate.event_id}:{gate.pk}"]
    keys.extend(f"live:v1:{gate.event_id}:{role}:event" for role in ("admin", "coordinator"))
    transaction.on_commit(partial(cache.delete_many, keys), robust=True)


def kind_info(kind):
    if kind == "staff":
        return Membership, "accounts", "Deleted staff"
    if kind == "participant":
        return Participant, "people", "Deleted participants"
    raise Http404


@staff("admin")
@require_GET
def deleted(request, kind):
    model, nav, title = kind_info(kind)
    q = request.GET.get("q", "").strip()[:100]
    rows = model.all_objects.filter(event=request.member.event, deleted_at__isnull=False).order_by(
        "-deleted_at", "-pk"
    )
    if kind == "staff":
        rows = rows.select_related("user")
        if q:
            rows = rows.filter(
                Q(user__username__icontains=q)
                | Q(user__email__icontains=q)
                | Q(user__first_name__icontains=q)
                | Q(user__last_name__icontains=q)
            )
    else:
        rows = rows.select_related("team")
        if q:
            rows = rows.filter(
                Q(name__icontains=q) | Q(registration__icontains=q) | Q(team__name__icontains=q)
            )
    return page(request, "deleted", title, nav, kind=kind, q=q, **paginate(request, rows))


def details(actor, kind, pk, restore, lock=False):
    model, nav, _ = kind_info(kind)
    rows = model.all_objects.filter(event=actor.event, deleted_at__isnull=not restore)
    if lock:
        rows = rows.select_for_update()
    item = get_object_or_404(rows, pk=pk)
    team = None
    if kind == "staff":
        user = item.user
        if item.user_id == actor.user_id or user.is_superuser or user.is_staff:
            raise PermissionDenied
        name = user.get_full_name() or user.username
        description = f"{item.get_role_display()} · {user.email or user.username}"
        revision = [
            item.user_id,
            user.username,
            item.role,
            user.is_active,
            str(item.access_version),
        ]
    else:
        if item.team_id:
            teams = Team.objects.filter(event=actor.event)
            team = get_object_or_404(teams.select_for_update() if lock else teams, pk=item.team_id)
        name = item.name
        description = f"{item.registration} · {team.name if team else 'Unassigned'}"
        revision = [item.team_id, team.login_user_id if team else None]
    snapshot = [
        actor.pk,
        actor.event_id,
        kind,
        pk,
        restore,
        str(item.deleted_at),
        name,
        description,
        revision,
    ]
    return item, team, nav, name, description, snapshot


def rotate_team_password(actor, team):
    if not team or not team.login_user_id:
        raise PermissionDenied
    user = get_user_model().objects.select_for_update().get(pk=team.login_user_id)
    if user.is_staff or user.is_superuser or Membership.all_objects.filter(user=user).exists():
        raise PermissionDenied
    secret = "S27-" + secrets.token_urlsafe(16)
    user.set_password(secret)
    user.save(update_fields=["password"])
    team.login_user = user
    team.temporary_until = None
    team.mail_status = ""
    team.save(update_fields=["temporary_until", "mail_status"])
    log(actor, "Reset team password", team.name)
    return secret


@staff("admin")
@require_http_methods(["GET", "POST"])
def change(request, kind, pk, action):
    if action not in ("delete", "restore"):
        raise Http404
    restore = action == "restore"
    actor = request.member
    if request.method == "GET":
        item, team, nav, name, description, snapshot = details(actor, kind, pk, restore)
        title = ("Restore " if restore else "Delete ") + (
            "staff member" if kind == "staff" else "participant"
        )
        return page(
            request,
            "member_confirm",
            title,
            nav,
            kind=kind,
            restore=restore,
            person_name=name,
            description=description,
            team=team,
            proof=signing.dumps(snapshot, salt=SALT),
        )
    try:
        approved = signing.loads(request.POST.get("proof", ""), salt=SALT, max_age=600)
    except signing.BadSignature:
        return HttpResponse(
            "Confirmation missing or expired. Reopen the member details.", status=400
        )
    secret = None
    with transaction.atomic():
        # Serialize infrequent staff removals, including two admins removing each other.
        if kind == "staff":
            get_object_or_404(Event.objects.select_for_update(), pk=actor.event_id, active=True)
        actor = get_object_or_404(
            Membership.objects.select_for_update(),
            pk=actor.pk,
            role="admin",
            user=request.user,
            event_id=actor.event_id,
        )
        if not valid_staff_session(request, actor):
            raise PermissionDenied
        item, team, nav, name, description, snapshot = details(actor, kind, pk, restore, lock=True)
        if approved != snapshot:
            return HttpResponse("This entry has changed. Refresh before confirming.", status=409)
        if request.POST.get("rotate"):
            if kind != "participant" or restore:
                raise PermissionDenied
            secret = rotate_team_password(actor, team)
        item.deleted_at = None if restore else timezone.now()
        fields = ["deleted_at"]
        if kind == "staff":
            item.access_version = uuid.uuid4()
            fields.append("access_version")
            if not restore:
                item.room_duties.filter(room__event_id=actor.event_id).delete()
                Assignment.objects.filter(staff=item, team__event=actor.event, active=True).update(
                    active=False
                )
        item.save(update_fields=fields)
        verb = "Restored" if restore else "Deleted"
        log(actor, f"{verb} {kind}", f"#{pk} · {name} · {description}")
        refresh_roster(request.gate)
    if secret:
        return page(
            request,
            "issued",
            "Member deleted · New team password",
            nav,
            secret=secret,
            issued_team=team,
        )
    if restore and kind == "staff":
        messages.success(request, f"{name} restored. Reassign teams if needed.")
    elif restore:
        messages.success(request, f"{name} restored to the roster.")
    else:
        messages.success(
            request,
            f"{name} deleted. You can restore this entry from Deleted {'staff' if kind == 'staff' else 'participants'}.",
        )
    return redirect(nav)
