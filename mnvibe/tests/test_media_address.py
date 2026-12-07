"""Performances and Releases live at /media/<slug> (they can be video too); the old /audio/ addresses
redirect there, and uploaded files are served from /files/."""

import pytest
from django.conf import settings

from mnvibe.core.models import Status
from mnvibe.legacy.importer import clean_legacy_body
from mnvibe.legacy.management.commands.check_urls import _by_design
from mnvibe.releases.models import Release

pytestmark = pytest.mark.django_db


def test_media_pages_and_old_audio_addresses(client):
    mix = Release.objects.create(title="Old Mix", status=Status.PUBLISHED, legacy_nid=6)
    assert mix.get_absolute_url() == "/media/old-mix" and mix.edit_url == "/media/old-mix/edit"
    assert client.get("/media/old-mix").status_code == 200
    old = client.get("/audio/old-mix?t=1")
    assert old.status_code == 301 and old["Location"] == "/media/old-mix?t=1"
    assert client.get("/audio/never-was").status_code == 301  # then the ordinary 404 at /media/
    assert client.get("/media/never-was").status_code == 404


def test_editing_media(client, staff):
    page = client.get("/media/add").content.decode()
    assert "<h1>Add Media</h1>" in page
    mix = Release.objects.create(title="Old Mix", status=Status.PUBLISHED)
    assert "<h1>Edit media: Old Mix</h1>" in client.get("/media/old-mix/edit").content.decode()
    assert '<a href="/media/add">Media</a>' in client.get("/account/").content.decode()
    client.post("/media/old-mix/delete")
    assert not Release.objects.filter(pk=mix.pk).exists()


def test_uploaded_files_are_under_files():
    assert settings.MEDIA_URL == "/files/"
    assert Release(cover="2026-12/a.jpg").cover.url == "/files/2026-12/a.jpg"


def test_imported_pictures_point_to_files():
    body = ('<p><img src="/sites/default/files/inline-images/a.gif"></p>'
            '<p><img src="https://www.mnvibe.com/sites/default/files/b.jpg"></p>')
    cleaned = clean_legacy_body(body)
    assert 'src="/files/inline-images/a.gif"' in cleaned and 'src="/files/b.jpg"' in cleaned
    assert "sites/default" not in cleaned


def test_check_urls_counts_planned_moves():
    assert _by_design("/audio/x", "/media/x") == "audio → media"
    assert _by_design("/event/x", "/show/x") == "event → show"
    assert _by_design("/artist/x", "/artist/y") == "redirected"


def test_performances_list_and_the_old_mixes_address(client):
    from mnvibe.legacy.models import LegacyPath

    Release.objects.create(title="Deep Mix", kind=Release.Kind.PERFORMANCE, status=Status.PUBLISHED)
    LegacyPath.objects.create(path="/mixes", target="/performances")  # made by the importer
    page = client.get("/performances").content.decode()
    assert "Deep Mix" in page and '<a href="/performances" aria-current="page">Performances</a>' in page
    assert '<a href="/performances" aria-current="true">Performances</a>' in client.get("/media/deep-mix").content.decode()
    old = client.get("/mixes?genre=techno&page=2")
    assert old.status_code == 301 and old["Location"] == "/performances?genre=techno&page=2"
    assert _by_design("/mixes", "/performances") == "mixes → performances"
