"""Public show pages: /show/<slug>, and /shows with its tabs (Upcoming,
Just Announced, Past, All)."""

from datetime import date

from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from mnvibe.core.models import Genre, Status, site_settings
from mnvibe.core.pagination import other_params, paginate
from mnvibe.core.permissions import can_edit

from . import calendar
from .models import Event, EventSeries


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


#: The tabs on /shows: key -> (label, page title, URL name). /shows itself is Upcoming.
TABS = {
    "upcoming": ("Upcoming", "Upcoming Shows", "shows"),
    "just_announced": ("Just Announced", "Just Announced", "shows-just-announced"),
    "past": ("Past", "Past Shows", "shows-past"),
    "all": ("All", "All Shows", "shows-all"),
}


def _tab(request, tab, title=None):
    """One tab of /shows: its full list, a page at a time, with the Filter
    panel (dates and genres). All but Just Announced are grouped by day; All runs latest first."""
    if tab == "upcoming":
        events = Event.objects.upcoming()
    elif tab == "just_announced":
        events = Event.objects.just_announced()
    elif tab == "all":
        events = Event.objects.newest_first()
    else:
        events = Event.objects.past()
    events, filters = show_filter(request, events)
    per_page = site_settings().just_announced_per_page if tab == "just_announced" else site_settings().per_page
    page = paginate(request, events.for_list(), per_page)
    return render(request, "events/shows.html", {
        "tab": tab, "tabs": TABS, "label": TABS[tab][0], "title": title or TABS[tab][1],
        "page": page, "by_day": tab != "just_announced", "hint": _wrong_tab(request, tab, filters), **filters,
    })


def _wrong_tab(request, tab, filters):
    """A pointer to the other tab when the chosen dates fall on its side of
    today: earlier dates on Upcoming, later dates on Past. The link keeps the
    filter."""
    today = timezone.localdate()
    chosen = [d for d in (filters["date_from"], filters["date_to"]) if d]
    params = other_params(request)
    query = f"?{params.urlencode()}" if params else ""
    if tab == "upcoming" and any(d < today for d in chosen):
        return {"text": "Upcoming lists shows from today on. For earlier dates, see", "link": "Past shows",
                "url": reverse("shows-past") + query}
    if tab == "past" and any(d > today for d in chosen):
        return {"text": "Past lists shows up to today. For later dates, see", "link": "Upcoming shows",
                "url": reverse("shows") + query}
    return None


def shows(request):
    return _tab(request, "upcoming", title="Shows")


def shows_upcoming(request):
    """The old site's address for the upcoming list; the same as /shows."""
    return _tab(request, "upcoming")


def shows_just_announced(request):
    return _tab(request, "just_announced")


def shows_past(request):
    return _tab(request, "past")


def shows_all(request):
    return _tab(request, "all")
