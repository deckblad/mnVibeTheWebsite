"""Choosing an artist, promoter or label by typing its name.

There are well over a thousand artists, and a show can have dozens of acts,
so a dropdown per row would make pages huge. Instead each row has a text
box linked to one shared ``<datalist>`` of names: browsers suggest matches
as you type, and the server looks the name up when the form is saved.

Names are matched without regard to case. When two items share a name, the
list offers each as "Name (web-address)", and that form is required.
"""

import re

from django import forms
from django.db.models import Count

_WITH_SLUG = re.compile(r"(?P<title>.*\S)\s+\((?P<slug>[\w-]+)\)")


def duplicate_titles(model) -> set[str]:
    rows = model.objects.values("title").annotate(n=Count("pk")).filter(n__gt=1)
    return {row["title"].lower() for row in rows}


def choice_label(item, duplicates: set[str] | None = None) -> str:
    """What the user types or picks for ``item``."""
    if duplicates is None:
        duplicates = duplicate_titles(type(item))
    if item.title.lower() in duplicates:
        return f"{item.title} ({item.slug})"
    return item.title


def datalist_options(model) -> list[str]:
    """Every pickable name for ``model``, for its ``<datalist>``."""
    duplicates = duplicate_titles(model)
    items = model.objects.order_by("title").only("title", "slug")
    return [choice_label(item, duplicates) for item in items]


def datalist_id(model) -> str:
    return f"{model._meta.model_name}-names"


def find_by_name(model, text: str):
    """The item called ``text``. Raises ValidationError if none or ambiguous."""
    noun = model._meta.verbose_name
    match = _WITH_SLUG.fullmatch(text)
    if match:
        item = model.objects.filter(slug=match["slug"]).first()
        if item is not None:
            return item
    found = list(model.objects.filter(title__iexact=text)[:2])
    if len(found) == 1:
        return found[0]
    if found:
        raise forms.ValidationError(
            f'More than one {noun} is called "{text}". Pick the right one from the suggestions; '
            "each shows its web address in brackets."
        )
    raise forms.ValidationError(f'No {noun} called "{text}". Check the spelling, or add the {noun} first.')


class NameWidget(forms.TextInput):
    def __init__(self, model, attrs=None):
        attrs = {"list": datalist_id(model), "autocomplete": "off", **(attrs or {})}
        super().__init__(attrs)


class NameChoiceField(forms.Field):
    """A text box that resolves to an item of ``model`` by its name."""

    def __init__(self, model, **kwargs):
        self.model = model
        kwargs.setdefault("widget", NameWidget(model))
        super().__init__(**kwargs)

    def prepare_value(self, value):
        if isinstance(value, int):
            value = self.model.objects.filter(pk=value).first()
        if isinstance(value, self.model):
            return choice_label(value)
        return value

    def to_python(self, value):
        text = (value or "").strip()
        if not text:
            return None
        return find_by_name(self.model, text)

    def has_changed(self, initial, data):
        return (self.prepare_value(initial) or "") != (data or "").strip()
