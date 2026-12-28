"""Public entrance, local and Google authentication, team workspace and private downloads."""

import secrets
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login, update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm, SetPasswordForm
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods, require_POST

from .access import current_event, portal
from .models import Evaluation, Event, GoogleIdentity, Membership, Participant, Team
from .portal_forms import JoinForm, LoginForm, ProjectForm
from .services import log
from .team_mail import mail_enabled, send_invitation, set_invitation

User = get_user_model()


def home(user, event):
    if not user.is_authenticated or not user.is_active:
        return None
    role = Membership.objects.filter(event=event, user=user).values_list("role", flat=True).first()
    if role:
        return "roll_call" if role == "coordinator" else "dashboard"
    if Team.objects.filter(event=event, login_user=user).exists():
        return "team_space"
    return None


def sign_in_target(user, event, kind):
    target = home(user, event)
    allowed = ("dashboard", "roll_call") if kind == "staff" else ("team_space",)
    return target if target in allowed else None


def limit(request, name, maximum):
    key = f"s27:{name}:{request.META.get('REMOTE_ADDR', '')}"
    if cache.add(key, 1, timeout=60):
        return False
    try:
        return cache.incr(key) > maximum
    except ValueError:
        return False


def google_context(request, event, purpose):
    client_id = settings.GOOGLE_CLIENT_ID or event.google_client_id
    if not client_id:
        return {}
    nonce = secrets.token_urlsafe(32)
    request.session["google_" + purpose] = nonce
    return {"google_id": client_id, "nonce": nonce, "purpose": purpose}


@never_cache
def welcome(request):
    event = current_event(request)
    destination = home(request.user, event)
    if destination:
        return redirect(destination)
    return render(request, "login.html", {"event": event, "title": "Welcome"})


@sensitive_post_parameters("password")
@never_cache
@require_http_methods(["GET", "POST"])
def sign_in(request, kind):
    event = current_event(request)
    if kind not in ("staff", "team"):
        raise Http404
    destination = home(request.user, event)
    if destination:
        return redirect(destination)
    form = LoginForm(kind, request.POST if request.method == "POST" else None)
    if form.is_valid():
        if limit(request, "login", 40):
            form.add_error(None, "Too many attempts. Please wait a minute and try again.")
        else:
            name = form.cleaned_data["username"]
            if kind == "team":
                # Internal account names are never accepted as team names.
                name = Team.objects.filter(event=event, name=name).values_list(
                    "login_user__username", flat=True
                ).first() or "missing-" + secrets.token_hex(20)
            user = authenticate(request, username=name, password=form.cleaned_data["password"])
            target = sign_in_target(user, event, kind) if user else None
            if target == "team_space":
                team = Team.objects.get(event=event, login_user=user)
                if team.temporary_until:
                    if team.password_expired:
                        messages.error(
                            request,
                            "Temporary password expired. Ask the organiser to send a new one.",
                        )
                        return redirect("sign_in", kind="team")
                    request.session.cycle_key()
                    request.session["activate_team"] = {
                        "id": team.pk,
                        "proof": user.get_session_auth_hash(),
                        "expires": timezone.now().timestamp() + 900,
                    }
                    return redirect("activate_team")
            if target:
                login(request, user)
                return redirect(target)
            form.add_error(
                None,
                "Sign-in failed. Check your team name and private Team ID."
                if kind == "team"
                else "Sign-in failed. Check your staff username and password.",
            )
    return render(
        request,
        "login.html",
        {
            "event": event,
            "title": "Participant login" if kind == "team" else "Staff login",
            "kind": kind,
            "form": form,
            **google_context(request, event, kind),
        },
    )


