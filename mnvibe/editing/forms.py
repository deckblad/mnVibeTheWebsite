"""The editing forms, shared by staff and (from Phase B) members.

Everyone uses the same form for a given kind of item. What differs by role
is decided in :mod:`mnvibe.core.permissions` and by ``STAFF_FIELDS`` here:
fields only staff see.
"""

from datetime import timedelta

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.forms import (
    BaseGenericInlineFormSet,
    generic_inlineformset_factory,
)
from django.db import models
from django.forms import inlineformset_factory
from tinymce.widgets import TinyMCE

from mnvibe.articles.models import Article
from mnvibe.core import embeds
from mnvibe.core.html import clean_html
from mnvibe.core.models import Genre, Link, Status
from mnvibe.directory.models import Artist, Label, Promoter, Venue
from mnvibe.events.models import Event, LineupSlot, Presenter
from mnvibe.releases.models import Release, ReleaseCredit

from .fields import NameChoiceField, NameWidget, choice_label, find_by_name

#: Fields only staff see and change.
STAFF_FIELDS = ("status", "slug", "featured", "byline")
#: Image field -> its description field (alt text).
IMAGE_ALT = {"image": "image_alt", "flyer": "flyer_alt", "cover": "cover_alt"}


def formfield(db_field, **kwargs):
    """Web addresses typed without http(s):// get https://."""
    if isinstance(db_field, models.URLField):
        kwargs["assume_scheme"] = "https"
    return db_field.formfield(**kwargs)


class DateTimeInput(forms.DateTimeInput):
    input_type = "datetime-local"

    def __init__(self, **kwargs):
        super().__init__(format="%Y-%m-%dT%H:%M", **kwargs)


class ContentForm(forms.ModelForm):
    """Common behaviour: staff-only fields, rich text, picture descriptions."""

    #: [(legend, [field names])]. Fields not listed are not shown.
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
                self.fields[image].widget.attrs["accept"] = "image/*"
                self.fields[alt].label = "Picture description"
                self.fields[alt].help_text = "What the picture shows, for people who can't see it."

    def visible_fieldsets(self):
        """(legend, [bound fields]) for the template, skipping removed fields."""
        for legend, names in self.fieldsets:
            fields = [self[name] for name in names if name in self.fields]
            if fields:
                yield legend, fields

    def clean_body(self):
        return clean_html(self.cleaned_data.get("body", ""))

    def clean(self):
        cleaned = super().clean()
        for image, alt in IMAGE_ALT.items():
            # A newly uploaded picture needs a description.
            if image in self.changed_data and cleaned.get(image) and not cleaned.get(alt):
                self.add_error(alt, "Describe the new picture.")
        return cleaned


# --- Directory -----------------------------------------------------------
DIRECTORY_FIELDS = ["title", "sort_name", "image", "image_alt", "body"]
STATUS_FIELDS = ("Publishing", ["status", "slug"])


class ArtistForm(ContentForm):
    class Meta:
        model = Artist
        fields = ["title", "is_person", "sort_name", "image", "image_alt", "body", "status", "slug"]

    fieldsets = [("Artist", ["title", "is_person", "sort_name", "image", "image_alt", "body"]), STATUS_FIELDS]


class LabelForm(ContentForm):
    class Meta:
        model = Label
        fields = [*DIRECTORY_FIELDS, "status", "slug"]

    fieldsets = [("Label", DIRECTORY_FIELDS), STATUS_FIELDS]


class PromoterForm(ContentForm):
    class Meta:
        model = Promoter
        fields = [*DIRECTORY_FIELDS, "status", "slug"]

    fieldsets = [("Promoter", DIRECTORY_FIELDS), STATUS_FIELDS]


class VenueForm(ContentForm):
    class Meta:
        model = Venue
        fields = [*DIRECTORY_FIELDS, "street", "city", "state", "postal_code", "status", "slug"]
        labels = {"postal_code": "ZIP code"}

    fieldsets = [
        ("Venue", DIRECTORY_FIELDS),
        ("Address", ["street", "city", "state", "postal_code"]),
        STATUS_FIELDS,
    ]


class OrderedRowForm(forms.ModelForm):
    """A row in a list (lineup, credits, links). A blank order goes last."""

    LAST = 10_000

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["order"].required = False
        self.fields["order"].widget.attrs.update({"min": 1, "style": "width: 5em"})

    def clean_order(self):
        order = self.cleaned_data.get("order")
        return self.LAST if order is None else order


