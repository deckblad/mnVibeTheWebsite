"""Emails about cases. All are opt-in (Account -> Notifications):

* Members who ticked "Case reply" hear when staff write on one of their cases, or start one with them.
* Staff who chose Live under "Cases" hear about each new case and each member's reply on the cases they work;
  those who chose Daily Digest get them in the morning summary (:func:`mnvibe.moderation.notify.send_daily_summaries`).
* A decided application or Trusted review is told the member under "Role change" (on unless they turned it
  off). A Trusted review is told only when approved; the member never hears of an open or declined one.
"""

from django.contrib.auth import get_user_model
from django.db.models import Q
from django.urls import reverse

from mnvibe.accounts.models import Notifications


def _send(user, subject, template, context):
    from mnvibe.moderation.notify import _send_later

    _send_later(user, subject, template, context)


def _url(name, case):
    from mnvibe.moderation.notify import site_url

    return site_url(reverse(name, args=[case.pk]))


def staff_for(case):
    """Active staff who work ``case``: every Admin, and Moderators for the Moderator kinds."""
    from mnvibe.accounts.roles import MODERATOR

    from .models import MODERATOR_KINDS

    who = Q(is_superuser=True)
    if case.kind in MODERATOR_KINDS:
        who |= Q(groups__name=MODERATOR)
    return get_user_model().objects.filter(who, is_active=True).exclude(pk=case.member_id).distinct()


def new_message(case, message, new=False) -> None:
    if message.from_staff:
        member = case.member
        from .models import Case

        if case.kind == Case.Kind.TRUSTED and case.approval != Case.Approval.APPROVED:
            return  # the member sees a Trusted review only once it's approved
        if member.is_active and member.notifications.case_replies:
            _send(member, f"{'New case' if new else 'Reply'}: {case.subject}", "cases/email/to_member.txt", {
                "case": case, "message": message, "case_url": _url("case", case)})
        return
    for person in staff_for(case).filter(notification_settings__cases=Notifications.Queue.EACH):
        if person.pk == message.author_id:
            continue
        _send(person, f"{'New case' if new else 'Case reply'}: {case.subject}", "cases/email/to_staff.txt", {
            "case": case, "message": message, "new": new, "case_url": _url("case", case)})


def decided(case, note: str) -> None:
    """Tell the member what was decided: an application or a Trusted review under "Role change", anything else
    under "Case reply"."""
    from .models import Case

    member = case.member
    application = case.kind in (Case.Kind.APPLICATION, Case.Kind.TRUSTED)
    if case.kind == Case.Kind.TRUSTED and case.approval != Case.Approval.APPROVED:
        return  # a declined review is never shown or told
    if not member.is_active or not (member.notifications.role_changes if application else member.notifications.case_replies):
        return
    approved = case.approval == Case.Approval.APPROVED
    _send(member, f"{case.get_kind_display()} {'approved' if approved else 'declined'}", "cases/email/decided.txt", {
        "case": case, "approved": approved, "note": note, "application": application,
        "case_url": _url("case", case)})
