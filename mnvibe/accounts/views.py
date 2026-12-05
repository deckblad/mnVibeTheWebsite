"""The signed-in member's pages: /my/ and account settings."""

from itertools import islice

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.contenttypes.models import ContentType
from django.shortcuts import redirect, render

from mnvibe.core.models import Status
from mnvibe.core.permissions import can_add, moderates, publishes_directly, sees_unpublished
from mnvibe.editing.views import KINDS, noun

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
                unpublished += [
                    {"item": item, "noun": noun(config.model)}
                    for item in config.model.objects.exclude(status=Status.PUBLISHED).order_by("-updated_at")[:SHOWN]
                ]
    return render(request, "accounts/my_page.html", {
        "add_links": add_links,
        "publishes_directly": publishes_directly(user),
        "mine": _one_per_series(_mine(user))[:SHOWN],
        "unpublished": list(islice(_one_per_series(unpublished), SHOWN)),
    })


def _one_per_series(rows):
    """Rows ({"item": ...}) most recently changed first, with the dates of a
    repeating show that still follow it folded into one row: its next date
    (or its last, once all are past), with ``dates`` saying how many there are."""
    from django.utils import timezone

    now = timezone.now()
    grouped, out = {}, []
    for row in rows:
        item = row["item"]
        if getattr(item, "follows_series", False):
            if item.series_id not in grouped:
                grouped[item.series_id] = {**row, "dates": []}
                out.append(grouped[item.series_id])
            grouped[item.series_id]["dates"].append(item)
        else:
            out.append(row)
    for row in grouped.values():
        dates = sorted(row["dates"], key=lambda e: e.starts_at)
        upcoming = [e for e in dates if (e.ends_at or e.starts_at) >= now]
        row["item"] = upcoming[0] if upcoming else dates[-1]
        row["updated_at"] = max(e.updated_at for e in dates)
        row["dates"] = len(dates)
    out.sort(key=lambda row: row.get("updated_at") or row["item"].updated_at, reverse=True)
    return out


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
    return items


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
