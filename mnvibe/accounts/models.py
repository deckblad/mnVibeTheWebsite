"""Users, trust levels, and per-item roles (owner / editor)."""

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models


class TrustLevel(models.TextChoices):
    # Site-wide trust. Staff powers (moderator, admin) use Django's built-in
    # groups and is_staff/is_superuser instead.
    NEW = "new", "New member"          # submissions and edits go to the review queue
    TRUSTED = "trusted", "Trusted"     # publishes directly; still reviewable after the fact
    RESTRICTED = "restricted", "Restricted"  # may sign in but not submit (abuse handling)


class User(AbstractUser):
    display_name = models.CharField(max_length=150, blank=True)
    trust_level = models.CharField(max_length=10, choices=TrustLevel.choices, default=TrustLevel.NEW)
    #: Count of approved submissions; reaching TRUST_THRESHOLD promotes NEW -> TRUSTED.
    approved_submissions = models.PositiveIntegerField(default=0)
    legacy_uid = models.PositiveIntegerField(null=True, blank=True, unique=True, editable=False)

    def __str__(self):
        return self.display_name or self.username

    @property
    def publishes_directly(self) -> bool:
        return self.is_staff or self.trust_level == TrustLevel.TRUSTED

    def record_approval(self):
        """Called when a moderator approves one of this user's submissions."""
        self.approved_submissions += 1
        if (
            self.trust_level == TrustLevel.NEW
            and self.approved_submissions >= settings.TRUST_THRESHOLD
        ):
            self.trust_level = TrustLevel.TRUSTED
        self.save(update_fields=["approved_submissions", "trust_level"])


class Role(models.TextChoices):
    OWNER = "owner", "Owner"    # edit, manage the team, transfer or archive
    EDITOR = "editor", "Editor"  # edit content only


class Membership(models.Model):
    """Grants a user a role on one content item (an Artist, Venue, Event...).

    Several users can share an item (bandmates, venue staff). Self-service
    claims of unowned items start as ``pending`` and follow the same
    moderation rules as content submissions.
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
