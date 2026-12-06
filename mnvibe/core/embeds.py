"""Audio/video players for recordings, one mechanism for every provider.

A recording stores one ``embed_url``: the address of the provider's player
(what goes in an <iframe>). Whatever a person pastes is normalized to that
when the recording is saved:

- a player URL is kept as is;
- a full ``<iframe ...>`` embed code is reduced to its ``src``;
- an ordinary page URL from SoundCloud, YouTube, Vimeo or Mixcloud is converted to
  that provider's player URL.

When a page is shown, only player URLs from known hosts become an <iframe>.
Anything else is shown as a plain link, so a pasted address can never put an
arbitrary page inside the site.

>>> normalize("https://soundcloud.com/mrblaq/the-great-beyond-2025-redux")
'https://w.soundcloud.com/player/?url=https%3A//soundcloud.com/mrblaq/the-great-beyond-2025-redux&visual=false'
>>> normalize('<iframe width="100%" height="166" src="https://w.soundcloud.com/player/?url=x"></iframe>')
'https://w.soundcloud.com/player/?url=x'
>>> normalize("https://www.youtube.com/watch?v=kKvHvgxFzBA&t=10")
'https://www.youtube.com/embed/kKvHvgxFzBA'
>>> normalize("https://youtu.be/kKvHvgxFzBA")
'https://www.youtube.com/embed/kKvHvgxFzBA'
>>> normalize("https://vimeo.com/76979871")
'https://player.vimeo.com/video/76979871'
>>> player("https://player.vimeo.com/video/76979871")["video"]
True
>>> player("https://w.soundcloud.com/player/?url=x")["video"]
False
>>> normalize("https://www.mixcloud.com/NoodsRadio/tml-w-eckblad/")
'https://player-widget.mixcloud.com/widget/iframe/?hide_cover=1&feed=%2FNoodsRadio%2Ftml-w-eckblad%2F'
>>> normalize("https://www.rinse.fm/episodes/overland/")
'https://www.rinse.fm/episodes/overland/'
>>> player("https://bandcamp.com/EmbeddedPlayer/album=74759431/size=large/")["height"]
470
>>> player("https://bandcamp.com/VideoEmbed?track=828726021")["height"]
315
>>> player("https://www.rinse.fm/episodes/overland/") is None
True
>>> player("javascript:alert(1)") is None
True
"""

import html
import re
from urllib.parse import parse_qs, quote, urlsplit

#: host -> (allowed path prefixes, iframe height in px).
PLAYERS = {
    "w.soundcloud.com": ("/player/", 166),
    "bandcamp.com": (("/EmbeddedPlayer/", "/VideoEmbed"), 470),
    "player-widget.mixcloud.com": ("/widget/iframe/", 120),
    "www.mixcloud.com": ("/widget/iframe/", 120),
    "www.youtube.com": ("/embed/", 315),
    "www.youtube-nocookie.com": ("/embed/", 315),
    "embed.traxsource.com": ("/player/", 220),
    "www.junodownload.com": ("/player-embed/", 120),
    "embed.beatport.com": ("/", 162),
    "player.vimeo.com": ("/video/", 315),
}
#: Hosts whose players are videos (shown full width); Bandcamp's /VideoEmbed is one too.
VIDEO_HOSTS = {"www.youtube.com", "www.youtube-nocookie.com", "player.vimeo.com"}
#: Bandcamp single-track players are short; albums show a track list.
BANDCAMP_TRACK_HEIGHT = 120
BANDCAMP_VIDEO_HEIGHT = 315

_IFRAME_SRC = re.compile(r"""<iframe\b[^>]*\bsrc\s*=\s*["']([^"']+)["']""", re.IGNORECASE)


def normalize(value: str) -> str:
    """The player URL for whatever was pasted (see module docs)."""
    value = (value or "").strip()
    match = _IFRAME_SRC.search(value)
    if match:
        value = html.unescape(match.group(1)).strip()
    parts = urlsplit(value)
    host = (parts.hostname or "").removeprefix("m.")

    if host in ("soundcloud.com", "www.soundcloud.com"):
        page = f"https://soundcloud.com{parts.path}"
        return f"https://w.soundcloud.com/player/?url={quote(page, safe='/')}&visual=false"
    if host in ("youtube.com", "www.youtube.com") and parts.path == "/watch":
        video = parse_qs(parts.query).get("v", [""])[0]
        if video:
            return f"https://www.youtube.com/embed/{video}"
    if host in ("vimeo.com", "www.vimeo.com") and parts.path.strip("/").isdigit():
        return f"https://player.vimeo.com/video/{parts.path.strip('/')}"
    if host == "youtu.be" and parts.path.strip("/"):
        return f"https://www.youtube.com/embed/{parts.path.strip('/')}"
    if host == "www.mixcloud.com" and not parts.path.startswith("/widget/"):
        return f"https://player-widget.mixcloud.com/widget/iframe/?hide_cover=1&feed={quote(parts.path, safe='')}"
    return value


def player(url: str) -> dict | None:
    """``{"src", "height", "video"}`` for an embeddable player URL, else None."""
    if not url:
        return None
    parts = urlsplit(url)
    if parts.scheme != "https":
        return None
    known = PLAYERS.get(parts.hostname or "")
    if not known or not parts.path.startswith(known[0]):
        return None
    height = known[1]
    video = parts.hostname in VIDEO_HOSTS
    if parts.hostname == "bandcamp.com":
        if parts.path.startswith("/VideoEmbed"):
            height = BANDCAMP_VIDEO_HEIGHT
            video = True
        elif "/track=" in parts.path:
            height = BANDCAMP_TRACK_HEIGHT
    return {"src": url, "height": height, "video": video}
