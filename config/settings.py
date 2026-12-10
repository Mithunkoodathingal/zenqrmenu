"""Zen QR Menu server settings. Everything that differs between machines comes from environment variables."""
import os
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlparse
from dotenv import load_dotenv
from decouple import config
from django.core.exceptions import ImproperlyConfigured

import dj_database_url

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")


def env(name, default=None):
    return os.environ.get(name, default)


def env_bool(name, default=False):
    value = os.environ.get(name)
    return default if value is None else value.strip().lower() in {"1", "true", "yes", "on"}


def env_list(name, default=""):
    return [v.strip() for v in os.environ.get(name, default).split(",") if v.strip()]


DEBUG = env_bool("DEBUG", True)
SECRET_KEY = env("SECRET_KEY") or ("dev-only-insecure-key" if DEBUG else None)
if not SECRET_KEY:
    raise RuntimeError("SECRET_KEY must be set when DEBUG is off.")

ALLOWED_HOSTS = env_list("ALLOWED_HOSTS", "api.orbitdine.com,zenqrmenu.onrender.com,localhost,127.0.0.1")

FRONTEND_URL = env(
    "FRONTEND_URL",
    "https://orbitdine.com"
).rstrip("/")

BACKEND_URL = env(
    "BACKEND_URL",
    "https://api.orbitdine.com"
).rstrip("/")


INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "common",
    "accounts",
    "restaurants",
    "menu",
    "subscriptions",
    "customers",
    "coupons",
    "orders",
    "payments",
    "inventory",
    "staff",
    "delivery",
    "kitchen",
    "notifications",
    "reviews",
    "marketing",
    "analytics",
    "logistics",
    "catering",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
    ]},
}]

# DATABASES = {"default": dj_database_url.parse(
#     env("DATABASE_URL", f"sqlite:///{BASE_DIR / 'db.sqlite3'}"),
#     conn_max_age=600,
#     ssl_require=env_bool("DB_SSL_REQUIRE", False),
# )}

# # ------------------------------- Newly added after Lovable-----------------

# if DATABASES["default"]["ENGINE"] == "django.db.backends.sqlite3":
#     db_options = DATABASES["default"].get("OPTIONS", {})
#     db_options.pop("sslmode", None)

#     if db_options:
#         DATABASES["default"]["OPTIONS"] = db_options
#     else:
#         DATABASES["default"].pop("OPTIONS", None)

# # ---------------------------------------------------------------------------

# =======================================================================
# Database configuration Newly added after ChatGPT suggestion
# =======================================================================
# -------------------------
# Database configuration
# -------------------------


CLOUD_SQL_INSTANCE = config('CLOUD_SQL_INSTANCE', default='').strip()
DB_NAME = config('DB_NAME', default='').strip()
DB_USER = config('DB_USER', default='').strip()
DB_PASS = config('DB_PASS', default='')

DB_CONN_MAX_AGE = config('DB_CONN_MAX_AGE', default=600, cast=int)
DB_SSL_REQUIRE = config('DB_SSL_REQUIRE', default=True, cast=bool)

DATABASE_URL = config('DATABASE_URL', default='').strip()

# 1. Cloud SQL: use the Unix socket when all required settings exist.
if CLOUD_SQL_INSTANCE:
    if not all([DB_NAME, DB_USER, DB_PASS]):
        raise ImproperlyConfigured(
            "CLOUD_SQL_INSTANCE is configured, but DB_NAME, DB_USER "
            "or DB_PASS is missing."
        )

    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': DB_NAME,
            'USER': DB_USER,
            'PASSWORD': DB_PASS,
            'HOST': os.path.join('/cloudsql', CLOUD_SQL_INSTANCE),
            'PORT': '',
            'CONN_MAX_AGE': DB_CONN_MAX_AGE,
            'CONN_HEALTH_CHECKS': True,
        }
    }

# 2. PostgreSQL via DATABASE_URL.
elif DATABASE_URL:
    parsed_url = urlparse(DATABASE_URL)

    if parsed_url.scheme not in (
        'postgres',
        'postgresql',
        'pgsql',
        'sqlite',
        'mysql',
    ):
        raise ImproperlyConfigured(
            "DATABASE_URL has an unsupported or missing scheme. "
            "Use a valid PostgreSQL or SQLite connection URL."
        )

    try:
        DATABASES = {
            'default': dj_database_url.parse(
                DATABASE_URL,
                conn_max_age=DB_CONN_MAX_AGE,
                ssl_require=DB_SSL_REQUIRE,
            )
        }
    except Exception as exc:
        raise ImproperlyConfigured(
            f"Invalid DATABASE_URL configuration: {exc}"
        ) from exc

    # Preserve existing database options and enforce SSL for PostgreSQL.
    if DATABASES['default']['ENGINE'] == 'django.db.backends.postgresql':
        DATABASES['default'].setdefault('OPTIONS', {})
        if DB_SSL_REQUIRE:
            DATABASES['default']['OPTIONS']['sslmode'] = 'require'

    DATABASES['default']['CONN_HEALTH_CHECKS'] = True

# 3. SQLite fallback for local development ONLY.
elif DEBUG:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }

# 4. Never silently fall back to SQLite in production.
else:
    raise ImproperlyConfigured(
        "No database configured. Set DATABASE_URL or "
        "configure CLOUD_SQL_INSTANCE and its credentials."
    )


# =======================================================================

# =======================================================================




DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = env("TIME_ZONE", "Asia/Kolkata")
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = Path(env("MEDIA_ROOT", str(BASE_DIR / "media")))
DATA_UPLOAD_MAX_MEMORY_SIZE = 15 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 15 * 1024 * 1024

