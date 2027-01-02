"""Account and event administration, scoped to the signed-in administrator's event."""

import secrets

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, update_session_auth_hash
from django.contrib.sessions.models import Session
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods, require_POST

from . import staff_google
from .access import staff
from .guard import denied
from .models import Assignment, Evaluation, GoogleIdentity, Membership, Team
from .portal_forms import EventForm, GateForm, GoogleStaffForm, StaffForm, TeamAccessForm
from .portals import create_team_user
from .services import log
from .views import page, paginate

User = get_user_model()


def expire_sessions(user):
    # Only used on an administrative access change, never on normal page loads.
    for session in Session.objects.filter(expire_date__gt=timezone.now()).iterator():
        if session.get_decoded().get("_auth_user_id") == str(user.pk):
            from importlib import import_module

            import_module(settings.SESSION_ENGINE).SessionStore(
                session_key=session.session_key
            ).delete()


@staff("admin")
def accounts(request):
    event = request.member.event
    q = request.GET.get("q", "").strip()[:100]
    scope = request.GET.get("role", "")
    if scope == "participant":
        rows = (
            Team.objects.filter(event=event)
            .select_related("login_user__google_identity")
            .order_by("name")
        )
        if q:
            rows = rows.filter(
                Q(name__icontains=q)
                | Q(login_user__email__icontains=q)
                | Q(login_user__username__icontains=q)
            )
    else:
        rows = (
            Membership.objects.filter(event=event)
            .select_related("user__google_identity")
            .order_by("role", "user__username")
        )
        rows = staff_google.with_google_status(rows, event)
        if scope in Membership.Role.values:
            rows = rows.filter(role=scope)
        if q:
            rows = rows.filter(
                Q(user__username__icontains=q)
                | Q(user__email__icontains=q)
                | Q(user__first_name__icontains=q)
                | Q(user__last_name__icontains=q)
            )
    return page(
        request,
        "accounts",
        "Accounts & roles",
        "accounts",
        q=q,
        scope=scope,
        roles=Membership.Role.choices,
        **paginate(request, rows),
    )


@staff("admin")
@require_http_methods(["GET", "POST"])
def new_google_staff(request):
    return google_staff_form(request, None)


def google_staff_form(request, item):
    actor = request.member
    form = GoogleStaffForm(item, request.POST if request.method == "POST" else None)
    configured = bool(settings.GOOGLE_CLIENT_ID or actor.event.google_client_id)
    local_only = request.get_host().split(":", 1)[0] in {"localhost", "127.0.0.1", "["}
    if form.is_valid():
        try:
            user = staff_google.save_google_staff(actor, form.cleaned_data, item)
        except ValidationError as exc:
            form.add_error(None, exc)
        except IntegrityError:
            form.add_error(None, "This account changed. Reload the staff list and try again.")
        else:
            if item and user.has_usable_password():
                expire_sessions(user)
            messages.success(
                request,
                "Access updated."
                if item
                else "Google access approved. Test the staff login in a private window on this computer."
                if local_only
                else "Google access approved. Share the staff login link with them.",
            )
            return redirect("accounts")
    return page(
        request,
        "control_form",
        "Edit Google staff" if item else "Add Google staff",
        "accounts",
        google_staff=True,
        google_ready=configured,
        local_only=local_only,
        form=form,
        item=item,
        action="Save changes" if item else "Approve access",
    )


@staff("admin")
@sensitive_post_parameters("password")
@require_http_methods(["GET", "POST"])
def account(request, pk=None):
    actor = request.member
    item = (
        get_object_or_404(Membership.objects.select_related("user"), event=actor.event, pk=pk)
        if pk
        else None
    )
    if item and (
        Membership.all_objects.filter(user=item.user).exclude(event=actor.event).exists()
        or (item.user != request.user and (item.user.is_superuser or item.user.is_staff))
    ):
        raise PermissionDenied
    if item and staff_google.managed(item.user, actor.event):
        if item.role not in staff_google.ROLES:
            raise PermissionDenied
        return google_staff_form(request, item)
    form = StaffForm(actor, item, request.POST if request.method == "POST" else None)
    if form.is_valid():
        data = form.cleaned_data
        try:
            with transaction.atomic():
                if data.get("email"):
                    staff_google.lock_address(data["email"])
                user = User.objects.select_for_update().get(pk=item.user_id) if item else User()
                if item and staff_google.managed(user, actor.event):
                    raise ValidationError("The access method changed. Refresh and try again.")
                if data.get("direct_google"):
                    if (
                        not item
                        or data["role"] not in staff_google.ROLES
                        or GoogleIdentity.objects.filter(user=user).exists()
                    ):
                        raise ValidationError("Check the current Google link and role first.")
                    staff_google.require_free_email(data["email"], user.pk)
                    staff_google.approve(user, actor.event)
                elif data.get("email") and staff_google.reserved(data["email"], user.pk):
                    raise ValidationError({"email": "This email already has Google staff access."})
                for field in ("username", "first_name", "last_name", "email"):
                    setattr(user, field, data[field])
                user.is_active = data["active"]
                if data.get("password"):
                    user.set_password(data["password"])
                user.save()
                if item:
                    item = get_object_or_404(
                        Membership.objects.select_for_update(), pk=pk, event=actor.event
                    )
                    if item.role != data["role"] or not user.is_active:
                        item.room_duties.filter(room__event_id=actor.event_id).delete()
                    if item.role != data["role"]:
                        item.assignments.filter(active=True).update(active=False)
                        item.role = data["role"]
                        item.save(update_fields=["role"])
                    if user != request.user:
                        expire_sessions(user)
                    elif data.get("password"):
                        update_session_auth_hash(request, user)
                    if data.get("unlink") or (data.get("password") and user != request.user):
                        GoogleIdentity.objects.filter(user=user).delete()
                else:
                    Membership.objects.create(user=user, event=actor.event, role=data["role"])
                log(
                    actor,
                    "Updated staff" if pk else "Created staff",
                    f"{user.username} · {data['role']}",
                )
        except ValidationError as exc:
            form.add_error(None, exc)
        except IntegrityError:
            form.add_error("username", "This username is already in use.")
        else:
            messages.success(request, "Staff account saved.")
            return redirect("accounts")
    return page(
        request,
        "control_form",
        "Edit staff account" if pk else "Create staff account",
        "accounts",
        form=form,
        item=item,
        action="Save account",
    )


