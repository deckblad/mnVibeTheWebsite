"""Template helpers: {% load mnvibe %}."""

import itertools
import re
from urllib.parse import quote_plus, urlsplit

from django import template
from django.contrib.contenttypes.models import ContentType
from django.utils import timezone
from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe

from mnvibe.core import embeds, formatting, maps, thumbnails, waveforms

register = template.Library()


@register.simple_tag
def contact_email():
    """{% contact_email as contact %}: the address the footer's Contact and the "contact us" links go to
    (Site settings: Contact address)."""
    from mnvibe.core.models import site_settings

    return site_settings().contact_email


@register.simple_tag
def show_dates(event, with_time=False, lines=False):
    """{% show_dates event %} or {% show_dates event True %}. With lines=True,
    a show over two or more days goes on two lines, the hyphen ending the first."""
    if not lines:
        return formatting.date_range(event.starts_at, event.ends_at, with_time=with_time)
    return _lines(formatting.date_range(event.starts_at, event.ends_at, with_time=with_time, joiner=TWO_LINES))


@register.simple_tag
def show_times(event, with_date=False, lines=False):
    """{% show_times event %}: start time and length for show lists; with
    True, the start date too (lists not grouped by day). lines=True as for
    show_dates."""
    if not lines:
        return formatting.start_and_length(event.starts_at, event.ends_at, with_date=with_date)
    return _lines(formatting.start_and_length(event.starts_at, event.ends_at, with_date=with_date, joiner=TWO_LINES))


#: Between the two days of a show on two lines: the hyphen ends the first line, held to the time before it by a
#: no-break space so it never wraps onto a line of its own.
TWO_LINES = "\u00a0-\n"


def _lines(text):
    return format_html_join(mark_safe("<br>"), "{}", ((line,) for line in text.split("\n")))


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


@register.simple_tag
def by_announced(items):
    """{% by_announced items as days %}: My Feed's shows, media and articles grouped by the day they were announced
    (a repeating show: when its first date was), in the list's own order, as by_day: [{"day", "heading", "events"}]."""
    days = []
    for item in items:
        day = formatting._local(getattr(item, "announced_at", None) or item.published_at).date()
        if not days or days[-1]["day"] != day:
            days.append({"day": day, "heading": formatting.day_heading(day), "events": []})
        days[-1]["events"].append(item)
    return days


@register.filter
def html_datetime(value):
    """A date and time for a <time datetime="..."> attribute: local time to the second, with its offset. (Django's
    date:'c' gives microseconds, which HTML doesn't allow: at most three digits after the second.)"""
    if not value:
        return ""
    return timezone.localtime(value).isoformat(timespec="seconds")


@register.filter
def short_date(value):
    """Sat, Dec 12 2026."""
    return formatting.short_date(value) if value else ""


@register.filter
def short_datetime(value):
    """Sat, Dec 12 2026, 10pm."""
    return formatting.short_datetime(value) if value else ""


@register.filter
def table_stamp(value):
    """2026/12/07 10:22pm (local time), for tables; the time may wrap under the date, never mid-way."""
    if not value:
        return ""
    from django.utils import timezone

    local = timezone.localtime(value)
    return format_html('<span class="nowrap">{}</span> <span class="nowrap">{}</span>',
                       local.strftime("%Y/%m/%d"), local.strftime("%I:%M%p").lower())


@register.filter
def long_date(value):
    return formatting.long_date(value) if value else ""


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
def item_number(item):
    """A card's item number, unique across the site: its content type's ID and its own, "18-001293"."""
    return f"{ContentType.objects.get_for_model(item).pk}-{item.pk:06d}"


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
def page_url(context, number, param="page", anchor=""):
    """URL of page ``number``, keeping other query parameters (e.g. genre
    filters). Page 1 has no ``page`` parameter. param: another name for it,
    where a page has several lists (My Feed's sections); anchor: the list's
    id, to land on it."""
    params = context["request"].GET.copy()
    params.pop(param, None)
    if number > 1:
        params[param] = number
    query = params.urlencode()
    return (f"?{query}" if query else context["request"].path) + (f"#{anchor}" if anchor else "")


