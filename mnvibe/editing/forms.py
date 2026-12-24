"""The editing forms, shared by staff and members.

Everyone uses the same form for a given kind of item. What differs by role
is decided in :mod:`mnvibe.core.permissions` and by ``STAFF_FIELDS`` here:
fields only Moderators and Admins see.
"""

import posixpath
from datetime import timedelta

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.forms import (
    BaseGenericInlineFormSet,
    generic_inlineformset_factory,
)
from django.contrib.contenttypes.models import ContentType
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import UploadedFile
from django.db import models
from django.db.models import Q
from django.forms import inlineformset_factory
from django.urls import reverse
from django.utils import timezone
from tinymce.widgets import TinyMCE

from mnvibe.accounts.roles import WRITER
from mnvibe.articles.models import Article
from mnvibe.core import embeds, formatting, maps, thumbnails, waveforms
from mnvibe.core.html import clean_html
from mnvibe.core.models import Genre, Link, Status, Tagline, site_settings
from mnvibe.core.permissions import is_admin, moderates
from mnvibe.core.sort_names import SKIP_PREFIXES, seed_sort_name
from mnvibe.directory.models import Artist, Label, Promoter, Venue
from mnvibe.events import series
from mnvibe.events.models import Event, EventPrice, EventSeries, LineupSlot, Presenter
from mnvibe.network.models import NetworkLink
from mnvibe.releases.models import Release, ReleaseCredit

from . import duplicates, images, titles, uploads
from .fields import (
    MemberChoiceField,
    NameChoiceField,
    NameListField,
    datalist_id,
    datalist_options,
    find_typed,
    typed_label,
    typed_options,
)

#: Fields only Moderators and Admins see and change.
STAFF_FIELDS = ("status", "featured", "byline", "slug")
#: The "Use default URL slug" box shown above the web address (see add_default_slug).
DEFAULT_SLUG = "default_slug"
#: Image field -> its description field (alt text).
IMAGE_ALT = {"image": "image_alt", "flyer": "flyer_alt", "cover": "cover_alt"}
#: File fields whose uploads survive a form with errors (see uploads.py).
UPLOAD_FIELDS = (*IMAGE_ALT, "audio_file")


def formfield(db_field, **kwargs):
    """Web addresses typed without http(s):// get https://.

    A plain text box, not type="url": browsers refuse "example.com" in
    those before the form is sent. rows.js adds the https:// as you leave
    the box; the server adds it too.
    """
    if isinstance(db_field, models.URLField):
        kwargs["assume_scheme"] = "https"
        kwargs["widget"] = forms.TextInput(attrs={"inputmode": "url", "data-web-address": "", "size": 50})
    return db_field.formfield(**kwargs)


class DateAndTime(forms.SplitDateTimeWidget):
    """Separate date and time boxes (the browser's own pickers)."""

    def __init__(self, label):
        super().__init__(
            date_attrs={"type": "date", "aria-label": f"{label} date"},
            time_attrs={"type": "time", "aria-label": f"{label} time"},
            date_format="%Y-%m-%d", time_format="%H:%M",
        )


class PendingFileInput(forms.ClearableFileInput):
    """A file box that a waiting upload (see uploads.py) can stand in for.

    While a file waits, the box itself is empty, so it mustn't be ``required``
    or the browser refuses to send the form; ``data-required`` tells rows.js to
    make it required again if the waiting file is removed.
    """

    def use_required_attribute(self, initial):
        return super().use_required_attribute(initial) and not getattr(self, "pending", None)

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        widget = context["widget"]
        widget["pending"] = getattr(self, "pending", None)
        if widget["pending"] and self.is_required and not widget["is_initial"]:
            widget["attrs"]["data-required"] = True
        return context


class ImageInput(PendingFileInput):
    """File input that shows the current picture as a thumbnail, linking to
    the original in a new tab."""

    template_name = "editing/widgets/image_input.html"
    clear_checkbox_label = "Remove this picture"
    input_text = "Replace with"

    #: Where the Remove button sends the saved picture's removal (set by the form), if it may.
    remove_url = None

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        if context["widget"]["is_initial"]:
            context["widget"]["thumb_url"] = thumbnails.url(value, "small")
            context["widget"]["remove_url"] = self.remove_url
        return context


class AudioInput(PendingFileInput):
    """File input for audio: names the current file, and (with rows.js)
    sends a newly chosen one to the server in pieces, with progress."""

    template_name = "editing/widgets/audio_input.html"
    clear_checkbox_label = "Remove this audio file"
    input_text = "Replace with"

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        widget = context["widget"]
        if widget["is_initial"]:
            widget["file_name"] = posixpath.basename(value.name)
            try:
                widget["file_mb"] = round(value.size / 1024 ** 2)
            except OSError:  # file missing (e.g. dev without media)
                widget["file_mb"] = None
        return context


