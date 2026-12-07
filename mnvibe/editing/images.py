"""The picture editor's server side: crops and quarter turns, kept apart from the file as uploaded.

The editor (``editing/image_editor.js``) sends nothing but the edit, as JSON in a hidden ``<field>_edit``
box: ``{"turns": 0-3, "x", "y", "width", "height", "source_width", "source_height"}``. The numbers are
pixels of the uploaded picture once upright (a phone photo's own rotation applied), then turned
``turns`` quarter turns clockwise; ``source_width`` and ``source_height`` are the upright picture's size
as the browser saw it, so the crop still lands right if the server reads a different size.

When the form saves, :func:`finish` makes the edited copy from the file as uploaded, next to it with
"-edited" added to its name, and puts that copy in the item's picture field, so every page (and the
thumbnails) uses it. The file as uploaded is never changed; :class:`~mnvibe.editing.models.ImageEdit`
remembers it and the edit, so a saved picture can be edited again from the file as uploaded. A new
upload without an edit, or removing the picture, forgets the edit.
"""

import json
import logging
import posixpath
from io import BytesIO

from django.contrib.contenttypes.models import ContentType
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from PIL import Image, ImageOps, UnidentifiedImageError

from .models import ImageEdit

log = logging.getLogger(__name__)

#: Added to the edited copy's name: 2026-12/flyer.jpg -> 2026-12/flyer-edited.jpg.
SUFFIX = "-edited"
#: Formats the copy is saved in, by the uploaded file's format (anything else is saved as PNG).
FORMATS = {"JPEG": ("JPEG", {"quality": 90, "optimize": True}), "PNG": ("PNG", {"optimize": True}),
           "WEBP": ("WEBP", {"quality": 90})}
EXTENSIONS = {"JPEG": None, "PNG": ".png", "WEBP": None}


def parse(value) -> dict | None:
    """The edit sent by the editor, checked, or None (nothing to do, or nonsense)."""
    try:
        data = json.loads(value or "")
        edit = {key: int(data[key]) for key in ("turns", "x", "y", "width", "height", "source_width", "source_height")}
    except (ValueError, TypeError, KeyError):
        return None
    if not 0 <= edit["turns"] <= 3 or min(edit.values()) < 0 or edit["width"] < 1 or edit["height"] < 1:
        return None
    if edit["source_width"] < 1 or edit["source_height"] < 1:
        return None
    return edit


def saved_edit(item, field) -> ImageEdit | None:
    if item is None or item.pk is None:
        return None
    return ImageEdit.objects.filter(content_type=ContentType.objects.get_for_model(item), object_id=item.pk,
                                    field=field).first()


def as_json(record: ImageEdit, source_size) -> str:
    """A saved edit, as the editor reads it (in the upright picture's pixels)."""
    return json.dumps({"turns": record.turns, "x": record.x, "y": record.y, "width": record.width,
                       "height": record.height, "source_width": source_size[0], "source_height": source_size[1]})


def upright_size(name: str):
    """(width, height) of a stored picture once upright, or None if it can't be read."""
    try:
        with default_storage.open(name, "rb") as f:
            image = Image.open(f)
            size = image.size
            orientation = image.getexif().get(0x0112, 1)
    except (UnidentifiedImageError, OSError):
        return None
    return (size[1], size[0]) if orientation in (5, 6, 7, 8) else size


def editable(name: str) -> bool:
    """Animated pictures aren't offered for editing: a crop would keep only the first frame."""
    try:
        with default_storage.open(name, "rb") as f:
            return not getattr(Image.open(f), "is_animated", False)
    except (UnidentifiedImageError, OSError):
        return False


def finish(item, field: str, edit: dict | None, *, new_file: bool, cleared: bool) -> None:
    """After the item is saved: make (or forget) the edited copy of its picture in ``field``.

    ``new_file``: a picture was uploaded with this save (it's what's in the field now). ``cleared``: the
    picture was removed."""
    record = saved_edit(item, field)
    current = getattr(item, field)
    if cleared or not current:
        if record:
            record.delete()
        return
    if new_file:
        original = current.name
    elif record is not None:
        original = record.original
    else:
        original = current.name
    if edit is None:
        if new_file and record:
            record.delete()  # a new picture, not edited
        return

    made = _edited_copy(original, edit)
    if made is None:
        return
    name, box = made
    if name == original:  # nothing cropped or turned: the picture as uploaded
        if record:
            record.delete()
    else:
        ImageEdit.objects.update_or_create(
            content_type=ContentType.objects.get_for_model(item), object_id=item.pk, field=field,
            defaults={"original": original, "turns": edit["turns"], **box})
    if current.name != name:
        setattr(item, field, name)
        # A second save, so the thumbnail job sees the edited copy.
        item.save(update_fields=[field])


def _edited_copy(original: str, edit: dict):
    """Save the edited copy of ``original``. Returns (its name, the crop box used), the original's name
    if the edit changes nothing, or None if the picture can't be read."""
    try:
        with default_storage.open(original, "rb") as f:
            image = Image.open(f)
            animated = getattr(image, "is_animated", False)
            image.load()
    except (UnidentifiedImageError, OSError):
        log.warning("Couldn't open %s to edit it", original)
        return None
    if animated:
        return None
    kind = image.format
    icc = image.info.get("icc_profile")
    image = ImageOps.exif_transpose(image)
    # The browser may have read a different size (say, a scaled preview): scale the crop to this one.
    sx, sy = image.width / edit["source_width"], image.height / edit["source_height"]
    if edit["turns"] % 2:
        sx, sy = sy, sx
    if edit["turns"]:
        image = image.transpose({1: Image.Transpose.ROTATE_270, 2: Image.Transpose.ROTATE_180,
                                 3: Image.Transpose.ROTATE_90}[edit["turns"]])
    left = min(max(round(edit["x"] * sx), 0), image.width - 1)
    top = min(max(round(edit["y"] * sy), 0), image.height - 1)
    right = min(max(round((edit["x"] + edit["width"]) * sx), left + 1), image.width)
    bottom = min(max(round((edit["y"] + edit["height"]) * sy), top + 1), image.height)
    box = {"x": round(left / sx), "y": round(top / sy), "width": round((right - left) / sx),
           "height": round((bottom - top) / sy)}
    if not edit["turns"] and (left, top, right, bottom) == (0, 0, image.width, image.height):
        return original, box
    image = image.crop((left, top, right, bottom))

    save_as, options = FORMATS.get(kind, ("PNG", {"optimize": True}))
    if save_as == "JPEG" and image.mode not in ("RGB", "L"):
        image = image.convert("RGB")
    if icc:
        options = {**options, "icc_profile": icc}
    stem, ext = posixpath.splitext(original)
    ext = EXTENSIONS.get(kind) or ext if kind in EXTENSIONS else ".png"
    buffer = BytesIO()
    image.save(buffer, save_as, **options)
    name = default_storage.save(f"{stem}{SUFFIX}{ext}", ContentFile(buffer.getvalue()))
    return name, box
