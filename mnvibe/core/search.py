"""Site search (/search?keys=...&type=...): one list, best match first.

Uses PostgreSQL's own text search, so there's no extra service to run:

* **What's searched:** titles, text, and connected names. A show is found
  by its venue, lineup or genres; a release by its artists, label or
  genres; a venue by its city.
* **How it matches:** word forms ("remixes" finds "remix"), the start of
  words ("techn" finds "techno"), and close spellings of titles ("dacadance"
  finds "Decadance"). Accents and case don't matter.
* **Ranking:** artists, venues, promoters, labels and genres whose name
  matches come first, best match first; then shows, performances and
  releases whose title or a connected name matches, together, newest first
  (a show by its date, media by when it was published); then everything
  else, best match first, including anything found only through its text
  (a bio naming acts it played with, say) or a close spelling of its name. Best match: title matches first, then connected names,
  then text; among equally good matches, genres, then the newest. A
  series' dates appear once, as the series page.

Only published items are found.

Suggestions under the header search box (:func:`suggest`) are quicker and
narrower: names and titles only, matched at the start of their words, in
the same groups as the results. A show is also suggested when an artist in
its lineup matches.
"""

import re
import unicodedata

from django.contrib.postgres.expressions import ArraySubquery
from django.contrib.postgres.search import SearchQuery, SearchRank, SearchVector, TrigramSimilarity
from django.db.models import F, FloatField, Func, OuterRef, Q, TextField, Value
from django.db.models.functions import Coalesce, Greatest, Length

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
#: Kinds listed first when their name matches: directory pages and genres.
TOP = DIRECTORY | {"genre"}
#: Kinds listed together after those, newest first: shows by their date, media by when they were published.
DATED = {"show", "performance", "release"}
#: Most suggestions under the header search box.
SUGGESTIONS = 8
#: How close a misspelt title must be to count (0-1).
SIMILAR = 0.3
#: Most matches taken from each kind before they're ranked together.
PER_KIND = 200
#: Scores are compared in steps of this size; within a step, directory
#: pages come first, then the newest.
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


def _group(row) -> int:
    """Directory and genre pages whose name matches first, then shows and media matched by name (their title or a
    connected name, not just their text), then everything else."""
    if not row["named"]:
        return 2
    return 0 if row["kind"] in TOP else 1 if row["kind"] in DATED else 2


def _starts_words(words: list[str], text: str) -> bool:
    """Every one of ``words`` starts a word of ``text`` (already plain)."""
    names = re.findall(r"\w+", text)
    return all(any(name.startswith(word) for name in names) for word in words)


def _word_starts(field: str, words: list[str]) -> Q:
    """Database version of _starts_words, accents and case ignored."""
    q = Q()
    for word in words:
        q &= Q(**{f"{field}__unaccent__iregex": rf"(^|\W){re.escape(word)}"})
    return q


def _ranked(row):
    """Shows and media newest first; the others by score, and among equally good matches a hub page (the page for
    that name) first, then the newest."""
    group = _group(row)
    if group == 1:
        return (1, -row["date"])
    return (group, -round(row["score"] / STEP), row["kind"] not in HUBS, -row["date"])


def search(keys: str, kind: str = "") -> list[dict]:
    """Matches for ``keys``, best first: [{"kind", "label", "item", "url", "score"}]."""
    query = query_for(keys)
    if query is None:
        return []
    words = re.findall(r"\w+", plain(keys))
    text = plain(keys.strip())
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
            # The same, with the text (weight D) left out: above 0 when a title or connected name matches.
            by_name = SearchRank(document, query, weights=[0.0, 0.4, 0.4, 1.0])
            matches = queryset.annotate(document=document, rank=rank, by_name=by_name, similarity=similarity).filter(
                Q(document=query) | Q(similarity__gte=SIMILAR))
            matches = matches.annotate(score=Greatest(F("rank"), F("similarity"), output_field=FloatField()))
        for item in matches.order_by("-score")[:PER_KIND]:
            dated = getattr(item, "starts_at", None) or getattr(item, "published_at", None)
            # Every typed word starts a word of the name; a close spelling still finds it, but lower down.
            named = _starts_words(words, plain(getattr(item, title)))
            if name in DATED:  # a show or medium also counts when its lineup, venue, artists, label or genres match
                named = named or item.by_name > 0
            found.append({"kind": name, "label": LABELS[name], "item": item, "url": item.get_absolute_url(),
                          "score": item.score, "date": dated.timestamp() if dated else 0, "named": named})
    found.sort(key=_ranked)
    seen, results = set(), []
    for row in found:  # a series' dates all lead to the series page: list it once
        if row["url"] not in seen:
            seen.add(row["url"])
            results.append(row)
    return results


def suggest(keys: str) -> list[dict]:
    """Names and titles where every typed word starts a word, for the header search box.

    In the results' groups: artists, venues, promoters and labels; then shows, newest date first; then the rest.
    Within the other groups, names that start with what was typed first, then the shortest.
    [{"kind", "label", "item", "url"}], at most SUGGESTIONS.
    """
    words = re.findall(r"\w+", plain(keys))
    if not words:
        return []
    typed = " ".join(words)
    found = []
    for name, queryset, _ in kinds():
        title = "name" if name == "genre" else "title"
        found_by = _word_starts(title, words)
        if name == "show":  # or by an artist in the lineup
            found_by |= Q(pk__in=LineupSlot.objects.filter(_word_starts("artist__title", words)).values("event"))
        matches = queryset.filter(found_by)
        newest = {"show": "-starts_at", "performance": "-published_at", "release": "-published_at"}
        order = [newest[name]] if name in newest else [Length(title), title]
        for item in matches.order_by(*order)[:SUGGESTIONS * 2]:
            text = " ".join(re.findall(r"\w+", plain(getattr(item, title))))
            row = {"kind": name, "label": LABELS[name], "item": item, "url": item.get_absolute_url(), "named": True}
            if name in DATED:
                dated = item.starts_at if name == "show" else item.published_at
                row["sort"] = (1, -(dated.timestamp() if dated else 0))
            else:
                row["sort"] = (_group(row), not text.startswith(typed), len(text))
            found.append(row)
    found.sort(key=lambda r: r["sort"])
    seen, results = set(), []
    for row in found:
        if row["url"] not in seen:
            seen.add(row["url"])
            results.append(row)
    return results[:SUGGESTIONS]


#: Each kind's picture field (genres have none).
PICTURES = {"show": "flyer", "performance": "cover", "release": "cover"}


def picture(row):
    """A result's picture and its description: (file, alt), or (None, "")."""
    if row["kind"] == "genre":
        return None, ""
    field = PICTURES.get(row["kind"], "image")
    return getattr(row["item"], field), getattr(row["item"], f"{field}_alt")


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