@never_cache
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
def activate_team(request):
    event = current_event(request)
    proof = request.session.get("activate_team", {})
    if request.user.is_authenticated:
        return redirect("login")
    with transaction.atomic():
        team = (
            Team.objects.select_for_update()
            .filter(
                pk=proof.get("id"),
                event=event,
                login_user__is_active=True,
                temporary_until__gt=timezone.now(),
            )
            .first()
        )
        if (
            not team
            or proof.get("expires", 0) <= timezone.now().timestamp()
            or not secrets.compare_digest(
                proof.get("proof", ""), team.login_user.get_session_auth_hash()
            )
        ):
            request.session.pop("activate_team", None)
            messages.error(request, "Please sign in again with your latest team credentials.")
            return redirect("sign_in", kind="team")
        user = team.login_user
        form = SetPasswordForm(user, request.POST if request.method == "POST" else None)
        form.fields["new_password1"].label = "New private Team ID"
        form.fields["new_password2"].label = "Confirm private Team ID"
        form.fields[
            "new_password1"
        ].help_text = "Choose a unique password of at least 12 characters."
        if form.is_valid():
            new_id = form.cleaned_data["new_password1"]
            if len(new_id) < 12 or user.check_password(new_id):
                form.add_error(
                    "new_password1", "Choose a different password with at least 12 characters."
                )
            else:
                form.save()
                team.temporary_until = None
                team.mail_status = Team.MailStatus.USED
                team.save(update_fields=["temporary_until", "mail_status"])
                request.session.pop("activate_team", None)
                login(request, user)
                messages.success(
                    request, "Account activated. Use your new private Team ID next time."
                )
                return redirect("team_space")
    return render(
        request,
        "login.html",
        {"event": event, "title": "Activate team", "kind": "activate", "form": form, "team": team},
    )


def create_team_user(team, email="", secret=None):
    secret = secret or "S27-" + secrets.token_urlsafe(16)
    team.login_user = User.objects.create_user(
        username="s27_team_" + secrets.token_hex(16), email=email, password=secret
    )
    team.save(update_fields=["login_user"])
    return secret


@never_cache
@require_http_methods(["GET", "POST"])
def join(request):
    event = current_event(request)
    destination = home(request.user, event)
    if destination:
        return redirect(destination)
    form = JoinForm(request.POST if request.method == "POST" else None)
    if event.registration_open and form.is_valid():
        data = form.cleaned_data
        if limit(request, "register", 15):
            form.add_error(None, "Please wait a minute before registering another team.")
        else:
            try:
                with transaction.atomic():
                    locked = Event.objects.select_for_update().get(pk=event.pk, active=True)
                    if not locked.registration_open:
                        raise PermissionDenied
                    if Team.objects.filter(event=event, name__iexact=data["name"]).exists():
                        form.add_error(
                            "name",
                            "This team already exists. Use participant login or contact the organiser.",
                        )
                    else:
                        team = Team.objects.create(
                            event=event, name=data["name"], track=data["track"]
                        )
                        secret = create_team_user(team, data["email"])
                        if mail_enabled(event):
                            set_invitation(team, True)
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
                if not form.errors:
                    if team.temporary_until:
                        accepted = send_invitation(team, secret)
                        return render(
                            request,
                            "invitation.html",
                            {"title": "Team registered", "accepted": accepted, "team": team},
                        )
                    login(request, team.login_user)
                    return render(
                        request,
                        "issued.html",
                        {
                            "title": "Team registered",
                            "issued_team": team,
                            "secret": secret,
                        },
                    )
            except IntegrityError:
                form.add_error(None, "Could not register this team. Check the name and try again.")
    return render(
        request,
        "login.html",
        {
            "title": "Register a team",
            "kind": "join",
            "form": form,
            "event": event,
            "email_enabled": mail_enabled(event),
        },
    )


