"""URL slug generation that reproduces the legacy Drupal (pathauto) behaviour.

Every URL on the old site was built as ``/<type-prefix>/<slugified title>``.
New content must follow the same rules so that old and new URLs look alike.

The rules below mirror the old site's ``pathauto.settings``:

* strip HTML tags, transliterate to ASCII
* hyphens become the separator, tildes are kept, other punctuation is removed
* lowercase
* drop the "ignore words" (a, an, the, of, ...)
* collapse whitespace to a single ``-``
* truncate to 100 characters on a word boundary
* on collision append ``-0``, ``-1``, ``-2`` ... (see :func:`unique_slug`)

This module is deliberately free of Django imports so it can be unit-tested
and reused by the migration tooling.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from text_unidecode import unidecode

SEPARATOR = "-"
MAX_LENGTH = 100

_IGNORE_TEXT = (
    "a an as at before but by for from is in into like of off on onto per "
    "since than the this that to up via with"
)
IGNORE_WORDS = frozenset(_IGNORE_TEXT.split())

# Characters kept as-is (pathauto "no action").
_KEEP = "~"
# Characters replaced by the separator (pathauto "replace").
_REPLACE = "-"

# Like PHP's strip_tags(): an unclosed "<" swallows the rest of the string.
_TAG_RE = re.compile(r"<[^>]*(?:>|$)")
_IGNORE_RE = re.compile(r"\b(?:" + "|".join(sorted(IGNORE_WORDS)) + r")\b")


def slugify(title: str, prefix: str = "") -> str:
    """Turn a title into a slug using the legacy rules.

    ``prefix`` is the URL prefix (e.g. ``"show"``). The legacy 100-character
    limit applied to the whole ``prefix/slug`` path, so it is subtracted here.

    >>> slugify("The State of Things")
    'state-things'
    >>> slugify("Æther Sound")
    'aether-sound'
    >>> slugify("Thursday Throwdown: I <3 House Music")
    'thursday-throwdown-i'
    """
    max_length = MAX_LENGTH - (len(prefix) + 1 if prefix else 0)
    text = _TAG_RE.sub("", title)
    text = unidecode(text)
    out = []
    for ch in text:
        if ch.isalnum() or ch in _KEEP:
            out.append(ch)
        elif ch.isspace() or ch in _REPLACE:
            out.append(" ")
        # every other punctuation character is removed
    text = "".join(out).lower()
    text = _IGNORE_RE.sub("", text)
    text = re.sub(r"\s+", SEPARATOR, text.strip())
    text = re.sub(r"-{2,}", SEPARATOR, text).strip(SEPARATOR)
    if len(text) > max_length:
        cut = text[:max_length]
        text = cut.rsplit(SEPARATOR, 1)[0] if SEPARATOR in cut else cut
    return text


def unique_slug(base: str, exists: Callable[[str], bool]) -> str:
    """Return ``base`` or the first free ``base-0``, ``base-1``, ... variant.

    ``exists`` is called with a candidate slug and must return True when it is
    already taken (typically a queryset ``.filter(slug=...).exists()``).
    """
    if not exists(base):
        return base
    n = 0
    while True:
        # Leave room for the suffix within the max length, like pathauto.
        suffix = f"{SEPARATOR}{n}"
        candidate = base[: MAX_LENGTH - len(suffix)] + suffix
        if not exists(candidate):
            return candidate
        n += 1
