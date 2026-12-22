"""The signed-in member's Account pages: /account/ (content, rejections, following and settings), and /feed."""

from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from mnvibe.core.models import Genre, Status, Tagline, site_settings
from mnvibe.core.pagination import other_params, page_link, paginate
from mnvibe.core.permissions import (
    can_add,
    can_apply,
    can_edit,
    can_submit,
    is_admin,
    moderates,
    publishes_directly,
)
from mnvibe.editing.views import KINDS, noun
from mnvibe.moderation import notify
from mnvibe.moderation.models import Change, Submission

from . import digest, following
from .forms import ApplicationForm, NotificationsForm, ProfileForm
from .models import Application, User

#: Rows a page on Content and My Rejected Content.
PER_PAGE = 20


@login_required
def my_page(request, tab="my"):
    user = request.user
    if can_apply(user):
        return redirect("account_apply")  # their Apply tab stands in for Content and My Rejected Content
    context = {"tab": tab, "publishes_directly": publishes_directly(user)}
    if tab == "my":
        context["add_links"] = sorted((
            {"url": f"/{kind}/add", "text": noun(config.model).title()}
            for kind, config in KINDS.items()
            if can_add(user, config.model)
        ), key=lambda link: link["text"])
        context.update(_content(request))
    elif tab == "my_rejected":
        page = paginate(request, recent_rejections(user), PER_PAGE)
        context["page"] = page
        context["rejections"] = [{"submission": s, "rows": notify.describe(s)} for s in page.object_list]
        context["rejected_days"] = site_settings().rejected_days
    return render(request, "accounts/my_page.html", context)


@login_required
def apply(request):
    """The Apply tab, which Users have in place of Content: apply to be a Contributor. While an application
    waits, the page says so; a member turned down sees the moderator's note above a new form."""
    if not can_apply(request.user):
        if can_submit(request.user):
            return redirect("my")
        raise PermissionDenied
    form = ApplicationForm(request.POST if request.method == "POST" else None)
    with transaction.atomic():
        user = User.objects.select_for_update().get(pk=request.user.pk)  # so a double press sends only one
        latest = user.applications.last()
        if latest and latest.state == Application.State.PENDING:
            form = None
        elif form.is_valid():
            form.instance.user = user
            application = form.save()
            if form.cleaned_data.get("guidelines"):
                user.guidelines_accepted_at = timezone.now()
                user.save(update_fields=["guidelines_accepted_at"])
            notify.new_application(application)
            messages.success(request, "Sent your application.")
            return redirect("account_apply")
    return render(request, "accounts/apply.html", {"form": form, "latest": latest})


def recent_rejections(user):
    """The member's submissions turned down in the last few days (Site settings), newest first."""
    return Submission.objects.filter(
        submitter=user, state=Submission.State.REJECTED,
        reviewed_at__gte=timezone.now() - timedelta(days=site_settings().rejected_days),
    ).order_by("-reviewed_at")


def _content_types(user):
    """{key: model} of what the member's Content lists, and the role shown on items they don't own: Admins
    see everything, Moderators everything but Network links and footer taglines, and everyone else only the
    types they own something of."""
    types = {key: config.model for key, config in KINDS.items()}
    if is_admin(user):
        return types, "Admin"
    if moderates(user):
        return {key: model for key, model in types.items() if key not in ("network", "tagline")}, "Moderator"
    held = set(user.memberships.values_list("content_type_id", flat=True))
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
    role_choices = ["Owner"] + ([wider_role] if wider_role else [])
    role = request.GET.get("role", "")
    kind = kind if kind in types else ""
    status = status if status in Status.values else ""
    role = role if role in role_choices else ""
    date_from, date_to = _date(request.GET.get("from")), _date(request.GET.get("to"))
    roles = {}
    for type_id, object_id in user.memberships.values_list("content_type_id", "object_id"):
        roles[(type_id, object_id)] = "Owner"

    rows = []
    for key, model in types.items():
        if kind and key != kind:
            continue
        type_id = ContentType.objects.get_for_model(model).pk
        has_status = _has(model, "status")
        if status and not has_status and status != Status.PUBLISHED:
            continue
        items = model.objects.all()
        if _has(model, "page"):
            items = items.filter(page="")  # the site's own pages (Help) are edited from there, not listed here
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
def profile(request):
    """The Profile tab: the member's display name, email address and whether they have a password, each
    with a link to the page that changes it; and the "Motion graphics" and "BPM" choices, saved here. motion.js
    saves them in the background (X-Requested-With: fetch) and changes the page in place: that gets 204, not a
    redirect."""
    from allauth.account.models import EmailAddress

    if request.method == "POST":
        choice = request.POST.get("motion")
        if choice in dict(request.user.MOTION_CHOICES):
            request.user.motion = choice
            request.user.save(update_fields=["motion"])
        bpm = request.POST.get("bpm", "")
        if bpm.isdigit() and int(bpm) in dict(request.user.BPM_CHOICES):
            request.user.bpm = int(bpm)
            request.user.save(update_fields=["bpm"])
        if request.headers.get("X-Requested-With") == "fetch":
            return HttpResponse(status=204)
        messages.success(request, "Saved.")
        return redirect("account_profile")

    addresses = EmailAddress.objects.filter(user=request.user)
    current = next((a for a in addresses if a.verified), None)
    waiting = next((a for a in addresses if not a.verified), None)
    return render(request, "accounts/profile.html", {
        "email": current.email if current else request.user.email,
        "new_email": waiting.email if waiting and (current is None or waiting.email != current.email) else "",
        "has_password": request.user.has_usable_password(),
    })


