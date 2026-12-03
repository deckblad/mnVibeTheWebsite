"""Thumbnails and audio players."""

from io import BytesIO

import pytest
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from PIL import Image

from mnvibe.core import thumbnails
from mnvibe.core.models import Status
from mnvibe.directory.models import Artist
from mnvibe.releases.models import Release

pytestmark = pytest.mark.django_db


@pytest.fixture
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    settings.TASKS = {"default": {"BACKEND": "django_tasks.backends.immediate.ImmediateBackend"}}
    return tmp_path


def save_image(name, size=(2000, 1000), mode="RGB", fmt="JPEG", color="purple"):
    buffer = BytesIO()
    Image.new(mode, size, color).save(buffer, fmt)
    return default_storage.save(name, ContentFile(buffer.getvalue()))


def test_make_creates_each_size_once(media):
    name = save_image("2026-12/flyer.jpg")
    made = thumbnails.make(name)
    assert sorted(made) == sorted(thumbnails.thumb_name(name, s) for s in thumbnails.SIZES)
    with default_storage.open(thumbnails.thumb_name(name, "small")) as f:
        assert Image.open(f).size == (300, 150)
    assert thumbnails.make(name) == []  # nothing left to do


def test_small_images_are_not_enlarged_and_keep_transparency(media):
    name = save_image("2026-12/tiny.png", size=(50, 50), mode="RGBA", fmt="PNG", color=(128, 0, 128, 100))
    thumbnails.make(name)
    with default_storage.open(thumbnails.thumb_name(name, "large")) as f:
        image = Image.open(f)
        assert image.size == (50, 50) and image.mode == "RGBA"


def test_missing_original_is_skipped(media):
    assert thumbnails.make("2026-12/not-there.jpg") == []


def test_saving_an_item_queues_thumbnails(media, django_capture_on_commit_callbacks):
    name = save_image("2026-12/artist.jpg")
    with django_capture_on_commit_callbacks(execute=True):
        Artist.objects.create(title="Someone", status=Status.PUBLISHED, image=name)
    assert default_storage.exists(thumbnails.thumb_name(name, "icon"))


def test_url_falls_back_to_original_until_copy_exists(media):
    name = save_image("2026-12/later.jpg")
    artist = Artist.objects.create(title="Later", image=name)  # no on_commit run: no copies yet
    assert thumbnails.url(artist.image, "small") == artist.image.url
    thumbnails.make(name)
    assert thumbnails.url(artist.image, "small").endswith("thumbs/300/2026-12/later.jpg.webp")


def test_release_save_normalizes_pasted_embeds():
    release = Release.objects.create(title="Mix", kind=Release.Kind.PERFORMANCE,
                                     embed_url='<iframe src="https://www.youtube.com/embed/abc"></iframe>')
    assert release.embed_url == "https://www.youtube.com/embed/abc"
    release.embed_url = "https://soundcloud.com/someone/a-mix"
    release.save()
    assert release.embed_url.startswith("https://w.soundcloud.com/player/?url=https%3A//soundcloud.com/someone/a-mix")


def test_unknown_embed_with_bad_scheme_is_not_linked(client):
    release = Release.objects.create(title="Bad", status=Status.PUBLISHED, kind=Release.Kind.RELEASE,
                                     embed_url="javascript:alert(1)")
    html = client.get(release.get_absolute_url()).content.decode()
    assert "javascript:" not in html and "<iframe" not in html
