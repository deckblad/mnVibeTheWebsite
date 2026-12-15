"""Error tracking: errors go to GlitchTip, mnVibe's self-hosted error tracker (docs/deployment.md, "Error tracking
(GlitchTip)"), when ``SENTRY_DSN`` is set (staging and production; dev has none).

* The server's errors go straight there (``sentry-sdk``, set up in settings).
* Visitors' browsers send theirs to :func:`tunnel` (``/errors/``), which passes them on, so GlitchTip stays on the
  local network and visitors' addresses never reach it.

No personal data goes with them: no IP addresses, cookies, form contents, local variables or user details. Each
error carries only the member's highest role (:func:`role`), so problems can be told apart by who hits them.
"""

import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from django.conf import settings
from django.http import Http404, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from mnvibe.accounts.roles import ADMIN, CONTRIBUTOR, MODERATOR, TRUSTED, USER, WRITER, roles

#: The most a browser's error report may be (bigger ones are turned away).
MAX_REPORT = 256 * 1024


def role(user) -> str:
    """The member's highest role, or "Visitor" when nobody is signed in."""
    if not (user and user.is_authenticated):
        return "Visitor"
    held = roles(user)
    return next((name for name in (ADMIN, MODERATOR, WRITER, TRUSTED, CONTRIBUTOR, USER) if name in held), "Member")


class RoleTag:
    """Middleware: errors in this request are tagged with the member's role (worked out only if one happens)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if settings.SENTRY_DSN:
            import sentry_sdk

            def tag(event, hint):
                event.setdefault("tags", {})["role"] = role(getattr(request, "user", None))
                return event

            sentry_sdk.get_isolation_scope().add_event_processor(tag)
        return self.get_response(request)


def _envelope_url(dsn: str) -> str:
    """Where GlitchTip takes reports for the project in ``dsn``."""
    parts = urlsplit(dsn)
    host = parts.hostname + (f":{parts.port}" if parts.port else "")
    return f"{parts.scheme}://{host}/api/{parts.path.strip('/')}/envelope/?sentry_key={parts.username}"


@csrf_exempt
@require_POST
def tunnel(request):
    """Pass a browser's error report on to GlitchTip, for mnVibe's own project only (it's not an open relay)."""
    if not settings.SENTRY_DSN:
        raise Http404
    if int(request.META.get("CONTENT_LENGTH") or 0) > MAX_REPORT:
        return HttpResponse(status=413)
    body = request.body
    try:
        header = json.loads(body.split(b"\n", 1)[0] or b"{}")
    except ValueError:
        return HttpResponse(status=400)
    ours = urlsplit(settings.SENTRY_DSN)
    theirs = urlsplit(str(header.get("dsn", "")))
    if (theirs.username, theirs.hostname, theirs.port, theirs.path) != (ours.username, ours.hostname, ours.port,
                                                                        ours.path):
        return HttpResponse(status=400)
    forward = Request(_envelope_url(settings.SENTRY_DSN), data=body, method="POST",
                      headers={"Content-Type": "application/x-sentry-envelope"})
    try:
        with urlopen(forward, timeout=5) as answer:  # our own GlitchTip, from settings
            return HttpResponse(status=answer.status)
    except HTTPError as error:
        return HttpResponse(status=error.code)
    except URLError:
        return HttpResponse(status=502)
