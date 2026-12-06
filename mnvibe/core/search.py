"""Site search (/search?keys=...&type=...): one list, best match first.

Uses PostgreSQL's own text search, so there's no extra service to run:

* **What's searched:** titles, text, and connected names. A show is found
  by its venue, lineup or genres; a release by its artists, label or
  genres; a venue by its city.
* **How it matches:** word forms ("remixes" finds "remix"), the start of
  words ("techn" finds "techno"), and close spellings of titles ("dacadance"
  finds "Decadance"). Accents and case don't matter.
* **Ranking:** artists, venues, promoters and labels always come first;
  then everything else. Within each group: title matches first, then
  connected names, then text; among equally good matches, genres, then
  upcoming shows, then the newest. A series' dates appear once, as
  the series page.

Only published items are found.
"""

import re
import unicodedata

from django.contrib.postgres.expressions import ArraySubquery
from django.contrib.postgres.search import SearchQuery, SearchRank, SearchVector, TrigramSimilarity
from django.db.models import F, FloatField, Func, OuterRef, Q, TextField, Value
from django.db.models.functions import Coalesce, Greatest
from django.utils import timezone

from mnvibe.articles.models import Article
from mnvibe.core.models import Genre
from mnvibe.directory.models import Artist, Label, Promoter, Venue
from mnvibe.events.models import Event, LineupSlot
from mnvibe.releases.models import Release, ReleaseCredit

#: The Type filter: value -> label. Results show the singular on each row.
TYPES = {
    "": "All", "show": "Shows", "artist": "Artists", "venue": "Venues", "promoter": "Promoters", "label": "Labels",
    "performance": "Performances", "release": "Releases", "article": "Stuff", "genre": "Genres",
}
#: Each kind's label on a result row.
LABELS = {
    "show": "Show", "artist": "Artist", "venue": "Venue", "promoter": "Promoter", "label": "Label",
    "performance": "Performance", "release": "Release", "article": "Stuff", "genre": "Genre",
}
#: Kinds whose page gathers everything under that name.
HUBS = {"artist", "venue", "promoter", "label", "genre"}
#: Directory kinds: always listed before shows, audio, stuff and genres.
DIRECTORY = {"artist", "venue", "promoter", "label"}
#: How close a misspelt title must be to count (0-1).
SIMILAR = 0.3
#: Most matches taken from each kind before they're ranked together.
PER_KIND = 200
#: Scores are compared in steps of this size; within a step, directory
#: pages come first, then upcoming shows, then the newest.
STEP = 0.05
CONFIG = "english"


def unaccent(expression):
    return Func(expression, function="unaccent", output_field=TextField())


def joined(queryset, field):
    """The values of ``field`` in ``queryset`` (filtered on OuterRef), as one string."""
    return Func(ArraySubquery(queryset.values(field)), Value(" "), function="array_to_string",
                output_field=TextField())


def plain(text: str) -> str:
    """Lower case, without accents."""
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).lower()


def query_for(keys: str) -> SearchQuery | None:
    """Every word must match, each as a word form or the start of a word."""
    words = re.findall(r"\w+", plain(keys))
    if not words:
        return None
    return SearchQuery(" & ".join(f"{w}:*" for w in words), search_type="raw", config=CONFIG)


def vector(*weighted):
    """A search document from (expression, weight) pairs."""
    parts = [SearchVector(unaccent(Coalesce(expr, Value(""), output_field=TextField())), weight=weight, config=CONFIG)
             for expr, weight in weighted]
    document = parts[0]
    for part in parts[1:]:
        document = document + part
    return document


def _genre_names(through_field):
    return joined(Genre.objects.filter(**{through_field: OuterRef("pk")}), "name")


