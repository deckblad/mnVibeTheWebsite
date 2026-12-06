"""Public pages: they load, show only published content, keep legacy URL
shapes, and list things in the right order."""

from datetime import timedelta

import pytest
from django.utils import timezone

from mnvibe.articles.models import Article
from mnvibe.core.models import Genre, Status
from mnvibe.directory.models import Artist, Label, Promoter, Venue
from mnvibe.events.models import Event, LineupSlot, Presenter
from mnvibe.releases.models import Release, ReleaseCredit

pytestmark = pytest.mark.django_db

PUBLISHED = Status.PUBLISHED


@pytest.fixture
def site():
    now = timezone.now()
    techno = Genre.objects.create(name="Techno")
    house = Genre.objects.create(name="House")
    venue = Venue.objects.create(title="Black Hart", status=PUBLISHED, street="1415 University Ave W", city="St Paul", postal_code="55104")
    artist = Artist.objects.create(title="DJ Blue Funk", status=PUBLISHED)
    other = Artist.objects.create(title="~~", status=PUBLISHED)
    promoter = Promoter.objects.create(title="Jumpsuit", status=PUBLISHED)
    label = Label.objects.create(title="Æther Sound", status=PUBLISHED)

    upcoming = Event.objects.create(title="Next Party", status=PUBLISHED, venue=venue,
                                    starts_at=now + timedelta(days=3), ends_at=now + timedelta(days=3, hours=5))
    upcoming.genres.add(techno)
    LineupSlot.objects.create(event=upcoming, artist=artist)
    Presenter.objects.create(event=upcoming, promoter=promoter)
    tonight = Event.objects.create(title="On Now", status=PUBLISHED, venue=venue,
                                   starts_at=now - timedelta(hours=1), ends_at=now + timedelta(hours=3))
    tonight.genres.add(house)
    past = Event.objects.create(title="Last Party", status=PUBLISHED, venue=venue,
                                starts_at=now - timedelta(days=30), ends_at=now - timedelta(days=30) + timedelta(hours=5))
    Presenter.objects.create(event=past, label=label)
    draft = Event.objects.create(title="Secret Draft", status=Status.DRAFT, starts_at=now + timedelta(days=5))

    mix = Release.objects.create(title="Live at Communion", status=PUBLISHED, kind=Release.Kind.PERFORMANCE,
                                 embed_url="https://soundcloud.com/someone/live-at-communion")
    ReleaseCredit.objects.create(release=mix, artist=artist)
    record = Release.objects.create(title="Number Nine", status=PUBLISHED, kind=Release.Kind.RELEASE, label=label)
    record.genres.add(house)
    article = Article.objects.create(title="The State of Things", status=PUBLISHED, body="<p>Hello</p>")
    return locals()


@pytest.mark.parametrize("url", [
    "/", "/shows", "/shows_upcoming", "/shows-just-announced", "/shows-past",
    "/mixes", "/releases", "/articles", "/artists", "/artists/d", "/artists/%23",
    "/venues", "/promoters", "/labels", "/search", "/search?keys=party",
])
def test_lists_load(client, site, url):
    assert client.get(url).status_code == 200


def test_detail_pages_load(client, site):
    s = site
    for obj in (s["upcoming"], s["venue"], s["artist"], s["promoter"], s["label"], s["mix"], s["record"], s["article"]):
        assert client.get(obj.get_absolute_url()).status_code == 200, obj
    for url in (f"/artist/{s['artist'].slug}/releases", f"/artist/{s['artist'].slug}/artist-shows",
                f"/venue/{s['venue'].slug}/venue-shows", f"/promoter/{s['promoter'].slug}/promoter-shows",
                f"/label/{s['label'].slug}/releases", f"/label/{s['label'].slug}/label-shows",
                f"/genre/{s['techno'].slug}"):
        assert client.get(url).status_code == 200, url


def test_unpublished_is_404(client, site):
    assert client.get(site["draft"].get_absolute_url()).status_code == 404
    assert b"Secret Draft" not in client.get("/shows").content
    assert b"Secret Draft" not in client.get("/search?keys=secret").content


def test_upcoming_includes_shows_still_on_and_excludes_past(client, site):
    html = client.get("/shows_upcoming").content.decode()
    assert "On Now" in html and "Next Party" in html and "Last Party" not in html
    assert html.index("On Now") < html.index("Next Party")  # soonest first
    assert "Last Party" in client.get("/shows-past").content.decode()


def test_genre_filter(client, site):
    html = client.get("/shows_upcoming?genre=techno").content.decode()
    assert "Next Party" in html and "On Now" not in html


