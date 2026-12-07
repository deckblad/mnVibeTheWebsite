"""News and blog posts ("Stuff"). Staff-only; the source for social cross-posting."""

from django.conf import settings
from django.db import models, transaction
from django.utils.text import Truncator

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
        constraints = [
            models.UniqueConstraint(fields=["slug"], name="article_slug_unique"),
            models.UniqueConstraint(fields=["featured"], condition=models.Q(featured=True), name="one_featured_article"),
        ]

    @property
    def teaser(self) -> str:
        """The summary, or else the first 40 words of the text (HTML)."""
        return self.summary or Truncator(self.body).words(40, html=True, truncate=" …")

    def validate_constraints(self, exclude=None):
        """Featuring an article in a form is fine even when another is featured: save() takes it over."""
        super().validate_constraints(exclude={*(exclude or ()), "featured"})

    def save(self, *args, **kwargs):
        """Only one article is featured: featuring this one un-features the rest."""
        with transaction.atomic():
            if self.featured:
                Article.objects.filter(featured=True).exclude(pk=self.pk).update(featured=False)
            super().save(*args, **kwargs)