@register.simple_tag
def page_numbers(page, around=2, on_phones=1):
    """{% page_numbers page as numbers %}: the page numbers to link to, as
    (number, only) pairs: the first, the last, and those near the current
    page, with None where some are skipped. 1 … 4 5 [6] 7 8 … 131 on wider
    screens; on phones fewer near ones, so the pager never wraps:
    1 … 5 [6] 7 … 131. ``only`` is "wide" or "phone" for what shows on just
    one of them (the pager's CSS hides it on the other), "" for both."""
    last, current = page.paginator.num_pages, page.number

    def near(each_side):
        return sorted({1, last, *range(max(1, current - each_side), min(last, current + each_side) + 1)})

    def gaps_after(shown):
        return {a for a, b in itertools.pairwise(shown) if b - a > 1}

    wide, phone = near(around), set(near(on_phones))
    wide_gaps, phone_gaps = gaps_after(wide), gaps_after(sorted(phone))
    numbers = []
    for n in wide:
        numbers.append((n, "" if n in phone else "wide"))
        if n in wide_gaps or n in phone_gaps:
            numbers.append((None, "" if n in wide_gaps and n in phone_gaps else "wide" if n in wide_gaps else "phone"))
    return numbers


@register.inclusion_tag("includes/item_title.html", takes_context=True)
def item_title(context, item, title):
    """A public page's title, with an Edit link to its right for people who may edit the item, and a Support Case
    link (a new case about it: mnvibe.cases) for Contributors and up; beside the title, so the content below starts
    at the same height whether or not the links are there. Site pages (Help, Submission Guidelines) get no Support
    Case link."""
    from django.urls import reverse

    from mnvibe.accounts import following
    from mnvibe.cases.views import item_param
    from mnvibe.core.models import Status
    from mnvibe.core.permissions import can_edit, can_submit

    user = context["request"].user
    # Only published artists, venues, promoters and labels can be followed; each has its own feed.
    kind = following.kind_of(item) if getattr(item, "status", "") == Status.PUBLISHED else ""
    support = can_submit(user) and item.pk and not getattr(item, "page", "")
    return {"title": title, "edit_url": item.edit_url if can_edit(user, item) else "",
            "support_url": f"{reverse('case_new')}?item={item_param(item)}" if support else "",
            "request": context["request"], "csrf_token": context.get("csrf_token"), "item": item, "kind": kind,
            "feed_url": item.get_absolute_url() + "/rss.xml" if kind else ""}


@register.filter
def type_name(item) -> str:
    """An item's model name, e.g. "Event": My Feed picks each item's card by it."""
    return type(item).__name__


@register.inclusion_tag("includes/title_actions.html", takes_context=True)
def title_actions(context, feed_url="", kind="", item=None, name="", following=None, next=""):
    """Beside a title: an RSS button for feed_url, then a Follow button for kind ("artist", "venue", "promoter",
    "label" or "stuff") and item; name adds the item's name for screen readers where several buttons share a page;
    following and next (where to go back to) default to the item's state and this page."""
    from mnvibe.accounts import following as follows

    request = context["request"]
    if following is None:
        following = follows.is_following(request.user, kind, item)
    return {"feed_url": feed_url, "feed_label": f"RSS feed{': ' + name if name else ''}", "kind": kind,
            "target": item.pk if item is not None else "", "name": name, "following": following,
            "signed_in": request.user.is_authenticated, "csrf_token": context.get("csrf_token"),
            "next": next or request.get_full_path()}


