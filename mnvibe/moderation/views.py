"""The review queue: /moderation/ and /moderation/<id>/ (Moderators and
Admins). Moderators see only submissions about items they may edit."""

from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render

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


def queue(request):
    denied = _check(request)
    if denied:
        return denied
    waiting = notify.waiting_for(request.user)
    if request.method == "POST":
        _bulk(request, {s.pk: s for s in waiting})
        return redirect("moderation:queue")
    return render(request, "moderation/queue.html", {
        "waiting": [{"submission": s, "rows": notify.describe(s)} for s in waiting],
        "actions": bulk_actions(request.user),
    })


def _bulk(request, waiting):
    """Approve, reject or delete the ticked submissions (only ones this
    person may review). Reports what was done and anything that couldn't be."""
    action = request.POST.get("action", "")
    chosen = [waiting[pk] for pk in _ids(request.POST.getlist("selected")) if pk in waiting]
    if action not in bulk_actions(request.user):
        messages.error(request, "Choose an action first.")
        return
    if not chosen:
        messages.error(request, "Tick at least one submission first.")
        return
    done, problems = 0, []
    for submission in chosen:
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
