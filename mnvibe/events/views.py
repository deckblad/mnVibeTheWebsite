"""Public show pages: /show/<slug>, /shows and its full lists."""

from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from mnvibe.core.models import Genre, Status, site_settings
from mnvibe.core.pagination import paginate
from mnvibe.core.permissions import can_edit

from .models import Event, EventSeries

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
    """A show's page, or a series page (shows and series share /show/)."""
    visible = Event.objects.visible_to(request.user)
    event = visible.select_related("venue", "series").prefetch_related("genres", "links", "lineup__artist").filter(
        slug=slug).first()
    if event is None:
        return series_detail(request, get_object_or_404(EventSeries, slug=slug), visible)
    if event.follows_series:
        return redirect(event.series.get_absolute_url())
    presenters = event.presenters.select_related("promoter", "artist", "label")
    return render(request, "events/show_detail.html", {"event": event, "presenters": presenters})


def series_detail(request, series, visible):
    """A repeating show: its shared details (from its next date, or its
    latest) and every date. Dates changed on their own link to their own
    pages; the others are this page."""
    dates = visible.filter(series=series).exclude(status=Status.ARCHIVED).order_by("starts_at")
    following = dates.filter(detached_from_series=False)
    now = timezone.now()
    event = (following.filter(ends_at__gte=now).first() or following.last()
             or dates.filter(ends_at__gte=now).first() or dates.last())
    if event is None:
        raise Http404
    return render(request, "events/show_detail.html", {
        "event": event,
        "presenters": event.presenters.select_related("promoter", "artist", "label"),
        "series": series,
        "can_edit_dates": can_edit(request.user, event),
        "upcoming_dates": [d for d in dates if d.ends_at and d.ends_at >= now],
        "past_dates": [d for d in reversed(dates) if not d.ends_at or d.ends_at < now],
    })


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
    page = paginate(request, upcoming.for_list(), site_settings().per_page)
    return render(request, "events/show_list.html", {"heading": "Upcoming Shows", "page": page, **filters})


def shows_just_announced(request):
    page = paginate(request, Event.objects.just_announced().for_list(), site_settings().per_page)
    return render(request, "events/show_list.html", {"heading": "Just Announced", "page": page})


def shows_past(request):
    page = paginate(request, Event.objects.past().for_list(), site_settings().per_page)
    return render(request, "events/show_list.html", {"heading": "Past Shows", "page": page})
