"""Add, edit and delete pages for every kind of item.

One generic view per action, configured by ``KINDS``. URLs sit beside the
public pages: /artist/add, /artist/<slug>/edit, /artist/<slug>/delete.
Who may do what is decided in :mod:`mnvibe.core.permissions`.
"""

from dataclasses import dataclass, field

from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import ProtectedError
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from mnvibe.articles.models import Article
from mnvibe.core import formatting
from mnvibe.core.models import Genre, Status, Tagline, site_settings
from mnvibe.core.permissions import (
    can_add,
    can_apply,
    can_delete,
    can_edit,
    held_back,
    moderates,
    publishes_directly,
)
from mnvibe.directory.models import Artist, Label, Promoter, Venue
from mnvibe.events.models import Event
from mnvibe.legacy.models import LegacyPath
from mnvibe.moderation import groups, held, holds, records
from mnvibe.network.models import NetworkLink
from mnvibe.releases.models import Release

from . import duplicates, forms, images, titles
from .fields import MEMBER_LIST, member_options


@dataclass
class Rows:
    """A list of related rows edited with the item (lineup, links...).
    Where it appears is set by the form's ``fieldsets``."""

    prefix: str
    formset: type
    legend: str
    help: str = ""
    add_label: str = "Add another"


LINKS = Rows("links", forms.LinkFormSet, "Links", "Websites, Bandcamp, Instagram and so on.", "Add another link")


@dataclass
class Kind:
    model: type
    form: type
    rows: list = field(default_factory=list)
    #: URL name of the list to return to after deleting.
    after_delete: str = "home"


KINDS = {
    "show": Kind(Event, forms.EventForm, [
        Rows("prices", forms.PriceFormSet, "Price", "Enter 0 for a free show. Leave empty to not display a price.", "Add price entry"),
        Rows("lineup", forms.LineupFormSet, "Lineup", "Artists in billing order. Start typing a name to see suggestions.",
             "Add another artist"),
        Rows("presenters", forms.PresenterFormSet, "Presented by",
             "Promoters, artists or labels presenting the show. Start typing a name to see suggestions.",
             "Add another presenter"),
        LINKS,
    ], "shows"),
    "artist": Kind(Artist, forms.ArtistForm, [LINKS], "artists"),
    "venue": Kind(Venue, forms.VenueForm, [LINKS], "venues"),
    "promoter": Kind(Promoter, forms.PromoterForm, [LINKS], "promoters"),
    "label": Kind(Label, forms.LabelForm, [LINKS], "labels"),
    "media": Kind(Release, forms.ReleaseForm, [
        Rows("credits", forms.CreditFormSet, "By", "Credited artists, in order.", "Add another artist"),
        LINKS,
    ], "media"),
    "article": Kind(Article, forms.ArticleForm, [], "articles"),
    "genre": Kind(Genre, forms.GenreForm, [], "home"),
    "network": Kind(NetworkLink, forms.NetworkLinkForm, [], "network"),
    "tagline": Kind(Tagline, forms.TaglineForm, [], "my"),
}


def get_item(model, slug):
    """The item at /<kind>/<slug>/…: footer taglines go by their id, which stands in for a slug."""
    if model is Tagline:
        return get_object_or_404(model, pk=int(slug) if slug.isdigit() else 0)
    return get_object_or_404(model, slug=slug)


def noun(model) -> str:
    return "media" if model is Release else "show" if model is Event else model._meta.verbose_name


def add_heading(model) -> str:
    """ "Add a Show", "Add an Artist", "Add Media".

    >>> add_heading(Artist), add_heading(Event), add_heading(Release)
    ('Add an Artist', 'Add a Show', 'Add Media')
    """
    name = noun(model).title()
    if model is Release:
        return f"Add {name}"
    return f"Add {'an' if name[0] in 'AEIOU' else 'a'} {name}"


def kind_of(model) -> str:
    """The KINDS key for a model ("show" for Event)."""
    return next(key for key, config in KINDS.items() if config.model is model)


