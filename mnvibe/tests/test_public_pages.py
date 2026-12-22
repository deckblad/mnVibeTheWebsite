"""Public pages: they load, show only published content, keep legacy URL
shapes, and list things in the right order."""
import json
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.utils import timezone

from mnvibe.articles.models import Article
from mnvibe.core.models import Genre, Status
from mnvibe.directory.models import Artist, Label, Promoter, Venue
from mnvibe.events.models import Event, EventSeries, LineupSlot, Presenter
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


def shows_on(day):
    """The shows page from a day on."""
    return f"/shows?year={day.year}&month={day.month}&day={day.day}"


def week_of(show):
    """The shows page from the day a show starts."""
    return shows_on(timezone.localtime(show.starts_at).date())


def calendar_show(title, starts, hours=4, **more):
    """A published show starting at a local time given as "2026-12-19 22:00"."""
    start = timezone.make_aware(datetime.fromisoformat(starts))
    return Event.objects.create(title=title, status=PUBLISHED, starts_at=start, ends_at=start + timedelta(hours=hours), **more)


@pytest.fixture
def tuesday(monkeypatch):
    """Now is noon on Tuesday, December 15th, 2026."""
    now = timezone.make_aware(datetime(2026, 12, 15, 12))
    monkeypatch.setattr(timezone, "now", lambda: now)


@pytest.mark.parametrize("url", [  # the other lists load in test_lists_sit_in_a_content_card and the tests below
    "/artists/d", "/venues", "/promoters", "/labels", "/search",
])
def test_lists_load(client, site, url):
    assert client.get(url).status_code == 200


def test_detail_pages_load(client, site):
    """The pages no other test opens."""
    s = site
    for url in (f"/promoter/{s['promoter'].slug}/promoter-shows", f"/label/{s['label'].slug}/releases"):
        assert client.get(url).status_code == 200, url


@pytest.mark.parametrize("url", [
    "/shows", "/media", "/articles", "/network", "/artists", "/search?keys=party",
])
def test_lists_sit_in_a_content_card(client, site, url):
    html = client.get(url).content.decode()
    assert html.count('class="content-card"') == 1 and html.index('class="content-card"') < html.index("</h1>"), url


@pytest.mark.parametrize("url, title", [
    ("/shows", "Shows"), ("/media", "Media"),
    ("/articles", "All the Stuff"), ("/network", "Network"),
])
def test_main_menu_pages_show_their_title(client, site, url, title):
    html = client.get(url).content.decode()
    card = html.split('<main id="main">')[1].lstrip()
    assert card.startswith('<div class="content-card">\n')
    # Stuff's title has its RSS and Follow buttons beside it, in one line with it.
    assert card.split("\n", 1)[1].removeprefix('<div class="item-title">').startswith(f"<h1>{title}</h1>"), url


def test_home_keeps_its_title_for_screen_readers_only(client, site):
    """The home page's title is for screen readers only and takes no room: every page's first card starts the same
    distance under the header (main's padding)."""
    html = client.get("/").content.decode()
    assert html.split('<main id="main">')[1].lstrip().startswith('<h1 class="visually-hidden">mnVibe</h1>')
    css = (Path(settings.BASE_DIR) / "mnvibe/core/static/css/site.css").read_text()
    assert "\nh1 { margin: 0 0 0.5rem; }" in css and "article > h1 {" not in css


def test_an_empty_card_is_not_shown(client):
    """A directory page with no picture, bio or links: its intro card holds just the title (a card left empty
    isn't shown)."""
    bare = Artist.objects.create(title="Bare Act", status=Status.PUBLISHED, index_letter="B")
    html = client.get(bare.get_absolute_url()).content.decode()
    card = html.split('<div class="content-card">')[1]
    assert card.lstrip().startswith('<div class="item-title"><h1>Bare Act</h1>')
    assert card.split("</h1>")[1].split("</div>", 2)[1].strip() == ""
    css = (Path(settings.BASE_DIR) / "mnvibe/core/static/css/site.css").read_text()
    assert ".content-card:not(:has(*)) { display: none; }" in css


def test_detail_pages_sit_in_content_cards(client, site):
    """The title at the top of the card, the rest in it too. Directory pages: the intro, then each of Shows and
    Releases, in its own."""
    s = site
    for obj in (s["upcoming"], s["mix"], s["record"], s["article"]):
        html = client.get(obj.get_absolute_url()).content.decode()
        assert html.count("content-card") == 1 and html.index("content-card") < html.index("</h1>"), obj
    html = client.get(s["venue"].get_absolute_url()).content.decode()
    assert html.index('<div class="content-card">') < html.index("</h1>") < html.index("Address")
    assert html.index("Address") < html.index('<section class="content-card">') < html.index("<h2>Shows</h2>")
    for url in (f"/genre/{s['techno'].slug}", f"/venue/{s['venue'].slug}/venue-shows"):
        assert client.get(url).content.decode().count('class="content-card"') == 1, url


def test_unpublished_is_404(client, site):
    assert client.get(site["draft"].get_absolute_url()).status_code == 404
    assert b"Secret Draft" not in client.get(week_of(site["draft"])).content
    assert b"Secret Draft" not in client.get("/search?keys=secret").content


def test_upcoming_includes_shows_still_on_and_excludes_past(client, site):
    assert [show.title for show in Event.objects.upcoming()] == ["On Now", "Next Party"]  # soonest first


def test_show_detail_order(client, site):
    html = client.get(site["upcoming"].get_absolute_url()).content.decode()
    order = ["<h1>Next Party", '<section class="block">', "<h2>Info</h2>", '<div class="panel">', '<span class="visually-hidden">When</span>', '<span class="visually-hidden">Where</span>',
             '<span class="visually-hidden">Genre</span>', '<span class="visually-hidden">Presented by</span>', "</dl>", '<section class="block lineup-panel">', "<h2>Lineup</h2>"]
    positions = [html.index(marker) for marker in order]
    assert positions == sorted(positions)
    assert "<h2>Genres</h2>" not in html  # one genre, listed with the facts


def test_show_detail_gives_a_short_show_its_start_and_length(client, site):
    """Under a day long: the start date and time and how many hours, as in the lists."""
    from mnvibe.core import formatting

    event = site["upcoming"]
    html = client.get(event.get_absolute_url()).content.decode()
    assert f"{formatting.short_datetime(event.starts_at)}, 5 hours</time>" in html


def test_show_detail_makes_the_price_icon_the_tickets_button(client, site):
    event = site["upcoming"]
    event.tickets_url = "https://example.com/tickets"
    event.save()
    html = client.get(event.get_absolute_url()).content.decode()
    assert '<span class="visually-hidden">Price</span>' in html and '<span class="visually-hidden">Tickets</span>' not in html
    assert '<a class="button fact-button" href="https://example.com/tickets" target="_blank" rel="noopener" title="Get tickets">' in html
    assert '<span class="visually-hidden">Get tickets</span></a>' in html and ">Get tickets</a></dd>" not in html


def test_show_detail_makes_the_venue_icon_a_map_button(client, site):
    """The Where icon links to Google Maps; with a map key it carries the embed for js/map-dialog.js."""
    venue = site["venue"]
    venue.street, venue.city = "1 Main St", "St Paul"
    venue.save()
    html = client.get(site["upcoming"].get_absolute_url()).content.decode()
    assert '<a class="button fact-button" href="https://www.google.com/maps/search/?api=1&amp;query=1+Main+St+St+Paul' in html
    assert '<span class="visually-hidden">Map</span></a>' in html


def test_show_detail_puts_the_age_with_the_price(client, site):
    event = site["upcoming"]
    event.age_limit = "21"
    event.save()
    html = client.get(event.get_absolute_url()).content.decode()
    assert f"<dd>{event.get_age_limit_display()}</dd>" in html
    assert '<span class="visually-hidden">Age</span>' not in html  # no row of its own


def test_detail_page_pictures_open_full_size(client, site, media):
    from .helpers import png

    event = site["upcoming"]
    event.flyer = png()
    event.flyer_alt = "Purple flyer"
    event.save()
    html = client.get(event.get_absolute_url()).content.decode()
    assert f'<a href="{event.flyer.url}" class="hero zoom' in html and "data-zoom>" in html
    assert 'alt="Purple flyer"' in html and "js/picture-zoom.js" in html
    for key, field in (("artist", "image"), ("venue", "image"), ("record", "cover"), ("article", "image")):
        obj = site[key]
        setattr(obj, field, png(f"{key}.png"))
        obj.save()
        assert f'<a href="{getattr(obj, field).url}" class="hero zoom' in client.get(obj.get_absolute_url()).content.decode(), key
    # the home page's featured picture links to its article instead
    site["article"].featured = True
    site["article"].save()
    home = client.get("/").content.decode()
    assert site["article"].image.name in home and "data-zoom" not in home


