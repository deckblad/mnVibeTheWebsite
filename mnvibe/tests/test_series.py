"""Repeating shows: making the dates, clock changes, calendar-style edits,
the series page."""

from datetime import date, datetime, timedelta

import pytest
from django.core.management import call_command
from django.utils import timezone

from mnvibe.core.models import Status
from mnvibe.events import series
from mnvibe.events.models import Event, EventSeries
from mnvibe.legacy.models import LegacyPath

from .helpers import change_settings
from .test_editing import management, show_data

pytestmark = pytest.mark.django_db


def local(event):
    return timezone.localtime(event.starts_at), timezone.localtime(event.ends_at)


def days(queryset):
    return [timezone.localtime(e.starts_at).date().isoformat() for e in queryset.order_by("starts_at")]


def repeating(things, **extra):
    """A 2nd-Saturday night from Jan 9 2027, 10pm to 3am, until the end of 2027."""
    return show_data(things, **{"repeats": "monthly", "repeat_every": "1", "repeat_until": "2027-12-31", **extra})


def edit_data(things, slug, **extra):
    """An edit of the show at ``slug`` that leaves its lineup, prices and
    other rows as they are."""
    rows = {**management("prices"), **management("lineup"), **management("presenters"), **management("links")}
    return show_data(things, **{**rows, "slug": slug, **extra})


def test_a_repeating_show_gets_a_series_page_and_four_dates(client, staff, things):
    response = client.post("/show/add", repeating(things))
    assert response.status_code == 302 and response["Location"] == "/show/next-party"
    run = EventSeries.objects.get()
    assert (run.slug, run.describe(), run.until) == ("next-party", "Every 2nd Saturday of the month", date(2027, 12, 31))
    assert days(run.events.all()) == ["2027-01-09", "2027-02-13", "2027-03-13", "2027-04-10"]
    feb = run.events.get(series_date=date(2027, 2, 13))
    assert feb.slug == "next-party-2027-02-13"
    assert [s.artist.title for s in feb.lineup.all()] == ["DJ Blue Funk", "MC Two"]
    assert [str(p) for p in feb.prices.all()] == ["Presale: $15.00", "Day of: $20.00"]
    assert list(feb.genres.values_list("name", flat=True)) == ["Techno"]
    assert local(feb)[1].isoformat() == "2027-02-14T03:00:00-06:00"

    # Dates link to the series page; their own addresses lead there too.
    assert client.get("/show/next-party-2027-02-13")["Location"] == "/show/next-party"
    page = client.get("/show/next-party").content.decode()
    assert "<div>Every 2nd Saturday of the month</div>" in page and "until Fri, Dec 31st 2027" not in page
    assert "10pm, 5 hours</time></dd>" in page  # the next date's start and length, under the pattern
    # Dates (upcoming and past): the start and how long, unless a date runs a day or more.
    assert "Sat, Feb 13th 2027, 10pm, 5 hours" in page and "DJ Blue Funk" in page
    assert 'href="/show/next-party"' in client.get("/shows?year=2027&month=1&day=9").content.decode()

    # The job only tops up: running it again changes nothing.
    call_command("extend_series")
    assert run.events.count() == 4


def test_repeat_choices_are_checked(client, staff, things):
    fifth = client.post("/show/add", repeating(things, starts_at_0="2027-01-30", ends_at_0="2027-01-31"))
    assert "Not every month has a 5th Saturday" in fifth.content.decode()
    no_end = client.post("/show/add", repeating(things, repeat_until=""))
    assert "Choose the last date" in no_end.content.decode()
    not_last = client.post("/show/add", repeating(things, repeats="monthly_last"))
    assert "isn&#x27;t the last Saturday" in not_last.content.decode()
    assert not Event.objects.exists()


def test_clock_time_across_daylight_saving(client, staff, things):
    client.post("/show/add", show_data(things, title="Fall Back", starts_at_0="2027-10-30", ends_at_0="2027-10-31",
                                       ends_at_1="02:00", repeats="weekly", repeat_every="1", repeat_until="2027-12-31"))
    nights = {local(e)[0].date().isoformat(): e for e in EventSeries.objects.get().events.all()}
    assert sorted(nights) == ["2027-10-30", "2027-11-06", "2027-11-13", "2027-11-20"]
    change = nights["2027-11-06"]
    start, end = local(change)
    assert (start.strftime("%H:%M %Z"), end.strftime("%H:%M %Z")) == ("22:00 CDT", "02:00 CST")
    assert change.ends_at - change.starts_at == timedelta(hours=5)  # the clocks went back an hour
    assert nights["2027-11-13"].ends_at - nights["2027-11-13"].starts_at == timedelta(hours=4)

    # Spring forward: 2am doesn't exist that night; the end is the moment the clocks jump.
    client.post("/show/add", show_data(things, title="Spring Forward", starts_at_0="2027-03-06", ends_at_0="2027-03-07",
                                       ends_at_1="02:00", repeats="weekly", repeat_every="1", repeat_until="2027-04-30"))
    jump = EventSeries.objects.get(title="Spring Forward").events.get(series_date=date(2027, 3, 13))
    assert local(jump)[1].strftime("%H:%M %Z") == "03:00 CDT"
    assert jump.ends_at - jump.starts_at == timedelta(hours=4)  # 2am is when the clocks jump to 3am


