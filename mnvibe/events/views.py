"""Public show pages: /show/<slug>, and /shows, with its calendar."""

from django.db.models import Exists, Max, Min, OuterRef, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from mnvibe.core import formatting
from mnvibe.core.models import Genre, Status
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
    """Every show in the calendar's grid around the chosen day (today, unless the address has one), in one row under
    the calendar, with the genre filter."""
    dated = events = Event.objects.dated()
    selected = request.GET.getlist("genre")
    if selected:
        events = events.filter(Exists(Genre.objects.filter(events=OuterRef("pk"), slug__in=selected)))
    cal = ShowCalendar(request, events)
    listed = shows_from(events, cal.first_day, cal.until).for_list()
    # The genres of the shows listed, whichever are ticked.
    choices = Genre.objects.filter(
        Q(events__in=shows_from(dated, cal.first_day, cal.until).order_by().values("pk")) | Q(slug__in=selected)).distinct()
    # Each day's genres, of all its shows (the genres ticked or not), for show-row.js to offer only those of the days in
    # view as the row scrolls (and of the months it brings in): by the day a show starts, as the row lists it.
    days, names = {}, {}
    for event in shows_from(dated, cal.first_day, cal.until).prefetch_related("genres"):
        day = timezone.localtime(event.starts_at).date().isoformat()
        for genre in event.genres.all():
            days.setdefault(day, set()).add(genre.slug)
            names[genre.slug] = genre.name
    genre_days = {"days": {day: sorted(slugs) for day, slugs in days.items()}, "names": names}
    # The first and last shows (of the genres ticked): show-row.js puts blank cards only for months between them.
    span = events.aggregate(first=Min("starts_at"), last=Max("starts_at"))
    shows_span = [timezone.localtime(at).date() if at else None for at in (span["first"], span["last"])]
    label = f"Shows from {formatting.short_date(cal.first_day)} to {formatting.short_date(cal.last_day)}"
    return render(request, "events/shows.html", {
        "label": label, "cal": cal, "shows": listed, "title": label if cal.chosen else "Shows",
        "genre_choices": choices, "genres_selected": selected, "filtering": bool(selected),
        "filter_title": "Genres", "genre_days": genre_days, "shows_span": shows_span,
        # The row's ends, links to the months before and after while there are shows there (without scripts, the way on;
        # with them, show-row.js brings the shows in instead).
        "row_earlier": cal.arrows.get("previous") if shows_span[0] and shows_span[0] < cal.first_day else None,
        "row_later": cal.arrows.get("following") if shows_span[1] and shows_span[1] > cal.last_day else None,
        "genres_chosen": [g for g in choices if g.slug in selected],  # named on the Genres bar, linked to their pages
        # What the calendar's Go button keeps of the filter.
        "filter_chosen": [("genre", g) for g in selected],
        # Filtering and Clear keep the day, and the calendar as it is.
        "filter_keeps": [(name, request.GET[name]) for name in OWN_PARAMS if name in request.GET],
    })
