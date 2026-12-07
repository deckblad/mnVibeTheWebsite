"""An item's authors: its owners and editors (``Membership``), and
invitations.

* **Owners** edit, un-publish, and invite or remove authors. **Editors**
  only edit. An item always keeps at least one owner.
* **Invitations** go to existing members, who accept or decline them on
  their Account page. The invitee is emailed only if they chose to be.

Against spam and harassment: only members who publish directly (Trusted,
Contributors, Moderators, Admins) may invite; a declined invitation means
that item can't invite the member again; and nobody may have more than
the "Pending invitations per member" site setting waiting at once.

A date of a repeating show that follows its series shares its authors
with the other dates that do, so every change here applies to all of them.
"""

from django.contrib.contenttypes.models import ContentType
from django.db import transaction

from mnvibe.core.models import site_settings
from mnvibe.core.permissions import (
    can_unpublish,
    moderates,
    publishes_directly,
    team,
)

from .models import Membership, Role

#: Roles in the order they're listed.
ORDER = {Role.OWNER: 0, Role.EDITOR: 1}
#: How many invitations one member may have waiting at once.


class AuthorError(Exception):
    """A change to an item's authors that isn't allowed; the message says why."""


def items_sharing(item) -> list:
    """``item``, plus the other dates of its repeating show that follow it."""
    if getattr(item, "follows_series", False):
        return list(item.series.events.filter(detached_from_series=False))
    return [item]


def _memberships(item):
    return Membership.objects.filter(content_type=ContentType.objects.get_for_model(item), object_id=item.pk)


def _all_memberships(item):
    items = items_sharing(item)
    return Membership.objects.filter(content_type=ContentType.objects.get_for_model(item),
                                     object_id__in=[i.pk for i in items])


def authors(item) -> list:
    """The item's authors and pending invitations, owners first."""
    found = _memberships(item).exclude(state=Membership.State.DECLINED).select_related("user", "invited_by")
    return sorted(found, key=lambda m: (m.state != Membership.State.ACTIVE, ORDER.get(m.role, 9),
                                        str(m.user).lower()))


def has_authors(item) -> bool:
    """Items with an Authors list. The Network page's links have owners (for Account → Submissions) but no
    authors to manage: only Admins edit them."""
    from mnvibe.network.models import NetworkLink

    return hasattr(item, "memberships") and getattr(item, "pk", None) is not None and not isinstance(item, NetworkLink)


def sees_authors(user, item) -> bool:
    """The Authors list is for the item's authors, Moderators and Admins."""
    if not (has_authors(item) and user.is_authenticated):
        return False
    return moderates(user) or user in team(item)


def can_manage(user, item) -> bool:
    """May ``user`` invite, change and remove the item's authors? Its owners,
    Admins, and Moderators where they may un-publish it."""
    return has_authors(item) and can_unpublish(user, item)


def can_invite(user, item) -> bool:
    """Owners (and Moderators, Admins) who publish directly may invite."""
    return can_manage(user, item) and publishes_directly(user)


def _one_each(memberships) -> set:
    """One key per invitation: a repeating show's dates count once."""
    keys = set()
    for m in memberships.select_related("content_type"):
        item = m.item
        if item is None:
            continue
        place = ("series", item.series_id) if getattr(item, "follows_series", False) else (m.content_type_id, m.object_id)
        keys.add((m.user_id, place))
    return keys


def pending_sent(user) -> int:
    """How many of ``user``'s invitations are waiting for an answer."""
    return len(_one_each(Membership.objects.filter(invited_by=user, state=Membership.State.PENDING)))


def _owners(item) -> list:
    return [m for m in _memberships(item) if m.role == Role.OWNER and m.state == Membership.State.ACTIVE]


# --- Changes ---------------------------------------------------------------
#: How many names the invite box suggests, and how many letters it needs first.


def label(member) -> str:
    """How a member appears in the invite box: "Display name (username)"."""
    return f"{member} ({member.username})"


def suggest(text: str) -> list[str]:
    """Members whose display name or username contains ``text``."""
    from django.db.models import Q

    from .models import User

    text = text.strip()
    if len(text) < site_settings().member_suggest_after:
        return []
    found = User.objects.filter(Q(display_name__icontains=text) | Q(username__icontains=text), is_active=True)
    return [label(m) for m in found.order_by("display_name", "username")[:site_settings().member_suggestions]]


def find_member(text: str):
    """The member named in the invite box: "Display name (username)" as
    suggested, a username, or a display name only one member has."""
    import re

    from .models import User

    text = text.strip()
    active = User.objects.filter(is_active=True)
    picked = re.search(r"\(([^()]+)\)\s*$", text)
    if picked:
        member = active.filter(username__iexact=picked.group(1).strip()).first()
        if member is not None:
            return member
    member = active.filter(username__iexact=text).first()
    if member is not None:
        return member
    named = list(active.filter(display_name__iexact=text)[:2])
    if len(named) > 1:
        raise AuthorError(f"More than one member is called “{text}”. Choose one from the list.")
    if not named:
        raise AuthorError(f"There's no member called “{text}”.")
    return named[0]


def invite(by, item, who: str, role: str) -> Membership:
    if not can_invite(by, item):
        raise AuthorError("Only owners who are Trusted members, Contributors, Moderators or Admins can invite.")
    member = find_member(who)
    existing = _memberships(item).filter(user=member).first()
    if existing is not None and existing.state == Membership.State.DECLINED:
        raise AuthorError(f"{member} declined an invitation to this page, so it can't invite them again.")
    if existing is not None:
        raise AuthorError(f"{member} is already an author, or already invited.")
    limit = site_settings().invitations_max
    if pending_sent(by) >= limit:
        raise AuthorError(f"You have {limit} invitations waiting for an answer. "
                          "Wait for answers, or withdraw some, before inviting anyone else.")
    if role not in Role.values:
        raise AuthorError("Choose a role.")
    with transaction.atomic():
        for each in items_sharing(item):
            each.memberships.update_or_create(user=member, defaults={
                "role": role, "state": Membership.State.PENDING, "invited_by": by})
    invitation = _memberships(item).get(user=member)
    from mnvibe.moderation import notify

    notify.invitation(invitation)
    return invitation


def answer(membership, accept: bool) -> None:
    """The invitee accepts or declines (for every date of a repeating show)."""
    from mnvibe.moderation import notify

    item = membership.item
    mine = _all_memberships(item).filter(user=membership.user, state=Membership.State.PENDING)
    mine.update(state=Membership.State.ACTIVE if accept else Membership.State.DECLINED)
    notify.invitation_answered(membership, item, accept)


def _last_owner(item, member) -> bool:
    owners = _owners(item)
    return len(owners) == 1 and owners[0].user_id == member.pk


def set_role(item, member, role: str) -> None:
    if role not in Role.values:
        raise AuthorError("Choose a role.")
    if role != Role.OWNER and _last_owner(item, member):
        raise AuthorError(f"{member} is the only owner. Make someone else an owner first.")
    _all_memberships(item).filter(user=member).update(role=role)


def remove(item, member) -> None:
    """Take ``member`` off the item (or withdraw their invitation)."""
    if _last_owner(item, member):
        raise AuthorError(f"{member} is the only owner. Make someone else an owner first.")
    _all_memberships(item).filter(user=member).delete()
