"""Smaller copies of uploaded images, made in the background.

Each image gets a resized WebP copy per size, stored beside the originals:
``thumbs/<width>/<original path>.webp``, e.g.
``thumbs/300/2026-12/flyer.png.webp``. Pages use a copy once it exists and
the original until then, so nothing breaks while the worker catches up.

Copies are made by the ``make_thumbnails`` task (queued whenever an item
with an image is saved) or in bulk with ``manage.py make_thumbnails``.
"""

from io import BytesIO

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from PIL import Image, ImageOps, UnidentifiedImageError

#: Name -> width in pixels (twice the CSS size, for sharp high-density screens).
SIZES = {
    "icon": 96,     # artist pictures beside names in a lineup (48px)
    "small": 300,   # pictures in lists (150px)
    "large": 1200,  # the main picture on a detail page
}
QUALITY = 80

#: Every model field that holds an image, as (app_label.Model, field name).
IMAGE_FIELDS = [
    ("directory.Artist", "image"),
    ("directory.Venue", "image"),
    ("directory.Promoter", "image"),
    ("directory.Label", "image"),
    ("events.Event", "flyer"),
    ("releases.Release", "cover"),
    ("articles.Article", "image"),
]


def thumb_name(name: str, size: str) -> str:
    return f"thumbs/{SIZES[size]}/{name}.webp"


def url(fieldfile, size: str) -> str:
    """URL of the ``size`` copy of an image field, or of the original."""
    if not fieldfile:
        return ""
    name = thumb_name(fieldfile.name, size)
    if default_storage.exists(name):
        return default_storage.url(name)
    return fieldfile.url


def make(name: str) -> list[str]:
    """Create any missing copies of the image ``name``. Returns those made.

    Missing or unreadable originals are skipped (e.g. on a dev machine
    without the media files).
    """
    wanted = {size: thumb_name(name, size) for size in SIZES}
    wanted = {size: n for size, n in wanted.items() if not default_storage.exists(n)}
    if not wanted or not default_storage.exists(name):
        return []
    try:
        with default_storage.open(name, "rb") as f:
            original = Image.open(f)
            original.load()
    except (UnidentifiedImageError, OSError):
        return []
    original = ImageOps.exif_transpose(original)  # honour phone-camera rotation
    if original.mode not in ("RGB", "RGBA"):
        original = original.convert("RGBA" if "transparency" in original.info or original.mode in ("LA", "P", "PA") else "RGB")

    made = []
    for size, target in wanted.items():
        copy = original.copy()
        copy.thumbnail((SIZES[size], SIZES[size] * 4))  # width-bound; never enlarges
        buffer = BytesIO()
        copy.save(buffer, "WEBP", quality=QUALITY, method=4)
        default_storage.save(target, ContentFile(buffer.getvalue()))
        made.append(target)
    return made


def all_image_names():
    """Every image path referenced by published or unpublished content."""
    from django.apps import apps

    for label, field in IMAGE_FIELDS:
        model = apps.get_model(label)
        yield from model._default_manager.exclude(**{field: ""}).values_list(field, flat=True).distinct()
