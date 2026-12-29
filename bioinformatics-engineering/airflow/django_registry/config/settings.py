import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from django.core.management.utils import get_random_secret_key

BASE_DIR = Path(__file__).resolve().parent.parent
# На сервере параметры запуска и секреты приходят из переменных окружения.
PRODUCTION = os.environ.get("REGISTRY_PRODUCTION") == "1"
DEBUG = not PRODUCTION
SECRET_KEY = os.environ.get("REGISTRY_SECRET_KEY", "")
ALLOWED_HOSTS = os.environ.get("REGISTRY_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
if PRODUCTION and (len(SECRET_KEY) < 50 or "*" in ALLOWED_HOSTS):
    raise ImproperlyConfigured("Set a strong REGISTRY_SECRET_KEY and concrete allowed hosts")
if DEBUG and not SECRET_KEY:
    SECRET_KEY = get_random_secret_key()

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "registry",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
# WhiteNoise отдаёт CSS и файлы админки из каталога, собранного collectstatic.
if PRODUCTION:
    MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")
ROOT_URLCONF = "config.urls"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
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
WSGI_APPLICATION = "config.wsgi.application"

# На сервере нужна PostgreSQL. SQLite используется при локальном запуске без REGISTRY_DB.
if os.environ.get("REGISTRY_DB"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ["REGISTRY_DB"],
            "HOST": os.environ.get("REGISTRY_DB_HOST", ""),
            "PORT": os.environ.get("REGISTRY_DB_PORT", ""),
            "USER": os.environ.get("REGISTRY_DB_USER", ""),
            "PASSWORD": os.environ.get("REGISTRY_DB_PASSWORD", ""),
        }
    }
elif PRODUCTION:
    raise ImproperlyConfigured("Set REGISTRY_DB for production PostgreSQL")
else:
    DATABASES = {
        "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "dev.sqlite3"}
    }

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": f"django.contrib.auth.password_validation.{validator}"}
    for validator in (
        "UserAttributeSimilarityValidator",
        "MinimumLengthValidator",
        "CommonPasswordValidator",
        "NumericPasswordValidator",
    )
]
# Этот режим включается за HTTPS-прокси, который сам устанавливает X-Forwarded-Proto.
HTTPS = PRODUCTION and os.environ.get("REGISTRY_HTTPS") == "1"
if HTTPS:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = True
    SECURE_HSTS_SECONDS = 3600
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
LANGUAGE_CODE = "ru"
TIME_ZONE = "UTC"
USE_TZ = True
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": (
            "whitenoise.storage.CompressedManifestStaticFilesStorage"
            if PRODUCTION
            else "django.contrib.staticfiles.storage.StaticFilesStorage"
        ),
    },
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "dashboard"
LOGOUT_REDIRECT_URL = "login"
CNV_IMPORT_USER = os.environ.get("REGISTRY_CNV_IMPORT_USER", "")
CNV_IMPORT_TOKEN_SHA256 = os.environ.get("REGISTRY_CNV_IMPORT_TOKEN_SHA256", "")
CNV_IMPORT_MAX_BYTES = 10 * 1024 * 1024
