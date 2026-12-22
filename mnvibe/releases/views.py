"""Media (audio and video): /media/<slug>, and /media, which lists Releases and Performances in a row each."""

from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from mnvibe.core.models import Genre, site_settings
from mnvibe.core.pagination import page_link, paginate

from .models import Release


def for_list(queryset):
    return queryset.prefetch_related("credits__artist", "genres").order_by("-published_at", "-pk")


def release_detail(request, slug):
    release = get_object_or_404(
        Release.objects.visible_to(request.user).select_related("label").prefetch_related("credits__artist", "genres", "links"),
        slug=slug,
    )
    return render(request, "releases/release_detail.html", {"release": release})


#: The rows on /media, in order: (key, kind, title). Each is paged by its own parameter, ?<key>_page=N.
ROWS = [("releases", Release.Kind.RELEASE, "Releases"), ("performances", Release.Kind.PERFORMANCE, "Performances")]


def media(request):
    """Releases, then Performances: a row of cards each, newest first, a page at a time (Site settings), the row's end
    linking to its next page (card-row.js brings it in). One genre filter narrows both."""
    published = Release.objects.published()
    choices = Genre.objects.filter(releases__in=published.values("pk")).distinct()
    selected = request.GET.getlist("genre")
    per_page = site_settings().per_page
    rows = []
    for key, kind, title in ROWS:
        items = published.filter(kind=kind)
        if selected:
            items = items.filter(genres__slug__in=selected).distinct()
        param = f"{key}_page"
        page = paginate(request, for_list(items), per_page, param)
        rows.append({
            "key": key, "title": title, "page": page, "feed": reverse(f"feed-{key}"),
            "newer": page_link(request, param, page.previous_page_number()) if page.has_previous() else "",
            "older": page_link(request, param, page.next_page_number()) if page.has_next() else "",
        })
    return render(request, "releases/media_list.html", {
        "rows": rows, "genre_choices": choices, "genres_selected": selected, "filtering": bool(selected),
    })


def old_list(request, key):
    """The old site's /releases and /performances lists: now rows on /media. The genres and page come along."""
    params = request.GET.copy()
    if page := params.pop("page", None):
        params[f"{key}_page"] = page[-1]
    query = f"?{params.urlencode()}" if params else ""
    return redirect(f"/media{query}#{key}", permanent=True)