def test_multi_day_dates_across_a_leap_day(client, staff, things):
    client.post("/show/add", show_data(things, title="Long Weekend", starts_at_0="2028-01-28", starts_at_1="16:00",
                                       ends_at_0="2028-01-30", ends_at_1="23:00", repeats="monthly_last",
                                       repeat_every="1", repeat_until="2028-12-31"))
    for event in EventSeries.objects.get().events.all():
        start, end = local(event)
        assert (start.strftime("%a %H:%M"), end.strftime("%a %H:%M")) == ("Fri 16:00", "Sun 23:00")
    assert days(EventSeries.objects.get().events.all()) == ["2028-01-28", "2028-02-25", "2028-03-31", "2028-04-28"]


def test_editing_this_date_only(client, staff, things):
    client.post("/show/add", repeating(things))
    run = EventSeries.objects.get()
    form = client.get("/show/next-party-2027-02-13/edit").content.decode()
    assert "This date only" in form and "Every 2nd Saturday of the month" in form
    response = client.post("/show/next-party-2027-02-13/edit", edit_data(
        things, "next-party-2027-02-13", title="Next Party: Valentine's", starts_at_0="2027-02-13", ends_at_0="2027-02-14", apply_to="this"))
    assert response["Location"] == "/show/next-party-2027-02-13"  # its own page now
    feb = Event.objects.get(slug="next-party-2027-02-13")
    assert feb.detached_from_series and feb.title == "Next Party: Valentine's"
    assert client.get("/show/next-party-2027-02-13").status_code == 200
    assert set(run.events.exclude(pk=feb.pk).values_list("title", flat=True)) == {"Next Party"}
    page = client.get("/show/next-party").content.decode()
    assert '<a href="/show/next-party-2027-02-13">Sat, Feb 13th 2027' in page
    assert not LegacyPath.objects.exists()


def test_editing_this_and_later_dates_keeps_the_past(client, staff, things):
    client.post("/show/add", repeating(things))
    run = EventSeries.objects.get()
    client.post("/show/next-party-2027-03-13/edit", edit_data(
        things, "next-party-2027-03-13", title="Next Party", starts_at_0="2027-03-13", ends_at_0="2027-03-14", age_limit="21",
        apply_to="later", repeats="monthly", repeat_every="1", repeat_until="2027-12-31"))
    by_day = {timezone.localtime(e.starts_at).date().isoformat(): e for e in run.events.all()}
    assert {d: e.age_limit for d, e in by_day.items()} == {
        "2027-01-09": "", "2027-02-13": "", "2027-03-13": "21", "2027-04-10": "21"}
    assert by_day["2027-01-09"].detached_from_series and by_day["2027-02-13"].detached_from_series
    assert not by_day["2027-04-10"].detached_from_series
    run.refresh_from_db()
    assert timezone.localtime(run.first_start).date() == date(2027, 3, 13)


def test_ending_a_series_early_unpublishes_later_dates(client, staff, things):
    client.post("/show/add", repeating(things))
    client.post("/show/next-party-2027-02-13/edit", edit_data(
        things, "next-party-2027-02-13", starts_at_0="2027-02-13", ends_at_0="2027-02-14", apply_to="later",
        repeats="monthly", repeat_every="1", repeat_until="2027-03-01"))
    run = EventSeries.objects.get()
    assert days(run.events.published()) == ["2027-01-09", "2027-02-13"]
    assert days(run.events.filter(status=Status.ARCHIVED)) == ["2027-03-13", "2027-04-10"]
    assert "Mar 13" not in client.get("/show/next-party").content.decode()


def test_a_one_off_show_becomes_a_series(client, staff, things):
    client.post("/show/add", show_data(things))
    event = Event.objects.get()
    assert event.slug == "next-party" and event.series is None
    client.post("/show/next-party/edit", edit_data(things, "next-party", repeats="weekly", repeat_every="2", repeat_until="2027-06-30"))
    event.refresh_from_db()
    run = EventSeries.objects.get()
    assert (run.slug, event.slug, event.series) == ("next-party", "next-party-2027-01-09", run)
    assert run.describe() == "Every 2 weeks on Saturday"
    assert days(run.events.all()) == ["2027-01-09", "2027-01-23", "2027-02-06", "2027-02-20"]
    assert client.get("/show/next-party").status_code == 200
    assert not LegacyPath.objects.exists()  # the old address is the series page now