def test_entry_pages_list_their_shows_and_releases(client, site):
    s = site
    assert "Next Party" in client.get(s["artist"].get_absolute_url()).content.decode()  # in the lineup
    assert "Live at Communion" in client.get(s["artist"].get_absolute_url()).content.decode()
    assert "Next Party" in client.get(s["promoter"].get_absolute_url()).content.decode()
    label_page = client.get(s["label"].get_absolute_url()).content.decode()
    assert "Number Nine" in label_page  # released
    assert "<h2>Shows</h2>" in label_page and "Last Party" in label_page  # past shows too, as on artist pages
    assert "Upcoming Shows" not in label_page and "Past Shows" not in label_page
    assert "Last Party" in client.get(f"/label/{s['label'].slug}/label-shows").content.decode()


def test_entry_pages_list_performances_and_releases_apart(client, site):
    """Artist and label pages: a Performances list and a Releases list, each with its own page of all of them."""
    artist = site["artist"]
    record = Release.objects.create(title="Fresh Cut", status=PUBLISHED, kind=Release.Kind.RELEASE)
    ReleaseCredit.objects.create(release=record, artist=artist)
    html = client.get(artist.get_absolute_url()).content.decode()
    performances = html[html.index("<h2>Performances</h2>"):html.index("<h2>Releases</h2>")]
    releases = html[html.index("<h2>Releases</h2>"):]
    assert "Live at Communion" in performances and "Fresh Cut" not in performances
    assert "Fresh Cut" in releases and "Live at Communion" not in releases
    assert f'href="/artist/{artist.slug}/performances"' in html and f'href="/artist/{artist.slug}/releases"' in html
    every = client.get(f"/artist/{artist.slug}/performances").content.decode()
    assert "Live at Communion" in every and "Fresh Cut" not in every and ": all performances" in every
    assert "Live at Communion" not in client.get(f"/artist/{artist.slug}/releases").content.decode()


def test_paging_counts_from_one(client, site):
    assert client.get("/media?releases_page=1").status_code == 200
    assert client.get("/media?releases_page=2").status_code == 404  # only one page
    for bad in ("0", "-1", "x"):
        assert client.get(f"/media?performances_page={bad}").status_code == 404


def test_legacy_search_redirect(client):
    response = client.get("/search/node?keys=house")
    assert response.status_code == 301 and response["Location"] == "/search?keys=house"


def test_az_other_bucket_is_hash(client, site):
    html = client.get("/artists").content.decode()
    assert 'href="/artists/%23"' in html and ">#</a>" in html
    letters = html.split('aria-label="Artists A to Z">')[1].split("</nav>")[0]
    assert letters.index('<a href="/artists" aria-current="page">All</a>') < letters.index(">#</a>") < letters.index(">B</a>")
    assert '<a href="/artists">All</a>' in client.get("/artists/a").content.decode()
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


def test_home_has_shows_releases_and_performances(client, site):
    """Just Announced, then Releases, then Performances (as on /media); no Stuff list. The sections are h2: the page's
    only h1 is the screen-reader title."""
    html = client.get("/").content.decode()
    order = ["<h2>Shows Just Announced</h2>", "<h2>New Releases</h2>", "<h2>New Performances</h2>"]
    positions = [html.index(marker) for marker in order]
    assert positions == sorted(positions)
    assert "<h2>Stuff</h2>" not in html
    assert html.count("<h1") == 1 and '<h1 class="visually-hidden">mnVibe</h1>' in html
    assert "img/logo" in html


def test_home_leads_with_the_featured_article(client, site):
    """The featured article's summary and "[read more]" sit above Just Announced; none featured (or only an
    unpublished one), no section. Each section is its own content card, with room between them (home-section)."""
    Article.objects.create(title="Draft News", featured=True, summary="<p>Not yet.</p>")
    html = client.get("/").content.decode()
    assert "featured" not in html and "Not yet." not in html and html.count('class="content-card home-section"') == 3
    Article.objects.create(title="Big News", status=PUBLISHED, featured=True, summary="<p>Read all about it.</p>")
    html = client.get("/").content.decode()
    assert '<h2 id="featured-title">Big News</h2>' in html  # plain text: [read more] is the way in
    assert html.count('<section class="featured content-card home-section"') == 1
    assert html.count('class="content-card home-section"') == 3
    css = (Path(settings.BASE_DIR) / "mnvibe/core/static/css/site.css").read_text()
    assert "padding-top: var(--page-gap);" in css and "margin-bottom: var(--page-gap); }" in css  # as far apart as main's top
    assert "home-section:not(:last-child) { margin-bottom" not in css
    assert html.index("Read all about it.") < html.index("[read more]") < html.index("<h2>Shows Just Announced</h2>")
    assert 'href="/article/big-news" aria-label="Read more: Big News">[read more]</a>' in html


def test_content_card_is_rounded_with_an_inset_bevel():
    css = (Path(settings.BASE_DIR) / "mnvibe/core/static/css/site.css").read_text()
    card = css[css.index(".content-card { --fill"):]
    card = card[:card.index("}")]
    assert "border-radius: var(--control-r); clip-path: none;" in card and "box-shadow: inset -2px 2px 0 var(--edge-light)" in card
    assert "border-radius: 10px; clip-path: none;" in css[css.index(".hero { display: block"):]
    assert ".hero > img { display: block; width: 100%; border-radius: 8px; }" in css


def test_title_section_has_a_halftone_band():
    """The page title sits in a band across the top of the content card, on the magenta halftone, which is drawn at
    the band's own size (no viewBox) so a full-width or wrapped title never stretches the dots."""
    static = Path(settings.BASE_DIR) / "mnvibe/core/static"
    css = (static / "css/site.css").read_text()
    band = css[css.index(".content-card > :is(h1, .item-title, .section-head):first-child, .content-card.featured > h2:first-child {"):]
    band = band[:band.index("}")]
    assert 'url("../img/title-halftone.svg") 0 0 / 100% 100% no-repeat, var(--title-bg)' in band
    assert "margin: calc(-1 * var(--gap) - 2px) calc(-1 * var(--gap) - 2px) var(--gap)" in band  # over the card's bevel
    assert "box-shadow: inset -2px 2px 0 var(--title-edge-light), inset 2px 0 0 var(--title-edge-dark)" in band
    assert ".content-card > :is(h1, .item-title):first-child:has(+ nav.tabs) { margin-bottom: 0; }" in css
    svg = (static / "img/title-halftone.svg").read_text()
    assert "viewBox" not in svg and 'patternTransform="rotate(30)"' in svg and "#672d4d" in svg  # magenta dots: 4.5:1 with the orange titles


def test_buttons_and_filter_bars_have_round_ends_not_notches():
    """Only item and section cards are notched; buttons, Prev/Next and the filter bars are 38px with 19px corners."""
    css = (Path(settings.BASE_DIR) / "mnvibe/core/static/css/site.css").read_text(encoding="utf-8")
    assert "--search-h: 38px; --control-h: 38px; --control-r: 19px;" in css
    assert "polygon(8px 0" not in css and "calc(100% - 9px) 0" not in css  # the buttons' and Search's old cut corners
    bars = css[css.index(".list-filter, .cal, .queue-controls { border: 0;"):]
    assert "border-radius: var(--control-r); clip-path: none;" in bars[:bars.index("}")]
    assert "min-height: var(--control-h); padding: 0 calc(1rem + 2px); box-shadow: var(--bevel); }" in css
    assert "background: var(--sunk-edges); border-radius: 5px; }" in css


def test_shows_are_grouped_by_the_day_they_start(client, site):
    """Shows: a heading per day with shows (Sat Dec 5th), then that day's shows."""
    from mnvibe.core import formatting

    html = client.get(week_of(site["upcoming"])).content.decode()
    heading = formatting.day_heading(site["upcoming"].starts_at)
    assert f">{heading}</time><span class=\"day-rule\"" in html
    assert html.index(f">{heading}<") < html.index(">Next Party<")
    assert 'class="day-heading"' not in client.get("/").content.decode()  # Just Announced


