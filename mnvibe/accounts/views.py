"""The signed-in member's pages: /my/ and account settings."""

from itertools import islice

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.contenttypes.models import ContentType
from django.shortcuts import redirect, render

from mnvibe.core.models import Status
from mnvibe.core.permissions import can_add, moderates, publishes_directly, sees_unpublished
from mnvibe.editing.views import KINDS, noun

from . import roles
from .forms import NotificationsForm, ProfileForm
from .models import Membership

#: How many items to list in each section.
SHOWN = 50


@login_required
def my_page(request):
    user = request.user
    add_links = [
        {"url": f"/{kind}/add", "text": noun(config.model).title()}
        for kind, config in KINDS.items()
        if can_add(user, config.model)
    ]
    unpublished = []
    if sees_unpublished(user):
        for config in KINDS.values():
            if hasattr(config.model, "status"):
                unpublished += config.model.objects.exclude(status=Status.PUBLISHED).order_by("-updated_at")[:SHOWN]
        unpublished.sort(key=lambda item: item.updated_at, reverse=True)
    return render(request, "accounts/my_page.html", {
        "add_links": add_links,
        "roles": roles.listed(user),
        "publishes_directly": publishes_directly(user),
        "mine": _mine(user),
        "unpublished": list(islice(unpublished, SHOWN)),
    })


def _mine(user):
    """The items the member is on the team of, most recently changed first."""
    by_type = {}
    for membership in user.memberships.filter(state=Membership.State.ACTIVE):
        by_type.setdefault(membership.content_type_id, {})[membership.object_id] = membership.get_role_display()
    items = []
    for type_id, roles_by_pk in by_type.items():
        model = ContentType.objects.get_for_id(type_id).model_class()
        for item in model.objects.filter(pk__in=roles_by_pk).order_by("-updated_at")[:SHOWN]:
            items.append({"item": item, "role": roles_by_pk[item.pk], "noun": noun(model)})
    items.sort(key=lambda row: row["item"].updated_at, reverse=True)
    return items[:SHOWN]


@login_required
def settings_page(request):
    form = ProfileForm(request.POST if request.method == "POST" else None, instance=request.user)
    if form.is_valid():
        form.save()
        messages.success(request, "Saved your display name.")
        return redirect("account_settings")
    return render(request, "accounts/settings.html", {"form": form, "panel": "profile"})


@login_required
def notifications(request):
    form = NotificationsForm(request.POST if request.method == "POST" else None, instance=request.user.notifications,
                             moderator=moderates(request.user))
    if form.is_valid():
        form.save()
        messages.success(request, "Saved your notification choices.")
        return redirect("account_notifications")
    return render(request, "accounts/settings.html", {"form": form, "panel": "notifications"})
