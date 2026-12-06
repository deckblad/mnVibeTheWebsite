"""Template helpers: {% load mnvibe %}."""

from urllib.parse import quote_plus, urlsplit

from django import template
from django.utils.safestring import mark_safe

from mnvibe.core import embeds, formatting, maps, thumbnails, waveforms

register = template.Library()


@register.simple_tag
def show_dates(event, with_time=False):
    """{% show_dates event %} or {% show_dates event True %}."""
    return formatting.date_range(event.starts_at, event.ends_at, with_time=with_time)


@register.simple_tag
def show_times(event, with_date=False):
    """{% show_times event %}: start time and length for show lists; with
    True, the start date too (lists not grouped by day)."""
    return formatting.start_and_length(event.starts_at, event.ends_at, with_date=with_date)


@register.simple_tag
def by_day(events):
    """{% by_day events as days %}: shows grouped by the day they start, in
    the list's own order: [{"day", "heading", "events"}]. Days with no shows
    aren't listed."""
    days = []
    for event in events:
        day = formatting._local(event.starts_at).date() if event.starts_at else None
        if not days or days[-1]["day"] != day:
            days.append({"day": day, "heading": formatting.day_heading(day) if day else "Date to be announced",
                         "events": []})
        days[-1]["events"].append(event)
    return days


@register.filter
def short_date(value):
    """Sat, Dec 12 2026."""
    return formatting.short_date(value) if value else ""


@register.filter
def short_datetime(value):
    """Sat, Dec 12 2026, 10pm."""
    return formatting.short_datetime(value) if value else ""


@register.filter
def long_datetime(value):
    return formatting.long_datetime(value) if value else ""


@register.filter
def player(url):
    """{"src", "height", "video"} for a recording's embed_url, or None."""
    return embeds.player(url)


@register.filter
def thumb(fieldfile, size):
    """URL of an image's resized copy ("small" or "large"), or of
    the original until the copy exists."""
    return thumbnails.url(fieldfile, size)


@register.filter
def is_wide(fieldfile):
    """True for a picture at least 25% wider than it is tall (shown full width)."""
    return thumbnails.is_wide(fieldfile)


@register.filter
def waveform(fieldfile):
    """URL of an audio file's waveform data, or "" until it's been made."""
    return waveforms.url(fieldfile)


@register.filter
def web_url(url):
    """``url`` if it's an http(s) address, else "" (never javascript: etc.)."""
    return url if urlsplit(url or "").scheme in ("http", "https") else ""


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


@register.filter
def map_embed_url(venue):
    """Google map of a venue (Maps Embed API), or "" without a key or address."""
    return maps.embed_url(venue)


@register.simple_tag(takes_context=True)
def page_url(context, number):
    """URL of page ``number``, keeping other query parameters (e.g. genre
    filters). Page 1 has no ``page`` parameter."""
    params = context["request"].GET.copy()
    params.pop("page", None)
    if number > 1:
        params["page"] = number
    query = params.urlencode()
    return f"?{query}" if query else context["request"].path


@register.simple_tag
def page_numbers(page, around=2):
    """{% page_numbers page as numbers %}: the page numbers to link to: the
    first, the last, and those near the current page, with None where some
    are skipped. 1 … 4 5 [6] 7 8 … 131."""
    last, current = page.paginator.num_pages, page.number
    shown = sorted({1, last, *range(max(1, current - around), min(last, current + around) + 1)})
    numbers = []
    for n in shown:
        if numbers and n - numbers[-1] > 1:
            numbers.append(None)
        numbers.append(n)
    return numbers


@register.inclusion_tag("includes/edit_links.html", takes_context=True)
def edit_links(context, item):
    """On a public page: an Edit link for people who may edit the item; its
    publication status when it isn't published (only people allowed to
    preview it can reach the page then), with the moderator's note if it
    was rejected; and, for a member with changes waiting for review, a
    notice saying so."""
    from mnvibe.core.models import Status
    from mnvibe.core.permissions import can_edit
    from mnvibe.moderation import held

    user = context["request"].user
    status = getattr(item, "status", Status.PUBLISHED)
    editable = can_edit(user, item)
    note = getattr(item, "moderation_note", "") if status == Status.REJECTED else ""
    base = f"/{item.url_prefix}/{item.slug}"
    return {
        "csrf_token": context.get("csrf_token"),
        "edit_url": f"{base}/edit" if editable else "",
        "status_label": item.get_status_display() if status != Status.PUBLISHED else "",
        "rejection_note": note,
        "waiting": editable and held.waiting_change(user, item) is not None,
        "returned": held.returned_change(user, item) if editable else None,
    }


