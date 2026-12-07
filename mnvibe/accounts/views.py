"""The signed-in member's Account pages: /account/ (content, rejections and settings)."""

from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.contenttypes.models import ContentType
from django.shortcuts import redirect, render
from django.utils import timezone

from mnvibe.core.models import Genre, Status, Tagline, site_settings
from mnvibe.core.pagination import other_params, paginate
from mnvibe.core.permissions import can_add, can_edit, is_admin, moderates, publishes_directly
from mnvibe.editing.views import KINDS, noun
from mnvibe.moderation import notify
from mnvibe.moderation.models import Change, Submission

from .forms import NotificationsForm, ProfileForm
from .models import Membership, Role

#: Rows a page on Content and My Rejected Content.
PER_PAGE = 20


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
        context.update(_content(request))
    elif tab == "my_invites":
        if request.method == "POST":
            return _answer(request)
        context["invites"] = _one_per_series(pending_invites(user))
    elif tab == "my_rejected":
        page = paginate(request, recent_rejections(user), PER_PAGE)
        context["page"] = page
        context["rejections"] = [{"submission": s, "rows": notify.describe(s)} for s in page.object_list]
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


def _content_types(user):
    """{key: model} of what the member's Content lists, and the role shown on items they aren't on the team
    of: Admins see everything, Moderators everything but Network links and footer taglines, and everyone
    else only the types they're on a team of."""
    types = {key: config.model for key, config in KINDS.items()}
    if is_admin(user):
        return types, "Admin"
    if moderates(user):
        return {key: model for key, model in types.items() if key not in ("network", "tagline")}, "Moderator"
    held = set(user.memberships.filter(state=Membership.State.ACTIVE).values_list("content_type_id", flat=True))
    return {key: model for key, model in types.items()
            if ContentType.objects.get_for_model(model).pk in held}, None


def _name_field(model):
    return "name" if model is Genre else "text" if model is Tagline else "title"


def _has(model, field):
    return any(f.name == field for f in model._meta.get_fields())


def _content(request):
    """The Content tab: everything the member sees (see _content_types), filtered by type, status and name,
    sorted by name or by last change, a page at a time. Rows are read lightly first and only the page's
    items are loaded in full."""
    user = request.user
    types, wider_role = _content_types(user)
    kind, status = request.GET.get("type", ""), request.GET.get("status", "")
    name, sort = request.GET.get("name", "").strip()[:255], request.GET.get("sort", "")
    role_choices = [label for _, label in Role.choices] + ([wider_role] if wider_role else [])
    role = request.GET.get("role", "")
    kind = kind if kind in types else ""
    status = status if status in Status.values else ""
    role = role if role in role_choices else ""
    date_from, date_to = _date(request.GET.get("from")), _date(request.GET.get("to"))
    roles = {}
    for m in user.memberships.filter(state=Membership.State.ACTIVE):
        roles[(m.content_type_id, m.object_id)] = m.get_role_display()

    rows = []
    for key, model in types.items():
        if kind and key != kind:
            continue
        type_id = ContentType.objects.get_for_model(model).pk
        has_status = _has(model, "status")
        if status and not has_status and status != Status.PUBLISHED:
            continue
        items = model.objects.all()
        if wider_role is None:
            items = items.filter(pk__in=[pk for (t, pk) in roles if t == type_id])
        if status and has_status:
            items = items.filter(status=status)
        if name:
            items = items.filter(**{f"{_name_field(model)}__icontains": name})
        if date_from or date_to:
            if not _has(model, "updated_at"):
                continue
            if date_from:
                items = items.filter(updated_at__date__gte=date_from)
            if date_to:
                items = items.filter(updated_at__date__lte=date_to)
        fields = ["pk", _name_field(model)] + [f for f in ("updated_at", "series_id", "detached_from_series",
                                                           "starts_at", "ends_at") if _has(model, f.removesuffix("_id"))]
        for values in items.values(*fields):
            if role and roles.get((type_id, values["pk"]), wider_role) != role:
                continue
            rows.append({"key": key, "model": model, "type_id": type_id, "pk": values["pk"],
                         "name": values[_name_field(model)], "updated_at": values.get("updated_at"),
                         "series": None if values.get("detached_from_series") else values.get("series_id"),
                         "starts_at": values.get("starts_at"), "ends_at": values.get("ends_at")})
    rows = _fold_series(rows)
    if sort in ("name", "-name"):
        rows.sort(key=lambda row: row["name"].casefold(), reverse=sort == "-name")
    else:
        sort = ""
        rows.sort(key=lambda row: (row["updated_at"] is not None, row["updated_at"] or 0), reverse=True)

    page = paginate(request, rows, PER_PAGE)
    page.object_list = _full_rows(user, page.object_list, roles, wider_role)
    params = other_params(request)
    params.pop("sort", None)
    params["sort"] = "-name" if sort == "name" else "name"
    filtering = bool(kind or status or name or role or date_from or date_to)
    return {
        "page": page, "mine": page.object_list, "filtering": filtering, "sort": sort,
        "name_sort_url": f"?{params.urlencode()}",
        "filter": {"type": kind, "status": status, "name": name, "role": role, "from": date_from, "to": date_to},
        "role_choices": role_choices,
        "type_choices": sorted(((key, noun(model).capitalize()) for key, model in types.items()),
                               key=lambda choice: choice[1]),
        "status_choices": Status.choices,
    }


