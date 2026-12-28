from functools import wraps

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.cache import never_cache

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
    return {
        "member": getattr(request, "member", None),
        "gate": getattr(request, "gate", None),
        "my_team": getattr(request, "my_team", None),
        "demo": local_demo(request),
    }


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
            if not m or m.role not in (roles or Membership.Role.values):
                raise PermissionDenied
            if m.event.is_demo and not local_demo(request):
                raise PermissionDenied
            request.member = m
            request.gate = get_object_or_404(
                Checkpoint.objects.select_related("event"), event=m.event
            )
            return view(request, *args, **kwargs)

        return wrapped

    return decorate


def portal(view):
    """Resolve identity from the signed-in user and configured event on each request."""

    @never_cache
    @login_required
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        event = current_event(request)
        request.my_team = Team.objects.filter(event=event, login_user=request.user).first()
        request.member = (
            Membership.objects.filter(event=event, user=request.user)
            .select_related("event")
            .first()
        )
        if bool(request.member) == bool(request.my_team):
            raise PermissionDenied
        request.gate = get_object_or_404(Checkpoint.objects.select_related("event"), event=event)
        return view(request, *args, **kwargs)

    return wrapped