@register.inclusion_tag("includes/edit_links.html", takes_context=True)
def edit_links(context, item):
    """On a public page: an Edit link for people who may edit the item; its
    publication status when it isn't published (only people allowed to
    preview it can reach the page then), with the moderator's note if it
    was rejected; and, for a member with changes waiting for review, a
    notice saying so."""
    from mnvibe.core.models import Status, site_settings
    from mnvibe.core.permissions import can_edit
    from mnvibe.moderation import held, holds

    user = context["request"].user
    status = getattr(item, "status", Status.PUBLISHED)
    editable = can_edit(user, item)
    note = getattr(item, "moderation_note", "") if status == Status.REJECTED else ""
    live = holds.until(item) if status == Status.PENDING else None
    reviewing = live is not None and holds.awaits_moderator(item)
    label = item.get_status_display() if status != Status.PUBLISHED else ""
    return {
        "csrf_token": context.get("csrf_token"),
        "edit_url": item.edit_url if editable else "",
        "status_label": "Waiting to go live" if live and not reviewing else label,
        "goes_live": live, "reviewing": reviewing, "hold_hours": site_settings().hold_hours,
        "hold_over": live is not None and live <= timezone.now(),
        "rejection_note": note,
        "waiting": editable and held.waiting_change(user, item) is not None,
        "returned": held.returned_change(user, item) if editable else None,
    }


@register.simple_tag
def status_label(item):
    """An unpublished item's status for its member's tables: "Goes live <when>" for one waiting out its hold
    with nothing left for a moderator to do (moderation.holds), else its status."""
    from mnvibe.moderation import holds

    live = holds.until(item) if getattr(item, "status", None) == "pending" else None
    if live and not holds.awaits_moderator(item):
        return f"Goes live {short_datetime(live)}"
    return item.get_status_display()


@register.simple_tag
def rejected_count(user):
    """How many of the member's submissions were rejected lately (the
    My Rejected Content (N) tab in Account settings)."""
    from mnvibe.accounts.views import recent_rejections

    return recent_rejections(user).count() if user.is_authenticated else 0


@register.simple_tag
def applies_to_post(user):
    """Does the member have the Apply to Post tab in place of Content (Account settings)?"""
    from mnvibe.core.permissions import can_apply

    return can_apply(user)


#: Main menu sections, and the pages that belong to each: url name -> section.
SECTIONS = {
    "shows": "shows", "show": "shows", "media": "media", "release": "media", "articles": "articles", "article": "articles", "network": "network",
    "my_feed": "my_feed",
}


@register.simple_tag(takes_context=True)
def main_menu_current(context, section):
    """aria-current for a main menu link: "page" on the section's own page,
    "true" on pages inside it (a show, a media item, an article), else ""."""
    match = getattr(context.get("request"), "resolver_match", None)
    name = match.url_name if match else ""
    here = SECTIONS.get(name, "")
    if here != section:
        return ""
    return "page" if name == section else "true"


#: Day-line glyphs, Monday first, so each day of the week always gets the same mark.
_GREY, _LINE, _MID, _ORANGE = "#a7adbb", "#4f5563", "#6b7180", "#ef9762"
#: Every glyph's orange dot is the same size, every grey line the same weight, and a dot resting
#: on a line sits just clear of it.
_DOT, _W = 2, 1.2
_REST = _DOT + _W / 2 + 0.6  # from a line's centre to the centre of a dot resting on it
_ZIGZAG = f'd="M0 6l2.5-1 2.5 2 2.5-3 2.5 4 2.5-5 2.5 6 2.5-6" fill="none" stroke-width="{_W}" stroke-linejoin="bevel"'
_DAY_GLYPHS = [
    (12, (f'<circle cx="6" cy="6" r="5" fill="none" stroke="{_GREY}" stroke-width="{_W}"/>'
          f'<circle cx="6" cy="6" r="{_DOT}" fill="{_ORANGE}"/>')),                                 # Mon: standby
    (16, (f'<path d="M0 11.4h5V8.4h5V5.4h6" fill="none" stroke="{_GREY}" stroke-width="{_W}"/>'
          f'<circle cx="13" cy="{5.4 - _REST}" r="{_DOT}" fill="{_ORANGE}"/>')),                    # Tue: stairs up, a dot on the top stair
    (16, (f'<path d="M0.6 11.4V6.4H15.4V11.4" fill="none" stroke="{_GREY}" stroke-width="{_W}"/>'
          f'<circle cx="8" cy="{6.4 - _REST}" r="{_DOT}" fill="{_ORANGE}"/>')),                     # Wed: a dot on a roof
    (16, (f'<path d="M0 5.4h5V8.4h5V11.4h6" fill="none" stroke="{_GREY}" stroke-width="{_W}"/>'
          f'<circle cx="13" cy="{11.4 - _REST}" r="{_DOT}" fill="{_ORANGE}"/>')),                   # Thu: Tuesday's stairs going down, a dot on the bottom stair
    (24, f'<path {_ZIGZAG} stroke="{_GREY}"/><circle cx="21.5" cy="{_DOT}" r="{_DOT}" fill="{_ORANGE}"/>'),  # Fri: zigzag growing to a dot
    (24, (f'<path d="M0 6l3-4 3 8 3-8 3 8 3-4" fill="none" stroke="{_GREY}" stroke-width="{_W}" stroke-linejoin="bevel"/>'
          f'<circle cx="21" cy="6" r="{_DOT}" fill="{_ORANGE}"/>')),                                # Sat: waveform
    (24, (f'<path {_ZIGZAG} stroke="{_GREY}" transform="matrix(-1 0 0 1 17.5 0)"/>'
          f'<circle cx="21.5" cy="6" r="{_DOT}" fill="{_ORANGE}"/>')),                              # Sun: Friday's zigzag dying down, then a dot
]


