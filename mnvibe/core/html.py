"""Rich-text sanitizing. Every rich-text field is cleaned with this on save.

The allow-list matches the TinyMCE toolbar (see TINYMCE_DEFAULT_CONFIG), plus
a few tags found in legacy content.
"""

import re

import nh3

ALLOWED_TAGS = {
    "p", "br", "h2", "h3", "h4", "strong", "b", "em", "i", "u", "s", "sup", "sub",
    "ul", "ol", "li", "a", "blockquote", "hr",
    "table", "caption", "thead", "tbody", "tfoot", "tr", "th", "td",
    "img",  # legacy only: images uploaded to our own server
}
ALLOWED_ATTRIBUTES = {
    "a": {"href", "title", "target"},  # target: only _blank (a new window), see _filter
    "img": {"src", "alt"},
    "th": {"colspan", "rowspan", "scope"},
    "td": {"colspan", "rowspan"},
}


def _filter(tag, attribute, value):
    """Keep images hosted on this site (drop hot-linked external images), and a
    link's target only when it opens a new window."""
    if tag == "img" and attribute == "src" and not value.startswith("/"):
        return None
    if tag == "a" and attribute == "target" and value != "_blank":
        return None
    return value


#: Empty space at the start or end of a text: blank paragraphs (often holding
#: only &nbsp;), line breaks and whitespace.
_BLANK = r"(?:\s|&nbsp;|&#160;|\u00a0|<br\s*/?>|<p>(?:\s|&nbsp;|&#160;|\u00a0|<br\s*/?>)*</p>)+"
_LEADING = re.compile(r"^" + _BLANK)
_TRAILING = re.compile(_BLANK + r"$")


def trim(html: str) -> str:
    """Drop empty space at the start and end; empty space in the middle stays.

    >>> trim('<p>&nbsp;</p><p>Hi</p><p>&nbsp;</p><p>there</p><p><br></p> ')
    '<p>Hi</p><p>&nbsp;</p><p>there</p>'
    """
    return _TRAILING.sub("", _LEADING.sub("", html))


def clean_html(html: str) -> str:
    """Sanitize rich text to the allowed tags and attributes, and trim empty
    space from the start and end.

    >>> clean_html('<p style="color:red" onclick="x()">Hi <script>bad()</script><b>there</b></p>')
    '<p>Hi <b>there</b></p>'
    >>> clean_html('<a href="javascript:alert(1)">x</a>')
    '<a rel="noopener noreferrer">x</a>'
    >>> clean_html('<a href="https://example.com" target="_blank">x</a> <a href="/y" target="_top">y</a>')
    '<a href="https://example.com" target="_blank" rel="noopener noreferrer">x</a> <a href="/y" rel="noopener noreferrer">y</a>'
    """
    if not html:
        return ""
    return trim(nh3.clean(
        html,
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        attribute_filter=_filter,
        url_schemes={"http", "https", "mailto"},
        link_rel="noopener noreferrer",
        strip_comments=True,
    ))