def test_show_lists_give_start_time_and_length(client, site):
    """Day-grouped lists: start time and length; other lists add the date."""
    from mnvibe.core import formatting

    start = site["upcoming"].starts_at
    timed = f"{formatting.short_time(start)}, 5 hours"
    dated = f"{formatting.short_datetime(start)}, 5 hours"
    week = client.get(week_of(site["upcoming"])).content.decode()
    assert f"<p>{timed}" in week and dated not in week
    assert dated in client.get("/").content.decode()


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


def test_the_old_lists_addresses_lead_to_shows(client):
    for url in ("/shows_upcoming", "/shows-past", "/shows-just-announced"):
        response = client.get(url + "?genre=techno")
        assert response.status_code == 301 and response["Location"] == "/shows?genre=techno"


def test_weeks_start_on_monday():
    from mnvibe.events.weeks import week_start

    assert week_start(date(2026, 12, 14)) == week_start(date(2026, 12, 20)) == date(2026, 12, 14)


def test_a_show_is_on_each_day_it_covers_but_a_night_only_on_the_day_it_starts(tuesday):
    from mnvibe.events.weeks import days_of

    night = calendar_show("Night", "2026-12-19 20:00", 10)
    assert days_of(night) == [date(2026, 12, 19)]
    assert days_of(calendar_show("Camp", "2026-12-30 00:00", 96)) == [date(2026, 12, 30), date(2026, 12, 31), date(2027, 1, 1), date(2027, 1, 2)]


def listed(client, url):
    """The titles on a shows page, in order."""
    return [show.title for show in client.get(url).context["shows"]]


def chosen(client, url):
    return client.get(url).context["cal"].day


def test_shows_row_ends_link_to_the_months_with_more_shows(client, tuesday):
    """Without scripts, the row's ends are the way on: links to the months before and after while there are shows
    there, otherwise they say there are none."""
    html = client.get("/shows").content.decode()
    assert '<div class="show-cell show-blank show-start"><p>No past shows</p></div>' in html
    assert '<div class="show-cell show-blank show-end"><p>No future shows</p></div>' in html
    calendar_show("Before", "2026-10-03 20:00")
    calendar_show("After", "2027-02-06 20:00")
    html = client.get("/shows").content.decode()
    assert 'class="show-cell show-blank show-start" href="/shows?year=2026&amp;month=11' in html and ">Earlier shows</a>" in html
    assert 'class="show-cell show-blank show-end more" href="/shows?year=2027&amp;month=1' in html and ">Later shows</a>" in html


def test_shows_lists_every_show_in_the_calendars_grid_in_one_row(client, tuesday):
    """December 2026's grid: six weeks, Monday, November 30th, to Sunday, January 10th: past days included, no pages."""
    assert '<div class="show-cell show-blank show-gap" data-date="2026-12-01"></div>' in client.get("/shows").content.decode()
    calendar_show("Too Soon", "2026-11-29 20:00")
    calendar_show("Camp", "2026-11-28 12:00", 96)  # still on when the grid starts
    calendar_show("First Monday", "2026-11-30 20:00")
    calendar_show("Over", "2026-12-14 20:00")
    calendar_show("Last Sunday", "2027-01-10 20:00")
    calendar_show("Too Late", "2027-01-11 20:00")
    assert listed(client, "/shows") == ["Camp", "First Monday", "Over", "Last Sunday"]
    assert listed(client, shows_on(date(2026, 12, 31))) == listed(client, "/shows")  # whichever day is chosen
    html = client.get("/shows").content.decode()
    assert "?page=2" not in html and '<ul class="pager"' in html  # the calendar's bar only
    assert '<section class="cal" id="cal" aria-label="Calendar" data-month="2026-12" data-first="2026-11-30" data-last="2027-01-10">' in html
    assert '<div class="show-cells show-row" id="show-row" role="region" aria-label="Shows from Mon, Nov 30th 2026 to Sun, Jan 10th 2027" tabindex="0" data-shows-from="2026-11-28" data-shows-to="2027-01-11">' in html
    assert 'data-date="2026-11-30" data-ends="2026-12-01T00:00:00-06:00" style="--span: 1"' in html  # when it ends, for the marker of the time now
    script = (Path(settings.BASE_DIR) / "mnvibe/core/static/js/show-row.js").read_text(encoding="utf-8")
    assert 'Date.parse(cell.dataset.ends) >= now' in script and 'className: "show-now"' in script and 'first?.style.setProperty("--past-now", "1");' in script
    assert 'data-shows-from="2026-11-28" data-shows-to="2027-01-11"' in html  # blank cards only for months between the first and last shows
    assert "const more = Boolean(at.next) && at.last < at.showsTo;" in script and "const none = !at.prev || !(at.first > at.showsFrom);" in script


def test_every_month_lists_its_grid_whichever_day_is_chosen(client, tuesday):
    for title, starts in (("Too Early", "2026-02-22 20:00"), ("Friday Night", "2026-03-06 22:00"), ("Sunday", "2026-03-08 20:00"),
                          ("April", "2026-04-02 20:00"), ("Later April", "2026-04-06 20:00"), ("Saturday", "2026-12-19 20:00"),
                          ("Coming", "2027-01-09 20:00")):
        calendar_show(title, starts, 8)
    # March 2026's grid: Monday, February 23rd, to Sunday, April 5th.
    assert listed(client, shows_on(date(2026, 3, 6))) == ["Friday Night", "Sunday", "April"]
    assert listed(client, shows_on(date(2026, 3, 7))) == ["Friday Night", "Sunday", "April"]
    assert "<title>Shows from Mon, Feb 23rd 2026 to Sun, Apr 5th 2026 | mnVibe</title>" in client.get(
        shows_on(date(2026, 3, 7))).content.decode()
    assert listed(client, shows_on(date(2026, 12, 1))) == ["Saturday", "Coming"]  # January 9th: in December's sixth week
    assert listed(client, shows_on(date(2027, 1, 1))) == ["Coming"]
    script = (Path(settings.BASE_DIR) / "mnvibe/core/static/js/show-row.js").read_text(encoding="utf-8")
    assert "scrollTo(chosen, false);" in script and 'section.querySelector("a#next-month")?.href' in script
    assert 'at.prev = section.querySelector("a#prev-month")?.href || null;' in script and "row.prepend(" in script  # the months before, on the left
    assert 'history.replaceState(history.state, "", url)' in script and "if (at.hold) first = at.hold;" in script  # arriving: the chosen day
    assert 'event.pointerType !== "mouse"' in script and 'strip.addEventListener("click", drop, { capture: true, once: true });' in script  # dragged with a mouse
    assert "const between = a < b ? weeks.slice(a + 1, b) : weeks.slice(b + 1, a).reverse();" in script and "place(section, first, swapped && !carry, swapped ? carry : null);" in script  # the play position: out of one week, into the next; slides into a new month
    css = (Path(settings.BASE_DIR) / "mnvibe/core/static/css/site.css").read_text(encoding="utf-8")
    assert ".cal-playhead { position: absolute;" in css and "transition: translate 0.75s" in css
    # Into another month the calendar slides to it (later months from the right, earlier from the left).
    assert "if (swapped) reel(swapped, section, month < swapped.dataset.month, null, lag);" in script and "await (date > at.last ? more() : less(true));" in script
    # A month whose page isn't in yet: brought in first, then the calendar and the row go there together.
    assert "at.going = date; // nothing let go meanwhile (unload)" in script and "sketch" not in script
    assert "adopt(document.importNode(section, true));" in script and "now.replaceWith(next);" in script
    assert 'blank("show-end", "No future shows")' in script and 'blank("show-start", "No past shows")' in script and "coming.unshift(gapCard(gap));" in script and "earlier.push(gapCard(gap));" in script and 'if (end?.classList.contains("more") && end.getBoundingClientRect().left < box.right + row.clientWidth) more();' in script  # the next month: scrolled to the blank card at the end
    assert ".cal-reel { overflow: clip; overflow-clip-margin: var(--cal-pad); }" in css and ".cal-reel-strip { position: relative; display: flex;" in css  # sideways
    # Far to the right (two rows ahead, past where the next month comes in), the shows go again, a month's grid at a time.
    assert "const keep = row.getBoundingClientRect().right + 2 * row.clientWidth;" in script and "at.last = cut.dataset.last;" in script
    assert 'at.next = cut.querySelector("a#next-month")?.href || null;' in script and "unload(); // two rows ahead and more: gone" in script
    assert ":is(.show-row, .card-row) { scrollbar-width: none; }" in css and ":is(.show-row, .card-row)::-webkit-scrollbar { display: none; }" in css  # no scrollbar on any item row
    assert "reel(section, section, startOf(chosen.closest(\".cal-week\")) < startOf(shown), startOf(shown), lag);" in script  # shut, from week to week: it rolls too
    assert "if (rolls && reeling) {" in script and "{ translate: `${lag - from.offsetLeft}px 0` }" in script  # every time, sideways, a slide cut short included
    # Open, a page of six weeks a month, side by side.
    assert "const pages = months.map((m) => page(m === now ? weeks : monthWeeks(m, known, weeks[0], old)));" in script
    # Swiped or dragged sideways, the days follow; let go far enough, the arrow takes it on from there.
    # A week with no day to go to (past the last date there is) still has its start: from its place in the grid.
    assert "return i >= 0 && section.dataset.first ? plus(section.dataset.first, 7 * i) : \"\";" in script
    assert "const calDrag = () => {" in script and "at.pull = d.x;" in script and "lag = at.pull || lag;" in script
    assert "Math.abs(d.x) > d.width / 4 || flicked" in script and ".cal-week, .cal-reel { touch-action: pan-y pinch-zoom; }" in css
    assert "if (old === week && (back ? target <= carry.x : target >= carry.x)) {" in script and "rows.slice(b + 1, a < 0 ? rows.length : a).reverse() : rows.slice(a + 1, b);" in script  # into another month: every week on the way