def kinds():
    """(kind, queryset, document) for everything search looks through."""
    lineup = joined(LineupSlot.objects.filter(event=OuterRef("pk")), "artist__title")
    credits = joined(ReleaseCredit.objects.filter(release=OuterRef("pk")), "artist__title")
    show_doc = vector((F("title"), "A"), (F("venue__title"), "B"), (lineup, "B"), (F("venue__city"), "C"),
                      (_genre_names("events"), "C"), (F("body"), "D"))
    release_doc = vector((F("title"), "A"), (credits, "B"), (F("label__title"), "B"),
                         (_genre_names("releases"), "C"), (F("body"), "D"))
    entry_doc = vector((F("title"), "A"), (F("body"), "D"))
    published_releases = Release.objects.published()
    return [
        ("show", Event.objects.published().select_related("venue", "series"), show_doc),
        ("artist", Artist.objects.published(), entry_doc),
        ("venue", Venue.objects.published(), vector((F("title"), "A"), (F("city"), "C"), (F("body"), "D"))),
        ("promoter", Promoter.objects.published(), entry_doc),
        ("label", Label.objects.published(), entry_doc),
        ("performance", published_releases.filter(kind=Release.Kind.PERFORMANCE), release_doc),
        ("release", published_releases.filter(kind=Release.Kind.RELEASE), release_doc),
        ("article", Article.objects.published(), vector((F("title"), "A"), (F("summary"), "B"), (F("body"), "D"))),
        ("genre", Genre.objects.all(), None),
    ]


def search(keys: str, kind: str = "") -> list[dict]:
    """Matches for ``keys``, best first: [{"kind", "label", "item", "url", "score"}]."""
    query = query_for(keys)
    if query is None:
        return []
    text = plain(keys.strip())
    soon = timezone.now() - timezone.timedelta(hours=12)  # tonight's show still counts
    found = []
    for name, queryset, document in kinds():
        if kind and name != kind:
            continue
        title = "name" if name == "genre" else "title"
        similarity = TrigramSimilarity(unaccent(F(title)), Value(text))
        if document is None:  # genres: the name only
            matches = queryset.annotate(similarity=similarity, score=F("similarity")).filter(
                Q(similarity__gte=SIMILAR) | Q(**{f"{title}__unaccent__icontains": text}))
        else:
            rank = SearchRank(document, query)
            matches = queryset.annotate(document=document, rank=rank, similarity=similarity).filter(
                Q(document=query) | Q(similarity__gte=SIMILAR))
            matches = matches.annotate(score=Greatest(F("rank"), F("similarity"), output_field=FloatField()))
        for item in matches.order_by("-score")[:PER_KIND]:
            dated = getattr(item, "starts_at", None) or getattr(item, "published_at", None)
            upcoming = name == "show" and bool(item.starts_at) and item.starts_at >= soon
            found.append({"kind": name, "label": LABELS[name], "item": item, "url": item.get_absolute_url(),
                          "score": item.score, "upcoming": upcoming, "date": dated.timestamp() if dated else 0})
    # Directory matches first; then by score. Equally good matches: a hub page
    # (the page for that name) first, then upcoming shows, then the newest.
    found.sort(key=lambda r: (r["kind"] in DIRECTORY, round(r["score"] / STEP), r["kind"] in HUBS, r["upcoming"],
                              r["date"]), reverse=True)
    seen, results = set(), []
    for row in found:  # a series' dates all lead to the series page: list it once
        if row["url"] not in seen:
            seen.add(row["url"])
            results.append(row)
    return results


def describe(row) -> str:
    """A short line under a result: a show's date and venue, a release's
    artists, a venue's city."""
    from mnvibe.core.seo import when

    item, kind = row["item"], row["kind"]
    if kind == "show":
        venue = f" at {item.venue}" if item.venue_id else ""
        return f"{'Cancelled: ' if item.cancelled else ''}{when(item)}{venue}".strip()
    if kind in ("performance", "release"):
        return ", ".join(str(a) for a in item.artists.all())
    if kind == "venue":
        return item.city
    return ""
