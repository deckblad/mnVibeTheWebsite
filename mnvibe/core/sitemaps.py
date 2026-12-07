"""/sitemap.xml: every published item page, series pages, genres, and the
home and list pages. Drafts, pending items and member pages aren't in it.
Addresses use SITE_DOMAIN."""

from django.conf import settings
from django.contrib.sitemaps import Sitemap
from django.db.models import Q
from django.urls import reverse

from mnvibe.articles.models import Article
from mnvibe.core.models import Genre, Status
from mnvibe.directory.models import Artist, Label, Promoter, Venue
from mnvibe.directory.views import SECTIONS
from mnvibe.events.models import Event, EventSeries
from mnvibe.releases.models import Release


class SiteSitemap(Sitemap):
    limit = 10000

    def get_domain(self, site=None):
        return settings.SITE_DOMAIN

    def get_protocol(self, protocol=None):
        return settings.ACCOUNT_DEFAULT_HTTP_PROTOCOL


class Items(SiteSitemap):
    def __init__(self, model):
        self.model = model

    def items(self):
        return self.model.objects.published().order_by("pk")

    def lastmod(self, item):
        return item.updated_at


class Shows(Items):
    """Shows with a page of their own (series dates nobody edited on their
    own are on their series page)."""

    def __init__(self):
        super().__init__(Event)

    def items(self):
        return Event.objects.published().filter(
            Q(series__isnull=True) | Q(detached_from_series=True)).order_by("pk")


class Series(SiteSitemap):
    def items(self):
        return EventSeries.objects.filter(events__status=Status.PUBLISHED).distinct().order_by("pk")


class Genres(SiteSitemap):
    def items(self):
        return Genre.objects.order_by("pk")


class Pages(SiteSitemap):
    def items(self):
        return ["home", "shows", "shows-upcoming", "shows-just-announced", "shows-past", "performances", "releases",
                "articles", "network", *SECTIONS]

    def location(self, name):
        return reverse(name)


SITEMAPS = {
    "pages": Pages(), "shows": Shows(), "series": Series(), "articles": Items(Article),
    "releases": Items(Release), "artists": Items(Artist), "venues": Items(Venue),
    "promoters": Items(Promoter), "labels": Items(Label), "genres": Genres(),
}