def test_a_past_month_offers_only_its_own_genres(client, tuesday):
    old, new = Genre.objects.create(name="Old School"), Genre.objects.create(name="New Wave")
    calendar_show("Then", "2026-03-06 22:00").genres.add(old)
    calendar_show("Now", "2026-12-19 20:00").genres.add(new)
    march = client.get(shows_on(date(2026, 3, 1))).content.decode()
    assert 'value="old-school"' in march and 'value="new-wave"' not in march
    assert listed(client, shows_on(date(2026, 3, 1)) + "&genre=new-wave") == []
    december = client.get(shows_on(date(2026, 12, 1))).content.decode()
    assert 'value="new-wave"' in december and 'value="old-school"' not in december


def test_a_day_the_month_does_not_have_is_its_first(client, tuesday):
    """March 31st with only the month changed to February: the whole of February, not its last day."""
    assert chosen(client, "/shows?year=2026&month=2&day=31") == date(2026, 2, 1)
    assert chosen(client, "/shows?year=2026&month=2") == date(2026, 2, 1)
    script = (Path(settings.BASE_DIR) / "mnvibe/core/static/js/show-date.js").read_text(encoding="utf-8")
    assert "day.value = 1;" in script  # the same in the Day list, before Go


def test_the_date_bar_holds_the_chosen_day_and_the_shows_of_each(client, tuesday):
    calendar_show("Old", "2024-05-03 20:00")
    calendar_show("One", "2026-12-19 20:00")
    calendar_show("Two", "2026-12-19 22:00")
    calendar_show("New Year", "2027-01-01 20:00")
    html = client.get("/shows").content.decode()
    assert [y for y in range(2023, 2029) if f'<option value="{y}"' in html] == [2024, 2025, 2026, 2027]
    assert '<option value="2026" selected>' in html and '<option value="12" selected>Dec</option>' in html
    assert '<option value="15" selected>15&nbsp;Tue</option>' in html and '<option value="19">19&nbsp;Sat (2 shows)</option>' in html
    assert '<button type="submit" id="date-go" class="transport" aria-label="Go" title="Go">' in html


def test_the_arrows_move_by_month_open_and_by_week_shut(client, tuesday):
    calendar_show("First", "2026-11-11 20:00")
    calendar_show("Last", "2027-01-20 20:00")

    def arrows(url):
        cal = client.get(url).context["cal"]
        return cal.arrows["previous"], cal.arrows["following"]

    assert arrows("/shows") == (shows_on(date(2026, 11, 1)), shows_on(date(2027, 1, 1)))
    assert arrows("/shows?calendar=month") == arrows("/shows")  # from when it could be shut to a week: ignored
    # No further than the first and last months with shows.
    assert arrows(shows_on(date(2026, 11, 1)))[0] is None
    assert arrows(shows_on(date(2027, 1, 9)))[1] is None
    html = client.get("/shows").content.decode()
    assert 'aria-label="Previous month"' in html and 'aria-label="Next month"' in html
    # Shut, by week: 7 days before and after the chosen day, no further than those months either.
    def weeks(url):
        cal = client.get(url).context["cal"]
        return cal.arrows["previous_week"], cal.arrows["following_week"]

    assert weeks("/shows") == (shows_on(date(2026, 12, 8)), shows_on(date(2026, 12, 22)))
    assert weeks(shows_on(date(2026, 11, 8)))[0] == shows_on(date(2026, 11, 1))
    assert weeks(shows_on(date(2026, 11, 7)))[0] is None
    assert weeks(shows_on(date(2027, 1, 24)))[1] == shows_on(date(2027, 1, 31))
    assert weeks(shows_on(date(2027, 1, 25)))[1] is None
    assert 'id="prev-week" rel="prev" class="button transport" data-unit="week"' in html and 'id="next-week"' in html
    css = (Path(settings.BASE_DIR) / "mnvibe/core/static/css/site.css").read_text(encoding="utf-8")
    assert ".cal:not(.open) .date-bar [data-unit=month], .cal.open .date-bar [data-unit=week] { display: none; }" in css


def test_the_calendar_is_the_month_with_past_today_and_the_chosen_day_marked(client, tuesday):
    calendar_show("Late", "2026-12-19 22:00")
    calendar_show("Sooner", "2026-12-19 20:00")
    html = client.get("/shows").content.decode()
    cal = html[html.index('<section class="cal" id="cal"'):html.index("</section>", html.index('<section class="cal" id="cal"'))]
    assert "<summary>" not in cal and "Calendar</" not in cal  # no title
    # Shut, only the chosen day's week shows (site.css hides the rest); The fold arrow, first on the bar above the days, opens the month.
    assert cal.count('<div class="cal-week">') == 1 and cal.count('<div class="cal-week cal-more">') == 5  # always six weeks
    week = cal.index('<div class="cal-week">')
    assert cal.index('aria-label="Sat, Dec 12 2026"') < week < cal.index('aria-label="Today, Tue')
    assert cal.index('<button type="button" id="cal-fold" class="transport" aria-controls="cal" aria-expanded="false"') < cal.index('class="date-lists"')
    assert cal.index('<nav class="date-bar"') < cal.index('class="cal-names"')
    assert cal.count('class="cal-day') == 42 and cal.count(', selected"') == 1
    assert cal.count(' outside"') == 11  # November 30th, January 1st to 10th
    assert cal.count('class="cal-day past') == 15  # Monday, November 30th, to Monday, December 14th
    assert 'aria-label="Today, Tue, Dec 15 2026, selected" data-stay class="cal-day today chosen" style="--now: 0.5000">' in cal  # noon: its middle
    assert 'aria-label="Sat, Dec 19 2026, 2 shows"' in cal and cal.count('<span class="cal-thumb no-picture">') == 2


def test_the_fold_arrow_opens_the_week_to_the_month_and_the_visit_keeps_it(client, tuesday):
    html = client.get("/shows?year=2027&month=1&day=20").content.decode()
    assert '<nav class="date-bar" aria-label="Dates">' in html and "cal-toggle" not in html
    assert html.count('<div class="cal-week">') == 1 and 'sessionStorage.getItem("mnvibe-calendar") === "open"' in html
    css = (Path(settings.BASE_DIR) / "mnvibe/core/static/css/site.css").read_text(encoding="utf-8")
    assert ".cal:not(.open) .cal-more { display: none; }" in css
    # The fold arrow leads the bar, then the date lists, Today and the arrows together, on a strip flat underneath; its arrow turns down.
    assert html.index('id="cal-fold"') < html.index('id="today"') < html.index('data-unit="week"') < html.index('data-unit="month"')
    assert "top: 100%; left: 2px; right: 2px;\n  height: 2px; background: color-mix(in srgb, var(--card), #000 25%);" in css and "#cal-fold[aria-expanded=true] svg { rotate: 90deg; }" in css
    script = (Path(settings.BASE_DIR) / "mnvibe/core/static/js/show-date.js").read_text(encoding="utf-8")
    assert 'closest?.("#cal-fold")' in script and 'fold.title = open ? "Collapse" : "Expand"' in script and "duration: 500" in script and 'sessionStorage.setItem(KEY, open ? "open" : "shut")' in script


