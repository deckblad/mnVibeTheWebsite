"""Home page, genre pages and search."""

from django.http import HttpResponsePermanentRedirect
from django.shortcuts import get_object_or_404, render

from mnvibe.articles.models import Article
from mnvibe.events.models import Event
from mnvibe.releases.models import Release
from mnvibe.releases.views import for_list as releases_for_list

from . import search as site_search
from .models import Genre, site_settings
from .pagination import paginate


def home(request):
    """The featured article (if any), then upcoming shows and the newest performances,
    releases and articles. How many of each: Site settings."""
    counts = site_settings()
    return render(request, "core/home.html", {
        "featured": Article.objects.published().filter(featured=True).first(),
        "shows": Event.objects.upcoming().for_list()[:counts.home_shows],
        "performances": releases_for_list(Release.objects.published().filter(kind=Release.Kind.PERFORMANCE))[:counts.home_performances],
        "releases": releases_for_list(Release.objects.published().filter(kind=Release.Kind.RELEASE))[:counts.home_releases],
        "articles": Article.objects.published().select_related("byline").order_by("-published_at", "-pk")[:counts.home_articles],
    })


def genre_detail(request, slug):
    genre = get_object_or_404(Genre, slug=slug)
    page = paginate(request, Event.objects.newest_first().filter(genres=genre).for_list(), site_settings().per_page)
    has_recordings = Release.objects.published().filter(genres=genre).exists()
    return render(request, "core/genre_detail.html", {"genre": genre, "page": page, "has_recordings": has_recordings})




def search(request):
    """One list, best match first, with a Type filter. See mnvibe.core.search."""
    keys = request.GET.get("keys", "").strip()
    kind = request.GET.get("type", "")
    if kind not in site_search.TYPES:
        kind = ""
    page = paginate(request, site_search.search(keys, kind) if keys else [], site_settings().search_per_page)
    for row in page:
        row["detail"] = site_search.describe(row)
    return render(request, "core/search.html", {
        "keys": keys, "kind": kind, "types": site_search.TYPES, "page": page,
    })


def legacy_search(request):
    """/search/node?keys=... was Drupal's search page."""
    query = request.GET.urlencode()
    return HttpResponsePermanentRedirect(f"/search?{query}" if query else "/search")
