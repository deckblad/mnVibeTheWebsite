"""The review queue: /moderation/ and /moderation/<id>/ (Moderators and
Admins). Moderators see only submissions about items they may edit."""

from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from mnvibe.core.models import Status, site_settings
from mnvibe.core.permissions import can_edit, is_admin, moderates
from mnvibe.editing.views import _own_url, apply, review_form, valid

from . import actions, groups, held, holds, notify, review
from .models import Change, Submission


def _check(request):
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path())
    if not moderates(request.user):
        raise PermissionDenied
    return None


#: The queue's bulk actions: value -> (label, past tense). Delete is for Admins.
BULK = {"approve": ("Approve", "Published"), "reject": ("Reject", "Rejected"), "delete": ("Delete", "Deleted")}


def bulk_actions(user) -> dict:
    return {key: label for key, (label, _) in BULK.items() if key != "delete" or is_admin(user)}


#: The queue's Status filter: All, then each publishing status. Pending (the default) lists what's waiting
#: for review and Trusted members' new items waiting out their hold (Queued: holds.queued), newest first.
FILTERS = {"all": "All", **dict(Status.choices), Status.PENDING: "Pending"}


def status_of(submission, item) -> str:
    """A submission's publishing status, for one of its items: Pending review
    while it waits, Rejected if it was turned down, otherwise the item's own
    status now (approved is called "Published" on the site)."""
    if submission.state == Submission.State.PENDING:
        return Status.PENDING
    if submission.state == Submission.State.REJECTED:
        return Status.REJECTED
    return getattr(item, "status", Status.PUBLISHED)


def _label(submission, row) -> str:
    if submission.state == Submission.State.PENDING:
        return row["status"]  # "Pending review", or "Published, changes waiting"
    return Status(status_of(submission, row["item"])).label


def queue(request):
    denied = _check(request)
    if denied:
        return denied
    show = request.GET.get("status", Status.PENDING)
    if show not in FILTERS:
        show = Status.PENDING
    if request.method == "POST":
        _bulk(request)
        url = reverse("moderation:queue")
        return redirect(url if show == Status.PENDING else f"{url}?status={show}")
    if show == Status.PENDING:
        shown = sorted(notify.waiting_for(request.user) + notify.reviewable_by(request.user, holds.queued()),
                       key=lambda s: s.submitted_at or s.created_at, reverse=True)  # newest first
    else:
        found = Submission.objects.exclude(state__in=[Submission.State.DRAFT, Submission.State.PENDING]
                                           if show != "all" else [Submission.State.DRAFT])
        shown = groups.top_level(notify.reviewable_by(
            request.user, found.filter(Q(auto_approved=False) | Q(pk__in=holds.queued().values("pk")))
            .order_by("-submitted_at"),
            limit=site_settings().queue_rows if show == "all" else None))
    entries = []
    for submission in shown:
        rows = notify.describe(submission)
        if show not in ("all", Status.PENDING) and not any(
                status_of(submission, row["item"]) == show for row in rows):
            continue
        # A waiting show's new venue, artists and presenters, listed under it with no checkbox of their own.
        grouped = groups.children(submission) if submission.state == Submission.State.PENDING else []
        entries.append({"submission": submission, "rows": rows, "status": status_label(submission),
                        "children": [{"submission": c, "rows": notify.describe(c), "status": status_label(c)}
                                     for c in grouped]})
    return render(request, "moderation/queue.html", {
        "show": show, "show_label": FILTERS[show], "filters": FILTERS, "entries": entries[:site_settings().queue_rows],
        "actions": bulk_actions(request.user),
    })


def why_not(action, submission) -> str:
    """Why ``action`` can't be done to ``submission``, or "" if it can.
    Approve: waiting or rejected ones (if the member's changes are still
    there). Reject: waiting ones. Delete: any (Admins)."""
    state = submission.state
    if action == "approve":
        if state == Submission.State.APPROVED and not holds.is_queued(submission):
            return "it's already published"
        if state == Submission.State.WITHDRAWN:
            return "the member withdrew it"
        if state == Submission.State.REJECTED and submission.changes.filter(
                action=Change.Action.UPDATE, data__isnull=True).exists():
            return "the member has since sent their changes again or discarded them"
    elif action == "reject" and state != Submission.State.PENDING:
        return f"it isn't waiting for review (it's {status_label(submission).lower()})"
    return ""


