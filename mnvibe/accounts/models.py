"""Members, their notification choices, and per-item roles (owner / editor).

Site-wide roles (User, Trusted, Contributor, Moderator, Admin) are Django
groups; see :mod:`mnvibe.accounts.roles`.
"""

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models

DISPLAY_NAME_HELP = "Your real name, shown when your name appears on the site."


class User(AbstractUser):
    display_name = models.CharField(max_length=150, blank=True, help_text=DISPLAY_NAME_HELP)
    legacy_uid = models.PositiveIntegerField(null=True, blank=True, unique=True, editable=False)

    def __str__(self):
        return self.display_name or self.username

    @property
    def notifications(self) -> "Notifications":
        """The member's notification choices (the defaults until they change them)."""
        try:
            return self.notification_settings
        except Notifications.DoesNotExist:
            return Notifications(user=self)


class Notifications(models.Model):
    """What a member wants to be emailed about. Set on My page ->
    Account settings -> Notifications. Every one of these is opt-in: off
    until the member turns it on. Only account emails (confirming an
    address, resetting a password) are always sent. Emails are sent by the
    review queue (mnvibe.moderation)."""

    class Queue(models.TextChoices):
        NONE = "none", "None"
        EACH = "each", "Live"
        DAILY = "daily", "Digest"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notification_settings")
    #: What the member sent in was published.
    published = models.BooleanField("Published", default=False)
    #: What the member sent in was rejected (sent back to them, with any note).
    rejected = models.BooleanField("Rejected", default=False)
    #: Moderators and admins: submissions waiting in the moderation queue.
    queue = models.CharField("Moderation queue", max_length=5, choices=Queue.choices, default=Queue.NONE)
    #: The day the last daily summary was considered (so it goes once a day).
    summary_sent_on = models.DateField(null=True, blank=True, editable=False)

    class Meta:
        verbose_name_plural = "notifications"

    def __str__(self):
        return f"Notifications for {self.user}"


class Role(models.TextChoices):
    OWNER = "owner", "Owner"    # edit, un-publish, invite editors
    EDITOR = "editor", "Editor"  # edit content only


class Membership(models.Model):
    """Grants a user a role on one content item (an Artist, Venue, Event...).

    Several users can share an item (bandmates, venue staff). Whoever adds
    an item becomes its owner. Self-service claims of unowned items start as
    ``pending`` and follow the same moderation rules as content submissions.
    """

    class State(models.TextChoices):
        PENDING = "pending", "Pending"  # claim or invite awaiting approval/acceptance
        ACTIVE = "active", "Active"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="memberships")
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.PositiveBigIntegerField()
    item = GenericForeignKey("content_type", "object_id")

    role = models.CharField(max_length=10, choices=Role.choices, default=Role.EDITOR)
    state = models.CharField(max_length=10, choices=State.choices, default=State.PENDING)
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "content_type", "object_id"], name="one_role_per_item")
        ]
        indexes = [models.Index(fields=["content_type", "object_id"])]

    def __str__(self):
        return f"{self.user} {self.role} of {self.item}"
