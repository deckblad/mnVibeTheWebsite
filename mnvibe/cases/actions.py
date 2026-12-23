"""Opening, answering, closing and deciding cases. Each saves the case and tells whoever should hear
(:mod:`mnvibe.cases.notify`). Callers lock the case first (``select_for_update``) where two people could act
on it at once."""

from django.contrib.contenttypes.models import ContentType
from django.utils import timezone

from mnvibe.accounts import roles
from mnvibe.accounts.models import Membership

from . import notify
from .models import Case, Message

State, Approval, Kind = Case.State, Case.Approval, Case.Kind


class CantDecide(Exception):
    """Approve couldn't be done; the message says why."""


def open_case(member, by, kind, subject, body, item=None, page="") -> Case:
    """A new case with ``member``, opened by them or by staff (``by``), and its first message."""
    now = timezone.now()
    from_staff = by.pk != member.pk
    case = Case.objects.create(
        member=member, opened_by=by, kind=kind, subject=subject.strip(), page=page,
        content_type=ContentType.objects.get_for_model(item) if item is not None else None,
        object_id=item.pk if item is not None else None,
        state=State.OPEN if from_staff else State.NEW, updated_at=now,
        **({"staff_wrote_at": now, "staff_read_at": now} if from_staff else {"member_wrote_at": now, "member_read_at": now}))
    message = Message.objects.create(case=case, author=by, from_staff=from_staff, body=body.strip())
    notify.new_message(case, message, new=True)
    return case


def reply(case, by, body, *, tell=True) -> Message:
    """``by`` writes on ``case``. Staff replying make a New case Open; anyone writing on a closed case opens it
    again."""
    now = timezone.now()
    from_staff = by.pk != case.member_id
    message = Message.objects.create(case=case, author=by, from_staff=from_staff, body=body.strip())
    if from_staff:
        case.staff_wrote_at = case.staff_read_at = now
        case.state = State.OPEN
    else:
        case.member_wrote_at = case.member_read_at = now
        if case.state == State.CLOSED:
            case.state = State.OPEN
    case.updated_at = now
    case.save()
    if tell:
        notify.new_message(case, message)
    return message


def _event(case, by, text) -> None:
    Message.objects.create(case=case, author=by, from_staff=by.pk != case.member_id, body=text, event=True)


def close(case, by) -> None:
    if case.state == State.CLOSED:
        return
    case.state = State.CLOSED
    case.updated_at = timezone.now()
    case.save()
    _event(case, by, "closed the case")


def decide(case, by, approve: bool, body: str = "") -> None:
    """Approve or decline what ``case`` asks for, with an optional message first; either closes the case. Raises
    :class:`CantDecide` (and changes nothing) if Approve can't be done."""
    if approve:
        _check_approve(case, by)
    if body.strip():
        reply(case, by, body, tell=False)  # the decision's own email says it
    now = timezone.now()
    case.approval = Approval.APPROVED if approve else Approval.DECLINED
    case.decided_by, case.decided_at = by, now
    case.state = State.CLOSED
    case.staff_wrote_at = case.staff_read_at = case.updated_at = now
    case.save()
    _event(case, by, "approved the request" if approve else "declined the request")
    if approve:
        _carry_out(case)
    notify.decided(case, body.strip())


def _check_approve(case, by) -> None:
    from mnvibe.core.permissions import can_edit

    if case.approval:
        raise CantDecide("That case was already decided.")
    if case.kind == Kind.OWNERSHIP:
        item = case.item
        if item is None:
            raise CantDecide("The page this case is about is gone, so there's nothing to own.")
        if not can_edit(by, item):
            raise CantDecide("Only an Admin can give this page away.")
    elif case.kind == Kind.APPLICATION:
        if not (case.member.is_active and roles.has_role(case.member, roles.USER)):
            raise CantDecide("This member is blocked or deactivated, so they can't be made a Contributor.")
    elif case.kind == Kind.TRUSTED:
        if not (case.member.is_active and roles.has_role(case.member, roles.CONTRIBUTOR)):
            raise CantDecide("This member is blocked, deactivated or no longer a Contributor, so they can't be made "
                             "Trusted.")
    else:
        raise CantDecide("This type of case has nothing to approve.")


def _carry_out(case) -> None:
    if case.kind == Kind.OWNERSHIP:
        give_page(case.item, case.member)
    elif case.kind == Kind.APPLICATION:
        roles.give(case.member, roles.CONTRIBUTOR, quiet=True)  # the decision email says it
    elif case.kind == Kind.TRUSTED:
        roles.give(case.member, roles.TRUSTED, quiet=True)


def owner_given(item, member, by) -> Case:
    """Staff made ``member`` the owner of ``item`` (the Edit page's Owner box): a closed, approved Ownership
    case about it tells them, unread until they open it."""
    now = timezone.now()
    case = Case.objects.create(
        member=member, opened_by=by, kind=Kind.OWNERSHIP, subject=str(item)[:200],
        content_type=ContentType.objects.get_for_model(item), object_id=item.pk,
        state=State.CLOSED, approval=Approval.APPROVED, decided_by=by, decided_at=now, updated_at=now,
        staff_wrote_at=now, staff_read_at=now)
    from mnvibe.editing.views import noun

    label = f"{noun(type(item)).capitalize()}: {item}"
    message = Message.objects.create(
        case=case, author=by, from_staff=True,
        body=f"You have been granted ownership and editing rights to [{label}]({item.get_absolute_url()}).")
    notify.new_message(case, message, new=True)
    return case


def give_page(item, member) -> None:
    """Make ``member`` the owner of ``item``, with the other dates of its series (as the Edit page's Owner box
    does), in place of whoever owned it."""
    items = [item]
    if getattr(item, "series_id", None) and not item.detached_from_series:
        items += list(item.series.events.filter(detached_from_series=False).exclude(pk=item.pk))
    for each in items:
        Membership.objects.update_or_create(content_type=ContentType.objects.get_for_model(each), object_id=each.pk,
                                            defaults={"user": member})
