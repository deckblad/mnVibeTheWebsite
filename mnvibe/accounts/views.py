"""The signed-in member's Account pages: /account/ (submissions, rejections and settings)."""

from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.contenttypes.models import ContentType
from django.shortcuts import redirect, render
from django.utils import timezone

from mnvibe.core.models import site_settings
from mnvibe.core.permissions import can_add, can_edit, is_admin, moderates, publishes_directly
from mnvibe.editing.views import KINDS, noun
from mnvibe.moderation import notify
from mnvibe.moderation.models import Change, Submission

from .forms import NotificationsForm, ProfileForm
from .models import Membership

#: How many items to list in each section.
SHOWN = 50


@login_required
def my_page(request, tab="my"):
    user = request.user
    context = {"tab": tab, "publishes_directly": publishes_directly(user)}
    if tab == "my":
        context["add_links"] = sorted((
            {"url": f"/{kind}/add", "text": noun(config.model).title()}
            for kind, config in KINDS.items()
            if can_add(user, config.model)
        ), key=lambda link: link["text"])
        context["mine"] = _yours(user)
    elif tab == "my_invites":
        if request.method == "POST":
            return _answer(request)
        context["invites"] = _one_per_series(pending_invites(user))
    elif tab == "my_rejected":
        context["rejections"] = [{"submission": s, "rows": notify.describe(s)} for s in recent_rejections(user)[:SHOWN]]
        context["rejected_days"] = site_settings().rejected_days
    return render(request, "accounts/my_page.html", context)


def pending_invites(user) -> list:
    """[{"item", "membership", "noun"}] for invitations waiting for ``user``."""
    rows = []
    for m in user.memberships.filter(state=Membership.State.PENDING).select_related("invited_by", "content_type"):
        item = m.item
        if item is not None:
            rows.append({"item": item, "membership": m, "noun": noun(type(item)), "role": m.get_role_display()})
    return rows


def _answer(request):
    from . import authors

    membership = request.user.memberships.filter(
        pk=request.POST.get("membership") or 0, state=Membership.State.PENDING).first()
    if membership is not None and membership.item is not None:
        accept = request.POST.get("answer") == "accept"
        authors.answer(membership, accept)
        verb = "You're now an author of" if accept else "Declined the invitation to"
        messages.success(request, f"{verb} “{membership.item}”.")
    return redirect("my_invites")


def recent_rejections(user):
    """The member's submissions turned down in the last few days (Site settings), newest first."""
    return Submission.objects.filter(
        submitter=user, state=Submission.State.REJECTED,
        reviewed_at__gte=timezone.now() - timedelta(days=site_settings().rejected_days),
    ).order_by("-reviewed_at")


def _yours(user):
    """The items the member is on the team of, with any held changes flagged."""
    mine = _one_per_series(_mine(user))[:SHOWN]
    changes = Change.objects.filter(action=Change.Action.UPDATE, submission__submitter=user)
    waiting = {(c.content_type_id, c.object_id) for c in changes.filter(submission__state=Submission.State.PENDING)}
    returned = {(c.content_type_id, c.object_id) for c in changes.filter(
        submission__state=Submission.State.REJECTED, data__isnull=False)}
    for row in mine:
        key = (ContentType.objects.get_for_model(row["item"]).pk, row["item"].pk)
        row["waiting"], row["returned"] = key in waiting, key in returned and key not in waiting
        item = row["item"]
        row["edit_url"] = item.edit_url if can_edit(user, item) else ""
    return mine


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
    """The items the member is on the team of, most recently changed first. Admins also get every link
    of the Network page, which only Admins look after (role "Admin" where they aren't its owner)."""
    by_type = {}
    for membership in user.memberships.filter(state=Membership.State.ACTIVE):
        by_type.setdefault(membership.content_type_id, {})[membership.object_id] = membership.get_role_display()
    items = []
    for type_id, roles_by_pk in by_type.items():
        model = ContentType.objects.get_for_id(type_id).model_class()
        for item in model.objects.filter(pk__in=roles_by_pk).order_by("-updated_at")[:SHOWN]:
            items.append({"item": item, "role": roles_by_pk[item.pk], "noun": noun(model)})
    if is_admin(user):
        from mnvibe.network.models import NetworkLink

        owned = by_type.get(ContentType.objects.get_for_model(NetworkLink).pk, {})
        for link in NetworkLink.objects.exclude(pk__in=owned).order_by("-updated_at")[:SHOWN]:
            items.append({"item": link, "role": "Admin", "noun": noun(NetworkLink)})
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
                             moderator=moderates(request.user), trusted=publishes_directly(request.user))
    if form.is_valid():
        form.save()
        messages.success(request, "Saved your notification choices.")
        return redirect("account_notifications")
    return render(request, "accounts/settings.html", {"form": form, "panel": "notifications"})