def status_label(submission) -> str:
    if submission.state == Submission.State.APPROVED and holds.is_queued(submission):
        return "Queued"
    return "; ".join(dict.fromkeys(_label(submission, row) for row in notify.describe(submission)))


def _bulk(request):
    """Approve, reject or delete the ticked submissions (only ones this
    person may review). Reports what was done and anything that couldn't be."""
    action = request.POST.get("action", "")
    ids = list(_ids(request.POST.getlist("selected")))
    found = Submission.objects.exclude(state=Submission.State.DRAFT).filter(
        Q(auto_approved=False) | Q(pk__in=holds.queued().values("pk")), pk__in=ids)
    chosen = notify.reviewable_by(request.user, found.order_by("submitted_at"))
    if action not in bulk_actions(request.user):
        messages.error(request, "Choose an action first.")
        return
    if not chosen:
        messages.error(request, "Tick at least one submission first.")
        return
    done, problems, published = 0, [], []
    for submission in chosen:
        reason = why_not(action, submission)
        if reason:
            names = ", ".join(str(row["item"]) for row in notify.describe(submission))
            problems.append(f"{names}: {reason}.")
            continue
        if action == "approve":
            try:
                actions.approve(submission, request.user, early=holds.is_queued(submission))
            except actions.CannotApply as e:
                problems.append(f"Submission #{submission.pk}: {'; '.join(e.errors)}")
                continue
            published += [row["item"] for row in notify.describe(submission)]
        elif action == "reject":
            actions.reject(submission, request.user)
        else:
            errors = actions.delete(submission)
            if errors:
                problems += errors
                continue
        done += 1
    if done and published:
        messages.success(request, _published(published, f"{BULK[action][1]} {done} submission{'s' if done != 1 else ''}"))
    elif done:
        messages.success(request, f"{BULK[action][1]}: {done} submission{'s' if done != 1 else ''}.")
    for problem in problems:
        messages.error(request, f"Not done. {problem}")


def _published(items, heading):
    """A message: ``heading``, then a link to each published item (a show or media item stands for the new
    things grouped under it), with when it goes live if it's still in its hold (holds.py)."""
    from django.utils.html import format_html, format_html_join

    from mnvibe.core.formatting import short_datetime

    from . import holds

    def later(item):
        end = holds.until(item)
        return f" (goes live {short_datetime(end)})" if end else ""

    links = format_html_join("", '<li><a href="{}">{}</a>{}</li>',
                             ((i.get_absolute_url(), i, later(i)) for i in items))
    return format_html('{}:<ul class="published-links">{}</ul>', heading, links)


def _ids(values):
    for value in values:
        if value.isdigit():
            yield int(value)


