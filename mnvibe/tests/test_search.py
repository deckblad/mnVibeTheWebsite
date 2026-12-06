"""Site search: what's searched, how it matches, ranking, the Type filter,
and the search box in the main menu."""

import re
from datetime import timedelta

import pytest
from django.utils import timezone

from mnvibe.articles.models import Article
from mnvibe.core.models import Genre, Status
from mnvibe.directory.models import Artist, Label, Promoter, Venue
from mnvibe.events.models import LineupSlot
from mnvibe.releases.models import Release, ReleaseCredit

from .helpers import show

pytestmark = pytest.mark.django_db
PUBLISHED = Status.PUBLISHED


def results(client, keys, **params):
    page = client.get("/search", {"keys": keys, **params}).content.decode()
    return [(kind, title) for kind, title in re.findall(
        r'class="result-type">([^<]+)</span>\s*<div class="result-main"><a href="[^"]+">([^<]+)</a>', page)]


def test_finds_titles_text_and_connected_names(client):
    venue = Venue.objects.create(title="Black Hart", city="St. Paul", status=PUBLISHED)
    dj = Artist.objects.create(title="DJ Blue Funk", status=PUBLISHED)
    party = show("Warehouse Night", 5, venue=venue, body="<p>Deep grooves till late.</p>")
    LineupSlot.objects.create(event=party, artist=dj)
    party.genres.add(Genre.objects.create(name="Techno"))
    record = Release.objects.create(title="Moon EP", kind=Release.Kind.RELEASE, status=PUBLISHED,
                                    label=Label.objects.create(title="Twin Town", status=PUBLISHED))
    ReleaseCredit.objects.create(release=record, artist=dj)
    Article.objects.create(title="Scene Report", summary="All about grooves.", status=PUBLISHED)

    assert ("Show", "Warehouse Night") in results(client, "black hart")  # its venue
    assert ("Show", "Warehouse Night") in results(client, "blue funk")  # its lineup
    assert ("Release", "Moon EP") in results(client, "blue funk")  # its artists
    assert ("Release", "Moon EP") in results(client, "twin town")  # its label
    assert ("Show", "Warehouse Night") in results(client, "techno")  # its genre
    assert ("Genre", "Techno") in results(client, "techno")
    assert ("Venue", "Black Hart") in results(client, "st paul")  # a venue's city
    found = results(client, "groove")  # word forms in text: "grooves"
    assert ("Show", "Warehouse Night") in found and ("Stuff", "Scene Report") in found


def test_partial_words_typos_and_accents(client):
    Artist.objects.create(title="Décadence Crew", status=PUBLISHED)
    Artist.objects.create(title="Technologic", status=PUBLISHED)
    assert ("Artist", "Technologic") in results(client, "techno")  # start of a word
    assert ("Artist", "Décadence Crew") in results(client, "decadence")  # accents don't matter
    assert ("Artist", "Décadence Crew") in results(client, "decadance crew")  # close spelling


def test_one_list_best_first_with_hubs_and_upcoming_shows_first(client):
    Promoter.objects.create(title="Jumpsuit", status=PUBLISHED)
    show("Jumpsuit", -100)
    show("Jumpsuit", 10)
    show("Other Party", 3, body="<p>After the jumpsuit show.</p>")
    found = results(client, "jumpsuit")
    assert found[0] == ("Promoter", "Jumpsuit")  # same name: the directory page first
    assert found[1:3] == [("Show", "Jumpsuit"), ("Show", "Jumpsuit")]
    assert found[-1] == ("Show", "Other Party")  # only in the text
    page = client.get("/search", {"keys": "jumpsuit"}).content.decode()
    assert page.index(f"{(timezone.now() + timedelta(days=10)).year}") < page.index("Other Party")


def test_directory_matches_always_come_before_shows_and_audio(client):
    show("Acid Rain", 5)  # the title matches exactly
    Release.objects.create(title="Acid Rain", kind=Release.Kind.PERFORMANCE, status=PUBLISHED)
    Artist.objects.create(title="Acid Rainbow Collective", status=PUBLISHED, body="<p>Plays acid.</p>")
    Label.objects.create(title="Acid Rain Records", status=PUBLISHED)
    found = results(client, "acid rain")
    assert {k for k, _ in found[:2]} == {"Artist", "Label"}
    assert {k for k, _ in found[2:]} == {"Show", "Performance"}

def test_type_filter_and_published_only(client):
    Artist.objects.create(title="Night Shift", status=PUBLISHED)
    Release.objects.create(title="Night Shift Mix", kind=Release.Kind.PERFORMANCE, status=PUBLISHED)
    Artist.objects.create(title="Night Secret", status=Status.DRAFT)
    assert results(client, "night", type="performance") == [("Performance", "Night Shift Mix")]
    assert ("Artist", "Night Secret") not in results(client, "night")
    page = client.get("/search", {"keys": "night", "type": "artist"}).content.decode()
    assert '<option value="artist" selected>Artists</option>' in page


def test_series_dates_appear_once(client):
    from mnvibe.events.models import EventSeries

    starts = timezone.now() + timedelta(days=3)
    series = EventSeries.objects.create(title="Second Saturdays", slug="second-saturdays", rrule="FREQ=MONTHLY",
                                        first_start=starts, duration=timedelta(hours=4), until=starts.date())
    show("Second Saturdays", 3, series=series)
    show("Second Saturdays", 33, series=series)
    assert results(client, "second saturdays") == [("Show", "Second Saturdays")]
