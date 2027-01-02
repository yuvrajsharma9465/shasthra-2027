"""Short-lived public certificate cache for the Google Auth transport."""

import re
from threading import Lock
from time import monotonic

from google.auth.exceptions import TransportError
from google.auth.transport.requests import Request

_lock = Lock()
_public = None
_retry_at = 0.0


def certificates(url, method="GET"):
    """Share only Google's public verification certificates, never ID tokens."""
    global _public, _retry_at
    if method != "GET" or url != "https://www.googleapis.com/oauth2/v1/certs":
        return Request()(url, method=method, timeout=5)
    with _lock:
        if _public and _public[0] > monotonic():
            return _public[1]
        if _retry_at > monotonic():
            raise TransportError("Google verification temporarily unavailable.")
        try:
            response = Request()(url, method=method, timeout=5)
            if response.status != 200:
                raise TransportError("Google public certificates unavailable.")
        except TransportError:
            # Avoid serial timeouts for callers waiting behind one failed refresh.
            _retry_at = monotonic() + 5
            raise
        policy = response.headers.get("Cache-Control", "").lower()
        lifetime = re.search(r"(?:^|,\s*)max-age=(\d+)", policy)
        if (
            response.status == 200
            and lifetime
            and "no-cache" not in policy
            and "no-store" not in policy
        ):
            age = int(response.headers.get("Age", 0))
            ttl = min(3600, int(lifetime[1]) - age)
            if ttl > 0:
                _public = (monotonic() + ttl, response)
        return response
