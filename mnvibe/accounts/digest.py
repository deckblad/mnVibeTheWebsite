"""The My Feed email: what's new from what a member follows, weekly (Mondays) or monthly (the first Monday), from 4am
Central (send_all, run hourly by the scheduler: send_my_feed_emails). Each lists what was announced since the member's
last one, at most 6 of each kind (section), and none goes when nothing is new. Account > Notifications "My Feed" turns
it on; the link at its foot (and email programs' own Unsubscribe button) turns it off without logging in.

The email is HTML in the site's look, built with tables and inline styles as email programs need: a still picture of
the header (img/email/header.png), the main menu, the items under the day each was announced, two across, and the
site's footer. Standard fonts stand in for the site's own, which most email programs don't load.
"""

import datetime

from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.html import strip_tags
from django_tasks import task

from mnvibe.core import formatting, seo
from mnvibe.core.feeds import absolute_links
from mnvibe.core.mail import KIND_HEADER
from mnvibe.core.models import Tagline, site_settings
from mnvibe.core.templatetags.mnvibe import TWO_LINES
from mnvibe.core.thumbnails import url as thumb_url

#: The most items of each kind (section) an email lists; past that, a link to My Feed.
EACH = 6


def _card(item, grouped=False):
    """One item as the email shows it: title, picture, the lines under the title (text, and a link or none).
    grouped: under its show's day, so a show's time without the date, as on the Shows page."""
    kind = type(item).__name__
    card = {"title": item.title, "url": item.get_absolute_url(), "lines": [], "cancelled": False, "teaser": ""}
    if kind == "Event":
        picture = item.flyer
        card["cancelled"] = item.cancelled
        if item.starts_at:
            card["when"] = formatting.start_and_length(item.starts_at, item.ends_at, with_date=not grouped,
                                                       joiner=TWO_LINES).split("\n")
        if item.venue_id:
            card["lines"].append((str(item.venue), item.venue.get_absolute_url()))
    elif kind == "Release":
        picture = item.cover
        names = [credit.artist for credit in item.credits.all()]
        if names:
            card["by"] = [(str(artist), artist.get_absolute_url()) for artist in names]
    else:
        picture = item.image
        if item.byline:
            card["lines"].append((f"By {item.byline}", ""))
        card["teaser"] = seo.plain(strip_tags(item.teaser or ""), 140)
    card["picture"] = thumb_url(picture, "small") if picture else ""
    return card


def _days(items, when, grouped=False):
    """Items under their day (when(item): the date and time that places it), two to a row, packed as the site's
    grouped grid (includes/show_cells.html): a day with one item shares a row, its heading in the item's cell; a day
    with more starts a row, its heading across the width. [{"heading": day} or {"cells": [{"day", "card"}]}]."""
    groups = []
    for item in items:
        day = formatting._local(when(item)).date()
        if not groups or groups[-1]["date"] != day:
            groups.append({"date": day, "heading": formatting.day_heading(day),
                           "glyph": f"img/email/day-{day.weekday()}.png", "cards": []})
        groups[-1]["cards"].append(_card(item, grouped))
    rows, cells = [], []

    def close():
        if cells:
            rows.append({"cells": cells[:]})
            cells.clear()

    for group in groups:
        cards = group.pop("cards")
        if len(cards) > 1:
            close()
            rows.append({"heading": group})
            rows.extend({"cells": [{"card": card} for card in cards[i:i + 2]]} for i in range(0, len(cards), 2))
        else:
            cells.append({"day": group, "card": cards[0]})
            if len(cells) == 2:
                close()
    close()
    return rows


def _announced(item):
    return getattr(item, "announced_at", None) or item.published_at


def sections(items):
    """The items in My Feed's sections, as on /feed: [{"title", "all", "more", "rows"}] (all: the "[all ...]" link under
    it, or none), only sections with items. Shows soonest
    first under each show's day; the rest newest announced first under the day each was announced."""
    from mnvibe.accounts.following import ALL, SECTIONS

    def key(item):
        kind = type(item).__name__
        if kind == "Event":
            return "shows"
        if kind == "Release":
            return "releases" if item.kind == item.Kind.RELEASE else "performances"
        return "articles"

    out = []
    for name, title in SECTIONS:
        mine = [item for item in items if key(item) == name]
        if not mine:
            continue
        if name == "shows":
            mine.sort(key=lambda item: (item.starts_at, item.pk))
            out.append({"title": title, "all": ALL.get(name), "more": f"all {name}",
                        "rows": _days(mine, lambda item: item.starts_at, grouped=True)})
        else:
            mine.sort(key=_announced, reverse=True)
            out.append({"title": title, "all": ALL.get(name), "more": f"all {name}", "rows": _days(mine, _announced)})
    return out


