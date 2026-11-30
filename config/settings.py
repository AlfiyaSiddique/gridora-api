"""
Django settings for the Gridora API.

Every deployment-specific value comes from environment variables so the same
code runs unchanged in three places:

* local development (optional ``.env`` file, SQLite),
* the evaluator's harness (``SQLITE_PATH``, ``CORS_ALLOWED_ORIGINS`` ...),
* the hosted demo (``DATABASE_URL`` pointing at managed Postgres).
"""
import os
import sys
import warnings
from pathlib import Path
from urllib.parse import urlsplit

import dj_database_url
from django.core.management.utils import get_random_secret_key
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

# Real environment variables always win over values in an optional .env file.
load_dotenv(BASE_DIR / ".env", override=False)


def env_bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: str = "") -> list[str]:
    return [item.strip() for item in os.environ.get(name, default).split(",") if item.strip()]


DEBUG = env_bool("DJANGO_DEBUG", False)

# The API signs nothing it relies on (auth tokens are random DB rows), so a
# per-process random key is safe when none is configured. The hosted
# deployment still sets DJANGO_SECRET_KEY explicitly.
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY") or get_random_secret_key()
if "DJANGO_SECRET_KEY" not in os.environ and not DEBUG:
    warnings.warn("DJANGO_SECRET_KEY is not set; using a random per-process key.", RuntimeWarning, stacklevel=1)
    warnings.filterwarnings("ignore", "DJANGO_SECRET_KEY is not set")  # warn once per process

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost")

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "corsheaders",
    "rest_framework",
    "rest_framework.authtoken",
    "accounts",
    "warehouse",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
TEMPLATES = []  # JSON API only: no server-rendered pages.

# --- Database ---------------------------------------------------------------
# Precedence: SQLITE_PATH (evaluator/local) > DATABASE_URL (hosted) > default.
SQLITE_PATH = os.environ.get("SQLITE_PATH")
DATABASE_URL = os.environ.get("DATABASE_URL")
if SQLITE_PATH or not DATABASE_URL:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": Path(SQLITE_PATH).resolve() if SQLITE_PATH else BASE_DIR / "db.sqlite3",
            # Wait for a competing writer instead of failing immediately.
            "OPTIONS": {"timeout": 20},
        }
    }
else:
    DATABASES = {"default": dj_database_url.parse(DATABASE_URL, conn_max_age=60, conn_health_checks=True)}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

PASSWORD_HASHERS = [
    "accounts.hashers.OwaspArgon2PasswordHasher",  # see accounts/hashers.py for the reasoning
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",  # verifies (and upgrades) any older hashes
]

# Faster hashing keeps the automated test suite quick; never used outside tests.
if "test" in sys.argv:
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

# --- Time -------------------------------------------------------------------
USE_TZ = True
TIME_ZONE = "UTC"  # Storage is always UTC.
# The warehouse's local calendar, used to decide where a "day" starts and ends
# for the occupancy history chart.
WAREHOUSE_TIME_ZONE = os.environ.get("WAREHOUSE_TIME_ZONE", "Asia/Kolkata")
LANGUAGE_CODE = "en-us"
USE_I18N = False

# --- CORS -------------------------------------------------------------------
def _with_loopback_twins(origins: list[str]) -> list[str]:
    """For every http(s)://localhost:PORT origin also allow 127.0.0.1:PORT (and vice versa).

    Browsers treat the two hosts as different origins, and evaluators or
    developers frequently mix them up.
    """
    result = []
    for origin in origins:
        origin = origin.rstrip("/")
        result.append(origin)
        parts = urlsplit(origin)
        twins = {"localhost": "127.0.0.1", "127.0.0.1": "localhost"}
        if parts.hostname in twins:
            port = f":{parts.port}" if parts.port else ""
            result.append(f"{parts.scheme}://{twins[parts.hostname]}{port}")
    return list(dict.fromkeys(result))


CORS_ALLOWED_ORIGINS = _with_loopback_twins(
    env_list("CORS_ALLOWED_ORIGINS", "http://127.0.0.1:5173,http://localhost:5173")
)

# --- Security (effective when served over HTTPS behind a proxy) -------------
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

# --- Django REST Framework --------------------------------------------------
AUTH_TOKEN_TTL_HOURS = int(os.environ.get("AUTH_TOKEN_TTL_HOURS", "12"))

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["accounts.authentication.ExpiringTokenAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "EXCEPTION_HANDLER": "config.exceptions.api_exception_handler",
    "DEFAULT_THROTTLE_RATES": {"login": os.environ.get("LOGIN_THROTTLE_RATE", "30/min")},
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": os.environ.get("LOG_LEVEL", "INFO")},
}