def detail(request, pk):
    denied = _check(request)
    if denied:
        return denied
    submission = get_object_or_404(Submission.objects.select_related("submitter"), pk=pk)
    rows = notify.describe(submission)
    if submission.submitter_id == request.user.pk or not all(can_edit(request.user, r["item"]) for r in rows):
        raise PermissionDenied
    lead = groups.parent(submission)  # reviewed with the show it belongs to
    grouped = groups.children(submission) if submission.state == Submission.State.PENDING else []
    queued = submission.state == Submission.State.APPROVED and holds.is_queued(submission)
    pending = (submission.state == Submission.State.PENDING or queued) and lead is None
    problems = []
    names = ", ".join(str(r["item"]) for r in rows + [r for c in grouped for r in notify.describe(c)])
    grouped_rows = [r for c in grouped for r in notify.describe(c)]
    everything = rows + grouped_rows
    seen = _fingerprint(everything)
    posted = request.method == "POST" and pending
    decision = request.POST.get("decision") if posted else None
    # The member changed it after this page was opened: show the latest, decide again.
    changed_meanwhile = bool(decision and request.POST.get("seen") and request.POST["seen"] != seen)
    if changed_meanwhile:
        decision = None
    for row in everything:
        row["used_before"] = groups.uses(row["item"])  # (checking a form changes the item)
    for n, row in enumerate(everything):
        # Bound to what was sent, if the review page's form was (a bare Approve corrects nothing).
        sent = decision == "approve" and any(key.startswith(f"p{n}-") for key in request.POST)
        row["form"] = _form(row, submission.submitter, request, n, bound=sent)
        row["sent"] = sent
    if decision == "approve":
        forms = [row["form"] for row in everything if row["sent"]]
        checked = [valid(f["form"], f["rows"]) for f in forms]  # every one, so each shows its errors
        if all(checked):
            try:
                with transaction.atomic():
                    for row in everything:
                        if row["sent"]:
                            _correct(row, submission.submitter)
                            if row["change"].action == Change.Action.CREATE and row["change"].item is not None:
                                groups.drop_unused(row["change"].item, row["used_before"])
                    actions.approve(submission, request.user, early=queued)
            except actions.CannotApply as e:
                problems = e.errors
            else:
                for f in forms:
                    if hasattr(f["form"], "discard_pending"):
                        f["form"].discard_pending()
                messages.success(request, _published([r["item"] for r in rows], "Published"))
                return redirect("moderation:queue")
        for f in forms:
            if hasattr(f["form"], "keep_uploads"):
                f["form"].keep_uploads()
    elif decision == "reject" and not queued:
        actions.reject(submission, request.user, request.POST.get("note", ""))
        messages.success(request, f"Rejected: {names}.")
        return redirect("moderation:queue")
    for row in rows:
        if row["change"].action == Change.Action.UPDATE and pending:
            row["diff"] = review.differences(row["change"])
    datalists = {}
    for row in everything:
        datalists.update(row["form"]["datalists"])
    return render(request, "moderation/detail.html", {
        "submission": submission, "rows": rows, "pending": pending, "queued": queued, "problems": problems,
        "lead": lead, "lead_rows": notify.describe(lead) if lead else [], "grouped_rows": grouped_rows,
        "media": rows[0]["form"]["form"].media if rows else "", "datalists": datalists.items(),
        "has_errors": decision == "approve", "seen": seen, "changed_meanwhile": changed_meanwhile,
    })


def _fingerprint(rows) -> str:
    """What the review page shows, in short: each item as last saved, and the member's held changes.
    If it differs when the moderator decides, the member changed something meanwhile."""
    import hashlib
    import json

    parts = []
    for row in rows:
        change, item = row["change"], row["item"]
        parts.append([change.pk, str(getattr(item, "updated_at", "")),
                      json.dumps((change.data or {}).get("post"), sort_keys=True)])
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()[:16]


def _form(row, member, request, n, *, bound):
    """The item's edit form as the member filled it in (the new item as saved, or their held changes),
    or, with ``bound``, as the moderator corrected it."""
    change, data, files = row["change"], None, None
    if bound:
        data, files = request.POST, request.FILES
    elif change.action == Change.Action.UPDATE and change.data:
        data, files = held.reopen(change, request.user, keep=False, prefix=f"p{n}-")
    found = review_form(row["item"], member, data, files, prefix=f"p{n}", uploader=request.user)
    found["datalists"] = dict(found["datalists"])
    return found


def _correct(row, member) -> None:
    """Save the moderator's corrections to a new item, or publish the member's held changes as corrected
    (approving then won't replay them). An unchanged form is left to approving as usual."""
    found, change = row["form"], row["change"]
    form, rowsets = found["form"], found["rows"]
    item = change.item
    if item is None or not (form.has_changed() or any(fs.has_changed() for _, fs in rowsets)):
        return
    apply(form, rowsets, member, item, _own_url(item), new_status=False)
    if change.action == Change.Action.UPDATE:
        change.applied_at = timezone.now()
        change.save(update_fields=["applied_at"])
