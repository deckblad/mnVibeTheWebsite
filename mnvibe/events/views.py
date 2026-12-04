"""Public show pages: /show/<slug>, /shows and its full lists."""

from django.shortcuts import get_object_or_404, render

from mnvibe.core.models import Genre
from mnvibe.core.pagination import paginate

from .models import Event

PER_PAGE = 10
#: Rows in each block on /shows (each links to its full list).
BLOCK = 5


def genre_filter(request, events):
    """Narrow ``events`` to the ?genre=<slug> checkboxes, and list the
    genres that can be chosen."""
    choices = Genre.objects.filter(events__in=events.values("pk")).distinct()
    selected = request.GET.getlist("genre")
    if selected:
        events = events.filter(genres__slug__in=selected).distinct()
    return events, {"genre_choices": choices, "genres_selected": selected}


def show_detail(request, slug):
    event = get_object_or_404(
        Event.objects.visible_to(request.user).select_related("venue").prefetch_related("genres", "links", "lineup__artist"),
        slug=slug,
    )
    presenters = event.presenters.select_related("promoter", "artist", "label")
    return render(request, "events/show_detail.html", {"event": event, "presenters": presenters})


def shows(request):
    upcoming, filters = genre_filter(request, Event.objects.upcoming())
    return render(request, "events/shows.html", {
        "upcoming": upcoming.for_list()[:BLOCK],
        "just_announced": Event.objects.just_announced().for_list()[:BLOCK],
        "past": Event.objects.past().for_list()[:BLOCK],
        **filters,
    })


def shows_upcoming(request):
    upcoming, filters = genre_filter(request, Event.objects.upcoming())
    page = paginate(request, upcoming.for_list(), PER_PAGE)
    return render(request, "events/show_list.html", {"heading": "Upcoming Shows", "page": page, **filters})


def shows_just_announced(request):
    page = paginate(request, Event.objects.just_announced().for_list(), PER_PAGE)
    return render(request, "events/show_list.html", {"heading": "Just Announced", "page": page})


def shows_past(request):
    page = paginate(request, Event.objects.past().for_list(), PER_PAGE)
    return render(request, "events/show_list.html", {"heading": "Past Shows", "page": page})
