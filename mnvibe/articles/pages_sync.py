"""Help and Submission Guidelines ship with the code: dev's articles are the source of truth.

``mnvibe/articles/site_pages/<page>.json`` holds each one's title, summary and text. ``manage.py site_pages --save``
writes them from this database (dev, before each commit); ``manage.py site_pages`` (deploy.sh runs it after the
migrations) makes this database's two articles match the files, so staging and production always show the
project's current text; edits made there are replaced on the next deploy. ``--check`` says whether this database
differs from the files (``scripts/mnv stage`` stops when dev's do, so they're saved and committed first).

Pictures aren't carried: an uploaded file lives only on the server it was uploaded to, so ``--save`` warns about
any ``/files/`` link in the text.
"""

import json
from pathlib import Path

from .models import Article

FOLDER = Path(__file__).resolve().parent / "site_pages"
FIELDS = ["title", "summary", "body"]
PAGES = [Article.HELP, Article.GUIDELINES]


def _path(page, folder):
    return folder / f"{page}.json"


def _article(page):
    return Article.objects.filter(page=page).first()


def _values(article) -> dict:
    return {field: getattr(article, field) for field in FIELDS}


def saved(page, folder: Path = FOLDER) -> dict | None:
    path = _path(page, folder)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def save(folder: Path = FOLDER) -> list[str]:
    """Write this database's two pages to ``folder``. Returns warnings (pictures that won't travel)."""
    folder.mkdir(parents=True, exist_ok=True)
    warnings = []
    for page in PAGES:
        article = _article(page)
        if article is None:
            warnings.append(f"No {page} article here: nothing saved for it.")
            continue
        values = _values(article)
        _path(page, folder).write_text(json.dumps(values, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        if "/files/" in values["body"]:
            warnings.append(f"{article.title} links an uploaded file (/files/...), which other servers won't have.")
    return warnings


def differences(folder: Path = FOLDER) -> list[str]:
    """The pages whose article here differs from its file (or that one of them is missing)."""
    found = []
    for page in PAGES:
        article, values = _article(page), saved(page, folder)
        if article is None or values is None or _values(article) != {f: values.get(f, "") for f in FIELDS}:
            found.append(page)
    return found


def load(folder: Path = FOLDER) -> list[str]:
    """Make this database's pages match their files. Returns the titles changed."""
    changed = []
    for page in PAGES:
        article, values = _article(page), saved(page, folder)
        if article is None or values is None:
            continue
        wanted = {f: values.get(f, "") for f in FIELDS}
        if _values(article) == wanted:
            continue
        for field, value in wanted.items():
            setattr(article, field, value)
        article.save()
        changed.append(article.title)
    return changed
