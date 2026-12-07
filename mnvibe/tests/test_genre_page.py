"""A genre's page: Shows, Performances and Releases tabs, each a two-wide list."""

import pytest

from mnvibe.core.models import Genre, Status
from mnvibe.releases.models import Release

from .helpers import show

pytestmark = pytest.mark.django_db


def test_tabs_for_shows_performances_and_releases(client):
    genre = Genre.objects.create(name="Drum & Bass")
    for title, days in (("Old Night", -30), ("Next Night", 10)):
        show(title, days).genres.add(genre)
    show("Other Genre Night", 5)
    mix = Release.objects.create(title="Rollers Mix", kind=Release.Kind.PERFORMANCE, status=Status.PUBLISHED)
    record = Release.objects.create(title="Amen EP", kind=Release.Kind.RELEASE, status=Status.PUBLISHED)
    draft = Release.objects.create(title="Secret EP", kind=Release.Kind.RELEASE, status=Status.DRAFT)
    for release in (mix, record, draft):
        release.genres.add(genre)

    html = client.get("/genre/drum-bass").content.decode()
    assert "<title>Drum &amp; Bass | mnVibe</title>" in html
    assert '<nav class="tabs" aria-label="Drum &amp; Bass">' in html
    assert '<a href="/genre/drum-bass" aria-current="page">Shows</a>' in html
    assert '<a href="/genre/drum-bass/performances">Performances</a>' in html
    assert '<a href="/genre/drum-bass/releases">Releases</a>' in html
    assert '<div class="row-grid">' in html
    assert html.index("Next Night") < html.index("Old Night") and "Other Genre Night" not in html

    html = client.get("/genre/drum-bass/performances").content.decode()
    assert "<title>Drum &amp; Bass Performances | mnVibe</title>" in html
    assert '<a href="/genre/drum-bass/performances" aria-current="page">Performances</a>' in html
    assert "Rollers Mix" in html and "Amen EP" not in html

    html = client.get("/genre/drum-bass/releases").content.decode()
    assert "Amen EP" in html and "Rollers Mix" not in html and "Secret EP" not in html


def test_empty_tab_and_unknown_genre(client):
    Genre.objects.create(name="Gabber")
    assert "<p>No performances.</p>" in client.get("/genre/gabber/performances").content.decode()
    assert client.get("/genre/nope/releases").status_code == 404
