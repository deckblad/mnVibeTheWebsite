"""Duplicates on save, from the submission guidelines (the Help article), and the OK/Cancel question toast asked
before saving (also for a name in ALL CAPS, titles.py).

Artists, promoters, labels and venues can't share a name: saving a new one, or renaming one, to a name another of
the same kind already has is refused, and a toast lists the ones that have it. Shows and media may share names (each
gets its own address), but saving a show with the same name on the same day as another, or media with the same name,
asks first: a toast lists the others, with OK to save anyway and Cancel to go back to the form.

Names match whatever their capitals and spacing. Rejected and archived items don't count.
"""

from django.utils import timezone
from django.utils.html import format_html, format_html_join
from django.utils.safestring import SafeData

from mnvibe.core.models import Status

#: Sent by the question toast's OK button: save anyway.
CONFIRMED = "warnings_ok"


def tidy(name: str) -> str:
    """The name as compared: single spaces, no spaces at the ends.

    >>> tidy("  DJ   Foo ")
    'DJ Foo'
    """
    return " ".join((name or "").split())


def others(model, title, *, exclude=None, day=None, **filters):
    """The other items of ``model`` named ``title`` (any capitals), on ``day`` (a date) if given. Not rejected or
    archived ones."""
    found = (model._default_manager.filter(title__iexact=tidy(title), **filters)
             .exclude(status__in=[Status.REJECTED, Status.ARCHIVED]))
    if exclude is not None:
        found = found.exclude(pk=exclude)
    if day is not None:
        found = found.filter(starts_at__date=day)
    return list(found.order_by("pk")[:10])


def renamed(form) -> bool:
    """Is the form's item new, or is its name changing? (Items that already share a name can still be edited.)"""
    return not form.instance.pk or tidy(form.initial.get("title", "")).casefold() != tidy(
        form.cleaned_data.get("title", "")).casefold()


def similar(form) -> list:
    """For shows and media: the others like the one being saved (same name and day for a show, same name for
    media), or none."""
    title = form.cleaned_data.get("title")
    if not title:
        return []
    exclude = form.instance.pk
    if form._meta.model.__name__ == "Event":
        starts = form.cleaned_data.get("starts_at")
        if not starts:
            return []
        return others(form._meta.model, title, exclude=exclude, day=timezone.localdate(starts))
    return others(form._meta.model, title, exclude=exclude)


def listing(items, user) -> str:
    """The items as a bulleted list, each opening in a new tab; ones the member can't see yet are named only."""
    from mnvibe.core.permissions import sees_unpublished

    def line(item):
        when = getattr(item, "starts_at", None)
        label = f"{item.title}, {timezone.localtime(when):%a %b %-d %Y}" if when else item.title
        visible = item.status == Status.PUBLISHED or sees_unpublished(user) or item.memberships.filter(user=user).exists()
        if visible:
            return format_html('<li><a href="{}" target="_blank" rel="noopener">{}</a></li>', item.get_absolute_url(), label)
        return format_html("<li>{} (waiting for review)</li>", label)

    return format_html('<ul class="published-links">{}</ul>', format_html_join("", "{}", ((line(i),) for i in items)))


def refused(noun, items, user) -> str:
    """The error toast: "This artist already exists." and the list."""
    return format_html("This {} already exists.{}", noun, listing(items, user))


def similar_note(noun, items, user) -> str:
    """For the question toast: what's like the show or media being saved, and the list."""
    lead = "A show with this name on this day already exists." if noun == "show" else "Media with this name already exists."
    return format_html("<p>{}</p>{}", lead, listing(items, user))


def question(notes) -> str:
    """The warning toast asked before saving (duplicates, a name in ALL CAPS): each note, then OK (saves; the button
    belongs to the edit form) and Cancel (closes the toast)."""
    return format_html(
        '{}<p class="toast-actions"><button type="submit" form="edit-form" name="{}" value="1" data-toast-close>OK</button> '
        '<button type="button" class="secondary" data-toast-close>Cancel</button></p>',
        format_html_join("", "{}", ((n if isinstance(n, SafeData) else format_html("<p>{}</p>", n),) for n in notes)),
        CONFIRMED)
