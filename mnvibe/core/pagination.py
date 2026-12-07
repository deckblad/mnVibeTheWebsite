"""Paging for lists: ?page=2 is the second page (the first has no parameter)."""

from django.core.paginator import InvalidPage, Paginator
from django.http import Http404


def paginate(request, queryset, per_page):
    """Return a Django ``Page`` for the ``?page=N`` parameter (counted from 1).

    Malformed or out-of-range page numbers are a 404. An empty list still has
    a (blank) first page.
    """
    try:
        return Paginator(queryset, per_page).page(int(request.GET.get("page", "1")))
    except (ValueError, InvalidPage):
        raise Http404("No such page") from None


def other_params(request):
    """A copy of the query parameters without ``page``, to link elsewhere while keeping filters."""
    params = request.GET.copy()
    params.pop("page", None)
    return params
