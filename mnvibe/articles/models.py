"""News and blog posts ("Stuff"). Staff-only; the source for social cross-posting."""

from django.conf import settings
from django.db import models

from mnvibe.core.models import Publishable


class Article(Publishable):
    """Public URL: /article/<slug>."""

    url_prefix = "article"

    byline = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="articles")
    summary = models.TextField(blank=True, help_text="Teaser for listings and feeds; first paragraph if blank.")
    body = models.TextField(blank=True)  # sanitized rich text
    image = models.ImageField(upload_to="%Y-%m/", max_length=255, blank=True)
    image_alt = models.CharField(max_length=255, blank=True)
    featured = models.BooleanField(default=False, help_text="Show at the top of the home page.")

    class Meta:
        ordering = ["-published_at"]
        constraints = [models.UniqueConstraint(fields=["slug"], name="article_slug_unique")]
