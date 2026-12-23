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
# The folder for the nightly rolling database backups (mnvibe/core/backups.py):
# a path on the VM, e.g. /mnt/nas/rollingBackups, mounted into the web and
# scheduler containers at /data/rolling-backups by docker-compose.yml.
# Unset, no rolling backups on the NAS.
ROLLING_BACKUP_HOST_DIR = env("ROLLING_BACKUP_DIR", default="")
ROLLING_BACKUP_DIR = "/data/rolling-backups" if ROLLING_BACKUP_HOST_DIR else ""
ALLOWED_HOSTS = [SITE_DOMAIN, *EXTRA_HOSTS, "localhost", "127.0.0.1", "web"]
CSRF_TRUSTED_ORIGINS = [f"https://{h}" for h in (SITE_DOMAIN, *EXTRA_HOSTS)]
if DEBUG:
    # A VS Code tunnel: forwarded to localhost on the desktop, or a devtunnels.ms link in vscode.dev.
    ALLOWED_HOSTS += [".devtunnels.ms"]
    CSRF_TRUSTED_ORIGINS += ["http://localhost:8000", "http://127.0.0.1:8000", "https://*.devtunnels.ms"]
# Caddy (and Cloudflare in front of it) terminate HTTPS and say so in this header.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = not DEBUG
# Browsers that have seen the site over HTTPS refuse plain HTTP for a year.
# Only this hostname, not subdomains; the http-to-https redirect itself is
# done by Cloudflare (or Caddy, on a VM that faces the internet directly).
SECURE_HSTS_SECONDS = 0 if ENVIRONMENT == "dev" else 365 * 24 * 60 * 60
SILENCED_SYSTEM_CHECKS = ["security.W008"]  # SECURE_SSL_REDIRECT: see above
CSRF_FAILURE_VIEW = "mnvibe.core.views.csrf_failure"

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",  # allauth's passkey list ("Last used 2 days ago")
    "django.contrib.sitemaps",
    "django.contrib.postgres",  # site search (mnvibe.core.search)
    "allauth",
    "allauth.account",
    "allauth.mfa",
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
    "mnvibe.cases",
    "mnvibe.editing",
    "mnvibe.legacy",
    "mnvibe.network",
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
    "mnvibe.core.errors.RoleTag",  # errors (to GlitchTip) say the member's role
    "mnvibe.accounts.passwords.ChangeRequired",  # after sign-in with a breached password
    "mnvibe.accounts.two_factor.Required",  # Moderators and Admins set up two-factor first
    "mnvibe.core.problems.Recorder",  # missing pages, form errors, failed sign-ins, slow pages (back office)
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
# NIST SP 800-63B rules (mnvibe/accounts/passwords.py), checked when a password
# is set (sign-up, change, reset). At sign-in only the breached list is
# checked: a password on it must be changed before going on.
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
     "OPTIONS": {"user_attributes": ["username", "display_name", "email"]}},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 15}},
    {"NAME": "mnvibe.accounts.passwords.MaximumLengthValidator", "OPTIONS": {"max_length": 128}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
     "OPTIONS": {"password_list_path": BASE_DIR / "mnvibe" / "accounts" / "data" / "common-passwords.txt.gz"}},
    {"NAME": "mnvibe.accounts.passwords.ContextWordsValidator"},
]
# allauth's sign-in and sign-up rate limits count per visitor address. Behind
# Caddy every request comes from Caddy's address, so Caddy passes the
# visitor's real one in this header (see Caddyfile). Dev has no Caddy.
if ENVIRONMENT != "dev":
    ALLAUTH_TRUSTED_CLIENT_IP_HEADER = "X-Client-IP"
ACCOUNT_LOGIN_METHODS = {"email", "username"}
ACCOUNT_SIGNUP_FIELDS = ["email*", "username*", "password1*", "password2*"]
ACCOUNT_EMAIL_VERIFICATION = "mandatory"
# One email address per account. Changing it adds the new address, and the
# old one is removed once the new one is confirmed; until then the old one
# still works.
ACCOUNT_CHANGE_EMAIL = True
ACCOUNT_FORMS = {
    "login": "mnvibe.accounts.forms.LoginForm",
    "signup": "mnvibe.accounts.forms.SignupForm",
    "change_password": "mnvibe.accounts.forms.ChangePasswordForm",
    "set_password": "mnvibe.accounts.forms.SetPasswordForm",
    "reset_password_from_key": "mnvibe.accounts.forms.ResetPasswordKeyForm",
}
ACCOUNT_ADAPTER = "mnvibe.accounts.adapters.AccountAdapter"
# Security emails (password, email address or two-factor changed). Account
# emails, so they always send.
ACCOUNT_EMAIL_NOTIFICATIONS = True
# A password reset for an address with no account sends nothing (allauth
# would otherwise email that address to say there's no account). The page
# reads the same either way, so it doesn't show which addresses have accounts.
ACCOUNT_EMAIL_UNKNOWN_ACCOUNTS = False

