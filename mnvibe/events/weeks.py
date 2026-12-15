"""The calendar on /shows: one week of days, or the month open around it, and the shows of the chosen week.

    /shows                              the week of the next show
    /shows?week=2026-12-14              that week (any of its days will do; weeks start on Monday)
    /shows?month=2026-12                December opened, on its own choice of week
    /shows?month=2026-12&week=...       December opened, on that week
"""

from datetime import date, timedelta

from django.db.models import Max, Min
from django.utils import timezone

DAY, WEEK = timedelta(days=1), timedelta(weeks=1)
#: Query parameters the calendar's links set or drop; the others (genres) are kept.
OWN_PARAMS = ("week", "month", "page", "from", "to")


def monday(day):
    return day - timedelta(days=day.weekday())


def days_of(event):
    """The dates a show is on. One shorter than a day (10pm to 6am) is only on the date it starts."""
    start = timezone.localtime(event.starts_at)
    first = last = start.date()
    if event.ends_at and event.ends_at - event.starts_at >= DAY:
        last = timezone.localtime(event.ends_at - timedelta(seconds=1)).date()  # over at midnight: not on the next day
    return [first + timedelta(days=n) for n in range((last - first).days + 1)]


def week_title(week, today):
    """Dec 14 – 20, Dec 28 – Jan 3; with the year when it ends in another one than this."""
    end = week + timedelta(days=6)
    text = f"{week:%b} {week.day} – {end.day}" if week.month == end.month else f"{week:%b} {week.day} – {end:%b} {end.day}"
    return text if end.year == today.year else f"{text}, {end.year}"


def week_distance(week, today):
    """This week, Next week, In 3 weeks, Last week, 3 weeks ago."""
    away = (week - monday(today)).days // 7
    near = {-1: "Last week", 0: "This week", 1: "Next week"}
    return near.get(away) or (f"In {away} weeks" if away > 0 else f"{-away} weeks ago")


def _add_months(first, months):
    years, month = divmod(first.month - 1 + months, 12)
    return date(first.year + years, month + 1, 1)


def _clamp(value, low, high):
    return max(low, min(value, high))


def _date(text):
    try:
        return date.fromisoformat(text)
    except (TypeError, ValueError):
        return None


class ShowCalendar:
    """``events`` (dated shows, already narrowed by genre) as the address asks for them. The template draws
    ``rows`` (weeks of days with their shows); ``shows`` are the chosen week's, soonest first."""

    def __init__(self, request, events):
        self.request, self.events, self.today = request, events, timezone.localdate()
        # No further than the months that have shows, or this one: the arrows stop there.
        span = events.aggregate(first=Min("starts_at"), last=Max("starts_at"))
        ends = [self.today, *(timezone.localtime(at).date() for at in span.values() if at)]
        self.first_month, self.last_month = min(ends).replace(day=1), max(ends).replace(day=1)
        self.first_week, self.last_week = monday(self.first_month), monday(_add_months(self.last_month, 1) - DAY)

        asked_week, month = _date(request.GET.get("week")), _date(f"{request.GET.get('month', '')}-01")
        self.chosen = bool(asked_week or month)  # or the week it opens on by itself
        self.month = _clamp(month, self.first_month, self.last_month) if month else None
        if self.month:
            weeks = []
            week = monday(self.month)
            while week < _add_months(self.month, 1):
                weeks.append(week)
                week += WEEK
        else:
            weeks = [_clamp(monday(asked_week), self.first_week, self.last_week) if asked_week else self._next_week()]

        by_day = self._by_day(weeks[0], weeks[-1] + timedelta(days=6))
        self.week = weeks[0]
        if self.month:
            self.week = monday(asked_week) if asked_week and monday(asked_week) in weeks else self._week_of_month(by_day)
        self.rows = [self._row(week, by_day) for week in weeks]
        listed = {show.pk: show for n in range(7) for show in by_day.get(self.week + timedelta(days=n), [])}
        self.shows = sorted(listed.values(), key=lambda show: (show.starts_at, show.pk))

        self.week_title, self.distance = week_title(self.week, self.today), week_distance(self.week, self.today)
        self.title = f"{self.month:%B %Y}" if self.month else self.week_title
        self._links()

    def _next_week(self):
        """The week of the next show: this one while it still has some to come."""
        following = self.events.filter(finishes_at__gte=timezone.now()).order_by("starts_at").first()
        return monday(max(self.today, timezone.localtime(following.starts_at).date()) if following else self.today)

    def _week_of_month(self, by_day):
        """This week in this month; in another, the first with a show."""
        if self.month == self.today.replace(day=1):
            return monday(self.today)
        return monday(min((day for day in by_day if day.replace(day=1) == self.month), default=self.month))

    def _by_day(self, first, last):
        by_day = {}
        for show in self.events.filter(starts_at__date__lte=last, finishes_at__date__gte=first).order_by(
                "starts_at", "pk").for_list():
            for day in days_of(show):
                if first <= day <= last:
                    by_day.setdefault(day, []).append(show)
        return by_day

    def _row(self, week, by_day):
        days = [{"date": day, "past": day < self.today, "today": day == self.today, "shows": by_day.get(day, []),
                 "outside": bool(self.month) and day.replace(day=1) != self.month}
                for day in (week + timedelta(days=n) for n in range(7))]
        return {"url": self._url(week=week, month=self.month), "current": week == self.week, "days": days,
                "title": week_title(week, self.today),
                "count": len({show.pk for day in days for show in day["shows"]})}

    def _url(self, *, week=None, month=None):
        params = self.request.GET.copy()
        for name in OWN_PARAMS:
            params.pop(name, None)
        if month:
            params["month"] = f"{month:%Y-%m}"
        if week:
            params["week"] = week.isoformat()
        return f"{self.request.path}?{params.urlencode()}" if params else self.request.path

    def _links(self):
        """The arrows as {"url", "text", "label"}, or None where there is nothing further."""
        self.previous = self.following = self.previous_year = self.following_year = None
        if not self.month:
            if self.week > self.first_week:
                self.previous = {"url": self._url(week=self.week - WEEK), "label": "Previous week"}
            if self.week < self.last_week:
                self.following = {"url": self._url(week=self.week + WEEK), "label": "Next week"}
            middle = self.week + timedelta(days=3)  # the month most of the week is in; today's for this week
            around = self.today if self.week == monday(self.today) else middle
            around = _clamp(around.replace(day=1), self.first_month, self.last_month)
            self.toggle_url = self._url(week=self.week, month=around)
            return
        self.toggle_url = self._url(week=self.week)

        def to(months, text, label):
            month = _clamp(_add_months(self.month, months), self.first_month, self.last_month)
            moved = month.year != self.month.year if abs(months) == 12 else month != self.month
            return {"url": self._url(month=month), "text": f"{month:{text}}", "label": label} if moved else None

        self.previous, self.following = to(-1, "%b", "Previous month"), to(1, "%b", "Next month")
        self.previous_year, self.following_year = to(-12, "%Y", "Previous year"), to(12, "%Y", "Next year")
