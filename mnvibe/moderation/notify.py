"""Emails about the review queue. Members choose them in Account settings →
Notifications, and all but "Role change" start off; see :class:`mnvibe.accounts.models.Notifications`.

* Members hear, unless they turned "Role change" off, when they're given or
  lose the Contributor, Trusted, Writer or Moderator role (:func:`role_changed`)
  and what was decided on their application to post (:func:`application_decided`).
* Members who ticked it hear when what they submitted is published or
  rejected, with the moderator's note.
  Members whose work publishes straight away (Trusted and up) aren't sent these.
* Moderators and Admins who chose "each" get an email per new submission
  they can review, and per application to be a Contributor; those who chose "daily" get a summary each morning
  (:func:`send_daily_summaries`, run by the scheduler), only on days with
  something waiting.

Emails are sent by the worker after the change is saved, so pages stay
fast. Subjects start with the site's address (e.g. [staging.mnvibe.com])
so it's clear which copy of the site sent them.
"""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import EmailMessage
from django.db import transaction
from django.db.models import Q
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django_tasks import task

from mnvibe.accounts.models import Notifications
from mnvibe.core.mail import KIND_HEADER
from mnvibe.core.models import site_settings


def site_url(path: str = "") -> str:
    """``path`` on the canonical site (SITE_DOMAIN), for links in emails."""
    from mnvibe.core.seo import absolute

    return absolute(path or "")


@task()
def send_email(to: str, subject: str, body: str) -> None:
    EmailMessage(f"[{settings.SITE_DOMAIN}] {subject}", body, site_settings().from_email, [to],
                 headers={KIND_HEADER: "notification"}).send()


def _send_later(user, subject: str, template: str, context: dict) -> None:
    if not user.email:
        return
    body = render_to_string(template, {"user": user, "site": site_url(), **context})
    transaction.on_commit(lambda: send_email.enqueue(user.email, subject, body))


def describe(submission) -> list[dict]:
    """What a submission holds, for emails and the queue: [{"what", "item",
    "url"}]. "New artist", "Changes to show"..."""
    from mnvibe.editing.views import noun

    from .models import Change

    out = []
    for change in submission.changes.select_related("content_type"):
        item = change.item
        if item is None:
            continue
        kind = noun(type(item))
        new = change.action == Change.Action.CREATE
        what = f"New {kind}" if new else f"Changes to {kind}"
        status = item.get_status_display() if new and hasattr(item, "get_status_display") else "Published, changes waiting"
        out.append({"what": what, "kind": kind.capitalize(), "status": status, "item": item,
                    "url": item.get_absolute_url(), "change": change})
    return out


def reviewers_for(submission):
    """Moderators and Admins who may review ``submission``."""
    from mnvibe.accounts.roles import MODERATOR
    from mnvibe.core.permissions import can_edit

    items = [row["item"] for row in describe(submission)]
    people = get_user_model().objects.filter(Q(is_superuser=True) | Q(groups__name=MODERATOR), is_active=True).distinct()
    return [p for p in people if p.pk != submission.submitter_id and all(can_edit(p, i) for i in items)]


def new_submission(submission) -> None:
    """Tell reviewers who chose "each" about a new submission."""
    rows = describe(submission)
    if not rows:
        return
    for person in reviewers_for(submission):
        if person.notifications.queue != Notifications.Queue.EACH:
            continue
        _send_later(person, f"Waiting for review: {rows[0]['item']}", "moderation/email/new_submission.txt", {
            "submission": submission, "rows": rows, "review_url": site_url(reverse("moderation:detail", args=[submission.pk])),
        })


def new_application(application) -> None:
    """Tell Moderators and Admins who chose "each" that someone applied to be a Contributor."""
    from mnvibe.accounts.roles import MODERATOR

    people = get_user_model().objects.filter(
        Q(is_superuser=True) | Q(groups__name=MODERATOR), is_active=True,
        notification_settings__queue=Notifications.Queue.EACH).distinct()
    for person in people:
        _send_later(person, f"Application: {application.user}", "moderation/email/new_application.txt", {
            "application": application, "review_url": site_url(reverse("moderation:applications"))})


