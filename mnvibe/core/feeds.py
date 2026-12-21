"""RSS feeds. /rss.xml (the old site's address): the newest published
articles, shows, performances and releases together. Each section has its
own: /articles/rss.xml, /performances/rss.xml and /releases/rss.xml, and
/shows/rss.xml (upcoming shows, newest announced first: readers sort by
date posted anyway). Each artist, venue, promoter, label and genre has one
too, e.g. /artist/<slug>/rss.xml: its shows and media, newest posted first.
Each member has their own My Feed at /feed/<key>/rss.xml (a long random key,
see mnvibe.accounts.following): what they follow, as on /feed.

Every entry carries the whole item as HTML (<content:encoded>: picture,
key facts, description) and its genres, artists and venue as categories.
"""

import re
from itertools import chain

from django.contrib.syndication.views import Feed
from django.db.models import F, Q
from django.shortcuts import get_object_or_404
from django.template.loader import render_to_string
from django.utils.feedgenerator import Rss201rev2Feed

from mnvibe.articles.models import Article
from mnvibe.core import seo
from mnvibe.core.models import Genre, site_settings
from mnvibe.directory.models import Artist, Label, Promoter, Venue
from mnvibe.events.models import Event
from mnvibe.releases.models import Release

SHOW_PARTS = ("venue", "series")
SHOW_LISTS = ("genres", "lineup__artist", "prices", "presenters__promoter", "presenters__artist", "presenters__label")
MEDIA_PARTS = ("label",)
MEDIA_LISTS = ("genres", "credits__artist")


def size() -> int:
    """How many items each feed has (Site settings)."""
    return site_settings().feed_size


def shows(events):
    return events.select_related(*SHOW_PARTS).prefetch_related(*SHOW_LISTS)


def media(releases):
    return releases.select_related(*MEDIA_PARTS).prefetch_related(*MEDIA_LISTS)


def newest_posted(queryset):
    return queryset.filter(published_at__isnull=False).order_by(F("published_at").desc(), "-pk")


def merged(*lists):
    """Several newest-posted lists as one, newest posted first, cut to the feed's size."""
    return sorted(chain(*lists), key=lambda item: item.published_at, reverse=True)[:size()]


#: Characters XML 1.0 can't carry (some imported text has them).
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_RELATIVE = re.compile(r'\b(src|href)="(/[^/"][^"]*|/)"')


def absolute_links(html: str) -> str:
    """Every site-relative src/href made absolute: feed readers show entries away from the site."""
    return _RELATIVE.sub(lambda m: f'{m[1]}="{seo.absolute(m[2])}"', html)


class ContentFeed(Rss201rev2Feed):
    """RSS 2.0 with each entry's whole content in <content:encoded>."""

    def rss_attributes(self):
        return {**super().rss_attributes(), "xmlns:content": "http://purl.org/rss/1.0/modules/content/"}

    def add_item_elements(self, handler, item):
        super().add_item_elements(handler, item)
        if item.get("content"):
            handler.addQuickElement("content:encoded", item["content"])


class SiteFeed(Feed):
    feed_type = ContentFeed
    title = "mnVibe"
    path = "/"
    feed_path = "/rss.xml"
    #: Shows' titles carry their date (in the section and entry feeds).
    dated_titles = False

    def description(self):
        return site_settings().site_description

    def link(self):
        return seo.absolute(self.path)

    def feed_url(self):
        return seo.absolute(self.feed_path)

    def items(self):
        return merged(
            newest_posted(Article.objects.published())[:size()],
            newest_posted(shows(Event.objects.published()))[:size()],
            newest_posted(media(Release.objects.published()))[:size()],
        )

    def item_title(self, item):
        if not isinstance(item, Event):
            return item.title
        title = f"CANCELLED: {item.title}" if item.cancelled else item.title
        return f"{title} ({seo.when(item)})" if self.dated_titles and item.starts_at else title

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

    def item_categories(self, item):
        """Genres, then artists (lineup or credits), then the venue."""
        if isinstance(item, Event):
            names = [*item.genres.all(), *(slot.artist for slot in item.lineup.all())]
            return [str(n) for n in names] + ([str(item.venue)] if item.venue_id else [])
        if isinstance(item, Release):
            return [str(n) for n in (*item.genres.all(), *(credit.artist for credit in item.credits.all()))]
        return []

    def item_extra_kwargs(self, item):
        field = next((f for f in ("flyer", "cover", "image") if getattr(item, f, None)), None)
        html = render_to_string("feeds/item.html", {
            "item": item, "kind": seo.kind_of(item),
            "picture": getattr(item, field) if field else None,
            "alt": getattr(item, f"{field}_alt", "") if field else "",
        })
        return {"content": absolute_links(_CONTROL.sub("", re.sub(r"\n\s*\n", "\n", html)).strip())}


