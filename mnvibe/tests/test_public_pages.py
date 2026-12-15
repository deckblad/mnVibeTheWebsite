"""Public pages: they load, show only published content, keep legacy URL
shapes, and list things in the right order."""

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


def week_of(show):
    """The shows page at the week a show starts in."""
    return f"/shows?week={timezone.localtime(show.starts_at).date()}"


def calendar_show(title, starts, hours=4, **more):
    """A published show starting at a local time given as "2026-12-19 22:00"."""
    start = timezone.make_aware(datetime.fromisoformat(starts))
    return Event.objects.create(title=title, status=PUBLISHED, starts_at=start, ends_at=start + timedelta(hours=hours), **more)


@pytest.fixture
def tuesday(monkeypatch):
    """Now is noon on Tuesday, December 15th, 2026."""
    now = timezone.make_aware(datetime(2026, 12, 15, 12))
    monkeypatch.setattr(timezone, "now", lambda: now)


@pytest.mark.parametrize("url", [  # the other lists load in test_lists_sit_in_a_content_card
    "/", "/shows?month=2026-12", "/shows-just-announced", "/artists/d", "/artists/%23",
    "/venues", "/promoters", "/labels", "/search",
])
def test_lists_load(client, site, url):
    assert client.get(url).status_code == 200


def test_detail_pages_load(client, site):
    """The pages test_detail_pages_sit_in_content_cards doesn't open."""
    s = site
    for obj in (s["artist"], s["promoter"], s["label"]):
        assert client.get(obj.get_absolute_url()).status_code == 200, obj
    for url in (f"/artist/{s['artist'].slug}/releases", f"/artist/{s['artist'].slug}/artist-shows",
                f"/promoter/{s['promoter'].slug}/promoter-shows",
                f"/label/{s['label'].slug}/releases", f"/label/{s['label'].slug}/label-shows"):
        assert client.get(url).status_code == 200, url


@pytest.mark.parametrize("url", [
    "/shows", "/shows-just-announced", "/performances", "/releases", "/articles", "/network", "/artists", "/search?keys=party",
])
def test_lists_sit_in_a_content_card(client, site, url):
    html = client.get(url).content.decode()
    assert html.count('class="content-card"') == 1 and html.index('class="content-card"') < html.index("</h1>"), url


@pytest.mark.parametrize("url, title", [
    ("/shows", "Shows"), ("/performances", "Performances"), ("/releases", "Releases"),
    ("/articles", "All the Stuff"), ("/network", "Network"),
])
def test_main_menu_pages_show_their_title(client, site, url, title):
    html = client.get(url).content.decode()
    assert html.split('<main id="main">')[1].lstrip().startswith(f'<div class="content-card">\n<h1>{title}</h1>')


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


def test_genre_filter(client, site):
    assert "Next Party" in client.get(week_of(site["upcoming"]) + "&genre=techno").content.decode()
    assert "On Now" not in client.get(week_of(site["tonight"]) + "&genre=techno").content.decode()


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
    assert '<a class="button fact-button" href="https://example.com/tickets" rel="noopener" title="Get tickets">' in html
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
    artist_page = client.get(s["artist"].get_absolute_url()).content.decode()
    assert artist_page.index("<h2>Shows</h2>") < artist_page.index("<h2>Performances</h2>")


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
    assert client.get("/shows-just-announced?page=1").status_code == 200
    assert client.get("/shows-just-announced?page=2").status_code == 404  # only one page
    for bad in ("0", "-1", "x"):
        assert client.get(f"/shows-just-announced?page={bad}").status_code == 404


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


def test_home_has_shows_performances_and_releases(client, site):
    """Just Announced sits above the Performances and Releases row; no Stuff list. The sections are h2: the page's
    only h1 is the screen-reader title."""
    html = client.get("/").content.decode()
    order = ["<h2>Just Announced</h2>", "<h2>Performances</h2>", "<h2>Releases</h2>"]
    positions = [html.index(marker) for marker in order]
    assert positions == sorted(positions)
    assert "<h2>Stuff</h2>" not in html
    assert html.count("<h1") == 1 and '<h1 class="visually-hidden">mnVibe</h1>' in html
    assert "img/logo" in html


