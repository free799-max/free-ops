import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")

SECRET_KEY = os.environ.get(
    "DJANGO_SECRET_KEY", "django-insecure-free-ops-dev-key-change-in-production"
)
DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "*").split(",")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    "rest_framework",
    "rest_framework_simplejwt",
    "corsheaders",
    "django_filters",
    "apps.users",
    "apps.cmdb",
    "apps.cicd",
    "apps.notify",
    "apps.workflow",
    "apps.ticket",
    "apps.secret",
    "apps.task",
    "apps.monitor",
    "apps.assistant",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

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

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("DB_NAME", "free_ops"),
        "USER": os.environ.get("DB_USER", "free_ops"),
        "PASSWORD": os.environ.get("DB_PASSWORD", "free_ops_2026"),
        "HOST": os.environ.get("DB_HOST", "127.0.0.1"),
        "PORT": os.environ.get("DB_PORT", "5433"),
    }
}

AUTH_USER_MODEL = "users.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": f"django.contrib.auth.password_validation.{name}"}
    for name in (
        "UserAttributeSimilarityValidator",
        "MinimumLengthValidator",
        "CommonPasswordValidator",
        "NumericPasswordValidator",
    )
]

LANGUAGE_CODE = "zh-hans"
TIME_ZONE = "Asia/Shanghai"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = os.environ.get("DJANGO_STATIC_ROOT", str(BASE_DIR / "static"))
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "data" / "media"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ===== 任务模块 =====
TASK_DATA_ROOT = os.environ.get(
    "TASK_DATA_ROOT", str(BASE_DIR / "data" / "task"))
TASK_BIN_DIR = os.environ.get(
    "TASK_BIN_DIR", str(BASE_DIR.parent / ".tools" / "bin"))
TASK_ANSIBLE_BIN = os.environ.get("TASK_ANSIBLE_BIN", "")
TASK_KEEP_WORKSPACE = os.environ.get(
    "TASK_KEEP_WORKSPACE", "1") == "1"
TASK_TFSTATE_BUCKET = os.environ.get(
    "TASK_TFSTATE_BUCKET", "free-ops-tfstate")
TASK_TFSTATE_ENDPOINT = os.environ.get(
    "TASK_TFSTATE_ENDPOINT", "http://127.0.0.1:9100")
TASK_TFSTATE_REGION = os.environ.get(
    "TASK_TFSTATE_REGION", "us-east-1")
TASK_TFSTATE_ENV_FILE = os.environ.get(
    "TASK_TFSTATE_ENV_FILE",
    str(BASE_DIR.parent / ".minio" / "tfstate.env"))

CORS_ALLOW_ALL_ORIGINS = DEBUG

# ===== 监控模块 =====
# Alertmanager 上报可选的共享 token；为空时要求登录凭证
MONITOR_INGEST_TOKEN = os.environ.get("MONITOR_INGEST_TOKEN", "")

# ===== AI 助手 =====
ASSISTANT_ENABLED = os.environ.get("ASSISTANT_ENABLED", "1") == "1"
ASSISTANT_MAX_STEPS = int(os.environ.get("ASSISTANT_MAX_STEPS", "8"))
ASSISTANT_TOOL_TIMEOUT = int(os.environ.get("ASSISTANT_TOOL_TIMEOUT", "20"))
ASSISTANT_ACTION_TTL = int(os.environ.get("ASSISTANT_ACTION_TTL", "600"))
ASSISTANT_STREAM_TIMEOUT = int(
    os.environ.get("ASSISTANT_STREAM_TIMEOUT", "120")
)
ASSISTANT_INTERNAL_BASE_URL = os.environ.get(
    "ASSISTANT_INTERNAL_BASE_URL", "http://127.0.0.1:8010"
)

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
        "apps.users.authentication.ApiKeyAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.IsAuthenticated",),
    "DEFAULT_FILTER_BACKENDS": (
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ),
    "DEFAULT_PAGINATION_CLASS": "config.pagination.StandardPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_RENDERER_CLASSES": ("config.renderers.ApiResponseRenderer",),
    "EXCEPTION_HANDLER": "config.exceptions.api_exception_handler",
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(hours=12),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "AUTH_HEADER_TYPES": ("Bearer",),
}
