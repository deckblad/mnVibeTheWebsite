"""RSS feeds. /rss.xml (the old site's address): the newest published
articles, shows, performances and releases together. Each section has its
own: /articles/rss.xml, /performances/rss.xml and /releases/rss.xml (newest
first), and /shows/rss.xml (upcoming shows, soonest first)."""

from itertools import chain

from django.contrib.syndication.views import Feed

from mnvibe.articles.models import Article
from mnvibe.core import seo
from mnvibe.core.models import site_settings
from mnvibe.events.models import Event
from mnvibe.releases.models import Release


def size() -> int:
    """How many items each feed has (Site settings)."""
    return site_settings().feed_size


class SiteFeed(Feed):
    title = "mnVibe"
    path = "/"

    def description(self):
        return site_settings().site_description
    feed_path = "/rss.xml"

    def link(self):
        return seo.absolute(self.path)

    def feed_url(self):
        return seo.absolute(self.feed_path)

    def items(self):
        found = chain(
            Article.objects.published().filter(published_at__isnull=False).order_by("-published_at")[:size()],
            Event.objects.published().filter(published_at__isnull=False).select_related("venue")
            .order_by("-published_at")[:size()],
            Release.objects.published().filter(published_at__isnull=False).order_by("-published_at")[:size()],
        )
        return sorted(found, key=lambda item: item.published_at, reverse=True)[:size()]

    def item_title(self, item):
        return item.title

    def item_description(self, item):
        return seo.description(item)

    def item_link(self, item):
        return seo.absolute(item.get_absolute_url())

    def item_guid(self, item):
        return seo.absolute(item.own_url())

    def item_pubdate(self, item):
        return item.published_at

    def item_updateddate(self, item):
        return item.updated_at


class ArticlesFeed(SiteFeed):
    title = "mnVibe: Stuff"
    path = "/articles"
    feed_path = "/articles/rss.xml"

    def items(self):
        return Article.objects.published().filter(published_at__isnull=False).order_by("-published_at")[:size()]


class ReleasesFeed(SiteFeed):
    title = "mnVibe: Releases"
    path = "/releases"
    feed_path = "/releases/rss.xml"
    kind = Release.Kind.RELEASE

    def items(self):
        return (Release.objects.published().filter(kind=self.kind, published_at__isnull=False)
                .order_by("-published_at")[:size()])


class PerformancesFeed(ReleasesFeed):
    title = "mnVibe: Performances"
    path = "/performances"
    feed_path = "/performances/rss.xml"
    kind = Release.Kind.PERFORMANCE


class ShowsFeed(SiteFeed):
    title = "mnVibe: Upcoming Shows"
    path = "/shows"
    feed_path = "/shows/rss.xml"

    def items(self):
        return Event.objects.upcoming().select_related("venue")[:size()]

    def item_title(self, item):
        return f"{item.title} ({seo.when(item)})"
