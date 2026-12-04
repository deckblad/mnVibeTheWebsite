"""Uploads that wait between tries, and big audio files sent in pieces.

Pending uploads
    Browsers can't refill a file box, so a file chosen on a form that had
    errors is stored under ``pending/`` and a signed hidden field (the
    "token") brings it back on the next try. It's deleted once the form
    saves. Tokens name the uploader and expire after a day.

Pieces
    Cloudflare, in front of the site, refuses any single request over
    100 MB, and audio files may be up to 1 GB. So rows.js sends a chosen
    audio file to :func:`upload_chunk` in 8 MB pieces as soon as it's
    picked, and puts the finished file's token in the form instead of the
    file itself. Without JavaScript the file is sent with the form as usual.
"""

import os
import posixpath
from uuid import uuid4

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import UploadedFile
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from mnvibe.core import waveforms
from mnvibe.core.permissions import can_add
from mnvibe.releases.models import Release

PENDING_DIR = "pending"
SALT = "mnvibe.editing.pending-upload"
MAX_AGE = 24 * 60 * 60
#: Size of each piece rows.js sends (well under Cloudflare's 100 MB).
CHUNK_BYTES = 8 * 1024 * 1024


def new_path(filename: str) -> str:
    """A fresh, unused place under pending/ for a file called ``filename``."""
    name = default_storage.get_valid_name(posixpath.basename(filename.replace("\\", "/"))) or "upload"
    return default_storage.get_available_name(f"{PENDING_DIR}/{uuid4().hex}/{name}")


def token_for(path: str, user) -> str:
    return signing.dumps({"path": path, "user": user.pk}, salt=SALT)


def path_from_token(token: str, user) -> str | None:
    """The pending file a token names, if it's valid, the user's, and still there."""
    try:
        info = signing.loads(token, salt=SALT, max_age=MAX_AGE)
    except signing.BadSignature:
        return None
    path = info.get("path", "")
    if info.get("user") != user.pk or not path.startswith(f"{PENDING_DIR}/") or ".." in path:
        return None
    return path if default_storage.exists(path) else None


def open_file(path: str) -> UploadedFile:
    """The pending file, ready to hand to a form as if just uploaded.
    Read from disk as needed, never loaded whole into memory."""
    return UploadedFile(file=default_storage.open(path, "rb"), name=posixpath.basename(path),
                        size=default_storage.size(path))


def discard(path: str) -> None:
    default_storage.delete(path)
    try:  # its folder, pending/<random>/, if now empty
        os.rmdir(os.path.dirname(default_storage.path(path)))
    except OSError:
        pass


def audio_extension_ok(filename: str) -> bool:
    return posixpath.splitext(filename)[1].lower().lstrip(".") in waveforms.AUDIO_EXTENSIONS


def too_big_message() -> str:
    return f"Audio files can be up to {settings.AUDIO_UPLOAD_MAX_BYTES // 1024 ** 2:,} MB."


def wrong_type_message() -> str:
    return "Use an audio file of one of these types: " + ", ".join(e.upper() for e in waveforms.AUDIO_EXTENSIONS) + "."


@login_required
@require_POST
def upload_chunk(request):
    """Receive one piece of an audio file.

    POST fields: ``filename``, ``total`` (the whole file's size in bytes),
    ``offset`` (where this piece starts), ``chunk`` (the piece) and, after
    the first piece, ``token``. Answers JSON: ``token``, ``received`` (bytes
    so far) and ``done``; or ``error``. A piece sent twice (a retry) gets a
    409 with ``received``, so the browser can carry on from there.
    """
    if not can_add(request.user, Release):
        return JsonResponse({"error": "You can't upload audio."}, status=403)
    filename = request.POST.get("filename", "")
    chunk = request.FILES.get("chunk")
    try:
        total, offset = int(request.POST.get("total", "")), int(request.POST.get("offset", ""))
    except ValueError:
        return JsonResponse({"error": "Missing size."}, status=400)
    if chunk is None or total <= 0 or offset < 0:
        return JsonResponse({"error": "Missing piece."}, status=400)
    if not audio_extension_ok(filename):
        return JsonResponse({"error": wrong_type_message()}, status=400)
    if total > settings.AUDIO_UPLOAD_MAX_BYTES:
        return JsonResponse({"error": too_big_message()}, status=400)

    token = request.POST.get("token", "")
    if token:
        path = path_from_token(token, request.user)
        if path is None:
            return JsonResponse({"error": "That upload has expired. Choose the file again."}, status=400)
    else:
        if offset != 0:
            return JsonResponse({"error": "Missing upload."}, status=400)
        path = default_storage.save(new_path(filename), ContentFile(b""))
        token = token_for(path, request.user)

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
    return JsonResponse({"token": token, "received": received, "done": received == total})
