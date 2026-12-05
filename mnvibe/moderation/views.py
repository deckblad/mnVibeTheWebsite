"""The review queue: /moderation/ and /moderation/<id>/ (Moderators and
Admins). Moderators see only submissions about items they may edit."""

from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from mnvibe.core.models import Status
from mnvibe.core.permissions import can_edit, is_admin, moderates

from . import actions, notify, review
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


#: The queue's Status filter: All, then each publishing status. Pending
#: review (what's waiting) is the default.
FILTERS = {"all": "All", **dict(Status.choices)}
#: How many submissions a filter other than Pending review lists, newest first.
SHOWN = 200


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
        shown = notify.waiting_for(request.user)
    else:
        found = Submission.objects.exclude(state__in=[Submission.State.DRAFT, Submission.State.PENDING]
                                           if show != "all" else [Submission.State.DRAFT])
        shown = notify.reviewable_by(request.user, found.filter(auto_approved=False).order_by("-submitted_at"),
                                     limit=SHOWN if show == "all" else None)
    entries = []
    for submission in shown:
        rows = notify.describe(submission)
        if show not in ("all", Status.PENDING) and not any(
                status_of(submission, row["item"]) == show for row in rows):
            continue
        entries.append({"submission": submission, "rows": rows,
                        "status": status_label(submission)})
    return render(request, "moderation/queue.html", {
        "show": show, "show_label": FILTERS[show], "filters": FILTERS, "entries": entries[:SHOWN],
        "actions": bulk_actions(request.user),
    })


def why_not(action, submission) -> str:
    """Why ``action`` can't be done to ``submission``, or "" if it can.
    Approve: waiting or rejected ones (if the member's changes are still
    there). Reject: waiting ones. Delete: any (Admins)."""
    state = submission.state
    if action == "approve":
        if state == Submission.State.APPROVED:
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
    return "; ".join(dict.fromkeys(_label(submission, row) for row in notify.describe(submission)))


def _bulk(request):
    """Approve, reject or delete the ticked submissions (only ones this
    person may review). Reports what was done and anything that couldn't be."""
    action = request.POST.get("action", "")
    ids = list(_ids(request.POST.getlist("selected")))
    found = Submission.objects.exclude(state=Submission.State.DRAFT).filter(pk__in=ids, auto_approved=False)
    chosen = notify.reviewable_by(request.user, found.order_by("submitted_at"))
    if action not in bulk_actions(request.user):
        messages.error(request, "Choose an action first.")
        return
    if not chosen:
        messages.error(request, "Tick at least one submission first.")
        return
    done, problems = 0, []
    for submission in chosen:
        reason = why_not(action, submission)
        if reason:
            names = ", ".join(str(row["item"]) for row in notify.describe(submission))
            problems.append(f"{names}: {reason}.")
            continue
        if action == "approve":
            try:
                actions.approve(submission, request.user)
            except actions.CannotApply as e:
                problems.append(f"Submission #{submission.pk}: {'; '.join(e.errors)}")
                continue
        elif action == "reject":
            actions.reject(submission, request.user)
        else:
            errors = actions.delete(submission)
            if errors:
                problems += errors
                continue
        done += 1
    if done:
        messages.success(request, f"{BULK[action][1]}: {done} submission{'s' if done != 1 else ''}.")
    for problem in problems:
        messages.error(request, f"Not done. {problem}")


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
    pending = submission.state == Submission.State.PENDING
    problems = []
    if request.method == "POST" and pending:
        if request.POST.get("decision") == "approve":
            try:
                actions.approve(submission, request.user)
            except actions.CannotApply as e:
                problems = e.errors
            else:
                messages.success(request, f"Published: {', '.join(str(r['item']) for r in rows)}.")
                return redirect("moderation:queue")
        elif request.POST.get("decision") == "reject":
            actions.reject(submission, request.user, request.POST.get("note", ""))
            messages.success(request, f"Rejected: {', '.join(str(r['item']) for r in rows)}.")
            return redirect("moderation:queue")
    for row in rows:
        if row["change"].action == Change.Action.UPDATE and pending:
            row["diff"] = review.differences(row["change"])
    return render(request, "moderation/detail.html", {
        "submission": submission, "rows": rows, "pending": pending, "problems": problems,
    })
