"""Drafts and the review queue.

How it works
============

Everything a member saves goes into a :class:`Submission`. A submission
groups all the changes made together. For example, a new event plus the
new artists and venue created while filling it in. A moderator reviews and
approves or rejects it as one unit.

* **New items** are real rows with ``status=draft`` (while the member is
  still working) or ``pending`` (submitted). They can be linked to right away
  (an event's lineup can include a brand-new artist), but nothing
  unpublished is ever shown publicly. Approving the submission publishes them.

* **Edits to published items** never touch the live row. The proposed
  values are stored as JSON in a :class:`Change` (``action=update``). The
  member sees their draft. The public sees the live version. Approving
  applies the change through the same form used for editing.

* **Members who publish directly** (Trusted, Contributor, Moderator; see
  ``core.permissions.publishes_directly``) go through the same path, but
  their submissions are approved automatically. The submission stays as a
  history record that moderators can review afterwards.

Approved and rejected counts per member feed the list of members to
consider for the Trusted role, which an Admin gives by hand.

Saves are recorded by :mod:`mnvibe.moderation.records`; held changes to
published items live in :mod:`mnvibe.moderation.held`; approving and
rejecting are in :mod:`mnvibe.moderation.actions`; the emails in
:mod:`mnvibe.moderation.notify`; the queue pages in
:mod:`mnvibe.moderation.views`.
"""

from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models


class Submission(models.Model):
    class State(models.TextChoices):
        DRAFT = "draft", "Draft"          # member still editing; not in the queue
        PENDING = "pending", "Pending review"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        WITHDRAWN = "withdrawn", "Withdrawn"

    submitter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="submissions")
    state = models.CharField(max_length=10, choices=State.choices, default=State.DRAFT, db_index=True)
    note_to_moderator = models.TextField(blank=True)
    moderator_note = models.TextField(blank=True, help_text="Shown to the submitter.")
    auto_approved = models.BooleanField(default=False, help_text="Applied immediately (a member who publishes directly).")

    created_at = models.DateTimeField(auto_now_add=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["submitted_at"]  # oldest first: the queue

    def __str__(self):
        return f"Submission #{self.pk} by {self.submitter} ({self.get_state_display()})"


class Change(models.Model):
    """One item created or edited within a submission."""

    class Action(models.TextChoices):
        CREATE = "create", "Create"  # the item row exists, unpublished
        UPDATE = "update", "Update"  # proposed values held in ``data``

    submission = models.ForeignKey(Submission, on_delete=models.CASCADE, related_name="changes")
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.PositiveBigIntegerField()
    item = GenericForeignKey("content_type", "object_id")

    action = models.CharField(max_length=6, choices=Action.choices)
    #: For updates: the edit form's cleaned data, including relations
    #: (lineup, presenters, genres, links), serialized to JSON.
    data = models.JSONField(null=True, blank=True)
    #: The item's ``updated_at`` when the draft was started. If the live item
    #: changed since, the moderator is warned about a conflict.
    base_updated_at = models.DateTimeField(null=True, blank=True)
    applied_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["content_type", "object_id"])]
        constraints = [
            models.UniqueConstraint(
                fields=["submission", "content_type", "object_id"], name="one_change_per_item_per_submission"
            )
        ]

    def __str__(self):
        return f"{self.get_action_display()} {self.content_type.model} #{self.object_id}"


class ModerationSettings(models.Model):
    """Site-wide moderation settings: one row, edited in the back office
    (Moderation -> Moderation settings)."""

    trusted_threshold = models.PositiveIntegerField(
        "Past Threshold (published submissions)", default=10)

    class Meta:
        verbose_name = verbose_name_plural = "moderation settings"

    def __str__(self):
        return "Moderation settings"

    @classmethod
    def load(cls) -> "ModerationSettings":
        return cls.objects.get_or_create(pk=1)[0]
