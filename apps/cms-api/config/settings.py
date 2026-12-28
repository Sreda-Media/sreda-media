"""Django settings `cms-api` на основе проверенного runtime config (ADR 0015 §2)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from dmr.settings import Settings

from .observability import django_logging
from .runtime import get_settings
from .unfold import UNFOLD as UNFOLD

# Build paths inside the project like this: BASE_DIR / 'subdir'.
# settings.py лежит в backend/config/, поэтому BASE_DIR указывает на папку backend/
BASE_DIR = Path(__file__).resolve().parent.parent

# Добавляем корень backend в sys.path, чтобы корректно резолвились импорты "apps.*" и "config.*"
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))


_runtime = get_settings()

DEBUG = _runtime.debug
ALLOWED_HOSTS = list(_runtime.allowed_hosts)
SECRET_KEY = _runtime.secret_key.get_secret_value()
LOGGING = django_logging(_runtime.log_level)


# Application definition

INSTALLED_APPS = [
    # ASGI-сервер для runserver (async-вьюхи + async Dishka-контейнер)
    "daphne",
    # Модули доменной логики и ядра
    "apps.core",
    "apps.users",
    "apps.accounts",
    # Django-modern-rest (необходим для статики и шаблонов Swagger UI / OpenAPI)
    "dmr",
    # Тема технической админки (должна идти до django.contrib.admin)
    "unfold",
    # Стандартные приложения Django
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]

# Dev-приложение для `manage.py lintmigrations` подключается только из
# `just migrations-lint`. В продовом образе его нет, поэтому settings не ломается.
if os.environ.get("DJANGO_QUALITY_GATE") == "1":
    INSTALLED_APPS.append("django_migration_linter")

CSRF_FAILURE_VIEW = "config.api_problems.api_csrf_failure"
# React отделён от Django (Caddy), поэтому доверённые origin задаёт typed config.
CSRF_TRUSTED_ORIGINS = list(_runtime.csrf_trusted_origins)

# NFR-SEC-02 / ADR 0009 §4: DB-сессии, host-only cookie, без broad Domain.
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
# CSRF cookie читается React (штатно не HttpOnly); session cookie не разделяется с ним.
CSRF_COOKIE_SAMESITE = "Lax"

MIDDLEWARE = [
    "config.http_logging.request_logging",
    "config.api_problems.ApiProblemMiddleware",
    "django.middleware.security.SecurityMiddleware",
    # WhiteNoise раздаёт статику из STATIC_ROOT под любым ASGI/WSGI-сервером
    # (uvicorn/daphne/gunicorn), а не только под runserver. Должен идти сразу после SecurityMiddleware.
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",  # DMR автоматически освобождает API-контроллеры от CSRF
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

# Точки входа переведены на модуль config
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"


# Templates
# DMR использует встроенные шаблоны для рендера Swagger UI, поэтому APP_DIRS=True обязателен
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]


# Database — только PostgreSQL (ADR 0015 §3). `connect_timeout` в секундах,
# `statement_timeout` передаётся libpq через `options` в миллисекундах.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": _runtime.postgres_db,
        "USER": _runtime.postgres_user,
        "PASSWORD": _runtime.postgres_password.get_secret_value(),
        "HOST": _runtime.postgres_host,
        "PORT": _runtime.postgres_port,
        # Без явного TIME_ZONE Django ставит в соединении UTC и падает на
        # окружениях без tzdata. Значение идёт из typed config.
        "TIME_ZONE": _runtime.time_zone,
        "OPTIONS": {
            "connect_timeout": _runtime.connect_timeout,
            "options": f"-c statement_timeout={_runtime.statement_timeout}",
        },
    },
}


# Custom User Model
# Для приложения 'apps.users' стандартным app_label остаётся 'users'
AUTH_USER_MODEL = "users.CustomUser"

# Парольный вход закрыт (NFR-SEC-01): unusable password создаётся только
# OIDC-flow, валидаторы паролей не нужны и оставляют ложный след парольного API.


# Internationalization
LANGUAGE_CODE = "ru-ru"
TIME_ZONE = _runtime.time_zone
USE_I18N = True
USE_TZ = True


# Static files (CSS, JavaScript, Images)
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "static"

# STORAGES
# WhiteNoise-хранилище: раздаёт статику с gzip/brotli-сжатием и корректными кэш-заголовками.
# Используем CompressedStaticFilesStorage (без манифеста), чтобы collectstatic не падал
# на битых ссылках внутри сторонних бандлов (Swagger UI и т.п.).
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedStaticFilesStorage",
    },
}


# Конфигурация DMR: ключи — Settings enum, не строки. Typed config (#41)
# запрещает тихое отключение validate_responses / semantic_responses.
DMR_SETTINGS = {
    Settings.validate_responses: _runtime.dmr_validate_responses,
    Settings.semantic_responses: _runtime.dmr_semantic_responses,
    Settings.parsers: _runtime.dmr_parsers,
    Settings.renderers: _runtime.dmr_renderers,
}


# Email: SMTP и в dev, и в prod — console/locmem дают mail.E001 в check --deploy.
# Throttling auth-эндпоинтов: счётчики DMR живут в штатном Django cache.
# По умолчанию LocMemCache (per-process, временно). На проде с >1 воркером
# заменить на RedisCache через CMS_CACHE_BACKEND / CMS_CACHE_LOCATION — код
# контроллеров и провайдеров при этом не меняется (ADR 0015: Redis не запрещён).
CACHES = {
    "default": {
        "BACKEND": _runtime.cache_backend,
        "LOCATION": _runtime.cache_location,
    },
}

MAILERS = {
    "default": {
        "BACKEND": _runtime.email_backend,
        "OPTIONS": {
            "host": _runtime.email_host,
            "port": _runtime.email_port,
            "username": _runtime.email_host_user,
            "password": _runtime.email_host_password.get_secret_value(),
            "use_tls": _runtime.email_use_tls,
            "timeout": _runtime.email_timeout,
        },
    },
}
DEFAULT_FROM_EMAIL = _runtime.default_from_email


# Production-профиль: include-настройки включаются только здесь, иначе
# SECURE_SSL_REDIRECT и secure-cookie сломают локальные тесты и runserver.
if _runtime.environment == "production":
    SECURE_SSL_REDIRECT = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_REFERRER_POLICY = "same-origin"
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    X_FRAME_OPTIONS = "DENY"

del _runtime