# Media storage is explicitly selectable. Local development defaults to the
# filesystem even if production S3 credentials are present in the developer's
# .env file. Production (DEBUG=False) defaults to S3, but can be overridden.
USE_S3_STORAGE = env_bool("USE_S3_STORAGE", default=not DEBUG)

if USE_S3_STORAGE:
    if not env("AWS_STORAGE_BUCKET_NAME"):
        raise RuntimeError(
            "USE_S3_STORAGE=True requires AWS_STORAGE_BUCKET_NAME. "
            "Set USE_S3_STORAGE=False for local filesystem media storage."
        )
    STORAGES = {
        "default": {"BACKEND": "storages.backends.s3.S3Storage", "OPTIONS": {
            "bucket_name": env("AWS_STORAGE_BUCKET_NAME"),
            "endpoint_url": env("AWS_S3_ENDPOINT_URL") or None,
            "region_name": env("AWS_S3_REGION_NAME") or None,
            "custom_domain": env("AWS_S3_CUSTOM_DOMAIN") or None,
            "querystring_auth": False,
            "file_overwrite": False,
            "addressing_style": env("AWS_S3_ADDRESSING_STYLE", default="path"),
        }},
        "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
    }
else:
    STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage" if not DEBUG else "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }


# ----------------------------------------------Forrmatted according to GPT-----------
CORS_ALLOWED_ORIGINS = env_list(
    "CORS_ALLOWED_ORIGINS",
    "https://orbitdine.com,https://www.orbitdine.com,http://localhost:5173,http://localhost:8080,https://magicqrmenu.lovable.app"
)

CORS_ALLOWED_ORIGIN_REGEXES = env_list(
    "CORS_ALLOWED_ORIGIN_REGEXES",
    r"^https://.*\.lovable\.app$,^https://.*\.lovableproject\.com$"
)

CSRF_TRUSTED_ORIGINS = env_list(
    "CSRF_TRUSTED_ORIGINS",
    "https://api.orbitdine.com,https://orbitdine.com,https://www.orbitdine.com,http://localhost:5173,http://localhost:8080"
)

# --------------------------------------------------------------------------------

CORS_ALLOW_CREDENTIALS = True

# CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS", "https://api.orbitdine.com,https://orbitdine.com,https://www.orbitdine.com,http://localhost:5173,http://localhost:8080")

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework_simplejwt.authentication.JWTAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_PARSER_CLASSES": [
        "rest_framework.parsers.JSONParser",
        "rest_framework.parsers.MultiPartParser",
        "rest_framework.parsers.FormParser",
    ],
    "EXCEPTION_HANDLER": "common.exceptions.handler",
    "DEFAULT_THROTTLE_RATES": {"auth": "20/min", "otp": "5/min", "public": "120/min"},
    "COERCE_DECIMAL_TO_STRING": False,
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=int(env("JWT_ACCESS_MINUTES", "60"))),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=int(env("JWT_REFRESH_DAYS", "30"))),
    "ROTATE_REFRESH_TOKENS": False,
    "BLACKLIST_AFTER_ROTATION": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
}

if env_bool("REDIS_CACHE", False) and env("REDIS_URL"):
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": env("REDIS_URL")}}
else:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

# Email: SMTP by default (Brevo works: smtp-relay.brevo.com:587). Console in DEBUG without a host.
if env("EMAIL_HOST"):
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_HOST = env("EMAIL_HOST")
    EMAIL_PORT = int(env("EMAIL_PORT", "587"))
    EMAIL_HOST_USER = env("EMAIL_HOST_USER", "")
    EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", "")
    EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
else:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "OrbitDine <no-reply@orbitdine.com>")

GOOGLE_CLIENT_ID = env("GOOGLE_CLIENT_ID", "")
GEMINI_API_KEY = env("GEMINI_API_KEY", "")
GEMINI_MODEL = env("GEMINI_MODEL", "gemini-2.5-flash")
UNSPLASH_ACCESS_KEY = env("UNSPLASH_ACCESS_KEY", "")
PEXELS_API_KEY = env("PEXELS_API_KEY", "")
RAZORPAY_KEY_ID = env("RAZORPAY_KEY_ID", "")
RAZORPAY_KEY_SECRET = env("RAZORPAY_KEY_SECRET", "")
RAZORPAY_WEBHOOK_SECRET = env("RAZORPAY_WEBHOOK_SECRET", "")
# Encrypts restaurant payment secrets at rest. Falls back to SECRET_KEY.
FIELD_ENCRYPTION_KEY = env("FIELD_ENCRYPTION_KEY", "")
# Diners stay signed in this long (the website does not refresh diner sessions).
CUSTOMER_SESSION_DAYS = int(env("CUSTOMER_SESSION_DAYS", "30"))

if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", True)
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = int(env("SECURE_HSTS_SECONDS", "0"))
    SECURE_CONTENT_TYPE_NOSNIFF = True

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", "INFO")},
}

if env("SENTRY_DSN"):
    import sentry_sdk
    sentry_sdk.init(dsn=env("SENTRY_DSN"), traces_sample_rate=float(env("SENTRY_TRACES", "0")))

# Public demo master switch; granular switches live in common.RuntimeConfig in Django admin.
DEMO_MODE_ENABLED = env_bool("DEMO_MODE_ENABLED", False)

# Central OrbitDine Porter Enterprise credentials. Keep them in deployment secrets only.
PORTER_API_BASE_URL = env("PORTER_API_BASE_URL", "")
PORTER_API_KEY = env("PORTER_API_KEY", "")
PORTER_CLIENT_ID = env("PORTER_CLIENT_ID", "")
PORTER_ENVIRONMENT = env("PORTER_ENVIRONMENT", "sandbox")
