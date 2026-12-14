"""Directory pages: A-Z indexes, detail pages and their full lists.

URLs follow the legacy site: /artists, /artists/b, /artist/<slug>,
/artist/<slug>/releases, /artist/<slug>/artist-shows, and so on.
"""

from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from mnvibe.core.models import site_settings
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
#: Rows shown on a detail page before its "more" link.
BLOCK = 5

#: Items starting with a digit, or with no letter at all, file under "#"
#: (URL: /artists/%23). The old site's "~" page and its per-digit pages
#: (/venues/1) redirect there.
OTHER, LEGACY_OTHER = "#", "~"


def az_index(request, section, letter=None):
    if letter == LEGACY_OTHER or (letter and letter.isdigit()):
        return redirect(f"{section}-letter", OTHER, permanent=True)
    model, heading = SECTIONS[section]
    entries = model.objects.published()
    glossary = [
        {"letter": row["index_letter"], "url": reverse(f"{section}-letter", args=[row["index_letter"].lower()]),
         "count": row["n"], "current": letter is not None and row["index_letter"] == letter.upper()}
        for row in entries.values("index_letter").annotate(n=Count("pk")).order_by("index_letter")
    ]
    # "All" (every entry, the unlettered page) comes first, before "#".
    glossary.insert(0, {"letter": "All", "url": reverse(section), "current": letter is None})
    if letter is not None:
        index_letter = letter.upper()
        if len(index_letter) != 1:
            raise Http404
        entries = entries.filter(index_letter=index_letter)
    page = paginate(request, entries.order_by("sort_name", "pk"), site_settings().az_per_page)
    return render(request, "directory/az_index.html", {
        "section": section, "heading": heading, "glossary": glossary,
        "letter": letter and letter.upper(), "page": page,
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


def releases_for(entry, kind=None):
    """An artist's or label's media, newest first; with kind, only performances or only releases."""
    from mnvibe.releases.models import Release

    releases = Release.objects.published()
    if kind:
        releases = releases.filter(kind=kind)
    if isinstance(entry, Artist):
        releases = releases.filter(credits__artist=entry)
    elif isinstance(entry, Label):
        releases = releases.filter(label=entry)
    else:
        return releases.none()
    return releases_for_list(releases)


def _entry(request, model, slug):
    return get_object_or_404(model.objects.visible_to(request.user).prefetch_related("links"), slug=slug)


def _detail(request, model, slug, template):
    """An entry page: its next upcoming shows and its most recent past ones, then its newest performances and
    releases. "More" opens all of each."""
    from mnvibe.releases.models import Release

    entry = _entry(request, model, slug)
    shows = shows_for(entry)
    now = timezone.now()
    # The next ones, then listed latest first like the past ones.
    upcoming = list(shows.filter(finishes_at__gte=now).order_by("starts_at", "pk")[:BLOCK])[::-1]
    shown = len(upcoming)
    context = {"entry": entry, "shows": upcoming}
    context["past_shows"] = list(shows.filter(finishes_at__lt=now).order_by("-starts_at", "-pk")[:BLOCK])
    shown += len(context["past_shows"])
    performances = releases_for(entry, Release.Kind.PERFORMANCE)
    releases = releases_for(entry, Release.Kind.RELEASE)
    context.update({
        "more_shows": shows.count() > shown,
        "performances": performances[:BLOCK], "more_performances": performances.count() > BLOCK,
        "releases": releases[:BLOCK], "more_releases": releases.count() > BLOCK,
    })
    return render(request, template, context)


def artist_detail(request, slug):
    return _detail(request, Artist, slug, "directory/artist_detail.html")


def venue_detail(request, slug):
    return _detail(request, Venue, slug, "directory/venue_detail.html")


def promoter_detail(request, slug):
    return _detail(request, Promoter, slug, "directory/promoter_detail.html")


def label_detail(request, slug):
    return _detail(request, Label, slug, "directory/label_detail.html")


def entry_shows(request, model, slug):
    entry = _entry(request, model, slug)
    page = paginate(request, shows_for(entry), site_settings().per_page)
    upcoming, past = _split_at_now(page)
    return render(request, "directory/entry_shows.html", {"entry": entry, "page": page, "upcoming": upcoming, "past": past})


def _split_at_now(events):
    """A newest-first page of shows as the ones that haven't finished yet and the ones that have, so the
    "now" line can go between them when the page has both."""
    now = timezone.now()
    upcoming, past = [], []
    for event in events:
        (upcoming if event.finishes_at and event.finishes_at >= now else past).append(event)
    return upcoming, past


def entry_releases(request, model, slug, kind):
    """All of an artist's or label's performances, or all its releases."""
    from mnvibe.releases.models import Release

    entry = _entry(request, model, slug)
    page = paginate(request, releases_for(entry, kind), site_settings().per_page)
    what = "performances" if kind == Release.Kind.PERFORMANCE else "releases"
    return render(request, "directory/entry_releases.html", {"entry": entry, "page": page, "what": what})
