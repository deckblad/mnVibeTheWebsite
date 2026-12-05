"""Recurring shows: the dates of an :class:`~mnvibe.events.models.EventSeries`.

How it works
    A series is a repeat rule (weekly, every N weeks, or monthly on the nth
    or last weekday), a first date, a length and a required last date. Each
    date is a real :class:`~mnvibe.events.models.Event`. :func:`sync` keeps
    the next few dates created (``ahead()``) (run hourly by ``manage.py
    extend_series`` and whenever a series is saved), so a series never
    floods the show lists.

Dates and the series page
    Dates nobody has edited on their own share the series' details and
    link to the series page (/show/<series slug>). Editing a date works like
    a calendar app: "this date only" detaches it (it gets its own page and
    is left alone from then on); "this and later dates" changes it and every
    later date, and detaches the earlier ones so the past is never changed.
    A change of status (e.g. publishing) is the exception: it reaches every
    current and future date at once, whichever is chosen, and doesn't
    detach the date. Past dates keep theirs.

Clock time, not elapsed time
    Dates and lengths are worked out in Minneapolis wall-clock time, then
    turned into real moments. A 10pm-2am night ends at 2am on the clock
    even when the clocks change that night (5 real hours in November). On
    the spring-forward night a 2am end is stored at the moment the clocks
    jump, shown as 3am. Multi-day lengths are counted on the calendar, so
    leap years need no special case.
"""

import re
from datetime import date, datetime, time, timedelta

from dateutil.rrule import rrulestr
from django.utils import timezone


def ahead() -> int:
    """How many future dates each series keeps created (Site settings)."""
    from mnvibe.core.models import site_settings

    return site_settings().series_ahead


def ahead_note() -> str:
    """How the dates of a repeating show are created, for the show form.
    Follows the setting, so it can't go out of date."""
    return (f"Only {ahead()} current or future events will be active at any one time. "
            "Later ones are created automatically.")

WEEKDAYS = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]
DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
ORDINALS = {1: "1st", 2: "2nd", 3: "3rd", 4: "4th", 5: "5th", -1: "last"}

#: The form's choices for how a show repeats.
WEEKLY, MONTHLY, MONTHLY_LAST = "weekly", "monthly", "monthly_last"
REPEAT_CHOICES = [
    ("", "Doesn't repeat"),
    (WEEKLY, "Weekly"),
    (MONTHLY, "Monthly, on the same week (e.g. 2nd Saturday)"),
    (MONTHLY_LAST, "Monthly, on the last week (e.g. last Friday)"),
]


# --- Clock time ----------------------------------------------------------
def wall(moment: datetime) -> datetime:
    """A stored moment as Minneapolis clock time (naive)."""
    return timezone.localtime(moment).replace(tzinfo=None)


def moment(clock: datetime) -> datetime:
    """Minneapolis clock time -> a real moment. A time the clocks skip
    (2:30am on the spring-forward night) becomes the moment of the jump,
    plus the minutes past it."""
    return clock.replace(tzinfo=timezone.get_current_timezone())


# --- Rules ---------------------------------------------------------------
def week_of_month(day: date) -> int:
    """1 for the first Saturday of a month, 2 for the second...

    >>> week_of_month(date(2027, 1, 9)), week_of_month(date(2027, 1, 30))
    (2, 5)
    """
    return (day.day - 1) // 7 + 1


def is_last_week(day: date) -> bool:
    """>>> is_last_week(date(2027, 1, 29)), is_last_week(date(2027, 1, 22))
    (True, False)
    """
    return (day + timedelta(days=7)).month != day.month


def build_rule(kind: str, every: int, start: date) -> str:
    """The iCalendar rule for the form's choices, on ``start``'s weekday.

    >>> build_rule(WEEKLY, 2, date(2027, 1, 7))
    'FREQ=WEEKLY;INTERVAL=2;BYDAY=TH'
    >>> build_rule(MONTHLY, 1, date(2027, 1, 9))
    'FREQ=MONTHLY;BYDAY=+2SA'
    >>> build_rule(MONTHLY_LAST, 1, date(2027, 1, 29))
    'FREQ=MONTHLY;BYDAY=-1FR'
    """
    day = WEEKDAYS[start.weekday()]
    if kind == WEEKLY:
        return f"FREQ=WEEKLY;INTERVAL={every};BYDAY={day}"
    if kind == MONTHLY:
        return f"FREQ=MONTHLY;BYDAY=+{week_of_month(start)}{day}"
    return f"FREQ=MONTHLY;BYDAY=-1{day}"


_RULE = re.compile(r"FREQ=(WEEKLY|MONTHLY)(?:;INTERVAL=(\d+))?;BYDAY=([+-]?\d)?([A-Z]{2})$")


def parse_rule(rule: str) -> tuple[str, int]:
    """The form's (kind, every) for a rule made by :func:`build_rule`.

    >>> parse_rule('FREQ=WEEKLY;INTERVAL=2;BYDAY=TH'), parse_rule('FREQ=MONTHLY;BYDAY=-1FR')
    (('weekly', 2), ('monthly_last', 1))
    """
    freq, interval, nth, _ = _RULE.match(rule).groups()
    if freq == "WEEKLY":
        return WEEKLY, int(interval or 1)
    return (MONTHLY_LAST if nth == "-1" else MONTHLY), 1


