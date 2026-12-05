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
    user = User.objects.create_user("boss", "boss@example.com", "pw", is_staff=True, is_superuser=True)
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
    client.force_login(User.objects.create_user("other", "o@example.com", "pw", is_staff=True, is_superuser=True))
    response = client.post("/upload/chunk", {"filename": "a.mp3", "total": 10, "offset": 5, "token": first["token"],
                                             "chunk": SimpleUploadedFile("blob", b"67890")})
    assert response.status_code == 400 and "expired" in response.json()["error"]


def tiny_limits(monkeypatch, **fields):
    """Site settings for tests: sizes counted in bytes instead of MB."""
    from mnvibe.core.models import SiteSettings, site_settings

    monkeypatch.setattr(SiteSettings, "MB", 1)
    SiteSettings.objects.filter(pk=site_settings().pk).update(**fields)


def test_upload_limits(client, staff, media, monkeypatch):
    tiny_limits(monkeypatch, audio_max_mb=1000)
    piece = {"offset": 0, "token": "", "chunk": SimpleUploadedFile("blob", b"x")}
    big = client.post("/upload/chunk", {**piece, "filename": "big.mp3", "total": 1001})
    assert big.status_code == 400 and "up to" in big.json()["error"]
    wrong = client.post("/upload/chunk", {**piece, "filename": "clip.m4a", "total": 10})
    assert wrong.status_code == 400 and "MP3" in wrong.json()["error"]
    # Sent with the form (no JavaScript): the same limit.
    page = client.post("/audio/add", release_data(audio_file=SimpleUploadedFile("big.mp3", b"x" * 1001)))
    assert "up to" in page.content.decode() and not Release.objects.exists()


def test_existing_files_over_the_limit_are_kept(client, staff, media, monkeypatch):
    name = default_storage.save("2022-02/long-mix.mp3", ContentFile(b"x" * 2000))
    release = Release.objects.create(title="Long Mix", audio_file=name, status=Status.PUBLISHED)
    tiny_limits(monkeypatch, audio_max_mb=1000)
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


def png_bytes():
    from PIL import Image

    buffer = BytesIO()
    Image.new("RGB", (40, 30), "purple").save(buffer, "PNG")
    return buffer.getvalue()


def test_picture_uploads_straight_away_then_saves(client, staff, media):
    picture = png_bytes()
    response = client.post("/upload/chunk", {"kind": "image", "filename": "pasted-20261204.png", "total": len(picture),
                                             "offset": 0, "token": "", "chunk": SimpleUploadedFile("blob", picture)})
    assert response.status_code == 200 and response.json()["done"]
    data = release_data(cover_pending=response.json()["token"], cover_alt="")
    assert client.post("/audio/add", data).status_code == 302
    release = Release.objects.get(title="Live Set")
    assert release.cover.name.endswith("pasted-20261204.png") and release.cover_alt == "Live Set"


def test_picture_uploads_are_checked(client, staff, media, monkeypatch):
    def send(filename, content):
        return client.post("/upload/chunk", {"kind": "image", "filename": filename, "total": len(content),
                                             "offset": 0, "token": "", "chunk": SimpleUploadedFile("blob", content)})
    assert "isn't a picture" in send("fake.png", b"not a picture at all").json()["error"]
    assert "PNG" in send("notes.txt", b"hi").json()["error"]
    tiny_limits(monkeypatch, image_max_mb=10)
    assert "Pictures can be up to" in send("big.png", png_bytes()).json()["error"]
    assert not list((media / "pending").rglob("*.png"))


def test_remove_deletes_the_waiting_picture(client, staff, media):
    picture = png_bytes()
    token = client.post("/upload/chunk", {"kind": "image", "filename": "p.png", "total": len(picture), "offset": 0,
                                          "token": "", "chunk": SimpleUploadedFile("blob", picture)}).json()["token"]
    assert list((media / "pending").rglob("p.png"))
    client.force_login(User.objects.create_user("other", "o@example.com", "pw", is_staff=True, is_superuser=True))
    assert client.post("/upload/discard", {"token": token}).json() == {"removed": False}  # not theirs
    client.force_login(staff)
    assert client.post("/upload/discard", {"token": token}).json() == {"removed": True}
    assert not [f for f in (media / "pending").rglob("*") if f.is_file()]


