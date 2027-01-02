"""
Shasthra 2027
Django Backend Configuration

Database: Supabase PostgreSQL / Local SQLite
Authentication: Django + Google Sign-In
"""

import os
import secrets
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

# ============================================================
# 1. BASE CONFIGURATION
# ============================================================

BASE_DIR = Path(__file__).resolve().parent.parent

DEBUG = os.environ.get("SHASTHRA_DEBUG", "1") == "1"

DEMO = DEBUG and os.environ.get("SHASTHRA_DEMO") == "1"

EVENT_SLUG = os.environ.get(
    "SHASTHRA_EVENT",
    "shasthra-2027",
)


# ============================================================
# 2. SECRET KEY
# ============================================================

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY")

if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured("Set DJANGO_SECRET_KEY in the environment.")

    key_file = BASE_DIR / ".local-key"

    if not key_file.exists():
        key_file.write_text(secrets.token_urlsafe(64))
        key_file.chmod(0o600)

    SECRET_KEY = key_file.read_text().strip()


# ============================================================
# 3. ALLOWED HOSTS
# ============================================================

ALLOWED_HOSTS = (
    ["localhost", "127.0.0.1", "[::1]"]
    if DEMO
    else os.environ.get(
        "DJANGO_ALLOWED_HOSTS",
        "localhost,127.0.0.1,[::1]",
    ).split(",")
)


# ============================================================
# 4. INSTALLED APPLICATIONS
# ============================================================

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    # Shasthra application
    "operations",
]


# ============================================================
# 5. MIDDLEWARE
# ============================================================

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]


# ============================================================
# 6. URL AND WSGI CONFIGURATION
# ============================================================

ROOT_URLCONF = "config.urls"

WSGI_APPLICATION = "config.wsgi.application"


# ============================================================
# 7. TEMPLATE CONFIGURATION
# ============================================================

TEMPLATES = [
    {
        "BACKEND": ("django.template.backends.django.DjangoTemplates"),
        "DIRS": [
            BASE_DIR / "templates",
        ],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "operations.access.context",
            ],
        },
    }
]


# ============================================================
# 8. DATABASE CONFIGURATION
# ============================================================

# Supabase PostgreSQL

if os.getenv("PGDATABASE"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ["PGDATABASE"],
            "USER": os.getenv("PGUSER", ""),
            "PASSWORD": os.getenv("PGPASSWORD", ""),
            "HOST": os.getenv("PGHOST", "127.0.0.1"),
            "PORT": os.getenv("PGPORT", "5432"),
            "OPTIONS": {
                "connect_timeout": 5,
            },
        }
    }


# Local development database

elif DEBUG:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": (
                os.getenv("SHASTHRA_DB_FILE")
                or BASE_DIR / ("demo.sqlite3" if DEMO else "dev.sqlite3")
            ),
            "OPTIONS": {
                "timeout": 8,
                "transaction_mode": "IMMEDIATE",
            },
        }
    }


# Production requires PostgreSQL

else:
    raise ImproperlyConfigured("Set PGDATABASE and configure PostgreSQL.")


# ============================================================
# 9. PASSWORD SECURITY
# ============================================================

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": ("django.contrib.auth.password_validation.UserAttributeSimilarityValidator")},
    {"NAME": ("django.contrib.auth.password_validation.MinimumLengthValidator")},
    {"NAME": ("django.contrib.auth.password_validation.CommonPasswordValidator")},
    {"NAME": ("django.contrib.auth.password_validation.NumericPasswordValidator")},
]


# ============================================================
# 10. LANGUAGE AND TIME ZONE
# ============================================================

LANGUAGE_CODE = "en-us"

TIME_ZONE = "Asia/Kolkata"

USE_I18N = True

USE_TZ = True


# ============================================================
# 11. STATIC FILES
# ============================================================

STATIC_URL = "/static/"

STATICFILES_DIRS = [
    BASE_DIR / "static",
]

STATIC_ROOT = BASE_DIR / "staticfiles"


# ============================================================
# 12. PRIVATE PROJECT UPLOADS
# ============================================================

MEDIA_ROOT = os.environ.get("SHASTHRA_UPLOADS") or BASE_DIR / "private-files"

FILE_UPLOAD_MAX_MEMORY_SIZE = 1_000_000


# ============================================================
# 13. GOOGLE AUTHENTICATION
# ============================================================

GOOGLE_CLIENT_ID = os.getenv(
    "GOOGLE_CLIENT_ID",
    "",
).strip()


# Google Sign-In popup compatibility

SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin-allow-popups"