@register.simple_tag
def day_glyph(day):
    """{% day_glyph d.day %}: the decorative mark for that day of the week (hidden from screen readers)."""
    if not day:
        return ""
    width, body = _DAY_GLYPHS[day.weekday()]
    return mark_safe(f'<svg class="day-glyph" aria-hidden="true" focusable="false" width="{width}" height="12" '
                     f'viewBox="0 0 {width} 12" preserveAspectRatio="xMinYMid meet">{body}</svg>')


@register.simple_tag
def linked_names(items, attr=None):
    """{% linked_names credits "artist" %}: each item (or its ``attr``) as a link to its page, comma-separated."""
    things = [getattr(item, attr) for item in items] if attr else list(items)
    return format_html_join(", ", '<a href="{}">{}</a>', ((t.get_absolute_url(), t) for t in things))


class PanelNode(template.Node):
    def __init__(self, nodelist, title, label, css):
        self.nodelist, self.title, self.label, self.css = nodelist, title, label, css

    def render(self, context):
        title = self.title.resolve(context) if self.title else ""
        label = self.label.resolve(context) if self.label else ""
        css = self.css.resolve(context) if self.css else ""
        attrs = format_html(' aria-label="{}"', label) if label else ""
        heading = format_html("<h2>{}</h2>\n", title) if title else ""
        body = mark_safe(self.nodelist.render(context).strip())  # rendered by the template engine, already escaped
        return format_html('<section class="block{}"{}>\n{}<div class="panel">\n{}\n</div>\n</section>',
                           f" {css}" if css else "", attrs, heading, body)


@register.tag
def panel(parser, token):
    """{% panel "Info" %}...{% endpanel %}: a notched panel under its blue heading. Without a heading, name it
    for screen readers instead: {% panel label="Audio" %}. Add classes with css="lineup-panel"."""
    bits = token.split_contents()[1:]
    title = label = css = None
    for bit in bits:
        if bit.startswith("label="):
            label = parser.compile_filter(bit[6:])
        elif bit.startswith("css="):
            css = parser.compile_filter(bit[4:])
        else:
            title = parser.compile_filter(bit)
    nodelist = parser.parse(("endpanel",))
    parser.delete_first_token()
    return PanelNode(nodelist, title, label, css)


#: A link in a case message: [text](/a/page/on/this/site). Only addresses on the site.
CASE_LINK = re.compile(r"\[([^\]\n]+)\]\((/[^)\s]*)\)")


@register.filter
def case_text(body):
    """A case message as HTML: escaped, paragraphs and line breaks kept, and [text](/page) made a link."""
    from django.template.defaultfilters import linebreaks_filter
    from django.utils.html import escape

    return linebreaks_filter(mark_safe(CASE_LINK.sub(r'<a href="\2">\1</a>', escape(body))))


@register.filter
def case_plain(body, site=""):
    """A case message for an email: [text](/page) as "text (https://site/page)"."""
    return CASE_LINK.sub(lambda m: f"{m[1]} ({site}{m[2]})", body)
