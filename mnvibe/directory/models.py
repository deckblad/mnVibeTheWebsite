"""The directory: artists, venues, promoters and labels."""

from django.contrib.contenttypes.fields import GenericRelation
from django.db import models

from mnvibe.core.models import Publishable
from mnvibe.core.sort_names import default_sort_name, index_letter


class DirectoryEntry(Publishable):
    """Common fields for everything listed in an A-Z index."""

    sort_name = models.CharField(
        max_length=255,
        blank=True,
        help_text='Where it is listed A-Z, e.g. "Cellar Fargo" for "The Cellar Fargo", or "Lofthus, Sam" '
        "to list a person under their surname. Leave blank to make one from the name.",
    )
    #: The A-Z page it's listed on: a letter or "#". Worked out from
    #: sort_name when blank; the editing form lets people choose it.
    index_letter = models.CharField(max_length=1, blank=True, db_index=True)
    body = models.TextField(blank=True)  # sanitized rich text
    image = models.ImageField(upload_to="%Y-%m/", max_length=255, blank=True)
    image_alt = models.CharField(max_length=255, blank=True)
    links = GenericRelation("core.Link")

    class Meta:
        abstract = True
        ordering = ["sort_name"]

    def save(self, *args, **kwargs):
        if not self.sort_name:
            self.sort_name = default_sort_name(self.title)
        if not self.index_letter:
            self.index_letter = index_letter(self.sort_name)
        super().save(*args, **kwargs)


class Artist(DirectoryEntry):
    url_prefix = "artist"

    class Meta(DirectoryEntry.Meta):
        constraints = [models.UniqueConstraint(fields=["slug"], name="artist_slug_unique")]


class Label(DirectoryEntry):
    url_prefix = "label"

    class Meta(DirectoryEntry.Meta):
        constraints = [models.UniqueConstraint(fields=["slug"], name="label_slug_unique")]


class Promoter(DirectoryEntry):
    url_prefix = "promoter"

    class Meta(DirectoryEntry.Meta):
        constraints = [models.UniqueConstraint(fields=["slug"], name="promoter_slug_unique")]


class Venue(DirectoryEntry):
    url_prefix = "venue"

    street = models.CharField(max_length=255, blank=True, help_text='Or a note like "DM for address".')
    city = models.CharField(max_length=100, blank=True)
    state = models.CharField(max_length=2, default="MN")
    postal_code = models.CharField(max_length=10, blank=True)
    country = models.CharField(max_length=2, default="US")
    # Not filled yet: venue pages ask Google for the map by name and address.
    # Kept for a future map of upcoming shows (one pin per venue).
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)

    class Meta(DirectoryEntry.Meta):
        constraints = [models.UniqueConstraint(fields=["slug"], name="venue_slug_unique")]
