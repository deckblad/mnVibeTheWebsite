"""Approving and rejecting submissions.

Approving publishes: new items go live (every current and future date, for
a repeating show), and held changes are applied to the live item. On the
site this is only ever called "published"; "Approve" is just the button.

Rejecting sends the work back to the member: new items stay, marked
Rejected, and held changes are kept for them to fix (see
:mod:`mnvibe.moderation.held`). Saving either sends it for review again.
The live item never changes on a rejection.

A new show or media item takes the new things it uses with it
(:mod:`mnvibe.moderation.groups`): approving, rejecting or deleting it does
the same to them, and only the show's member is emailed, about the show.
"""

from django.db import transaction
from django.utils import timezone

from mnvibe.core.models import Status

from . import groups, held, holds, notify
from .models import Change, Submission


class CannotApply(Exception):
    """Held changes no longer fit the live item (say, an artist in the
    lineup was deleted since). ``errors`` says why."""

    def __init__(self, errors):
        super().__init__("; ".join(errors))
        self.errors = errors


def _set_status(item, status, note="") -> None:
    """Give a new item ``status`` (and the moderator's note, shown on its
    page while it's rejected); for a date of a repeating show, its current
    and future dates too (as an edit of its status would)."""
    item.status = status
    item.moderation_note = note
    fields = ["status", "moderation_note", "updated_at"]
    if hasattr(item, "published_at"):
        fields.append("published_at")  # set by save() on publishing: when it was announced
    item.save(update_fields=fields)
    if getattr(item, "follows_series", False):
        item.series.events.filter(detached_from_series=False, ends_at__gte=timezone.now()).exclude(
            status=Status.ARCHIVED).exclude(pk=item.pk).update(
            status=status, moderation_note=note, updated_at=timezone.now())


def approve(submission, moderator, *, tell=True, early=False) -> None:
    """Publish everything in ``submission``, and what's grouped under it.
    ``early``: a Trusted member's Queued submission (holds.queued), published now instead of when its hold
    ends, with the queued new things its show or media item uses.
    Raises CannotApply (and changes nothing) if held changes can't be
    applied any more."""
    with transaction.atomic():
        for child in groups.children(submission):
            approve(child, moderator, tell=False)
        if early:
            for child in holds.queued_with(submission):
                approve(child, moderator, tell=False, early=True)
        _approve(submission, moderator, early=early)
    for change in submission.changes.filter(action=Change.Action.UPDATE):
        held.delete_files(change)
    if tell and not submission.changes.filter(action=Change.Action.CREATE, applied_at__isnull=True).exists():
        notify.decision(submission)  # (one still in its hold: when it goes live, holds.release_due)
    if tell:
        from mnvibe.cases.trusted import review_if_due

        review_if_due(submission.submitter)  # reached the Trusted threshold: a Trusted review case


def _approve(submission, moderator, early=False) -> None:
    now = timezone.now()
    with transaction.atomic():
        for change in submission.changes.select_related("content_type"):
            item = change.item
            if item is None:
                continue
            if change.action == Change.Action.UPDATE and change.applied_at is None:
                # (Already set: the moderator published them, corrected, from the review page.)
                _, _, errors = held.replay(change, commit=True)
                if errors:
                    raise CannotApply(errors)
            elif getattr(item, "status", None) != Status.PUBLISHED:
                if change.action == Change.Action.CREATE and not early and holds.active(item, now):
                    continue  # approved, but it goes live when its hold ends (holds.release_due)
                _set_status(item, Status.PUBLISHED)
            change.applied_at = now
            change.save(update_fields=["applied_at"])
        _decide(submission, moderator, Submission.State.APPROVED, "")


def reject(submission, moderator, note: str = "", *, tell=True) -> None:
    """Turn ``submission`` down, with an optional note for the member. What's
    grouped under it is turned down too, with no note of its own."""
    with transaction.atomic():
        for child in groups.children(submission):
            if child.state == Submission.State.PENDING:
                reject(child, moderator, tell=False)
        for change in submission.changes.select_related("content_type"):
            item = change.item
            if item is None:
                continue
            if change.action == Change.Action.CREATE and getattr(item, "status", None) != Status.PUBLISHED:
                _set_status(item, Status.REJECTED, note.strip())
        _decide(submission, moderator, Submission.State.REJECTED, note)
    if tell:
        notify.decision(submission)


def _decide(submission, moderator, state, note) -> None:
    submission.state = state
    submission.moderator_note = note.strip()
    submission.reviewed_by = moderator
    submission.reviewed_at = timezone.now()
    submission.save(update_fields=["state", "moderator_note", "reviewed_by", "reviewed_at"])


def delete(submission) -> list[str]:
    """Admins only: remove ``submission`` and what it added (say, spam). New
    items are deleted (for a repeating show, its unpublished dates and, if
    nothing is left, the series); held changes are thrown away. Published
    items are never deleted here. Returns why anything couldn't be deleted;
    if so, nothing is."""
    from django.db.models import ProtectedError

    grouped = groups.children(submission)
    try:
        with transaction.atomic():
            for change in submission.changes.select_related("content_type"):
                item = change.item
                if change.action == Change.Action.UPDATE or item is None:
                    continue
                if getattr(item, "status", None) == Status.PUBLISHED:
                    continue
                series = item.series if getattr(item, "follows_series", False) else None
                item.delete()
                if series is not None:
                    series.events.exclude(status=Status.PUBLISHED).delete()
                    if not series.events.exists():
                        series.delete()
            for change in submission.changes.filter(action=Change.Action.UPDATE):
                held.delete_files(change)
            submission.delete()
            for child in grouped:  # after the show, which used them; kept if something else still uses them
                delete(child)
    except ProtectedError as e:
        return [f"{submission}: still used by {', '.join(sorted({str(o) for o in e.protected_objects}))}"]
    return []