def describe(rule: str, first: date) -> str:
    """>>> describe('FREQ=WEEKLY;INTERVAL=1;BYDAY=SA', date(2027, 1, 9))
    'Every Saturday'
    >>> describe('FREQ=WEEKLY;INTERVAL=2;BYDAY=TH', date(2027, 1, 7))
    'Every 2 weeks on Thursday'
    >>> describe('FREQ=MONTHLY;BYDAY=+2SA', date(2027, 1, 9))
    'Every 2nd Saturday of the month'
    >>> describe('FREQ=MONTHLY;BYDAY=-1FR', date(2027, 1, 29))
    'Every last Friday of the month'
    """
    kind, every = parse_rule(rule)
    day = DAY_NAMES[first.weekday()]
    if kind == WEEKLY:
        return f"Every {day}" if every == 1 else f"Every {every} weeks on {day}"
    nth = ORDINALS[-1 if kind == MONTHLY_LAST else week_of_month(first)]
    return f"Every {nth} {day} of the month"


def check_start(kind: str, start: date) -> str | None:
    """Why ``start`` can't begin a series of this kind, or None.

    >>> check_start(MONTHLY, date(2027, 1, 30))
    'Not every month has a 5th Saturday. Choose "last week" instead.'
    >>> check_start(MONTHLY_LAST, date(2027, 1, 23)) is not None, check_start(WEEKLY, date(2027, 1, 30))
    (True, None)
    """
    day = DAY_NAMES[start.weekday()]
    if kind == MONTHLY and week_of_month(start) == 5:
        return f'Not every month has a 5th {day}. Choose "last week" instead.'
    if kind == MONTHLY_LAST and not is_last_week(start):
        return f"The start date isn't the last {day} of its month."
    return None


def occurrences(series, until: date | None = None):
    """Clock-time starts of every date of ``series``, in order."""
    first = wall(series.first_start)
    last = datetime.combine(min(series.until, until or series.until), time.max)
    for start in rrulestr(series.rrule, dtstart=first):
        if start > last:
            return
        yield start


# --- Keeping the dates ---------------------------------------------------
def copy_details(source, target) -> None:
    """Give ``target`` everything ``source`` shows except its times: title,
    venue, flyer, lineup, prices, presenters, links, genres, owners..."""
    for name in ("title", "venue_id", "age_limit", "tickets_url", "flyer", "flyer_alt", "body",
                 "cancelled", "status", "created_by_id"):
        setattr(target, name, getattr(source, name))
    target.save()
    target.genres.set(source.genres.all())
    for related, fields in (("lineup", ("order", "artist_id")),
                            ("prices", ("order", "amount", "description")),
                            ("presenters", ("order", "promoter_id", "artist_id", "label_id"))):
        getattr(target, related).all().delete()
        for row in getattr(source, related).all():
            getattr(target, related).create(**{f: getattr(row, f) for f in fields})
    target.links.all().delete()
    for link in source.links.all():
        target.links.create(url=link.url, title=link.title, order=link.order)
    for member in source.memberships.all():
        target.memberships.get_or_create(user=member.user, defaults={"role": member.role, "state": member.state})


def _set_times(event, start: datetime, length: timedelta) -> None:
    event.starts_at = moment(start)
    event.ends_at = moment(start + length)


def slot(event) -> date:
    """The series slot (a date) a show fills."""
    return event.series_date or wall(event.starts_at).date()


def sync(series, *, source=None, refresh: bool = False) -> None:
    """Keep the next ``ahead()`` dates of ``series`` created, and only valid ones.

    ``source`` is the date whose details new dates copy (by default the
    latest undetached one). With ``refresh``, existing later dates are
    updated from it too ("this and later dates"). A slot taken by a date
    edited on its own is never filled again, even if that date moved.
    """
    from mnvibe.core.models import Status

    events = series.events.all()
    following = events.filter(detached_from_series=False)
    if source is None:
        source = following.exclude(status=Status.ARCHIVED).order_by("-starts_at").first()
    if source is None:
        return
    now = timezone.now()
    detached = list(events.filter(detached_from_series=True))
    detached_slots = {slot(e) for e in detached}
    valid = [start for start in occurrences(series) if moment(start + series.duration) >= now]
    valid_slots = {start.date() for start in valid}

    # The next ahead() upcoming dates, counting dates edited on their own.
    upcoming = sorted(valid_slots | {slot(e) for e in detached if e.status != Status.ARCHIVED
                                      and e.ends_at and e.ends_at >= now})
    count = ahead()
    cutoff = upcoming[count - 1] if len(upcoming) >= count else date.max
    wanted = {start.date(): start for start in valid
              if start.date() <= cutoff and start.date() not in detached_slots}
    source_slot = slot(source)

    managed = following.filter(starts_at__gte=series.first_start, ends_at__gte=now).exclude(pk=source.pk)
    by_slot = {}
    for event in managed.order_by("starts_at"):
        day = slot(event)
        if day in by_slot or day not in valid_slots or day in detached_slots or day == source_slot:
            if event.status != Status.ARCHIVED:
                event.status = Status.ARCHIVED
                event.save(update_fields=["status", "updated_at"])
            continue
        by_slot[day] = event

    for day, start in wanted.items():
        if day == source_slot:
            continue
        event = by_slot.pop(day, None)
        if event is None:
            event = type(source)(series=series, series_date=day)
        elif not (refresh or event.status == Status.ARCHIVED):
            continue
        _set_times(event, start, series.duration)
        copy_details(source, event)
    if refresh:  # dates beyond the next few, if any, still get the changes
        for day, event in by_slot.items():
            _set_times(event, datetime.combine(day, wall(source.starts_at).time()), series.duration)
            copy_details(source, event)


def extend_all() -> int:
    """Run :func:`sync` for every series that hasn't ended. Returns how many."""
    from .models import EventSeries

    count = 0
    for series in EventSeries.objects.filter(until__gte=timezone.localdate()):
        sync(series)
        count += 1
    return count
