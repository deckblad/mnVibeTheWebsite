"""The editing forms, shared by staff and (from Phase B) members.

Everyone uses the same form for a given kind of item. What differs by role
is decided in :mod:`mnvibe.core.permissions` and by ``STAFF_FIELDS`` here:
fields only staff see.
"""

import posixpath
from datetime import timedelta

from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.forms import (
    BaseGenericInlineFormSet,
    generic_inlineformset_factory,
)
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import UploadedFile
from django.db import models
from django.forms import inlineformset_factory
from django.urls import reverse
from tinymce.widgets import TinyMCE

from mnvibe.articles.models import Article
from mnvibe.core import embeds, maps, thumbnails, waveforms
from mnvibe.core.html import clean_html
from mnvibe.core.models import Genre, Link, Status
from mnvibe.core.sort_names import seed_sort_name
from mnvibe.directory.models import Artist, Label, Promoter, Venue
from mnvibe.events.models import Event, EventPrice, LineupSlot, Presenter
from mnvibe.releases.models import Release, ReleaseCredit

from . import uploads
from .fields import (
    NameChoiceField,
    NameListField,
    datalist_id,
    datalist_options,
    find_typed,
    typed_label,
    typed_options,
)

#: Fields only staff see and change.
STAFF_FIELDS = ("status", "slug", "featured", "byline")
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


class DateTimeInput(forms.DateTimeInput):
    input_type = "datetime-local"

    def __init__(self, **kwargs):
        super().__init__(format="%Y-%m-%dT%H:%M", **kwargs)


class ImageInput(forms.ClearableFileInput):
    """File input that shows the current picture as a thumbnail, linking to
    the original in a new tab."""

    template_name = "editing/widgets/image_input.html"
    clear_checkbox_label = "Remove this picture"
    input_text = "Replace with"

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        if context["widget"]["is_initial"]:
            context["widget"]["thumb_url"] = thumbnails.url(value, "small")
        context["widget"]["pending"] = getattr(self, "pending", None)
        return context


class AudioInput(forms.ClearableFileInput):
    """File input for audio: names the current file, and (with rows.js)
    sends a newly chosen one to the server in pieces, with progress."""

    template_name = "editing/widgets/audio_input.html"
    clear_checkbox_label = "Remove this audio file"
    input_text = "Replace with"

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        widget = context["widget"]
        widget["pending"] = getattr(self, "pending", None)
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

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        if not user.is_staff:
            for name in STAFF_FIELDS:
                self.fields.pop(name, None)
        if "body" in self.fields:
            self.fields["body"].widget = TinyMCE()
            self.fields["body"].label = "Description"
        if "status" in self.fields and not self.instance.pk:
            self.initial.setdefault("status", Status.PUBLISHED)
        if "slug" in self.fields:
            self.fields["slug"].label = "Web address"
            self.fields["slug"].help_text = (
                f"The last part of /{self.instance.url_prefix}/…  Leave blank to make one from the title. "
                "Changing it keeps the old address working."
            )
        for image, alt in IMAGE_ALT.items():
            if image in self.fields:
                self.fields[image].widget = ImageInput(
                    attrs={"accept": ",".join(f".{e}" for e in uploads.IMAGE_EXTENSIONS) + ",image/*"})
                self.fields[alt].label = "Alt Text"
                self.fields[alt].help_text = ""
                if "title" in self.fields:
                    self.fields[alt].widget.attrs["data-default-from"] = self["title"].auto_id
        for name in self._upload_fields():
            self.fields[f"{name}_pending"] = forms.CharField(required=False, widget=forms.HiddenInput)
        for image in IMAGE_ALT:
            if image in self.fields:
                self.fields[image].widget.attrs.update(self._upload_attrs(image, "image"))
        #: File field -> storage path of a file kept from an earlier try.
        self._pending = {}
        if self.is_bound:
            self._restore_uploads()

    # --- Uploads survive a form with errors (see uploads.py) ----------------

    def _upload_attrs(self, name, kind):
        """Hooks for rows.js, which sends the file as soon as it's chosen."""
        limit = settings.IMAGE_UPLOAD_MAX_BYTES if kind == "image" else settings.AUDIO_UPLOAD_MAX_BYTES
        return {
            "data-upload": reverse("upload-chunk"), "data-discard": reverse("upload-discard"), "data-kind": kind,
            "data-pending": self[f"{name}_pending"].auto_id,
            "data-chunk-bytes": uploads.CHUNK_BYTES, "data-max-bytes": limit,
        }

    def _upload_fields(self):
        return [name for name in UPLOAD_FIELDS if name in self.fields]

    def _show_pending(self, name, path):
        self._pending[name] = path
        self.fields[name].widget.pending = {"url": default_storage.url(path), "name": posixpath.basename(path)}

    def _restore_uploads(self):
        for name in self._upload_fields():
            token = self.data.get(self.add_prefix(f"{name}_pending"))
            path = uploads.path_from_token(token, self.user) if token else None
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
            path = default_storage.save(uploads.new_path(upload.name, self.user), upload)
            self._show_pending(name, path)
            data = data or self.data.copy()
            data[self.add_prefix(f"{name}_pending")] = uploads.token_for(path, self.user)
        if data is not None:
            self.data = data

    def discard_pending(self):
        """After saving: the file now has its own copy; drop the waiting one."""
        for name, path in self._pending.items():
            upload = self.files.get(self.add_prefix(name))
            if upload is not None:
                upload.close()
            uploads.discard(path)

    def layout(self):
        """("fields", legend, [bound fields]) or ("rows", prefix), in order,
        skipping sections whose fields were all removed."""
        for entry in self.fieldsets:
            if isinstance(entry, str):
                yield "rows", entry
                continue
            legend, names = entry
            fields = [self[name] for name in names if name in self.fields]
            if fields:
                yield "fields", legend, fields

    def clean_body(self):
        return clean_html(self.cleaned_data.get("body", ""))

    def clean(self):
        cleaned = super().clean()
        for image, alt in IMAGE_ALT.items():
            upload = cleaned.get(image)
            if isinstance(upload, UploadedFile) and upload.size > settings.IMAGE_UPLOAD_MAX_BYTES:
                self.add_error(image, uploads.too_big_message("image"))
            # A picture without alt text is described by the name.
            if image in self.fields and cleaned.get(image) and not (cleaned.get(alt) or "").strip():
                cleaned[alt] = (cleaned.get("title") or "")[: self.instance._meta.get_field(alt).max_length]
        return cleaned


