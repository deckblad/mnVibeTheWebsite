"""What search engines, feed readers and link previews see of a page: a
short plain-text description, a picture, the page's canonical address,
and structured data (schema.org JSON-LD) for shows and articles.

Used by the {% seo_meta %} tag (every page's <head>), the feeds and the
sitemap. Addresses always use SITE_DOMAIN, whichever host was asked.
"""

import html
import re

from django.conf import settings
from django.templatetags.static import static
from django.utils import timezone
from django.utils.html import strip_tags
from django.utils.text import Truncator

#: Longest description, in characters (what search results show).
DESCRIPTION_LENGTH = 200
SITE_NAME = "mnVibe"
#: For pages without their own text. To move to back-office settings later.
SITE_DESCRIPTION = "Minnesota electronic music: shows, artists, venues, mixes, releases and stories."


def absolute(path: str) -> str:
    """``path`` on the canonical site, e.g. https://mnvibe.com/show/x."""
    if path.startswith(("http://", "https://")):
        return path
    return f"{settings.ACCOUNT_DEFAULT_HTTP_PROTOCOL}://{settings.SITE_DOMAIN}{path}"


def plain(text: str, length: int = DESCRIPTION_LENGTH) -> str:
    """Rich text as one line of plain text, cut at a word near ``length``."""
    text = re.sub(r"\s+", " ", html.unescape(strip_tags(text or ""))).strip()
    return Truncator(text).chars(length) if length else text


def kind_of(item) -> str:
    return type(item).__name__


def when(event) -> str:
    """ "Sat Jan 9 2027, 10 pm" (Central time)."""
    if not event.starts_at:
        return ""
    local = timezone.localtime(event.starts_at)
    hour = local.strftime("%I").lstrip("0")
    minutes = "" if local.minute == 0 else local.strftime(":%M")
    return f"{local:%a %b} {local.day} {local.year}, {hour}{minutes} {local.strftime('%p').lower()}"


def description(item) -> str:
    """A plain-text description of ``item`` for search results, previews
    and feeds."""
    kind = kind_of(item)
    if kind == "Article":
        return plain(item.summary or item.body)
    if kind == "Event":
        where = ""
        if item.venue_id:
            where = f" at {item.venue}" + (f", {item.venue.city}" if item.venue.city else "")
        lead = f"{'Cancelled: ' if item.cancelled else ''}{when(item)}{where}".strip()
        body = plain(item.body, 0)
        return plain(f"{lead}. {body}" if lead and body else lead or body)
    if kind == "Venue":
        address = ", ".join(p for p in (item.street, item.city, item.state) if p)
        body = plain(item.body, 0)
        return plain(f"{address}. {body}" if address and body else address or body)
    if kind == "Release":
        artists = ", ".join(str(a) for a in item.artists.all())
        lead = f"{item.get_kind_display()}{' by ' + artists if artists else ''}"
        body = plain(item.body, 0)
        return plain(f"{lead}. {body}" if body else lead)
    return plain(getattr(item, "body", ""))


def image(item) -> str:
    """The absolute address of ``item``'s picture, or "" if it has none."""
    for field in ("image", "cover", "flyer"):
        picture = getattr(item, field, None)
        if picture:
            return absolute(picture.url)
    return ""


def default_image() -> str:
    return absolute(static("img/share.png"))


def structured_data(item) -> dict | None:
    """schema.org data for shows (MusicEvent) and articles (Article)."""
    kind = kind_of(item)
    if kind == "Event" and item.starts_at:
        return _event(item)
    if kind == "Article":
        return _article(item)
    return None


def _event(event) -> dict:
    data = {
        "@context": "https://schema.org",
        "@type": "MusicEvent",
        "name": event.title,
        "url": absolute(event.get_absolute_url()),
        "startDate": timezone.localtime(event.starts_at).isoformat(),
        "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
        "eventStatus": "https://schema.org/Event" + ("Cancelled" if event.cancelled else "Scheduled"),
        "description": description(event),
    }
    if event.ends_at:
        data["endDate"] = timezone.localtime(event.ends_at).isoformat()
    picture = image(event)
    if picture:
        data["image"] = [picture]
    if event.venue_id:
        venue = event.venue
        data["location"] = {
            "@type": "Place", "name": venue.title, "url": absolute(venue.get_absolute_url()),
            "address": {
                "@type": "PostalAddress", "streetAddress": venue.street, "addressLocality": venue.city,
                "addressRegion": venue.state, "postalCode": venue.postal_code, "addressCountry": venue.country,
            },
        }
    performers = [{"@type": "MusicGroup", "name": slot.artist.title, "url": absolute(slot.artist.get_absolute_url())}
                  for slot in event.lineup.all() if slot.artist_id]
    if performers:
        data["performer"] = performers
    if event.tickets_url:
        data["offers"] = {"@type": "Offer", "url": event.tickets_url}
    return data


def _article(article) -> dict:
    data = {
        "@context": "https://schema.org",
        "@type": "Article",
        "headline": article.title,
        "url": absolute(article.get_absolute_url()),
        "description": description(article),
        "publisher": {"@type": "Organization", "name": SITE_NAME, "logo": default_image()},
    }
    if article.published_at:
        data["datePublished"] = article.published_at.isoformat()
    if article.updated_at:
        data["dateModified"] = article.updated_at.isoformat()
    if article.byline_id:
        data["author"] = {"@type": "Person", "name": str(article.byline)}
    picture = image(article)
    if picture:
        data["image"] = [picture]
    return data
