"""Render web service only. Keep the local Windows launcher independent."""

import os
import re
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

hostname = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "").strip().lower()
if not re.fullmatch(r"[a-z0-9][a-z0-9-]*[.]onrender[.]com", hostname):
    raise ImproperlyConfigured("The Render public service hostname is required.")
if not all(
    os.environ.get(k)
    for k in (
        "PGHOST",
        "PGUSER",
        "PGPASSWORD",
        "PGDATABASE",
        "GOOGLE_CLIENT_ID",
        "SHASTHRA_REDIS_URL",
        "DJANGO_SECRET_KEY",
    )
):
    raise ImproperlyConfigured("Check the required private Render environment settings.")
if not re.fullmatch(r"[a-z0-9-]+[.]pooler[.]supabase[.]com", os.environ["PGHOST"]):
    raise ImproperlyConfigured("Expected a Supabase pooler hostname.")
root = Path(__file__).resolve().parent.parent / "deploy" / "supabase-ca.crt"
if not root.is_file():
    raise ImproperlyConfigured("Supabase TLS root certificate missing.")
os.environ.update(
    SHASTHRA_DEBUG="0",
    SHASTHRA_DEMO="0",
    SHASTHRA_RATE_LIMIT="1",
    SHASTHRA_DB_POOL_MODE="transaction",
    SHASTHRA_CONN_MAX_AGE="25",
    DJANGO_ALLOWED_HOSTS=hostname,
    SHASTHRA_CSRF_ORIGINS="https://" + hostname,
    SHASTHRA_TRUST_PROXY="1",
    SHASTHRA_PROXY_PEERS="",
    SHASTHRA_HSTS_SECONDS="3600",
    PGSSLMODE="verify-full",
    PGSSLROOTCERT=str(root),
)
from .settings import *  # noqa: E402,F403

DATABASES["default"]["OPTIONS"]["sslrootcert"] = str(root)  # noqa: F405
SECURE_REDIRECT_EXEMPT = [r"^healthz/$"]
SESSION_COOKIE_NAME = "__Host-s27_event_session"
CSRF_COOKIE_NAME = "__Host-s27_csrf"
SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SHASTHRA_AUTH_CAPACITY = 2
# Closed to anonymous visitors. Owners sign in through the staff portal first.
SHASTHRA_STAFF_GATE = True
MIDDLEWARE = [*MIDDLEWARE, "operations.hosting.CapacityMiddleware"]  # noqa: F405

# Treat a campus or shared ingress as a coarse bucket only. Keep per-account limits.
CAMPUS_POST_CEILING = 3000
TEAM_REVISION_TTL = 20