@login_required
def settings_page(request):
    form = ProfileForm(request.POST if request.method == "POST" else None, instance=request.user)
    if form.is_valid():
        form.save()
        messages.success(request, "Saved your display name.")
        return redirect("account_profile")
    return render(request, "accounts/settings.html", {"form": form, "panel": "profile"})


@login_required
def notifications(request):
    form = NotificationsForm(request.POST if request.method == "POST" else None, instance=request.user.notifications,
                             moderator=moderates(request.user), trusted=publishes_directly(request.user),
                             admin=is_admin(request.user))
    if form.is_valid():
        form.save()
        messages.success(request, "Saved your notification choices.")
        return redirect("account_notifications")
    return render(request, "accounts/settings.html", {"form": form, "panel": "notifications"})


@login_required
@require_POST
def follow(request):
    """The Follow button (and Account > Following's): follow or unfollow one artist, venue, promoter or label, or
    Stuff, then back to the page it was pressed on."""
    kind = request.POST.get("kind", "")
    if kind not in following.KINDS:
        raise Http404("Nothing to follow")
    item = None
    if kind != "stuff":
        item = get_object_or_404(following.KINDS[kind].objects.published(), pk=request.POST.get("id") or 0)
    following.set_following(request.user, kind, item, request.POST.get("follow") == "1")
    back = request.POST.get("next", "")
    if not (back.startswith("/") and url_has_allowed_host_and_scheme(back, {request.get_host()}, request.is_secure())):
        back = "account_following"
    return redirect(back)


@login_required
def following_tab(request):
    """Account > Following: what the member follows, the last few they unfollowed (to follow again), and their
    own My Feed RSS address."""
    return render(request, "accounts/following.html", {
        "follows": following.following(request.user),
        "unfollowed": following.recently_unfollowed(request.user),
        "feed_url": reverse("feed-member", args=[request.user.feed_key()]),
    })


@csrf_exempt  # the signed link is the key; email programs' one-click Unsubscribe posts here with no form
def my_feed_unsubscribe(request, token):
    """The link at the foot of the My Feed email: a page asking to stop them, its button (or an email program's own
    Unsubscribe, RFC 8058) switching them off. No log-in: the link carries the member's id, signed."""
    member = digest.member_of(token)
    if member is None:
        raise Http404("No such link")
    done = request.method == "POST"
    if done:
        choices = member.notifications
        choices.my_feed = choices.Feed.OFF
        choices.save()
    return render(request, "accounts/unsubscribe.html", {"done": done})


def my_feed(request):
    """/feed: what's new from what the member follows, in sections (Articles, Shows, Releases, Performances; each only
    when what they follow brings it), each a row of cards that scrolls sideways, paged by itself (?<key>_page=N): the
    row's end links to the next page, which card-row.js brings in as it nears. Signed-out visitors are asked to log in."""
    if not request.user.is_authenticated:
        return render(request, "accounts/my_feed.html", {})
    found, per_page = following.lists(request.user), site_settings().per_page
    sections = []
    for key, title in following.SECTIONS:
        if key in found:
            page = paginate(request, found[key], per_page, f"{key}_page")
            sections.append({"key": key, "title": title, "param": f"{key}_page", "page": page,
                             "more": f"Later {key}" if key == "shows" else f"Older {key}", "grouped": key == "shows",
                             "all": following.ALL.get(key),
                             "older": page_link(request, f"{key}_page", page.next_page_number()) if page.has_next() else ""})
    return render(request, "accounts/my_feed.html", {
        "sections": sections, "feed_url": reverse("feed-member", args=[request.user.feed_key()]),
    })
