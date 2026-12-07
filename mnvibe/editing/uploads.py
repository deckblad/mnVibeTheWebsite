"""Uploads that wait between tries, and big audio files sent in pieces.

Pending uploads
    Browsers can't refill a file box, so a file chosen on a form that had
    errors is stored under ``pending/`` and a signed hidden field (the
    "token") brings it back on the next try. It's deleted once the form
    saves. Tokens name the uploader and expire after a day.

Sent as soon as chosen
    rows.js sends a chosen (or pasted) picture or audio file to
    :func:`upload_chunk` straight away, so pictures can be previewed while
    the rest of the form is filled in, and puts the finished file's token
    in the form instead of the file. Big files go in 8 MB pieces: Cloudflare,
    in front of the site, refuses any single request over 100 MB, and audio
    files may be up to 1 GB (Site settings). Without JavaScript the file is sent with the
    form as usual.

Clearing up
    A file is deleted from pending/ when its form saves, when its Remove
    link is used (:func:`discard_upload`), or, if the form is abandoned,
    once it's more than a day old (tokens expire then, so it can never be
    used): :func:`clear_expired` runs whenever a new upload starts, and as
    ``manage.py clear_pending_uploads``.

Limits
    Each person's waiting files live in their own folder, pending/<user id>/,
    and starting an upload is refused (429) when they already have too many
    or too much waiting, or have started too many in a short time
    (``UPLOAD_PENDING_MAX_*`` in settings; the rate limit in Site settings). Every
    upload started is recorded (:class:`~mnvibe.editing.models.Upload`) and
    logged. Removing is never limited: it frees space.
"""

import logging
import os
import posixpath
from datetime import timedelta
from uuid import uuid4

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import UploadedFile
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_POST

from mnvibe.articles.models import Article
from mnvibe.core import waveforms
from mnvibe.core.models import site_settings
from mnvibe.core.permissions import can_add
from mnvibe.directory.models import Artist, Label, Promoter, Venue
from mnvibe.events.models import Event
from mnvibe.network.models import NetworkLink
from mnvibe.releases.models import Release

from .models import Upload

log = logging.getLogger(__name__)

PENDING_DIR = "pending"
SALT = "mnvibe.editing.pending-upload"
MAX_AGE = 24 * 60 * 60
#: Size of each piece rows.js sends (well under Cloudflare's 100 MB).
CHUNK_BYTES = 8 * 1024 * 1024
#: Picture types accepted, by file extension.
IMAGE_EXTENSIONS = ("jpg", "jpeg", "png", "gif", "webp")
#: Items with pictures, and the item with audio: who may add one may upload.
IMAGE_MODELS = (Event, Artist, Venue, Promoter, Label, Release, Article, NetworkLink)


def new_path(filename: str, user) -> str:
    """A fresh, unused place in the user's part of pending/ for ``filename``."""
    name = default_storage.get_valid_name(posixpath.basename(filename.replace("\\", "/"))) or "upload"
    return default_storage.get_available_name(f"{PENDING_DIR}/{user.pk}/{uuid4().hex}/{name}")


def token_for(path: str, user) -> str:
    return signing.dumps({"path": path, "user": user.pk}, salt=SALT)


def path_from_token(token: str, user) -> str | None:
    """The pending file a token names, if it's valid, the user's, and still there."""
    try:
        info = signing.loads(token, salt=SALT, max_age=MAX_AGE)
    except signing.BadSignature:
        return None
    path = info.get("path", "")
    if info.get("user") != user.pk or not path.startswith(f"{PENDING_DIR}/{user.pk}/") or ".." in path:
        return None
    return path if default_storage.exists(path) else None


def open_file(path: str) -> UploadedFile:
    """The pending file, ready to hand to a form as if just uploaded.
    Read from disk as needed, never loaded whole into memory."""
    return UploadedFile(file=default_storage.open(path, "rb"), name=posixpath.basename(path),
                        size=default_storage.size(path))


def discard(path: str) -> None:
    default_storage.delete(path)
    try:  # its folder, pending/<user>/<random>/, if now empty
        os.rmdir(os.path.dirname(default_storage.path(path)))
    except OSError:
        pass


def clear_expired() -> int:
    """Delete pending files too old to be used, and upload records over 90
    days old. Returns how many files were deleted."""
    Upload.objects.filter(started_at__lt=timezone.now() - timedelta(days=90)).delete()
    root = default_storage.path(PENDING_DIR)
    if not os.path.isdir(root):
        return 0
    cutoff = (timezone.now() - timedelta(seconds=MAX_AGE + 60 * 60)).timestamp()
    removed = 0
    for folder, subfolders, files in os.walk(root, topdown=False):
        for name in files:
            path = os.path.join(folder, name)
            try:
                if os.path.getmtime(path) < cutoff:
                    os.remove(path)
                    removed += 1
            except OSError:
                continue
        if folder != root:
            try:
                os.rmdir(folder)  # only if now empty
            except OSError:
                pass
    return removed


def waiting(user) -> tuple[int, int]:
    """How many files, and bytes, the user has waiting in pending/."""
    root = default_storage.path(f"{PENDING_DIR}/{user.pk}")
    count = size = 0
    for folder, _, files in os.walk(root):
        for name in files:
            try:
                size += os.path.getsize(os.path.join(folder, name))
                count += 1
            except OSError:
                continue
    return count, size


