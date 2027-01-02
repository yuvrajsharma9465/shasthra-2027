from functools import wraps

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.cache import never_cache

from .guard import denied, retry
from .models import Checkpoint, Event, Membership, Team


def local_demo(request):
    return (
        settings.DEMO and settings.DEBUG and request.META.get("REMOTE_ADDR") in ("127.0.0.1", "::1")
    )


def current_event(request):
    event = get_object_or_404(Event, slug=settings.EVENT_SLUG, active=True)
    if event.is_demo and not local_demo(request):
        raise Http404
    return event


def context(request):
    data = {
        "member": getattr(request, "member", None),
        "gate": getattr(request, "gate", None),
        "my_team": getattr(request, "my_team", None),
        "demo": local_demo(request),
    }
    if request.method == "GET" and (data["member"] or data["my_team"]):
        from .live import revision

        data["live_state"] = revision(request)
        if (
            data["member"]
            and data["member"].role in ("mentor", "coordinator")
            and request.resolver_match
            and request.resolver_match.url_name in ("dashboard", "roll_call")
        ):
            from .rooms import visible_rooms

            data["my_rooms"] = visible_rooms(data["member"])
    return data


def account_limit(request, scope):
    try:
        if request.method == "POST":
            return denied(
                request, "write:" + scope, request.user.pk, 60 if scope == "coordinator" else 30
            )
        if request.path == "/live/":
            return denied(request, "live", request.user.pk, 36 if scope == "participant" else 12)
        return denied(request, "read", request.user.pk, 240)
    except Exception:
        return retry(
            request, "Traffic protection is temporarily unavailable.", status=503, seconds=15
        )


def valid_staff_session(request, member):
    # Deleting membership rotates this value. Restoring it must never revive
    # earlier browser cookies, even when using a shared database session cache.
    return not member.access_version or request.session.get("staff_access_version") == str(
        member.access_version
    )


def staff(*roles):
    def decorate(view):
        @never_cache
        @login_required
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            m = (
                Membership.objects.select_related("event")
                .filter(user=request.user, event__slug=settings.EVENT_SLUG, event__active=True)
                .first()
            )
            if (
                not m
                and view.__name__ == "dashboard"
                and Team.objects.filter(
                    login_user=request.user, event__slug=settings.EVENT_SLUG
                ).exists()
            ):
                return redirect("team_space")
            if (
                not m
                or not valid_staff_session(request, m)
                or m.role not in (roles or Membership.Role.values)
            ):
                raise PermissionDenied
            if m.event.is_demo and not local_demo(request):
                raise PermissionDenied
            request.member = m
            request.gate = get_object_or_404(
                Checkpoint.objects.select_related("event"), event=m.event
            )
            blocked = account_limit(request, m.role)
            return blocked if blocked else view(request, *args, **kwargs)

        return wrapped

    return decorate


def portal(view):
    """Resolve identity from the signed-in user and configured event on each request."""

    @never_cache
    @login_required
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        request.gate = get_object_or_404(
            Checkpoint.objects.select_related("event"),
            event__slug=settings.EVENT_SLUG,
            event__active=True,
        )
        event = request.gate.event
        if event.is_demo and not local_demo(request):
            raise Http404
        request.my_team = Team.objects.filter(event=event, login_user=request.user).first()
        request.member = (
            Membership.objects.filter(event=event, user=request.user)
            .select_related("event")
            .first()
        )
        if request.member and not valid_staff_session(request, request.member):
            raise PermissionDenied
        if bool(request.member) == bool(request.my_team):
            raise PermissionDenied
        blocked = account_limit(request, request.member.role if request.member else "participant")
        return blocked if blocked else view(request, *args, **kwargs)

    return wrapped
