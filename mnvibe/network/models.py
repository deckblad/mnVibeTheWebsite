"""The Network page's links: other sites of the local scene, each a picture, a name and an address."""

from django.contrib.contenttypes.fields import GenericRelation
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone

from mnvibe.core import slugs
from mnvibe.core.models import RESERVED_SLUGS, HasEditPage


class NetworkLink(HasEditPage, models.Model):
    """Listed on /network, alphabetically; there's no page of its own: the entry links straight to ``url``.
    Called "Link" on the site. Only Admins add, edit and delete them."""

    url_prefix = "network"

    title = models.CharField("Name", max_length=255)
    slug = models.SlugField(max_length=100, unique=True, blank=True)
    url = models.URLField("Web address", max_length=1000)
    description = models.TextField(blank=True)
    image = models.ImageField(upload_to="%Y-%m/", max_length=255)
    image_alt = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    #: Whoever adds a link owns it, so it's listed under their Account → Submissions.
    memberships = GenericRelation("accounts.Membership")

    class Meta:
        verbose_name = "link"
        ordering = [Lower("title"), "pk"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return "/network"

    def default_slug(self) -> str:
        return slugs.unique_slug(slugs.slugify(self.title, self.url_prefix) or "link", self.slug_taken)

    def slug_taken(self, candidate: str) -> bool:
        return candidate in RESERVED_SLUGS or NetworkLink.objects.filter(slug=candidate).exclude(pk=self.pk).exists()

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = self.default_slug()
        super().save(*args, **kwargs)
