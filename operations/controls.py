"""Account and event administration, scoped to the signed-in administrator's event."""

import secrets

from django.contrib import messages
from django.contrib.auth import get_user_model, update_session_auth_hash
from django.contrib.sessions.models import Session
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods, require_POST

from .access import staff
from .models import Assignment, Evaluation, GoogleIdentity, Membership, Team
from .portal_forms import EventForm, GateForm, StaffForm, TeamAccessForm
from .portals import create_team_user
from .services import log
from .team_mail import mail_enabled, send_invitation, set_invitation
from .views import page, paginate

User = get_user_model()


def expire_sessions(user):
    # Only used on an administrative access change, never on normal page loads.
    for session in Session.objects.filter(expire_date__gt=timezone.now()).iterator():
        if session.get_decoded().get("_auth_user_id") == str(user.pk):
            session.delete()


@staff("admin")
def accounts(request):
    event = request.member.event
    q = request.GET.get("q", "").strip()[:100]
    scope = request.GET.get("role", "")
    delivery = request.GET.get("delivery", "")
    if scope == "participant":
        rows = (
            Team.objects.filter(event=event)
            .select_related("login_user__google_identity")
            .order_by("name")
        )
        if delivery == "attention":
            rows = rows.filter(
                Q(mail_status=Team.MailStatus.FAILED) | Q(temporary_until__lte=timezone.now())
            )
        if q:
            rows = rows.filter(Q(name__icontains=q) | Q(login_user__email__icontains=q))
    else:
        rows = (
            Membership.objects.filter(event=event)
            .select_related("user__google_identity")
            .order_by("role", "user__username")
        )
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
        delivery=delivery,
        email_enabled=mail_enabled(event),
        **paginate(request, rows),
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
        item.user.membership_set.exclude(event=actor.event).exists()
        or (item.user != request.user and (item.user.is_superuser or item.user.is_staff))
    ):
        raise PermissionDenied
    form = StaffForm(actor, item, request.POST if request.method == "POST" else None)
    if form.is_valid():
        data = form.cleaned_data
        try:
            with transaction.atomic():
                user = User.objects.select_for_update().get(pk=item.user_id) if item else User()
                for field in ("username", "first_name", "last_name", "email"):
                    setattr(user, field, data[field])
                user.is_active = data["active"]
                if data.get("password"):
                    user.set_password(data["password"])
                user.save()
                if item:
                    item = Membership.objects.select_for_update().get(pk=pk, event=actor.event)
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
    with transaction.atomic():
        team = get_object_or_404(Team.objects.select_for_update(), pk=pk, event=actor.event)
        form = TeamAccessForm(
            team,
            request.POST if request.method == "POST" else None,
            email_enabled=mail_enabled(actor.event),
        )
        if form.is_valid():
            data = form.cleaned_data
            secret = data.get("team_id") or None
            if not team.login_user_id:
                secret = create_team_user(team, data["email"], secret)
            elif data.get("issue"):
                secret = "S27-" + secrets.token_urlsafe(16)
            user = team.login_user
            if secret:
                set_invitation(team, bool(data.get("send_email")))
            elif user.email != data["email"] or not data["active"]:
                if team.temporary_until:
                    user.set_unusable_password()
                set_invitation(team, False)
            if secret or data.get("unlink"):
                GoogleIdentity.objects.filter(user=user).delete()
            if secret and not user.check_password(secret):
                user.set_password(secret)
            user.is_active = data["active"]
            user.email = data["email"]
            user.save()
            expire_sessions(user)
            log(actor, "Issued new Team ID" if secret else "Updated team access", team.name)
    if form.is_valid():
        if secret and data.get("send_email"):
            if send_invitation(team, secret):
                messages.success(request, f"Temporary password sent to {user.email}.")
            else:
                messages.error(
                    request,
                    "Email delivery failed. Check the address and mail settings, then issue a new password.",
                )
            return redirect("team_access", pk=pk)
        if secret:
            return render(
                request,
                "issued.html",
                {
                    "title": "Team ID issued",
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
        email_enabled=mail_enabled(actor.event),
        action="Save access" if team.login_user_id else "Issue Team ID",
    )


@staff("admin")
@require_http_methods(["GET", "POST"])
def settings_view(request):
    data = request.POST if request.method == "POST" else None
    form = EventForm(data, instance=request.member.event)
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
        email_enabled=mail_enabled(request.member.event),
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