def test_home_leads_with_the_featured_article(client, site):
    """The featured article's summary and "[read more]" sit above Just Announced; none featured, no section.
    Each section is its own content card, with room between them (home-section)."""
    html = client.get("/").content.decode()
    assert "featured" not in html and html.count('class="content-card home-section"') == 3
    Article.objects.create(title="Big News", status=PUBLISHED, featured=True, summary="<p>Read all about it.</p>")
    html = client.get("/").content.decode()
    assert '<h2 id="featured-title"><a href="/article/big-news">Big News</a></h2>' in html  # a title like the other sections
    assert html.count('<section class="featured content-card home-section"') == 1
    assert html.count('class="content-card home-section"') == 3
    assert ".content-card.home-section:not(:last-child) { margin-bottom: 2.5rem; }" in (
        Path(settings.BASE_DIR) / "mnvibe/core/static/css/site.css").read_text()
    assert html.index("Read all about it.") < html.index("[read more]") < html.index("<h2>Just Announced</h2>")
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
    bars = css[css.index(".list-filter, .queue-controls { border: 0;"):]
    assert "border-radius: var(--control-r); clip-path: none;" in bars[:bars.index("}")]
    assert "min-height: var(--control-h); padding: 0 calc(1rem + 2px); box-shadow: var(--bevel); }" in css
    assert "background: var(--sunk-edges); border-radius: 5px; }" in css


def test_home_skips_an_unpublished_featured_article(client, site):
    Article.objects.create(title="Draft News", featured=True, summary="<p>Not yet.</p>")
    assert "Not yet." not in client.get("/").content.decode()


def test_featuring_an_article_unfeatures_the_others(site):
    first = Article.objects.create(title="First", status=PUBLISHED, featured=True)
    second = Article.objects.create(title="Second", status=PUBLISHED, featured=True)
    first.refresh_from_db()
    assert not first.featured and second.featured
    second.title = "Second, edited"
    second.save()
    assert list(Article.objects.filter(featured=True)) == [second]


def test_shows_are_grouped_by_the_day_they_start(client, site):
    """Shows: a heading per day with shows (Sat Dec 5th), then that day's shows."""
    from mnvibe.core import formatting

    html = client.get(week_of(site["upcoming"])).content.decode()
    heading = formatting.day_heading(site["upcoming"].starts_at)
    assert f">{heading}</time><span class=\"day-rule\"" in html
    assert html.index(f">{heading}<") < html.index(">Next Party<")
    assert 'class="day-heading"' not in client.get("/shows-just-announced").content.decode()


def test_show_lists_give_start_time_and_length(client, site):
    """Day-grouped lists: start time and length; other lists add the date."""
    from mnvibe.core import formatting

    start = site["upcoming"].starts_at
    timed = f"{formatting.short_time(start)}, 5 hours"
    dated = f"{formatting.short_datetime(start)}, 5 hours"
    week = client.get(week_of(site["upcoming"])).content.decode()
    assert f"<p>{timed}" in week and dated not in week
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


def test_shows_has_all_and_just_announced_tabs(client, site):
    for url, current in (("/shows", "All"), ("/shows-just-announced", "Just Announced")):
        html = client.get(url).content.decode()
        tabs = html.split('<nav class="tabs" aria-label="Shows">')[1].split("</nav>")[0]
        assert tabs.index(">All<") < tabs.index(">Just Announced<") and tabs.count("<li>") == 2
        assert f'aria-current="page">{current}</a>' in tabs and tabs.count("aria-current") == 1
        assert html.index('<div class="content-card">\n<h1>Shows</h1>') < html.index('<nav class="tabs" aria-label="Shows">') < html.index('<h2 class="visually-hidden">')
    assert "<title>Shows | mnVibe</title>" in client.get("/shows").content.decode()
    assert 'class="cal"' not in client.get("/shows-just-announced").content.decode()


