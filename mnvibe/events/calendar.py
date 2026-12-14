"""Add a show to a calendar: a Google Calendar link, an Outlook.com link and
an .ics file (Apple Calendar, Outlook on the desktop and most other apps).

Every time is Central time (America/Chicago), with daylight saving time: the
links give local times with the zone named or the offset of that date, and
the .ics file names the zone and carries its rules.
"""

from datetime import datetime
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from mnvibe.core import seo

ZONE = "America/Chicago"
CENTRAL = ZoneInfo(ZONE)

# The zone's rules for the .ics file (US rules since 2007): daylight time from
# the 2nd Sunday of March, standard time from the 1st Sunday of November.
VTIMEZONE = [
    "BEGIN:VTIMEZONE",
    f"TZID:{ZONE}",
    "BEGIN:DAYLIGHT",
    "TZOFFSETFROM:-0600",
    "TZOFFSETTO:-0500",
    "TZNAME:CDT",
    "DTSTART:20070311T020000",
    "RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=2SU",
    "END:DAYLIGHT",
    "BEGIN:STANDARD",
    "TZOFFSETFROM:-0500",
    "TZOFFSETTO:-0600",
    "TZNAME:CST",
    "DTSTART:20071104T020000",
    "RRULE:FREQ=YEARLY;BYMONTH=11;BYDAY=1SU",
    "END:STANDARD",
    "END:VTIMEZONE",
]


def central(moment: datetime) -> datetime:
    return moment.astimezone(CENTRAL)


def times(event):
    """Start and end in Central time; a show with no end ends as it starts."""
    return central(event.starts_at), central(event.ends_at or event.starts_at)


def can_add(event) -> bool:
    """Shows with a start time that aren't cancelled or over."""
    return (bool(event.starts_at) and not event.cancelled
            and (event.ends_at or event.starts_at) >= timezone.now())


def location(event) -> str:
    venue = event.venue
    if not venue:
        return ""
    place = " ".join(part for part in (venue.state, venue.postal_code) if part)
    return ", ".join(part for part in (venue.title, venue.street, venue.city, place) if part)


def google_url(event, page_url: str) -> str:
    start, end = times(event)
    local = "%Y%m%dT%H%M%S"  # no zone: ctz says which
    return "https://calendar.google.com/calendar/render?" + urlencode({
        "action": "TEMPLATE",
        "text": event.title,
        "dates": f"{start:{local}}/{end:{local}}",
        "ctz": ZONE,
        "location": location(event),
        "details": page_url,
    })


def outlook_url(event, page_url: str) -> str:
    start, end = times(event)
    return "https://outlook.live.com/calendar/0/action/compose?" + urlencode({
        "rru": "addevent",
        "subject": event.title,
        "startdt": start.isoformat(timespec="seconds"),  # with that date's offset: -06:00 or -05:00
        "enddt": end.isoformat(timespec="seconds"),
        "location": location(event),
        "body": page_url,
    })


def escape(text: str) -> str:
    return (text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\r\n", "\\n").replace("\n", "\\n"))


def fold(line: str) -> str:
    """Lines of at most 75 bytes; the rest carries on after a space."""
    data, parts = line.encode(), []
    while len(data) > 75:
        cut = 75 if not parts else 74
        while cut and (data[cut] & 0xC0) == 0x80:  # not inside a UTF-8 character
            cut -= 1
        parts.append(data[:cut])
        data = data[cut:]
    parts.append(data)
    return "\r\n ".join(part.decode() for part in parts)


def ics(event) -> str:
    start, end = times(event)
    page_url = seo.absolute(event.get_absolute_url())  # a series date that has no page of its own: the series page
    local = "%Y%m%dT%H%M%S"
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//MN Vibe//Shows//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        *VTIMEZONE,
        "BEGIN:VEVENT",
        f"UID:show-{event.pk}@{settings.SITE_DOMAIN}",
        f"DTSTAMP:{timezone.now():%Y%m%dT%H%M%SZ}",
        f"DTSTART;TZID={ZONE}:{start:{local}}",
        f"DTEND;TZID={ZONE}:{end:{local}}",
        f"SUMMARY:{escape(event.title)}",
        *([f"LOCATION:{escape(location(event))}"] if event.venue else []),
        f"URL:{page_url}",
        f"DESCRIPTION:{escape(page_url)}",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    return "".join(fold(line) + "\r\n" for line in lines)


def links(event):
    """The calendar menu's links, or None for a show that can't be added."""
    if not can_add(event):
        return None
    page_url = seo.absolute(event.get_absolute_url())  # a series date that has no page of its own: the series page
    return {
        "google": google_url(event, page_url),
        "outlook": outlook_url(event, page_url),
        "ics": reverse("show-calendar", args=[event.slug]),
    }
