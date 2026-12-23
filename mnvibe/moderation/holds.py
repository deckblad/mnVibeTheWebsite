"""New content waits before it goes live.

So nobody can game the home page or the Shows and Media lists with content that keeps changing or with a flood
of new posts, new items from Trusted members (``core.permissions.waits``) wait Site settings' ``hold_hours`` (24)
after their member's last change before anyone else sees them:

* A **Trusted** member's new item is recorded as approved, as before, but stays Pending until its hold ends,
  then the worker publishes it. Meanwhile it's **Queued** in the moderation queue (:func:`queued`): a
  moderator's Approve publishes it straight away (with the queued new things it uses).
* A **Contributor**'s isn't held: it waits for a moderator, and goes live when approved. (One sent in before
  this changed may still have a hold recorded; it's ignored, as only approved submissions count.)
* The member changing it again starts the hold over (``records.record``); a moderator's or Admin's changes
  don't. Edits to published items aren't held here (a Contributor's still wait for review, as always).

Its announced time (``published_at``) is when it goes live, so it lands at the top of the lists and feeds then.

Contributors and Trusted members (``core.permissions.held_back``) may also add at most ``posts_per_hour`` (5) new shows and media items in any
hour, together; a repeating show counts once. Artists, venues, promoters and labels aren't limited.
"""

import datetime

from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from django_tasks import task

from mnvibe.core.models import Status, site_settings

from .models import Change, Submission


def on() -> bool:
    """Is there a hold at all? (Site settings: 0 hours turns it off.)"""
    return site_settings().hold_hours > 0


OPEN = (Submission.State.PENDING, Submission.State.APPROVED)


def _changes(item):
    """The not-yet-applied changes that create ``item``, in submissions still waiting or approved."""
    return Change.objects.filter(action=Change.Action.CREATE, applied_at__isnull=True,
                                 content_type=ContentType.objects.get_for_model(item), object_id=item.pk,
                                 submission__state__in=OPEN)


def until(item):
    """When ``item``'s hold ends (None: it isn't held). Only a Trusted member's (approved) submissions hold it."""
    if getattr(item, "pk", None) is None or getattr(item, "status", None) == Status.PUBLISHED:
        return None
    return _changes(item).filter(submission__state=Submission.State.APPROVED).aggregate(
        end=Max("submission__hold_until"))["end"]


def active(item, now=None) -> bool:
    """Is ``item`` still in its hold?"""
    end = until(item)
    return end is not None and end > (now or timezone.now())


def start(submission, now=None) -> None:
    """(Re)start ``submission``'s hold: it ends ``hold_hours`` from now. The worker releases it then."""
    now = now or timezone.now()
    submission.hold_until = now + datetime.timedelta(hours=site_settings().hold_hours)
    submission.save(update_fields=["hold_until"])
    at = submission.hold_until + datetime.timedelta(seconds=5)
    transaction.on_commit(lambda: release.using(run_after=at).enqueue())


def queued():
    """Trusted members' submissions waiting out their hold: recorded as approved, their new items not live yet."""
    return Submission.objects.filter(state=Submission.State.APPROVED, auto_approved=True, hold_until__isnull=False,
                                     changes__action=Change.Action.CREATE,
                                     changes__applied_at__isnull=True).distinct()


def is_queued(submission) -> bool:
    return queued().filter(pk=submission.pk).exists()


def queued_with(submission) -> list:
    """The same member's queued submissions adding the new things ``submission``'s show or media item uses."""
    from .groups import _leads, uses

    used = [i for lead in _leads(submission) for i in uses(lead)]
    found = []
    for item in used:
        found += list(queued().filter(submitter_id=submission.submitter_id,
                                      changes__content_type=ContentType.objects.get_for_model(item),
                                      changes__object_id=item.pk).exclude(pk=submission.pk))
    return list({s.pk: s for s in found}.values())


def awaits_moderator(item) -> bool:
    """Is a moderator still to publish ``item`` (a Contributor's, in the queue)?"""
    return _changes(item).filter(submission__state=Submission.State.PENDING).exists()


@task()
def release() -> int:
    """Publish what's due (the worker runs it as each hold ends; the scheduler sweeps hourly too)."""
    return release_due()


def release_due(now=None) -> int:
    """Publish every held item whose hold is over and whose submission is approved, unless its member has
    changed it since (a later hold) or a moderator has yet to publish a newer submission. Returns how many."""
    from . import actions, notify, records

    now = now or timezone.now()
    released, told = 0, set()
    due = (Change.objects.filter(action=Change.Action.CREATE, applied_at__isnull=True,
                                 submission__state=Submission.State.APPROVED, submission__hold_until__lte=now)
           .select_related("content_type", "submission__submitter"))
    for change in due:
        item = change.item
        with transaction.atomic():
            if item is None or getattr(item, "status", None) == Status.PUBLISHED:
                change.applied_at = now
                change.save(update_fields=["applied_at"])
                continue
            if item.status != Status.PENDING or active(item, now) or awaits_moderator(item):
                continue  # a draft again, rejected, archived; or held or waiting for review afresh
            actions._set_status(item, Status.PUBLISHED)
            submissions = list(Submission.objects.filter(pk__in=_changes(item).values("submission")))
            _changes(item).update(applied_at=now)
            records.settle(change.submission.reviewed_by or change.submission.submitter, item)
        released += 1
        for submission in submissions:
            if not submission.auto_approved and submission.pk not in told:
                told.add(submission.pk)
                notify.decision(submission)
    return released


def _posts(user, since):
    from mnvibe.events.models import Event
    from mnvibe.releases.models import Release

    kinds = ContentType.objects.get_for_models(Event, Release).values()
    return Change.objects.filter(action=Change.Action.CREATE, content_type__in=kinds, submission__submitter=user,
                                 submission__created_at__gte=since)


def next_post_at(user, now=None):
    """When ``user`` (held back) may add another show or media item, or None if they may now."""
    now = now or timezone.now()
    limit = site_settings().posts_per_hour
    lately = list(_posts(user, now - datetime.timedelta(hours=1))
                  .order_by("-submission__created_at").values_list("submission__created_at", flat=True)[:limit])
    if len(lately) < limit:
        return None
    return lately[-1] + datetime.timedelta(hours=1)


def new_post(item) -> bool:
    """Would saving ``item`` (None: being added) add a show or media item to the member's count? Yes when it's
    new, or a draft never sent before."""
    if item is None:
        return True
    return getattr(item, "status", None) == Status.DRAFT and not Change.objects.filter(
        content_type=ContentType.objects.get_for_model(item), object_id=item.pk).exists()