class ArticlesFeed(SiteFeed):
    title = "mnVibe: Stuff"
    path = "/articles"
    feed_path = "/articles/rss.xml"

    def items(self):
        return newest_posted(Article.objects.published())[:size()]


class ReleasesFeed(SiteFeed):
    title = "mnVibe: Releases"
    path = "/releases"
    feed_path = "/releases/rss.xml"
    kind = Release.Kind.RELEASE

    def items(self):
        return newest_posted(media(Release.objects.published().filter(kind=self.kind)))[:size()]


class PerformancesFeed(ReleasesFeed):
    title = "mnVibe: Performances"
    path = "/performances"
    feed_path = "/performances/rss.xml"
    kind = Release.Kind.PERFORMANCE


class ShowsFeed(SiteFeed):
    """Upcoming shows as announcements: the newest posted first."""

    title = "mnVibe: Upcoming Shows"
    path = "/shows"
    feed_path = "/shows/rss.xml"
    dated_titles = True

    def items(self):
        return shows(Event.objects.upcoming()).order_by(F("published_at").desc(nulls_last=True), "-pk")[:size()]


class EntryFeed(SiteFeed):
    """One artist's, venue's, promoter's, label's or genre's shows and media, newest posted first."""

    model = None
    dated_titles = True

    def get_object(self, request, slug):
        found = self.model.objects.all() if self.model is Genre else self.model.objects.published()
        return get_object_or_404(found, slug=slug)

    def title(self, entry):
        return f"mnVibe: {entry}"

    def description(self, entry):
        return seo.description(entry) or site_settings().site_description

    def link(self, entry):
        return seo.absolute(entry.get_absolute_url())

    def feed_url(self, entry):
        return seo.absolute(entry.get_absolute_url() + "/rss.xml")

    def items(self, entry):
        events = newest_posted(shows(Event.objects.published()))
        releases = newest_posted(media(Release.objects.published()))
        if isinstance(entry, Venue):
            return events.filter(venue=entry)[:size()]
        if isinstance(entry, Promoter):
            return events.filter(presenters__promoter=entry).distinct()[:size()]
        if isinstance(entry, Artist):
            events = events.filter(Q(lineup__artist=entry) | Q(presenters__artist=entry)).distinct()
            releases = releases.filter(credits__artist=entry)
        elif isinstance(entry, Label):
            events, releases = events.filter(presenters__label=entry).distinct(), releases.filter(label=entry)
        else:  # Genre
            events, releases = events.filter(genres=entry), releases.filter(genres=entry)
        return merged(events[:size()], releases[:size()])


class ArtistFeed(EntryFeed):
    model = Artist


class VenueFeed(EntryFeed):
    model = Venue


class PromoterFeed(EntryFeed):
    model = Promoter


class LabelFeed(EntryFeed):
    model = Label


class GenreFeed(EntryFeed):
    model = Genre


class MemberFeed(SiteFeed):
    """A member's My Feed: the newest from everything they follow, as on /feed. Found by its key alone."""

    title = "mnVibe: My Feed"
    path = "/feed"
    dated_titles = True

    def get_object(self, request, key):
        from mnvibe.accounts.models import User

        return get_object_or_404(User, feed_token=key, is_active=True)

    def feed_url(self, member):
        return seo.absolute(f"/feed/{member.feed_token}/rss.xml")

    def items(self, member):
        from mnvibe.accounts import following

        return following.feed(member)[:size()]