def test_past_dates_change_on_their_own(client, staff, things):
    venue = things["venue"]
    start = timezone.now().replace(microsecond=0) - timedelta(days=14)
    run = EventSeries.objects.create(title="Old Night", rrule=series.build_rule("weekly", 1, timezone.localtime(start).date()),
                                     first_start=start, duration=timedelta(hours=4),
                                     until=timezone.localdate() + timedelta(days=60))
    first = Event.objects.create(title="Old Night", venue=venue, starts_at=start, ends_at=start + timedelta(hours=4),
                                 series=run, status=Status.PUBLISHED)
    series.sync(run, source=first)
    assert run.events.filter(ends_at__gte=timezone.now()).count() == series.ahead()
    form = client.get(f"/show/{first.slug}/edit").content.decode()
    assert "This date only" not in form and "has passed" in form
    when = timezone.localtime(start)
    client.post(f"/show/{first.slug}/edit", edit_data(
        things, first.slug, title="Old Night (rained out)", starts_at_0=when.date().isoformat(), starts_at_1=when.strftime("%H:%M"),
        ends_at_0=(when + timedelta(hours=4)).date().isoformat(), ends_at_1=(when + timedelta(hours=4)).strftime("%H:%M")))
    first.refresh_from_db()
    assert first.detached_from_series and first.title == "Old Night (rained out)"


def test_dates_are_created_as_time_passes(staff, things):
    start = datetime(2027, 1, 9, 22, 0)
    run = EventSeries.objects.create(title="Weekly", rrule="FREQ=WEEKLY;INTERVAL=1;BYDAY=SA",
                                     first_start=series.moment(start), duration=timedelta(hours=4),
                                     until=date(2027, 12, 31))
    Event.objects.create(title="Weekly", starts_at=series.moment(start), ends_at=series.moment(start + timedelta(hours=4)),
                         series=run, status=Status.PUBLISHED)
    assert series.extend_all() == 1
    assert run.events.count() == 4
    # Six weeks later the first dates are past; the job keeps four ahead.
    later = series.moment(datetime(2027, 2, 20, 12, 0))
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(timezone, "now", lambda: later)
        series.extend_all()
    assert days(run.events.filter(starts_at__gt=later)) == ["2027-02-20", "2027-02-27", "2027-03-06", "2027-03-13"]
    assert run.events.count() == 8  # dates that passed while it wasn't running aren't made


def test_the_when_section_explains_how_dates_are_created(client, staff, monkeypatch):
    page = client.get("/show/add").content.decode()
    assert f"Only {series.ahead()} current or future events will be active at any one time." in page
    assert "Later ones are created automatically." in page
    change_settings(series_ahead=6)
    assert "Only 6 current or future events" in client.get("/show/add").content.decode()


def test_my_page_lists_a_repeating_show_once(client, staff, things):
    client.post("/show/add", repeating(things, status=Status.PENDING))
    assert Event.objects.filter(status=Status.PENDING).count() == series.ahead()
    page = client.get("/account/").content.decode()
    assert page.count('href="/show/next-party"') == 1
    assert f"<td>Show, repeating: {series.ahead()} dates</td>" in page and "<strong>Pending review</strong>" in page


def test_publishing_one_date_publishes_the_whole_series(client, staff, things):
    client.post("/show/add", repeating(things, status=Status.PENDING))
    run = EventSeries.objects.get()
    # "This date only", changing nothing but the status: no date is split off.
    client.post("/show/next-party-2027-02-13/edit", edit_data(
        things, "next-party-2027-02-13", starts_at_0="2027-02-13", ends_at_0="2027-02-14",
        status=Status.PUBLISHED, apply_to="this"))
    assert set(run.events.values_list("status", flat=True)) == {Status.PUBLISHED}
    assert not run.events.filter(detached_from_series=True).exists()


def test_a_status_change_with_other_changes_still_reaches_every_date(client, staff, things):
    client.post("/show/add", repeating(things, status=Status.PENDING))
    run = EventSeries.objects.get()
    client.post("/show/next-party-2027-02-13/edit", edit_data(
        things, "next-party-2027-02-13", title="Next Party: Valentine's", starts_at_0="2027-02-13",
        ends_at_0="2027-02-14", status=Status.PUBLISHED, apply_to="this"))
    feb = Event.objects.get(slug="next-party-2027-02-13")
    assert feb.detached_from_series and feb.title == "Next Party: Valentine's"
    assert set(run.events.values_list("status", flat=True)) == {Status.PUBLISHED}
    assert set(run.events.exclude(pk=feb.pk).values_list("title", flat=True)) == {"Next Party"}


def test_a_status_change_leaves_past_dates_alone(client, staff, things):
    client.post("/show/add", repeating(things, status=Status.PENDING))
    run = EventSeries.objects.get()
    jan = run.events.get(series_date=date(2027, 1, 9))
    jan.starts_at, jan.ends_at = timezone.now() - timedelta(days=2), timezone.now() - timedelta(days=1)  # over
    jan.save()
    client.post("/show/next-party-2027-02-13/edit", edit_data(
        things, "next-party-2027-02-13", starts_at_0="2027-02-13", ends_at_0="2027-02-14",
        status=Status.PUBLISHED, apply_to="this"))
    jan.refresh_from_db()
    assert jan.status == Status.PENDING
    assert set(run.events.exclude(pk=jan.pk).values_list("status", flat=True)) == {Status.PUBLISHED}
