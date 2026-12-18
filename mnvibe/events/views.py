"""Public show pages: /show/<slug>, and /shows, with its calendar."""

from django.db.models import Exists, OuterRef, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from mnvibe.core import formatting
from mnvibe.core.models import Genre, Status, site_settings
from mnvibe.core.pagination import paginate
from mnvibe.core.permissions import can_edit

from . import calendar
from .models import Event, EventSeries
from .weeks import OWN_PARAMS, ShowCalendar, shows_from


def show_detail(request, slug):
    """A show's page, or a series page (shows and series share /show/)."""
    visible = Event.objects.visible_to(request.user)
    event = visible.select_related("venue", "series").prefetch_related("genres", "links", "lineup__artist").filter(
        slug=slug).first()
    if event is None:
        return series_detail(request, get_object_or_404(EventSeries, slug=slug), visible)
    if event.follows_series:
        return redirect(event.series.get_absolute_url())
    return render(request, "events/show_detail.html", {
        "event": event, "presenters": _presenters(event), "calendar": calendar.links(event)})


def show_calendar(request, slug):
    """A show as an .ics file, for Apple Calendar, Outlook and the rest."""
    event = get_object_or_404(Event.objects.visible_to(request.user).select_related("venue"), slug=slug)
    if not calendar.can_add(event):
        raise Http404
    response = HttpResponse(calendar.ics(event), content_type="text/calendar; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{event.slug}.ics"'
    return response


def _presenters(event):
    return event.presenters.select_related("promoter", "artist", "label")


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
    upcoming = [d for d in dates if d.ends_at and d.ends_at >= now]
    next_date = next((d for d in upcoming if calendar.can_add(d)), None)
    return render(request, "events/show_detail.html", {
        "event": event,
        "presenters": _presenters(event),
        "series": series,
        "calendar": calendar.links(next_date) if next_date else None,  # the next date that isn't cancelled
        "next_date": next_date or event,
        "can_edit_dates": can_edit(request.user, event),
        "upcoming_dates": upcoming,
        "past_dates": [d for d in reversed(dates) if not d.ends_at or d.ends_at < now],
    })


def shows(request):
    """Every show on the chosen day (today, unless the address has one) or later, a page at a time, under the
    calendar, with the genre filter. In a month before this one, only that month's."""
    dated = events = Event.objects.dated()
    selected = request.GET.getlist("genre")
    if selected:
        events = events.filter(Exists(Genre.objects.filter(events=OuterRef("pk"), slug__in=selected)))
    cal = ShowCalendar(request, events)
    page = paginate(request, shows_from(events, cal.day, cal.until).for_list(), site_settings().per_page)
    # The genres of the shows listed, whichever are ticked.
    choices = Genre.objects.filter(
        Q(events__in=shows_from(dated, cal.day, cal.until).order_by().values("pk")) | Q(slug__in=selected)).distinct()
    label = f"Shows from {formatting.short_date(cal.day)}"
    if cal.until:
        label += f" to {formatting.short_date(cal.last_day)}"
    return render(request, "events/shows.html", {
        "label": label, "cal": cal, "page": page, "title": label if cal.chosen else "Shows",
        "genre_choices": choices, "genres_selected": selected, "filtering": bool(selected),
        "filter_title": "Genres",
        # What the calendar's Go button keeps of the filter.
        "filter_chosen": [("genre", g) for g in selected],
        # Filtering and Clear keep the day, and the calendar as it is.
        "filter_keeps": [(name, request.GET[name]) for name in OWN_PARAMS if name in request.GET],
    })
