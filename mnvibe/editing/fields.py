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
        """Changed only if the text now names a different item (typing
        "black hart" for Black Hart is no change)."""
        before, text = self.prepare_value(initial) or "", (data or "").strip()
        if before.casefold() == text.casefold():
            return False
        try:
            item = self.to_python(text)
        except forms.ValidationError:
            return True
        initial_pk = initial.pk if isinstance(initial, self.model) else initial
        return getattr(item, "pk", None) != initial_pk


# --- Several types in one box (show presenters) ---------------------------
def typed_label(item, duplicates: set[str]) -> str:
    """ "Name (Promoter)", or "Name (Promoter, web-address)" when names clash."""
    kind = item._meta.verbose_name.title()
    if item.title.lower() in duplicates:
        return f"{item.title} ({kind}, {item.slug})"
    return f"{item.title} ({kind})"


def typed_options(models) -> list[str]:
    options = []
    for model in models:
        duplicates = duplicate_titles(model)
        options += [typed_label(i, duplicates) for i in model.objects.only("title", "slug")]
    return sorted(options, key=str.lower)


def find_typed(models, text: str):
    """The promoter, artist or label ``text`` names, with or without its
    "(Type)" suffix. Raises ValidationError if none or ambiguous."""
    kinds = {m._meta.verbose_name.lower(): m for m in models}
    match = re.fullmatch(r"(?P<title>.*\S)\s+\((?P<kind>[\w ]+?)(?:,\s*(?P<slug>[\w-]+))?\)", text)
    if match and match["kind"].lower() in kinds:
        model = kinds[match["kind"].lower()]
        if match["slug"]:
            item = model.objects.filter(slug=match["slug"]).first()
            if item is not None:
                return item
        return find_by_name(model, match["title"])
    found = [i for m in models for i in m.objects.filter(title__iexact=text)[:2]]
    if len(found) == 1:
        return found[0]
    names = " or ".join(m._meta.verbose_name for m in models)
    if found:
        raise forms.ValidationError(f'More than one {names} is called "{text}". Pick the right one from the suggestions.')
    raise forms.ValidationError(f'No {names} called "{text}". Check the spelling, or add it first.')


# --- Comma-separated names (genres) ---------------------------------------
class NameListField(forms.Field):
    """A text box of comma-separated names, e.g. "Techno, House"; resolves
    to a list of items of ``model`` matched by ``name_field``."""

    def __init__(self, model, name_field="name", **kwargs):
        self.model, self.name_field = model, name_field
        list_id = datalist_id(model)
        kwargs.setdefault("widget", forms.TextInput(attrs={"list": list_id, "autocomplete": "off", "data-tokens": ""}))
        kwargs.setdefault("help_text", "Separate with commas. Start typing to see suggestions.")
        super().__init__(**kwargs)

    def options(self) -> list[str]:
        return list(self.model.objects.order_by(self.name_field).values_list(self.name_field, flat=True))

    def prepare_value(self, value):
        if isinstance(value, str) or value is None:
            return value or ""
        items = [self.model.objects.filter(pk=v).first() if isinstance(v, int) else v for v in value]
        return ", ".join(getattr(i, self.name_field) for i in items if i is not None)

    def to_python(self, value):
        names = [n.strip() for n in (value or "").split(",") if n.strip()]
        found, unknown = [], []
        for name in dict.fromkeys(names, None):
            item = self.model.objects.filter(**{f"{self.name_field}__iexact": name}).first()
            if item is None:
                unknown.append(name)
            elif item not in found:
                found.append(item)
        if unknown:
            noun = self.model._meta.verbose_name
            raise forms.ValidationError(
                f"Unknown {noun}: {', '.join(unknown)}. Pick from the suggestions, or add the {noun} first."
            )
        return found

    def has_changed(self, initial, data):
        def norm(s):
            return sorted(n.strip().lower() for n in (s or "").split(",") if n.strip())
        return norm(self.prepare_value(initial)) != norm(data)


# --- Members (an item's owner) ---------------------------------------------
MEMBER_LIST = "member-names"
_WITH_USERNAME = re.compile(r"(?P<name>.*\S)\s+\((?P<username>[^()\s]+)\)")


def member_label(user) -> str:
    """ "Display Name (username)", or just the username."""
    return f"{user.display_name} ({user.username})" if user.display_name else user.username


def member_options(users) -> list[str]:
    return sorted((member_label(u) for u in users.only("username", "display_name")), key=str.lower)


class MemberChoiceField(forms.Field):
    """A text box that resolves to a member of ``users`` by username, display name or
    "Display Name (username)". Empty is None."""

    def __init__(self, users, **kwargs):
        self.users = users
        kwargs.setdefault("widget", forms.TextInput(attrs={"list": MEMBER_LIST, "autocomplete": "off"}))
        super().__init__(**kwargs)

    def prepare_value(self, value):
        if value is None or isinstance(value, str):
            return value or ""
        return member_label(value)

    def to_python(self, value):
        text = (value or "").strip()
        if not text:
            return None
        match = _WITH_USERNAME.fullmatch(text)
        found = self.users.filter(username__iexact=match["username"]).first() if match else None
        found = found or self.users.filter(username__iexact=text).first()
        if found is not None:
            return found
        named = list(self.users.filter(display_name__iexact=text)[:2])
        if len(named) == 1:
            return named[0]
        if named:
            raise forms.ValidationError(f'More than one member is called "{text}". Pick the right one from the '
                                        "suggestions; each shows its username in brackets.")
        raise forms.ValidationError(f'No member called "{text}" can own this.')

    def has_changed(self, initial, data):
        try:
            return self.to_python(data) != initial
        except forms.ValidationError:
            return True
