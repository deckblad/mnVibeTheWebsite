"""Audio/video players for recordings.

Only URLs from known player hosts become an <iframe>. Anything else is shown
as a plain link, so a pasted URL can never embed an arbitrary page.

>>> player_url("https://soundcloud.com/mrblaq/the-great-beyond-2025-redux")
'https://w.soundcloud.com/player/?url=https%3A//soundcloud.com/mrblaq/the-great-beyond-2025-redux&visual=false'
>>> player_url("https://bandcamp.com/EmbeddedPlayer/album=74759431/size=large/")
'https://bandcamp.com/EmbeddedPlayer/album=74759431/size=large/'
>>> player_url("https://www.rinse.fm/episodes/overland/") is None
True
>>> player_url("javascript:alert(1)") is None
True
"""

from urllib.parse import quote, urlsplit

#: host -> required path prefix for URLs that are already player URLs.
PLAYER_HOSTS = {
    "w.soundcloud.com": "/player/",
    "bandcamp.com": "/EmbeddedPlayer/",
    "player-widget.mixcloud.com": "/widget/iframe/",
    "www.mixcloud.com": "/widget/iframe/",
    "www.youtube.com": "/embed/",
    "www.youtube-nocookie.com": "/embed/",
    "embed.traxsource.com": "/player/",
    "www.junodownload.com": "/player-embed/",
    "embed.beatport.com": "/",
}


def player_url(url: str) -> str | None:
    """The iframe src for ``url``, or None if it can't be embedded."""
    if not url:
        return None
    parts = urlsplit(url)
    if parts.scheme != "https":
        return None
    host = parts.hostname or ""
    if host in ("soundcloud.com", "www.soundcloud.com", "m.soundcloud.com"):
        # A track or set page: wrap it in SoundCloud's player.
        return f"https://w.soundcloud.com/player/?url={quote(url, safe='/')}&visual=false"
    prefix = PLAYER_HOSTS.get(host)
    if prefix and parts.path.startswith(prefix):
        return url
    return None
