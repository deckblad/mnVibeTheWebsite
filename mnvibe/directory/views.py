"""Directory pages: A-Z indexes, detail pages and their full lists.

URLs follow the legacy site: /artists, /artists/b, /artist/<slug>,
/artist/<slug>/releases, /artist/<slug>/artist-shows, and so on.
"""

from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, render

from mnvibe.core.pagination import paginate
from mnvibe.events.models import Event
from mnvibe.releases.views import for_list as releases_for_list

from .models import Artist, Label, Promoter, Venue

#: Section -> (model, heading). Section is the plural URL, e.g. /artists.
SECTIONS = {
    "artists": (Artist, "Artists"),
    "labels": (Label, "Labels"),
    "promoters": (Promoter, "Promoters"),
    "venues": (Venue, "Venues"),
}
AZ_PER_PAGE = 50
LIST_PER_PAGE = 10
#: Rows shown on a detail page before its "more" link.
BLOCK = 5

#: Items with no letter or digit file under "#", shown in URLs as "~" (as the
#: old site did for /artists/~).
OTHER, OTHER_URL = "#", "~"


def letter_to_url(letter):
    return OTHER_URL if letter == OTHER else letter.lower()


def az_index(request, section, letter=None):
    model, heading = SECTIONS[section]
    entries = model.objects.published()
    glossary = [
        {"letter": row["index_letter"], "url": letter_to_url(row["index_letter"]), "count": row["n"]}
        for row in entries.values("index_letter").annotate(n=Count("pk")).order_by("index_letter")
    ]
    if letter is not None:
        index_letter = OTHER if letter == OTHER_URL else letter.upper()
        if len(index_letter) != 1:
            raise Http404
        entries = entries.filter(index_letter=index_letter)
    page = paginate(request, entries.order_by("sort_name", "pk"), AZ_PER_PAGE)
    return render(request, "directory/az_index.html", {
        "section": section, "heading": heading, "glossary": glossary,
        "letter": letter and (OTHER if letter == OTHER_URL else letter.upper()), "page": page,
    })


# --- What each kind of entry lists -------------------------------------
def shows_for(entry):
    events = Event.objects.newest_first()
    if isinstance(entry, Venue):
        events = events.filter(venue=entry)
    elif isinstance(entry, Artist):
        events = events.filter(Q(lineup__artist=entry) | Q(presenters__artist=entry)).distinct()
    elif isinstance(entry, Promoter):
        events = events.filter(presenters__promoter=entry).distinct()
    elif isinstance(entry, Label):
        events = events.filter(presenters__label=entry).distinct()
    return events.for_list()


def releases_for(entry):
    from mnvibe.releases.models import Release

    releases = Release.objects.published()
    if isinstance(entry, Artist):
        releases = releases.filter(credits__artist=entry)
    elif isinstance(entry, Label):
        releases = releases.filter(label=entry)
    else:
        return releases.none()
    return releases_for_list(releases)


def _entry(model, slug):
    return get_object_or_404(model.objects.published().prefetch_related("links"), slug=slug)


def _detail(request, model, slug, template):
    entry = _entry(model, slug)
    shows = shows_for(entry)
    releases = releases_for(entry)
    return render(request, template, {
        "entry": entry,
        "shows": shows[:BLOCK], "more_shows": shows.count() > BLOCK,
        "releases": releases[:BLOCK], "more_releases": releases.count() > BLOCK,
    })


def artist_detail(request, slug):
    return _detail(request, Artist, slug, "directory/artist_detail.html")


def venue_detail(request, slug):
    return _detail(request, Venue, slug, "directory/venue_detail.html")


def promoter_detail(request, slug):
    return _detail(request, Promoter, slug, "directory/promoter_detail.html")


def label_detail(request, slug):
    return _detail(request, Label, slug, "directory/label_detail.html")


def entry_shows(request, model, slug):
    entry = _entry(model, slug)
    page = paginate(request, shows_for(entry), LIST_PER_PAGE)
    return render(request, "directory/entry_shows.html", {"entry": entry, "page": page})


def entry_releases(request, model, slug):
    entry = _entry(model, slug)
    page = paginate(request, releases_for(entry), LIST_PER_PAGE)
    return render(request, "directory/entry_releases.html", {"entry": entry, "page": page})
