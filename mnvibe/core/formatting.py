"""Date and time wording, matching the legacy site.

Examples (America/Chicago):

>>> from datetime import datetime
>>> from zoneinfo import ZoneInfo
>>> tz = ZoneInfo("America/Chicago")
>>> s = datetime(2026, 12, 12, 22, 0, tzinfo=tz)
>>> e = datetime(2026, 12, 13, 6, 0, tzinfo=tz)
>>> date_range(s, e, with_time=True)
'Sat, Dec 12 2026, 10pm - Sun, Dec 13 2026, 6am'
>>> date_range(s, e)
'Sat, Dec 12 - Sun, Dec 13 2026'
>>> date_range(s, s.replace(hour=23, minute=30), with_time=True)
'Sat, Dec 12 2026, 10pm - 11:30pm'
>>> date_range(s, None)
'Sat, Dec 12 2026'
>>> date_range(datetime(2026, 12, 31, 21, tzinfo=tz), datetime(2027, 1, 1, 4, tzinfo=tz))
'Thu, Dec 31 2026 - Fri, Jan 1 2027'
>>> long_datetime(s)
'Saturday, December 12, 2026 - 10:00pm'
"""

from django.utils import timezone


def _local(value):
    return timezone.localtime(value) if timezone.is_aware(value) else value


def short_time(value) -> str:
    """10pm, 1:30am."""
    value = _local(value)
    hour = value.hour % 12 or 12
    minutes = f":{value.minute:02d}" if value.minute else ""
    return f"{hour}{minutes}{'am' if value.hour < 12 else 'pm'}"


def short_date(value, *, year=True) -> str:
    """Sat, Dec 12 2026."""
    value = _local(value)
    text = f"{value:%a}, {value:%b} {value.day}"
    return f"{text} {value.year}" if year else text


def date_range(start, end, *, with_time=False) -> str:
    """A show's dates, worded as on the old site."""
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
    return f"{left} - {right}"


def long_datetime(value) -> str:
    """Wednesday, September 24, 2025 - 12:27pm (article dates)."""
    value = _local(value)
    hour = value.hour % 12 or 12
    return f"{value:%A}, {value:%B} {value.day}, {value.year} - {hour}:{value.minute:02d}{'am' if value.hour < 12 else 'pm'}"
