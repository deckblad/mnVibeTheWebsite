"""Add to calendar: a show page's calendar menu (Google Calendar, Outlook.com,
.ics), with every time in Central time, daylight saving time included."""

from datetime import datetime
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import pytest

from mnvibe.core import seo
from mnvibe.core.models import Status
from mnvibe.directory.models import Venue
from mnvibe.events import calendar
from mnvibe.events.models import Event, EventSeries

from .helpers import show
from .test_series import repeating

pytestmark = pytest.mark.django_db

UTC = ZoneInfo("UTC")


def at(*parts):
    return datetime(*parts, tzinfo=UTC)


def dated(starts, ends, **extra):
    """A published show at the Black Hart, with its times in UTC."""
    venue = Venue.objects.create(title="Black Hart", street="481 Snelling Ave N", city="St. Paul",
                                 postal_code="55104", status=Status.PUBLISHED)
    return Event.objects.create(title="Deep, Dark; Night", starts_at=starts, ends_at=ends, venue=venue,
                                status=Status.PUBLISHED, **extra)


def query(url):
    return {key: values[0] for key, values in parse_qs(urlsplit(url).query).items()}


def test_links_give_central_time_in_winter_and_summer():
    # 10pm to 3am Central: in January that's UTC-6, in July UTC-5.
    winter = dated(at(2027, 1, 10, 4), at(2027, 1, 10, 9))
    google, outlook = query(calendar.google_url(winter, "x")), query(calendar.outlook_url(winter, "x"))
    assert (google["dates"], google["ctz"]) == ("20270109T220000/20270110T030000", "America/Chicago")
    assert (outlook["startdt"], outlook["enddt"]) == ("2027-01-09T22:00:00-06:00", "2027-01-10T03:00:00-06:00")
    assert google["location"] == "Black Hart, 481 Snelling Ave N, St. Paul, MN 55104"

    summer = Event(title="Summer", starts_at=at(2027, 7, 10, 3), ends_at=at(2027, 7, 10, 8))
    assert query(calendar.google_url(summer, "x"))["dates"] == "20270709T220000/20270710T030000"
    assert query(calendar.outlook_url(summer, "x"))["startdt"] == "2027-07-09T22:00:00-05:00"


def test_ics_file(client):
    event = dated(at(2030, 3, 10, 4), at(2030, 3, 10, 9))  # across the spring change: 10pm CST to 4am CDT
    response = client.get(f"/show/{event.slug}/calendar.ics")
    assert response["Content-Type"] == "text/calendar; charset=utf-8"
    assert response["Content-Disposition"] == f'attachment; filename="{event.slug}.ics"'
    text = response.content.decode()
    assert "\r\nDTSTART;TZID=America/Chicago:20300309T220000\r\n" in text
    assert "\r\nDTEND;TZID=America/Chicago:20300310T040000\r\n" in text
    assert "TZID:America/Chicago" in text and "RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=2SU" in text
    assert "SUMMARY:Deep\\, Dark\\; Night\r\n" in text
    assert f"URL:{seo.absolute('/show/' + event.slug)}\r\n" in text
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))


def test_menu_on_upcoming_shows_only(client):
    upcoming = show("Soon")
    page = client.get(f"/show/{upcoming.slug}").content.decode()
    assert 'class="calendar-menu"' in page and f'href="/show/{upcoming.slug}/calendar.ics"' in page
    assert "calendar.google.com" in page and "outlook.live.com" in page

    for event in (show("Cancelled", cancelled=True), show("Over", days=-7)):
        assert 'class="calendar-menu"' not in client.get(f"/show/{event.slug}").content.decode()
        assert client.get(f"/show/{event.slug}/calendar.ics").status_code == 404


def test_fold_keeps_characters_whole():
    line = "DESCRIPTION:" + "é" * 80
    folded = calendar.fold(line)
    assert all(len(part.encode()) <= 75 for part in folded.split("\r\n"))
    assert folded.replace("\r\n ", "") == line


def test_series_page_adds_its_next_date_that_is_not_cancelled(client, staff, things):
    client.post("/show/add", repeating(things))
    first, second = EventSeries.objects.get().events.order_by("starts_at")[:2]
    Event.objects.filter(pk=first.pk).update(cancelled=True)
    page = client.get("/show/next-party").content.decode()
    assert f'href="/show/{second.slug}/calendar.ics"' in page
    assert "URL:" + seo.absolute("/show/next-party") in client.get(f"/show/{second.slug}/calendar.ics").content.decode()
