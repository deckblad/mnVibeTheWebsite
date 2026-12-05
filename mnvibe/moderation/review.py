"""What held changes would change: field by field, before → after, for
the review page."""

import posixpath
from datetime import date, datetime
from decimal import Decimal

from django.db.models import Manager, Model, QuerySet
from django.db.models.fields.files import FieldFile
from django.utils import timezone
from django.utils.html import strip_tags
from django.utils.text import Truncator

from mnvibe.core import formatting

from . import held

#: Form fields that aren't the item's content.
SKIP = {"apply_to"}
ROW_SKIP = {"id", "DELETE", "ORDER", "order"}
NOTHING = "—"


def show(value, field=None) -> str:
    """A field value as plain text."""
    if isinstance(value, Manager):
        value = value.all()
    if value is False and field is not None and "File" in type(field).__name__:
        return "(removed)"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, Decimal):  # 15.00 and 15 read the same
        text = format(value, "f")
        return text.rstrip("0").rstrip(".") if "." in text else text
    if value in (None, "") or (isinstance(value, (list, tuple, QuerySet)) and not len(value)):
        return NOTHING
    if isinstance(value, (list, tuple, QuerySet)):
        return ", ".join(show(v) for v in value)
    if isinstance(value, FieldFile) or hasattr(value, "read"):
        return posixpath.basename(getattr(value, "name", "") or "") or NOTHING
    if isinstance(value, datetime):
        return f"{formatting.short_date(value)}, {timezone.localtime(value):%-I:%M %p}"
    if isinstance(value, date):
        return f"{value:%b %-d %Y}"
    if isinstance(value, Model):
        return str(value)
    choices = dict(getattr(field, "choices", None) or [])
    if choices and value in choices:
        return str(choices[value])
    text = strip_tags(str(value)).strip() if "<" in str(value) else str(value)
    return Truncator(text).chars(400)


def _model_fields(obj):
    return {f.name for f in obj._meta.get_fields()}


def _before(item, form, name):
    if name in _model_fields(item):
        return getattr(item, name)
    return form.initial.get(name)


def _row_text(formset, row, values) -> str:
    skip = ROW_SKIP | {getattr(getattr(formset, "fk", None), "name", None)}
    parts = [show(values(name), field) for name, field in row.fields.items() if name not in skip]
    return " · ".join(p for p in parts if p != NOTHING) or NOTHING


def _existing(original):
    """[(pk, order, text)] for the rows the live item has now."""
    rows = []
    for row in original.forms:
        if row.instance.pk is None:
            continue
        fields = _model_fields(row.instance)
        text = _row_text(original, row, lambda n, r=row, f=fields: getattr(r.instance, n) if n in f else r.initial.get(n))
        rows.append((row.instance.pk, getattr(row.instance, "order", 0) or 0, text))
    return rows


def _rows_before(original):
    return [text for _, _, text in _existing(original)]


def _rows_after(formset, original):
    """The rows the item would have: the ones sent with the form (minus
    those marked for removal), plus existing ones the form didn't include."""
    kept, sent = [], set()
    for row in formset.forms:
        if row.instance.pk is not None:
            sent.add(row.instance.pk)
        data = getattr(row, "cleaned_data", None) or {}
        if not data or data.get("DELETE") or (row.instance.pk is None and not row.has_changed()):
            continue
        kept.append((data.get("order") or 0, _row_text(formset, row, data.get)))
    kept += [(order, text) for pk, order, text in _existing(original) if pk not in sent]
    return [text for _, text in sorted(kept, key=lambda pair: pair[0])]


def differences(change) -> dict:
    """{"fields": [{"label", "before", "after"}], "notes": [...], "errors": [...],
    "conflict": datetime or None} for a held change."""
    item = change.item
    fresh = type(item).objects.get(pk=item.pk)
    form, rows, errors = held.replay(change, commit=False)
    fields = []
    for name in form.changed_data:
        if name in SKIP or name.endswith("_pending") or name not in form.fields:
            continue
        field = form.fields[name]
        after = getattr(form, "cleaned_data", {}).get(name, form.data.get(name))
        before, after = show(_before(fresh, form, name), field), show(after, field)
        if before != after:
            fields.append({"label": field.label or name.replace("_", " ").capitalize(), "before": before, "after": after})
    unbound = [(r, r.formset(instance=fresh, prefix=r.prefix)) for r, _ in rows]
    for (r, formset), (_, original) in zip(rows, unbound):
        if not formset.has_changed():
            continue
        before, after = _rows_before(original), _rows_after(formset, original)
        if before != after:
            fields.append({"label": r.legend, "before": "\n".join(before) or NOTHING, "after": "\n".join(after) or NOTHING})
    notes = []
    if getattr(form, "cleaned_data", {}).get("apply_to") == "later":
        notes.append("These changes are for this date and all later dates of the repeating show.")
    conflict = fresh.updated_at if change.base_updated_at and fresh.updated_at > change.base_updated_at else None
    return {"fields": fields, "notes": notes, "errors": errors, "conflict": conflict}