def test_the_old_upcoming_and_past_addresses_lead_to_shows(client):
    for url in ("/shows_upcoming", "/shows-past"):
        response = client.get(url + "?genre=techno")
        assert response.status_code == 301 and response["Location"] == "/shows?genre=techno"


def test_weeks_run_monday_to_sunday_and_are_named_by_how_far_off_they_are():
    from mnvibe.events.weeks import monday, week_distance, week_title

    today = date(2026, 12, 15)
    assert monday(date(2026, 12, 14)) == monday(date(2026, 12, 20)) == date(2026, 12, 14)
    for week, title, distance in ((date(2026, 12, 14), "Dec 14 – 20", "This week"), (date(2026, 12, 21), "Dec 21 – 27", "Next week"),
                                  (date(2026, 12, 28), "Dec 28 – Jan 3, 2027", "In 2 weeks"), (date(2026, 12, 7), "Dec 7 – 13", "Last week"),
                                  (date(2026, 11, 30), "Nov 30 – Dec 6", "2 weeks ago")):
        assert (week_title(week, today), week_distance(week, today)) == (title, distance)


def test_a_show_is_on_each_day_it_covers_but_a_night_only_on_the_day_it_starts(tuesday):
    from mnvibe.events.weeks import days_of

    night = calendar_show("Night", "2026-12-19 20:00", 10)
    assert days_of(night) == [date(2026, 12, 19)]
    assert days_of(calendar_show("Camp", "2026-12-30 00:00", 96)) == [date(2026, 12, 30), date(2026, 12, 31), date(2027, 1, 1), date(2027, 1, 2)]


def test_shows_opens_on_the_week_of_the_next_show(client, tuesday):
    html = client.get("/shows").content.decode()
    assert ">This week<" in html and "No shows." in html  # none coming: where we are
    calendar_show("Monday Over", "2026-12-14 20:00")
    calendar_show("New Year", "2026-12-31 20:00")
    html = client.get("/shows").content.decode()
    assert ">In 2 weeks<" in html and ">New Year<" in html and "Monday Over" not in html
    calendar_show("Saturday", "2026-12-19 20:00")
    html = client.get("/shows").content.decode()  # this week again, all of it
    assert ">This week<" in html and html.index(">Monday Over<") < html.index(">Saturday<") and "New Year" not in html


def test_the_calendar_shows_one_week_with_past_and_today_marked(client, tuesday):
    calendar_show("Early", "2026-11-03 20:00")
    calendar_show("Late", "2026-12-19 22:00")
    calendar_show("Sooner", "2026-12-19 20:00")
    calendar_show("Far", "2027-02-03 20:00")
    html = client.get("/shows?week=2026-12-17").content.decode()  # any day of it
    cal = html[html.index('<nav class="cal"'):html.index("</nav>", html.index('<nav class="cal"'))]
    assert cal.count('class="cal-day') == 7 and cal.count('class="cal-day past"') == 1 and cal.count('class="cal-day today"') == 1
    assert cal.count('<span class="no-picture">') == 2  # both of Saturday's
    assert html.index(">Sooner<") < html.index(">Late<") and ">Far<" not in html
    assert 'href="/shows?week=2026-12-07"' in cal and 'href="/shows?week=2026-12-21"' in cal
    assert 'href="/shows?month=2026-12&amp;week=2026-12-14"' in cal and 'aria-expanded="false"' in cal


