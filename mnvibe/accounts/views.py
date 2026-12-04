"""The signed-in member's page: /my/."""

from itertools import islice

from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from mnvibe.core.models import Status
from mnvibe.core.permissions import can_add, sees_unpublished
from mnvibe.editing.views import KINDS, noun

#: How many unpublished items to list.
UNPUBLISHED_SHOWN = 50


@login_required
def my_page(request):
    add_links = [
        {"url": f"/{kind}/add", "text": noun(config.model).title()}
        for kind, config in KINDS.items()
        if can_add(request.user, config.model)
    ]
    unpublished = []
    if sees_unpublished(request.user):
        for config in KINDS.values():
            if hasattr(config.model, "status"):
                unpublished += config.model.objects.exclude(status=Status.PUBLISHED).order_by("-updated_at")[:UNPUBLISHED_SHOWN]
        unpublished.sort(key=lambda item: item.updated_at, reverse=True)
    return render(request, "accounts/my_page.html", {
        "add_links": add_links,
        "unpublished": list(islice(unpublished, UNPUBLISHED_SHOWN)),
    })
