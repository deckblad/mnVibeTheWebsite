"""Support cases: conversations between a member and the site's staff.

How it works
============

A :class:`Case` is one conversation with one member, about one thing: a question, a request to own a page, a
correction, a site problem, an application to post... (:class:`Case.Kind`). Its messages are
:class:`Message` rows, oldest first. Members see their own cases on Help -> Cases; staff work them from the
Cases tab on Help too (/help/cases; the account menu's Cases leads there). Admins see every case; Moderators only the kinds in
:data:`MODERATOR_KINDS` (and none of their own).

* **Status** is New until staff reply, then Open; either side may close it, and a reply opens it again.
* **Approval** is for the kinds that ask for something (:data:`APPROVABLE`): Approve does it (an ownership
  request gives the member the linked page; an application gives the Contributor role; a Trusted review, opened
  by the site when a Contributor's published submissions reach the threshold (:mod:`mnvibe.cases.trusted`),
  gives the Trusted role) and Decline doesn't; both close the case, and the member sees which.
* **Read** is one mark for all staff (``staff_read_at``): once any of them opens the case, it's read for every
  one of them, so nobody has to look at what someone else already handled. The member has their own
  (``member_read_at``). ``member_wrote_at`` and ``staff_wrote_at`` are when each side last wrote.

The pages are in :mod:`mnvibe.cases.views`; the emails in :mod:`mnvibe.cases.notify`.
"""

from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models
from django.db.models import Q


class Case(models.Model):
    class Kind(models.TextChoices):
        QUESTION = "question", "General question"
        OWNERSHIP = "ownership", "Ownership request"
        CORRECTION = "correction", "Correction"
        REMOVAL = "removal", "Removal request"
        ACCOUNT = "account", "Account help"
        PROBLEM = "problem", "Site problem"
        APPLICATION = "application", "Application"
        TRUSTED = "trusted", "Trusted review"

    class State(models.TextChoices):
        NEW = "new", "New"
        OPEN = "open", "Open"
        CLOSED = "closed", "Closed"

    class Approval(models.TextChoices):
        APPROVED = "approved", "Approved"
        DECLINED = "declined", "Declined"

    member = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="cases")
    opened_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="+")
    kind = models.CharField("Type", max_length=11, choices=Kind.choices, default=Kind.QUESTION)
    subject = models.CharField(max_length=200)
    state = models.CharField("Status", max_length=6, choices=State.choices, default=State.NEW, db_index=True)
    approval = models.CharField(max_length=8, choices=Approval.choices, blank=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)

    #: The page it's about, if any (an artist, show, venue...).
    content_type = models.ForeignKey(ContentType, null=True, blank=True, on_delete=models.SET_NULL)
    object_id = models.PositiveBigIntegerField(null=True, blank=True)
    item = GenericForeignKey("content_type", "object_id")
    #: For site problems: the address of the page the member came from.
    page = models.CharField(max_length=500, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    #: When anyone last wrote (or decided): lists put the latest first.
    updated_at = models.DateTimeField(auto_now_add=True, db_index=True)
    member_wrote_at = models.DateTimeField(null=True, blank=True)
    staff_wrote_at = models.DateTimeField(null=True, blank=True)
    member_read_at = models.DateTimeField(null=True, blank=True)
    staff_read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-updated_at"]
        indexes = [models.Index(fields=["content_type", "object_id"])]
        constraints = [
            models.UniqueConstraint(fields=["member"], condition=Q(kind="application") & ~Q(state="closed"),
                                    name="one_open_application_per_member"),
            models.UniqueConstraint(fields=["member"], condition=Q(kind="trusted"), name="one_trusted_review_per_member"),
        ]

    def __str__(self):
        return f"Case #{self.pk}: {self.subject}"

    def unread_by_member(self) -> bool:
        return bool(self.staff_wrote_at and (self.member_read_at is None or self.staff_wrote_at > self.member_read_at))

    def unread_by_staff(self) -> bool:
        return bool(self.member_wrote_at and (self.staff_read_at is None or self.member_wrote_at > self.staff_read_at))

    @property
    def approvable(self) -> bool:
        return self.kind in APPROVABLE


#: The kinds Moderators work as well as Admins.
MODERATOR_KINDS = frozenset({Case.Kind.OWNERSHIP, Case.Kind.CORRECTION, Case.Kind.REMOVAL, Case.Kind.APPLICATION,
                             Case.Kind.TRUSTED})
#: The kinds that ask for something an Approve does.
APPROVABLE = frozenset({Case.Kind.OWNERSHIP, Case.Kind.APPLICATION, Case.Kind.TRUSTED})
#: The kinds only the site opens (staff can't start one with a member).
SITE_OPENED = frozenset({Case.Kind.TRUSTED})
#: The kinds that must name the page they're about.
NEEDS_ITEM = frozenset({Case.Kind.OWNERSHIP})


def staff_unread():
    """Cases with a member's message no staff member has opened since."""
    return Case.objects.filter(member_wrote_at__isnull=False).filter(
        Q(staff_read_at__isnull=True) | Q(member_wrote_at__gt=models.F("staff_read_at")))


def member_unread(user):
    """``user``'s cases with a staff reply they haven't opened since (not a Trusted review, unless approved)."""
    return Case.objects.filter(member=user, staff_wrote_at__isnull=False).exclude(
        Q(kind=Case.Kind.TRUSTED) & ~Q(approval=Case.Approval.APPROVED)).filter(
        Q(member_read_at__isnull=True) | Q(staff_wrote_at__gt=models.F("member_read_at")))


class Message(models.Model):
    """One message on a case, or a line saying what was done (an event: "Approved", "Closed")."""

    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="messages")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="+")
    #: Written by staff (shown with their display name), not by the case's member.
    from_staff = models.BooleanField(default=False)
    body = models.TextField(max_length=2000)
    event = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]

    def __str__(self):
        return f"Message on case #{self.case_id} by {self.author}"
