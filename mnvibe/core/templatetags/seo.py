"""{% seo_meta item %} in <head>: description, canonical address, link
preview (Open Graph / Twitter card) and, for shows and articles,
schema.org data. Without an item it describes the page in general."""

import json

from django import template
from django.utils.html import conditional_escape
from django.utils.safestring import mark_safe

from mnvibe.core import seo
from mnvibe.core.models import site_settings

register = template.Library()

#: Like json_script: keep "</script>" and friends from ending the block early.
ESCAPES = {ord(">"): "\\u003E", ord("<"): "\\u003C", ord("&"): "\\u0026"}


def ld_json(data) -> str:
    return mark_safe(json.dumps(data, ensure_ascii=False).translate(ESCAPES)) if data else ""


class CaptureNode(template.Node):
    child_nodelists = ("nodelist",)

    def __init__(self, nodelist, name):
        self.nodelist, self.name = nodelist, name

    def render(self, context):
        context[self.name] = mark_safe(self.nodelist.render(context).strip())
        return ""


@register.tag
def capture(parser, token):
    """{% capture as name %}...{% endcapture %}: render the inside once and
    keep it as ``name`` (base.html uses it for the page title)."""
    bits = token.split_contents()
    if len(bits) != 3 or bits[1] != "as":
        raise template.TemplateSyntaxError("Use {% capture as name %}...{% endcapture %}")
    nodelist = parser.parse(("endcapture",))
    parser.delete_first_token()
    return CaptureNode(nodelist, bits[2])


def page_title(context) -> str:
    """ "mnVibe: Shows" for a page titled "Shows"; just "mnVibe" for one without."""
    title = context.get("page_title", "")
    return mark_safe(f"{seo.SITE_NAME}: {conditional_escape(title)}") if title else seo.SITE_NAME


@register.inclusion_tag("includes/seo_meta.html", takes_context=True)
def seo_meta(context, item=None, title=""):
    request = context.get("request")
    path = request.path if request else "/"
    page = request.GET.get("page", "") if request else ""
    picture = seo.image(item) if item is not None else ""
    if item is not None:
        path = item.get_absolute_url()
    elif page.isdigit() and page != "1":
        path = f"{path}?page={page}"
    return {
        "title": title or (str(item) if item is not None else page_title(context)),
        "description": (seo.description(item) if item is not None else "") or site_settings().site_description,
        "canonical": seo.absolute(path),
        "image": picture or seo.default_image(),
        "large_image": bool(picture),
        "type": "article" if item is not None and seo.kind_of(item) == "Article" else "website",
        "site_name": seo.SITE_NAME,
        "data": ld_json(seo.structured_data(item)) if item is not None else "",
    }
