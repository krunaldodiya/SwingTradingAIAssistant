"""Runtime settings for the private Phase 7A research browser."""

from __future__ import annotations

import math
import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def _required_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise ImproperlyConfigured(f"{name} must be set")
    return value


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_list(name: str, default: str) -> list[str]:
    raw = os.environ.get(name, default)
    return [item.strip() for item in raw.split(",") if item.strip()]


def _env_int(name: str, default: int, *, minimum: int = 1) -> int:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ImproperlyConfigured(f"{name} must be an integer") from exc
    if value < minimum:
        raise ImproperlyConfigured(f"{name} must be >= {minimum}")
    return value


def _env_float(name: str, default: float, *, minimum: float = 0.0) -> float:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ImproperlyConfigured(f"{name} must be a number") from exc
    if not math.isfinite(value) or value < minimum:
        raise ImproperlyConfigured(f"{name} must be finite and >= {minimum}")
    return value


SECRET_KEY = _required_env("DJANGO_SECRET_KEY")
DEBUG = _env_bool("DJANGO_DEBUG", False)
USE_HTTPS = _env_bool("DJANGO_USE_HTTPS", False)
ALLOWED_HOSTS = _env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")
CSRF_TRUSTED_ORIGINS = _env_list("DJANGO_CSRF_TRUSTED_ORIGINS", "")

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "research_browser",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "research_browser.middleware.PrivateNoStoreMiddleware",
    "research_browser.middleware.AuthRequiredMiddleware",
]

ROOT_URLCONF = "swing_web.urls"
WSGI_APPLICATION = "swing_web.wsgi.application"
ASGI_APPLICATION = "swing_web.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("POSTGRES_DB", "swingweb"),
        "USER": os.environ.get("POSTGRES_USER", "swingweb"),
        "PASSWORD": _required_env("POSTGRES_PASSWORD"),
        "HOST": os.environ.get("POSTGRES_HOST", "db"),
        "PORT": os.environ.get("POSTGRES_PORT", "5432"),
        "CONN_MAX_AGE": 60,
        "CONN_HEALTH_CHECKS": True,
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"
    },
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-in"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
SWING_WEB_FRONTEND_DIST = Path(
    os.environ.get("SWING_WEB_FRONTEND_DIST", str(BASE_DIR / "frontend" / "dist"))
).resolve()
STATICFILES_DIRS = (
    [SWING_WEB_FRONTEND_DIST]
    if SWING_WEB_FRONTEND_DIST.is_dir()
    and STATIC_ROOT.resolve() != SWING_WEB_FRONTEND_DIST
    else []
)
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedStaticFilesStorage",
    },
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LOGIN_URL = "/login"
LOGOUT_REDIRECT_URL = "/login"

SESSION_COOKIE_NAME = "swing_web_session"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = USE_HTTPS
SESSION_COOKIE_AGE = _env_int("DJANGO_SESSION_COOKIE_AGE", 43_200)
CSRF_COOKIE_NAME = "swing_web_csrf"
CSRF_COOKIE_HTTPONLY = True
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = USE_HTTPS

SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
SECURE_SSL_REDIRECT = USE_HTTPS
SECURE_HSTS_SECONDS = 31_536_000 if USE_HTTPS else 0
SECURE_HSTS_INCLUDE_SUBDOMAINS = USE_HTTPS
SECURE_HSTS_PRELOAD = USE_HTTPS