# --- Shows ---------------------------------------------------------------
class EventForm(ContentForm):
    duration_hours = forms.DecimalField(
        label="Or length in hours", required=False, min_value=0, max_value=168, decimal_places=2,
        help_text="Instead of an end time, e.g. 5 or 4.5.",
    )

    class Meta:
        formfield_callback = formfield
        model = Event
        fields = [
            "title", "starts_at", "ends_at", "cancelled", "venue", "genres",
            "price", "price_note", "age_limit", "tickets_url",
            "flyer", "flyer_alt", "body", "status", "slug",
        ]
        labels = {
            "starts_at": "Starts", "ends_at": "Ends", "cancelled": "This show is cancelled",
            "price_note": "Price details", "tickets_url": "Tickets link",
        }
        widgets = {
            "starts_at": DateTimeInput(), "ends_at": DateTimeInput(),
            "genres": forms.CheckboxSelectMultiple,
        }

    fieldsets = [
        ("Show", ["title", "cancelled"]),
        ("When", ["starts_at", "ends_at", "duration_hours"]),
        ("Where", ["venue"]),
        ("Details", ["price", "price_note", "age_limit", "tickets_url", "flyer", "flyer_alt", "body"]),
        ("Genres", ["genres"]),
        STATUS_FIELDS,
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["starts_at"].required = True
        self.fields["venue"].queryset = Venue.objects.order_by("sort_name")
        self.fields["price"].help_text = "0 shows as Free. Leave blank if unknown."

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

    class Meta:
        model = LineupSlot
        fields = ["order", "artist", "set_time", "note"]
        labels = {"order": "Order"}
        widgets = {"set_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M")}


class PresenterForm(OrderedRowForm):
    """One presenter: a promoter, an artist or a label, chosen by name."""

    KINDS = {"promoter": Promoter, "artist": Artist, "label": Label}
    kind = forms.ChoiceField(
        label="Type", initial="promoter", choices=[(k, m._meta.verbose_name.title()) for k, m in KINDS.items()],
    )
    name = forms.CharField(label="Name", required=False, widget=NameWidget(Promoter, attrs={"list": "presenter-names"}))

    class Meta:
        model = Presenter
        fields = ["order"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        entity = self.instance.entity if self.instance.pk else None
        if entity is not None:
            self.initial["kind"] = type(entity)._meta.model_name
            self.initial["name"] = choice_label(entity)

    def clean(self):
        cleaned = super().clean()
        name = (cleaned.get("name") or "").strip()
        if not name:
            self.add_error("name", "Enter a name, or tick Remove.")
            return cleaned
        model = self.KINDS[cleaned.get("kind", "promoter")]
        try:
            entity = find_by_name(model, name)
        except forms.ValidationError as e:
            self.add_error("name", e)
            return cleaned
        for kind in self.KINDS:
            setattr(self.instance, kind, entity if self.KINDS[kind] is model else None)
        return cleaned


class OrderedRows:
    """Formset mixin: rows saved in the order given (blank orders last),
    renumbered 1, 2, 3...; the delete box reads "Remove"."""

    def add_fields(self, form, index):
        super().add_fields(form, index)
        if "DELETE" in form.fields:
            form.fields["DELETE"].label = "Remove"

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
    Event, LineupSlot, form=LineupForm, formset=OrderedInlineFormSet, extra=3, can_delete=True,
)
PresenterFormSet = inlineformset_factory(
    Event, Presenter, form=PresenterForm, formset=OrderedInlineFormSet, extra=2, can_delete=True,
)


# --- Recordings ----------------------------------------------------------
class ReleaseForm(ContentForm):
    class Meta:
        model = Release
        fields = [
            "kind", "title", "label", "released_on", "embed_url", "audio_file",
            "cover", "cover_alt", "genres", "body", "status", "slug",
        ]
        labels = {"kind": "Type", "released_on": "Release date", "embed_url": "Player link"}
        widgets = {
            "kind": forms.RadioSelect,
            "released_on": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "embed_url": forms.Textarea(attrs={"rows": 3}),
            "genres": forms.CheckboxSelectMultiple,
        }

    fieldsets = [
        ("Recording", ["kind", "title", "label", "released_on"]),
        ("Player", ["embed_url", "audio_file"]),
        ("Details", ["cover", "cover_alt", "body"]),
        ("Genres", ["genres"]),
        STATUS_FIELDS,
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["kind"].help_text = "Performance: a DJ mix or live set. Release: a record, EP or track."
        self.fields["label"].queryset = Label.objects.order_by("sort_name")
        self.fields["embed_url"].help_text = (
            "Paste the link to the track, mix or video (SoundCloud, Bandcamp, Mixcloud, YouTube…), "
            "or the site's embed code."
        )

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

    class Meta:
        model = ReleaseCredit
        fields = ["order", "artist"]


CreditFormSet = inlineformset_factory(
    Release, ReleaseCredit, form=CreditForm, formset=OrderedInlineFormSet, extra=2, can_delete=True,
)


# --- Articles and genres -------------------------------------------------
class ArticleForm(ContentForm):
    class Meta:
        model = Article
        fields = ["title", "byline", "summary", "image", "image_alt", "body", "featured", "status", "slug"]
        widgets = {"summary": forms.Textarea(attrs={"rows": 3})}

    fieldsets = [
        ("Article", ["title", "byline", "summary", "image", "image_alt", "body"]),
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

    visible_fieldsets = ContentForm.visible_fieldsets


# --- Links (any item) ----------------------------------------------------
class LinkForm(OrderedRowForm):
    class Meta:
        formfield_callback = formfield
        model = Link
        fields = ["order", "url", "title"]
        labels = {"url": "Web address", "title": "Link text (optional)"}


class OrderedGenericFormSet(OrderedRows, BaseGenericInlineFormSet):
    pass


LinkFormSet = generic_inlineformset_factory(
    Link, form=LinkForm, formset=OrderedGenericFormSet, extra=2, can_delete=True,
)
