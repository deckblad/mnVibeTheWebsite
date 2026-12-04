"""A record of every upload started, for limits and for tracing abuse."""

from django.conf import settings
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
