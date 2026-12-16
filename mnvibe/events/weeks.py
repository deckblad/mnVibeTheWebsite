"""The calendar on /shows. It picks a day; the list below starts there and runs on, a page at a time.

    /shows                                      from today
    /shows?year=2027&month=2&day=1              from that day (a day the month doesn't have is its 1st)
    /shows?...&calendar=month                   with the whole month open, in place of the day's week

Moving by week, month or year lands on the first day of it, so none of its shows are skipped.
"""

from calendar import monthrange
from datetime import date, datetime, time, timedelta

from django.db.models import F, Max, Min, Q
from django.utils import timezone

from .models import Event

DAY, WEEK = timedelta(days=1), timedelta(weeks=1)
#: Query parameters that say which day is chosen and how the calendar is. The others (genres) are kept by its links.
OWN_PARAMS = ("year", "month", "day", "calendar")
DROPPED = (*OWN_PARAMS, "page")


def week_start(day):
    """The Monday on or before ``day``: the weekend, when most shows are, stays together."""
    return day - timedelta(days=day.weekday())


def days_of(event):
    """The dates a show is on. One shorter than a day (10pm to 6am) is only on the date it starts."""
    start = timezone.localtime(event.starts_at)
    first = last = start.date()
    if event.ends_at and event.ends_at - event.starts_at >= DAY:
        last = timezone.localtime(event.ends_at - timedelta(seconds=1)).date()  # over at midnight: not on the next day
    return [first + timedelta(days=n) for n in range((last - first).days + 1)]


def _add_months(first, months):
    years, month = divmod(first.month - 1 + months, 12)
    return date(first.year + years, month + 1, 1)


def _number(text):
    try:
        return int(text)
    except (TypeError, ValueError):
        return None


def date_params(day):
    """The address's parameters for a day."""
    return {"year": day.year, "month": day.month, "day": day.day}


def start_of(day):
    return timezone.make_aware(datetime.combine(day, time.min))


def shows_from(events, day):
    """Shows on ``day`` or later, soonest first: those that start then, longer ones (a day or more) still on, and, from
    today, last night's while they last."""
    start = start_of(day)
    on = Q(starts_at__gte=start) | Q(finishes_at__gt=start, finishes_at__gte=F("starts_at") + DAY)
    if day == timezone.localdate():
        on |= Q(finishes_at__gte=timezone.now())
    return events.filter(on).order_by("starts_at", "pk")


class ShowCalendar:
    """The day the address asks for (``day``), and what the calendar draws around it. ``events`` are dated
    shows, already narrowed by genre."""

    def __init__(self, request, events):
        self.request, self.events, self.today = request, events, timezone.localdate()
        # The arrows stop at the first and last months that have shows (or this one); the Year list holds their years.
        span = Event.objects.dated().aggregate(first=Min("starts_at"), last=Max("starts_at"))
        ends = [self.today, *(timezone.localtime(at).date() for at in span.values() if at)]
        self.first_month, self.last_month = min(ends).replace(day=1), max(ends).replace(day=1)
        self.years = range(self.first_month.year, self.last_month.year + 1)

        asked = self._asked()
        self.chosen = asked is not None  # or today, by itself
        self.day = asked or self.today
        self.open = request.GET.get("calendar") == "month"
        self.month = self.day.replace(day=1)
        month_end = _add_months(self.month, 1) - DAY
        first, last = week_start(self.month), week_start(month_end) + timedelta(days=6)
        by_day = self._by_day(first, last)
        self.days = [{"date": self.month + timedelta(days=n), "count": len(by_day.get(self.month + timedelta(days=n), []))}
                     for n in range(month_end.day)]
        self.months = [date(2000, month, 1) for month in range(1, 13)]
        self.week = week_start(self.day)
        # Every week of the month, so it opens without another page load; shut, only the chosen day's shows.
        weeks = [first + n * WEEK for n in range((last - first).days // 7 + 1)]
        self.rows = [{"chosen": week == self.week, "days": [self._cell(week + timedelta(days=n), by_day) for n in range(7)]}
                     for week in weeks]
        self.toggle_url = self._url(self.day if self.chosen else None, open=not self.open)
        self.arrows = self._arrows()

    def _asked(self):
        year, month, day = (_number(self.request.GET.get(name)) for name in ("year", "month", "day"))
        if year is None or month is None or not 1 <= month <= 12:
            return None
        year = max(self.years[0], min(year, self.years[-1]))
        return date(year, month, day if day and 1 <= day <= monthrange(year, month)[1] else 1)

    def _by_day(self, first, last):
        by_day = {}
        for show in self.events.filter(starts_at__lt=start_of(last + DAY), finishes_at__gte=start_of(first)).order_by(
                "starts_at", "pk"):
            for day in days_of(show):
                if first <= day <= last:
                    by_day.setdefault(day, []).append(show)
        return by_day

    def _cell(self, day, by_day):
        return {"date": day, "past": day < self.today, "today": day == self.today, "chosen": day == self.day,
                "outside": day.month != self.month.month, "shows": by_day.get(day, []),
                "url": self._url(day) if day.year in self.years else None}

    def _url(self, day=None, *, open=None):
        params = self.request.GET.copy()
        for name in DROPPED:
            params.pop(name, None)
        if day:
            for name, value in date_params(day).items():
                params[name] = value
        if self.open if open is None else open:
            params["calendar"] = "month"
        return f"{self.request.path}?{params.urlencode()}" if params else self.request.path

    def _arrows(self):
        """Two sets, the week's and the month's, both on the page: the one for how the calendar is shows, and opening it
        changes them over. Each has previous and next (None where there is nothing further) and today."""
        def arrows(unit, back, more_back, on, more_on):
            month = unit == "Month"
            return {"unit": unit, "shown": month == self.open, "today": self._url(open=month),
                    "previous": self._url(back, open=month) if more_back and back.year in self.years else None,
                    "following": self._url(on, open=month) if more_on and on.year in self.years else None}

        next_week, next_month = self.week + WEEK, _add_months(self.month, 1)
        return [arrows("Week", self.week - WEEK, self.week > week_start(self.first_month),
                       next_week, next_week < _add_months(self.last_month, 1)),
                arrows("Month", _add_months(self.month, -1), self.month > self.first_month,
                       next_month, self.month < self.last_month)]