def application_decided(application) -> None:
    """Tell a member whether their application was approved, unless they turned "Role change" emails off."""
    if not application.user.notifications.role_changes:
        return
    approved = application.state == application.State.APPROVED
    _send_later(application.user, "Application approved" if approved else "Application not approved",
                "moderation/email/application_decided.txt", {
                    "application": application, "approved": approved, "account_url": site_url(reverse("my")),
                    "apply_url": site_url(reverse("account_apply"))})


def role_changed(member, given=(), taken=()) -> None:
    """Tell a member they were given or lost roles, unless they turned it off."""
    if not (given or taken) or not member.is_active or not member.notifications.role_changes:
        return
    names = ", ".join([*given, *taken])
    _send_later(member, f"Role change: {names}", "moderation/email/role_changed.txt", {
        "given": list(given), "taken": list(taken), "account_url": site_url(reverse("my")),
    })


def decision(submission) -> None:
    """Tell the member their submission was published or rejected, if they
    asked to hear."""
    from mnvibe.core.permissions import publishes_directly

    member = submission.submitter
    if publishes_directly(member):
        return
    published = submission.state == submission.State.APPROVED
    if not (member.notifications.published if published else member.notifications.rejected):
        return
    rows = describe(submission)
    first = rows[0]["item"] if rows else "your submission"
    subject = f"Published: {first}" if published else f"Not published: {first}"
    _send_later(member, subject, "moderation/email/decision.txt", {
        "submission": submission, "rows": rows, "published": published,
        "links": [site_url(row["url"]) for row in rows],
    })


def waiting_for(person) -> list:
    """Submissions waiting that ``person`` may review, oldest first; one per
    group (a new show with the new things it uses: see groups.py)."""
    from .groups import top_level
    from .models import Submission

    return top_level(reviewable_by(person, Submission.objects.filter(state=Submission.State.PENDING)
                                   .order_by("submitted_at")))


def reviewable_by(person, submissions, limit=None) -> list:
    """Those of ``submissions`` that ``person`` may review: not their own,
    and about items (still there) they may edit. At most ``limit``."""
    from mnvibe.core.permissions import can_edit

    found = []
    for submission in submissions.exclude(submitter=person).select_related("submitter"):
        items = [row["item"] for row in describe(submission)]
        if items and all(can_edit(person, i) for i in items):
            found.append(submission)
            if limit and len(found) >= limit:
                break
    return found


def send_daily_summaries(now=None) -> int:
    """Send today's summary to everyone who chose it, once a day after
    the summary hour (Site settings, Central time), if something is waiting for them. Returns how many were sent."""
    from mnvibe.core.permissions import moderates

    from .applications import waiting as waiting_applications

    local = timezone.localtime(now or timezone.now())
    if local.hour < site_settings().summary_hour:
        return 0
    sent = 0
    choices = Notifications.objects.filter(queue=Notifications.Queue.DAILY, user__is_active=True).exclude(
        summary_sent_on=local.date()).select_related("user")
    for choice in choices:
        choice.summary_sent_on = local.date()
        choice.save(update_fields=["summary_sent_on"])
        if not moderates(choice.user):
            continue
        waiting = waiting_for(choice.user)
        applications = list(waiting_applications().select_related("user"))
        if not (waiting or applications):
            continue
        _send_later(choice.user, f"{len(waiting) + len(applications)} waiting for review", "moderation/email/daily_summary.txt", {
            "waiting": [{"submission": s, "rows": describe(s)} for s in waiting],
            "queue_url": site_url(reverse("moderation:queue")),
            "applications": applications, "applications_url": site_url(reverse("moderation:applications")),
        })
        sent += 1
    return sent
