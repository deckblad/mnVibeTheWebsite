"""Public show pages: /show/<slug>, and /shows with its tabs (All, with the calendar, and Just Announced)."""

from datetime import date

from django.db.models import Exists, OuterRef, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from mnvibe.core.models import Genre, Status, site_settings
from mnvibe.core.pagination import other_params, paginate
from mnvibe.core.permissions import can_edit

from . import calendar
from .models import Event, EventSeries
from .weeks import ShowCalendar


def _day(text):
    try:
        return date.fromisoformat(text)
    except (TypeError, ValueError):
        return None


def show_filter(request, events):
    """The Filter panel: ?from= and ?to= (dates a show starts on, either may
    be left out) and the ?genre=<slug> boxes. Returns the narrowed shows and
    the panel's context; the genres offered are those of the shows in range."""
    start, end = _day(request.GET.get("from")), _day(request.GET.get("to"))
    if start:
        events = events.filter(starts_at__date__gte=start)
    if end:
        events = events.filter(starts_at__date__lte=end)
    choices = Genre.objects.filter(events__in=events.values("pk")).distinct()
    selected = request.GET.getlist("genre")
    if selected:
        events = events.filter(genres__slug__in=selected).distinct()
    return events, {"genre_choices": choices, "genres_selected": selected, "date_filter": True,
                    "date_from": start, "date_to": end, "filtering": bool(start or end or selected)}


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


#: The tabs on /shows: key -> (label, URL name). /shows itself is All, with the calendar.
TABS = {"all": ("All", "shows"), "just_announced": ("Just Announced", "shows-just-announced")}


def shows(request):
    """Every show, past and to come, a week at a time under the calendar, with the Filter panel (genres)."""
    events = Event.objects.dated()
    selected = request.GET.getlist("genre")
    if selected:
        events = events.filter(Exists(Genre.objects.filter(events=OuterRef("pk"), slug__in=selected)))
    cal = ShowCalendar(request, events)
    # The genres of what's coming and what's on the calendar, so there's always something to choose.
    on_calendar = {show.pk for row in cal.rows for day in row["days"] for show in day["shows"]}
    choices = Genre.objects.filter(Q(events__in=Event.objects.upcoming().values("pk")) | Q(events__in=on_calendar)
                                   | Q(slug__in=selected)).distinct()
    return render(request, "events/shows.html", {
        "tab": "all", "tabs": TABS, "label": cal.week_title, "cal": cal,
        "title": f"Shows: {cal.title}" if cal.chosen else "Shows",
        "genre_choices": choices, "genres_selected": selected, "filtering": bool(selected),
        # Filtering and Clear stay on the week or month that was opened.
        "filter_keeps": [(name, request.GET[name]) for name in ("month", "week") if cal.chosen and name in request.GET],
    })


def shows_just_announced(request):
    """Shows that haven't ended, latest announced first, a page at a time, with the Filter panel (dates and genres)."""
    events, filters = show_filter(request, Event.objects.upcoming())
    page = paginate(request, events.just_announced().for_list(), site_settings().just_announced_per_page)
    return render(request, "events/shows.html", {
        "tab": "just_announced", "tabs": TABS, "label": "Just Announced", "title": "Just Announced",
        "page": page, "hint": _earlier_dates(request, filters), **filters,
    })


def _earlier_dates(request, filters):
    """A pointer to All when the dates chosen on Just Announced are over, at their week and with the genres kept."""
    earlier = min((d for d in (filters["date_from"], filters["date_to"]) if d), default=None)
    if earlier is None or earlier >= timezone.localdate():
        return None
    params = other_params(request)
    params.pop("from", None)
    params.pop("to", None)
    params["week"] = earlier.isoformat()
    return {"text": "Just Announced lists shows from today on. For earlier dates, see", "link": "All shows",
            "url": f"{reverse('shows')}?{params.urlencode()}"}
