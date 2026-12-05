"""Recording members' work as submissions.

Every add or edit by someone other than an Admin is recorded. A member
with only the User role gets a pending submission (the review queue);
everyone else's is recorded as approved straight away, so moderators can
look back at it and the Trusted review can count it.

Published and approved are the same thing: publishing an item, however
it's done, settles the submissions waiting on it (:func:`settle`). The
site itself only ever says "published".
"""

from django.contrib.contenttypes.models import ContentType
from django.utils import timezone

from mnvibe.core.models import Status
from mnvibe.core.permissions import is_admin, publishes_directly

from .models import Change, Submission


def status_for(user, item) -> str:
    """The status a save by ``user`` (who has no status box) gives ``item``.

    Members who publish directly publish new items and ones still waiting
    for review (say, added before they were made Trusted), and leave the
    rest as they are. Anything a User adds or changes waits for review.
    """
    if not publishes_directly(user):
        return Status.PENDING
    if item.status in (Status.DRAFT, Status.PENDING):
        return Status.PUBLISHED
    return item.status


def settle(user, item) -> int:
    """``item`` is published, so other members' submissions that added it
    are approved, with ``user`` as the reviewer. (``user``'s own are handled
    by :func:`record`.) For a repeating show, the same goes for every
    published date of its series. Returns how many were settled."""
    if getattr(item, "status", None) != Status.PUBLISHED:
        return 0
    pks = [item.pk]
    if getattr(item, "series_id", None):
        pks += list(item.series.events.filter(status=Status.PUBLISHED).values_list("pk", flat=True))
    waiting = Submission.objects.filter(
        state=Submission.State.PENDING, changes__action=Change.Action.CREATE,
        changes__content_type=ContentType.objects.get_for_model(item), changes__object_id__in=pks,
    ).exclude(submitter=user).values("pk")
    return Submission.objects.filter(pk__in=waiting).update(
        state=Submission.State.APPROVED, reviewed_by=user, reviewed_at=timezone.now())


def record(user, item, *, was_published: bool) -> Submission | None:
    """Note that ``user`` saved ``item``. Admins' saves aren't recorded.
    Changes a User makes to an item already waiting join its submission."""
    if not hasattr(item, "status"):
        return None
    if publishes_directly(user):
        settle(user, item)
    if is_admin(user):
        return None
    content_type = ContentType.objects.get_for_model(item)
    action = Change.Action.UPDATE if was_published else Change.Action.CREATE
    now = timezone.now()
    if not publishes_directly(user):
        waiting = Submission.objects.filter(
            submitter=user, state=Submission.State.PENDING,
            changes__content_type=content_type, changes__object_id=item.pk,
        ).first()
        if waiting is not None:
            return waiting
        submission = Submission.objects.create(submitter=user, state=Submission.State.PENDING, submitted_at=now)
        submission.changes.create(content_type=content_type, object_id=item.pk, action=action)
        from . import notify

        notify.new_submission(submission)
        return submission
    # Their own earlier work on it, from before they published directly, is published now too.
    Submission.objects.filter(
        submitter=user, state=Submission.State.PENDING,
        changes__content_type=content_type, changes__object_id=item.pk,
    ).update(state=Submission.State.APPROVED, auto_approved=True, reviewed_at=now)
    submission = Submission.objects.create(
        submitter=user, state=Submission.State.APPROVED, auto_approved=True, submitted_at=now, reviewed_at=now,
    )
    submission.changes.create(content_type=content_type, object_id=item.pk, action=action, applied_at=now)
    return submission
