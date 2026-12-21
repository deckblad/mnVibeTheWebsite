"""Home page, genre pages and search."""

from django.conf import settings
from django.http import HttpResponsePermanentRedirect, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme

from mnvibe.accounts import following
from mnvibe.articles.models import Article
from mnvibe.events.models import Event
from mnvibe.releases.models import Release
from mnvibe.releases.views import for_list as releases_for_list

from . import search as site_search
from .models import Genre, site_settings
from .pagination import paginate

#: How many items the home page's My Feed has; /feed has them all.
HOME_FEED = 25


def home(request):
    """The featured article (if any), then My Feed for signed-in members, then the shows announced last and the newest performances
    and releases. How many of each: Site settings."""
    counts = site_settings()
    featured = Article.objects.published().filter(featured=True).first()
    mine = {}
    if request.user.is_authenticated:  # My Feed, without the featured article shown above it
        mine = {"feed": following.feed(request.user, leave_out=featured)[:HOME_FEED],
                "feed_url": reverse("feed-member", args=[request.user.feed_key()])}
    return render(request, "core/home.html", {
        **mine,
        "featured": featured,
        "shows": Event.objects.just_announced().for_list()[:counts.home_shows],
        "performances": releases_for_list(Release.objects.published().filter(kind=Release.Kind.PERFORMANCE))[:counts.home_performances],
        "releases": releases_for_list(Release.objects.published().filter(kind=Release.Kind.RELEASE))[:counts.home_releases],
    })


#: The genre page's tabs: key -> (label, URL name).
GENRE_TABS = {"shows": ("Shows", "genre"), "performances": ("Performances", "genre-performances"),
              "releases": ("Releases", "genre-releases")}


def genre_detail(request, slug, tab="shows"):
    """A genre's shows (newest date first), performances and releases, one tab each."""
    genre = get_object_or_404(Genre, slug=slug)
    if tab == "shows":
        items = Event.objects.newest_first().filter(genres=genre).for_list()
    else:
        kind = Release.Kind.PERFORMANCE if tab == "performances" else Release.Kind.RELEASE
        items = releases_for_list(Release.objects.published().filter(kind=kind, genres=genre))
    return render(request, "core/genre_detail.html", {
        "genre": genre, "tab": tab, "tabs": GENRE_TABS, "label": GENRE_TABS[tab][0],
        "page": paginate(request, items, site_settings().per_page),
    })




def search(request):
    """One list, best match first, with a Type filter. See mnvibe.core.search."""
    keys = request.GET.get("keys", "").strip()
    kind = request.GET.get("type", "")
    if kind not in site_search.TYPES:
        kind = ""
    page = paginate(request, site_search.search(keys, kind) if keys else [], site_settings().search_per_page)
    for row in page:
        detail = site_search.describe(row)
        row["about"] = f"{row['label']} · {detail}" if detail else row["label"]
        row["image"], row["alt"] = site_search.picture(row)
    return render(request, "core/search.html", {
        "keys": keys, "kind": kind, "types": site_search.TYPES, "page": page,
    })


def search_suggest(request):
    """Suggestions while typing in the header search box (menu.js): JSON, best first."""
    rows = site_search.suggest(request.GET.get("keys", "")[:100])
    return JsonResponse({"results": [
        {"title": str(row["item"]), "label": row["label"], "detail": site_search.describe(row), "url": row["url"]}
        for row in rows
    ]})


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
