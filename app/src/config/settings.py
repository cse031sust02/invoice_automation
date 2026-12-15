"""Settings. Everything that differs between machines comes from the environment."""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent  # src/
APP_DIR = BASE_DIR.parent  # app/


def env(name: str, default: str = "") -> str:
    """An environment variable. Empty counts as unset, as in a copied .env.example."""
    return os.environ.get(name) or default


def env_bool(name: str, default: bool) -> bool:
    return env(name, "1" if default else "0").strip().lower() in {"1", "true", "yes", "on"}


DEBUG = env_bool("DJANGO_DEBUG", True)
# Local demos: fill the login form with APP_USERNAME / APP_PASSWORD. Never when DEBUG is off.
LOGIN_PREFILL = env_bool("LOGIN_PREFILL", True)

_DEV_SECRET_KEY = "dev-only-insecure-key-do-not-use-in-production"
SECRET_KEY = env("DJANGO_SECRET_KEY", _DEV_SECRET_KEY)
if not DEBUG and SECRET_KEY == _DEV_SECRET_KEY:
    raise ImproperlyConfigured("DJANGO_SECRET_KEY must be set when DJANGO_DEBUG=0.")

ALLOWED_HOSTS = [h.strip() for h in env("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")]
if DEBUG:
    # runserver in Docker prints http://0.0.0.0:8000, so that address must open too.
    ALLOWED_HOSTS.append("0.0.0.0")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "apps.invoices",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.auth.middleware.LoginRequiredMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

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
            ],
        },
    },
]

# Data: SQLite database and uploaded files, shared by web and worker.
DATA_DIR = Path(env("DATA_DIR", str(APP_DIR / "data"))).resolve()
DATA_DIR.mkdir(parents=True, exist_ok=True)

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": DATA_DIR / "db.sqlite3",
        "OPTIONS": {
            # WAL lets the web app read while the worker writes.
            # IMMEDIATE takes the write lock at transaction start, avoiding mid-transaction
            # "database is locked" errors; timeout waits for the other writer.
            "init_command": "PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;",
            "transaction_mode": "IMMEDIATE",
            "timeout": 20,
        },
    }
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Tokyo"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = DATA_DIR / "static"
MEDIA_URL = "media/"
MEDIA_ROOT = DATA_DIR / "media"

REST_FRAMEWORK = {
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
}

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "invoice-list"
LOGOUT_REDIRECT_URL = "login"

# Upload limits (SPEC-008).
UPLOAD_MAX_FILES = 50
UPLOAD_MAX_BYTES = 15 * 1024 * 1024
DATA_UPLOAD_MAX_NUMBER_FILES = UPLOAD_MAX_FILES
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", "INFO")},
}

# Accounting API (client in SPEC-003).
ACCOUNTING_API_URL = env("ACCOUNTING_API_URL", "http://localhost:8080")
ACCOUNTING_API_KEY = env("ACCOUNTING_API_KEY")
ACCOUNTING_API_TIMEOUT = float(env("ACCOUNTING_API_TIMEOUT", "10"))

# LLM provider (SPEC-004).
LLM_PROVIDER = env("LLM_PROVIDER", "replay")
LLM_MODEL = env("LLM_MODEL")
# USD per 1M tokens, for the usage report. Defaults: Gemini 3.8 Flash, standard paid tier,
# from 2027-01-01 (until 2026-12-31: 0.75 / 3.75). Output includes thinking tokens.
LLM_PRICE_INPUT_PER_MTOK = float(env("LLM_PRICE_INPUT_PER_MTOK", "1.50"))
LLM_PRICE_OUTPUT_PER_MTOK = float(env("LLM_PRICE_OUTPUT_PER_MTOK", "7.50"))
GEMINI_API_KEY = env("GEMINI_API_KEY")
OLLAMA_BASE_URL = env("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_TIMEOUT = float(env("OLLAMA_TIMEOUT", "1800"))  # a CPU can need many minutes
OLLAMA_NUM_CTX = int(env("OLLAMA_NUM_CTX", "16384"))
LLM_RECORDINGS_DIR = Path(
    env("LLM_RECORDINGS_DIR", str(BASE_DIR / "integrations" / "llm" / "recordings"))
)

WORKER_POLL_SECONDS = float(env("WORKER_POLL_SECONDS", "3"))
