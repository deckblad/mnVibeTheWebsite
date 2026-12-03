"""Template helpers: {% load mnvibe %}."""

from urllib.parse import quote_plus, urlsplit

from django import template

from mnvibe.core import embeds, formatting

register = template.Library()


@register.simple_tag
def show_dates(event, with_time=False):
    """{% show_dates event %} or {% show_dates event True %}."""
    return formatting.date_range(event.starts_at, event.ends_at, with_time=with_time)


@register.filter
def long_datetime(value):
    return formatting.long_datetime(value) if value else ""


@register.filter
def price(value):
    """$20.00, or Free."""
    if value is None:
        return ""
    return "Free" if value == 0 else f"${value:,.2f}"


@register.filter
def player_url(url):
    return embeds.player_url(url)


@register.filter
def link_text(link):
    """A link's title, or its host name when the title is missing."""
    return link.title or urlsplit(link.url).hostname or link.url


@register.filter
def maps_url(venue):
    """Google Maps search link for a venue's address, as on the old site."""
    parts = [venue.street, venue.city, venue.state, venue.postal_code, venue.country]
    query = " ".join(p for p in parts if p)
    return f"https://www.google.com/maps/search/?api=1&query={quote_plus(query)}" if query else ""


@register.simple_tag(takes_context=True)
def page_url(context, number):
    """URL of 1-based page ``number``, keeping other query parameters.

    The URL uses the legacy zero-based ``?page=N`` (omitted for page 1).
    """
    params = context["request"].GET.copy()
    params.pop("page", None)
    if number > 1:
        params["page"] = number - 1
    query = params.urlencode()
    return f"?{query}" if query else context["request"].path
