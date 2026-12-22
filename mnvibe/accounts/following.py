"""Following: members follow artists, venues, promoters and labels, and Stuff as a whole (every article).

What they follow makes up My Feed: the home page's section (signed-in members), /feed (all of it, paged) and the
member's own RSS feed at /feed/<key>/rss.xml. Every list is in order of announcement, newest first; a repeating
show counts once, as on the home page's Just Announced. Follower numbers are shown nowhere.
"""

from itertools import chain

from django.contrib.contenttypes.models import ContentType
from django.db.models import F, Q
from django.utils import timezone

from mnvibe.articles.models import Article
from mnvibe.directory.models import Artist, Label, Promoter, Venue
from mnvibe.events.models import Event
from mnvibe.releases.models import Release

#: What can be followed, by the name the Follow button posts.
KINDS = {"artist": Artist, "venue": Venue, "promoter": Promoter, "label": Label, "stuff": Article}
#: Stuff is followed as a whole: the Article type with this object_id.
STUFF = 0
#: How many unfollowed things Account > Following offers back.
RECENT = 5


def kind_of(item) -> str:
    """The Follow button's name for an item (an artist, venue, promoter or label), or "" if it can't be followed."""
    return next((kind for kind, model in KINDS.items() if model is not Article and isinstance(item, model)), "")


def _key(kind, item):
    return ContentType.objects.get_for_model(KINDS[kind]), STUFF if kind == "stuff" else item.pk


def is_following(user, kind, item=None) -> bool:
    if not user.is_authenticated or not kind:
        return False
    content_type, object_id = _key(kind, item)
    return user.follows.filter(content_type=content_type, object_id=object_id, unfollowed_at__isnull=True).exists()


def set_following(user, kind, item, follow: bool):
    content_type, object_id = _key(kind, item)
    now = timezone.now()
    if follow:
        user.follows.update_or_create(content_type=content_type, object_id=object_id,
                                      defaults={"followed_at": now, "unfollowed_at": None})
    else:
        user.follows.filter(content_type=content_type, object_id=object_id, unfollowed_at__isnull=True).update(
            unfollowed_at=now)


class Followed:
    """One row on Account > Following: the item (None for Stuff), its kind and name, and whether it's followed."""

    def __init__(self, follow):
        self.kind = next(kind for kind, model in KINDS.items()
                         if ContentType.objects.get_for_model(model).pk == follow.content_type_id)
        self.item = None if self.kind == "stuff" else follow.item
        self.following = follow.unfollowed_at is None
        self.name = "Stuff" if self.item is None else str(self.item)
        self.type = "All articles" if self.item is None else self.kind.capitalize()
        self.url = self.item.get_absolute_url() if self.item is not None else "/articles"
        self.target = "" if self.item is None else self.item.pk


def _rows(follows):
    # An item deleted since it was followed drops out of the list.
    return [row for row in map(Followed, follows) if row.kind == "stuff" or row.item is not None]


def following(user):
    """What the member follows, A-Z by name."""
    follows = user.follows.filter(unfollowed_at__isnull=True).select_related("content_type").prefetch_related("item")
    return sorted(_rows(follows), key=lambda row: row.name.casefold())


def recently_unfollowed(user):
    """The last few things the member unfollowed, most recent first, to follow again."""
    follows = user.follows.filter(unfollowed_at__isnull=False).order_by("-unfollowed_at")
    return _rows(follows.select_related("content_type").prefetch_related("item")[:RECENT])


def _ids(user, model):
    content_type = ContentType.objects.get_for_model(model)
    return list(user.follows.filter(content_type=content_type, unfollowed_at__isnull=True).values_list("object_id", flat=True))


def _announced(item):
    return getattr(item, "announced_at", None) or item.published_at


class Merged:
    """Shows, media and articles as one list, newest announced first, that a Paginator can page: each slice
    fetches only as many of each as it needs."""

    def __init__(self, *querysets):
        self.querysets = querysets

    def count(self):
        return sum(queryset.count() for queryset in self.querysets)

    def __len__(self):
        return self.count()

    def __getitem__(self, index):
        if not isinstance(index, slice):
            return self[index:index + 1][0]
        stop = index.stop if index.stop is not None else self.count()
        items = sorted(chain(*(queryset[:stop] for queryset in self.querysets)), key=_announced, reverse=True)
        return items[index]


#: My Feed's sections, in order: key (also the section's id and page parameter, <key>_page) and title.
SECTIONS = [("articles", "New Articles"), ("shows", "Upcoming Shows"), ("releases", "New Releases"),
            ("performances", "New Performances")]


#: The "[all ...]" links under My Feed's lists (on /feed and in the email): the whole list on the site, as the home
#: page's [more] links.
ALL = {"shows": "/shows", "releases": "/media#releases", "performances": "/media#performances"}


def lists(user):
    """What the member follows, one list per section ({key: queryset}), only for the sections what they follow
    brings: articles (Stuff), shows (artists, venues, promoters, labels) and releases and performances (artists,
    labels). Shows are the upcoming ones, soonest first, a repeating show once (its next date); the rest newest
    announced first."""
    artists, venues, promoters, labels = (_ids(user, model) for model in (Artist, Venue, Promoter, Label))
    found = {}
    if STUFF in _ids(user, Article):
        found["articles"] = Article.objects.published().filter(published_at__isnull=False).select_related("byline") \
            .order_by(F("published_at").desc(), "-pk")
    if artists or venues or promoters or labels:
        shows = Event.objects.filter(Q(venue__in=venues) | Q(presenters__promoter__in=promoters) | Q(
            lineup__artist__in=artists) | Q(presenters__artist__in=artists) | Q(presenters__label__in=labels))
        found["shows"] = Event.objects.just_announced().filter(pk__in=shows.values("pk"), announced_at__isnull=False) \
            .order_by("starts_at", "pk").for_list()
    if artists or labels:
        media = Release.objects.published().filter(
            pk__in=Release.objects.filter(Q(credits__artist__in=artists) | Q(label__in=labels)).values("pk"),
            published_at__isnull=False,
        ).prefetch_related("credits__artist", "genres").order_by(F("published_at").desc(), "-pk")
        found["releases"] = media.filter(kind=Release.Kind.RELEASE)
        found["performances"] = media.filter(kind=Release.Kind.PERFORMANCE)
    return found


def feed(user) -> Merged:
    """Everything new from what the member follows, all sections together, newest announced first: the member's
    RSS feed and the My Feed email."""
    found = lists(user)
    if "shows" in found:  # newest announced first here, like the rest
        found["shows"] = found["shows"].order_by(F("announced_at").desc(), "-pk")
    return Merged(*found.values())