def test_abandoned_uploads_are_cleared_after_a_day(client, staff, media):
    import os
    import time

    from mnvibe.editing import uploads

    old = default_storage.save("pending/aaa/old.png", ContentFile(b"x"))
    fresh = default_storage.save("pending/bbb/fresh.png", ContentFile(b"x"))
    two_days_ago = time.time() - 2 * 24 * 60 * 60
    os.utime(default_storage.path(old), (two_days_ago, two_days_ago))
    assert uploads.clear_expired() == 1
    assert not default_storage.exists(old) and default_storage.exists(fresh)
    assert not (media / "pending" / "aaa").exists()


def start_upload(client, filename="p.png", content=None):
    content = content or png_bytes()
    return client.post("/upload/chunk", {"kind": "image", "filename": filename, "total": len(content), "offset": 0,
                                         "token": "", "chunk": SimpleUploadedFile("blob", content)})


def test_uploads_wait_in_their_own_folder_and_are_recorded(client, staff, media):
    from mnvibe.editing.models import Upload

    start_upload(client, "mine.png")
    assert list((media / "pending" / str(staff.pk)).rglob("mine.png"))
    record = Upload.objects.get()
    assert (record.user, record.kind, record.filename) == (staff, "image", "mine.png")


def test_too_many_uploads_in_a_short_time(client, staff, media):
    from mnvibe.core.models import SiteSettings, site_settings

    SiteSettings.objects.filter(pk=site_settings().pk).update(uploads_per_window=2, upload_window_minutes=10)
    assert start_upload(client).status_code == 200
    assert start_upload(client).status_code == 200
    refused = start_upload(client)
    assert refused.status_code == 429 and "Try again in 10 minutes" in refused.json()["error"]
    assert 590 <= int(refused["Retry-After"]) <= 600
    # Others aren't affected, and removing is never limited.
    other = User.objects.create_user("other", "o@example.com", "pw", is_staff=True, is_superuser=True)
    client.force_login(other)
    assert start_upload(client).status_code == 200


def test_too_much_waiting_unsaved(client, staff, media, settings):
    settings.UPLOAD_PENDING_MAX_FILES = 2
    first = start_upload(client).json()["token"]
    start_upload(client)
    assert "too many uploads waiting" in start_upload(client).json()["error"]
    client.post("/upload/discard", {"token": first})  # Remove frees room
    assert start_upload(client).status_code == 200
    settings.UPLOAD_PENDING_MAX_FILES = 100
    settings.UPLOAD_PENDING_MAX_BYTES = 10
    assert start_upload(client).status_code == 429


def test_make_waveforms_queues_only_missing_ones(media, django_capture_on_commit_callbacks):
    from io import StringIO

    from django.core.management import call_command

    name = default_storage.save("2026-12/set.wav", ContentFile(tone()))
    with django_capture_on_commit_callbacks(execute=True):
        Release.objects.create(title="Set", audio_file=name, status=Status.PUBLISHED)  # drawn on save
    out = StringIO()
    call_command("make_waveforms", stdout=out)
    assert out.getvalue().strip() == "No missing waveforms."

    default_storage.delete(f"waveforms/{name}.json")
    Release.objects.create(title="Gone", audio_file="2026-12/gone.mp3", status=Status.PUBLISHED)
    out = StringIO()
    call_command("make_waveforms", stdout=out)
    assert "Queued 1 missing waveform for the worker." in out.getvalue()
    assert "1 audio file(s) without a waveform aren't on this server" in out.getvalue()
    assert default_storage.exists(f"waveforms/{name}.json")  # the worker (run at once here) drew it