def choose(user, since=None):
    """What a member's email lists: in each of My Feed's sections, what was announced (published) since ``since``
    (the last email; none: everything), at most EACH, the soonest shows and the newest of the rest. Returns the items
    and whether any section had more."""
    from mnvibe.accounts.following import lists

    items, more = [], False
    for key, queryset in lists(user).items():
        if since is not None:
            queryset = queryset.filter(**{"announced_at__gt" if key == "shows" else "published_at__gt": since})
        mine = list(queryset[:EACH + 1])
        more = more or len(mine) > EACH
        items.extend(mine[:EACH])
    return items, more


def render(user, items, period, unsubscribe_url, more=False):
    """The email's subject and HTML for these items. period: "week" or "month"; more: there were more than these."""
    count = len(items)
    subject = f"mnVibe My Feed: {count} new this {period}"
    tagline = Tagline.objects.order_by("?").values_list("text", flat=True).first()
    html = render_to_string("accounts/email/my_feed.html", {
        "member": user, "sections": sections(items), "period": period, "more": more, "count": count,
        "unsubscribe_url": unsubscribe_url, "tagline": tagline, "site": seo.absolute(""),
    })
    return subject, absolute_links(html)


#: The hour (Central time) the My Feed emails go out, on Mondays.
SEND_HOUR = 4
#: Signs the member's id in the unsubscribe link, so it works without logging in and can't be made up for someone else.
UNSUBSCRIBE_SALT = "mnvibe.my-feed-unsubscribe"


def unsubscribe_url(user) -> str:
    """The member's own link that switches the My Feed email off, no log-in needed."""
    from django.core import signing
    from django.urls import reverse

    return seo.absolute(reverse("my_feed_unsubscribe", args=[signing.dumps(user.pk, salt=UNSUBSCRIBE_SALT)]))


def member_of(token):
    """The member an unsubscribe link is for, or None if it isn't a real one."""
    from django.core import signing

    from mnvibe.accounts.models import User

    try:
        pk = signing.loads(token, salt=UNSUBSCRIBE_SALT)
    except signing.BadSignature:
        return None
    return User.objects.filter(pk=pk).first()


@task()
def send_email(to: str, subject: str, text: str, html: str, unsubscribe: str) -> None:
    """One My Feed email: HTML with a plain-text version, and the headers that give email programs their own
    one-click Unsubscribe button (RFC 8058), which posts to the member's unsubscribe link."""
    message = EmailMultiAlternatives(subject, text, site_settings().from_email, [to], headers={
        "List-Unsubscribe": f"<{unsubscribe}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        KIND_HEADER: "my_feed"})
    message.attach_alternative(html, "text/html")
    message.send()


def send_all(now=None) -> int:
    """The scheduler's hourly check: from Monday at SEND_HOUR, each member who chose Weekly, and in the week of the
    month's first Monday each who chose Monthly, once that week, gets what's new since their last email (the first
    time, the newest), unless there's nothing new. At most Site settings' My Feed emails per hour go in any hour; the
    rest wait for the next check, through to Sunday. Returns how many were sent."""
    from mnvibe.accounts.models import Notifications

    now = now or timezone.now()
    local = timezone.localtime(now)
    monday = local.date() - datetime.timedelta(days=local.weekday())
    if local.weekday() == 0 and local.hour < SEND_HOUR:
        return 0
    room = site_settings().my_feed_per_hour - Notifications.objects.filter(
        my_feed_sent_at__gt=now - datetime.timedelta(hours=1), my_feed_sent_at__lte=now).count()
    due = [Notifications.Feed.WEEKLY] + ([Notifications.Feed.MONTHLY] if monday.day <= 7 else [])
    sent = 0
    choices = Notifications.objects.filter(my_feed__in=due, user__is_active=True).exclude(
        my_feed_checked_on__gte=monday).select_related("user").order_by("pk")
    for choice in choices:
        if sent >= room:
            break
        choice.my_feed_checked_on = local.date()
        choice.save(update_fields=["my_feed_checked_on"])
        user = choice.user
        if not user.email:
            continue
        items, more = choose(user, choice.my_feed_sent_at)
        if not items:
            continue
        period = "week" if choice.my_feed == Notifications.Feed.WEEKLY else "month"
        link = unsubscribe_url(user)
        subject, html = render(user, items, period, link, more=more)
        text = render_to_string("accounts/email/my_feed.txt", {"sections": sections(items), "more": more,
                                                               "site": seo.absolute(""), "unsubscribe_url": link})
        choice.my_feed_sent_at = now
        choice.save(update_fields=["my_feed_sent_at"])
        transaction.on_commit(lambda u=user.email, s=subject, t=text, h=html, k=link: send_email.enqueue(u, s, t, h, k))
        sent += 1
    return sent
