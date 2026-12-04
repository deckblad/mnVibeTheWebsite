"""Uploaded files in dev, with support for partial requests ("Range").

Caddy serves media on staging and production. In dev Django does it, but
its own file view always sends whole files, so the audio player couldn't
jump around in a long mix. This answers "bytes=start-end" requests with
just that part (206 Partial Content). Never used outside DEBUG.
"""

import mimetypes
import os
import re

from django.http import Http404, StreamingHttpResponse
from django.utils._os import safe_join
from django.views.static import serve as django_serve

_RANGE = re.compile(r"bytes=(\d*)-(\d*)$")


def serve(request, path, document_root):
    match = _RANGE.match(request.headers.get("Range", ""))
    if not match:
        response = django_serve(request, path, document_root=document_root)
        response["Accept-Ranges"] = "bytes"
        return response
    try:
        full = safe_join(document_root, path)
    except ValueError:
        raise Http404 from None
    if not os.path.isfile(full):
        raise Http404
    size = os.path.getsize(full)
    first, last = match.groups()
    if first:
        start, end = int(first), int(last) if last else size - 1
    else:  # "bytes=-500": the last 500 bytes
        start, end = max(size - int(last or 0), 0), size - 1
    end = min(end, size - 1)
    if start > end:
        response = StreamingHttpResponse(iter(()), status=416)
        response["Content-Range"] = f"bytes */{size}"
        return response

    def body():
        remaining = end - start + 1
        with open(full, "rb") as handle:
            handle.seek(start)
            while remaining > 0:
                piece = handle.read(min(64 * 1024, remaining))
                if not piece:
                    break
                remaining -= len(piece)
                yield piece

    response = StreamingHttpResponse(body(), status=206,
                                     content_type=mimetypes.guess_type(full)[0] or "application/octet-stream")
    response["Content-Range"] = f"bytes {start}-{end}/{size}"
    response["Content-Length"] = str(end - start + 1)
    response["Accept-Ranges"] = "bytes"
    return response