def test_show_detail_order(client, site):
    html = client.get(site["upcoming"].get_absolute_url()).content.decode()
    order = ["<h1>Next Party", "<dt>Presented by</dt>", "<dt>When</dt>", "<dt>Where</dt>", "</dl>",
             'class="genres"', "<h2>Lineup</h2>"]
    positions = [html.index(marker) for marker in order]
    assert positions == sorted(positions)
    assert "<span>Genre:</span>" in html and "<h2>Genres</h2>" not in html  # one genre


def test_entry_pages_list_their_shows_and_releases(client, site):
    s = site
    assert "Next Party" in client.get(s["artist"].get_absolute_url()).content.decode()  # in the lineup
    assert "Live at Communion" in client.get(s["artist"].get_absolute_url()).content.decode()
    assert "Next Party" in client.get(s["promoter"].get_absolute_url()).content.decode()
    label_page = client.get(s["label"].get_absolute_url()).content.decode()
    assert "Number Nine" in label_page  # released
    assert "Last Party" not in label_page  # past shows are behind "More shows"
    assert "Upcoming Shows" not in label_page and ">More shows</a>" in label_page  # no empty list
    assert "Last Party" in client.get(f"/label/{s['label'].slug}/label-shows").content.decode()
    artist_page = client.get(s["artist"].get_absolute_url()).content.decode()
    assert artist_page.index("<h2>Upcoming Shows</h2>") < artist_page.index("<h2>Releases</h2>")


def test_paging_counts_from_one(client, site):
    assert client.get("/shows-past?page=1").status_code == 200
    assert client.get("/shows-past?page=2").status_code == 404  # only one page of past shows
    for bad in ("0", "-1", "x"):
        assert client.get(f"/shows-past?page={bad}").status_code == 404


def test_legacy_search_redirect(client):
    response = client.get("/search/node?keys=house")
    assert response.status_code == 301 and response["Location"] == "/search?keys=house"


def test_az_other_bucket_is_hash(client, site):
    html = client.get("/artists").content.decode()
    assert 'href="/artists/%23"' in html and ">#</a>" in html
    assert "~~" in client.get("/artists/%23").content.decode()
    for old in ("/artists/~", "/artists/7"):  # the old site's URLs for it
        legacy = client.get(old)
        assert legacy.status_code == 301 and legacy["Location"] == "/artists/%23"


def test_az_digits_file_under_hash(client, site):
    from mnvibe.directory.models import Artist

    Artist.objects.create(title="747", status=PUBLISHED)
    html = client.get("/artists").content.decode()
    assert ">7</a>" not in html  # no per-digit letter in the glossary
    page = client.get("/artists/%23").content.decode()
    assert "747" in page and "~~" in page


def test_home_has_shows_performances_releases_and_stuff(client, site):
    html = client.get("/").content.decode()
    order = ["<h2>Shows</h2>", "<h2>Performances</h2>", "<h2>Releases</h2>", "<h2>Stuff</h2>", "The State of Things"]
    positions = [html.index(marker) for marker in order]
    assert positions == sorted(positions)
    assert "img/logo" in html


def test_shows_are_grouped_by_the_day_they_start(client, site):
    """Home and Shows: a heading per day with shows (Sat Dec 5th), then that day's shows."""
    from mnvibe.core import formatting

    for url in ("/", "/shows", "/shows_upcoming"):
        html = client.get(url).content.decode()
        heading = formatting.day_heading(site["upcoming"].starts_at)
        assert f">{heading}</time><span class=\"day-rule\"" in html, url
        assert html.index(heading) < html.index("Next Party")
    assert 'class="day-heading"' not in client.get("/shows-just-announced").content.decode()


def test_show_lists_give_start_time_and_length(client, site):
    """Day-grouped lists: start time and length; other lists add the date."""
    from mnvibe.core import formatting

    start = site["upcoming"].starts_at
    timed = f"{formatting.short_time(start)}, 5 hours"
    dated = f"{formatting.short_datetime(start)}, 5 hours"
    assert f"When: {timed}" in client.get("/shows").content.decode()
    assert "Where: <a" in client.get("/shows").content.decode()
    assert dated not in client.get("/shows").content.decode()
    assert dated in client.get("/shows-just-announced").content.decode()