def build(config, item, data, files, user, *, prefix=None, uploader=None):
    """The item's form and its lists of rows, bound to ``data`` if given. ``prefix`` keeps several
    forms on one page apart; ``uploader`` is whose waiting uploads it takes (see ContentForm)."""
    extra = {"prefix": prefix, "uploader": uploader} if prefix else {}
    form = config.form(data, files, instance=item, user=user, **extra)
    rows = [(r, r.formset(data, files, instance=form.instance, prefix=f"{prefix}-{r.prefix}" if prefix else r.prefix))
            for r in config.rows]
    return form, rows


def valid(form, rows) -> bool:
    """Are the form and all its rows valid? (Every one is checked, so each shows its errors.)"""
    return all([form.is_valid()] + [formset.is_valid() for _, formset in rows])


def review_form(item, user, data=None, files=None, *, prefix, uploader):
    """The edit form for ``item`` as its member ``user`` sees it, for the review page, where a moderator
    (``uploader``) may correct it before publishing. Filled in with the item, or bound to ``data`` (the
    member's held changes, or the moderator's corrections). ``prefix`` keeps several on one page apart.
    Returns {"form", "rows", "sections", "datalists"}."""
    form, rows = build(KINDS[kind_of(type(item))], item, data, files, user, prefix=prefix, uploader=uploader)
    return {"form": form, "rows": rows, "sections": _sections(form, rows), "datalists": _datalists(form, rows)}


def apply(form, rows, user, item, old_url, *, new_status=True):
    """Save a valid form and its rows: the item, its team, its series and
    its old address (``old_url``, noted before the form was checked, since
    checking updates the item). ``user`` is whose work it is. With
    ``new_status`` False the item keeps its status (held changes being
    published)."""
    obj = form.save(commit=False)
    if item is None and hasattr(obj, "created_by"):
        obj.created_by = user
    if new_status and hasattr(obj, "status") and "status" not in form.fields:
        obj.status = records.status_for(user, obj)
    elif (new_status and "status" in form.fields and not moderates(user) and obj.status == Status.PUBLISHED
          and form.initial.get("status") != Status.PUBLISHED):
        obj.status = records.status_for(user, obj)  # an owner publishing their draft again
    obj.save()
    if hasattr(form, "finish_images"):
        form.finish_images(obj)
    if item is None and hasattr(obj, "memberships"):
        obj.memberships.create(user=user)
    form.save_m2m()
    for _, formset in rows:
        formset.instance = obj
        formset.save()
    rows_changed = any(formset.has_changed() for _, formset in rows)
    address_moved_on = form.after_save(obj, rows_changed=rows_changed) if hasattr(form, "after_save") else False
    if not address_moved_on:
        _keep_old_address(old_url, _own_url(obj))
    if hasattr(form, "save_owner"):
        form.save_owner(obj)
    return obj


def holds_changes(user, item) -> bool:
    """Are ``user``'s edits to ``item`` held for review instead of saved?
    (A member whose work is reviewed, editing something published.)"""
    return (item is not None and getattr(item, "status", None) == Status.PUBLISHED
            and not publishes_directly(user))


def _deny(request):
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path())
    raise PermissionDenied