def test_addresses_out_of_range_or_wrong_still_open(client, tuesday):
    calendar_show("Saturday", "2026-12-19 20:00")
    for query in ("year=x", "year=2026&month=13", "year=2026&month=x&day=1", "year=1&month=1&day=1", "year=99999&month=12&day=31",
                  "year=2026&month=12&day=31&calendar=x", "month=3", "year=-5&month=2&day=-1"):
        for extra in ("", "&calendar=month"):
            assert client.get(f"/shows?{query}{extra}").status_code == 200, query + extra


def test_the_calendar_draws_each_show_as_a_bar_along_its_run_time(client, tuesday):
    """events/weeks.py, week_bars: from its start to its end, as parts of the week; shows on at once share the day's
    height in lanes; past Sunday, the rest in the next week's row."""
    from mnvibe.events.weeks import week_bars

    night = calendar_show("Night", "2026-12-19 20:00")  # Saturday, 8pm to midnight
    late = calendar_show("Late", "2026-12-19 22:00")  # on with Night: a lane each
    weekend = calendar_show("Weekend", "2026-12-20 12:00", 24)  # Sunday noon to Monday noon
    bars = week_bars(date(2026, 12, 14), [night, late, weekend])
    assert [(b["show"].title, b["left"], b["width"], b["top"], b["height"]) for b in bars] == [
        ("Night", "0.83333", "0.02381", "0.00000", "0.50000"),
        ("Late", "0.84524", "0.02381", "0.50000", "0.50000"),
        ("Weekend", "0.92857", "0.07143", "0.00000", "1.00000"),
    ]
    carried = week_bars(date(2026, 12, 21), [night, late, weekend])
    assert [(b["show"].title, b["left"], b["width"]) for b in carried] == [("Weekend", "0.00000", "0.07143")]
    html = client.get("/shows").content.decode()
    assert '<span class="cal-bars" aria-hidden="true">' in html and "cal-flyers" not in html
    assert '<span class="cal-bar" style="--l: 0.83333; --w: 0.02381; --t: 0.00000; --h: 0.50000">' in html


def test_today_moves_the_calendar_and_row_together_from_anywhere():
    """show-row.js: dragged far back, the row unloads the months ahead (today's too). Today brings them in first (with
    nothing unloaded meanwhile), then the calendar and the row go there together, each in one move."""
    script = (Path(settings.BASE_DIR) / "mnvibe/core/static/js/show-row.js").read_text(encoding="utf-8")
    assert "if (!now || at.loading || at.hold || at.going || at.afterJump || gliding) return;" in script
    assert "const mine = () => { at.hold = at.going = null; stopGlide(); at.afterJump?.(); };" in script
    # Today's month is ready ahead (readyToday): Today goes straight there, the months between skipped, the calendar in
    # one slide from its month to today's; once there, the row is today's month again (afterJump).
    assert 'if (link.id === "today" && (date < at.first || date > at.last) && at.todayPage && !at.afterJump) {' in script
    assert "at.skip = true; // the calendar: straight there (reel)" in script and "at.skip ? (back ? [now, was] : [was, now])" in script
    assert "for (const m of [...at.months.keys()]) if (m !== month) at.months.delete(m);" in script


def test_the_calendar_follows_the_genre_filter_and_keeps_it(client, tuesday):
    techno = Genre.objects.create(name="Techno")
    calendar_show("Plain", "2026-12-19 20:00")
    calendar_show("Loud", "2026-12-26 20:00").genres.add(techno)
    assert listed(client, "/shows?genre=techno") == ["Loud"]
    html = client.get("/shows?genre=techno").content.decode()
    assert 'href="/shows?genre=techno&amp;year=2026&amp;month=12&amp;day=21"' in html and ">26&nbsp;Sat (1 show)<" in html and ">19&nbsp;Sat</option>" in html
    assert html.count('<input type="hidden" name="genre" value="techno">') == 1  # Go keeps it
    html = client.get("/shows?genre=techno&year=2026&month=12&day=21").content.decode()
    for name, value in (("year", 2026), ("month", 12), ("day", 21)):
        assert f'<input type="hidden" name="{name}" value="{value}">' in html
    assert '<button type="submit">Filter</button> <a class="button" data-stay="push" href="/shows?year=2026&amp;month=12&amp;day=21">Clear</a>' in html


def test_the_shows_genres_fold_shut_under_a_grey_bar_each_name_a_link_each_box_for_the_filter(client, tuesday):
    calendar_show("Club", "2026-12-19 20:00", age_limit="21").genres.add(Genre.objects.create(name="Techno"))
    html = client.get("/shows").content.decode()
    # Under a grey bar, shut until a genre is ticked; the name linked to its page, the box ticking it for the filter.
    assert '<details class="list-filter bar genre-list">\n  <summary title="Expand"><svg class="fold-mark"' in html and '</svg>Genres</summary>' in html and '<section class="cal" id="cal"' in html
    assert '<span class="genre"><input type="checkbox" name="genre" value="techno" aria-label="Filter by Techno"> <a href="/genre/techno">Techno</a></span>' in html
    together = html.split('<div class="cal-and-genres">', 1)[1]  # side by side, the genres on the right
    assert together.lstrip().startswith('<section class="cal" id="cal"') and together.index('<section class="cal"') < together.index('<details class="list-filter bar genre-list"')
    assert 'class="list-filter bar"' not in html and 'class="cal open"' not in html
    html = client.get("/shows?genre=techno").content.decode()  # ticked: open
    assert '<details class="list-filter bar genre-list" open data-stay-open>\n  <summary title="Collapse">' in html
    assert 'value="techno" aria-label="Filter by Techno" checked> <a href="/genre/techno">Techno</a>' in html
    assert 'name="genre"' in html and 'name="age"' not in html and 'name="free"' not in html
    assert listed(client, "/shows?age=all&free=1") == ["Club"]  # old addresses: ignored


def test_the_calendars_links_and_go_keep_the_page_where_it_is(client, tuesday):
    html = client.get("/shows").content.decode()
    assert '" data-stay class="cal-day' in html and '<form method="get" action="/shows" data-stay>' in html
    pages = (Path(settings.BASE_DIR) / "mnvibe/core/static/js/pages.js").read_text(encoding="utf-8")
    assert 'link.hasAttribute("data-stay")' in pages and 'form.hasAttribute("data-stay")' in pages


def test_the_filter_panel_narrows_shows_by_genre(client, site):
    narrowed = client.get("/shows?genre=techno").content.decode()
    assert ">Next Party<" in narrowed and ">On Now<" not in narrowed
    html = client.get("/media").content.decode()  # elsewhere, a panel that folds open
    assert '<summary title="Expand"><svg class="fold-mark"' in html and '</svg>Genres</summary>' in html and '<details class="list-filter bar">' in html  # closed until a filter is used, under a grey bar
    assert '<details class="list-filter bar" open data-stay-open>' in client.get("/media?genre=house").content.decode()


def test_the_filter_panel_is_as_it_was_left_on_back_and_forward(client, site):
    html = client.get("/media").content.decode()
    # Right after the panel, before the page is drawn: its kept state (pages.js keeps them by history entry).
    after = html[html.index('<details class="list-filter bar"'):].split("</details>", 1)[1]
    assert after.lstrip().startswith("<script>") and 'sessionStorage.getItem("mnvibe-filters")' in after.split("</script>")[0]
    pages = (Path(settings.BASE_DIR) / "mnvibe/core/static/js/pages.js").read_text(encoding="utf-8")
    assert 'const FILTERS = "mnvibe-filters"' in pages and "if (scroll != null || stay) keepFilters(doc);" in pages
    assert 'if (panel && !panel.hasAttribute("data-stay-open"))' in pages and 'if (stay) filters[key] = [...document.querySelectorAll("details.list-filter")].map((panel) => panel.open);' in pages and '!panel.hasAttribute("data-stay-open")) panel.toggleAttribute' in after


