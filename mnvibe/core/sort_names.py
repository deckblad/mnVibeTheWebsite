"""Smart default for ``sort_name``, which drives the A-Z indexes.

The legacy site filed artists by a hand-picked letter: people by surname,
and leading words like "The" or "DJ" skipped. This guesses the same thing;
the form shows the guess and the user can change it.
"""

import re

# Leading words skipped when filing (case-insensitive).
SKIP_PREFIXES = ("the", "dj", "dr", "mc", "a", "an")
_PREFIX_RE = re.compile(r"(?:%s)(?:\.\s*|\s+)" % "|".join(SKIP_PREFIXES), re.IGNORECASE)


def default_sort_name(title: str, *, is_person: bool = False) -> str:
    """Suggest a sort name.

    >>> default_sort_name("The Cellar Fargo")
    'Cellar Fargo'
    >>> default_sort_name("DJ Wirlybird")
    'Wirlybird'
    >>> default_sort_name("Sam Lofthus", is_person=True)
    'Lofthus, Sam'
    >>> default_sort_name("Æther Sound")
    'Æther Sound'
    >>> default_sort_name("Dj.Mc")
    'Mc'
    >>> default_sort_name("D.J.A.D.D.")
    'D.J.A.D.D.'
    """
    name = title.strip()
    # Strip leading prefixes followed by a space or a period ("DJ Foo", "Dj.Foo"),
    # as long as something is left.
    while True:
        m = _PREFIX_RE.match(name)
        if not m or not name[m.end():].strip():
            break
        name = name[m.end():].lstrip()
    words = name.split()
    if is_person and len(words) == 2:
        return f"{words[1]}, {words[0]}"
    return " ".join(words)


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