def test_the_month_opens_on_this_week_or_its_first_week_with_a_show(client, tuesday):
    def listed(url):
        html = client.get(url).content.decode()
        return html[html.index("</nav>", html.index('<nav class="cal')):], html

    calendar_show("November", "2026-11-11 20:00")
    calendar_show("First Week", "2026-12-04 20:00")
    calendar_show("Later", "2026-12-28 20:00")
    calendar_show("Next Year", "2027-12-10 20:00")
    rest, html = listed("/shows?month=2026-12")
    assert "No shows." in rest and html.count('class="cal-week" aria-current="true" aria-label="Dec 14 – 20, 0 shows"') == 1
    assert ">November<" in listed("/shows?month=2026-11")[0]
    assert ">Later<" in listed("/shows?month=2026-12&week=2026-12-28")[0]
    assert "No shows." in listed("/shows?month=2026-12&week=2026-11-11")[0]  # not a week of that month
    # Arrows for the month and the year, as far as there are shows.
    assert 'href="/shows?month=2026-11"' in html and 'href="/shows?month=2027-01"' in html and 'href="/shows?month=2027-12"' in html
    assert 'id="cal-prev-year"' not in html and 'id="cal-prev"' in html
    assert 'id="cal-prev"' not in listed("/shows?month=2026-11")[1]


def test_calendar_addresses_out_of_range_or_wrong_still_open(client, tuesday):
    calendar_show("Saturday", "2026-12-19 20:00")
    for query in ("week=x", "month=x", "week=0001-01-01", "week=9999-12-31", "month=0001-01", "month=9999-12", "month=2026-13"):
        assert client.get(f"/shows?{query}").status_code == 200, query


def test_the_calendar_follows_the_genre_filter_and_keeps_it(client, tuesday):
    techno = Genre.objects.create(name="Techno")
    calendar_show("Plain", "2026-12-19 20:00")
    calendar_show("Loud", "2026-12-26 20:00").genres.add(techno)
    html = client.get("/shows?genre=techno").content.decode()
    assert ">Next week<" in html and ">Loud<" in html and "Plain" not in html
    assert 'href="/shows?genre=techno&amp;week=2026-12-14"' in html
    html = client.get("/shows?genre=techno&month=2026-12&week=2026-12-14").content.decode()
    assert '<input type="hidden" name="month" value="2026-12"><input type="hidden" name="week" value="2026-12-14">' in html
    assert '<a href="/shows?month=2026-12&amp;week=2026-12-14">Clear</a>' in html


def test_the_calendars_links_keep_the_page_where_it_is(client, tuesday):
    html = client.get("/shows?week=2026-12-14").content.decode()
    assert 'id="cal-toggle" class="cal-toggle" aria-expanded="false" data-stay' in html
    pages = (Path(settings.BASE_DIR) / "mnvibe/core/static/js/pages.js").read_text(encoding="utf-8")
    assert 'link.hasAttribute("data-stay")' in pages


def test_the_filter_panel_narrows_shows_by_dates_and_genres(client, site):
    """Dates and genres on Just Announced; only genres on All, where the calendar picks the dates."""
    day = timezone.localtime(site["upcoming"].starts_at).date()
    html = client.get("/shows").content.decode()
    assert "<summary>Filter</summary>" in html and 'name="genre"' in html and 'name="from"' not in html
    html = client.get("/shows-just-announced").content.decode()
    assert 'name="from"' in html and 'name="to"' in html
    assert "<details class=\"list-filter\">" in html  # closed until a filter is used
    narrowed = client.get(f"/shows-just-announced?from={day}&to={day}").content.decode()
    assert "Next Party" in narrowed and "On Now" not in narrowed
    assert '<details class="list-filter" open>' in narrowed and f'value="{day}"' in narrowed
    assert "Next Party" not in client.get(f"/shows-just-announced?to={day - timedelta(days=1)}").content.decode()
    assert client.get("/shows-just-announced?from=not-a-date").status_code == 200  # ignored


def test_the_filter_panel_is_as_it_was_left_on_back_and_forward(client, site):
    html = client.get("/shows").content.decode()
    # Right after the panel, before the page is drawn: its kept state (pages.js keeps them by history entry).
    after = html[html.index('<details class="list-filter"'):].split("</details>", 1)[1]
    assert after.lstrip().startswith("<script>") and 'sessionStorage.getItem("mnvibe-filters")' in after.split("</script>")[0]
    pages = (Path(settings.BASE_DIR) / "mnvibe/core/static/js/pages.js").read_text(encoding="utf-8")
    assert 'const FILTERS = "mnvibe-filters"' in pages and "if (scroll != null) keepFilters(doc);" in pages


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


