"""Bound request work. Never trust unverified forwarding headers."""

import ipaddress
import logging
import time

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import RequestDataTooBig
from django.db import InterfaceError, OperationalError
from django.http import HttpResponse, JsonResponse
from django.utils.cache import add_never_cache_headers
from django.utils.crypto import salted_hmac
from redis.exceptions import RedisError

logger = logging.getLogger("shasthra.capacity")


def client_ip(request):
    remote = request.META.get("REMOTE_ADDR", "")
    if remote in settings.SHASTHRA_PROXY_PEERS:
        remote = request.META.get("HTTP_X_REAL_IP", remote)
    try:
        addr = ipaddress.ip_address(remote)
        # Aggregate IPv6 rotating interface IDs.
        return (
            str(ipaddress.ip_network(f"{addr}/64", strict=False))
            if addr.version == 6
            else str(addr)
        )
    except ValueError:
        return "unknown"


def key(scope, identity, seconds):
    fingerprint = salted_hmac("shasthra.rate", str(identity)).hexdigest()
    return f"limit:{scope}:{int(time.time()) // seconds}:{fingerprint}"


class LimiterUnavailable(Exception):
    pass


def exceeded(scope, identity, maximum, seconds=60, *, consume=True):
    try:
        return _exceeded(scope, identity, maximum, seconds, consume=consume)
    except Exception as exc:
        raise LimiterUnavailable from exc


def _exceeded(scope, identity, maximum, seconds=60, *, consume=True):
    """Atomic add/increment in Redis or the single-process development cache."""
    if not settings.SHASTHRA_RATE_LIMIT:
        return False
    k = key(scope, identity, seconds)
    if not consume:
        return (cache.get(k) or 0) >= maximum
    if cache.add(k, 1, timeout=seconds + 2):
        return False
    try:
        return cache.incr(k) > maximum
    except ValueError:
        return not cache.add(k, 1, timeout=seconds + 2)


def retry(request, message="Too many requests. Please retry shortly.", status=429, seconds=60):
    if (
        request.path.startswith("/live/")
        or "application/json" in request.headers.get("Accept", "")
        or request.GET.get("status")
    ):
        response = JsonResponse({"error": message}, status=status)
    elif request.path == "/attendance/manual/" and request.method == "POST":
        response = JsonResponse({"error": message}, status=status)
    else:
        response = HttpResponse(
            "<!doctype html><meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<title>Shasthra 2027</title><style>body{font:16px system-ui;background:#151521;color:#eee;"
            "padding:48px;max-width:650px;margin:auto}a{color:#a9c8ff}</style>"
            f"<h1>{'Please wait' if status == 429 else 'Temporarily unavailable' if status == 503 else 'Request too large'}</h1>"
            f"<p>{message}</p><p><a href='/'>Return to portal</a></p>",
            status=status,
        )
    response["Retry-After"] = str(seconds)
    add_never_cache_headers(response)
    return response


def denied(request, scope, identity, maximum, seconds=60):
    if exceeded(scope, identity, maximum, seconds):
        logger.warning("Request throttled scope=%s", scope)
        return retry(request, seconds=seconds)
    return None


class SafetyMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        try:
            size = int(request.META.get("CONTENT_LENGTH") or 0)
        except ValueError:
            return retry(request, "Invalid request length.", status=400)
        max_size = 2_100_000 if request.path == "/participants/import/" else 256 * 1024
        if size > max_size:
            return retry(request, "Use a project link or a smaller import file.", status=413)
        try:
            # Shared campus NAT gets a generous IP budget. Account budgets are enforced in views.
            if request.method == "POST" and request.path.startswith(
                ("/login/", "/register/", "/google/", "/manage/login/")
            ):
                # Google proof and registration are separate steps on a shared campus IP.
                phase = "registration-ip" if request.path == "/register/" else "auth-ip"
                response = denied(
                    request,
                    phase,
                    client_ip(request),
                    getattr(settings, "CAMPUS_POST_CEILING", 1800),
                )
                if response:
                    return response
        except Exception:
            # A failed shared limiter never opens an unrestricted authentication endpoint.
            return retry(
                request, "Traffic protection is temporarily unavailable.", status=503, seconds=15
            )
        response = self.get_response(request)
        if not request.path.startswith("/static/"):
            add_never_cache_headers(response)
        return response

    def process_exception(self, request, exception):
        if isinstance(exception, (LimiterUnavailable, RedisError)):
            return retry(
                request, "Traffic protection is temporarily unavailable.", status=503, seconds=15
            )
        if isinstance(exception, (OperationalError, InterfaceError)):
            return retry(
                request,
                "Connection interrupted. Saved data remains in the database. Verify before retrying.",
                status=503,
                seconds=10,
            )
        if isinstance(exception, RequestDataTooBig):
            return retry(request, "Request too large. Submit a project link.", status=413)