def test_shows_genres_follow_the_days_the_calendar_shows(client, tuesday):
    techno, house, dub = (Genre.objects.create(name=n) for n in ("Techno", "House", "Dub"))
    calendar_show("Loud", "2026-12-19 20:00").genres.add(techno, house)
    calendar_show("Deep", "2026-12-26 20:00").genres.add(dub)
    html = client.get("/shows?genre=dub").content.decode()
    # Each day's genres, of all its shows (ticked or not), for show-row.js.
    data = json.loads(html.split('<script id="genre-days" type="application/json">', 1)[1].split("</script>", 1)[0])
    assert data["days"] == {"2026-12-19": ["house", "techno"], "2026-12-26": ["dub"]}
    assert data["names"] == {"techno": "Techno", "house": "House", "dub": "Dub"}
    assert data["links"] == {"techno": "/genre/techno", "house": "/genre/house", "dub": "/genre/dub"}
    script = (Path(settings.BASE_DIR) / "mnvibe/core/static/js/show-row.js").read_text(encoding="utf-8")
    assert "[section.dataset.first, section.dataset.last] : [startOf(week), plus(startOf(week), 6)];" in script and "at.offering = setTimeout(() => (reeling || gliding ? settled() : offer(from, to, seen)), 50);" in script and "for (const g of shown) g.animate([{ opacity: 1 }, { opacity: 0 }]" in script and "box.animate([{ height: `${before}px` }" in script and 'if (at.driver === "row") holdRow(FADE + 50);' in script and 'else if (event.target.closest?.("#show-row")) at.driver = "row";' in script and 'scrollBy({ top: moved, behavior: "instant" });' in script and "g.animate([{ opacity: 0 }, { opacity: 1 }], { duration: FADE" in script
    assert "if ((day >= from && day <= to) || seen.has(day))" in script and "list.hidden = !want.size;" in script  # and the row's days in view; none, no list and script.count("mergeGenres(doc);") == 2
    css = (Path(settings.BASE_DIR) / "mnvibe/core/static/css/site.css").read_text(encoding="utf-8")
    assert ".genre-list .genre[hidden], .genre-list[hidden] { display: none; }" in css


def test_pager_links_to_nearby_and_end_pages(client, site):
    from types import SimpleNamespace

    from mnvibe.core.templatetags.mnvibe import page_numbers

    def numbers(current, last):
        return page_numbers(SimpleNamespace(number=current, paginator=SimpleNamespace(num_pages=last)))

    def wide(current, last):
        return [n for n, only in numbers(current, last) if only != "phone"]

    def phone(current, last):
        return [n for n, only in numbers(current, last) if only != "wide"]

    assert wide(1, 3) == [1, 2, 3] and phone(1, 3) == [1, 2, 3]
    assert wide(1, 131) == [1, 2, 3, None, 131] and phone(1, 131) == [1, 2, None, 131]
    assert wide(6, 131) == [1, None, 4, 5, 6, 7, 8, None, 131] and phone(6, 131) == [1, None, 5, 6, 7, None, 131]
    assert wide(4, 131) == [1, 2, 3, 4, 5, 6, None, 131] and phone(4, 131) == [1, None, 3, 4, 5, None, 131]
    assert wide(131, 131) == [1, None, 129, 130, 131] and phone(131, 131) == [1, None, 130, 131]


def test_genres_are_labelled_genre_or_genres(client, site):
    show = site["upcoming"]
    assert '<span class="visually-hidden">Genre</span>' in client.get(show.get_absolute_url()).content.decode()
    show.genres.add(site["house"])
    assert '<span class="visually-hidden">Genres</span>' in client.get(show.get_absolute_url()).content.decode()
    for url in ("/shows", "/media"):  # list rows: the genres with no label
        rows = client.get(url).content.decode()
        assert "Genre:" not in rows and "Genres:" not in rows and "Genre(s)" not in rows, url


def test_audio_page_order(client, site):
    mix = site["mix"]
    mix.label, mix.body, mix.cover = site["label"], "<p>Recorded live.</p>", "covers/c.jpg"
    mix.save()
    mix.genres.add(site["house"])
    html = client.get(mix.get_absolute_url()).content.decode()
    order = ["<h1>Live at Communion", '<div class="intro">', 'class="hero', '<div class="intro-text">', 'aria-label="Audio"',
             "<iframe", "<h2>Info</h2>", '<span class="visually-hidden">By</span>', "DJ Blue Funk</a></dd>", '<span class="visually-hidden">Label</span>', '<span class="visually-hidden">Genre</span>',
             "<h2>Desc.</h2>", '<div class="prose"><p>Recorded live.']
    positions = [html.index(marker) for marker in order]
    assert positions == sorted(positions)
    assert "<h2>About</h2>" not in html and "<h2>Audio</h2>" not in html and 'visually-hidden">Type<' not in html


def test_artist_pages_list_shows_latest_first_with_a_now_line(client, site):
    LineupSlot.objects.create(event=site["past"], artist=site["artist"])
    later = Event.objects.create(title="Later Party", status=PUBLISHED, venue=site["venue"],
                                 starts_at=timezone.now() + timedelta(days=9))
    LineupSlot.objects.create(event=later, artist=site["artist"])
    html = client.get(site["artist"].get_absolute_url()).content.decode()
    order = ["<h2>Shows</h2>", "Later Party", "Next Party", "+ NOW +", "Last Party", "<h2>Performances</h2>"]
    positions = [html.index(marker) for marker in order]
    assert positions == sorted(positions)
    assert "Upcoming Shows" not in html and "Past Shows" not in html
    # The banded heading and [more], top and bottom, even when all the shows (and performances) are on the page.
    assert html.count('aria-label="More shows"') == 2 and html.count('aria-label="More performances"') == 2
    other = client.get(site["other"].get_absolute_url()).content.decode()
    assert "<h2>Shows</h2>" not in other  # no shows, no section


def test_an_empty_show_list_is_left_out(client, site):
    """Artist with only past shows: the Shows list without a "now" line."""
    LineupSlot.objects.create(event=site["past"], artist=site["other"])
    html = client.get(site["other"].get_absolute_url()).content.decode()
    assert "<h2>Shows</h2>" in html and "Last Party" in html
    assert "+ NOW +" not in html and "Upcoming Shows" not in html


def test_the_main_picture_comes_first_in_text_order(client, site):
    """Media pages: test_audio_page_order."""
    artist = site["artist"]
    artist.image, artist.body = "artists/a.jpg", "<p>Plays records.</p>"
    artist.save()
    html = client.get(artist.get_absolute_url()).content.decode()
    assert html.index('class="hero zoom"') < html.index("<p>Plays records.")


def test_show_page_genres_lineup_and_description_follow_the_facts(client, site):
    event = site["upcoming"]
    event.body = "<p>Bring earplugs.</p>"
    event.save()
    html = client.get(event.get_absolute_url()).content.decode()
    # The facts (with the genres) and the lineup sit beside the flyer; the description follows, full width.
    order = ['class="intro-text"', '<span class="visually-hidden">Genre</span>', "</dl>", '<ul class="plain lineup">',
             '<h2>Desc.</h2>', '<div class="prose"><p>Bring earplugs.']
    positions = [html.index(marker) for marker in order]
    assert positions == sorted(positions)
    assert "<h2>About</h2>" not in html
    assert f'<a href="{site["artist"].get_absolute_url()}"><span class="thumb no-picture" aria-hidden="true"></span> <span class="name">DJ Blue Funk</span></a>' in html


def test_home_lists_end_in_more_on_the_right(client, site):
    """Each home section's [more] sits under its row, on the right, with no title of its own; the titles have none,
    only their RSS button."""
    html = client.get("/").content.decode()
    for title, url, more in (("Shows Just Announced", "/shows", "shows"), ("New Performances", "/media#performances", "performances"),
                             ("New Releases", "/media#releases", "releases")):
        section = html.split(f"<h2>{title}</h2>")[1].split("</section>")[0]
        assert section.startswith('<div class="title-actions"><a class="button fact-button title-rss" href="/'), title
        section = section.split("</a></div>", 1)[1]  # past the RSS button, nothing else beside the title
        assert section.lstrip().startswith("</div>") and "more-dots" not in section, title
        assert f'<p class="section-foot">\n  <a class="more" href="{url}" aria-label="More {more}">[more]</a>\n</p>' in section, title


def test_show_rows_have_no_labels(client, site):
    """Show rows: title, date, venue and genres with no "Presented by", "When", "Where" or "Genres" labels."""
    html = client.get(week_of(site["upcoming"])).content.decode()
    row = html[html.index(">Next Party<"):]
    row = row[:row.index("</article>")]
    assert "5 hours" in row
    for label in ("Presented by", "When:", "Where:", "Genre", "Promoter:"):
        assert label not in row, label


