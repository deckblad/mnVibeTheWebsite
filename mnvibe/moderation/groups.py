"""Grouped reviews: a new show or media item with the new things it uses.

A member adding a show with a new venue, artist or promoter adds those
first, each its own submission. In the queue they're reviewed together, as
one: the show (or media item) leads, with the new things it uses under it.
Only the show has a checkbox, and approving, rejecting or deleting it does
the same to them (a rejection's note is on the show only).

A submission is grouped under another (its "parent") when both are the same
member's, the parent adds a show or media item (and is waiting, or was
turned down), and the child adds something that show or item uses: its
venue, lineup and presenters, or its credited artists and label.
"""

from django.contrib.contenttypes.models import ContentType

from mnvibe.core.models import Status
from mnvibe.events.models import Event
from mnvibe.releases.models import Release

from .models import Change, Submission

OPEN = (Submission.State.PENDING, Submission.State.REJECTED)


def uses(item) -> list:
    """The directory entries a show or media item uses."""
    if isinstance(item, Event):
        found = [item.venue] + [slot.artist for slot in item.lineup.select_related("artist")]
        for presenter in item.presenters.select_related("promoter", "artist", "label"):
            found += [presenter.promoter, presenter.artist, presenter.label]
    elif isinstance(item, Release):
        found = [item.label] + [credit.artist for credit in item.credits.select_related("artist")]
    else:
        return []
    return [i for i in found if i is not None]


def _leads(submission) -> list:
    """The new shows and media items ``submission`` adds."""
    return [c.item for c in submission.changes.select_related("content_type")
            if c.action == Change.Action.CREATE and isinstance(c.item, (Event, Release))]


def children(submission) -> list:
    """The submissions grouped under ``submission``: the same member's new
    things that its new show or media item uses, still waiting or turned
    down. None unless ``submission`` itself is waiting or turned down."""
    if submission.state not in OPEN:
        return []
    used = [i for lead in _leads(submission) for i in uses(lead)]
    if not used:
        return []
    from django.db.models import Q

    wanted = Q()
    for item in used:
        wanted |= Q(changes__content_type=ContentType.objects.get_for_model(item), changes__object_id=item.pk)
    return list(Submission.objects.filter(wanted, submitter_id=submission.submitter_id, state__in=OPEN,
                                          auto_approved=False, changes__action=Change.Action.CREATE)
                .exclude(pk=submission.pk).distinct().order_by("submitted_at"))


def parent(submission):
    """The waiting submission ``submission`` is grouped under, or None."""
    if submission.state not in OPEN:
        return None
    leads = Submission.objects.filter(
        submitter_id=submission.submitter_id, state=Submission.State.PENDING, changes__action=Change.Action.CREATE,
        changes__content_type__in=[ContentType.objects.get_for_model(Event),
                                   ContentType.objects.get_for_model(Release)],
    ).exclude(pk=submission.pk).distinct().order_by("submitted_at")
    for lead in leads:
        if any(child.pk == submission.pk for child in children(lead)):
            return lead
    return None


def top_level(submissions) -> list:
    """``submissions`` without the ones grouped under a waiting one among them."""
    grouped = set()
    for submission in submissions:
        if submission.state == Submission.State.PENDING:
            grouped |= {child.pk for child in children(submission)}
    return [s for s in submissions if s.pk not in grouped]


def _key(item):
    return type(item), item.pk


def _never_published(item) -> bool:
    if getattr(item, "status", None) == Status.PUBLISHED:
        return False
    return not Change.objects.filter(content_type=ContentType.objects.get_for_model(item), object_id=item.pk,
                                     submission__state=Submission.State.APPROVED).exists()


def _still_used(item, apart_from=None) -> bool:
    """Does any show or media item (or a row of one) point at ``item``? Leaving out ``apart_from``
    (a show or media item) and its own rows."""
    for rel in item._meta.related_objects:
        model = rel.related_model
        if not (rel.one_to_many and model._meta.app_label in ("events", "releases")):
            continue
        found = model.objects.filter(**{rel.field.name: item})
        if apart_from is not None:
            if model is type(apart_from):
                found = found.exclude(pk=apart_from.pk)
            else:
                own = [f.name for f in model._meta.fields if f.is_relation and f.related_model is type(apart_from)]
                for name in own:
                    found = found.exclude(**{name: apart_from})
        if found.exists():
            return True
    return False


def _added_by(thing, member):
    """``member``'s open submissions adding ``thing``."""
    return Submission.objects.filter(
        submitter=member, state__in=OPEN, auto_approved=False, changes__action=Change.Action.CREATE,
        changes__content_type=ContentType.objects.get_for_model(thing), changes__object_id=thing.pk,
    ).distinct()


def only_here(item) -> list:
    """The new things ``item`` (a show or media item still waiting) uses that would be deleted if it
    stopped using them: its member added them, they were never published, nothing else uses them."""
    from mnvibe.core.permissions import owner

    if item is None or getattr(item, "status", None) == Status.PUBLISHED:
        return []
    member = owner(item)
    if member is None:
        return []
    return [thing for thing in dict.fromkeys(uses(item))
            if _never_published(thing) and not _still_used(thing, item) and _added_by(thing, member).exists()]


def drop_unused(item, before) -> list:
    """After a show or media item still waiting for review is saved: the new things it used
    (``before``, from :func:`uses`) that it no longer does are deleted, with their submissions, if the
    same member added them, they were never published and nothing else uses them. Returns them."""
    from mnvibe.core.permissions import owner

    from . import actions

    if getattr(item, "status", None) == Status.PUBLISHED:
        return []
    member = owner(item)
    now = {_key(i) for i in uses(item)}
    dropped = []
    for thing in before:
        if _key(thing) in now or member is None or not _never_published(thing) or _still_used(thing):
            continue
        added = _added_by(thing, member)
        if not added:
            continue
        for submission in added:
            actions.delete(submission)
        dropped.append(thing)
    return dropped
