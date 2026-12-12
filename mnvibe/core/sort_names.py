"""Smart default for ``sort_name``, which drives the A-Z indexes.

The legacy site filed artists by a hand-picked letter: people by surname,
and leading words like "The" or "DJ" skipped. This guesses the same thing;
the form shows the guess and the user can change it.
"""

import re

# Leading words skipped when filing (case-insensitive).
SKIP_PREFIXES = ("the", "dj", "dr", "mc", "mr", "mrs", "ms", "miss", "sir", "a", "an")
_PREFIX_RE = re.compile(rf"(?:{'|'.join(SKIP_PREFIXES)})(?:\.\s*|\s+)", re.IGNORECASE)


def default_sort_name(title: str) -> str:
    """Suggest a sort name.

    >>> default_sort_name("The Cellar Fargo")
    'Cellar Fargo'
    >>> default_sort_name("DJ Wirlybird")
    'Wirlybird'
    >>> default_sort_name("Æther Sound")
    'Æther Sound'
    >>> default_sort_name("Dj.Mc")
    'Mc'
    >>> default_sort_name("D.J.A.D.D.")
    'D.J.A.D.D.'
    >>> default_sort_name("Mr. Bill")
    'Bill'
    """
    name = title.strip()
    # Strip leading prefixes followed by a space or a period ("DJ Foo", "Dj.Foo"),
    # as long as something is left.
    while True:
        m = _PREFIX_RE.match(name)
        if not m or not name[m.end():].strip():
            break
        name = name[m.end():].lstrip()
    return " ".join(name.split())


def index_letter(sort_name: str) -> str:
    """The A-Z bucket for a sort name: its first letter, or '#' if it starts
    with a digit or has no letter at all. Leading punctuation is skipped and
    "$" reads as S. (The legacy site had a page per digit, /venues/1; those
    now redirect to '#'.)

    >>> index_letter("Lofthus, Sam")
    'L'
    >>> index_letter("7th St Entry")
    '#'
    >>> index_letter("(t)rust")
    'T'
    >>> index_letter("$triptea$")
    'S'
    >>> index_letter("~~")
    '#'
    """
    from text_unidecode import unidecode

    for ch in unidecode(sort_name.strip()).replace("$", "S"):
        if ch.isalnum():
            return ch.upper() if ch.isalpha() else "#"
    return "#"


def seed_sort_name(title: str, alpha: str | None) -> tuple[str, bool]:
    """Pick a sort_name whose A-Z letter matches the chosen letter (the legacy site's
    hand-picked one, or the form's "Letter to sort by" box).

    Returns (sort_name, matched). Tries the smart default first, then files
    the title under the first later word starting with that letter
    ("Sam Lofthus" + L -> "Lofthus, Sam").
    """
    default = default_sort_name(title)
    if not alpha:
        return default, True
    want = alpha.strip()[:1].upper()
    want = want if want.isalpha() else "#"
    if index_letter(default) == want:
        return default, True
    words = title.split()
    for i in range(1, len(words)):
        if index_letter(words[i]) == want:
            return f"{' '.join(words[i:])}, {' '.join(words[:i])}", True
    return default, False
