"""Suggestions while typing in the header search box: names and titles, matched at the start of words."""

from datetime import timedelta

import pytest
from django.utils import timezone

from mnvibe.core.models import Genre, Status
from mnvibe.core.search import SUGGESTIONS
from mnvibe.directory.models import Artist, Venue
from mnvibe.events.models import LineupSlot
from mnvibe.releases.models import Release

from .helpers import show

pytestmark = pytest.mark.django_db
PUBLISHED = Status.PUBLISHED


def suggest(client, keys):
    response = client.get("/search/suggest", {"keys": keys})
    assert response.status_code == 200 and response["Content-Type"] == "application/json"
    return response.json()["results"]


def titles(client, keys):
    return [row["title"] for row in suggest(client, keys)]


def test_matches_the_start_of_words_in_names_only(client):
    Artist.objects.create(title="DJ Blue Funk", status=PUBLISHED, body="<p>Techno all night.</p>")
    Artist.objects.create(title="Bluetooth", status=PUBLISHED)
    Artist.objects.create(title="Hidden Blues", status=Status.DRAFT)
    assert titles(client, "blu") == ["Bluetooth", "DJ Blue Funk"]  # starts with it first
    assert titles(client, "funk blue") == ["DJ Blue Funk"]  # every word, any order
    assert titles(client, "lue") == []  # not inside a word
    assert titles(client, "techno") == []  # not the text


def test_accents_and_case_dont_matter(client):
    Artist.objects.create(title="LEÆTHER STRIP", status=PUBLISHED)
    Venue.objects.create(title="Café Sonar", city="Minneapolis", status=PUBLISHED)
    assert titles(client, "leæther") == ["LEÆTHER STRIP"]
    assert titles(client, "cafe") == ["Café Sonar"]


def test_rows_carry_the_type_detail_and_address(client):
    Venue.objects.create(title="Black Hart", city="St. Paul", status=PUBLISHED)
    party = show("Black Hart Birthday", 3)
    rows = suggest(client, "black hart")
    assert rows[0] == {"title": "Black Hart", "label": "Venue", "detail": "St. Paul", "url": "/venue/black-hart"}
    assert rows[1]["label"] == "Show" and rows[1]["url"] == party.get_absolute_url() and rows[1]["detail"]


def test_ranking_and_limit(client):
    Genre.objects.create(name="Techno")
    show("Techno Night Past", -400)
    show("Techno Night", 5)
    Artist.objects.create(title="Detroit Techno", status=PUBLISHED)
    Artist.objects.create(title="Technodoll", status=PUBLISHED)
    rows = suggest(client, "techno")
    # Directory and genre names first (starting with it first), then shows newest date first.
    assert [r["title"] for r in rows] == ["Techno", "Technodoll", "Detroit Techno", "Techno Night", "Techno Night Past"]
    for i in range(SUGGESTIONS):
        Artist.objects.create(title=f"Techno {i}", status=PUBLISHED)
    assert len(suggest(client, "techno")) == SUGGESTIONS


def test_shows_an_artist_plays_are_suggested(client):
    dvs1 = Artist.objects.create(title="DVS1", status=PUBLISHED)
    Artist.objects.create(title="Autokinetic", status=PUBLISHED, body="<p>Played with DVS1.</p>")
    old, new = show("Warehouse", -30), show("Basement", 10)
    for party in (old, new):
        LineupSlot.objects.create(event=party, artist=dvs1)
    show("Other Night", 3)
    assert titles(client, "dvs1") == ["DVS1", "Basement", "Warehouse"]


def test_shows_and_media_mix_newest_first(client):
    show("Acid Night Old", -60)
    show("Acid Night", 10)
    Release.objects.create(title="Acid Mix", kind=Release.Kind.PERFORMANCE, status=PUBLISHED,
                           published_at=timezone.now() - timedelta(days=20))
    Release.objects.create(title="Acid EP", kind=Release.Kind.RELEASE, status=PUBLISHED,
                           published_at=timezone.now() - timedelta(days=90))
    assert titles(client, "acid") == ["Acid Night", "Acid Mix", "Acid Night Old", "Acid EP"]


def test_short_or_empty_keys(client):
    Artist.objects.create(title="A", status=PUBLISHED)
    assert suggest(client, "") == [] and suggest(client, "  !! ") == []
    assert titles(client, "a") == ["A"]  # the box asks from 2 letters, but one works
    assert suggest(client, "x" * 500) == []  # long input is cut short, not an error


def test_header_box_points_at_suggestions(client):
    html = client.get("/").content.decode()
    assert 'id="search-keys" name="keys" value="" data-suggest="/search/suggest"' in html
