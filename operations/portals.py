"""Public entrance, local and Google authentication, team workspace and private downloads."""

import secrets
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login, update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.hashers import make_password
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods, require_POST

from . import staff_google
from .access import current_event, portal, valid_staff_session
from .guard import client_ip, denied, exceeded, retry
from .leader import (
    LEADER,
    PENDING,
    account_taken,
    is_leader,
    register,
    registration_leader,
    remember_leader,
    team_user,
)
from .models import Evaluation, GoogleIdentity, Membership, Room, Team
from .portal_forms import JoinForm, LoginForm, ProjectForm
from .services import log

User = get_user_model()


def home(user, event, request=None):
    if not user.is_authenticated or not user.is_active:
        return None
    member = Membership.objects.filter(event=event, user=user).first()
    if member:
        if request is not None and not valid_staff_session(request, member):
            return None
        return "roll_call" if member.role == "coordinator" else "dashboard"
    if Team.objects.filter(event=event, login_user=user).exists():
        return "team_space"
    return None


def sign_in_target(user, event, kind):
    target = home(user, event)
    allowed = ("dashboard", "roll_call") if kind == "staff" else ("team_space",)
    return target if target in allowed else None


def limit(request, name, maximum):
    # Broad IP ceiling and per-browser registration budget. Never cap all participants at five.
    return exceeded(
        name + "-ip",
        client_ip(request),
        max(getattr(settings, "CAMPUS_POST_CEILING", 1800), maximum),
    )