@staff("admin")
@sensitive_post_parameters("team_id")
@require_http_methods(["GET", "POST"])
def team_access(request, pk):
    actor = request.member
    if request.method == "POST" and (request.POST.get("issue") or request.POST.get("team_id")):
        blocked = denied(request, "credential-reset", pk, 3, 3600)
        if blocked:
            return blocked
    with transaction.atomic():
        query = Team.objects.select_for_update() if request.method == "POST" else Team.objects.all()
        team = get_object_or_404(query, pk=pk, event=actor.event)
        form = TeamAccessForm(
            team,
            request.POST if request.method == "POST" else None,
        )
        if request.method == "POST" and request.POST.get("send_email"):
            form.add_error(None, "This form is outdated. Reload before managing access.")
        if form.is_valid() and form.cleaned_data.get("email"):
            email = form.cleaned_data["email"]
            staff_google.lock_address(email)
            if staff_google.reserved(email):
                form.add_error("email", "This address is reserved for Google staff.")
        if form.is_valid():
            data = form.cleaned_data
            secret = data.get("team_id") or None
            if not team.login_user_id:
                secret = create_team_user(team, data["email"], secret)
            elif data.get("issue"):
                secret = "S27-" + secrets.token_urlsafe(16)
            user = team.login_user
            if secret or user.email != data["email"] or not data["active"]:
                if team.temporary_until and not secret:
                    user.set_unusable_password()
                team.temporary_until = None
                team.mail_status = ""
                team.save(update_fields=["temporary_until", "mail_status"])
            if data.get("unlink"):
                GoogleIdentity.objects.filter(user=user).delete()
            if secret and not user.check_password(secret):
                user.set_password(secret)
            user.is_active = data["active"]
            user.email = data["email"]
            user.save()
            expire_sessions(user)
            log(actor, "Reset team password" if secret else "Updated team access", team.name)
    if form.is_valid():
        if secret:
            return render(
                request,
                "issued.html",
                {
                    "title": "Team password issued",
                    "nav": "accounts",
                    "secret": secret,
                    "issued_team": team,
                },
            )
        messages.success(request, "Team access updated.")
        return redirect("team", pk=pk)
    return page(
        request,
        "control_form",
        "Team access",
        "accounts",
        form=form,
        target_team=team,
        action="Save access" if team.login_user_id else "Set up access",
    )


@staff("admin")
@require_http_methods(["GET", "POST"])
def settings_view(request):
    data = request.POST if request.method == "POST" else None
    form = EventForm(data, instance=request.member.event)
    if settings.GOOGLE_CLIENT_ID:
        # Environment configuration takes priority over the database fallback.
        # Exclude this field completely so an unrelated event edit cannot replace it.
        form.fields.pop("google_client_id")
    gate_form = GateForm(data, instance=request.gate)
    if form.is_valid() and gate_form.is_valid():
        with transaction.atomic():
            form.save()
            gate_form.save()
            log(request.member, "Updated event settings", request.member.event.name)
        messages.success(request, "Event settings saved.")
        return redirect("settings")
    return page(
        request,
        "control_form",
        "Event settings",
        "settings",
        form=form,
        gate_form=gate_form,
        hosted_google_id=settings.GOOGLE_CLIENT_ID,
        action="Save settings",
    )


@staff("admin")
@require_POST
@transaction.atomic
def assignment_action(request, pk, operation):
    task = get_object_or_404(
        Assignment.objects.select_for_update(),
        pk=pk,
        team__event=request.member.event,
        staff__event=request.member.event,
    )
    if operation == "remove":
        task.active = False
        task.save(update_fields=["active"])
        log(request.member, "Removed reviewer access", task)
        messages.success(request, "Reviewer access removed. Previous reviews are preserved.")
    elif operation == "reopen":
        score = get_object_or_404(Evaluation, assignment=task, submitted_at__isnull=False)
        score.submitted_at = None
        score.version += 1
        score.save(update_fields=["submitted_at", "version"])
        log(request.member, "Reopened evaluation", task)
        messages.success(request, "Score returned to draft. It no longer contributes to results.")
    else:
        raise PermissionDenied
    return redirect("team", pk=task.team_id)
