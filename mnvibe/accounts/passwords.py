"""Password rules (NIST SP 800-63B): long, any characters, not a known
breached or common password, not built from the site's or the member's own
names. No rules about which kinds of characters to use, and no expiry.

The list of breached and common passwords (`data/common-passwords.txt.gz`)
is SecLists' (MIT licence): the NCSC's 100,000 most used passwords, plus
every password of 15 or more characters in the Pwdb top million.
"""

import re
from functools import cache
from pathlib import Path

from django.contrib import messages
from django.contrib.auth.password_validation import CommonPasswordValidator
from django.core.exceptions import ValidationError
from django.shortcuts import redirect
from django.urls import reverse

COMMON_PASSWORDS = Path(__file__).resolve().parent / "data" / "common-passwords.txt.gz"
SITE_WORDS = ["mnvibe"]
CHANGE_REQUIRED = "password_change_required"  # session key, set at sign-in


class MaximumLengthValidator:
    def __init__(self, max_length=128):
        self.max_length = max_length

    def validate(self, password, user=None):
        if len(password) > self.max_length:
            raise ValidationError(f"This password is too long. It can have at most {self.max_length} characters.",
                                  code="password_too_long")

    def get_help_text(self):
        return f"Your password can have at most {self.max_length} characters."


class ContextWordsValidator:
    """Refuses a password that's just the site's name, the username, the
    email address or the display name with numbers or symbols around it
    (`mnvibe2024!!!!!!!`). Longer passwords that only include one of them
    are fine."""

    def validate(self, password, user=None):
        words = list(SITE_WORDS)
        if user is not None:
            words += [getattr(user, "username", ""), (getattr(user, "email", "") or "").split("@")[0]]
            words += re.split(r"\W+", getattr(user, "display_name", "") or "")
        rest = password.lower()
        found = False
        for word in sorted({w.lower() for w in words if len(w) >= 3}, key=len, reverse=True):
            if word in rest:
                found = True
                rest = rest.replace(word, "")
        if found and len(re.sub(r"[\W\d_]", "", rest)) < 4:
            raise ValidationError("This password is too close to your name or the site's name.",
                                  code="password_too_similar")

    def get_help_text(self):
        return "Your password can't be just your name or the site's name with numbers or symbols."


@cache
def _common():
    return CommonPasswordValidator(COMMON_PASSWORDS)


def is_breached(password: str) -> bool:
    """On the list of breached and common passwords (any length)."""
    try:
        _common().validate(password)
    except ValidationError:
        return True
    return False


class ChangeRequired:
    """Middleware: a member who signed in with a breached password sees only
    the password change page (and can log out) until they've changed it."""

    ALLOWED = ("account_change_password", "account_logout")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.session.get(CHANGE_REQUIRED) and request.user.is_authenticated:
            allowed = [reverse(name) for name in self.ALLOWED]
            if request.path not in allowed and not request.path.startswith(("/static/", "/files/")):
                messages.warning(request, "Your password is on a list of breached passwords. "
                                          "Choose a new one to go on.", fail_silently=True)
                return redirect("account_change_password")
        return self.get_response(request)
