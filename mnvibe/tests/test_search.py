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
    # Each result is a card: the name, then its type (and any details after a "·").
    return [(kind, title) for title, kind in re.findall(
        r'<h2><a href="[^"]+">([^<]+)</a></h2>\s*<p class="card-about">([^<·]+?)(?: · [^<]*)?</p>', page)]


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


def test_directory_first_then_shows_and_media_newest_first(client):
    Promoter.objects.create(title="Jumpsuit", status=PUBLISHED)
    show("Jumpsuit", -100)
    show("Jumpsuit", 10)
    LineupSlot.objects.create(event=show("Basement", 3), artist=Artist.objects.create(title="DJ Jumpsuit",
                                                                                     status=PUBLISHED))
    show("Other Party", 5, body="<p>After the jumpsuit show.</p>")
    Release.objects.create(title="Jumpsuit Mix", kind=Release.Kind.PERFORMANCE, status=PUBLISHED,
                           published_at=timezone.now() - timedelta(days=50))
    Article.objects.create(title="Jumpsuit Report", status=PUBLISHED)
    found = results(client, "jumpsuit")
    assert found[:2] == [("Artist", "DJ Jumpsuit"), ("Promoter", "Jumpsuit")] or         found[:2] == [("Promoter", "Jumpsuit"), ("Artist", "DJ Jumpsuit")]  # directory pages first
    # Then shows (by their date) and media (by when published) whose title or lineup matches, newest first.
    assert found[2:6] == [("Show", "Jumpsuit"), ("Show", "Basement"), ("Performance", "Jumpsuit Mix"),
                          ("Show", "Jumpsuit")]
    # Then the rest, with what only mentions it in its text.
    assert set(found[6:]) == {("Stuff", "Jumpsuit Report"), ("Show", "Other Party")}
    page = client.get("/search", {"keys": "jumpsuit"}).content.decode()
    assert page.index(f"{timezone.localtime(timezone.now() + timedelta(days=10)).year}") < page.index("Other Party")


def test_directory_matches_always_come_before_shows_and_audio(client):
    show("Acid Rain", 5)  # the title matches exactly
    Release.objects.create(title="Acid Rain", kind=Release.Kind.PERFORMANCE, status=PUBLISHED)
    Artist.objects.create(title="Acid Rainbow Collective", status=PUBLISHED, body="<p>Plays acid.</p>")
    Label.objects.create(title="Acid Rain Records", status=PUBLISHED)
    found = results(client, "acid rain")
    assert {k for k, _ in found[:2]} == {"Artist", "Label"}
    assert {k for k, _ in found[2:]} == {"Show", "Performance"}

def test_directory_pages_go_first_only_when_their_name_matches(client):
    Artist.objects.create(title="DVS1", status=PUBLISHED)
    Artist.objects.create(title="Autokinetic", status=PUBLISHED, body="<p>Played with DVS1.</p>")
    show("Warehouse", 5, body="<p>DVS1 all night.</p>")
    Release.objects.create(title="DVS1 Live", kind=Release.Kind.PERFORMANCE, status=PUBLISHED)
    found = results(client, "dvs1")
    assert found[:2] == [("Artist", "DVS1"), ("Performance", "DVS1 Live")]
    # Only their text mentions DVS1 (a bio, a show's description): at the bottom.
    assert set(found[2:]) == {("Artist", "Autokinetic"), ("Show", "Warehouse")}


def test_close_spellings_are_found_but_not_ranked_as_name_matches(client):
    Artist.objects.create(title="DJ Neko", status=PUBLISHED)
    Artist.objects.create(title="DJ Nobu", status=PUBLISHED)  # close enough to "neko" to be found
    LineupSlot.objects.create(event=show("Cat Party", 5), artist=Artist.objects.get(title="DJ Neko"))
    found = results(client, "dj neko")
    assert found == [("Artist", "DJ Neko"), ("Show", "Cat Party"), ("Artist", "DJ Nobu")]


def test_genres_go_first_when_their_name_matches(client):
    show("Techno Bunker", 5)
    Artist.objects.create(title="Technodoll", status=PUBLISHED)
    Genre.objects.create(name="Techno")
    found = results(client, "techno")
    assert found[0] == ("Genre", "Techno") and found[1] == ("Artist", "Technodoll")
    assert found[-1] == ("Show", "Techno Bunker")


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
