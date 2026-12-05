"""Home page, genre pages and search."""

from django.http import HttpResponsePermanentRedirect
from django.shortcuts import get_object_or_404, render

from mnvibe.events.models import Event
from mnvibe.releases.models import Release
from mnvibe.releases.views import for_list as releases_for_list

from . import search as site_search
from .models import Genre
from .pagination import paginate

PER_PAGE = 10


def home(request):
    """The old home page's blocks, in order, minus the featured article."""
    return render(request, "core/home.html", {
        "shows": Event.objects.upcoming().for_list()[:3],
        "recordings": releases_for_list(Release.objects.published().filter(kind=Release.Kind.PERFORMANCE))[:5],
        "releases": releases_for_list(Release.objects.published().filter(kind=Release.Kind.RELEASE))[:4],
    })


def genre_detail(request, slug):
    genre = get_object_or_404(Genre, slug=slug)
    page = paginate(request, Event.objects.newest_first().filter(genres=genre).for_list(), PER_PAGE)
    has_recordings = Release.objects.published().filter(genres=genre).exists()
    return render(request, "core/genre_detail.html", {"genre": genre, "page": page, "has_recordings": has_recordings})


#: Search results per page.
SEARCH_PER_PAGE = 25


def search(request):
    """One list, best match first, with a Type filter. See mnvibe.core.search."""
    keys = request.GET.get("keys", "").strip()
    kind = request.GET.get("type", "")
    if kind not in site_search.TYPES:
        kind = ""
    page = paginate(request, site_search.search(keys, kind) if keys else [], SEARCH_PER_PAGE)
    for row in page:
        row["detail"] = site_search.describe(row)
    return render(request, "core/search.html", {
        "keys": keys, "kind": kind, "types": site_search.TYPES, "page": page,
    })


def legacy_search(request):
    """/search/node?keys=... was Drupal's search page."""
    query = request.GET.urlencode()
    return HttpResponsePermanentRedirect(f"/search?{query}" if query else "/search")