def test_a_hint_points_to_all_shows_when_the_dates_are_over(client, site):
    today = timezone.localdate()
    earlier = today - timedelta(days=30)
    html = client.get(f"/shows-just-announced?from={earlier}&genre=techno").content.decode()
    assert "Just Announced lists shows from today on." in html
    assert 'class="hint" role="status"' in html and f'href="/shows?genre=techno&amp;week={earlier}">All shows</a>' in html
    for url in ("/shows", f"/shows-just-announced?from={today}"):
        assert 'class="hint"' not in client.get(url).content.decode(), url


def test_genres_are_labelled_genre_or_genres(client, site):
    show = site["upcoming"]
    assert '<span class="visually-hidden">Genre</span>' in client.get(show.get_absolute_url()).content.decode()
    show.genres.add(site["house"])
    assert '<span class="visually-hidden">Genres</span>' in client.get(show.get_absolute_url()).content.decode()
    for url in ("/shows", "/performances", "/releases"):  # list rows: the genres with no label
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


def test_venue_pages_list_past_shows_too(client, site):
    html = client.get(site["venue"].get_absolute_url()).content.decode()
    order = ["<h2>Shows</h2>", "Next Party", "+ NOW +", "Last Party"]
    positions = [html.index(marker) for marker in order]
    assert positions == sorted(positions)


def test_the_main_picture_comes_first_in_text_order(client, site):
    artist = site["artist"]
    artist.image, artist.body = "artists/a.jpg", "<p>Plays records.</p>"
    artist.save()
    html = client.get(artist.get_absolute_url()).content.decode()
    assert html.index('class="hero zoom"') < html.index("<p>Plays records.")
    mix = site["mix"]
    mix.cover = "covers/c.jpg"
    mix.save()
    html = client.get(mix.get_absolute_url()).content.decode()
    assert html.index('class="hero') < html.index("<iframe")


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


def test_home_lists_repeat_title_and_more_after_the_last_card(client, site):
    html = client.get("/").content.decode()
    for title, url in (("Just Announced", "/shows-just-announced"), ("Performances", "/performances"), ("Releases", "/releases")):
        assert f'<span>{title}</span><span class="more-dots" aria-hidden="true">...</span><a class="more" href="{url}"' in html, title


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


def test_shows_tab_names_its_list_without_a_visible_heading_or_count(client, tuesday):
    html = client.get("/shows").content.decode()
    assert '<h2 class="visually-hidden">Dec 14 – 20</h2>' in html and 'class="count"' not in html


def test_header_shows_the_running_version(client, site, settings):
    settings.APP_VERSION = "v1.0.1"
    html = client.get("/").content.decode()
    assert '<p class="sys-id" aria-hidden="true">44.9696°N<br>93.2474°W<br>MPLS — STP<br>SYS.MNV/1.0.1</p>' in html
    settings.APP_VERSION = "v1.0.6-3-gabc1234"  # staging: commits after the tag
    assert "SYS.MNV/1.0.6</p>" in client.get("/").content.decode()
    settings.APP_VERSION = "dev"
    assert "SYS.MNV/dev</p>" in client.get("/").content.decode()


def test_performances_and_releases_lists_sit_in_a_grid(client, site):
    for url, title in [("/performances", "Live at Communion"), ("/releases", "Number Nine")]:
        html = client.get(url).content.decode()
        assert html.index('<div class="row-grid">') < html.index(title)
        heading = url.strip("/").title()  # no "New" in front
        assert f'<div class="content-card">\n<h1>{heading}</h1>' in html  # the title inside the card, at its top
        assert f"<title>{heading} | mnVibe</title>" in html


