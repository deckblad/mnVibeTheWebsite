"""Home page, genre pages and search."""

from django.conf import settings
from django.http import HttpResponsePermanentRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme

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


def csrf_failure(request, reason=""):
    """A form sent with an out-of-date token: the site's own page instead of Django's bare one.

    A login form sent twice (a password manager submits it as the person clicks) signs them in with the first copy;
    the second then fails. They're signed in already, so send them on rather than show an error.
    """
    if request.user.is_authenticated and request.path == reverse("account_login"):
        target = request.POST.get("next") or request.GET.get("next") or ""
        if not url_has_allowed_host_and_scheme(target, {request.get_host()}, require_https=request.is_secure()):
            target = settings.LOGIN_REDIRECT_URL
        return redirect(target)
    return render(request, "403_csrf.html", status=403)