def test_error_pages_match_the_site(client, rf):
    from django.views.defaults import server_error

    page = client.get("/no-such-page")
    assert page.status_code == 404
    html = page.content.decode()
    assert '<div class="content-card">\n<h1>Page Not Found</h1>' in html and 'class="site-search error-search"' in html and "css/site.css" in html

    # The 500 page renders without the request context, so it can't rely on context processors.
    html = server_error(rf.get("/")).content.decode()
    assert '<div class="content-card">\n<h1>Something Went Wrong</h1>' in html and "error-code" not in html and "css/site.css" in html


def test_links_sit_beside_a_picture_when_there_is_no_description(client):
    """Entry pages: a picture that isn't wide has the description and links beside it; with no
    picture they sit side by side."""
    def intro_and_rest(entry):
        html = client.get(entry.get_absolute_url()).content.decode()
        intro = html.split('<div class="intro">')[1].split('<footer')[0]
        return intro, html

    bare = Artist.objects.create(title="Pictured", status=PUBLISHED, image="2026-12/p.jpg")
    bare.links.create(url="https://example.com/pictured")
    intro, html = intro_and_rest(bare)
    assert "<h2>Links</h2>" in intro and html.count("<h2>Links</h2>") == 1

    told = Artist.objects.create(title="Described", status=PUBLISHED, image="2026-12/d.jpg", body="<p>Plays records.</p>")
    told.links.create(url="https://example.com/described")
    intro, html = intro_and_rest(told)
    assert intro.index('class="hero') < intro.index('<div class="intro-text">') \
        < intro.index('<div class="prose"><p>Plays records.') < intro.index("<h2>Links</h2>")

    unpictured = Artist.objects.create(title="Unpictured", status=PUBLISHED, body="<p>Spins.</p>")
    unpictured.links.create(url="https://example.com/unpictured")
    html = client.get(unpictured.get_absolute_url()).content.decode()
    assert '<div class="intro">' not in html
    assert html.index('<div class="desc-links both">') < html.index('<div class="prose"><p>Spins.') < html.index("<h2>Links</h2>")

    plain = Venue.objects.create(title="No Picture", status=PUBLISHED)
    plain.links.create(url="https://example.com/venue")
    assert client.get(plain.get_absolute_url()).content.decode().count("<h2>Links</h2>") == 1


def test_cancelled_shows_are_marked_in_lists_and_on_their_page(client, site):
    event = site["upcoming"]
    event.cancelled = True
    event.save()
    row = client.get(week_of(site["upcoming"])).content.decode()
    row = row[row.rindex('<article', 0, row.index(">Next Party<")):]
    row = row[:row.index("</article>")]
    assert 'class="row cancelled"' in row and "<p><s>" in row
    # The badge sits on its own line straight under the title.
    assert '</a></h4>\n  <p><strong class="badge-cancelled">Cancelled</strong></p>' in row
    page = client.get(event.get_absolute_url()).content.decode()
    assert '<p class="notice cancelled-notice"><strong class="badge-cancelled">Cancelled</strong>' in page
    assert "<s>" in page.split('<span class="visually-hidden">When</span>')[1].split("</dd>")[0]


def test_day_headings_lead_with_a_glyph_for_the_weekday(client, site):
    from datetime import date

    from mnvibe.core.templatetags.mnvibe import day_glyph

    html = client.get("/shows").content.decode()
    assert 'class="day-rule" aria-hidden="true"' in html and 'class="day-glyph" aria-hidden="true"' in html
    assert '<h3 class="day-heading"><svg class="day-glyph"' in html
    assert "END OF LIST" not in html
    # Each day of the week has its own mark, and the same day always gets the same one.
    week = [day_glyph(date(2026, 12, 7 + n)) for n in range(7)]  # Mon Dec 7th to Sun Dec 13th
    assert len(set(week)) == 7
    assert day_glyph(date(2026, 12, 12)) == day_glyph(date(2026, 12, 19))
    assert day_glyph(None) == ""


def test_rows_show_the_database_id_and_a_placeholder_without_a_picture(client, site):
    html = client.get(week_of(site["upcoming"])).content.decode()
    row = html[html.rindex("<article", 0, html.index(">Next Party<")):]
    row = row[:row.index("</article>")]
    show_type = ContentType.objects.get_for_model(site["upcoming"]).pk  # unique across content types
    assert f'<span class="row-id" aria-hidden="true">#{show_type}-{site["upcoming"].pk:06d}</span>' in row
    assert '<span class="row-thumb no-picture" aria-hidden="true"></span>' in row


def test_shows_names_its_list_without_a_visible_heading_or_count(client, tuesday):
    html = client.get("/shows").content.decode()
    assert '<h2 class="visually-hidden">Shows from Mon, Nov 30th 2026 to Sun, Jan 10th 2027</h2>' in html and 'class="count"' not in html
    assert 'class="tabs"' not in html and "<title>Shows | mnVibe</title>" in html


def test_header_shows_the_running_version(client, site, settings):
    settings.APP_VERSION = "v1.0.1"
    html = client.get("/").content.decode()
    assert '<p class="sys-id" aria-hidden="true">44.9696°N<br>93.2474°W<br>MPLS — STP<br>SYS.MNV/1.0.1</p>' in html
    settings.APP_VERSION = "v1.0.6-3-gabc1234"  # staging: commits after the tag
    assert "SYS.MNV/1.0.6</p>" in client.get("/").content.decode()
    settings.APP_VERSION = "dev"
    assert "SYS.MNV/dev</p>" in client.get("/").content.decode()


def test_media_lists_releases_then_performances_in_rows_that_bring_in_more(client, site):
    """/media: one filter, then Releases and Performances, a sideways row of cards each, a page at a time; a row's end
    links to its next page (card-row.js brings it in), the next page's start back to the newer ones."""
    from mnvibe.core.models import site_settings

    settings_row = site_settings()
    settings_row.per_page = 2
    settings_row.save()
    for n in range(3):
        Release.objects.create(title=f"Set {n}", status=PUBLISHED, kind=Release.Kind.PERFORMANCE)
    html = client.get("/media").content.decode()
    assert "<title>Media | mnVibe</title>" in html and html.count('<details class="list-filter bar"') == 1
    assert html.index('<h2 id="releases-title">Releases</h2>') < html.index(">Number Nine<") \
        < html.index('<h2 id="performances-title">Performances</h2>') < html.index(">Set 2<")
    assert '<div class="card-row" id="performances-row" data-param="performances_page" role="region" aria-label="Performances" tabindex="0">' in html
    assert '<div class="show-cell" data-page="1">' in html and '<div class="show-cell" data-page="2">' not in html
    assert '<a class="show-cell show-blank row-more" href="/media?performances_page=2#performances"><p>Older performances</p></a>' in html
    assert "row-more" not in html.split('id="releases-row"')[1].split("</section>")[0]  # one page of releases
    older = client.get("/media?performances_page=2").content.decode()
    assert '<a class="show-cell show-blank row-newer" href="/media#performances"><p>Newer performances</p></a>' in older
    assert '<div class="show-cell" data-page="2">' in older
    assert ">Set 0<" in older and ">Set 2<" not in older and ">Number Nine<" in older  # Releases stays on its first page
    script = (Path(settings.BASE_DIR) / "mnvibe/core/static/js/card-row.js").read_text(encoding="utf-8")
    # Either end's link gives way to its page about a row's width ahead; on the left, what's in view stays put.
    assert 'older.getBoundingClientRect().left < box.right + reach' in script and 'newer.getBoundingClientRect().right > box.left - reach' in script
    assert "else held(strip, () => link.replaceWith(...cells));" in script
    # Back on the page: each row opens at the page of its leftmost card, kept for the visit, at that card.
    assert 'const CACHE = "mnvibe-row-pages", KEPT = "mnvibe-rows";' in script and "kept[history.state?.key]?.[strip.id]" in script
    assert "strip.replaceChildren(...nodes(h)); place(strip, was);" in script


def test_the_old_lists_lead_to_media_with_their_genres_and_page(client):
    for old, key in (("/releases", "releases"), ("/performances", "performances")):
        answer = client.get(f"{old}?genre=techno&page=2")
        assert answer.status_code == 301 and answer["Location"] == f"/media?genre=techno&{key}_page=2#{key}"
        assert client.get(old)["Location"] == f"/media#{key}"


