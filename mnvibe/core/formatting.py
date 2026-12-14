"""Date and time wording, matching the legacy site.

Examples (America/Chicago):

>>> from datetime import datetime, timedelta
>>> from zoneinfo import ZoneInfo
>>> tz = ZoneInfo("America/Chicago")
>>> s = datetime(2026, 12, 12, 22, 0, tzinfo=tz)
>>> e = datetime(2026, 12, 13, 6, 0, tzinfo=tz)
>>> date_range(s, e, with_time=True)
'Sat, Dec 12th 2026, 10pm - Sun, Dec 13th 2026, 6am'
>>> date_range(s, e)
'Sat, Dec 12th - Sun, Dec 13th 2026'
>>> date_range(s, s.replace(hour=23, minute=30), with_time=True)
'Sat, Dec 12th 2026, 10pm - 11:30pm'
>>> date_range(s, e, with_time=True, joiner=" -\\n")
'Sat, Dec 12th 2026, 10pm -\\nSun, Dec 13th 2026, 6am'
>>> date_range(s, None)
'Sat, Dec 12th 2026'
>>> date_range(datetime(2026, 12, 31, 21, tzinfo=tz), datetime(2027, 1, 1, 4, tzinfo=tz))
'Thu, Dec 31st 2026 - Fri, Jan 1st 2027'
>>> start_and_length(s, s.replace(hour=23, minute=30))
'10pm, 1.5 hours'
>>> start_and_length(s, e, with_date=True)
'Sat, Dec 12th 2026, 10pm, 8 hours'
>>> start_and_length(s, datetime(2026, 12, 14, 2, tzinfo=tz))
'Sat, Dec 12th 2026, 10pm - Mon, Dec 14th 2026, 2am'
>>> long_datetime(s)
'Saturday, December 12th, 2026 - 10:00pm'
"""

from datetime import datetime, timedelta

from django.utils import timezone


def _local(value):
    if isinstance(value, datetime) and timezone.is_aware(value):
        return timezone.localtime(value)
    return value


def short_time(value) -> str:
    """10pm, 1:30am."""
    value = _local(value)
    hour = value.hour % 12 or 12
    minutes = f":{value.minute:02d}" if value.minute else ""
    return f"{hour}{minutes}{'am' if value.hour < 12 else 'pm'}"


def ordinal(day: int) -> str:
    """1st, 2nd, 3rd, 4th, 11th, 12th, 13th, 21st..."""
    suffix = "th" if 11 <= day % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")
    return f"{day}{suffix}"


def short_date(value, *, year=True) -> str:
    """Sat, Dec 12th 2026."""
    value = _local(value)
    text = f"{value:%a}, {value:%b} {ordinal(value.day)}"
    return f"{text} {value.year}" if year else text


def day_heading(value, *, today=None) -> str:
    """Sat Dec 5th, with the year when it isn't this year (Sat Dec 5th 2025)."""
    value = _local(value)
    day = value.date() if isinstance(value, datetime) else value
    this_year = (today or timezone.localdate()).year
    text = f"{day:%a} {day:%b} {ordinal(day.day)}"
    return text if day.year == this_year else f"{text} {day.year}"


def short_datetime(value) -> str:
    """Sat, Dec 12th 2026, 10pm (tables, moderation)."""
    return f"{short_date(value)}, {short_time(value)}"


def date_range(start, end, *, with_time=False, joiner=" - ") -> str:
    """A show's dates, worded as on the old site. ``joiner`` goes between
    two different days (" -\\n": on two lines, the hyphen ending the first)."""
    if not start:
        return ""
    start = _local(start)
    end = _local(end) if end else None
    if not end or end == start:
        text = short_date(start)
        return f"{text}, {short_time(start)}" if with_time else text
    if start.date() == end.date():
        text = short_date(start)
        return f"{text}, {short_time(start)} - {short_time(end)}" if with_time else text
    left = short_date(start, year=with_time or start.year != end.year)
    right = short_date(end)
    if with_time:
        left, right = f"{left}, {short_time(start)}", f"{right}, {short_time(end)}"
    return f"{left}{joiner}{right}"


def length(start, end) -> str:
    """How long a show runs, to the nearest half hour: 1 hour, 5.5 hours."""
    halves = max(1, round((end - start).total_seconds() / 1800))
    hours = halves // 2 if halves % 2 == 0 else halves / 2
    return f"{hours} hour{'' if hours == 1 else 's'}"


def start_and_length(start, end, *, with_date=False, joiner=" - ") -> str:
    """A show's start time and how long it runs (10pm, 8 hours), for lists.
    Shows of a day or longer get their full dates and times instead."""
    if not start:
        return ""
    start = _local(start)
    end = _local(end) if end else None
    if end and end - start >= timedelta(days=1):
        return date_range(start, end, with_time=True, joiner=joiner)
    text = short_datetime(start) if with_date else short_time(start)
    if end and end > start:
        text = f"{text}, {length(start, end)}"
    return text


def long_datetime(value) -> str:
    """Wednesday, September 24th, 2025 - 12:27pm (article dates)."""
    value = _local(value)
    hour = value.hour % 12 or 12
    return f"{value:%A}, {value:%B} {ordinal(value.day)}, {value.year} - {hour}:{value.minute:02d}{'am' if value.hour < 12 else 'pm'}"
