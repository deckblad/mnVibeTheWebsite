"""Recording players: pasted links and embed codes become the provider's
player; unknown sites and bad links are never embedded."""

import pytest

from mnvibe.core.models import Status
from mnvibe.releases.models import Release

from .test_editing import management

pytestmark = pytest.mark.django_db
PUBLISHED = Status.PUBLISHED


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


def test_recording_player_link_is_checked(client, staff):
    data = {"kind": "performance", "title": "Live Set", "status": PUBLISHED, "slug": "",
            "embed_url": "https://example.com/not-a-player", **management("credits"), **management("links")}
    assert "be played here" in client.post("/media/add", data).content.decode()
    data["embed_url"] = "https://soundcloud.com/someone/live-set"
    assert client.post("/media/add", data).status_code == 302
    assert Release.objects.get(title="Live Set").embed_url.startswith("https://w.soundcloud.com/player/")


def test_player_embeds_only_known_hosts(client):
    mix = Release.objects.create(title="Deep Mix", kind=Release.Kind.PERFORMANCE, status=PUBLISHED,
                                 embed_url="https://soundcloud.com/someone/deep-mix")
    assert 'src="https://w.soundcloud.com/player/?url=' in client.get(mix.get_absolute_url()).content.decode()
    Release.objects.filter(pk=mix.pk).update(embed_url="https://evil.example/page")
    html = client.get(mix.get_absolute_url()).content.decode()
    assert "<iframe" not in html and "https://evil.example/page" in html
