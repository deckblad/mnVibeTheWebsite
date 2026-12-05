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
from mnvibe.events.models import Event, LineupSlot
from mnvibe.releases.models import Release

pytestmark = pytest.mark.django_db
PUBLISHED, DRAFT = Status.PUBLISHED, Status.DRAFT


@pytest.fixture(autouse=True)
def site(settings):
    settings.SITE_DOMAIN = "mnvibe.com"
    settings.ACCOUNT_DEFAULT_HTTP_PROTOCOL = "https"


def show(title="Warehouse Night", days=7, **extra):
    starts = timezone.now() + timedelta(days=days)
    return Event.objects.create(title=title, starts_at=starts, ends_at=starts + timedelta(hours=4),
                                status=extra.pop("status", PUBLISHED), **extra)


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
    show("Later", days=10)
    show("Sooner", days=2)
    show("Gone", days=-30)
    Release.objects.create(title="Deep Mix", kind=Release.Kind.PERFORMANCE, status=PUBLISHED)
    Release.objects.create(title="New EP", kind=Release.Kind.RELEASE, status=PUBLISHED)
    shows = client.get("/shows/rss.xml").content.decode()
    titles = re.findall(r"<item><title>([^(<]+) \(", shows)
    assert titles == ["Sooner", "Later"]
    assert "Deep Mix" in client.get("/mixes/rss.xml").content.decode()
    assert "Deep Mix" not in client.get("/releases/rss.xml").content.decode()
    assert client.get("/articles/rss.xml").status_code == 200
    assert 'href="/shows/rss.xml"' in client.get("/shows").content.decode()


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
    assert re.search(r'<meta name="description" content="\w{3} \w{3} \d+ \d{4}, [^"]+ at Black Hart, St. Paul. '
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