# --- Directory -----------------------------------------------------------
DIRECTORY_FIELDS = ["title", "index_letter", "image", "image_alt", "body"]
#: Directory entries (artists, venues...) have names, not titles.
DIRECTORY_LABELS = {"title": "Name", "index_letter": "Letter to sort by"}


class DirectoryForm(ContentForm):
    """Artists, labels, promoters and venues: listed A-Z under a chosen letter."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        field = self.fields["index_letter"]
        field.required = True
        field.help_text = ""
        field.widget.attrs.update({
            "size": 2, "maxlength": 1, "autocomplete": "off", "style": "text-transform: uppercase",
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
            self.instance.sort_name = seed_sort_name(title, letter)[0]
        return cleaned


STATUS_FIELDS = ("Publishing", ["status", "slug"])


class ArtistForm(DirectoryForm):
    class Meta:
        model = Artist
        fields = [*DIRECTORY_FIELDS, "status", "slug"]
        labels = DIRECTORY_LABELS

    fieldsets = [("Artist", DIRECTORY_FIELDS), "links", STATUS_FIELDS]


class LabelForm(DirectoryForm):
    class Meta:
        model = Label
        fields = [*DIRECTORY_FIELDS, "status", "slug"]
        labels = DIRECTORY_LABELS

    fieldsets = [("Label", DIRECTORY_FIELDS), "links", STATUS_FIELDS]


class PromoterForm(DirectoryForm):
    class Meta:
        model = Promoter
        fields = [*DIRECTORY_FIELDS, "status", "slug"]
        labels = DIRECTORY_LABELS

    fieldsets = [("Promoter", DIRECTORY_FIELDS), "links", STATUS_FIELDS]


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
    duration_hours = forms.DecimalField(
        label="Or length in hours", required=False, min_value=0, max_value=168, decimal_places=2,
        help_text="Instead of an end time, e.g. 5 or 4.5.",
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
        labels = {
            "starts_at": "Starts", "ends_at": "Ends", "cancelled": "This show is cancelled",
            "tickets_url": "Tickets link", "flyer": "Flyer",
        }
        widgets = {"starts_at": DateTimeInput(), "ends_at": DateTimeInput()}

    fieldsets = [
        ("Show", ["title", "flyer", "flyer_alt"]),
        ("When", ["starts_at", "ends_at", "duration_hours"]),
        ("Where", ["venue"]),
        "prices",
        ("Details", ["age_limit", "tickets_url", "body"]),
        ("Genres", ["genres"]),
        "lineup",
        "presenters",
        "links",
        ("Publishing", ["cancelled", "status", "slug"]),
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["starts_at"].required = True

    def clean(self):
        cleaned = super().clean()
        starts, ends, hours = cleaned.get("starts_at"), cleaned.get("ends_at"), cleaned.get("duration_hours")
        if hours is not None:
            if ends:
                self.add_error("duration_hours", "Give an end time or a length, not both.")
            elif starts:
                cleaned["ends_at"] = starts + timedelta(hours=float(hours))
        if starts and cleaned.get("ends_at") and cleaned["ends_at"] < starts:
            self.add_error("ends_at", "The show must end after it starts.")
        return cleaned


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
    genres = NameListField(Genre, required=False)
    label = NameChoiceField(Label, required=False)

    class Meta:
        model = Release
        fields = [
            "kind", "title", "label", "released_on", "embed_url", "audio_file",
            "cover", "cover_alt", "genres", "body", "status", "slug",
        ]
        labels = {"kind": "Type", "released_on": "Release date", "embed_url": "Player link"}
        widgets = {
            "released_on": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "embed_url": forms.Textarea(attrs={"rows": 3}),
        }

    fieldsets = [
        ("Recording", ["title", "cover", "cover_alt", "kind", "label", "released_on"]),
        ("Player", ["embed_url", "audio_file"]),
        "credits",
        ("Details", ["body"]),
        ("Genres", ["genres"]),
        "links",
        STATUS_FIELDS,
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["kind"].choices = [("", ""), *Release.Kind.choices]
        if "audio_file" in self.fields:
            self.fields["audio_file"].label = "Audio file"
            self.fields["audio_file"].help_text = (
                f"{', '.join(e.upper() for e in waveforms.AUDIO_EXTENSIONS)}, up to "
                f"{settings.AUDIO_UPLOAD_MAX_BYTES // 1024 ** 2:,} MB. Plays here with a waveform."
            )
            self.fields["audio_file"].widget = AudioInput(attrs={
                "accept": ",".join(f".{e}" for e in waveforms.AUDIO_EXTENSIONS) + ",audio/*",
                **self._upload_attrs("audio_file", "audio"),
            })
        self.fields["embed_url"].help_text = (
            "Paste the link to the track, mix or video (SoundCloud, Bandcamp, Mixcloud, YouTube…), "
            "or the site's embed code."
        )

    def clean_audio_file(self):
        audio = self.cleaned_data.get("audio_file")
        if isinstance(audio, UploadedFile):  # newly chosen; files already here may be bigger
            if not uploads.audio_extension_ok(audio.name):
                raise forms.ValidationError(uploads.wrong_type_message())
            if audio.size > settings.AUDIO_UPLOAD_MAX_BYTES:
                raise forms.ValidationError(uploads.too_big_message())
        return audio

    def clean_embed_url(self):
        value = embeds.normalize(self.cleaned_data.get("embed_url", ""))
        if value and embeds.player(value) is None:
            raise forms.ValidationError(
                "That link can't be played here. Use a SoundCloud, Bandcamp, Mixcloud or YouTube link, "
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
        ("Article", ["title", "image", "image_alt", "byline", "summary", "body"]),
        ("Publishing", ["featured", "status", "slug"]),
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "byline" in self.fields:
            self.fields["byline"].queryset = get_user_model().objects.filter(is_staff=True).order_by("username")
            if not self.instance.pk:
                self.initial.setdefault("byline", self.user.pk)


class GenreForm(forms.ModelForm):
    fieldsets = [("Genre", ["name", "slug"])]

    class Meta:
        model = Genre
        fields = ["name", "slug"]
        labels = {"slug": "Web address"}

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.fields["slug"].required = False
        self.fields["slug"].help_text = "The last part of /genre/…  Leave blank to make one from the name."
        if not user.is_staff:
            self.fields.pop("slug")

    layout = ContentForm.layout


# --- Links (any item) ----------------------------------------------------
class LinkForm(OrderedRowForm):
    unique_field = "url"

    class Meta:
        formfield_callback = formfield
        model = Link
        fields = ["order", "url", "title"]
        labels = {"url": "Web address", "title": "Link text (optional)"}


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
