"""Uploaded audio: waveforms, piece-by-piece uploads, the size limit, the player."""

import json
import math
import struct
import wave
from io import BytesIO

import pytest
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile

from mnvibe.accounts.models import User
from mnvibe.core import waveforms
from mnvibe.core.models import Status
from mnvibe.releases.models import Release

pytestmark = pytest.mark.django_db
needs_audiowaveform = pytest.mark.skipif(not waveforms.available(), reason="audiowaveform not installed")


@pytest.fixture
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    settings.TASKS = {"default": {"BACKEND": "django_tasks.backends.immediate.ImmediateBackend"}}
    return tmp_path


@pytest.fixture
def staff(client):
    user = User.objects.create_user("boss", "boss@example.com", "pw", is_staff=True)
    client.force_login(user)
    return user


def tone(seconds=2.0, rate=8000):
    """A short WAV file: a 440 Hz tone."""
    buffer = BytesIO()
    with wave.open(buffer, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        frames = (int(12000 * math.sin(2 * math.pi * 440 * i / rate)) for i in range(int(seconds * rate)))
        w.writeframes(b"".join(struct.pack("<h", f) for f in frames))
    return buffer.getvalue()


def release_data(**extra):
    management = {f"{p}-{k}": v for p in ("credits", "links")
                  for k, v in {"TOTAL_FORMS": 0, "INITIAL_FORMS": 0, "MIN_NUM_FORMS": 0, "MAX_NUM_FORMS": 1000}.items()}
    return {"kind": "performance", "title": "Live Set", "status": Status.PUBLISHED, "slug": "", **management, **extra}


@needs_audiowaveform
def test_saving_audio_draws_its_waveform(media, django_capture_on_commit_callbacks):
    name = default_storage.save("2026-12/set.wav", ContentFile(tone()))
    with django_capture_on_commit_callbacks(execute=True):
        release = Release.objects.create(title="Set", audio_file=name, status=Status.PUBLISHED)
    data = json.loads((media / "waveforms" / "2026-12" / "set.wav.json").read_text())
    assert data["bits"] == 8 and 0 < data["length"] <= waveforms.MAX_POINTS
    assert data["length"] * data["samples_per_pixel"] / data["sample_rate"] == pytest.approx(2.0, abs=0.1)
    assert waveforms.url(release.audio_file).endswith("/waveforms/2026-12/set.wav.json")


def test_missing_or_unreadable_audio_is_skipped(media):
    assert waveforms.make("2026-12/nothing.mp3") == []
    default_storage.save("2026-12/notes.txt", ContentFile(b"hi"))
    assert waveforms.make("2026-12/notes.txt") == []


def test_upload_in_pieces_then_save(client, staff, media, settings):
    audio = tone(seconds=1)
    halves = [audio[: len(audio) // 2], audio[len(audio) // 2:]]
    token, offset = "", 0
    for piece in halves:
        response = client.post("/upload/chunk", {
            "filename": "My Set.wav", "total": len(audio), "offset": offset, "token": token,
            "chunk": SimpleUploadedFile("blob", piece),
        })
        assert response.status_code == 200, response.content
        token, offset = response.json()["token"], response.json()["received"]
    assert response.json()["done"] is True

    # A retried piece is answered with how much has arrived, not appended twice.
    retry = client.post("/upload/chunk", {"filename": "My Set.wav", "total": len(audio), "offset": 0,
                                          "token": token, "chunk": SimpleUploadedFile("blob", halves[0])})
    assert retry.status_code == 409 and retry.json()["received"] == len(audio)

    assert client.post("/audio/add", release_data(audio_file_pending=token)).status_code == 302
    release = Release.objects.get(title="Live Set")
    assert release.audio_file.name.endswith("My_Set.wav") and release.audio_file.size == len(audio)
    assert not list((media / "pending").rglob("*.wav"))  # the waiting copy is gone


def test_pieces_belong_to_their_uploader(client, staff, media):
    first = client.post("/upload/chunk", {"filename": "a.mp3", "total": 10, "offset": 0, "token": "",
                                          "chunk": SimpleUploadedFile("blob", b"12345")}).json()
    client.force_login(User.objects.create_user("other", "o@example.com", "pw", is_staff=True))
    response = client.post("/upload/chunk", {"filename": "a.mp3", "total": 10, "offset": 5, "token": first["token"],
                                             "chunk": SimpleUploadedFile("blob", b"67890")})
    assert response.status_code == 400 and "expired" in response.json()["error"]


def test_upload_limits(client, staff, media, settings):
    settings.AUDIO_UPLOAD_MAX_BYTES = 1000
    piece = {"offset": 0, "token": "", "chunk": SimpleUploadedFile("blob", b"x")}
    big = client.post("/upload/chunk", {**piece, "filename": "big.mp3", "total": 1001})
    assert big.status_code == 400 and "up to" in big.json()["error"]
    wrong = client.post("/upload/chunk", {**piece, "filename": "clip.m4a", "total": 10})
    assert wrong.status_code == 400 and "MP3" in wrong.json()["error"]
    # Sent with the form (no JavaScript): the same limit.
    page = client.post("/audio/add", release_data(audio_file=SimpleUploadedFile("big.mp3", b"x" * 1001)))
    assert "up to" in page.content.decode() and not Release.objects.exists()


def test_existing_files_over_the_limit_are_kept(client, staff, media, settings):
    name = default_storage.save("2022-02/long-mix.mp3", ContentFile(b"x" * 2000))
    release = Release.objects.create(title="Long Mix", audio_file=name, status=Status.PUBLISHED)
    settings.AUDIO_UPLOAD_MAX_BYTES = 1000
    data = release_data(title="Long Mix (edited)", slug=release.slug)
    assert client.post(f"/audio/{release.slug}/edit", data).status_code == 302
    release.refresh_from_db()
    assert release.title == "Long Mix (edited)" and release.audio_file.name == name


def test_members_cannot_upload_pieces(client, media):
    client.force_login(User.objects.create_user("member", "m@example.com", "pw"))
    response = client.post("/upload/chunk", {"filename": "a.mp3", "total": 5, "offset": 0, "token": "",
                                             "chunk": SimpleUploadedFile("blob", b"12345")})
    assert response.status_code == 403


def test_player_waits_for_the_waveform(client, media):
    name = default_storage.save("2026-12/set.mp3", ContentFile(b"not really audio"))
    release = Release.objects.create(title="Set", audio_file=name, status=Status.PUBLISHED)
    page = client.get(release.get_absolute_url()).content.decode()
    assert 'data-peaks=""' in page and "<audio controls" in page and "wavesurfer.min.js" in page
    default_storage.save(waveforms.waveform_name(name), ContentFile(b"{}"))
    page = client.get(release.get_absolute_url()).content.decode()
    assert 'data-peaks="/media/waveforms/2026-12/set.mp3.json"' in page