def test_start_and_length_wording():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from mnvibe.core.formatting import start_and_length

    tz = ZoneInfo("America/Chicago")
    s = datetime(2026, 12, 12, 22, 0, tzinfo=tz)
    assert start_and_length(s, s + timedelta(hours=1)) == "10pm, 1 hour"
    assert start_and_length(s, s + timedelta(hours=5, minutes=20)) == "10pm, 5.5 hours"
    assert start_and_length(s, s + timedelta(minutes=10)) == "10pm, 0.5 hours"
    assert start_and_length(s, None) == "10pm"
    assert start_and_length(s, None, with_date=True) == "Sat, Dec 12th 2026, 10pm"
    assert start_and_length(None, None) == ""
    # A day or longer: full dates and times.
    assert start_and_length(s, s + timedelta(days=1)) == "Sat, Dec 12th 2026, 10pm - Sun, Dec 13th 2026, 10pm"


def test_dates_have_suffixes():
    from datetime import date

    from mnvibe.core.formatting import day_heading, ordinal

    assert [ordinal(n) for n in (1, 2, 3, 4, 11, 12, 13, 21, 22, 23, 31)] == [
        "1st", "2nd", "3rd", "4th", "11th", "12th", "13th", "21st", "22nd", "23rd", "31st"]
    assert day_heading(date(2026, 12, 5), today=date(2026, 12, 1)) == "Sat Dec 5th"
    assert day_heading(date(2025, 12, 5), today=date(2026, 12, 1)) == "Fri Dec 5th 2025"


def test_empty_space_is_trimmed_from_descriptions_and_summaries(client):
    from mnvibe.articles.models import Article
    from mnvibe.events.models import Event

    event = Event.objects.create(title="Gap", status=PUBLISHED, body="<p>&nbsp;</p><p>One</p><p>&nbsp;</p><p>Two</p><p><br></p>")
    assert event.body == "<p>One</p><p>&nbsp;</p><p>Two</p>"  # the gap in the middle stays
    article = Article.objects.create(title="Gap", status=PUBLISHED, summary="<p> </p><p>Hi<script>x()</script></p>")
    assert article.summary == "<p>Hi</p>"


def test_shows_has_upcoming_just_announced_and_past_tabs(client, site):
    for url, current, title in (("/shows", "Upcoming", "Shows"), ("/shows_upcoming", "Upcoming", "Upcoming Shows"),
                                ("/shows-just-announced", "Just Announced", "Just Announced"),
                                ("/shows-past", "Past", "Past Shows")):
        html = client.get(url).content.decode()
        tabs = html.split('<nav aria-label="Shows">')[1].split("</nav>")[0]
        assert tabs.index(">Upcoming<") < tabs.index(">Just Announced<") < tabs.index(">Past<")
        assert f'aria-current="page">{current}</a>' in tabs and tabs.count("aria-current") == 1
        assert html.index("<h1>Shows</h1>") < html.index('<nav aria-label="Shows">') < html.index(f"<h2>{current}")
        assert f"<title>{title} | mnVibe</title>" in html
    assert 'href="/shows"' in client.get("/shows-past").content.decode().split('<nav aria-label="Shows">')[1]
    assert "Last Party" in client.get("/shows-past").content.decode()
    assert "Last Party" not in client.get("/shows").content.decode()


def test_the_filter_panel_narrows_shows_by_dates_and_genres(client, site):
    from django.utils import timezone

    day = timezone.localtime(site["upcoming"].starts_at).date()
    html = client.get("/shows").content.decode()
    assert "<summary>Filter</summary>" in html and 'name="from"' in html and 'name="to"' in html
    assert "<details class=\"list-filter\">" in html  # closed until a filter is used
    narrowed = client.get(f"/shows?from={day}&to={day}").content.decode()
    assert "Next Party" in narrowed and "On Now" not in narrowed
    assert '<details class="list-filter" open>' in narrowed and f'value="{day}"' in narrowed
    assert "Next Party" not in client.get(f"/shows?to={day - timezone.timedelta(days=1)}").content.decode()
    assert "Last Party" in client.get("/shows-past?from=2000-01-01").content.decode()  # every tab has it
    assert client.get("/shows?from=not-a-date").status_code == 200  # ignored


def test_pager_links_to_nearby_and_end_pages(client, site):
    from types import SimpleNamespace

    from mnvibe.core.templatetags.mnvibe import page_numbers

    def numbers(current, last):
        return page_numbers(SimpleNamespace(number=current, paginator=SimpleNamespace(num_pages=last)))

    assert numbers(1, 3) == [1, 2, 3]
    assert numbers(1, 131) == [1, 2, 3, None, 131]
    assert numbers(6, 131) == [1, None, 4, 5, 6, 7, 8, None, 131]
    assert numbers(131, 131) == [1, None, 129, 130, 131]


