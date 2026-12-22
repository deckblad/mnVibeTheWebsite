"""The My Feed email: the Notifications choice, when it goes (Mondays from 4am; Monthly the first Monday), what it
lists (new since the last one, at most 6 a section), and unsubscribing without logging in."""

import datetime

import pytest
from django.core import mail
from django.utils import timezone

from mnvibe.accounts import digest
from mnvibe.accounts.models import Notifications
from mnvibe.core.models import Status
from mnvibe.directory.models import Artist, Venue
from mnvibe.releases.models import Release

from .helpers import member, show

pytestmark = pytest.mark.django_db
PUBLISHED = Status.PUBLISHED
#: Mondays at 5am Central: Dec 7 2026 is the month's first Monday, Dec 14 isn't.
FIRST_MONDAY = timezone.make_aware(datetime.datetime(2026, 12, 7, 5))
LATER_MONDAY = timezone.make_aware(datetime.datetime(2026, 12, 14, 5))


def fan_of(venue, choice=Notifications.Feed.WEEKLY, name="fan"):
    from mnvibe.accounts import following

    fan = member(name)
    following.set_following(fan, "venue", venue, True)
    Notifications.objects.create(user=fan, my_feed=choice)
    return fan


@pytest.fixture
def run(django_capture_on_commit_callbacks):
    def send(now):
        with django_capture_on_commit_callbacks(execute=True):
            return digest.send_all(now=now)
    return send


def test_notifications_choice_starts_off_and_comes_first(client):
    fan = member("fan")
    assert fan.notifications.my_feed == Notifications.Feed.OFF
    client.force_login(fan)
    page = client.get("/account/settings/notifications").content.decode()
    assert page.index("My Feed") < page.index("Roles") and "Emails sent weekly on Monday or monthly on the first Monday." in page
    for value in ("weekly", "monthly", "off"):
        assert f'value="{value}"' in page
    client.post("/account/settings/notifications", {"my_feed": "monthly", "role_changes": "on"})
    assert Notifications.objects.get(user=fan).my_feed == "monthly"


def test_sent_on_mondays_from_4am_once_and_only_whats_new(run):
    venue = Venue.objects.create(title="The Warehouse", status=PUBLISHED)
    first = show("First Night", venue=venue)
    first.published_at = LATER_MONDAY - datetime.timedelta(days=2)  # announced before the emails below
    first.save()
    fan = fan_of(venue)
    assert run(LATER_MONDAY.replace(hour=3)) == 0  # before 4am
    assert run(LATER_MONDAY) == 1 and run(LATER_MONDAY.replace(hour=9)) == 0  # once that week
    assert run(LATER_MONDAY + datetime.timedelta(days=1)) == 0
    email = mail.outbox[-1]
    assert email.to == [fan.email] and email.subject == "mnVibe My Feed: 1 new this week"
    html = email.alternatives[0][0]
    assert "First Night" in html and "Upcoming Shows" in html and "Here's a quick rundown" in html
    assert email.extra_headers["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    assert email.extra_headers["List-Unsubscribe"].startswith("<http") and "First Night" in email.body
    # The next Monday: nothing new, no email; then only what was announced since.
    next_monday = LATER_MONDAY + datetime.timedelta(days=7)
    assert run(next_monday) == 0
    later = show("Second Night", venue=venue)
    later.published_at = next_monday + datetime.timedelta(days=1)
    later.save()
    assert run(next_monday + datetime.timedelta(days=7)) == 1
    html = mail.outbox[-1].alternatives[0][0]
    assert "Second Night" in html and "First Night" not in html


def test_at_most_the_hourly_number_then_the_rest_later_that_week(run):
    from mnvibe.core.models import site_settings

    settings = site_settings()
    settings.my_feed_per_hour = 2
    settings.save()
    venue = Venue.objects.create(title="The Warehouse", status=PUBLISHED)
    show("First Night", venue=venue)
    for n in range(5):
        fan_of(venue, name=f"fan{n}")
    assert run(LATER_MONDAY) == 2 and run(LATER_MONDAY + datetime.timedelta(minutes=30)) == 0  # the hour is full
    assert run(LATER_MONDAY + datetime.timedelta(hours=1, minutes=1)) == 2
    assert run(LATER_MONDAY + datetime.timedelta(days=1)) == 1  # the last one on Tuesday
    assert len(mail.outbox) == 5 and len({m.to[0] for m in mail.outbox}) == 5


def test_monthly_only_on_the_first_monday(run):
    venue = Venue.objects.create(title="The Warehouse", status=PUBLISHED)
    show("First Night", venue=venue)
    fan_of(venue, Notifications.Feed.MONTHLY)
    fan_of(venue, Notifications.Feed.OFF, name="quiet")
    assert run(LATER_MONDAY) == 0
    assert run(FIRST_MONDAY) == 1 and mail.outbox[-1].subject == "mnVibe My Feed: 1 new this month"


def test_at_most_six_of_each_kind_then_see_all(run):
    venue = Venue.objects.create(title="The Warehouse", status=PUBLISHED)
    artist = Artist.objects.create(title="DJ Blue", status=PUBLISHED)
    for n in range(8):
        show(f"Night {n}", days=n + 1, venue=venue)
    mix = Release.objects.create(title="Blue Mix", kind=Release.Kind.PERFORMANCE, status=PUBLISHED)
    mix.artists.add(artist)
    fan = fan_of(venue)
    from mnvibe.accounts import following

    following.set_following(fan, "artist", artist, True)
    items, more = digest.choose(fan)
    assert more and [i.title for i in items if hasattr(i, "venue")] == [f"Night {n}" for n in range(6)]  # the soonest
    assert run(LATER_MONDAY) == 1
    html = mail.outbox[-1].alternatives[0][0]
    assert "Night 5" in html and "Night 6" not in html and "Blue Mix" in html and "See all on My Feed" in html
    assert "[all shows]" in html and "[all performances]" in html and 'src="http' in html


def test_unsubscribe_without_logging_in(client):
    fan = member("fan")
    Notifications.objects.create(user=fan, my_feed=Notifications.Feed.WEEKLY)
    link = digest.unsubscribe_url(fan).split("://", 1)[1].split("/", 1)[1]
    page = client.get("/" + link).content.decode()
    assert "Stop My Feed emails?" in page
    assert Notifications.objects.get(user=fan).my_feed == "weekly"  # opening it changes nothing
    client.post("/" + link, {"List-Unsubscribe": "One-Click"})  # an email program's own button: no form, no log-in
    assert Notifications.objects.get(user=fan).my_feed == "off"
    assert client.get("/feed/unsubscribe/1:forged:abc").status_code == 404
