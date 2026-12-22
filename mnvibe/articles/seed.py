"""Stuff articles that ship with the code: mnvibe/articles/seed/, for articles written on the new site that a fresh
import from the old Drupal site would otherwise lose (the launch welcome article).

``articles.json`` lists them (slug, title, summary, text, picture and its description, featured, published time, and
the username of the byline and owner), and ``images/`` holds the pictures. ``manage.py export_articles SLUG...``
writes the package from this database (run it on dev after changing one there; with no slugs it writes the ones
already packaged again); ``manage.py load_articles`` adds any packaged article this database doesn't have yet,
matched by slug. deploy.sh and import-legacy.sh run the loader, so every environment gets them. Articles already
here are never changed or removed: edits made on a server stay. The one exception: a byline or owner still empty is
filled in once that member is here (after a fresh database, the loader may run before the import brings members in). A packaged featured article takes over from the one
featured before when it's added.
"""

import json
import posixpath
import shutil
from datetime import datetime
from pathlib import Path

from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.core.files import File
from django.db import transaction

from mnvibe.accounts.models import Membership

from .models import Article

FOLDER = Path(__file__).resolve().parent / "seed"
FIELDS = ["title", "summary", "body", "image_alt", "featured", "status"]


def packaged_slugs(folder: Path = FOLDER) -> list[str]:
    package = folder / "articles.json"
    return [entry["slug"] for entry in json.loads(package.read_text(encoding="utf-8"))] if package.exists() else []


def export(slugs: list[str], folder: Path = FOLDER) -> int:
    """Write the articles with these slugs to ``folder``, replacing what was there. Returns how many."""
    articles = [Article.objects.get(slug=slug) for slug in slugs]  # a slug that isn't here stops the export
    images = folder / "images"
    if images.exists():
        shutil.rmtree(images)
    images.mkdir(parents=True)
    entries = []
    for article in articles:
        owner = Membership.objects.filter(content_type=ContentType.objects.get_for_model(Article),
                                          object_id=article.pk).select_related("user").first()
        entry = {"slug": article.slug, **{field: getattr(article, field) for field in FIELDS},
                 "published_at": article.published_at.isoformat() if article.published_at else None,
                 "byline": article.byline.username if article.byline else "",
                 "owner": owner.user.username if owner else ""}
        if article.image:
            name = article.slug + posixpath.splitext(article.image.name)[1].lower()
            with article.image.open("rb") as source, open(images / name, "wb") as target:
                shutil.copyfileobj(source, target)
            entry["image"] = name
        entries.append(entry)
    (folder / "articles.json").write_text(json.dumps(entries, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return len(entries)


def load(folder: Path = FOLDER) -> list[str]:
    """Add the packaged articles this database doesn't have. Returns the titles added. A byline or owner whose
    username isn't here is left empty."""
    package = folder / "articles.json"
    if not package.exists():
        return []
    users = get_user_model().objects
    article_type = ContentType.objects.get_for_model(Article)
    added = []
    for entry in json.loads(package.read_text(encoding="utf-8")):
        existing = Article.objects.filter(slug=entry["slug"]).first()
        if existing:
            byline = users.filter(username=entry.get("byline") or None).first()
            if existing.byline_id is None and byline:
                Article.objects.filter(pk=existing.pk).update(byline=byline)
            owner = users.filter(username=entry.get("owner") or None).first()
            if owner and not Membership.objects.filter(content_type=article_type, object_id=existing.pk).exists():
                Membership.objects.create(user=owner, item=existing)
            continue
        with transaction.atomic():
            article = Article(slug=entry["slug"], **{field: entry[field] for field in FIELDS if field in entry})
            article.published_at = datetime.fromisoformat(entry["published_at"]) if entry.get("published_at") else None
            article.byline = users.filter(username=entry.get("byline") or None).first()
            if entry.get("image"):
                with open(folder / "images" / entry["image"], "rb") as picture:
                    article.image.save(entry["image"], File(picture), save=False)
            article.save()
            owner = users.filter(username=entry.get("owner") or None).first()
            if owner:
                Membership.objects.create(user=owner, item=article)
        added.append(article.title)
    return added
