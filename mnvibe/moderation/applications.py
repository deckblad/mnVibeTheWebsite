"""/moderation/applications (Moderators and Admins): Users asking to be
Contributors, so they can post. Approve gives the role; Reject takes an
optional note, shown to the member, who may apply again.

Members send them from /account/apply (mnvibe.accounts.views.apply).
"""

from django.contrib import messages
from django.db import transaction
from django.db.models import Prefetch
from django.shortcuts import redirect, render
from django.utils import timezone

from mnvibe.accounts import roles
from mnvibe.accounts.models import Application
from mnvibe.core.models import site_settings

from . import notify
from .views import _check, _ids

State = Application.State


def waiting():
    """Applications to decide, oldest first. Left out: members since given
    the Contributor role by hand, blocked (no User role) or deactivated."""
    return (Application.objects.filter(state=State.PENDING, user__is_active=True, user__groups__name=roles.USER)
            .exclude(user__groups__name=roles.CONTRIBUTOR))


def applications(request):
    denied = _check(request)
    if denied:
        return denied
    if request.method == "POST":
        _decide(request)
        return redirect("moderation:applications")
    show = request.GET.get("status", State.PENDING)
    if show not in State.values:
        show = State.PENDING
    found = waiting() if show == State.PENDING else Application.objects.filter(state=show).order_by("-reviewed_at")
    rejected = Application.objects.filter(state=State.REJECTED).select_related("reviewed_by").order_by("-reviewed_at")
    return render(request, "moderation/applications.html", {
        "show": show, "filters": State.choices, "pending": show == State.PENDING,
        "applications": found.select_related("user", "reviewed_by").prefetch_related(
            Prefetch("user__applications", queryset=rejected, to_attr="rejected_applications"),
        )[:site_settings().queue_rows],
    })


@transaction.atomic
def _decide(request):
    decision = request.POST.get("decision")
    # Locked, so two moderators can't both decide it.
    application = (Application.objects.select_for_update(of=("self",)).select_related("user")
                   .filter(pk__in=list(_ids([request.POST.get("application", "")])), state=State.PENDING).first())
    if (application is None or decision not in ("approve", "reject")
            or not waiting().filter(pk=application.pk).exists()):
        messages.error(request, "Nothing was decided. That application isn't waiting any more.")
        return
    approved = decision == "approve"
    application.state = State.APPROVED if approved else State.REJECTED
    application.note = "" if approved else request.POST.get("note", "").strip()
    application.reviewed_at = timezone.now()
    application.reviewed_by = request.user
    application.save()
    if approved:
        roles.give(application.user, roles.CONTRIBUTOR, quiet=True)  # the decision email below says it
        messages.success(request, f"{application.user} is now a Contributor.")
    else:
        messages.success(request, f"Rejected {application.user}'s application.")
    notify.application_decided(application)
