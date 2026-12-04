"""Rich-text sanitizing. Every rich-text field is cleaned with this on save.

The allow-list matches the TinyMCE toolbar (see TINYMCE_DEFAULT_CONFIG), plus
a few tags found in legacy content.
"""

import nh3

ALLOWED_TAGS = {
    "p", "br", "h3", "h4", "strong", "b", "em", "i", "u", "s", "sup", "sub",
    "ul", "ol", "li", "a", "blockquote", "hr",
    "table", "caption", "thead", "tbody", "tfoot", "tr", "th", "td",
    "img",  # legacy only: images uploaded to our own server
}
ALLOWED_ATTRIBUTES = {
    "a": {"href", "title"},
    "img": {"src", "alt"},
    "th": {"colspan", "rowspan", "scope"},
    "td": {"colspan", "rowspan"},
}


def _only_local_images(tag, attribute, value):
    """Keep images hosted on this site; drop hot-linked external images."""
    if tag == "img" and attribute == "src" and not value.startswith("/"):
        return None
    return value


def clean_html(html: str) -> str:
    """Sanitize rich text to the allowed tags and attributes.

    >>> clean_html('<p style="color:red" onclick="x()">Hi <script>bad()</script><b>there</b></p>')
    '<p>Hi <b>there</b></p>'
    >>> clean_html('<a href="javascript:alert(1)">x</a>')
    '<a rel="noopener noreferrer">x</a>'
    """
    if not html:
        return ""
    return nh3.clean(
        html,
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        attribute_filter=_only_local_images,
        url_schemes={"http", "https", "mailto"},
        link_rel="noopener noreferrer",
        strip_comments=True,
    ).strip()
