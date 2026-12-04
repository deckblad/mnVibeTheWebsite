"""Google Maps for venues.

The venue page and the venue form show a Google map (the free Maps Embed
API). Google finds the place itself from the venue's name and address, the
same as typing them into Google Maps, so the site does no address lookups
of its own. Needs GOOGLE_MAPS_EMBED_KEY in .env (see docs/deployment.md);
without it, pages show only the "Map on Google Maps" link.
"""

from urllib.parse import urlencode

from django.conf import settings

EMBED_URL = "https://www.google.com/maps/embed/v1/place"
#: Venue fields that make up the search, in order.
QUERY_FIELDS = ("title", "street", "city", "state", "postal_code")


def query(venue) -> str:
    """ "First Avenue, 701 First Avenue North, Minneapolis, MN, 55403" """
    return ", ".join(str(v).strip() for v in (getattr(venue, f) for f in QUERY_FIELDS) if v and str(v).strip())


def embed_base() -> str:
    """The embed address without the place, or "" when there's no API key."""
    key = settings.GOOGLE_MAPS_EMBED_KEY
    return f"{EMBED_URL}?{urlencode({'key': key})}" if key else ""


def embed_url(venue) -> str:
    """Map of the venue, or "" without an API key or an address."""
    base = embed_base()
    if not base or not (venue.street or venue.city):
        return ""
    return f"{base}&{urlencode({'q': query(venue)})}"
