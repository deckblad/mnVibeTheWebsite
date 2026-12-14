"""Google maps on venue pages and the venue form."""

import pytest

from mnvibe.core import maps
from mnvibe.core.models import Status
from mnvibe.directory.models import Venue

pytestmark = pytest.mark.django_db


@pytest.fixture
def venue():
    return Venue.objects.create(title="First Avenue", street="701 First Avenue North", city="Minneapolis",
                                postal_code="55403", status=Status.PUBLISHED)


def test_query_is_name_then_address(venue):
    assert maps.query(venue) == "First Avenue, 701 First Avenue North, Minneapolis, MN, 55403"


def test_venue_page_map_needs_a_key(client, venue, settings):
    settings.GOOGLE_MAPS_EMBED_KEY = ""
    page = client.get(venue.get_absolute_url()).content.decode()
    assert "maps/embed" not in page and "Map on Google Maps" in page
    assert "https://www.google.com/maps/search/?api=1&amp;query=701+First+Avenue+North" in page
    settings.GOOGLE_MAPS_EMBED_KEY = "test-key"
    page = client.get(venue.get_absolute_url()).content.decode()
    assert ('src="https://www.google.com/maps/embed/v1/place?key=test-key&amp;q=First+Avenue%2C+701+First+Avenue'
            in page)


def test_no_map_without_an_address(client, settings):
    settings.GOOGLE_MAPS_EMBED_KEY = "test-key"
    venue = Venue.objects.create(title="Secret Warehouse", street="", city="", status=Status.PUBLISHED)
    assert "maps/embed" not in client.get(venue.get_absolute_url()).content.decode()


def test_venue_form_previews_the_map(client, staff, venue, settings):
    settings.GOOGLE_MAPS_EMBED_KEY = ""
    assert "data-map-from" not in client.get(f"/venue/{venue.slug}/edit").content.decode()
    settings.GOOGLE_MAPS_EMBED_KEY = "test-key"
    page = client.get(f"/venue/{venue.slug}/edit").content.decode()
    assert 'data-map-from="id_title id_street id_city id_state id_postal_code"' in page
    assert "q=First+Avenue" in page
    assert 'class="map-empty" hidden' in page
    blank = client.get("/venue/add").content.decode()
    frame = blank[blank.index('<iframe class="map"'):]
    frame = frame[:frame.index(">")]
    assert " src=" not in frame and " hidden" in frame and "once there's an address" in blank  # no empty address