@never_cache
@sensitive_post_parameters("credential", "current_password")
@require_POST
def google(request, purpose):
    from google.auth.exceptions import GoogleAuthError
    from google.auth.transport.requests import Request
    from google.oauth2.id_token import verify_oauth2_token

    event = current_event(request)
    client_id = settings.GOOGLE_CLIENT_ID or event.google_client_id
    if purpose not in ("team", "staff", "link") or not client_id:
        raise Http404
    linking = purpose == "link"
    destination = home(request.user, event)
    if linking != bool(destination):
        raise PermissionDenied
    if limit(request, "google", 40):
        raise PermissionDenied
    fallback = redirect("profile") if linking else redirect("sign_in", kind=purpose)
    nonce = request.session.pop("google_" + purpose, "")
    try:
        if not nonce:
            raise ValueError
        claims = verify_oauth2_token(request.POST.get("credential", ""), Request(), client_id)
        if (
            claims.get("nonce") != nonce
            or claims.get("email_verified") is not True
            or not claims.get("sub")
            or not claims.get("email")
        ):
            raise ValueError
    except (GoogleAuthError, ValueError, TypeError):
        messages.error(request, "Google sign-in could not be verified. Please try again.")
        return fallback
    if linking:
        if not request.user.check_password(request.POST.get("current_password", "")):
            messages.error(request, "Enter your current password or Team ID before linking Google.")
            return fallback
        try:
            GoogleIdentity.objects.create(
                user=request.user, subject=claims["sub"], email=claims["email"]
            )
            messages.success(request, "Google sign-in connected.")
        except IntegrityError:
            messages.error(request, "This Google account or profile is already connected.")
        return fallback
    identity = GoogleIdentity.objects.select_related("user").filter(subject=claims["sub"]).first()
    expected = sign_in_target(identity.user, event, purpose) if identity else None
    if not expected:
        messages.error(
            request, "Sign in with your credentials first, then connect Google in My account."
        )
        return fallback
    login(request, identity.user)
    return redirect(expected)


@portal
@sensitive_post_parameters()
def profile(request):
    team = request.my_team
    if request.method == "POST" and request.POST.get("action") == "unlink":
        GoogleIdentity.objects.filter(user=request.user).delete()
        messages.success(request, "Google account disconnected.")
        return redirect("profile")
    form = None
    if not team:
        form = PasswordChangeForm(request.user, request.POST if request.method == "POST" else None)
        if form.is_valid():
            user = form.save()
            update_session_auth_hash(request, user)
            messages.success(request, "Password changed.")
            return redirect("profile")
    return render(
        request,
        "profile.html",
        {
            "title": "My account",
            "nav": "profile",
            "form": form,
            **google_context(request, request.gate.event, "link"),
        },
    )


def graded(team):
    return Evaluation.objects.filter(assignment__team=team, submitted_at__isnull=False).exists()


@portal
def team_space(request):
    if not request.my_team:
        raise PermissionDenied
    team = request.my_team
    return render(
        request,
        "participant.html",
        {
            "title": team.name,
            "nav": "workspace",
            "item": team,
            "participants": team.members.filter(event=team.event).order_by("pk"),
            "mentors": team.assignments.filter(
                active=True,
                staff__role="mentor",
                staff__event=team.event,
                staff__user__is_active=True,
            ).select_related("staff__user"),
            "graded": graded(team),
        },
    )


@portal
@require_http_methods(["GET", "POST"])
def project(request, pk):
    admin = request.member and request.member.role == "admin"
    if not admin and (not request.my_team or request.my_team.pk != pk):
        raise PermissionDenied
    with transaction.atomic():
        item = get_object_or_404(Team.objects.select_for_update(), pk=pk, event=request.gate.event)
        if not admin and (not request.gate.event.submissions_open or graded(item)):
            raise PermissionDenied
        form = ProjectForm(
            request.POST if request.method == "POST" else None,
            request.FILES if request.method == "POST" else None,
            instance=item,
        )
        if form.is_valid():
            item.submitted_at = timezone.now()
            form.save()
            if admin:
                log(request.member, "Edited project", item.name)
            messages.success(request, "Project saved and available to your assigned reviewers.")
            return redirect("team", pk=pk) if admin else redirect("team_space")
    return render(
        request,
        "project.html",
        {
            "title": "Submit project" if not item.project else "Update project",
            "nav": "teams" if admin else "submission",
            "form": form,
            "item": item,
        },
    )


@portal
def project_file(request, pk):
    team = get_object_or_404(Team, pk=pk, event=request.gate.event)
    m = request.member
    allowed = request.my_team == team or (
        m
        and (
            m.role == "admin"
            or (
                m.role in ("mentor", "judge")
                and team.assignments.filter(staff=m, active=True).exists()
            )
        )
    )
    if not allowed or not team.project_file:
        raise Http404
    suffix = Path(team.project_file.name).suffix.lower()
    try:
        response = FileResponse(
            team.project_file.open("rb"),
            as_attachment=True,
            filename=f"shasthra-project-{team.pk}{suffix}",
            content_type="application/octet-stream",
        )
    except FileNotFoundError:
        raise Http404
    response["X-Content-Type-Options"] = "nosniff"
    return response