def test_a_hint_points_to_the_other_tab_when_the_dates_belong_there(client, site):
    from django.utils import timezone

    today = timezone.localdate()
    earlier, later = today - timezone.timedelta(days=30), today + timezone.timedelta(days=30)
    html = client.get(f"/shows?from={earlier}&genre=techno").content.decode()
    assert 'class="hint"' in html and f'href="/shows-past?from={earlier}&amp;genre=techno">Past shows</a>' in html
    html = client.get(f"/shows-past?to={later}").content.decode()
    assert 'class="hint"' in html and f'href="/shows?to={later}">Upcoming shows</a>' in html
    for url in (f"/shows?from={today}", f"/shows-past?to={today}", "/shows", f"/shows-just-announced?from={earlier}"):
        assert 'class="hint"' not in client.get(url).content.decode(), url


def test_genres_are_labelled_genre_or_genres(client, site):
    show = site["upcoming"]
    assert "<span>Genre:</span>" in client.get(show.get_absolute_url()).content.decode()
    show.genres.add(site["house"])
    assert "<span>Genres:</span>" in client.get(show.get_absolute_url()).content.decode()
    rows = client.get("/shows").content.decode()
    assert "<span>Genres:</span>" in rows and "<span>Genre:</span>" in rows  # Next Party has two, On Now one
    assert "Genre(s)" not in rows


def test_audio_page_order(client, site):
    mix = site["mix"]
    mix.label, mix.body, mix.cover = site["label"], "<p>Recorded live.</p>", "covers/c.jpg"
    mix.save()
    mix.genres.add(site["house"])
    html = client.get(mix.get_absolute_url()).content.decode()
    order = ["<h1>Live at Communion", 'class="split-side"', "<iframe", "<dt>Label</dt>", 'class="genres"',
             '<div class="prose"><p>Recorded live.']
    positions = [html.index(marker) for marker in order]
    assert positions == sorted(positions)
    assert "<h2>About</h2>" not in html


def test_artist_pages_list_past_shows_beside_upcoming_ones(client, site):
    LineupSlot.objects.create(event=site["past"], artist=site["artist"])
    html = client.get(site["artist"].get_absolute_url()).content.decode()
    assert 'class="columns"' in html
    assert html.index("<h2>Upcoming Shows</h2>") < html.index("Next Party") < html.index("<h2>Past Shows</h2>") \
        < html.index("Last Party") < html.index("<h2>Releases</h2>")
    assert ">More shows</a>" not in html  # both shows are on the page
    other = client.get(site["other"].get_absolute_url()).content.decode()
    assert "Upcoming Shows" not in other and "Past Shows" not in other  # empty lists are left out


def test_an_empty_show_list_is_left_out(client, site):
    """Only past shows: just the Past Shows list, full width, with no empty Upcoming Shows."""
    LineupSlot.objects.create(event=site["past"], artist=site["other"])
    html = client.get(site["other"].get_absolute_url()).content.decode()
    assert "<h2>Past Shows</h2>" in html and "Last Party" in html
    assert "Upcoming Shows" not in html and 'class="columns"' not in html and "No past shows." not in html


def test_venue_pages_list_past_shows_too(client, site):
    html = client.get(site["venue"].get_absolute_url()).content.decode()
    assert 'class="columns"' in html
    assert html.index("<h2>Upcoming Shows</h2>") < html.index("<h2>Past Shows</h2>") < html.index("Last Party")


def test_the_main_picture_comes_first_in_text_order(client, site):
    artist = site["artist"]
    artist.image, artist.body = "artists/a.jpg", "<p>Plays records.</p>"
    artist.save()
    html = client.get(artist.get_absolute_url()).content.decode()
    assert html.index('class="hero"') < html.index("<p>Plays records.")
    mix = site["mix"]
    mix.cover = "covers/c.jpg"
    mix.save()
    html = client.get(mix.get_absolute_url()).content.decode()
    assert html.index('class="split-side"') < html.index("<iframe")


def test_show_page_genres_lineup_and_description_follow_the_facts(client, site):
    event = site["upcoming"]
    event.body = "<p>Bring earplugs.</p>"
    event.save()
    html = client.get(event.get_absolute_url()).content.decode()
    order = ['class="intro-text"', "</dl>", 'class="genres"', '<ul class="plain lineup">',
             '<div class="prose"><p>Bring earplugs.']
    positions = [html.index(marker) for marker in order]
    assert positions == sorted(positions)
    assert "<h2>About</h2>" not in html
    assert f'<a href="{site["artist"].get_absolute_url()}"><span class="thumb no-picture"></span> <span class="name">DJ Blue Funk</span></a>' in html


