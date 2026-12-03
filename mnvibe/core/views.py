"""Home page, genre pages and search."""

from django.db.models import Q
from django.http import HttpResponsePermanentRedirect
from django.shortcuts import get_object_or_404, render

from mnvibe.articles.models import Article
from mnvibe.directory.models import Artist, Label, Promoter, Venue
from mnvibe.events.models import Event
from mnvibe.releases.models import Release
from mnvibe.releases.views import for_list as releases_for_list

from .models import Genre
from .pagination import paginate

PER_PAGE = 10


def home(request):
    """Same blocks, same order as the old home page."""
    articles = Article.objects.published().select_related("byline")
    return render(request, "core/home.html", {
        "article": articles.order_by("-featured", "-published_at").first(),
        "shows": Event.objects.upcoming().for_list()[:3],
        "recordings": releases_for_list(Release.objects.published().filter(kind=Release.Kind.PERFORMANCE))[:5],
        "releases": releases_for_list(Release.objects.published().filter(kind=Release.Kind.RELEASE))[:4],
    })


def genre_detail(request, slug):
    genre = get_object_or_404(Genre, slug=slug)
    page = paginate(request, Event.objects.newest_first().filter(genres=genre).for_list(), PER_PAGE)
    has_recordings = Release.objects.published().filter(genres=genre).exists()
    return render(request, "core/genre_detail.html", {"genre": genre, "page": page, "has_recordings": has_recordings})


#: What search looks through, in the order results are shown.
SEARCH_SECTIONS = [
    ("Shows", lambda: Event.objects.published().order_by("-starts_at")),
    ("Artists", lambda: Artist.objects.published()),
    ("Recordings", lambda: Release.objects.published()),
    ("Venues", lambda: Venue.objects.published()),
    ("Promoters", lambda: Promoter.objects.published()),
    ("Labels", lambda: Label.objects.published()),
    ("Stuff", lambda: Article.objects.published()),
]
SEARCH_LIMIT = 20


def search(request):
    """Simple title search for now. Full-text search comes later."""
    keys = request.GET.get("keys", "").strip()
    results = []
    if keys:
        for heading, queryset in SEARCH_SECTIONS:
            matches = queryset().filter(Q(title__icontains=keys))[:SEARCH_LIMIT]
            if matches:
                results.append((heading, matches))
    return render(request, "core/search.html", {"keys": keys, "results": results})


def legacy_search(request):
    """/search/node?keys=... was Drupal's search page."""
    query = request.GET.urlencode()
    return HttpResponsePermanentRedirect(f"/search?{query}" if query else "/search")