def _refuse_new_upload(user, total) -> JsonResponse | None:
    """The limits on starting an upload: how many in a short time, and how
    much can wait unsaved at once. None if it may go ahead."""
    limits = site_settings()
    limit, window = limits.uploads_per_window, limits.upload_window_minutes * 60
    since = timezone.now() - timedelta(seconds=window)
    recent = Upload.objects.filter(user=user, started_at__gte=since).order_by("started_at")
    if recent.count() >= limit:
        wait = max(1, int((recent.first().started_at - since).total_seconds()))
        minutes = max(1, round(wait / 60))
        response = JsonResponse({"error": f"Too many uploads in a short time. Try again in {minutes} minute"
                                          f"{'s' if minutes != 1 else ''}."}, status=429)
        response["Retry-After"] = str(wait)
        return response
    count, size = waiting(user)
    if count >= settings.UPLOAD_PENDING_MAX_FILES or size + total > settings.UPLOAD_PENDING_MAX_BYTES:
        return JsonResponse({"error": "You have too many uploads waiting to be saved. Save or remove some "
                                      "first (unsaved ones are cleared after a day)."}, status=429)
    return None


@login_required
@require_POST
def discard_upload(request):
    """The Remove link under a just-uploaded picture: delete the waiting file."""
    path = path_from_token(request.POST.get("token", ""), request.user)
    if path is not None:
        discard(path)
    return JsonResponse({"removed": path is not None})


def _extension(filename: str) -> str:
    return posixpath.splitext(filename)[1].lower().lstrip(".")


def audio_extension_ok(filename: str) -> bool:
    return _extension(filename) in waveforms.AUDIO_EXTENSIONS


def image_extension_ok(filename: str) -> bool:
    return _extension(filename) in IMAGE_EXTENSIONS


def too_big_message(kind: str = "audio") -> str:
    if kind == "image":
        return f"Pictures can be up to {site_settings().image_max_mb:,} MB."
    return f"Audio files can be up to {site_settings().audio_max_mb:,} MB."


def too_many_pixels_message() -> str:
    return f"Pictures can be up to {site_settings().image_max_megapixels:,} megapixels."


def wrong_type_message(kind: str = "audio") -> str:
    if kind == "image":
        return "Use a picture of one of these types: " + ", ".join(e.upper() for e in IMAGE_EXTENSIONS) + "."
    return "Use an audio file of one of these types: " + ", ".join(e.upper() for e in waveforms.AUDIO_EXTENSIONS) + "."


def _picture_problem(path: str) -> str | None:
    """Why the uploaded file can't be used as a picture, or None if it can."""
    from PIL import Image

    from mnvibe.core.thumbnails import UNREADABLE, open_picture

    try:
        with default_storage.open(path, "rb") as f:
            open_picture(f).verify()
    except Image.DecompressionBombError:
        return too_many_pixels_message()
    except UNREADABLE:
        return "That file isn't a picture this site can read."
    return None


@login_required
@require_POST
def upload_chunk(request):
    """Receive one piece of an audio file.

    POST fields: ``kind`` ("image" or "audio"), ``filename``, ``total``
    (the whole file's size in bytes), ``offset`` (where this piece starts),
    ``chunk`` (the piece) and, after the first piece, ``token``. Answers
    JSON: ``token``, ``received`` (bytes so far) and ``done``; or ``error``.
    A piece sent twice (a retry) gets a 409 with ``received``, so the
    browser can carry on from there.
    """
    kind = request.POST.get("kind", "audio")
    allowed = can_add(request.user, Release) if kind == "audio" else any(can_add(request.user, m) for m in IMAGE_MODELS)
    if kind not in ("audio", "image") or not allowed:
        return JsonResponse({"error": "You can't upload files."}, status=403)
    filename = request.POST.get("filename", "")
    chunk = request.FILES.get("chunk")
    try:
        total, offset = int(request.POST.get("total", "")), int(request.POST.get("offset", ""))
    except ValueError:
        return JsonResponse({"error": "Missing size."}, status=400)
    if chunk is None or total <= 0 or offset < 0:
        return JsonResponse({"error": "Missing piece."}, status=400)
    extension_ok = image_extension_ok if kind == "image" else audio_extension_ok
    if not extension_ok(filename):
        return JsonResponse({"error": wrong_type_message(kind)}, status=400)
    limit = site_settings().image_max_bytes if kind == "image" else site_settings().audio_max_bytes
    if total > limit:
        return JsonResponse({"error": too_big_message(kind)}, status=400)

    token = request.POST.get("token", "")
    if token:
        path = path_from_token(token, request.user)
        if path is None:
            return JsonResponse({"error": "That upload has expired. Choose the file again."}, status=400)
    else:
        if offset != 0:
            return JsonResponse({"error": "Missing upload."}, status=400)
        try:
            clear_expired()
        except OSError:
            pass
        refusal = _refuse_new_upload(request.user, total)
        if refusal is not None:
            log.warning("upload refused (%s): %s, %s, %s bytes", refusal.status_code, request.user, filename, total)
            return refusal
        path = default_storage.save(new_path(filename, request.user), ContentFile(b""))
        token = token_for(path, request.user)
        Upload.objects.create(user=request.user, kind=kind, filename=filename[:255], size=total)
        log.info("upload started: %s, %s %s, %s bytes", request.user, kind, filename, total)

    local = default_storage.path(path)
    received = os.path.getsize(local)
    if offset != received:
        return JsonResponse({"token": token, "received": received, "done": received == total}, status=409)
    if received + chunk.size > total:
        discard(path)
        return JsonResponse({"error": "The file is bigger than expected. Choose it again."}, status=400)
    with open(local, "ab") as f:
        f.writelines(chunk.chunks())
    received += chunk.size
    problem = _picture_problem(path) if received == total and kind == "image" else None
    if problem:
        discard(path)
        return JsonResponse({"error": problem}, status=400)
    return JsonResponse({"token": token, "received": received, "done": received == total})
