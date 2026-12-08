"""Changes to published items, held for review.

A member whose work is reviewed (see ``core.permissions.publishes_directly``)
may edit a published item they own. Their changes never touch
the live item. What they submitted, the edit form's POST data, is kept in
a :class:`~mnvibe.moderation.models.Change` (``action=update``), and any
new picture or audio file is copied to ``held/``, out of reach of the hourly
clean-up of unsaved uploads.

* Editing again reopens the held version (:func:`reopen`), so the member
  carries on where they left off. Saving replaces it.
* **Discard my changes** withdraws it (:func:`withdraw`).
* Approving replays the stored form against the live item, exactly as if
  the member had saved it (:func:`replay`).
* Rejecting sends it back to the member (:func:`returned_change`): Edit
  reopens it with the moderator's note, saving sends it for review again
  (in a new submission; the rejected one stays as history), and Discard
  drops it. A change is finished with once its ``data`` is cleared.

Each member has at most one set of held changes per item at a time.
"""

import posixpath
from uuid import uuid4

from django.contrib.contenttypes.models import ContentType
from django.core.files.storage import default_storage
from django.http import QueryDict
from django.utils import timezone

from mnvibe.editing import uploads

from .models import Change, Submission

HELD_DIR = "held"


def _waiting(item):
    return Change.objects.filter(
        action=Change.Action.UPDATE, submission__state=Submission.State.PENDING,
        content_type=ContentType.objects.get_for_model(item), object_id=item.pk,
    ).select_related("submission", "submission__submitter")


def waiting_change(user, item) -> Change | None:
    """``user``'s changes to ``item`` waiting for review, if any."""
    if item is None or getattr(item, "pk", None) is None or not user.is_authenticated:
        return None
    return _waiting(item).filter(submission__submitter=user).first()


def returned_change(user, item) -> Change | None:
    """``user``'s changes to ``item`` that a moderator sent back, if they
    haven't sent them again or discarded them."""
    if item is None or getattr(item, "pk", None) is None or not user.is_authenticated:
        return None
    return Change.objects.filter(
        action=Change.Action.UPDATE, submission__state=Submission.State.REJECTED, submission__submitter=user,
        content_type=ContentType.objects.get_for_model(item), object_id=item.pk, data__isnull=False,
    ).select_related("submission").order_by("-submission__reviewed_at").first()


def open_change(user, item) -> Change | None:
    """The member's changes to ``item`` still in play: waiting, or sent back."""
    return waiting_change(user, item) or returned_change(user, item)


def close(change) -> None:
    """Finish with sent-back changes: their files go; the record stays."""
    delete_files(change)
    change.data = None
    change.save(update_fields=["data"])


def hold(user, item, form, post) -> Change:
    """Keep ``user``'s valid edit of ``item`` for review instead of saving it."""
    data = {key: values for key, values in post.lists()
            if key != "csrfmiddlewaretoken" and not key.endswith("_pending")}
    files = {}
    for name in form._upload_fields():
        key = form.add_prefix(name)
        upload = form.files.get(key)
        if upload:
            upload.seek(0)
            name = default_storage.get_valid_name(posixpath.basename(upload.name)) or "upload"
            files[key] = default_storage.save(f"{HELD_DIR}/{uuid4().hex}/{name}", upload)
    change = waiting_change(user, item)
    if change is None:
        returned = returned_change(user, item)
        now = timezone.now()
        submission = Submission.objects.create(submitter=user, state=Submission.State.PENDING, submitted_at=now)
        change = Change(submission=submission, content_type=ContentType.objects.get_for_model(item),
                        object_id=item.pk, action=Change.Action.UPDATE,
                        base_updated_at=returned.base_updated_at if returned else item.updated_at)
        if returned is not None:  # sent again: the rejected one is history now
            close(returned)
        is_new = True
    else:
        delete_files(change)
        is_new = False
    change.data = {"post": data, "files": files}
    change.save()
    if is_new:
        from . import notify

        notify.new_submission(change.submission)
    return change


def posted(change, prefix="") -> QueryDict:
    """The held form data as it was posted (each name with ``prefix`` before it, if given)."""
    data = QueryDict(mutable=True)
    for key, values in change.data["post"].items():
        data.setlist(f"{prefix}{key}", values)
    return data


def stored(change) -> tuple[QueryDict, dict]:
    """The held form data, and the held files opened as if just uploaded."""
    data = posted(change)
    files = {key: uploads.open_file(path) for key, path in change.data["files"].items()
             if default_storage.exists(path)}
    return data, files


def reopen(change, user, *, keep=True, prefix="") -> tuple[QueryDict, dict]:
    """The held version, ready for the member to keep editing. Held files
    come back as waiting uploads (the same copy each time), so saving or
    Remove work as usual. With ``keep`` False (a moderator's review page)
    the copies are fresh each time and not remembered. ``prefix``: see :func:`posted`."""
    data = posted(change, prefix)
    reopened = dict(change.data.get("reopened", {})) if keep else {}
    for key, path in change.data["files"].items():
        copy = reopened.get(key)
        if not (copy and default_storage.exists(copy)):
            if not default_storage.exists(path):
                continue
            with default_storage.open(path, "rb") as held:
                copy = default_storage.save(uploads.new_path(path, user), held)
            reopened[key] = copy
        data[f"{prefix}{key}_pending"] = uploads.token_for(copy, user)
    if keep and reopened != change.data.get("reopened", {}):
        change.data["reopened"] = reopened
        change.save(update_fields=["data"])
    return data, {}


def delete_files(change) -> None:
    """Delete the held copies of the change's pictures and audio."""
    for path in (change.data or {}).get("files", {}).values():
        uploads.discard(path)


def withdraw(change) -> None:
    """The member discards their held changes (waiting, or sent back)."""
    if change.submission.state == Submission.State.REJECTED:
        close(change)
        return
    delete_files(change)
    submission = change.submission
    submission.state = Submission.State.WITHDRAWN
    submission.reviewed_at = timezone.now()
    submission.save(update_fields=["state", "reviewed_at"])


def replay(change, *, commit: bool):
    """Run the held form against the live item as its member.

    Returns ``(form, rows, errors)``. With ``commit`` and no errors, the
    changes are saved; the item keeps its status. Without ``commit`` it's a
    dry run, used to show the moderator what would change.
    """
    from mnvibe.editing.views import KINDS, _own_url, apply, build, kind_of, valid

    item = change.item
    old_url = _own_url(item)
    config = KINDS[kind_of(type(item))]
    data, files = stored(change)
    member = change.submission.submitter
    form, rows = build(config, item, data, files, member)
    errors = [] if valid(form, rows) else _errors(form, rows)
    if commit and not errors:
        apply(form, rows, member, item, old_url, new_status=False)
    return form, rows, errors


def _errors(form, rows) -> list[str]:
    found = []
    for name, messages in form.errors.items():
        label = form.fields[name].label if name in form.fields else "The form"
        found += [f"{label}: {m}" for m in messages]
    for r, formset in rows:
        found += [f"{r.legend}: {m}" for m in formset.non_form_errors()]
        for row in formset.forms:
            for name, messages in row.errors.items():
                found += [f"{r.legend}: {m}" for m in messages]
    return found
