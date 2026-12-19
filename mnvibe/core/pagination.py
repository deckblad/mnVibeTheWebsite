"""Paging for lists: ?page=2 is the second page (the first has no parameter)."""

from django.core.paginator import InvalidPage, Paginator
from django.http import Http404


def paginate(request, queryset, per_page, param="page"):
    """Return a Django ``Page`` for the ``?page=N`` parameter, or another (param), counted from 1.

    Malformed or out-of-range page numbers are a 404. An empty list still has
    a (blank) first page.
    """
    try:
        return Paginator(queryset, per_page).page(int(request.GET.get(param, "1")))
    except (ValueError, InvalidPage):
        raise Http404("No such page") from None


def other_params(request):
    """A copy of the query parameters without ``page``, to link elsewhere while keeping filters."""
    params = request.GET.copy()
    params.pop("page", None)
    return params


def page_link(request, param, number):
    """The address of another page of a list paged by ``param``, keeping the other parameters (the first page has none)."""
    params = request.GET.copy()
    params.pop(param, None)
    if number > 1:
        params[param] = number
    return f"{request.path}?{params.urlencode()}" if params else request.path
