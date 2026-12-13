"""Personal Finance Pro — настройки. Всё работает локально, без внешних сервисов."""
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
TESTING = "test" in sys.argv


def _load_secret():
    f = BASE_DIR / ".secret_key"
    if f.exists():
        return f.read_text().strip()
    from django.core.management.utils import get_random_secret_key
    key = get_random_secret_key()
    try:
        f.write_text(key)
    except OSError:
        pass
    return key


SECRET_KEY = os.environ.get("PF_SECRET_KEY") or _load_secret()
DEBUG = os.environ.get("PF_DEBUG", "1") == "1"
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]", "testserver"]
# Режим «с телефона» (run.py --lan) добавляет сюда адреса компьютера в домашней сети
ALLOWED_HOSTS += [h.strip() for h in os.environ.get("PF_ALLOWED_HOSTS", "").split(",") if h.strip()]

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "apps.core",
    "apps.categories",
    "apps.accounts",
    "apps.transactions",
    "apps.budgets",
    "apps.goals",
    "apps.analytics",
    "apps.recurring",
    "apps.reports",
    "apps.loans",
    "apps.debts",
    "apps.users",
]

MIDDLEWARE = [
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "apps.users.middleware.PFLoginRequiredMiddleware",
    "apps.core.middleware.DailyJobsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [BASE_DIR / "templates"],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
        "apps.core.context_processors.app_context",
    ]},
}]

DATABASES = {"default": {
    "ENGINE": "django.db.backends.sqlite3",
    "NAME": Path(os.environ.get("PF_DB", BASE_DIR / "db.sqlite3")),
    "OPTIONS": {"timeout": 20},
    # файловая тестовая БД: restore через sqlite3 backup API не работает с in-memory shared cache
    "TEST": {"NAME": Path(os.environ.get("TMPDIR", "/tmp")) / "pf_test_db.sqlite3"},
}}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

MESSAGE_STORAGE = "django.contrib.messages.storage.cookie.CookieStorage"

# ---------- Авторизация ----------
# Пароли хранятся только в виде хеша: PBKDF2-SHA256 + случайная соль (стандарт Django).
PASSWORD_HASHERS = ["django.contrib.auth.hashers.PBKDF2PasswordHasher"]
if TESTING:  # быстрый хешер только для тестов
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
LOGIN_URL = "users:login"
LOGIN_REDIRECT_URL = "core:dashboard"
# Сессии хранятся в базе: выход из системы и смена пароля сразу отзывают вход.
# При восстановлении копии текущие сессии сохраняются (см. apps/core/backup.py).
SESSION_COOKIE_AGE = 14 * 24 * 3600
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"

LANGUAGE_CODE = "ru"
TIME_ZONE = "Asia/Tashkent"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"
BACKUP_DIR = Path(os.environ.get("PF_BACKUP_DIR", BASE_DIR / "backups"))

DATA_UPLOAD_MAX_MEMORY_SIZE = 200 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 200 * 1024 * 1024