def _date(value):
    """A yyyy-mm-dd date from the query, or None."""
    try:
        return date.fromisoformat(value or "")
    except ValueError:
        return None


def _fold_series(rows):
    """The dates of a repeating show that still follow it, as one row: its next date (or its last, once all
    are past), changed when any of them last was, with ``dates`` saying how many there are."""
    now = timezone.now()
    series, out = {}, []
    for row in rows:
        if row["series"]:
            series.setdefault(row["series"], []).append(row)
        else:
            out.append(row)
    for dates in series.values():
        dates.sort(key=lambda row: row["starts_at"] or now)
        upcoming = [row for row in dates if (row["ends_at"] or row["starts_at"] or now) >= now]
        changed = [row["updated_at"] for row in dates if row["updated_at"]]
        out.append({**(upcoming[0] if upcoming else dates[-1]), "dates": len(dates),
                    "updated_at": max(changed) if changed else None})
    return out


def _full_rows(user, rows, roles, wider_role):
    """The page's rows with their items loaded, roles, edit links and any held changes flagged."""
    loaded = {}
    for model in {row["model"] for row in rows}:
        items = model.objects.select_related("created_by") if _has(model, "created_by") else model.objects
        loaded[model] = items.in_bulk([row["pk"] for row in rows if row["model"] is model])
    changes = Change.objects.filter(action=Change.Action.UPDATE, submission__submitter=user)
    waiting = {(c.content_type_id, c.object_id) for c in changes.filter(submission__state=Submission.State.PENDING)}
    returned = {(c.content_type_id, c.object_id) for c in changes.filter(
        submission__state=Submission.State.REJECTED, data__isnull=False)}
    out = []
    for row in rows:
        item = loaded[row["model"]].get(row["pk"])
        if item is None:
            continue
        key = (row["type_id"], row["pk"])
        url = "" if row["model"] is Tagline else item.get_absolute_url()  # no page of its own
        edit_url = item.edit_url if can_edit(user, item) else ""
        out.append({"item": item, "noun": noun(row["model"]), "role": roles.get(key, wider_role),
                    "author": getattr(item, "created_by", None),  # who added it; genres, taglines and links don't say
                    "dates": row.get("dates", 0), "updated_at": row["updated_at"], "url": url, "edit_url": edit_url,
                    "waiting": key in waiting, "returned": key in returned and key not in waiting})
    return out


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