class ContentForm(forms.ModelForm):
    """Common behaviour: staff-only fields, rich text, picture descriptions."""

    #: The form's sections in order: (legend, [field names]), or the prefix
    #: of a list of rows (see editing.views.Rows). Fields not listed are not shown.
    fieldsets: list = []
    #: Whether the picture (image, flyer or cover) must be given: venues, shows, media and articles.
    picture_required = False
    #: Whether a title in ALL CAPS (titles.shouting), when new or changed, is asked about before saving: names may
    #: be trademarked or acronyms written so.
    ask_caps = False

    def __init__(self, *args, user, uploader=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        #: Whose waiting uploads the form takes: the user's, or a moderator's correcting it on the review page.
        self.uploader = uploader or user
        if not moderates(user):
            for name in STAFF_FIELDS:
                if name == "status" and self._owner_may_unpublish(user):
                    self.fields["status"].choices = [(Status.PUBLISHED, Status.PUBLISHED.label),
                                                     (Status.DRAFT, Status.DRAFT.label)]
                    # Changes saved without it (say, before owners had it) keep the status.
                    self.fields["status"].required = False
                    continue
                self.fields.pop(name, None)
        if "body" in self.fields:
            self.fields["body"].widget = TinyMCE()
            self.fields["body"].label = "Description"
        if "status" in self.fields and not self.instance.pk:
            self.initial.setdefault("status", Status.PUBLISHED)
        if "slug" in self.fields:
            self.fields["slug"].label = "Web address"
            self.fields["slug"].help_text = (
                f"The last part of /{self.instance.url_prefix}/…  Changing it keeps the old address working.")
        add_default_slug(self)
        for image, alt in IMAGE_ALT.items():
            if image in self.fields:
                if self.picture_required:
                    self.fields[image].required = True
                self.fields[image].widget = ImageInput(
                    attrs={"accept": ",".join(f".{e}" for e in uploads.IMAGE_EXTENSIONS) + ",image/*"})
                self.fields[image].widget.is_required = self.fields[image].required
                self.fields[alt].label = "Alt Text"
                self.fields[alt].help_text = ""
                # Filled in from the title as you leave it (rows.js), if empty.
                if "title" in self.fields:
                    self.fields[alt].widget.attrs["data-default-from"] = self["title"].auto_id
        for name in self._upload_fields():
            self.fields[f"{name}_pending"] = forms.CharField(required=False, widget=forms.HiddenInput)
        for image in IMAGE_ALT:
            if image in self.fields:
                self.fields[image].widget.attrs.update(self._upload_attrs(image, "image"))
                self._image_editor(image)
                self.fields[image].widget.remove_url = self._remove_url(image)
        #: File field -> storage path of a file kept from an earlier try.
        self._pending = {}
        if self.is_bound:
            self._restore_uploads()

    def clean_title(self):
        """The guidelines' title rules (titles.py): no emoji, styled letters or "AAA" prefixes."""
        title = self.cleaned_data.get("title", "")
        if message := titles.problem(title):
            raise forms.ValidationError(message)
        return title

    # --- Uploads survive a form with errors (see uploads.py) ----------------

    def _upload_attrs(self, name, kind):
        """Hooks for rows.js, which sends the file as soon as it's chosen."""
        limit = site_settings().image_max_bytes if kind == "image" else site_settings().audio_max_bytes
        return {
            "data-upload": reverse("upload-chunk"), "data-discard": reverse("upload-discard"), "data-kind": kind,
            "data-pending": self[f"{name}_pending"].auto_id,
            "data-chunk-bytes": uploads.CHUNK_BYTES, "data-max-bytes": limit,
        }

    def _remove_url(self, name):
        """Where the saved picture is removed at once."""
        from .views import KINDS, kind_of

        item = self.instance
        if not item.pk or not getattr(item, "slug", None):
            return None
        kind = kind_of(type(item))
        return reverse(f"{kind}-remove-picture", args=[item.slug, name]) if kind in KINDS else None

    def _image_editor(self, name):
        """The picture editor's hidden box for ``name`` (see images.py), and for a saved picture, the
        file as uploaded and its current edit, so the editor starts from them."""
        self.fields[f"{name}_edit"] = forms.CharField(required=False, widget=forms.HiddenInput)
        attrs = self.fields[name].widget.attrs
        attrs["data-edit"] = self[f"{name}_edit"].auto_id
        current = getattr(self.instance, name, None)
        if not current:
            return
        record = images.saved_edit(self.instance, name)
        original = record.original if record else current.name
        if not images.editable(original):
            return
        attrs["data-original"] = default_storage.url(original)
        size = images.upright_size(original) if record else None
        if record and size:
            attrs["data-saved-edit"] = images.as_json(record, size)

    def finish_images(self, obj):
        """After saving: make the edited copies of pictures edited in the picture editor."""
        for name in IMAGE_ALT:
            if name not in self.fields:
                continue
            value = self.cleaned_data.get(name)
            images.finish(obj, name, images.parse(self.cleaned_data.get(f"{name}_edit")),
                          new_file=bool(value) and name in self.changed_data, cleared=value is False)

    def _upload_fields(self):
        return [name for name in UPLOAD_FIELDS if name in self.fields]

    def _show_pending(self, name, path):
        self._pending[name] = path
        self.fields[name].widget.pending = {"url": default_storage.url(path), "name": posixpath.basename(path)}

    def _restore_uploads(self):
        for name in self._upload_fields():
            token = self.data.get(self.add_prefix(f"{name}_pending"))
            path = uploads.path_from_token(token, self.uploader) if token else None
            if path is None:
                continue
            key = self.add_prefix(name)
            if self.files.get(key):  # a different file was chosen instead
                uploads.discard(path)
                continue
            self.files = self.files.copy()
            self.files[key] = uploads.open_file(path)
            self._show_pending(name, path)

    def keep_uploads(self):
        """After errors: store newly chosen files for the next try."""
        data = None
        for name in self._upload_fields():
            upload = self.files.get(self.add_prefix(name))
            if not upload or name in self._pending or self.has_error(name):
                continue
            upload.seek(0)
            path = default_storage.save(uploads.new_path(upload.name, self.uploader), upload)
            self._show_pending(name, path)
            data = data or self.data.copy()
            data[self.add_prefix(f"{name}_pending")] = uploads.token_for(path, self.uploader)
        if data is not None:
            self.data = data

    def discard_pending(self):
        """After saving: the file now has its own copy; drop the waiting one."""
        for name, path in self._pending.items():
            upload = self.files.get(self.add_prefix(name))
            if upload is not None:
                upload.close()
            uploads.discard(path)

    # --- The owner (Moderators and Admins, on the edit page) ---------------

    def add_owner_field(self):
        """The Owner box, for a saved item that has one. Moderators and Admins give it to any
        member (an Admin's item is then out of a Moderator's reach); only Admins leave it with nobody."""
        from mnvibe.core.permissions import owner

        item = self.instance
        if not (moderates(self.user) and item.pk and hasattr(item, "memberships")):
            return
        users = get_user_model().objects.filter(is_active=True)
        self.fields["owner"] = MemberChoiceField(users, required=False, label="Owner", initial=owner(item))
        if not is_admin(self.user):
            self.fields["owner"].widget.attrs["required"] = True

    def clean_owner(self):
        """A form sent without the Owner box keeps the owner; only Admins empty it."""
        if self.add_prefix("owner") not in self.data:
            return self.fields["owner"].initial
        chosen = self.cleaned_data.get("owner")
        if chosen is None and not is_admin(self.user):
            raise forms.ValidationError("Choose an owner.")
        return chosen

    def save_owner(self, item):
        """Give ``item`` to the chosen owner, with the other dates of its series. A new owner other than the
        person saving gets a closed Ownership case saying so (mnvibe.cases)."""
        from mnvibe.accounts.models import Membership
        from mnvibe.core.permissions import owner

        if "owner" not in self.fields or self.cleaned_data["owner"] == owner(item):
            return

        items = [item]
        if getattr(item, "series_id", None) and not item.detached_from_series:
            items += list(item.series.events.filter(detached_from_series=False).exclude(pk=item.pk))
        chosen = self.cleaned_data["owner"]
        for each in items:
            if chosen is None:
                each.memberships.all().delete()
            else:
                Membership.objects.update_or_create(
                    content_type=ContentType.objects.get_for_model(each), object_id=each.pk,
                    defaults={"user": chosen})
        if chosen is not None and chosen.pk != self.user.pk:
            from mnvibe.cases.actions import owner_given

            owner_given(item, chosen, self.user)

    def clean_status(self):
        return self.cleaned_data.get("status") or self.instance.status

    def _owner_may_unpublish(self, user) -> bool:
        """Owners choose Published or Draft for their published or draft
        item (Moderators and Admins get every status)."""
        from mnvibe.core.permissions import can_unpublish

        instance = self.instance
        return (instance.pk is not None and getattr(instance, "status", None) in (Status.PUBLISHED, Status.DRAFT)
                and can_unpublish(user, instance))

    def layout(self):
        """("fields", legend, [bound fields], note) or ("rows", prefix, [bound fields after the rows]), in
        order, skipping sections whose fields were all removed. A list of rows is named by its prefix alone, or
        ("rows", prefix, [names]) to put fields at the bottom of its section."""
        for entry in self.fieldsets:
            if isinstance(entry, str):
                yield "rows", entry, []
                continue
            if entry[0] == "rows":
                yield "rows", entry[1], [self[name] for name in entry[2] if name in self.fields]
                continue
            legend, names = entry
            names = [n for name in names for n in ((DEFAULT_SLUG, name) if name == "slug" else (name,))]
            fields = [self[name] for name in names if name in self.fields]
            if fields:
                yield "fields", legend, fields, self.section_note(legend)

    def clean_slug(self):
        return clean_slug(self)

    def section_note(self, legend) -> str:
        """Text shown at the bottom of a section, if any."""
        return ""

    def clean_body(self):
        return clean_html(self.cleaned_data.get("body", ""))

    def clean(self):
        cleaned = super().clean()
        for image, alt in IMAGE_ALT.items():
            upload = cleaned.get(image)
            if isinstance(upload, UploadedFile) and upload.size > site_settings().image_max_bytes:
                self.add_error(image, uploads.too_big_message("image"))
            elif isinstance(upload, UploadedFile) and _megapixels(upload) > site_settings().image_max_megapixels:
                self.add_error(image, uploads.too_many_pixels_message())
            # A picture without alt text is described by the title.
            if image in self.fields and cleaned.get(image) and not (cleaned.get(alt) or "").strip():
                cleaned[alt] = (cleaned.get("title") or "")[: self.instance._meta.get_field(alt).max_length]
        return cleaned


def add_default_slug(form):
    """The "Use default URL slug" box above the web address, as on the old Drupal site: ticked on new
    items, and on saved ones whose address is still the one made from the title. While it's ticked the web address box is disabled (rows.js keeps the two in step), and
    saving makes the address from the title."""
    if "slug" not in form.fields:
        return
    form.fields["slug"].required = False
    form.default_slug = form.add_prefix(DEFAULT_SLUG) in form.data if form.is_bound else (
        form.instance.pk is None or form.instance.slug == form.instance.default_slug())
    form.fields[DEFAULT_SLUG] = forms.BooleanField(
        required=False, label="Use default URL slug", initial=form.default_slug,
        widget=forms.CheckboxInput(attrs={"data-default-slug": form["slug"].auto_id}))
    form.fields["slug"].disabled = form.default_slug


def clean_slug(form) -> str:
    """Empty (made from the title when saved) while "Use default URL slug" is ticked."""
    return "" if form.default_slug else form.cleaned_data.get("slug", "")


def _megapixels(upload) -> float:
    """Size of an uploaded picture; Django's image check has already read its header."""
    width, height = getattr(getattr(upload, "image", None), "size", (0, 0))
    return width * height / 1_000_000


# --- Directory -----------------------------------------------------------
DIRECTORY_FIELDS = ["title", "index_letter", "image", "image_alt", "body"]
#: Directory entries (artists, venues...) have names, not titles.
DIRECTORY_LABELS = {"title": "Name", "index_letter": "Letter to sort by"}


class DirectoryForm(ContentForm):
    """Artists, labels, promoters and venues: listed A-Z under a chosen letter."""

    ask_caps = True

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        field = self.fields["index_letter"]
        field.required = True
        field.help_text = ""
        field.widget.attrs.update({
            "size": 2, "maxlength": 1, "autocomplete": "off", "style": "text-transform: uppercase",
            # Filled in from the name as it's typed (rows.js), until changed by hand: the words skipped first.
            "data-letter-from": self["title"].auto_id, "data-skip": " ".join(SKIP_PREFIXES),
        })

    def clean_index_letter(self):
        letter = (self.cleaned_data.get("index_letter") or "").strip().upper()
        if letter.isdigit():
            letter = "#"
        if letter and not (letter == "#" or "A" <= letter <= "Z"):
            raise forms.ValidationError("Use a letter A to Z, or # for numbers.")
        return letter

    def clean(self):
        cleaned = super().clean()
        title, letter = cleaned.get("title"), cleaned.get("index_letter")
        changed = not self.instance.pk or {"title", "index_letter"} & set(self.changed_data)
        if title and letter and changed:
            # Order within the letter's page: "Lofthus, Sam" under L.
            self.instance.sort_name, matched = seed_sort_name(title, letter)
            if not matched:
                self.add_error("index_letter", "Use the first letter of one of the name's words.")
        #: Others of this kind with the same name (duplicates.py): refused, and listed in a toast by the view.
        self.duplicates = []
        if title and duplicates.renamed(self):
            self.duplicates = duplicates.others(self._meta.model, title, exclude=self.instance.pk)
            if self.duplicates:
                self.add_error("title", f"This {self._meta.model._meta.verbose_name} already exists.")
        return cleaned


STATUS_FIELDS = ("Publishing", ["status", "slug"])


def _directory_form(model):
    """The edit form of a directory entry with nothing of its own beyond the shared fields and links."""
    meta = type("Meta", (), {"model": model, "fields": [*DIRECTORY_FIELDS, "status", "slug"],
                             "labels": DIRECTORY_LABELS})
    fieldsets = [(model._meta.verbose_name.title(), DIRECTORY_FIELDS), "links", STATUS_FIELDS]
    return type(f"{model.__name__}Form", (DirectoryForm,), {"Meta": meta, "fieldsets": fieldsets, "__module__": __name__})


ArtistForm = _directory_form(Artist)
LabelForm = _directory_form(Label)
PromoterForm = _directory_form(Promoter)


class MapPreview(forms.Widget):
    """A Google map of the venue, redrawn by rows.js as the name and address
    are typed. Nothing is submitted: Google finds the place itself."""

    template_name = "editing/widgets/map_preview.html"
    base = src = sources = ""

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        context["widget"].update(base=self.base, src=self.src, sources=self.sources)
        return context

    def id_for_label(self, id_):
        return ""  # the label names the map; it can't point at a frame


class VenueForm(DirectoryForm):
    picture_required = True
    ask_caps = True
    map = forms.Field(label="Map", required=False, disabled=True, widget=MapPreview)

    class Meta:
        model = Venue
        fields = [*DIRECTORY_FIELDS, "street", "city", "state", "postal_code", "status", "slug"]
        labels = {**DIRECTORY_LABELS, "postal_code": "ZIP code"}

    fieldsets = [
        ("Venue", DIRECTORY_FIELDS),
        ("Address", ["street", "city", "state", "postal_code", "map"]),
        "links",
        STATUS_FIELDS,
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not maps.embed_base():
            del self.fields["map"]  # no API key
            return
        widget = self.fields["map"].widget
        widget.base = maps.embed_base()
        widget.src = maps.embed_url(self.instance) if self.instance.pk else ""
        widget.sources = " ".join(self[f].auto_id for f in maps.QUERY_FIELDS)


class OrderedRowForm(forms.ModelForm):
    """A row in a list (lineup, credits, links). A blank order goes last."""

    LAST = 10_000
    #: The field that must not repeat within the list, and where the error goes.
    unique_field = None

    def duplicate_key(self):
        """What makes two rows the same; None for no check."""
        value = self.cleaned_data.get(self.unique_field) if self.unique_field else None
        return value.strip().lower() if isinstance(value, str) else value

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["order"].required = False
        self.fields["order"].widget.attrs.update({"min": 1, "style": "width: 5em"})

    def clean_order(self):
        order = self.cleaned_data.get("order")
        return self.LAST if order is None else order

    def has_changed(self):
        # Reordering numbers every row, including empty ones; an empty row
        # with only a number is still empty.
        return any(name != "order" for name in self.changed_data)


# --- Shows ---------------------------------------------------------------
class EventForm(ContentForm):
    """A show. A show can repeat (see :mod:`mnvibe.events.series`): editing
    one of its dates asks, like a calendar app, whether the change is for
    this date only or this and all later dates."""

    picture_required = True
    ask_caps = True

    starts_at = forms.SplitDateTimeField(label="Starts", widget=DateAndTime("Start"))
    #: An end time earlier than the start time on the same day means the next day; the same time is refused.
    ends_at = forms.SplitDateTimeField(label="Ends", widget=DateAndTime("End"))
    apply_to = forms.ChoiceField(
        label="Save changes to", widget=forms.RadioSelect, initial="this", required=False,
        choices=[("this", "This date only"), ("later", "This date and all later dates")],
    )
    repeats = forms.ChoiceField(label="Repeats", choices=series.REPEAT_CHOICES, required=False)
    repeat_every = forms.IntegerField(
        label="Every how many weeks", min_value=1, max_value=12, initial=1, required=False,
        widget=forms.NumberInput(attrs={"style": "width: 4em"}),
    )
    repeat_until = forms.DateField(
        label="Repeat until", required=False, widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    venue = NameChoiceField(Venue, required=False, help_text="Start typing to see suggestions.")
    genres = NameListField(Genre, required=False)

    class Meta:
        formfield_callback = formfield
        model = Event
        fields = [
            "title", "starts_at", "ends_at", "cancelled", "venue", "genres",
            "age_limit", "tickets_url", "flyer", "flyer_alt", "body", "status", "slug",
        ]
        labels = {"cancelled": "This show is cancelled", "tickets_url": "Ticketing URL", "flyer": "Flyer"}

    fieldsets = [
        ("This show repeats", ["apply_to"]),
        ("Show", ["title", "flyer", "flyer_alt"]),
        ("When", ["starts_at", "ends_at", "repeats", "repeat_every", "repeat_until"]),
        ("Venue", ["venue"]),
        ("rows", "prices", ["tickets_url"]),
        ("Details", ["age_limit", "body"]),
        ("Genres", ["genres"]),
        "lineup",
        "presenters",
        "links",
        ("Publishing", ["cancelled", "status", "slug"]),
    ]

    REPEAT_FIELDS = ("repeats", "repeat_every", "repeat_until")

    def section_note(self, legend) -> str:
        if legend != "When" or "repeats" not in self.fields:
            return ""
        return series.ahead_note()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        event = self.instance
        #: The series this date follows, if it hasn't been edited on its own.
        self.series = event.series if event.pk and event.follows_series else None
        self.original_start = event.starts_at
        self.original_status = event.status
        self.notice = ""
        if self.series:
            kind, every = series.parse_rule(self.series.rrule)
            self.initial.update(repeats=kind, repeat_every=every, repeat_until=self.series.until)
            self.notice = (f"This date is part of “{self.series}”: {self.series.describe()}, "
                           f"until {formatting.short_date(self.series.until)}.")
            if event.ends_at and event.ends_at < timezone.now():
                # The past is never changed by a series edit.
                self._drop("apply_to", *self.REPEAT_FIELDS)
                self.notice += " This date has passed, so changes apply to it alone and it gets its own page."
        else:
            self._drop("apply_to")
            if event.pk and event.series_id:  # edited on its own earlier
                self._drop(*self.REPEAT_FIELDS)
                self.notice = (f"This date of “{event.series}” was changed on its own, so changes to the series "
                               "no longer reach it.")

    def _drop(self, *names):
        for name in names:
            self.fields.pop(name, None)

    @property
    def mode(self):
        """None (not a series date), "this" or "later"."""
        if not self.series:
            return None
        return self.cleaned_data.get("apply_to") or "this"

    def clean(self):
        cleaned = super().clean()
        starts, ends = cleaned.get("starts_at"), cleaned.get("ends_at")
        if starts and ends and ends == starts:
            # The same moment is a mistake, not a 24-hour show.
            self.add_error("ends_at", "The show must end after it starts.")
            ends = None
        if starts and ends and ends <= starts and ends.date() == starts.date():
            # 10pm to 2am: the next day, on the clock.
            ends = series.moment(series.wall(ends) + timedelta(days=1))
            cleaned["ends_at"] = self.instance.ends_at = ends
        if starts and ends and ends <= starts:
            self.add_error("ends_at", "The show must end after it starts.")
        self.repeat = None
        if self.mode != "this" and starts and "repeats" in self.fields:
            kind, until = cleaned.get("repeats"), cleaned.get("repeat_until")
            first_day = series.wall(starts).date()
            if kind:
                problem = series.check_start(kind, first_day)
                if problem:
                    self.add_error("repeats", problem)
                if not until:
                    self.add_error("repeat_until", "Choose the last date it can repeat on.")
                elif until < first_day:
                    self.add_error("repeat_until", "The last date can't be before the start date.")
                self.repeat = (kind, cleaned.get("repeat_every") or 1, until)
        return cleaned

    def after_save(self, event, *, rows_changed=False):
        """Make, change or leave the series once the show and its rows are
        saved. Returns True when the show's old address now belongs to its
        series page (no redirect wanted).

        A new status (say, Published) always reaches every current and
        future date of the series, whichever choice was made, and on its
        own doesn't detach the date."""
        if self.series and event.status != self.original_status:
            self.series.events.filter(detached_from_series=False, ends_at__gte=timezone.now()).exclude(
                pk=event.pk).exclude(status=Status.ARCHIVED).update(status=event.status, updated_at=timezone.now())
        if self.mode == "this":
            # The repeat boxes don't apply to "this date only".
            if rows_changed or set(self.changed_data) - {"status", "owner", "apply_to", *self.REPEAT_FIELDS}:
                event.detached_from_series = True
                event.save(update_fields=["detached_from_series", "updated_at"])
            return False
        if self.mode == "later":
            self._change_later(event)
            return False
        if self.repeat and "repeats" in self.fields:
            self._start_series(event)
            return True
        return False

    def _series_values(self, event, kind, every, until):
        return {
            "title": event.title,
            "rrule": series.build_rule(kind, every, series.wall(event.starts_at).date()),
            "first_start": event.starts_at,
            "duration": series.wall(event.ends_at) - series.wall(event.starts_at),
            "until": until,
        }

    def _start_series(self, event):
        """A new show, or a one-off show, now repeats. The show becomes the
        first date; the series page takes over its address."""
        new = EventSeries(slug=event.slug, **self._series_values(event, *self.repeat))
        new.save()
        event.series = new
        event.series_date = series.wall(event.starts_at).date()
        event.slug = ""
        event.slug = event.dated_slug()
        event.save()
        series.sync(new, source=event)

    def _change_later(self, event):
        """This date and all later ones change; earlier ones keep their
        details (they're detached, getting their own pages)."""
        current = self.series
        dates = current.events.filter(detached_from_series=False).exclude(pk=event.pk)
        earliest = min(self.original_start, event.starts_at)
        dates.filter(starts_at__lt=earliest).update(detached_from_series=True)
        if event.starts_at > self.original_start:  # moved later: dates it jumped over are replaced
            dates.filter(starts_at__gt=self.original_start, starts_at__lt=event.starts_at).update(
                status=Status.ARCHIVED)
        if self.repeat:
            values = self._series_values(event, *self.repeat)
        else:  # "Doesn't repeat": the series ends with this date
            values = self._series_values(event, *series.parse_rule(current.rrule),
                                         until=series.wall(event.starts_at).date())
        for name, value in values.items():
            setattr(current, name, value)
        current.save()
        event.series_date = series.wall(event.starts_at).date()  # the rule counts from here now
        event.save(update_fields=["series_date", "updated_at"])
        series.sync(current, source=event, refresh=True)


class LineupForm(OrderedRowForm):
    artist = NameChoiceField(Artist)
    unique_field = "artist"

    class Meta:
        model = LineupSlot
        fields = ["order", "artist"]
        labels = {"order": "Order"}


class PriceForm(OrderedRowForm):
    class Meta:
        model = EventPrice
        fields = ["order", "description", "amount"]
        labels = {"amount": "Price ($)"}
        help_texts = {"amount": "0 for free."}
        widgets = {
            "description": forms.TextInput(attrs={"placeholder": "e.g. Presale"}),
            "amount": forms.NumberInput(attrs={"min": 0, "step": "0.01", "style": "width: 7em"}),
        }

    unique_field = "description"

    def duplicate_key(self):
        return ((self.cleaned_data.get("description") or "").strip().lower(), self.cleaned_data.get("amount"))

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("amount") is None and not cleaned.get("description"):
            self.add_error("amount", "Enter a price or a description, or remove the row.")
        return cleaned


#: What a show's "Presented by" rows can name, in the order offered.
PRESENTER_MODELS = (Promoter, Artist, Label)


class PresenterForm(OrderedRowForm):
    """One presenter: a promoter, an artist or a label, in one name box."""

    unique_field = "name"

    def duplicate_key(self):
        return self.instance.entity

    name = forms.CharField(
        label="Name",
        widget=forms.TextInput(attrs={"list": "presenter-names", "autocomplete": "off", "size": 40}),
    )

    class Meta:
        model = Presenter
        fields = ["order"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        entity = self.instance.entity if self.instance.pk else None
        if entity is not None:
            self.initial["name"] = typed_label(entity, set())

    def clean(self):
        cleaned = super().clean()
        name = (cleaned.get("name") or "").strip()
        if not name:
            self.add_error("name", "Enter a name, or remove the row.")
            return cleaned
        try:
            entity = find_typed(PRESENTER_MODELS, name)
        except forms.ValidationError as e:
            self.add_error("name", e)
            return cleaned
        for model in PRESENTER_MODELS:
            setattr(self.instance, model._meta.model_name, entity if isinstance(entity, model) else None)
        return cleaned


class OrderedRows:
    """Formset mixin: rows saved in the order given (blank orders last),
    renumbered 1, 2, 3...; the delete box reads "Remove"."""

    def add_fields(self, form, index):
        super().add_fields(form, index)
        if "DELETE" in form.fields:
            form.fields["DELETE"].label = "Remove"

    def clean(self):
        # Before Django's own uniqueness check, which skips rows marked here
        # and whose message is less helpful.
        self._refuse_duplicates()
        super().clean()

    def _refuse_duplicates(self):
        seen = set()
        for form in self.forms:
            if (not form.has_changed() and not form.instance.pk) or self._should_delete_form(form):
                continue
            if not hasattr(form, "cleaned_data") or form.errors:
                continue
            key = form.duplicate_key()
            if key is None or key == "":
                continue
            if key in seen:
                form.add_error(form.unique_field, "Already in this list. Remove one of them.")
            seen.add(key)

    def save(self, commit=True):
        saved = super().save(commit=False)
        for obj in self.deleted_objects:
            obj.delete()
        kept = [f.instance for f in self.forms if f.instance.pk or f.instance in saved]
        kept.sort(key=lambda obj: obj.order if obj.order is not None else OrderedRowForm.LAST)
        for number, obj in enumerate(kept, start=1):
            obj.order = number
            obj.save()
        return kept


class OrderedInlineFormSet(OrderedRows, forms.BaseInlineFormSet):
    pass


LineupFormSet = inlineformset_factory(
    Event, LineupSlot, form=LineupForm, formset=OrderedInlineFormSet, extra=1, can_delete=True,
)
PresenterFormSet = inlineformset_factory(
    Event, Presenter, form=PresenterForm, formset=OrderedInlineFormSet, extra=1, can_delete=True,
)
PriceFormSet = inlineformset_factory(
    Event, EventPrice, form=PriceForm, formset=OrderedInlineFormSet, extra=0, can_delete=True,
)


# --- Recordings ----------------------------------------------------------
class ReleaseForm(ContentForm):
    picture_required = True
    ask_caps = True
    genres = NameListField(Genre, required=False)
    label = NameChoiceField(Label, required=False, help_text="Start typing to see suggestions.")

    class Meta:
        model = Release
        fields = [
            "kind", "title", "label", "embed_url", "audio_file",
            "cover", "cover_alt", "genres", "body", "status", "slug",
        ]
        labels = {"kind": "Type", "embed_url": "Player link", "cover": "Image"}
        widgets = {
            "embed_url": forms.Textarea(attrs={"rows": 3}),
        }

    fieldsets = [
        ("Recording", ["kind", "title", "cover", "cover_alt"]),
        ("Player", ["embed_url", "audio_file"]),
        "credits",
        ("Details", ["body"]),
        ("Label", ["label"]),
        ("Genres", ["genres"]),
        "links",
        STATUS_FIELDS,
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["kind"].choices = [("", "—"), *Release.Kind.choices]  # HTML wants the blank choice to show something
        if "audio_file" in self.fields:
            self.fields["audio_file"].label = "Audio file"
            self.fields["audio_file"].help_text = (
                f"{', '.join(e.upper() for e in waveforms.AUDIO_EXTENSIONS)}, up to "
                f"{site_settings().audio_max_mb:,} MB. Plays here with a waveform."
            )
            self.fields["audio_file"].widget = AudioInput(attrs={
                "accept": ",".join(f".{e}" for e in waveforms.AUDIO_EXTENSIONS) + ",audio/*",
                **self._upload_attrs("audio_file", "audio"),
            })
            self.fields["audio_file"].widget.is_required = self.fields["audio_file"].required
        self.fields["embed_url"].help_text = (
            "Paste the link to the track, mix or video (SoundCloud, Bandcamp, Mixcloud, YouTube, Vimeo…), "
            "or the site's embed code."
        )

    def clean_audio_file(self):
        audio = self.cleaned_data.get("audio_file")
        if isinstance(audio, UploadedFile):  # newly chosen; files already here may be bigger
            if not uploads.audio_extension_ok(audio.name):
                raise forms.ValidationError(uploads.wrong_type_message())
            if audio.size > site_settings().audio_max_bytes:
                raise forms.ValidationError(uploads.too_big_message())
        return audio

    def clean_embed_url(self):
        value = embeds.normalize(self.cleaned_data.get("embed_url", ""))
        if value and embeds.player(value) is None:
            raise forms.ValidationError(
                "That link can't be played here. Use a SoundCloud, Bandcamp, Mixcloud, YouTube or Vimeo link, "
                "or the embed code those sites offer."
            )
        return value


class CreditForm(OrderedRowForm):
    artist = NameChoiceField(Artist)
    unique_field = "artist"

    class Meta:
        model = ReleaseCredit
        fields = ["order", "artist"]


CreditFormSet = inlineformset_factory(
    Release, ReleaseCredit, form=CreditForm, formset=OrderedInlineFormSet, extra=1, can_delete=True,
)


# --- Articles and genres -------------------------------------------------
class ArticleForm(ContentForm):
    class Meta:
        model = Article
        fields = ["title", "byline", "summary", "image", "image_alt", "body", "featured", "status", "slug"]
        widgets = {"summary": forms.Textarea(attrs={"rows": 3})}

    fieldsets = [
        ("Article", ["title", "image", "image_alt", "byline", "body", "summary"]),
        ("Publishing", ["featured", "status", "slug"]),
    ]

    @property
    def picture_required(self):
        """Articles for Stuff need a picture; the site's own pages (Help) don't."""
        return not self.instance.page

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "byline" in self.fields:
            writers = Q(is_superuser=True) | Q(groups__name=WRITER) | Q(pk=self.instance.byline_id)
            self.fields["byline"].queryset = get_user_model().objects.filter(writers).distinct().order_by("username")
            if not self.instance.pk:
                self.initial.setdefault("byline", self.user.pk)
        elif not self.instance.pk:
            self.instance.byline = self.user  # a Writer's article is under their name


class GenreForm(forms.ModelForm):
    fieldsets = [("Genre", ["name", "slug"])]

    class Meta:
        model = Genre
        fields = ["name", "slug"]
        labels = {"slug": "Web address"}

    def __init__(self, *args, user, uploader=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.fields["slug"].help_text = "The last part of /genre/…"
        if not moderates(user):
            self.fields.pop("slug")
        add_default_slug(self)

    layout = ContentForm.layout
    clean_slug = ContentForm.clean_slug
    section_note = ContentForm.section_note


# --- The Network page's links (Admins only) -------------------------------
class NetworkLinkForm(ContentForm):
    class Meta:
        formfield_callback = formfield
        model = NetworkLink
        fields = ["title", "image", "image_alt", "url", "description", "slug"]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    fieldsets = [("Link", ["title", "image", "image_alt", "url", "description"]), ("Publishing", ["slug"])]


# --- Footer taglines (Admins only) -----------------------------------------
class TaglineForm(ContentForm):
    class Meta:
        formfield_callback = formfield
        model = Tagline
        fields = ["text"]

    fieldsets = [("Tagline", ["text"])]


# --- Links (any item) ----------------------------------------------------
class LinkForm(OrderedRowForm):
    unique_field = "url"

    class Meta:
        formfield_callback = formfield
        model = Link
        fields = ["order", "url", "title"]
        labels = {"url": "URL", "title": "Link text (optional)"}


class OrderedGenericFormSet(OrderedRows, BaseGenericInlineFormSet):
    pass


LinkFormSet = generic_inlineformset_factory(
    Link, form=LinkForm, formset=OrderedGenericFormSet, extra=1, can_delete=True,
)


#: Suggestions for name boxes, by the id of the <datalist> they use.
DATALISTS = {
    datalist_id(Artist): lambda: datalist_options(Artist),
    datalist_id(Venue): lambda: datalist_options(Venue),
    datalist_id(Label): lambda: datalist_options(Label),
    datalist_id(Genre): lambda: NameListField(Genre).options(),
    "presenter-names": lambda: typed_options(PRESENTER_MODELS),
}
