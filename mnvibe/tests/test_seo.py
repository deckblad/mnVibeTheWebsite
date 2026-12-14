"""Sitemap, feeds, robots.txt, favicon, and what each page tells search
engines and link previews (description, canonical address, picture,
schema.org data)."""

import json
import re
from datetime import timedelta

import pytest
from django.utils import timezone

from mnvibe.articles.models import Article
from mnvibe.core.models import Status
from mnvibe.directory.models import Artist, Venue
from mnvibe.events.models import LineupSlot
from mnvibe.releases.models import Release

from .helpers import show

pytestmark = pytest.mark.django_db
PUBLISHED, DRAFT = Status.PUBLISHED, Status.DRAFT


@pytest.fixture(autouse=True)
def site(settings):
    settings.SITE_DOMAIN = "mnvibe.com"
    settings.ACCOUNT_DEFAULT_HTTP_PROTOCOL = "https"


def test_sitemap_lists_published_pages_only(client):
    Artist.objects.create(title="DJ Blue", status=PUBLISHED)
    Artist.objects.create(title="Secret Act", status=DRAFT)
    show()
    Article.objects.create(title="Scene Report", status=PUBLISHED)
    page = client.get("/sitemap.xml").content.decode()
    assert "<loc>https://mnvibe.com/artist/dj-blue</loc>" in page
    assert "secret-act" not in page
    assert "<loc>https://mnvibe.com/show/warehouse-night</loc>" in page
    assert "<loc>https://mnvibe.com/article/scene-report</loc>" in page
    assert "<loc>https://mnvibe.com/shows</loc>" in page and "<loc>https://mnvibe.com/artists</loc>" in page


def test_site_feed_has_articles_shows_and_releases(client):
    Article.objects.create(title="Scene Report", status=PUBLISHED, summary="<p>All about it &amp; more.</p>")
    show()
    Release.objects.create(title="Deep Mix", kind=Release.Kind.PERFORMANCE, status=PUBLISHED)
    Release.objects.create(title="Hidden EP", kind=Release.Kind.RELEASE, status=DRAFT)
    feed = client.get("/rss.xml").content.decode()
    assert "<title>Scene Report</title>" in feed and "<title>Warehouse Night</title>" in feed
    assert "<title>Deep Mix</title>" in feed and "Hidden EP" not in feed
    assert "<link>https://mnvibe.com/article/scene-report</link>" in feed
    assert "All about it &amp; more." in feed


def test_section_feeds(client):
    show("Announced first", days=2, published_at=timezone.now() - timedelta(days=3))
    show("Announced last", days=10, published_at=timezone.now() - timedelta(days=1))
    show("Gone", days=-30)
    show("Called off", days=5, cancelled=True, published_at=timezone.now() - timedelta(days=5))
    Release.objects.create(title="Deep Mix", kind=Release.Kind.PERFORMANCE, status=PUBLISHED)
    Release.objects.create(title="New EP", kind=Release.Kind.RELEASE, status=PUBLISHED)
    shows = client.get("/shows/rss.xml").content.decode()
    titles = re.findall(r"<item><title>([^(<]+) \(", shows)
    assert titles == ["Announced last", "Announced first", "CANCELLED: Called off"]
    assert "Deep Mix" in client.get("/performances/rss.xml").content.decode()
    assert "Deep Mix" not in client.get("/releases/rss.xml").content.decode()
    assert client.get("/articles/rss.xml").status_code == 200
    assert 'href="/shows/rss.xml"' in client.get("/shows").content.decode()


def test_feed_entries_carry_content_and_categories(client):
    from mnvibe.core.models import Genre
    from mnvibe.events.models import EventPrice

    venue = Venue.objects.create(title="The Warehouse", city="Minneapolis", status=PUBLISHED)
    artist = Artist.objects.create(title="DJ Blue", status=PUBLISHED)
    techno = Genre.objects.create(name="Techno", slug="techno")
    event = show(venue=venue, age_limit="21", body='<p>Bring <a href="/artist/dj-blue">friends</a>.</p>')
    event.genres.add(techno)
    LineupSlot.objects.create(event=event, artist=artist)
    EventPrice.objects.create(event=event, amount=15, description="Presale")
    feed = client.get("/shows/rss.xml").content.decode()
    assert 'xmlns:content="http://purl.org/rss/1.0/modules/content/"' in feed
    content = re.search(r"<content:encoded>(.*?)</content:encoded>", feed, re.DOTALL)[1]
    assert "Presale: $15.00" in content and "21+" in content and "Lineup:" in content
    assert 'href="https://mnvibe.com/artist/dj-blue"' in content
    assert "<category>Techno</category><category>DJ Blue</category><category>The Warehouse</category>" in feed


