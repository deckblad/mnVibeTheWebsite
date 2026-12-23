"""Who may open, see and work which cases. See :mod:`mnvibe.cases.models` for how cases work."""

from django.db.models import Q

from mnvibe.accounts import roles
from mnvibe.core.permissions import can_submit, is_admin, moderates, owner

from .models import MODERATOR_KINDS, Case

Kind = Case.Kind

#: New cases a day a member may open (staff have no limit).
DAILY_LIMIT = 5


def may_open(user) -> bool:
    """Active members with any role (a blocked member holds none) and Admins."""
    return bool(user.is_authenticated and user.is_active and (is_admin(user) or roles.roles(user)))


def member_kinds(user, item=None) -> list[Kind]:
    """The types a member may choose for a new case (applications come from the Apply page). Contributors and up
    also send corrections and removal requests, and ask to own a page that isn't theirs."""
    kinds = [Kind.QUESTION, Kind.ACCOUNT, Kind.PROBLEM]
    if can_submit(user):
        kinds[1:1] = [Kind.CORRECTION, Kind.REMOVAL]
        if item is not None and hasattr(item, "memberships") and owner(item) != user:
            kinds.insert(1, Kind.OWNERSHIP)
    return kinds


def staff_kinds(user) -> list[Kind]:
    """The types staff may choose when they start a case with a member: members ask for ownership and apply,
    and the site opens Trusted reviews."""
    kinds = [k for k in Kind if k not in (Kind.OWNERSHIP, Kind.APPLICATION, Kind.TRUSTED)]
    return kinds if is_admin(user) else [k for k in kinds if k in MODERATOR_KINDS]


def staff_cases(user):
    """The cases ``user`` works from the Cases inbox: every case for Admins, the Moderator kinds for Moderators;
    and the ones they opened about themselves, to read like a member."""
    if is_admin(user):
        return Case.objects.all()
    if moderates(user):
        return Case.objects.filter(Q(kind__in=MODERATOR_KINDS) | Q(member=user))
    return Case.objects.none()


def works(user, case) -> bool:
    """Does ``user`` answer ``case`` as staff (not their own case)?"""
    if case.member_id == user.pk:
        return False
    return is_admin(user) or (moderates(user) and case.kind in MODERATOR_KINDS)
