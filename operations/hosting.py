"""Keep password hashing from consuming all request threads on small instances."""

from threading import BoundedSemaphore

from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from .guard import retry


@never_cache
@require_safe
def health(request):
    request.get_host()
    return HttpResponse(status=204)


class CapacityMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
        limit = getattr(settings, "SHASTHRA_AUTH_CAPACITY", 0)
        self.slots = BoundedSemaphore(limit) if limit else None

    def __call__(self, request):
        if getattr(settings, "SHASTHRA_STAFF_GATE", False) and request.path.startswith("/manage/"):
            if request.path == "/manage/login/" or not request.user.is_authenticated:
                return redirect("sign_in", kind="staff")
        if (
            self.slots
            and request.method == "POST"
            and request.path
            in (
                "/login/team/",
                "/login/staff/",
                "/register/",
                "/google/register/",
                "/google/team/",
                "/google/staff/",
                "/google/link/",
            )
        ):
            if not self.slots.acquire(blocking=False):
                return retry(
                    request, "Sign-in is busy. Wait a few seconds, then try again.", seconds=10
                )
            try:
                return self.get_response(request)
            finally:
                self.slots.release()
        return self.get_response(request)