def participant_session(request, user, target, identity=None):
    stamp = None
    if target != "team_space":
        member = Membership.objects.filter(
            user=user, event__slug=settings.EVENT_SLUG, event__active=True
        ).first()
        if member is None:
            raise PermissionDenied
        stamp = member.access_version
    login(request, user)
    request.session["staff_access_version"] = str(stamp) if stamp else ""
    request.session.pop(PENDING, None)
    request.session.pop(LEADER, None)
    if identity and target == "team_space":
        request.session[LEADER] = identity.pk
    request.session.set_expiry(
        settings.PARTICIPANT_SESSION_AGE if target == "team_space" else settings.SESSION_COOKIE_AGE
    )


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
    destination = home(request.user, event, request)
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
    destination = home(request.user, event, request)
    if destination:
        return redirect(destination)
    form = LoginForm(kind, request.POST if request.method == "POST" else None)
    if form.is_valid():
        if limit(request, "login", 1800):
            form.add_error(None, "Too many attempts. Please wait a minute and try again.")
        else:
            name = form.cleaned_data["username"]
            identity = f"{kind}:{name.casefold()}"
            if exceeded("login-attempt", identity, 20):
                return retry(
                    request, "Too many sign-in attempts for this account. Retry after one minute."
                )
            if exceeded("login-failure", identity, 5, consume=False):
                return retry(
                    request, "Too many failed sign-ins for this account. Retry after one minute."
                )

            if kind == "team":
                name = team_user(event, name) or "missing-" + secrets.token_hex(20)
            user = authenticate(request, username=name, password=form.cleaned_data["password"])
            target = sign_in_target(user, event, kind) if user else None
            if target == "team_space":
                team = Team.objects.get(event=event, login_user=user)
                if team.temporary_until:
                    # Only a still-valid legacy invitation may become permanent.
                    # Never reactivate an expired or superseded password.
                    upgraded = Team.objects.filter(
                        pk=team.pk,
                        login_user=user,
                        login_user__password=user.password,
                        temporary_until__gt=timezone.now(),
                    ).update(temporary_until=None, mail_status=Team.MailStatus.USED)
                    if not upgraded:
                        messages.error(request, "Ask the organiser for a new team password.")
                        return redirect("sign_in", kind="team")
                request.session.pop("activate_team", None)
            if target:
                participant_session(request, user, target)
                return redirect(target)
            exceeded("login-failure", identity, 5)
            form.add_error(
                None,
                "Sign-in failed. Check your team username and password."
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
    """Redirect old activation tabs without accepting an old proof or changing a password."""
    request.session.pop("activate_team", None)
    return redirect("sign_in", kind="team")


def create_team_user(team, email="", secret=None):
    secret = secret or "S27-" + secrets.token_urlsafe(16)
    team.login_user = User.objects.create(
        username="s27_team_" + secrets.token_hex(16),
        email=email,
        password=make_password(secret),
    )
    team.save(update_fields=["login_user"])
    return secret


@never_cache
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
def join(request):
    event = current_event(request)
    destination = home(request.user, event, request)
    if destination:
        return redirect(destination)
    context = {"event": event, "title": "Register a team", "kind": "join"}
    if not event.registration_open:
        request.session.pop(PENDING, None)
        return render(request, "login.html", context)
    if request.method == "POST" and request.POST.get("change_account"):
        request.session.pop(PENDING, None)
        request.session.pop("google_register", None)
        return redirect("join")
    leader = registration_leader(request, event)
    if not leader:
        if request.method == "POST":
            messages.error(request, "Verify your Google account again before creating a team.")
        context.update(google_context(request, event, "register"))
        return render(request, "login.html", context)
    form = JoinForm(
        request.POST if request.method == "POST" else None, leader_email=leader["email"]
    )
    if request.method == "POST":
        if exceeded("registration-session", request.session.session_key, 10):
            return retry(request, "Please wait a minute and try again.")
        if form.is_valid():
            if exceeded("registration-subject", leader["subject"], 10, 600):
                return retry(request, "Please wait before trying again.", seconds=600)
            try:
                identity = register(event, leader, form.cleaned_data)
            except ValidationError as error:
                form.add_error(None, error)
            except IntegrityError:
                form.add_error(
                    None,
                    "That team, username or Google account is already registered. Check your details or sign in.",
                )
            else:
                participant_session(request, identity.user, "team_space", identity)
                messages.success(
                    request,
                    "Team registered. Share only the team username and team password privately with members.",
                )
                return redirect("team_space")
    context.update(form=form, leader_email=leader["email"], registration_proof=leader["proof"])
    return render(request, "login.html", context)


@never_cache
@sensitive_post_parameters()
@require_POST
def google(request, purpose):
    from google.auth.exceptions import GoogleAuthError
    from google.oauth2.id_token import verify_oauth2_token

    from .google_keys import certificates

    event = current_event(request)
    client_id = settings.GOOGLE_CLIENT_ID or event.google_client_id
    if purpose not in ("team", "staff", "link", "register") or not client_id:
        raise Http404
    linking = purpose == "link"
    destination = home(request.user, event, request)
    if linking != bool(destination) or (linking and staff_google.managed(request.user, event)):
        raise PermissionDenied
    if purpose == "register" and not event.registration_open:
        return redirect("join")
    if limit(request, "google", 1800):
        return retry(request)
    if purpose == "register":
        fallback = redirect("join")
        request.session.pop(PENDING, None)
    else:
        fallback = redirect("profile") if linking else redirect("sign_in", kind=purpose)
    nonce = request.session.pop("google_" + purpose, "")
    try:
        token = request.POST.get("credential", "")
        if not nonce or not token or len(token) > 16384:
            raise ValueError
        claims = verify_oauth2_token(token, certificates, client_id)
        if (
            claims.get("nonce") != nonce
            or claims.get("email_verified") is not True
            or not isinstance(claims.get("sub"), str)
            or not 0 < len(claims["sub"]) <= 255
            or not isinstance(claims.get("email"), str)
            or len(claims["email"]) > 254
        ):
            raise ValueError
        validate_email(claims["email"])
        if purpose == "register" and (
            not isinstance(claims.get("exp"), (int, float))
            or claims["exp"] <= timezone.now().timestamp()
        ):
            raise ValueError
    except (GoogleAuthError, ValueError, TypeError, ValidationError, KeyError):
        messages.error(request, "Google sign-in could not be verified. Please try again.")
        return fallback
    if purpose == "register":
        if account_taken({"subject": claims["sub"], "email": claims["email"]}):
            messages.error(
                request,
                "This Google account already has access. Sign in with the right role or choose a different account.",
            )
            return fallback
        remember_leader(request, event, client_id, claims)
        return fallback
    if linking:
        if destination == "team_space":
            # The shared password alone never grants ownership of a team.
            if (
                not request.user.email
                or request.user.email.casefold() != claims["email"].casefold()
                or not (claims["email"].lower().endswith("@gmail.com") or claims.get("hd"))
            ):
                messages.error(
                    request, "Use the team lead’s confirmed Google email or contact the organiser."
                )
                return fallback
        if not request.user.check_password(request.POST.get("current_password", "")):
            messages.error(request, "Enter your current password before linking Google.")
            return fallback
        try:
            with transaction.atomic():
                staff_google.lock_address(claims["email"])
                user = User.objects.select_for_update().get(pk=request.user.pk)
                if (
                    staff_google.managed(user, event)
                    or not user.is_active
                    or user.password != request.user.password
                    or staff_google.reserved(claims["email"], user.pk)
                ):
                    messages.error(
                        request, "This Google account cannot be connected. Contact the organiser."
                    )
                    return fallback
                identity = GoogleIdentity.objects.create(
                    user=request.user, subject=claims["sub"], email=claims["email"]
                )
            if destination == "team_space":
                request.session[LEADER] = identity.pk
            messages.success(request, "Google sign-in connected.")
        except IntegrityError:
            messages.error(request, "This Google account or profile is already connected.")
        return fallback
    if purpose == "staff":
        try:
            identity = staff_google.staff_identity(event, claims)
        except IntegrityError:
            identity = None
    else:
        identity = (
            GoogleIdentity.objects.select_related("user").filter(subject=claims["sub"]).first()
        )
    target = sign_in_target(identity.user, event, purpose) if identity else None
    if not target:
        messages.error(
            request,
            "Google access is unavailable for this account. Use the address approved by your organiser."
            if purpose == "staff"
            else "No linked account for this role. Check your sign-in option or use your username and password.",
        )
        return fallback
    participant_session(request, identity.user, target, identity)
    return redirect(target)


@portal
@sensitive_post_parameters()
def profile(request):
    team = request.my_team
    bound = team and GoogleIdentity.objects.filter(user=request.user).exists()
    # Shared credentials never authorise a change to the leader identity.
    direct = bool(request.member and staff_google.managed(request.user, request.gate.event))
    can_manage = (not team or is_leader(request)) and (
        not direct or request.user.has_usable_password()
    )
    if request.method == "POST" and not can_manage:
        raise PermissionDenied
    if request.method == "POST" and request.POST.get("action") == "unlink":
        if team or direct:
            raise PermissionDenied
        GoogleIdentity.objects.filter(user=request.user).delete()
        messages.success(request, "Google account disconnected.")
        return redirect("profile")
    form = (
        PasswordChangeForm(request.user, request.POST if request.method == "POST" else None)
        if can_manage
        else None
    )
    if form and form.is_valid():
        if team and len(form.cleaned_data["new_password1"]) < 12:
            form.add_error("new_password1", "Use at least 12 characters for the team password.")
        else:
            user = form.save()
            update_session_auth_hash(request, user)
            messages.success(request, "Password changed.")
            return redirect("profile")
    context = {
        "title": "My account",
        "nav": "profile",
        "form": form,
        "can_manage": can_manage,
        "direct_google": direct,
        "bound": bound,
    }
    if not direct and not bound and (not team or request.user.email):
        context.update(google_context(request, request.gate.event, "link"))
    return render(request, "profile.html", context)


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
            "seat": Room.objects.filter(event_id=team.event_id, placements__team=team).first(),
            "item": team,
            "participants": team.members.filter(event=team.event).order_by("pk"),
            "mentors": team.assignments.filter(
                active=True,
                staff__role="mentor",
                staff__deleted_at__isnull=True,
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
    if request.method == "POST":
        blocked = denied(request, "project", request.user.pk, 10)
        if blocked:
            return blocked
    with transaction.atomic():
        query = Team.objects.select_for_update() if request.method == "POST" else Team.objects.all()
        item = get_object_or_404(query, pk=pk, event=request.gate.event)
        if not admin and (not request.gate.event.submissions_open or graded(item)):
            raise PermissionDenied
        form = ProjectForm(
            request.POST if request.method == "POST" else None,
            request.FILES if request.method == "POST" else None,
            instance=item,
        )
        if request.method == "POST" and request.FILES:
            form.add_error(None, "File uploads are disabled. Submit an HTTPS project link.")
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
