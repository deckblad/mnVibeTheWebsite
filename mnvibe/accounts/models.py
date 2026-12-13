"""Members, their notification choices, and who owns each content item.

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
    # Account > Profile "Motion graphics" (base.html): Off stops the header animations, link glow and page
    # transitions; Hard Mode adds css/hard-motion.css (the page sways to the beat, colors drift, a little blur).
    MOTION_CHOICES = [("hard", "Hard Mode"), ("normal", "Normal"), ("off", "Off")]
    motion = models.CharField("Motion graphics", max_length=6, choices=MOTION_CHOICES, default="normal")
    # Account > Profile "BPM": the tempo the logo thumps (and Hard Mode sways) to; base.html sets --beat from it.
    BPM_CHOICES = [(n, str(n)) for n in range(210, 79, -10)]
    bpm = models.PositiveSmallIntegerField("BPM", choices=BPM_CHOICES, default=130)
    legacy_uid = models.PositiveIntegerField(null=True, blank=True, unique=True, editable=False)
    # When they accepted the submission guidelines (the Help article) at sign-up; members from before have none.
    guidelines_accepted_at = models.DateTimeField(null=True, blank=True, editable=False)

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
    """What a member wants to be emailed about. Set in Account ->
    Notifications. Every one of these is opt-in: off
    until the member turns it on. Only account emails (confirming an
    address, resetting a password) are always sent. Emails are sent by the
    review queue (mnvibe.moderation) and by role changes
    (mnvibe.accounts.signals)."""

    class Queue(models.TextChoices):
        NONE = "none", "None"
        EACH = "each", "Live"
        DAILY = "daily", "Digest"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notification_settings")
    #: What the member sent in was published.
    published = models.BooleanField("Published", default=False)
    #: What the member sent in was rejected (sent back to them, with any note).
    rejected = models.BooleanField("Rejected", default=False)
    #: The member was given or lost the Trusted, Contributor or Moderator role.
    role_changes = models.BooleanField("Role change", default=False)
    #: Moderators and admins: submissions waiting in the moderation queue.
    queue = models.CharField("Moderation queue", max_length=5, choices=Queue.choices, default=Queue.NONE)
    #: Admins: the nightly database backup failed (mnvibe.core.backups).
    backup_failures = models.BooleanField("Backup failed", default=False)
    #: The day the last daily summary was considered (so it goes once a day).
    summary_sent_on = models.DateField(null=True, blank=True, editable=False)

    class Meta:
        verbose_name_plural = "notifications"

    def __str__(self):
        return f"Notifications for {self.user}"


class Membership(models.Model):
    """Who owns one content item (an Artist, Venue, Event...): whoever added
    it. Every item has one owner at most; Moderators and Admins change it on the Edit page."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="memberships")
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.PositiveBigIntegerField()
    item = GenericForeignKey("content_type", "object_id")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "ownership"
        constraints = [models.UniqueConstraint(fields=["content_type", "object_id"], name="one_owner_per_item")]
        indexes = [models.Index(fields=["user", "content_type"])]

    def __str__(self):
        return f"{self.user} owns {self.item}"
