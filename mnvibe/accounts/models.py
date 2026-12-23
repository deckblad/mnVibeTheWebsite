"""Members, their notification choices, and who owns each content item.

Site-wide roles (User, Contributor, Trusted, Writer, Moderator, Admin) are Django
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
    # When they accepted the submission guidelines (the Help article), when applying to be a
    # Contributor (at sign-up before 2026-12-15). Members from before that have none.
    guidelines_accepted_at = models.DateTimeField(null=True, blank=True, editable=False)
    # The address of the member's own My Feed RSS feed, /feed/<key>/rss.xml: long and random, so nobody can guess
    # another member's. Made the first time it's needed (feed_key).
    feed_token = models.CharField(max_length=43, unique=True, null=True, blank=True, editable=False)

    def __str__(self):
        return self.display_name or self.username

    def feed_key(self) -> str:
        """The key in the member's My Feed RSS address, made and saved the first time it's asked for."""
        if not self.feed_token:
            import secrets

            self.feed_token = secrets.token_urlsafe(32)
            type(self).objects.filter(pk=self.pk).update(feed_token=self.feed_token)
        return self.feed_token

    @property
    def notifications(self) -> "Notifications":
        """The member's notification choices (the defaults until they change them)."""
        try:
            return self.notification_settings
        except Notifications.DoesNotExist:
            return Notifications(user=self)


class Notifications(models.Model):
    """What a member wants to be emailed about. Set in Account ->
    Notifications. Every one of these but role_changes is opt-in: off
    until the member turns it on. Only account emails (confirming an
    address, resetting a password) are always sent. Emails are sent by the
    review queue (mnvibe.moderation) and by role changes
    (mnvibe.accounts.signals)."""

    class Queue(models.TextChoices):
        NONE = "none", "None"
        EACH = "each", "Live"
        DAILY = "daily", "Digest"

    class Feed(models.TextChoices):
        WEEKLY = "weekly", "Weekly"
        MONTHLY = "monthly", "Monthly"
        OFF = "off", "Off"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notification_settings")
    #: The My Feed email (mnvibe.accounts.digest): what's new from what the member follows, on Mondays (weekly) or the
    #: first Monday of the month (monthly).
    my_feed = models.CharField("My Feed", max_length=7, choices=Feed.choices, default=Feed.OFF,
                               help_text="Emails sent weekly on Monday or monthly on the first Monday.")
    #: When the last My Feed email went: the next lists only what was announced after it.
    my_feed_sent_at = models.DateTimeField(null=True, blank=True, editable=False)
    #: The day the My Feed email was last considered (so it goes once that day, even when there was nothing to send).
    my_feed_checked_on = models.DateField(null=True, blank=True, editable=False)
    #: What the member sent in was published.
    published = models.BooleanField("Published", default=False)
    #: What the member sent in was rejected (sent back to them, with any note).
    rejected = models.BooleanField("Rejected", default=False)
    #: The member was given or lost the Contributor, Trusted, Writer or Moderator role,
    #: or their application to post was decided. The one choice that starts on.
    role_changes = models.BooleanField("Role change", default=True)
    #: Moderators and admins: submissions waiting in the moderation queue.
    queue = models.CharField("Moderation queue", max_length=5, choices=Queue.choices, default=Queue.NONE)
    #: Admins: the nightly database backup failed (mnvibe.core.backups).
    backup_failures = models.BooleanField("Backup failed", default=False)
    #: Admins: production's media folder grew more than Site settings' warning in a day (mnvibe.core.health).
    media_growth = models.BooleanField("Media growth", default=False)
    #: Admins: a worker job was marked running for over 24 hours (mnvibe.core.health.email_stuck).
    stuck_jobs = models.BooleanField("Stuck job", default=False)
    #: The day the last daily summary was considered (so it goes once a day).
    summary_sent_on = models.DateField(null=True, blank=True, editable=False)

    class Meta:
        verbose_name_plural = "notifications"

    def __str__(self):
        return f"Notifications for {self.user}"


class Application(models.Model):
    """A User's request to be a Contributor, who may post. Sent from
    /account/apply; a Moderator or Admin decides it on
    /moderation/applications (mnvibe.moderation.applications). A member
    turned down may apply again, as a new application."""

    class State(models.TextChoices):
        PENDING = "pending", "Pending review"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="applications")
    wants_to_post = models.TextField(
        "Describe yourself and what you intend to post. Do you represent any business or artist you'd like to have edit "
        "access to?", max_length=2000)
    state = models.CharField(max_length=8, choices=State.choices, default=State.PENDING, db_index=True, editable=False)
    #: Shown to the member with a rejection.
    note = models.TextField(blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True, editable=False)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+", editable=False)

    class Meta:
        ordering = ["created_at"]  # oldest first: the queue
        constraints = [models.UniqueConstraint(fields=["user"], condition=models.Q(state="pending"),
                                               name="one_pending_application_per_member")]

    def __str__(self):
        return f"Application by {self.user} ({self.get_state_display()})"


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


class Follow(models.Model):
    """Something a member follows: an artist, venue, promoter or label, or Stuff as a whole (every article: the
    Article content type with object_id 0). Its shows, media and articles make up the member's My Feed.
    Unfollowing keeps the row, dated, so Account > Following can offer the last five back."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="follows")
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.PositiveBigIntegerField()
    item = GenericForeignKey("content_type", "object_id")
    followed_at = models.DateTimeField()
    unfollowed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "content_type", "object_id"], name="follow_once")]
        indexes = [models.Index(fields=["user", "unfollowed_at"])]

    def __str__(self):
        return f"{self.user} follows {self.item or 'Stuff'}"
