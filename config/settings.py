"""
Shasthra 2027
Django Backend Configuration

Database: Supabase PostgreSQL / Local SQLite
Authentication: Django + Google Sign-In
Email: SMTP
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
        raise ImproperlyConfigured(
            "Set DJANGO_SECRET_KEY in the environment."
        )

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
        "BACKEND": (
            "django.template.backends.django.DjangoTemplates"
        ),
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
                or BASE_DIR / (
                    "demo.sqlite3" if DEMO else "dev.sqlite3"
                )
            ),

            "OPTIONS": {
                "timeout": 8,
                "transaction_mode": "IMMEDIATE",
            },
        }
    }


# Production requires PostgreSQL

else:

    raise ImproperlyConfigured(
        "Set PGDATABASE and configure PostgreSQL."
    )


# ============================================================
# 9. PASSWORD SECURITY
# ============================================================

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "UserAttributeSimilarityValidator"
        )
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "MinimumLengthValidator"
        )
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "CommonPasswordValidator"
        )
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "NumericPasswordValidator"
        )
    },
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

MEDIA_ROOT = (
    os.environ.get("SHASTHRA_UPLOADS")
    or BASE_DIR / "private-files"
)

FILE_UPLOAD_MAX_MEMORY_SIZE = 1_000_000


# ============================================================
# 13. GOOGLE AUTHENTICATION
# ============================================================

GOOGLE_CLIENT_ID = os.getenv(
    "GOOGLE_CLIENT_ID",
    "",
).strip()


# Google Sign-In popup compatibility

SECURE_CROSS_ORIGIN_OPENER_POLICY = (
    "same-origin-allow-popups"
)


# ============================================================
# 14. SECURITY CONFIGURATION
# ============================================================

SECURE_REFERRER_POLICY = (
    "strict-origin-when-cross-origin"
)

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

SESSION_COOKIE_NAME = (
    "s27_demo_session"
    if DEMO
    else "s27_event_session"
)

SESSION_COOKIE_HTTPONLY = True

SESSION_COOKIE_SAMESITE = "Lax"

CSRF_COOKIE_SAMESITE = "Lax"


# ============================================================
# 16. GMAIL AND SMTP CONFIGURATION
# ============================================================

EMAIL_BACKEND = (
    "django.core.mail.backends.smtp.EmailBackend"
)

EMAIL_HOST = os.getenv(
    "SHASTHRA_SMTP_HOST",
    "",
).strip()

EMAIL_HOST_USER = os.getenv(
    "SHASTHRA_SMTP_USER",
    "",
).strip()

EMAIL_HOST_PASSWORD = os.getenv(
    "SHASTHRA_SMTP_PASSWORD",
    "",
)

EMAIL_PORT = int(
    os.getenv("SHASTHRA_SMTP_PORT", "587")
)

EMAIL_USE_SSL = EMAIL_PORT == 465

EMAIL_USE_TLS = not EMAIL_USE_SSL

EMAIL_TIMEOUT = 8

DEFAULT_FROM_EMAIL = os.getenv(
    "SHASTHRA_FROM_EMAIL",
    EMAIL_HOST_USER,
).strip()


# ============================================================
# 17. PARTICIPANT REGISTRATION EMAILS
# ============================================================

TEAM_EMAIL_ENABLED = bool(
    not DEMO
    and EMAIL_HOST
    and EMAIL_HOST_USER
    and EMAIL_HOST_PASSWORD
    and DEFAULT_FROM_EMAIL
)


# ============================================================
# 18. PUBLIC PORTAL URL
# ============================================================

PUBLIC_PORTAL_URL = os.getenv(
    "SHASTHRA_PUBLIC_URL",
    "",
).strip().rstrip("/")

if (
    PUBLIC_PORTAL_URL
    and not PUBLIC_PORTAL_URL.startswith("https://")
):
    raise ImproperlyConfigured(
        "SHASTHRA_PUBLIC_URL must start with https://"
    )


# ============================================================
# 19. DEFAULT DATABASE FIELD
# ============================================================

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"