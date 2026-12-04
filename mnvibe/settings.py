"""Django settings. All environment-specific values come from .env."""

from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env(DJANGO_DEBUG=(bool, False))
environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY = env("DJANGO_SECRET_KEY")
DEBUG = env("DJANGO_DEBUG")
#: dev | staging | production. Guards destructive commands (anonymize_users).
ENVIRONMENT = env("DJANGO_ENV", default="production")
#: The canonical hostname, used for absolute links (sitemap, feeds, email).
SITE_DOMAIN = env("SITE_DOMAIN", default="localhost")
#: Other hostnames this instance also answers to, e.g. a pre-launch
#: production.mnvibe.com. They serve the same site; links still use SITE_DOMAIN.
EXTRA_HOSTS = env.list("EXTRA_HOSTS", default=[])
ALLOWED_HOSTS = [SITE_DOMAIN, *EXTRA_HOSTS, "localhost", "127.0.0.1", "web"]
CSRF_TRUSTED_ORIGINS = [f"https://{h}" for h in (SITE_DOMAIN, *EXTRA_HOSTS)]
# Caddy (and Cloudflare in front of it) terminate HTTPS and say so in this header.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = not DEBUG

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.sitemaps",
    "allauth",
    "allauth.account",
    "django_tasks",
    "django_tasks_db",
    "tinymce",
    # Project apps
    "mnvibe.core",
    "mnvibe.accounts",
    "mnvibe.directory",
    "mnvibe.events",
    "mnvibe.releases",
    "mnvibe.articles",
    "mnvibe.moderation",
    "mnvibe.editing",
    "mnvibe.legacy",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    # Last: turns 404s on old Drupal URLs into 301 redirects.
    "mnvibe.legacy.middleware.LegacyPathMiddleware",
]

ROOT_URLCONF = "mnvibe.urls"
WSGI_APPLICATION = "mnvibe.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "mnvibe" / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "mnvibe.core.context_processors.site",
            ],
        },
    },
]

DATABASES = {"default": env.db("DATABASE_URL", default="postgres://mnvibe@localhost/mnvibe")}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Users and authentication ---
AUTH_USER_MODEL = "accounts.User"
AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
]
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",  # new passwords
    # Migrated Drupal hashes, verified once then upgraded on login:
    "mnvibe.legacy.hashers.DrupalBcryptPasswordHasher",
    "mnvibe.legacy.hashers.DrupalSHA512PasswordHasher",
]
ACCOUNT_LOGIN_METHODS = {"email", "username"}
ACCOUNT_SIGNUP_FIELDS = ["email*", "username*", "password1*", "password2*"]
ACCOUNT_EMAIL_VERIFICATION = "mandatory"
LOGIN_REDIRECT_URL = "/my/"

# Approved submissions before a member may publish without moderation.
TRUST_THRESHOLD = env.int("TRUST_THRESHOLD", default=5)

# --- Email ---
vars().update(env.email_url("EMAIL_URL", default="consolemail://"))
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="mnVibe <noreply@localhost>")

# --- Background tasks (Postgres-backed queue, run by `manage.py db_worker`) ---
TASKS = {"default": {"BACKEND": "django_tasks_db.DatabaseBackend"}}

# --- Rich text (TinyMCE, served from our own static files) ---
# Kept deliberately small: the toolbar only offers markup that the nh3
# sanitizer allows, so what editors see is what gets saved.
TINYMCE_DEFAULT_CONFIG = {
    "license_key": "gpl",  # TinyMCE 7 open-source (GPL-2.0-or-later) edition
    "promotion": False,
    "branding": False,
    "menubar": False,
    "height": 360,
    # Only tools whose output survives the sanitizer (mnvibe.core.html).
    "plugins": "autolink link lists table charmap emoticons searchreplace visualblocks code preview fullscreen wordcount",
    "toolbar": (
        "undo redo | blocks | bold italic underline strikethrough superscript subscript | "
        "bullist numlist blockquote hr | link unlink | table | charmap emoticons | "
        "searchreplace removeformat | visualblocks code preview fullscreen"
    ),
    "toolbar_mode": "wrap",
    "table_default_attributes": {},
    "table_default_styles": {},
    "table_appearance_options": False,
    "table_advtab": False,
    "table_cell_advtab": False,
    "table_row_advtab": False,
    "block_formats": "Paragraph=p; Heading=h3; Subheading=h4",
    # Plain tags the sanitizer keeps (TinyMCE's own underline is a styled span).
    "formats": {"underline": {"inline": "u", "exact": True}, "strikethrough": {"inline": "s", "exact": True}},
    "invalid_styles": "color font-size font-family background-color",
}

# --- Locale ---
LANGUAGE_CODE = "en-us"
TIME_ZONE = "America/Chicago"
USE_I18N = False
USE_TZ = True

# --- Static and uploaded files ---
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
# Outside dev, collectstatic gives each file a name with its content hash
# (rows.5a155b1e3f4b.js). Caddy tells browsers to keep static files for a
# year, so a changed file must get a new name or browsers keep the old one.
if ENVIRONMENT != "dev":
    STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.ManifestStaticFilesStorage"},
    }
else:
    STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "mnvibe.core.storage.DevStaticStorage"},
    }
MEDIA_URL = "/media/"
# Largest audio file that can be uploaded. Files already on the server may
# be bigger. Uploads are sent in 8 MB pieces (mnvibe/editing/uploads.py).
AUDIO_UPLOAD_MAX_BYTES = 1024 ** 3  # 1 GB
IMAGE_UPLOAD_MAX_BYTES = 20 * 1024 ** 2  # 20 MB
# Google Maps Embed API key for venue maps (mnvibe/core/maps.py). Blank: no maps.
GOOGLE_MAPS_EMBED_KEY = env("GOOGLE_MAPS_EMBED_KEY", default="")
# Per person: files waiting unsaved at once, and uploads started per window.
UPLOAD_PENDING_MAX_FILES = 20
UPLOAD_PENDING_MAX_BYTES = 2 * 1024 ** 3  # 2 GB
UPLOAD_RATE_LIMIT = (30, 10 * 60)  # 30 uploads per 10 minutes
MEDIA_ROOT = env("MEDIA_ROOT", default="/data/media")
