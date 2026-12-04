"""Waveform pictures for uploaded audio, made in the background.

The audio player draws each file's waveform from a small JSON file made by
BBC's audiowaveform program (installed in the Docker image), stored beside
the media: ``waveforms/<audio path>.json``, e.g.
``waveforms/2022-02/live-set.mp3.json``. The format is audiowaveform's own
(min/max pairs, 8-bit), cut down to at most ``MAX_POINTS`` pairs so a
two-hour mix still loads quickly. Until a file's waveform exists, the page
shows the browser's plain audio player.

Made by the ``make_waveform`` task (queued whenever a recording with an
audio file is saved) or in bulk with ``manage.py make_waveforms``.
"""

import json
import math
import os
import shutil
import subprocess
import tempfile
from pathlib import PurePosixPath

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage

#: Audio types audiowaveform reads, by file extension.
AUDIO_EXTENSIONS = ("mp3", "wav", "flac", "ogg", "opus")
#: Waveform detail: audiowaveform's first pass, then cut down to MAX_POINTS.
PIXELS_PER_SECOND = 20
MAX_POINTS = 4000
#: Longest a single file may take to analyse.
TIMEOUT_SECONDS = 30 * 60

#: Every model field that holds an audio file, as (app_label.Model, field name).
AUDIO_FIELDS = [("releases.Release", "audio_file")]


def waveform_name(name: str) -> str:
    return f"waveforms/{name}.json"


def url(fieldfile) -> str:
    """URL of an audio field's waveform, or "" until it's been made."""
    if not fieldfile:
        return ""
    name = waveform_name(fieldfile.name)
    return default_storage.url(name) if default_storage.exists(name) else ""


def all_audio_names():
    from django.apps import apps

    for label, field in AUDIO_FIELDS:
        model = apps.get_model(label)
        yield from model.objects.exclude(**{field: ""}).values_list(field, flat=True)


def shrink(waveform: dict, max_points: int = MAX_POINTS) -> dict:
    """Merge neighbouring min/max pairs until there are at most ``max_points``.

    >>> w = {"version": 2, "channels": 1, "sample_rate": 44100, "samples_per_pixel": 100,
    ...      "bits": 8, "length": 4, "data": [-1, 2, -3, 4, -5, 6, -7, 8]}
    >>> small = shrink(w, max_points=2)
    >>> small["data"], small["length"], small["samples_per_pixel"]
    ([-3, 4, -7, 8], 2, 200)
    >>> shrink(w, max_points=10) == w
    True
    """
    length = waveform["length"]
    if length <= max_points:
        return waveform
    step = math.ceil(length / max_points)
    data = waveform["data"]
    merged = []
    for start in range(0, length, step):
        pairs = data[2 * start: 2 * (start + step)]
        merged += [min(pairs[0::2]), max(pairs[1::2])]
    return {**waveform, "samples_per_pixel": waveform["samples_per_pixel"] * step,
            "length": len(merged) // 2, "data": merged}


def available() -> bool:
    return shutil.which("audiowaveform") is not None


def make(name: str, force: bool = False) -> list[str]:
    """Make the waveform of the audio file ``name`` if it's missing.

    Returns the names made. Missing files, unsupported types and files
    audiowaveform can't read are skipped (e.g. on a dev machine without the
    media files).
    """
    target = waveform_name(name)
    if not force and default_storage.exists(target):
        return []
    extension = PurePosixPath(name).suffix.lower().lstrip(".")
    if extension not in AUDIO_EXTENSIONS or not default_storage.exists(name) or not available():
        return []
    with tempfile.TemporaryDirectory() as tmp:
        output = os.path.join(tmp, "waveform.json")
        command = [
            "audiowaveform", "--input-filename", default_storage.path(name), "--input-format", extension,
            "--output-filename", output, "--pixels-per-second", str(PIXELS_PER_SECOND), "--bits", "8",
            "--quiet",
        ]
        try:
            subprocess.run(command, check=True, capture_output=True, timeout=TIMEOUT_SECONDS)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            return []
        with open(output, encoding="utf-8") as f:
            waveform = shrink(json.load(f))
    if default_storage.exists(target):
        default_storage.delete(target)
    default_storage.save(target, ContentFile(json.dumps(waveform, separators=(",", ":")).encode()))
    return [target]