def test_show_page_sections_have_headings(client, site):
    event = site["upcoming"]
    event.body = "<p>Bring earplugs.</p>"
    event.save()
    html = client.get(event.get_absolute_url()).content.decode()
    order = ["<h2>Info</h2>", '<span class="visually-hidden">When</span>', "<h2>Lineup</h2>", "<h2>Desc.</h2>", '<div class="prose"><p>Bring earplugs.']
    positions = [html.index(marker) for marker in order]
    assert positions == sorted(positions)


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
    """An artist's page and its all-shows page: day headings as on Shows, upcoming above the "now" line."""
    LineupSlot.objects.create(event=site["past"], artist=site["artist"])
    for url in (site["artist"].get_absolute_url(), f"/artist/{site['artist'].slug}/artist-shows"):
        html = client.get(url).content.decode()
        order = ['<div class="show-cells">', 'class="day-heading"', "Next Party", "+ NOW +", 'class="day-heading"', "Last Party"]
        positions, start = [], 0
        for marker in order:
            start = html.index(marker, start)
            positions.append(start)
        assert positions == sorted(positions), url
    venue_shows = client.get(f"/venue/{site['venue'].slug}/venue-shows").content.decode()
    assert venue_shows.count("+ NOW +") == 1


def test_show_tabs_lay_their_shows_out_two_across(client, site):
    assert '<div class="show-cells">' in client.get("/shows").content.decode()
    announced = client.get("/shows-just-announced").content.decode()
    assert announced.index('<div class="row-grid">') < announced.index("Next Party")
    assert "END OF LIST" not in announced
    assert '<div class="show-cells">' not in client.get("/").content.decode()  # Just Announced: not by day


def test_each_days_first_show_is_marked(client, site):
    """show_cells.html: the cell that starts a day carries day-start (the CSS runs a same-day row's line across)."""
    from mnvibe.events.models import Event

    first = site["upcoming"]
    Event.objects.create(title="Same Night", status=PUBLISHED, venue=site["venue"],
                         starts_at=first.starts_at, ends_at=first.ends_at)
    html = client.get(week_of(site["upcoming"])).content.decode()
    assert '<div class="show-cell day-start">' in html and '<div class="show-cell">' in html


def test_just_announced_lists_shows_by_when_they_were_published(client, site):
    from mnvibe.core.models import site_settings
    now = timezone.now()
    Event.objects.filter(pk=site["past"].pk).update(published_at=now)  # over: not news
    Event.objects.filter(pk=site["upcoming"].pk).update(published_at=now - timedelta(days=1))
    Event.objects.filter(title="On Now").update(published_at=now - timedelta(days=2))
    html = client.get("/shows-just-announced").content.decode()
    assert html.index(">Next Party<") < html.index(">On Now<") and "Last Party" not in html
    settings_row = site_settings()
    settings_row.just_announced_per_page = 1
    settings_row.save()
    page = client.get("/shows-just-announced").content.decode()
    assert ">Next Party<" in page and ">On Now<" not in page and 'rel="next"' in page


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
    assert client.get("/shows-just-announced").content.decode().count(">Weekly<") == 1
    # Filtered to later dates, it's still found, as the first of those.
    later = timezone.localdate() + timedelta(days=5)
    assert client.get(f"/shows-just-announced?from={later}").content.decode().count(">Weekly<") == 1


def test_the_filter_panel_opens_and_shuts_with_motion(client, site):
    assert "js/filter.js" in client.get("/shows").content.decode()
    static = Path(settings.BASE_DIR) / "mnvibe/core/static"
    script = (static / "js/filter.js").read_text(encoding="utf-8")
    assert '"cubic-bezier(0.76, 0, 0.24, 1)"' in script and "duration: 1000" in script
    assert "prefers-reduced-motion: reduce" in script and "no-motion" in script  # at once for visitors who ask
    css = (static / "css/site.css").read_text(encoding="utf-8")
    assert ".list-filter[open]:not(.shutting) > summary::before { rotate: 90deg; }" in css
