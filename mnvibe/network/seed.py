"""The Network links that ship with the code: mnvibe/network/seed/.

``links.json`` lists them (name, web address, description, picture
description, address slug and picture file), and ``images/`` holds the
pictures. ``manage.py export_network_links`` writes the package from this
database (run it on dev after changing links there); ``manage.py
load_network_links`` adds any packaged link this database doesn't have yet,
matched by slug. deploy.sh and import-legacy.sh run the loader, so every
environment gets them. Links already here are never changed or removed:
edits made on a server stay.
"""

import json
import posixpath
import shutil
from pathlib import Path

from django.core.files import File

from .models import NetworkLink

FOLDER = Path(__file__).resolve().parent / "seed"
FIELDS = ["title", "url", "description", "image_alt"]


def export(folder: Path = FOLDER) -> int:
    """Write every link here to ``folder``, replacing what was there. Returns how many."""
    images = folder / "images"
    if images.exists():
        shutil.rmtree(images)
    images.mkdir(parents=True)
    entries = []
    for link in NetworkLink.objects.all():
        entry = {"slug": link.slug, **{field: getattr(link, field) for field in FIELDS}}
        if link.image:
            name = link.slug + posixpath.splitext(link.image.name)[1].lower()
            with link.image.open("rb") as source, open(images / name, "wb") as target:
                shutil.copyfileobj(source, target)
            entry["image"] = name
        entries.append(entry)
    (folder / "links.json").write_text(json.dumps(entries, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return len(entries)


def load(folder: Path = FOLDER) -> list[str]:
    """Add the packaged links this database doesn't have. Returns the names added."""
    package = folder / "links.json"
    if not package.exists():
        return []
    added = []
    for entry in json.loads(package.read_text(encoding="utf-8")):
        if NetworkLink.objects.filter(slug=entry["slug"]).exists():
            continue
        link = NetworkLink(slug=entry["slug"], **{field: entry.get(field, "") for field in FIELDS})
        if entry.get("image"):
            with open(folder / "images" / entry["image"], "rb") as picture:
                link.image.save(entry["image"], File(picture), save=False)
        link.save()
        added.append(link.title)
    return added