# Two-factor sign-in (mnvibe/accounts/two_factor.py): an authenticator app,
# recovery codes, and passkeys, which can also sign in without a password.
# Passkeys need HTTPS; dev allows http://localhost only.
MFA_SUPPORTED_TYPES = ["totp", "recovery_codes", "webauthn"]
# Before changing two-factor settings: the password, or the second step. Not
# an emailed code, which would let anyone with the mailbox add their own app.
ACCOUNT_REAUTHENTICATION_METHODS = ("password", "mfa")
MFA_PASSKEY_LOGIN_ENABLED = True
MFA_TOTP_ISSUER = "mnVibe"
MFA_ADAPTER = "mnvibe.accounts.adapters.MFAAdapter"
# Recovery codes are shown once, when they're made; lost ones are replaced by
# making a new set.
MFA_RECOVERY_CODES_SHOW_ONCE = True
MFA_WEBAUTHN_ALLOW_INSECURE_ORIGIN = ENVIRONMENT == "dev"
# Dev only: DEV_SKIP_TWO_FACTOR=true in .env lets Moderators and Admins sign in
# with just their password (no code or passkey asked, none needed). Ignored
# anywhere DJANGO_ENV isn't dev.
SKIP_TWO_FACTOR = ENVIRONMENT == "dev" and env.bool("DEV_SKIP_TWO_FACTOR", default=False)
# Links in emails. Servers are
# reached over HTTPS through Cloudflare even where Caddy itself sees HTTP.
ACCOUNT_DEFAULT_HTTP_PROTOCOL = "http" if ENVIRONMENT == "dev" else "https"
LOGIN_REDIRECT_URL = "/account/profile"
# Log out is a button in the footer (a form, so other sites can't log
# members out), so there's no "are you sure?" page. Then the log-in page.
ACCOUNT_LOGOUT_REDIRECT_URL = "account_login"

# Cloudflare Turnstile on the sign-up form (mnvibe/accounts/turnstile.py).
# Blank: no check. Dev uses Cloudflare's test keys, which always pass.
TURNSTILE_SITE_KEY = env("TURNSTILE_SITE_KEY", default="")
TURNSTILE_SECRET_KEY = env("TURNSTILE_SECRET_KEY", default="")



# --- Email ---
vars().update(env.email_url("EMAIL_URL", default="consolemail://"))
# Every email is queued for the worker, which sends it with EMAIL_URL's backend and tries again later when the mail
# server says "not now" (mnvibe/core/mail.py).
EMAIL_DELIVERY_BACKEND = EMAIL_BACKEND  # noqa: F821 (set by the line above)
EMAIL_BACKEND = "mnvibe.core.mail.QueuedBackend"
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
    # Dark editor to match the site.
    "skin": "oxide-dark",
    "content_css": "dark",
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
    "block_formats": "Paragraph=p; Heading=h2; Subheading=h3; Small heading=h4",
    # Plain tags the sanitizer keeps (TinyMCE's own underline is a styled span).
    "formats": {"underline": {"inline": "u", "exact": True}, "strikethrough": {"inline": "s", "exact": True}},
    # No inline styles at all (the sanitizer drops them on save anyway), so
    # pasted colors, backgrounds and fonts never show while editing.
    "valid_styles": {"*": ""},
    # Links stay as typed: "/account/apply" isn't rewritten relative to the edit page ("../../account/apply"),
    # which breaks wherever the text shows deeper in the site; links to this site's own host lose the host.
    "relative_urls": False,
    "remove_script_host": True,
    # The browser checks spelling, and a right-click opens its own menu (with spelling suggestions), not TinyMCE's.
    "browser_spellcheck": True,
    "contextmenu": False,
}

# The version running, shown in the header's system line. deploy.sh passes the image tag
# (git describe) to the containers; local development shows "dev".
APP_VERSION = env("APP_VERSION", default="dev")

# Error tracking (mnvibe/core/errors.py, docs/deployment.md "Error tracking (GlitchTip)"): errors go to our own
# GlitchTip when SENTRY_DSN is set (dev has none). No personal data: no IP addresses, cookies, request bodies,
# local variables or user details; only the member's role (core.errors.RoleTag).
SENTRY_DSN = env("SENTRY_DSN", default="")
if SENTRY_DSN:
    import sentry_sdk

    # No personal data: no user details, cookies, request bodies, SQL values or local variables.
    sentry_sdk.init(dsn=SENTRY_DSN, environment=ENVIRONMENT, release=APP_VERSION, traces_sample_rate=0,
                    data_collection={"user_info": False, "cookies": {"mode": "off"}, "http_bodies": [],
                                     "database_query_data": False, "stack_frame_variables": False})

# Links on the back office's Site health page (mnvibe/core/health.py): GlitchTip and Umami on the local network.
GLITCHTIP_URL = env("GLITCHTIP_URL", default="http://10.0.0.170:8000")
UMAMI_URL = env("UMAMI_URL", default="http://10.0.0.170:3000")

# Server logs (docker compose logs web): warnings and worse from everything, info from mnVibe's own code, one line
# each with the time and where it came from. Errors also go to GlitchTip (above); what goes wrong for visitors is
# listed in the back office's Problems (mnvibe/core/problems.py).
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"line": {"format": "{asctime} {levelname} {name}: {message}", "style": "{"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "line"}},
    "root": {"handlers": ["console"], "level": "WARNING"},
    # Django's own logger would also print through its default handler; one line each is enough.
    "loggers": {"mnvibe": {"level": "INFO"},
                "django": {"handlers": ["console"], "level": "WARNING", "propagate": False}},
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
MEDIA_URL = "/files/"
# Largest audio file that can be uploaded. Files already on the server may
# be bigger. Uploads are sent in 8 MB pieces (mnvibe/editing/uploads.py).
# Google Maps Embed API key for venue maps (mnvibe/core/maps.py). Blank: no maps.
GOOGLE_MAPS_EMBED_KEY = env("GOOGLE_MAPS_EMBED_KEY", default="")
# Per person: files waiting unsaved at once, and uploads started per window.
UPLOAD_PENDING_MAX_FILES = 20
UPLOAD_PENDING_MAX_BYTES = 2 * 1024 ** 3  # 2 GB
MEDIA_ROOT = env("MEDIA_ROOT", default="/data/media")