SWING_WEB_RESEARCH_DIR = Path(
    os.environ.get("SWING_WEB_RESEARCH_DIR", str(BASE_DIR / "fixtures" / "research"))
)
SWING_WEB_DATA_DIR = Path(
    os.environ.get("SWING_WEB_DATA_DIR", str(BASE_DIR / "fixtures" / "data"))
)
SWING_WEB_DATA_MAX_BYTES = _env_int("SWING_WEB_DATA_MAX_BYTES", 8_388_608)
SWING_WEB_PORTFOLIO_DIR = Path(
    os.environ.get("SWING_WEB_PORTFOLIO_DIR", str(BASE_DIR / "fixtures" / "portfolio"))
)
SWING_WEB_PORTFOLIO_MAX_BYTES = _env_int("SWING_WEB_PORTFOLIO_MAX_BYTES", 2_000_000)
SWING_WEB_EVALUATION_DIR = Path(
    os.environ.get(
        "SWING_WEB_EVALUATION_DIR", str(BASE_DIR / "fixtures" / "evaluation")
    )
)
SWING_WEB_EVALUATION_MAX_BYTES = _env_int("SWING_WEB_EVALUATION_MAX_BYTES", 4_000_000)
SWING_WEB_INTELLIGENCE_DIR = Path(
    os.environ.get(
        "SWING_WEB_INTELLIGENCE_DIR", str(BASE_DIR / "fixtures" / "intelligence")
    )
)
SWING_WEB_INTELLIGENCE_MAX_BYTES = _env_int(
    "SWING_WEB_INTELLIGENCE_MAX_BYTES", 2_000_000
)
SWING_WEB_ASSET_VERSION = os.environ.get("SWING_WEB_ASSET_VERSION", "1")
SWING_WEB_LOGIN_MAX_FAILURES = _env_int("SWING_WEB_LOGIN_MAX_FAILURES", 5)
SWING_WEB_LOGIN_WINDOW_SECONDS = _env_int("SWING_WEB_LOGIN_WINDOW_SECONDS", 900)
SWING_WEB_RESEARCH_MAX_BYTES = _env_int("SWING_WEB_RESEARCH_MAX_BYTES", 5_000_000)
SWING_WEB_REPORT_MAX_BYTES = _env_int("SWING_WEB_REPORT_MAX_BYTES", 1_000_000)
SWING_WEB_MAX_SESSIONS = _env_int("SWING_WEB_MAX_SESSIONS", 100)
_timer_status_raw = os.environ.get("SWING_WEB_TIMER_STATUS_FILE", "").strip()
SWING_WEB_TIMER_STATUS_FILE: Path | None = (
    Path(_timer_status_raw) if _timer_status_raw else None
)
SWING_WEB_REDIS_URL = os.environ.get("SWING_WEB_REDIS_URL", "redis://redis:6379/0")
SWING_WEB_JOB_QUEUE_KEY = os.environ.get("SWING_WEB_JOB_QUEUE_KEY", "swing:jobs:queue")
SWING_WEB_JOB_CONFIRMATION_TTL_SECONDS = _env_int(
    "SWING_WEB_JOB_CONFIRMATION_TTL_SECONDS", 600
)
SWING_WEB_JOB_LEASE_SECONDS = _env_int("SWING_WEB_JOB_LEASE_SECONDS", 30)
SWING_WEB_JOB_QUEUE_TIMEOUT_SECONDS = _env_int("SWING_WEB_JOB_QUEUE_TIMEOUT_SECONDS", 2)
SWING_WEB_JOB_POLL_TIMEOUT_SECONDS = _env_int("SWING_WEB_JOB_POLL_TIMEOUT_SECONDS", 5)
SWING_WEB_JOB_MAX_LIST = _env_int("SWING_WEB_JOB_MAX_LIST", 100)
SWING_WEB_JOB_STEP_DELAY_SECONDS = _env_float("SWING_WEB_JOB_STEP_DELAY_SECONDS", 0.0)
SWING_WEB_JOB_REQUEST_MAX_BYTES = _env_int("SWING_WEB_JOB_REQUEST_MAX_BYTES", 16_384)
SWING_WEB_LOCAL_BACKTEST_ENABLED = _env_bool("SWING_WEB_LOCAL_BACKTEST_ENABLED", False)
_local_backtest_data_root = os.environ.get(
    "SWING_WEB_LOCAL_BACKTEST_DATA_ROOT", ""
).strip()
SWING_WEB_LOCAL_BACKTEST_DATA_ROOT: str | None = _local_backtest_data_root or None
SWING_WEB_LOCAL_BACKTEST_TIMEOUT_SECONDS = _env_int(
    "SWING_WEB_LOCAL_BACKTEST_TIMEOUT_SECONDS", 900
)
SWING_WEB_LOCAL_BACKTEST_MAX_STDOUT_BYTES = _env_int(
    "SWING_WEB_LOCAL_BACKTEST_MAX_STDOUT_BYTES", 8_000_000
)
SWING_WEB_LOCAL_BACKTEST_MAX_RSS_KB = _env_int(
    "SWING_WEB_LOCAL_BACKTEST_MAX_RSS_KB", 6_000_000
)
SWING_WEB_LOCAL_BACKTEST_RUN_REVISION = (
    os.environ.get(
        "SWING_WEB_LOCAL_BACKTEST_RUN_REVISION", "local-engine-worker@v1"
    ).strip()
    or "local-engine-worker@v1"
)