def edit(request, kind, slug=None):
    config = KINDS[kind]
    item = get_item(config.model, slug) if slug else None
    allowed = can_edit(request.user, item) if item else can_add(request.user, config.model)
    if not allowed:
        if item is None and can_apply(request.user):
            return redirect("account_apply")
        return _deny(request)

    old_url = _own_url(item) if item else None
    used_before = groups.uses(item) if item else []  # (checking the form changes the item)
    holding = holds_changes(request.user, item)
    waiting = held.waiting_change(request.user, item) if holding else None
    returned = held.returned_change(request.user, item) if holding and waiting is None else None
    posted = request.method == "POST"
    if posted:
        data, files = request.POST, request.FILES
    elif waiting or returned:  # carry on with the changes waiting, or sent back
        data, files = held.reopen(waiting or returned, request.user)
    else:
        data = files = None
    form, rows = build(config, item, data, files, request.user)
    if hasattr(form, "add_owner_field"):
        form.add_owner_field()

    # Contributors and Trusted members may add only so many shows and media items an hour (holds.py).
    limited = (config.model in (Event, Release) and held_back(request.user) and holds.new_post(item)
               and holds.next_post_at(request.user))
    if limited:
        messages.error(request, f"You've added {site_settings().posts_per_hour} shows and media items in the last "
                                f"hour. You can add another at {formatting.short_time(limited)}.")
    confirming = False  # asking about similar shows or media (duplicates.py) before saving
    if posted:
        ok = valid(form, rows) and not limited
        if getattr(form, "duplicates", None):
            messages.error(request, duplicates.refused(noun(config.model), form.duplicates, request.user))
        if ok and request.POST.get(duplicates.CONFIRMED) != "1":
            # Things to ask about before saving, all in one toast with OK and Cancel.
            asks = []
            if config.model in (Event, Release) and (similar := duplicates.similar(form)):
                asks.append(duplicates.similar_note(noun(config.model), similar, request.user))
            if (getattr(form, "ask_caps", False) and titles.shouting(form.cleaned_data.get("title", ""))
                    and duplicates.renamed(form)):
                asks.append(titles.SHOUTING_NAME)
            if asks:
                messages.warning(request, duplicates.question(asks))
                ok, confirming = False, True
        if ok and holding and form.cleaned_data.get("status") == Status.DRAFT:
            holding = False  # an owner un-publishing: saved straight away, hidden from the public
        if ok and holding:
            with transaction.atomic():
                held.hold(request.user, item, form, request.POST)
            form.discard_pending()
            messages.success(request, f"Saved your changes to “{item}”. A moderator will review them; until "
                                      "they're published, everyone else still sees the page as it was.")
            return redirect(item.get_absolute_url())
        if ok:
            was_published = item is not None and getattr(item, "status", None) == Status.PUBLISHED
            with transaction.atomic():
                obj = apply(form, rows, request.user, item, old_url)
                if getattr(obj, "status", None) != Status.DRAFT or moderates(request.user):
                    records.record(request.user, obj, was_published=was_published)
                groups.drop_unused(obj, used_before)  # new things it no longer uses
            if hasattr(form, "discard_pending"):
                form.discard_pending()
            live = holds.until(obj) if not moderates(request.user) else None
            if getattr(obj, "status", None) == Status.PENDING and live and holds.awaits_moderator(obj):
                messages.success(request, f"Saved {noun(config.model)} “{obj}”. A moderator will review it, and "
                                          f"it goes live no sooner than {formatting.short_datetime(live)}; until "
                                          "then only you can see it.")
            elif getattr(obj, "status", None) == Status.PENDING and live:
                messages.success(request, f"Saved {noun(config.model)} “{obj}”. It goes live "
                                          f"{formatting.short_datetime(live)} or when the moderators approve it; "
                                          "until then only you can see it.")
            elif getattr(obj, "status", None) == Status.PENDING and not moderates(request.user):
                messages.success(request, f"Saved {noun(config.model)} “{obj}”. A moderator will review it "
                                          "before it's public; until then only you can see it.")
            else:
                messages.success(request, f"Saved {noun(config.model)} “{obj}”.")
            return redirect(obj.get_absolute_url())
        if hasattr(form, "keep_uploads"):
            form.keep_uploads()

    name = noun(config.model)
    if item is not None and posted:
        # Validation copied the typed values onto the item; the heading and
        # links should show it as saved.
        item = config.model.objects.get(pk=item.pk)
    return render(request, "editing/form.html", {
        "heading": f"Edit {name}: {_title(item)}" if item else add_heading(config.model),
        "item": item,
        "kind": kind,
        "noun": name,
        "form": form,
        "sections": _sections(form, rows),
        "datalists": _datalists(form, rows),
        "has_errors": posted and not confirming,
        "can_delete": item is not None and can_delete(request.user, item),
        "holding": holding,
        "waiting": waiting,
        "returned": returned,
        "only_here": _only_here(item, name),
    })


def _only_here(item, name) -> dict | None:
    """For the edit form's warning: the new things only this unpublished show or media item uses,
    deleted if it stops using them. Each with the names its box may show."""
    from .fields import choice_label

    things = groups.only_here(item)
    if not things:
        return None
    return {"noun": name, "things": [
        {"label": f"{t.title} ({t._meta.verbose_name})",
         "names": sorted({t.title, choice_label(t), f"{t.title} ({t._meta.verbose_name.title()})"})}
        for t in things]}


