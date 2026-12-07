"""Cloudflare Turnstile: a check that a person, not a script, is signing up.

The widget (Cloudflare's script) puts a token in the form; the server asks
Cloudflare whether it's good. Keys come from .env (TURNSTILE_SITE_KEY,
TURNSTILE_SECRET_KEY; see docs/deployment.md). Without keys there is no
check. Cloudflare's test keys (used in dev) always pass:
https://developers.cloudflare.com/turnstile/troubleshooting/testing/
"""

import json
import logging
import urllib.parse
import urllib.request

from django import forms
from django.conf import settings

VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
#: The form field Cloudflare's script fills in.
RESPONSE_FIELD = "cf-turnstile-response"
FAILED = "We couldn't confirm you're a person. Please try the check again."

log = logging.getLogger(__name__)


def enabled() -> bool:
    return bool(settings.TURNSTILE_SITE_KEY and settings.TURNSTILE_SECRET_KEY)


def verify(token: str, remote_ip: str | None = None) -> bool:
    """Ask Cloudflare whether ``token`` is good. Treated as failed if
    Cloudflare can't be reached."""
    if not token:
        return False
    fields = {"secret": settings.TURNSTILE_SECRET_KEY, "response": token}
    if remote_ip:
        fields["remoteip"] = remote_ip
    request = urllib.request.Request(VERIFY_URL, data=urllib.parse.urlencode(fields).encode())
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return bool(json.load(response).get("success"))
    except (OSError, ValueError):
        log.exception("Turnstile check couldn't reach Cloudflare")
        return False


class TurnstileWidget(forms.Widget):
    template_name = "accounts/turnstile.html"

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        context["site_key"] = settings.TURNSTILE_SITE_KEY
        return context

    def value_from_datadict(self, data, files, name):
        return data.get(RESPONSE_FIELD, "")

    def id_for_label(self, id_):
        """Cloudflare draws the check in its own frame, so the label points at no box; the group is
        named in the template instead."""
        return ""


class TurnstileField(forms.CharField):
    """The check, as a form field. Add it only when :func:`enabled`."""

    widget = TurnstileWidget

    def __init__(self, **kwargs):
        kwargs.setdefault("label", "Security check")
        super().__init__(required=True, error_messages={"required": FAILED}, **kwargs)

    def validate(self, value):
        super().validate(value)
        if not verify(value):
            raise forms.ValidationError(FAILED)
