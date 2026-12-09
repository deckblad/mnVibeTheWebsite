"""Two-factor sign-in (allauth.mfa): an authenticator app, recovery codes
and passkeys. Optional for members; Moderators, Admins and staff must set up
an authenticator app or a passkey before they can do anything else."""

from base64 import urlsafe_b64encode
from hashlib import sha256

from allauth.mfa.models import Authenticator
from cryptography.fernet import Fernet
from django.conf import settings
from django.contrib import messages
from django.shortcuts import redirect
from django.urls import Resolver404, resolve

from . import roles

#: Kinds that count as a second step (recovery codes only back them up).
SECOND_STEPS = (Authenticator.Type.TOTP, Authenticator.Type.WEBAUTHN)


def fernet() -> Fernet:
    """Encrypts the authenticator app secrets and the recovery codes' seed in
    the database (MFAAdapter), so a copy of the database (a backup, a refresh
    of staging) can't make codes. The key comes from SECRET_KEY, which lives
    only in .env: changing SECRET_KEY means everyone sets up two-factor again."""
    return Fernet(urlsafe_b64encode(sha256(b"mnvibe two-factor:" + settings.SECRET_KEY.encode()).digest()))


def encrypted(text: str) -> bool:
    """Fernet tokens start with this (version byte 0x80, base64)."""
    return text.startswith("gAAAAA")


def required(user) -> bool:
    if settings.SKIP_TWO_FACTOR:  # dev only (settings.py)
        return False
    return user.is_authenticated and (user.is_staff or roles.has_role(user, roles.MODERATOR, roles.ADMIN))


def has_second_step(user) -> bool:
    return Authenticator.objects.filter(user=user, type__in=SECOND_STEPS).exists()


class Required:
    """Middleware: sends a Moderator, Admin or staff member without two-factor
    sign-in to the Security tab until they've set it up."""

    ALLOWED = ("account_logout", "account_reauthenticate", "account_change_password")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if required(request.user) and not request.path.startswith(("/static/", "/files/")):
            try:
                name = resolve(request.path_info).url_name or ""
            except Resolver404:  # not a page: Django adds the missing slash, or it's Not found
                return self.get_response(request)
            if not (name.startswith("mfa_") or name in self.ALLOWED) and not has_second_step(request.user):
                messages.warning(request, "Moderators and Admins need two-factor sign-in. "
                                          "Set up an authenticator app or a passkey to go on.", fail_silently=True)
                return redirect("mfa_index")
        return self.get_response(request)
