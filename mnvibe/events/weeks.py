"""The calendar on /shows. It picks a day; the row of shows below it holds every show the calendar's grid does
(the chosen day's month: six weeks from the Monday of its first, the next month's days after it), and opens scrolled to
that day
(show-row.js, which moves the calendar along with the row, and brings in the next month at its end).

    /shows                                      today
    /shows?year=2027&month=2&day=1              that day (a day the month doesn't have is its 1st)

The calendar is the chosen day's whole month (shut, just its week). Moving by month or year lands on the first day of
it.
"""

from calendar import monthrange
from datetime import date, datetime, time, timedelta

from django.db.models import F, Max, Min, Q
from django.utils import timezone

from .models import Event

DAY, WEEK = timedelta(days=1), timedelta(weeks=1)
#: How long a show with no length (its end at its start) counts as on, sharing a day's height with the others then.
BLIP = timedelta(minutes=1)
#: Query parameters that say which day is chosen. The others (genres) are kept by the calendar's links.
OWN_PARAMS = ("year", "month", "day")
DROPPED = (*OWN_PARAMS, "page", "calendar")  # calendar=month: from when the calendar could be shut to a week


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


def shows_from(events, day, until=None):
    """Shows on ``day`` or later, soonest first: those that start then, longer ones (a day or more) still on, and, from
    today, last night's while they last. With ``until`` (a date), only those that start before it."""
    start = start_of(day)
    if until:
        events = events.filter(starts_at__lt=start_of(until))
    on = Q(starts_at__gte=start) | Q(finishes_at__gt=start, finishes_at__gte=F("starts_at") + DAY)
    if day == timezone.localdate():
        on |= Q(finishes_at__gte=timezone.now())
    return events.filter(on).order_by("starts_at", "pk")


def _wall(moment):
    """A time on the wall clock in Central time, without its zone: a day with a daylight saving change still runs
    midnight to midnight."""
    return timezone.localtime(moment).replace(tzinfo=None)


def week_bars(monday, shows):
    """Each show's bar in a calendar week (Monday to Sunday), where it runs: from its start to its end, as parts of the
    week (``left``, ``width``; a show going on past Sunday carries on in the next week's row, one that started
    before Monday comes in from its left edge). Shows on at the same time share the day's height (``top``,
    ``height``, parts of it): each in a lane of its own, as many lanes as are on at once."""
    begin = datetime.combine(monday, time.min)
    end = begin + WEEK
    bars = []
    for show in shows:
        starts = _wall(show.starts_at)
        ends = max(starts, _wall(show.ends_at or show.starts_at))
        if not (starts < end and (ends > begin or starts >= begin)):
            continue
        a, b = max(starts, begin), min(ends, end)
        bars.append({"show": show, "a": a, "b": b, "until": max(b, a + BLIP)})
    # Lanes, group by group of shows that overlap one another: each takes the first lane free when it starts.
    group, lanes, group_end = [], [], None
    def close():
        for bar in group:
            bar["lanes"] = len(lanes)
    bars.sort(key=lambda bar: bar["a"])
    for bar in bars:
        if group and bar["a"] >= group_end:
            close()
            group, lanes = [], []
        lane = next((i for i, free in enumerate(lanes) if free <= bar["a"]), len(lanes))
        if lane == len(lanes):
            lanes.append(bar["until"])
        lanes[lane] = bar["until"]
        bar["lane"] = lane
        group.append(bar)
        group_end = max(group_end or bar["until"], bar["until"])
    close()
    return [{"show": bar["show"],
             "left": f"{(bar['a'] - begin) / WEEK:.5f}", "width": f"{(bar['b'] - bar['a']) / WEEK:.5f}",
             "top": f"{bar['lane'] / bar['lanes']:.5f}", "height": f"{1 / bar['lanes']:.5f}"} for bar in bars]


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
        self.month = self.day.replace(day=1)
        month_end = _add_months(self.month, 1) - DAY
        # Always six weeks, the next month's days filling any the month doesn't need, so the calendar open is one height.
        first = week_start(self.month)
        last = first + 6 * WEEK - DAY
        by_day = self._by_day(first, last)
        self.days = [{"date": self.month + timedelta(days=n), "count": len(by_day.get(self.month + timedelta(days=n), []))}
                     for n in range(month_end.day)]
        self.months = [date(2000, month, 1) for month in range(1, 13)]
        # The row lists the grid's shows: what the calendar shows, open, is what's listed.
        self.first_day, self.last_day = first, last
        self.until = last + DAY
        weeks = [first + n * WEEK for n in range((last - first).days // 7 + 1)]
        self.rows = [[self._cell(week + timedelta(days=n), by_day) for n in range(7)] for week in weeks]
        self.weeks = [{"days": row, "bars": week_bars(week, self._shows)} for week, row in zip(weeks, self.rows)]
        self.chosen_week = (week_start(self.day) - first).days // 7  # the row left showing while the calendar is shut
        self.arrows = self._arrows()

    def _asked(self):
        year, month, day = (_number(self.request.GET.get(name)) for name in ("year", "month", "day"))
        if year is None or month is None or not 1 <= month <= 12:
            return None
        year = max(self.years[0], min(year, self.years[-1]))
        return date(year, month, day if day and 1 <= day <= monthrange(year, month)[1] else 1)

    def _by_day(self, first, last):
        by_day = {}
        self._shows = list(self.events.filter(starts_at__lt=start_of(last + DAY), finishes_at__gte=start_of(first))
                           .order_by("starts_at", "pk"))
        for show in self._shows:
            for day in days_of(show):
                if first <= day <= last:
                    by_day.setdefault(day, []).append(show)
        return by_day

    def _cell(self, day, by_day):
        return {"date": day, "past": day < self.today, "today": day == self.today, "chosen": day == self.day,
                "now": self._now() if day == self.today else None,
                "outside": day.month != self.month.month, "shows": by_day.get(day, []),
                "url": self._url(day) if day.year in self.years else None}

    @staticmethod
    def _now():
        """How much of today has gone, in Central time (the site's), 0 to 1: where today's mark stands."""
        now = timezone.localtime()
        return round((now.hour * 3600 + now.minute * 60 + now.second) / 86400, 4)

    def _url(self, day=None):
        params = self.request.GET.copy()
        for name in DROPPED:
            params.pop(name, None)
        if day:
            for name, value in date_params(day).items():
                params[name] = value
        return f"{self.request.path}?{params.urlencode()}" if params else self.request.path

    def _arrows(self):
        """The month before and after (its 1st), and 7 days either way, for the calendar open and shut (None where
        there is nothing further), and today. Both sets are on the page; site.css shows the one for how the calendar is."""
        back, on = _add_months(self.month, -1), _add_months(self.month, 1)
        back_week, on_week = self.day - WEEK, self.day + WEEK
        return {"today": self._url(),
                "previous": self._url(back) if self.month > self.first_month and back.year in self.years else None,
                "following": self._url(on) if self.month < self.last_month and on.year in self.years else None,
                "previous_week": self._url(back_week) if back_week >= self.first_month and back_week.year in self.years else None,
                "following_week": self._url(on_week) if on_week < _add_months(self.last_month, 1) and on_week.year in self.years else None}
