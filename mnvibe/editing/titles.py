"""Title rules from the submission guidelines (the Help article): no emoji, no styled Unicode letters (the "bold"
𝐁𝐨𝐥𝐝 made from math symbols), and no "AAA" prefixes made to sort first. Checked on every item's title as it's saved.

>>> problem("Warehouse Night")
>>> problem("F♯ Minor Sessions")
>>> problem("Night 🔥")
"Titles can't have emoji."
>>> problem("𝐁𝐨𝐥𝐝 Night")
"Titles can't use styled Unicode letters such as bold."
>>> problem("AAA Rave")
"Titles can't start with a repeated letter to sort first."
>>> problem("a.a.a Rave")
"Titles can't start with a repeated letter to sort first."
>>> problem("Aaron Rave")
>>> shouting("TEMPORAL DISTORTION"), shouting("DJ EP"), shouting("Warehouse NIGHT"), shouting("SOS 2027")
(True, False, False, False)
"""

import re

# Pictographs and symbols drawn as emoji: emoticons, pictographs, transport, flags, dingbats, misc symbols (but not
# the music signs ♩♪♫♬♭♮♯), stars and arrows, keycaps and the joiners that build emoji sequences.
EMOJI = re.compile(
    "[\U0001F000-\U0001FAFF☀-♨♰-➿⬀-⯿⌀-⏿〰〽㊗㊙"
    "️‍⃣]"
)
# Mathematical Alphanumeric Symbols: bold, italic, script, double-struck and the rest, used to fake styled text.
STYLED = re.compile("[\U0001D400-\U0001D7FF]")
# The same letter three or more times at the start, maybe with spaces, dots or dashes between: "AAA", "A.A.A", "aaa".
REPEATED = re.compile(r"^[\W_]*([^\W\d_])(?:[\s.\-_]*\1){2,}", re.IGNORECASE)


def problem(title: str) -> str | None:
    """What's wrong with the title, or None."""
    if EMOJI.search(title):
        return "Titles can't have emoji."
    if STYLED.search(title):
        return "Titles can't use styled Unicode letters such as bold."
    if REPEATED.match(title):
        return "Titles can't start with a repeated letter to sort first."
    return None


def shouting(title: str) -> bool:
    """Is the title in ALL CAPS? Capitals only, at least four of them, and a word of three or more ("DJ EP" isn't)."""
    letters = [ch for ch in title if ch.isupper() or ch.islower()]
    if len(letters) < 4 or any(ch.islower() for ch in letters):
        return False
    return any(sum(ch.isupper() for ch in word) >= 3 for word in title.split())


#: Shows and media: refused. Artists, promoters and labels: asked about, as trademarked names may be written so.
SHOUTING = "Use normal capitals in titles, not ALL CAPS."
SHOUTING_NAME = "This name is in ALL CAPS. Keep it only if that's how it's officially written."
