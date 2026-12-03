"""Recordings: DJ mixes and live sets ("Performances") and records ("Releases")."""

from django.contrib.contenttypes.fields import GenericRelation
from django.db import models

from mnvibe.core.models import Publishable


class Release(Publishable):
    """Public URL: /audio/<slug>. Listed on /mixes or /releases by ``kind``."""

    class Kind(models.TextChoices):
        PERFORMANCE = "performance", "Performance"  # mixes, live sets -> /mixes
        RELEASE = "release", "Release"              # records, EPs, tracks -> /releases

    url_prefix = "audio"

    kind = models.CharField(max_length=12, choices=Kind.choices)
    artists = models.ManyToManyField("directory.Artist", through="ReleaseCredit", related_name="releases")
    label = models.ForeignKey("directory.Label", null=True, blank=True, on_delete=models.SET_NULL, related_name="releases")
    genres = models.ManyToManyField("core.Genre", related_name="releases", blank=True)
    released_on = models.DateField(null=True, blank=True)

    # Player: a SoundCloud/Bandcamp/etc. URL rendered as an embed from an
    # allow-list of providers, or an uploaded audio file.
    embed_url = models.URLField(max_length=1000, blank=True)
    audio_file = models.FileField(upload_to="%Y-%m/", max_length=255, blank=True)

    cover = models.ImageField(upload_to="%Y-%m/", max_length=255, blank=True)
    cover_alt = models.CharField(max_length=255, blank=True)
    body = models.TextField(blank=True)  # sanitized rich text
    links = GenericRelation("core.Link")

    class Meta:
        ordering = ["-published_at"]
        constraints = [models.UniqueConstraint(fields=["slug"], name="release_slug_unique")]


class ReleaseCredit(models.Model):
    """An artist credited on a release ("By"), in order."""

    release = models.ForeignKey(Release, on_delete=models.CASCADE, related_name="credits")
    artist = models.ForeignKey("directory.Artist", on_delete=models.PROTECT)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order"]
        constraints = [models.UniqueConstraint(fields=["release", "artist"], name="artist_once_per_release")]
