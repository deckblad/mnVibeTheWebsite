"""Paging that matches the legacy site's URLs.

Drupal counted pages from zero: the first page has no parameter, the second
is ``?page=1``. Old links and search-engine results keep working.
"""

from django.core.paginator import InvalidPage, Paginator
from django.http import Http404


def paginate(request, queryset, per_page):
    """Return a Django ``Page`` for the zero-based ``?page=N`` parameter.

    Malformed or out-of-range page numbers are a 404, like on the old site.
    An empty list still has a (blank) first page.
    """
    try:
        index = int(request.GET.get("page", "0"))
        if index < 0:
            raise ValueError
        return Paginator(queryset, per_page).page(index + 1)
    except (ValueError, InvalidPage):
        raise Http404("No such page") from None