def test_show_rows_put_presented_by_above_the_date(client, site):
    html = client.get("/shows").content.decode()
    row = html[html.index(">Next Party<"):]
    row = row[:row.index("</article>")]
    assert row.index("Presented by: ") < row.index("5 hours")
    assert "Promoter:" not in html


def test_error_pages_match_the_site(client, rf):
    from django.views.defaults import server_error

    page = client.get("/no-such-page")
    assert page.status_code == 404
    html = page.content.decode()
    assert "<h1>Page Not Found</h1>" in html and 'class="error-search"' in html and "css/site.css" in html

    # The 500 page renders without the request context, so it can't rely on context processors.
    html = server_error(rf.get("/")).content.decode()
    assert "<h1>Something Went Wrong</h1>" in html and "css/site.css" in html


def test_links_sit_beside_a_picture_when_there_is_no_description(client):
    """Entry pages: with a picture and no description the links fill the column beside it;
    otherwise they follow the description."""
    def intro_and_rest(entry):
        html = client.get(entry.get_absolute_url()).content.decode()
        intro = html.split('<div class="intro">')[1].split("</div>\n")[0]
        return intro, html

    bare = Artist.objects.create(title="Pictured", status=PUBLISHED, image="2026-12/p.jpg")
    bare.links.create(url="https://example.com/pictured")
    intro, html = intro_and_rest(bare)
    assert "<h2>Links</h2>" in intro and html.count("<h2>Links</h2>") == 1

    told = Artist.objects.create(title="Described", status=PUBLISHED, image="2026-12/d.jpg", body="<p>Plays records.</p>")
    told.links.create(url="https://example.com/described")
    intro, html = intro_and_rest(told)
    assert "<h2>Links</h2>" not in intro and html.count("<h2>Links</h2>") == 1
    assert html.index("Plays records.") < html.index("<h2>Links</h2>")

    plain = Venue.objects.create(title="No Picture", status=PUBLISHED)
    plain.links.create(url="https://example.com/venue")
    assert client.get(plain.get_absolute_url()).content.decode().count("<h2>Links</h2>") == 1


def test_cancelled_shows_are_marked_in_lists_and_on_their_page(client, site):
    event = site["upcoming"]
    event.cancelled = True
    event.save()
    row = client.get("/shows").content.decode()
    row = row[row.rindex('<article', 0, row.index(">Next Party<")):]
    row = row[:row.index("</article>")]
    assert 'class="row cancelled"' in row and "When: <s>" in row
    # The badge sits on its own line straight under the title.
    assert '</a></h4>\n  <p><strong class="badge-cancelled">Cancelled</strong></p>' in row
    page = client.get(event.get_absolute_url()).content.decode()
    assert '<p class="notice cancelled-notice"><strong class="badge-cancelled">Cancelled</strong>' in page
    assert "<s>" in page.split("<dt>When</dt>")[1].split("</dd>")[0]


def test_day_headings_end_in_a_glyph_for_the_weekday(client, site):
    from datetime import date

    from mnvibe.core.templatetags.mnvibe import day_glyph

    html = client.get("/shows").content.decode()
    assert 'class="day-rule" aria-hidden="true"' in html and 'class="day-glyph" aria-hidden="true"' in html
    assert "+ END OF LIST +" in html
    # Each day of the week has its own mark, and the same day always gets the same one.
    week = [day_glyph(date(2026, 12, 7 + n)) for n in range(7)]  # Mon Dec 7th to Sun Dec 13th
    assert len(set(week)) == 7
    assert day_glyph(date(2026, 12, 12)) == day_glyph(date(2026, 12, 19))
    assert day_glyph(None) == ""


def test_rows_show_the_database_id_and_a_placeholder_without_a_picture(client, site):
    html = client.get("/shows").content.decode()
    row = html[html.rindex("<article", 0, html.index(">Next Party<")):]
    row = row[:row.index("</article>")]
    assert f'<span class="row-id" aria-hidden="true">#{site["upcoming"].pk:06d}</span>' in row
    assert '<span class="row-thumb placeholder" aria-hidden="true"></span>' in row


def test_shows_heading_counts_the_shows(client, site):
    html = client.get("/shows").content.decode()
    assert '<span class="count" aria-hidden="true">[2 SHOWS]</span>' in html


def test_header_shows_the_running_version(client, site, settings):
    settings.APP_VERSION = "v1.0.1"
    html = client.get("/").content.decode()
    assert '<p class="sys-id" aria-hidden="true">44.9696°N 93.2474°W<br>MPLS — STP<br>SYS.MNV/1.0.1</p>' in html