# ============================================================
# 14. SECURITY CONFIGURATION
# ============================================================

SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"

SECURE_CONTENT_TYPE_NOSNIFF = True

SESSION_COOKIE_SECURE = not DEBUG

CSRF_COOKIE_SECURE = not DEBUG

SECURE_SSL_REDIRECT = not DEBUG


# ============================================================
# 15. LOGIN AND SESSION MANAGEMENT
# ============================================================

LOGIN_URL = "/login/"

LOGIN_REDIRECT_URL = "/"

LOGOUT_REDIRECT_URL = "/login/"

# Session expires after 8 hours

SESSION_COOKIE_AGE = 8 * 3600

SESSION_COOKIE_NAME = "s27_demo_session" if DEMO else "s27_event_session"

SESSION_COOKIE_HTTPONLY = True

SESSION_COOKIE_SAMESITE = "Lax"

CSRF_COOKIE_SAMESITE = "Lax"


# ============================================================
# No outbound email. Team credentials are chosen during verified registration.
EMAIL_BACKEND = "django.core.mail.backends.dummy.EmailBackend"

# 19. DEFAULT DATABASE FIELD
# ============================================================

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Production security and capacity controls.
# The phone retains only the random session identifier. Staff sessions are shorter.
SESSION_COOKIE_AGE = 8 * 3600
PARTICIPANT_SESSION_AGE = 7 * 86400
SESSION_EXPIRE_AT_BROWSER_CLOSE = False
SESSION_SAVE_EVERY_REQUEST = False
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_TRUSTED_ORIGINS = [
    x.strip() for x in os.getenv("SHASTHRA_CSRF_ORIGINS", "").split(",") if x.strip()
]
SECURE_HSTS_SECONDS = int(os.getenv("SHASTHRA_HSTS_SECONDS", "0")) if not DEBUG else 0
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_PROXY_SSL_HEADER = None
# Enable ONLY behind a trusted proxy that overwrites this header, with origin restricted.
if not DEBUG and os.getenv("SHASTHRA_TRUST_PROXY") == "1":
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

MIDDLEWARE.insert(1, "operations.guard.SafetyMiddleware")
if not DEBUG:
    MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")
    STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
    }
REDIS_URL = os.getenv("SHASTHRA_REDIS_URL", "").strip()
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "shasthra-local",
        "OPTIONS": {"MAX_ENTRIES": 20000},
    },
}
if not DEBUG and not REDIS_URL:
    raise ImproperlyConfigured(
        "Production requires a shared SHASTHRA_REDIS_URL for rate limiting and caching."
    )
if REDIS_URL:
    CACHES["default"] = {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": REDIS_URL,
        "KEY_PREFIX": "s27",
        "OPTIONS": {"socket_connect_timeout": 1, "socket_timeout": 2, "max_connections": 16},
    }
# Keep database-backed sessions revocable. Cached sessions reduce repeat database reads.
SESSION_ENGINE = (
    "django.contrib.sessions.backends.cached_db"
    if REDIS_URL
    else "django.contrib.sessions.backends.db"
)
if DATABASES["default"]["ENGINE"].endswith("postgresql"):
    db = DATABASES["default"]
    transaction_pooler = (
        os.getenv("SHASTHRA_DB_POOL_MODE", "session") == "transaction" or db["PORT"] == "6543"
    )
    db["CONN_MAX_AGE"] = int(os.getenv("SHASTHRA_CONN_MAX_AGE", "0" if DEBUG else "30"))
    db["CONN_HEALTH_CHECKS"] = True
    db["DISABLE_SERVER_SIDE_CURSORS"] = transaction_pooler
    if transaction_pooler:
        db["OPTIONS"]["prepare_threshold"] = None
    if not DEBUG:
        db["OPTIONS"]["sslmode"] = os.getenv("PGSSLMODE", "require")
SHASTHRA_RATE_LIMIT = os.getenv("SHASTHRA_RATE_LIMIT", "1") == "1"
# Only accept real client addresses from an explicitly identified local reverse proxy.
SHASTHRA_PROXY_PEERS = [
    x.strip() for x in os.getenv("SHASTHRA_PROXY_PEERS", "").split(",") if x.strip()
]
SHASTHRA_LIVE_SECONDS = max(10, int(os.getenv("SHASTHRA_LIVE_SECONDS", "20")))
DATA_UPLOAD_MAX_MEMORY_SIZE = 256 * 1024
DATA_UPLOAD_MAX_NUMBER_FIELDS = 400
DATA_UPLOAD_MAX_NUMBER_FILES = 1
