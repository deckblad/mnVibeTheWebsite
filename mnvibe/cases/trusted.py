"""Trusted reviews: when publishing takes a Contributor to the Past Threshold of published submissions (back
office: Site settings -> Moderation), a Trusted review case opens for the staff (:func:`review_if_due`, called
after each approval in :func:`mnvibe.moderation.actions.approve`). Approve gives the Trusted role; Decline
doesn't. A member gets one review ever: after a decline, staff can still make them Trusted in the back office.

The case is the staff's unless it's approved: the member sees it (and hears, under Role change) only once
they're made Trusted; an open or declined review stays out of their sight (:func:`hidden_from_member`).
"""

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from mnvibe.accounts import roles
from mnvibe.core.models import site_settings

from . import notify
from .models import Case, Message


def threshold() -> int:
    return max(1, site_settings().trusted_threshold)


def candidates():
    """Members a review could be for: active Contributors who aren't Admins, Writers, Moderators or Trusted
    (those publish straight away)."""
    return (get_user_model().objects.filter(is_active=True, is_superuser=False, groups__name=roles.CONTRIBUTOR)
            .exclude(groups__name__in=[roles.TRUSTED, roles.WRITER, roles.MODERATOR]))


def published(user) -> int:
    from mnvibe.moderation.models import Submission

    return Submission.objects.filter(submitter=user, state=Submission.State.APPROVED).count()


def review_if_due(user) -> Case | None:
    """Open ``user``'s Trusted review if they've reached the threshold and never had one."""
    if user is None or not candidates().filter(pk=user.pk).exists():
        return None
    if Case.objects.filter(member=user, kind=Case.Kind.TRUSTED).exists():
        return None
    count, needed = published(user), threshold()
    if count < needed:
        return None
    return open_review(user, count, needed)


def open_review(user, count: int, needed: int) -> Case | None:
    now = timezone.now()
    try:
        with transaction.atomic():
            case = Case.objects.create(member=user, opened_by=None, kind=Case.Kind.TRUSTED,
                                       subject=f"Trusted review: {user}", updated_at=now, member_wrote_at=now)
            message = Message.objects.create(
                case=case, author=user, event=True,
                body=f"reached the Trusted threshold: {count} published (the threshold is {needed})")
    except IntegrityError:  # opened at the same moment by another approval
        return None
    notify.new_message(case, message, new=True)
    return case


def hidden_from_member():
    """The cases a member doesn't see: their Trusted reviews, unless approved."""
    return Q(kind=Case.Kind.TRUSTED) & ~Q(approval=Case.Approval.APPROVED)
