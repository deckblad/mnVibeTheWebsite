import re

from django.apps import apps
from django.http import HttpResponsePermanentRedirect

from .models import LegacyPath

#: Old URL prefixes that now live elsewhere, applied after exact LegacyPath
#: matches. /event/<slug> was the original prefix for shows (until ~2022);
#: /audio/<slug> was the old site's address for Performances and Releases,
#: now /media/<slug> since they can be video too.
PREFIX_REDIRECTS = {
    "/event/": "/show/",
    "/audio/": "/media/",
}


class LegacyPathMiddleware:
    """On a 404, redirect old Drupal URLs to their new home.

    1. An exact LegacyPath row wins (e.g. /event/decadance -> /show/decadance-11,
       /taxonomy/term/11 -> /genre/house).
    2. Otherwise a prefix rule may apply (/event/<slug> -> /show/<slug>,
       /audio/<slug> -> /media/<slug>).
    3. /node/<nid> redirects to the item imported from that Drupal node.
    4. Otherwise the normal 404 stands. Content deliberately not migrated is
       simply unknown to the site.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if response.status_code != 404:
            return response

        path = request.path.rstrip("/") or "/"
        query = f"?{request.META['QUERY_STRING']}" if request.META.get("QUERY_STRING") else ""

        hit = LegacyPath.objects.filter(path=path).first()
        if hit is not None:
            return HttpResponsePermanentRedirect(hit.target + query)

        for old, new in PREFIX_REDIRECTS.items():
            if path.startswith(old):
                return HttpResponsePermanentRedirect(new + path[len(old):] + query)

        m = _NODE_RE.fullmatch(path)
        if m:
            item = find_by_legacy_nid(int(m.group(1)))
            if item is not None:
                return HttpResponsePermanentRedirect(item.get_absolute_url() + query)

        return response


_NODE_RE = re.compile(r"/node/(\d+)")


def find_by_legacy_nid(nid: int):
    """The published item imported from Drupal node ``nid``, if any."""
    from mnvibe.core.models import Publishable

    for model in apps.get_models():
        if issubclass(model, Publishable):
            item = model.objects.published().filter(legacy_nid=nid).first()
            if item is not None:
                return item
    return None