def discard(request, kind, slug):
    """Throw away the member's changes waiting for review, or sent back
    (POST only)."""
    config = KINDS[kind]
    item = get_item(config.model, slug)
    if not request.user.is_authenticated:
        return _deny(request)
    waiting = held.open_change(request.user, item)
    if request.method == "POST" and waiting is not None:
        held.withdraw(waiting)
        messages.success(request, f"Discarded your changes to “{item}”. Nothing was published.")
    return redirect(item.get_absolute_url())


def remove_picture(request, kind, slug, field):
    """Remove the item's picture at once, without saving the rest of the form (POST only; the edit
    form's Remove button, after asking). Also for members whose changes are reviewed: taking a picture
    away can't add anything that needs reviewing."""
    config = KINDS[kind]
    item = get_item(config.model, slug)
    if request.method != "POST" or field not in forms.IMAGE_ALT or not hasattr(item, field):
        raise Http404
    if not can_edit(request.user, item):
        return _deny(request)
    if getattr(item, field):
        with transaction.atomic():
            setattr(item, field, "")
            item.save()
            images.finish(item, field, None, new_file=False, cleared=True)
            if publishes_directly(request.user):
                records.record(request.user, item, was_published=getattr(item, "status", None) == Status.PUBLISHED)
    return JsonResponse({"removed": True})


def _sections(form, rows):
    """The form's fieldsets and lists of rows, in the form's order."""
    by_prefix = {r.prefix: (r, formset) for r, formset in rows}
    sections = []
    for kind, *rest in form.layout():
        if kind == "rows":
            r, formset = by_prefix.pop(rest[0])
            sections.append({"rows": r, "formset": formset, "fields": rest[1]})
        else:
            legend, fields, note = rest
            # A section holding just the field it's named for ("Venue", "Genres"): the legend is its label.
            bare = len(fields) == 1 and fields[0].label.lower().rstrip("s") == legend.lower().rstrip("s")
            sections.append({"legend": legend, "fields": fields, "note": note, "bare": bare})
    assert not by_prefix, f"{type(form).__name__}.fieldsets does not place {list(by_prefix)}"
    return sections


def _datalists(form, rows):
    """[(id, names)] for every name box on the page, each list sent once."""
    fields = list(form.fields.values())
    for _, formset in rows:
        fields += formset.empty_form.fields.values()
    ids = dict.fromkeys(f.widget.attrs.get("list") for f in fields)
    lists = [(list_id, forms.DATALISTS[list_id]()) for list_id in ids if list_id and list_id in forms.DATALISTS]
    if "owner" in form.fields:
        lists.append((MEMBER_LIST, member_options(form.fields["owner"].users)))
    return lists


def _title(item) -> str:
    """The item as named in an Edit heading; a date of a repeating show
    with its date."""
    if getattr(item, "series_id", None) and item.starts_at:
        return f"{item}, {formatting.short_date(item.starts_at)}"
    return str(item)


def _own_url(item):
    """The item's own address (a show from a series is linked to the
    series page, but its own address is what a redirect must follow)."""
    return item.own_url() if hasattr(item, "own_url") else item.get_absolute_url()


def _keep_old_address(old_url, new_url):
    """After a web address changes, send the old one to the new one."""
    if not old_url or old_url == new_url:
        return
    LegacyPath.objects.filter(target=old_url).update(target=new_url)
    LegacyPath.objects.filter(path=new_url).delete()
    LegacyPath.objects.update_or_create(path=old_url, defaults={"target": new_url, "note": "address changed"})


def delete(request, kind, slug):
    config = KINDS[kind]
    item = get_item(config.model, slug)
    if not can_delete(request.user, item):
        return _deny(request)
    blockers = []
    if request.method == "POST":
        try:
            with transaction.atomic():
                item.delete()
        except ProtectedError as e:
            # Name the show or media item, not the lineup row or credit.
            parents = {getattr(o, "event", None) or getattr(o, "release", None) or o for o in e.protected_objects}
            blockers = sorted(parents, key=str)
        else:
            messages.success(request, f"Deleted {noun(config.model)} “{item}”.")
            return redirect(reverse(config.after_delete))
    return render(request, "editing/delete.html", {
        "item": item, "kind": kind, "noun": noun(config.model), "blockers": blockers,
    })
