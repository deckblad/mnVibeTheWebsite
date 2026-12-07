"""A record of every upload started, for limits and for tracing abuse; and the crops of edited pictures."""

from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.db import models


class Upload(models.Model):
    """One picture or audio file someone started uploading (see uploads.py).

    Used to limit how many uploads a person can start in a short time, and
    shown in the back office. Rows older than 90 days are deleted.
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="uploads")
    kind = models.CharField(max_length=10)
    filename = models.CharField(max_length=255)
    size = models.BigIntegerField(help_text="Bytes.")
    started_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-started_at"]

    def __str__(self):
        return f"{self.filename} ({self.kind}, {self.user})"


class ImageEdit(models.Model):
    """A picture cropped or turned in the picture editor (see images.py): the file as uploaded, kept as it
    was, and the edit. The item's picture field holds the edited copy (``…-edited.jpg``), used everywhere."""

    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.PositiveBigIntegerField()
    field = models.CharField(max_length=30)
    original = models.CharField(max_length=255, help_text="The file as uploaded.")
    turns = models.PositiveSmallIntegerField(default=0, help_text="Quarter turns clockwise.")
    x = models.PositiveIntegerField()
    y = models.PositiveIntegerField()
    width = models.PositiveIntegerField()
    height = models.PositiveIntegerField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["content_type", "object_id", "field"], name="one_edit_per_picture")]

    def __str__(self):
        return f"{self.original} ({self.width}x{self.height})"
