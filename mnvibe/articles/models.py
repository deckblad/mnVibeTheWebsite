"""News and blog posts ("Stuff"). Staff-only; the source for social cross-posting."""

from django.conf import settings
from django.db import models, transaction
from django.utils.text import Truncator

from mnvibe.core.models import Publishable, PublishedQuerySet


class ArticleQuerySet(PublishedQuerySet):
    def published(self):
        """Published articles, without the site's own pages (Help): those only show at their own address."""
        return super().published().filter(page="")


class Article(Publishable):
    """Public URL: /article/<slug>; a site page (Help) is at its own address instead."""

    url_prefix = "article"

    #: The site's own pages kept as articles, edited like any other: Help (/help) and Submission Guidelines
    #: (/help/guidelines, linked at the top of every add form, and the agreement on the Apply to Post form).
    HELP = "help"
    GUIDELINES = "guidelines"
    PAGES = [(HELP, "Help"), (GUIDELINES, "Submission Guidelines")]

    byline = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="articles")
    summary = models.TextField(blank=True, help_text="Teaser for listings and feeds; first paragraph if blank.")
    body = models.TextField(blank=True)  # sanitized rich text
    image = models.ImageField(upload_to="%Y-%m/", max_length=255, blank=True)
    image_alt = models.CharField(max_length=255, blank=True)
    featured = models.BooleanField(default=False, help_text="Show at the top of the home page.")
    page = models.CharField(max_length=20, blank=True, choices=PAGES, editable=False)

    objects = ArticleQuerySet.as_manager()

    class Meta:
        ordering = ["-published_at"]
        constraints = [
            models.UniqueConstraint(fields=["slug"], name="article_slug_unique"),
            models.UniqueConstraint(fields=["featured"], condition=models.Q(featured=True), name="one_featured_article"),
            models.UniqueConstraint(fields=["page"], condition=~models.Q(page=""), name="one_article_a_page"),
        ]

    @classmethod
    def help(cls):
        """The Help article, or None."""
        return cls.objects.filter(page=cls.HELP).first()

    @classmethod
    def guidelines(cls):
        """The Submission Guidelines article, published or not (it's the agreement on the Apply to Post form), or None."""
        return cls.objects.filter(page=cls.GUIDELINES).first()

    @property
    def page_url(self) -> str:
        return {self.HELP: "/help", self.GUIDELINES: "/help/guidelines"}.get(self.page, "")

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
