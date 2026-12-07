"""Media (audio and video): /media/<slug>, /performances and /releases."""

from django.shortcuts import get_object_or_404, render

from mnvibe.core.models import Genre, site_settings
from mnvibe.core.pagination import paginate

from .models import Release


def for_list(queryset):
    return queryset.prefetch_related("credits__artist", "genres").order_by("-published_at", "-pk")


def release_detail(request, slug):
    release = get_object_or_404(
        Release.objects.visible_to(request.user).select_related("label").prefetch_related("credits__artist", "genres", "links"),
        slug=slug,
    )
    return render(request, "releases/release_detail.html", {"release": release})


def _kind_list(request, kind, heading, feed):
    releases = Release.objects.published().filter(kind=kind)
    choices = Genre.objects.filter(releases__in=releases.values("pk")).distinct()
    selected = request.GET.getlist("genre")
    if selected:
        releases = releases.filter(genres__slug__in=selected).distinct()
    page = paginate(request, for_list(releases), site_settings().per_page)
    return render(request, "releases/release_list.html", {
        "heading": heading, "page": page, "genre_choices": choices, "genres_selected": selected, "feed": feed,
        "filtering": bool(selected),
    })


def performances(request):
    return _kind_list(request, Release.Kind.PERFORMANCE, "New Performances", feed="feed-performances")


def releases(request):
    return _kind_list(request, Release.Kind.RELEASE, "New Releases", feed="feed-releases")