@register.simple_tag
def invites_count(user):
    """How many invitations wait for the member (the Invites (N) tab), one
    per repeating show."""
    from mnvibe.accounts.views import _one_per_series, pending_invites

    return len(_one_per_series(pending_invites(user))) if user.is_authenticated else 0


@register.simple_tag
def rejected_count(user):
    """How many of the member's submissions were rejected lately (the
    Rejected Submissions (N) tab in Account settings)."""
    from mnvibe.accounts.views import recent_rejections

    return recent_rejections(user).count() if user.is_authenticated else 0


#: Main menu sections, and the pages that belong to each: url name -> section.
SECTIONS = {
    "shows": "shows", "shows-upcoming": "shows", "shows-just-announced": "shows", "shows-past": "shows",
    "show": "shows", "mixes": "mixes", "releases": "releases", "articles": "articles", "article": "articles",
}


@register.simple_tag(takes_context=True)
def main_menu_current(context, section):
    """aria-current for a main menu link: "page" on the section's own page,
    "true" on pages inside it (a show, a recording, an article), else "".
    A recording belongs to Performances or Releases by its type."""
    match = getattr(context.get("request"), "resolver_match", None)
    name = match.url_name if match else ""
    here = SECTIONS.get(name, "")
    if name == "release" and context.get("release") is not None:
        here = "mixes" if context["release"].kind == "performance" else "releases"
    if here != section:
        return ""
    return "page" if name == section else "true"


#: Day-line glyphs, Monday first, so each day of the week always gets the same mark.
_GREY, _LINE, _MID, _ORANGE = "#a7adbb", "#4f5563", "#6b7180", "#ef9762"
_DAY_GLYPHS = [
    (34, (f'<path d="M0 11L7 1H11L4 11Z" fill="{_LINE}"/><path d="M11 11L18 1H22L15 11Z" fill="{_MID}"/>'
          f'<path d="M22 11L29 1H33L26 11Z" fill="{_GREY}"/>')),                                    # Mon: triple slash
    (22, f'<path d="M1 1h6v10H1" fill="none" stroke="{_GREY}"/><rect x="12" y="4" width="4" height="4" fill="{_ORANGE}"/>'),  # Tue: end bracket
    (30, f'<path d="M0 6h29M1 2v8M8 4v4M15 2v8M22 4v4M29 2v8" stroke="{_GREY}"/>'),           # Wed: ruler ticks
    (20, f'<path d="M1 1l5 5-5 5M9 1l5 5-5 5" fill="none" stroke="{_ORANGE}" stroke-width="1.5"/>'),  # Thu: double chevron
    (34, f'<path d="M5 2v8M1 6h8M17 2v8M13 6h8M29 2v8M25 6h8" stroke="{_GREY}"/>'),           # Fri: plus marks
    (12, f'<path d="M0 1h11v10" fill="none" stroke="{_GREY}" stroke-width="1.5"/>'),          # Sat: corner tick
    (26, (f'<circle cx="3" cy="6" r="2.5" fill="{_GREY}"/><circle cx="12" cy="6" r="1.8" fill="{_GREY}"/>'
          f'<circle cx="20" cy="6" r="1.1" fill="{_GREY}"/>')),                                    # Sun: dot trail
]


@register.simple_tag
def day_glyph(day):
    """{% day_glyph d.day %}: the decorative mark for that day of the week (hidden from screen readers)."""
    if not day:
        return ""
    width, body = _DAY_GLYPHS[day.weekday()]
    return mark_safe(f'<svg class="day-glyph" aria-hidden="true" focusable="false" width="{width}" height="12" '
                     f'viewBox="0 0 {width} 12">{body}</svg>')
