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


def test_show_detail_order_matches_legacy(client, site):
    html = client.get(site["upcoming"].get_absolute_url()).content.decode()
    order = ["<h1>Next Party", ">Venue<", ">Time<", ">Promoter<", ">Artists<", ">Genres<"]
    positions = [html.index(marker) for marker in order]
    assert positions == sorted(positions)


def test_entry_pages_list_their_shows_and_releases(client, site):
    s = site
    assert "Next Party" in client.get(s["artist"].get_absolute_url()).content.decode()  # in the lineup
    assert "Live at Communion" in client.get(s["artist"].get_absolute_url()).content.decode()
    assert "Next Party" in client.get(s["promoter"].get_absolute_url()).content.decode()
    label_page = client.get(s["label"].get_absolute_url()).content.decode()
    assert "Last Party" in label_page and "Number Nine" in label_page  # presented + released


def test_player_embeds_only_known_hosts(client, site):
    html = client.get(site["mix"].get_absolute_url()).content.decode()
    assert 'src="https://w.soundcloud.com/player/?url=' in html
    site["mix"].embed_url = "https://evil.example/page"
    site["mix"].save()
    html = client.get(site["mix"].get_absolute_url()).content.decode()
    assert "<iframe" not in html and "https://evil.example/page" in html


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



def test_venue_has_maps_link(client, site):
    html = client.get(site["venue"].get_absolute_url()).content.decode()
    assert "https://www.google.com/maps/search/?api=1&amp;query=1415+University+Ave+W" in html


def test_home_starts_with_shows_and_has_no_article(client, site):
    html = client.get("/").content.decode()
    assert "The State of Things" not in html  # articles are under Stuff only
    assert html.index("<h2>Shows</h2>") < html.index("<h2>Recordings</h2>")
    assert "img/logo" in html