def test_audio_page_puts_a_video_in_place_of_the_cover_above_the_audio_and_info(client, site, media):
    """A video replaces the cover; neither the video nor the audio gets a heading."""
    mix = site["mix"]
    mix.embed_url = "https://vimeo.com/76979871"
    mix.audio_file = "audio/a.mp3"
    mix.cover = "covers/c.jpg"
    mix.save()
    html = client.get(mix.get_absolute_url()).content.decode()
    order = ['aria-label="Video"', '<iframe class="video" src="https://player.vimeo.com/video/76979871"',
             'aria-label="Audio"', 'class="player"', "<h2>Info</h2>"]
    positions = [html.index(marker) for marker in order]
    assert positions == sorted(positions)
    assert 'class="hero' not in html
    assert "<h2>Video</h2>" not in html and "<h2>Audio</h2>" not in html


def test_show_and_audio_pages_put_links_in_a_panel(client, site):
    for obj in (site["upcoming"], site["mix"]):
        obj.links.create(url="https://example.com/more")
        html = client.get(obj.get_absolute_url()).content.decode()
        assert '<section class="block links-panel">\n<h2>Links</h2>\n<div class="panel">\n<ul class="plain link-list">' in html


def test_a_wide_picture_runs_full_width(client, site, media):
    from PIL import Image
    (media / "2026-12").mkdir()
    Image.new("RGB", (500, 400)).save(media / "2026-12/wide-flyer.png")   # exactly 25% wider
    Image.new("RGB", (480, 400)).save(media / "2026-12/near-square.png")
    event = site["upcoming"]
    event.flyer = "2026-12/wide-flyer.png"
    event.save()
    assert 'class="hero zoom wide" data-zoom><img' in client.get(event.get_absolute_url()).content.decode()
    event.flyer = "2026-12/near-square.png"
    event.save()
    assert 'class="hero zoom" data-zoom><img' in client.get(event.get_absolute_url()).content.decode()


def test_artist_bio_and_links_sit_in_panels(client, site):
    artist = site["artist"]
    artist.body = "<p>Plays records.</p>"
    artist.save()
    artist.links.create(url="https://example.com/blue")
    html = client.get(artist.get_absolute_url()).content.decode()
    assert '<h2>Bio.</h2>\n<div class="panel">\n<div class="prose"><p>Plays records.' in html
    assert html.index("<h2>Bio.</h2>") < html.index('<section class="block links-panel">')
    venue = site["venue"]
    venue.body = "<p>A bar.</p>"
    venue.save()
    venue_page = client.get(venue.get_absolute_url()).content.decode()
    assert "<h2>Bio.</h2>" not in venue_page and '<h2>Desc.</h2>\n<div class="panel">\n<div class="prose"><p>A bar.' in venue_page
    assert '<section class="block">\n<h2>Address</h2>\n<div class="panel">' in venue_page


def test_entry_show_lists_are_grouped_by_day_with_a_now_line(client, site):
    """An artist's page and its all-shows page, and a venue's: day headings as on Shows, upcoming above the "now"
    line, past shows below it."""
    LineupSlot.objects.create(event=site["past"], artist=site["artist"])
    for url in (site["artist"].get_absolute_url(), f"/artist/{site['artist'].slug}/artist-shows",
                site["venue"].get_absolute_url()):
        html = client.get(url).content.decode()
        order = ['<div class="show-cells">', 'class="day-heading"', "Next Party", "+ NOW +", 'class="day-heading"', "Last Party"]
        positions, start = [], 0
        for marker in order:
            start = html.index(marker, start)
            positions.append(start)
        assert positions == sorted(positions), url
    venue_shows = client.get(f"/venue/{site['venue'].slug}/venue-shows").content.decode()
    assert venue_shows.count("+ NOW +") == 1


def test_shows_lays_its_shows_out_in_one_row_under_the_calendar_even_with_none(client, tuesday):
    html = client.get("/shows").content.decode()
    assert html.index('<section class="cal" id="cal"') < html.index('<div class="show-cells show-row" id="show-row"')
    assert 'class="show-cell show-blank show-gap"' in html  # no shows: a row with a blank card
    assert "show-cells" not in client.get("/").content.decode()  # Just Announced: not by day


def test_each_days_first_show_is_marked(client, site):
    """show_cells.html: the cell that starts a day carries day-start (the CSS runs a same-day row's line across)."""
    from mnvibe.events.models import Event

    first = site["upcoming"]
    Event.objects.create(title="Same Night", status=PUBLISHED, venue=site["venue"],
                         starts_at=first.starts_at, ends_at=first.ends_at)
    html = client.get(site["venue"].get_absolute_url()).content.decode()
    assert '<div class="show-cell day-start day-many">' in html and '<div class="show-cell">' in html  # a day of two: a row of its own
    day = timezone.localtime(first.starts_at).date().isoformat()
    html = client.get(week_of(site["upcoming"])).content.decode()  # Shows: a day's heading runs over its shows
    ends = timezone.localtime(first.ends_at).isoformat(timespec="seconds")
    assert f'<div class="show-cell day-start day-many" data-date="{day}" data-ends="{ends}" style="--span: 2">' in html


def test_home_lists_shows_by_when_they_were_announced(client, site):
    now = timezone.now()
    Event.objects.filter(pk=site["past"].pk).update(published_at=now)  # over: not news
    Event.objects.filter(title="On Now").update(published_at=now - timedelta(days=2))
    Event.objects.filter(pk=site["upcoming"].pk).update(published_at=now - timedelta(days=1))
    html = client.get("/").content.decode()
    assert html.index(">Next Party<") < html.index(">On Now<")  # though On Now is sooner
    assert "Last Party" not in html and "Secret Draft" not in html


def test_just_announced_lists_a_repeating_show_once_from_when_it_was_first_announced(client, site):
    now = timezone.now()
    run = EventSeries.objects.create(rrule="FREQ=WEEKLY;INTERVAL=1;BYDAY=SA", first_start=now - timedelta(days=13),
                                     duration=timedelta(hours=4), until=(now + timedelta(days=90)).date())
    for n, announced in enumerate((20, 20, 20, 0)):  # the last one added by itself just now
        starts = now - timedelta(days=13) + timedelta(weeks=n)
        show = Event.objects.create(title="Weekly", status=PUBLISHED, series=run, starts_at=starts, ends_at=starts + timedelta(hours=4))
        Event.objects.filter(pk=show.pk).update(published_at=now - timedelta(days=announced))
    Event.objects.filter(title__in=["Next Party", "On Now"]).update(published_at=now - timedelta(days=5))
    announced = list(Event.objects.just_announced())
    assert [e.title for e in announced].count("Weekly") == 1 and announced[-1].title == "Weekly"
    assert announced[-1].starts_at == now + timedelta(days=1)  # its next date
    assert client.get("/").content.decode().count(">Weekly<") == 1


def test_the_filter_panel_opens_and_shuts_with_motion(client, site):
    assert "js/filter.js" in client.get("/shows").content.decode()
    static = Path(settings.BASE_DIR) / "mnvibe/core/static"
    script = (static / "js/filter.js").read_text(encoding="utf-8")
    assert '"cubic-bezier(0.76, 0, 0.24, 1)"' in script and "duration: 500" in script
    assert "prefers-reduced-motion: reduce" in script and "no-motion" in script  # at once for visitors who ask
    css = (static / "css/site.css").read_text(encoding="utf-8")
    assert ".list-filter[open]:not(.shutting) > summary > .fold-mark { rotate: 90deg; }" in css


def test_home_lists_are_rows_of_cards_that_scroll_sideways_with_the_ten_latest(client, site):
    """Just Announced, Performances and Releases: one row of cards each, like Shows', the newest ten (Site settings)."""
    for n in range(11):
        Release.objects.create(title=f"Set {n}", status=PUBLISHED, kind=Release.Kind.PERFORMANCE)
    html = client.get("/").content.decode()
    for label in ("Shows Just Announced", "New Performances", "New Releases"):
        assert f'<div class="card-row" role="region" aria-label="{label}" tabindex="0"><div class="show-cell">' in html, label
    row = html.split('aria-label="New Performances" tabindex="0">')[1].split("</section>")[0]
    assert row.count('<div class="show-cell">') == 10 and ">Set 10<" in row and ">Set 0<" not in row
    assert "js/card-row.js" in html
    css = (Path(settings.BASE_DIR) / "mnvibe/core/static/css/site.css").read_text(encoding="utf-8")
    assert ":is(.show-row, .card-row) { --card-w: 250px;" in css and ".card-row > .show-cell { padding-top: 0; }" in css
