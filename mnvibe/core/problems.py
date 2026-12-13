"""The back office's Problems list: what goes wrong for visitors, so common trouble is easy to spot. Errors
themselves go to GlitchTip (:mod:`mnvibe.core.errors`); this records the rest:

* missing pages (404s), with the page that linked to them, leaving out bots' probes (wp-login.php, .env ...);
* form errors: which form and field, and the message, never what was typed;
* failed sign-ins: the sign-in and two-factor forms' errors, with no username;
* slow pages: slower than Site settings' "Slow page";
* member reports, from the footer's "Report a problem" (signed-in members only).

Repeats add to one row's count (and reopen it if it was resolved); rows go after :data:`KEEP_DAYS`.
"""

import contextvars
import logging
import re
from datetime import timedelta
from time import monotonic

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import F
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme

from .errors import role
from .models import Problem, site_settings

log = logging.getLogger(__name__)

#: How long rows stay (the same as GlitchTip's).
KEEP_DAYS = 90

#: The quickest a page can be and still count as slow (Site settings can't go lower), so most requests never
#: read the settings.
SLOWEST_LIMIT_MS = 500

#: Addresses only bots ask for: probes for other sites' software and secrets.
BOT_PROBE = re.compile(
    r"\.(php\d?|aspx?|jsp|cgi|env|ini|bak|old|sql|swp|git|ds_store|yml|yaml|config)(/|$)"
    r"|^/(wp-|wordpress|cgi-bin|phpmyadmin|pma|xmlrpc|vendor/|\.(?!well-known/))",
    re.IGNORECASE)

#: Paths left out: the back office (its forms and slow pages are the staff's own), and the error tunnel.
SKIPPED = ("/admin/", "/errors/")

_form_errors: contextvars.ContextVar[list | None] = contextvars.ContextVar("form_errors", default=None)


def _clip(text: str, length: int = 500) -> str:
    return text if len(text) <= length else text[: length - 1] + "…"


def record(kind: str, page: str, detail: str = "", *, last_url: str = "", referrer: str = "", user=None):
    """Count one more of this problem (kind, page and detail), reopening it if it was resolved."""
    page, last_url, referrer = _clip(page), _clip(last_url), _clip(referrer)
    detail = _clip(detail, 2000)
    now = timezone.now()
    changes = {"last_seen": now, "resolved": False, "role": role(user)}
    if last_url:
        changes["last_url"] = last_url
    if referrer:
        changes["referrer"] = referrer
    try:
        row = Problem.objects.filter(kind=kind, page=page, detail=detail).first()
        if row is None:
            Problem.objects.create(kind=kind, page=page, detail=detail, first_seen=now, **changes)
        else:
            Problem.objects.filter(pk=row.pk).update(count=F("count") + 1, **changes)
    except Exception:  # recording a problem must never break the page
        log.exception("couldn't record a %s problem on %s", kind, page)


def _route(request) -> str:
    """The page's address pattern (/show/<str:slug>/edit), so every show's edit page counts as one."""
    match = getattr(request, "resolver_match", None)
    return f"/{match.route}" if match and match.route else request.path


def _sign_in_form(form) -> bool:
    from allauth.account.forms import LoginForm
    from allauth.mfa.base.forms import AuthenticateForm

    return isinstance(form, (LoginForm, AuthenticateForm))


def _note_form_errors(form):
    """Kept for the request's end (:class:`Recorder`): the form's errors, as "Field: message"."""
    found = _form_errors.get()
    if found is None or not form._errors:
        return
    lines = []
    for name, errors in form._errors.items():
        field = form.fields.get(name)
        label = (field.label if field and field.label else name.replace("_", " ").capitalize())
        for message in errors:
            lines.append(message if name == "__all__" else f"{label}: {message}")
    found.append((form, lines))


def watch_forms():
    """Note every form's errors once it is checked (called once, from CoreConfig.ready)."""
    full_clean = forms.BaseForm.full_clean

    def checked(form):
        full_clean(form)
        _note_form_errors(form)

    forms.BaseForm.full_clean = checked


class Recorder:
    """Middleware: records missing pages, form errors, failed sign-ins and slow pages. Sits before the legacy
    redirects, so an old Drupal address that redirects isn't missing."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path.startswith(SKIPPED):
            return self.get_response(request)
        found = []
        token = _form_errors.set(found)
        started = monotonic()
        try:
            response = self.get_response(request)
        finally:
            _form_errors.reset(token)
        took_ms = (monotonic() - started) * 1000
        user = getattr(request, "user", None)

        if response.status_code == 404 and not BOT_PROBE.search(request.path):
            record(Problem.Kind.MISSING, request.path, referrer=request.headers.get("Referer", ""), user=user)
        if request.method == "POST":
            for form, lines in found:
                kind = Problem.Kind.SIGN_IN if _sign_in_form(form) else Problem.Kind.FORM
                for line in lines:
                    record(kind, _route(request), f"{type(form).__name__}: {line}", last_url=request.path,
                           user=user)
        if took_ms >= SLOWEST_LIMIT_MS and took_ms >= site_settings().slow_page_ms:
            record(Problem.Kind.SLOW, _route(request), f"{request.method}, {took_ms / 1000:.1f} s",
                   last_url=request.path, user=user)
        return response


def clear_old():
    """Delete rows not seen for :data:`KEEP_DAYS` days. Returns how many went."""
    return Problem.objects.filter(last_seen__lt=timezone.now() - timedelta(days=KEEP_DAYS)).delete()[0]


class ReportForm(forms.Form):
    page = forms.CharField(widget=forms.HiddenInput, max_length=500)
    description = forms.CharField(label="What went wrong?", max_length=2000, widget=forms.Textarea(attrs={"rows": 6}))


def _local(request, address: str) -> str:
    """``address`` if it's a page on this site, else the home page."""
    ok = address.startswith("/") and url_has_allowed_host_and_scheme(
        address, allowed_hosts={request.get_host()}, require_https=request.is_secure())
    return address if ok else "/"


@login_required
def report(request):
    """Report a problem (the footer link): the member says what went wrong on the page they came from."""
    if request.method == "POST":
        form = ReportForm(request.POST)
        if form.is_valid():
            page = _local(request, form.cleaned_data["page"])
            now = timezone.now()
            Problem.objects.create(kind=Problem.Kind.REPORT, page=_clip(page), detail=form.cleaned_data["description"],
                                   member=request.user, role=role(request.user), first_seen=now, last_seen=now)
            messages.success(request, "Thanks, your report was sent.")
            return redirect(page)
    else:
        form = ReportForm(initial={"page": _local(request, request.GET.get("page", "/"))})
    return render(request, "core/report_problem.html", {"form": form, "back": _local(request, form["page"].value())})