def test_entry_feeds(client):
    from mnvibe.core.models import Genre

    venue = Venue.objects.create(title="The Warehouse", status=PUBLISHED)
    artist = Artist.objects.create(title="DJ Blue", status=PUBLISHED)
    techno = Genre.objects.create(name="Techno", slug="techno")
    here = show("At The Warehouse", venue=venue)
    LineupSlot.objects.create(event=here, artist=artist)
    show("Elsewhere")
    mix = Release.objects.create(title="Deep Mix", kind=Release.Kind.PERFORMANCE, status=PUBLISHED)
    mix.artists.add(artist)
    mix.genres.add(techno)
    venue_feed = client.get(f"{venue.get_absolute_url()}/rss.xml").content.decode()
    assert "At The Warehouse" in venue_feed and "Elsewhere" not in venue_feed and "Deep Mix" not in venue_feed
    artist_feed = client.get(f"{artist.get_absolute_url()}/rss.xml").content.decode()
    assert "At The Warehouse" in artist_feed and "Deep Mix" in artist_feed and "Elsewhere" not in artist_feed
    genre_feed = client.get("/genre/techno/rss.xml").content.decode()
    assert "Deep Mix" in genre_feed and "At The Warehouse" not in genre_feed
    assert client.get("/promoter/nobody/rss.xml").status_code == 404
    assert 'href="/artist/dj-blue/rss.xml"' in client.get("/artist/dj-blue").content.decode()


def test_robots_txt(client, settings):
    settings.ENVIRONMENT = "staging"
    assert client.get("/robots.txt").content.decode() == "User-agent: *\nDisallow: /\n"
    settings.ENVIRONMENT = "production"
    robots = client.get("/robots.txt").content.decode()
    assert "Disallow: /account/" in robots and "Disallow: /*/edit$" in robots
    assert "Sitemap: https://mnvibe.com/sitemap.xml" in robots


def test_favicon(client):
    assert client.get("/favicon.ico")["Location"].startswith("/static/img/favicon")
    assert 'rel="icon"' in client.get("/").content.decode()


def test_show_page_description_preview_and_event_data(client):
    venue = Venue.objects.create(title="Black Hart", city="St. Paul", status=PUBLISHED)
    event = show(venue=venue, body="<p>Techno <b>all</b> night.</p>", tickets_url="https://tix.example/1")
    LineupSlot.objects.create(event=event, artist=Artist.objects.create(title="DJ Blue", status=PUBLISHED))
    page = client.get("/show/warehouse-night").content.decode()
    assert '<link rel="canonical" href="https://mnvibe.com/show/warehouse-night">' in page
    assert re.search(r'<meta name="description" content="\w{3}, \w{3} \d+(st|nd|rd|th) \d{4}, \d+(:\d\d)?[ap]m at Black Hart, St. Paul. '
                     r'Techno all night.">', page)
    assert '<meta name="twitter:card" content="summary">' in page  # no flyer: the site picture
    assert "/static/img/share.png" in page
    data = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', page).group(1))
    assert data["@type"] == "MusicEvent" and data["location"]["name"] == "Black Hart"
    assert data["performer"][0]["name"] == "DJ Blue" and data["offers"]["url"] == "https://tix.example/1"
    assert data["eventStatus"].endswith("EventScheduled")


def test_article_data_and_list_page_canonical(client):
    article = Article.objects.create(title="Scene </script> Report", status=PUBLISHED, summary="Short.")
    page = client.get(article.get_absolute_url()).content.decode()
    raw = re.search(r'<script type="application/ld\+json">(.*?)</script>', page).group(1)
    assert "</script>" not in raw and json.loads(raw)["headline"] == "Scene </script> Report"
    assert '<meta property="og:type" content="article">' in page
    assert '<link rel="canonical" href="https://mnvibe.com/articles?page=2">' in client.get("/articles?page=2&x=1") \
        .content.decode() or client.get("/articles?page=2").status_code == 404


def test_list_pages_preview_as_site_name_and_page_title(client):
    assert '<meta property="og:title" content="mnVibe: Shows">' in client.get("/shows").content.decode()
    home = client.get("/").content.decode()
    assert "<title>mnVibe</title>" in home and '<meta property="og:title" content="mnVibe">' in home
    search = client.get("/search", {"keys": "a&b"}).content.decode()
    assert "<title>Search: a&amp;b | mnVibe</title>" in search
    assert '<meta property="og:title" content="mnVibe: Search: a&amp;b">' in search
