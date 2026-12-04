"""The shared editing forms: who may use them, and that saving works."""

import pytest

from mnvibe.accounts.models import User
from mnvibe.core.models import Genre, Status
from mnvibe.directory.models import Artist, Promoter, Venue
from mnvibe.events.models import Event
from mnvibe.legacy.models import LegacyPath
from mnvibe.releases.models import Release

pytestmark = pytest.mark.django_db
PUBLISHED = Status.PUBLISHED


@pytest.fixture
def staff(client):
    user = User.objects.create_user("boss", "boss@example.com", "pw", is_staff=True)
    client.force_login(user)
    return user


@pytest.fixture
def things():
    return {
        "venue": Venue.objects.create(title="Black Hart", status=PUBLISHED),
        "dj": Artist.objects.create(title="DJ Blue Funk", status=PUBLISHED),
        "mc": Artist.objects.create(title="MC Two", status=PUBLISHED),
        "promoter": Promoter.objects.create(title="Jumpsuit", status=PUBLISHED),
        "techno": Genre.objects.create(name="Techno"),
    }


def management(prefix, total=0, initial=0):
    return {f"{prefix}-TOTAL_FORMS": total, f"{prefix}-INITIAL_FORMS": initial,
            f"{prefix}-MIN_NUM_FORMS": 0, f"{prefix}-MAX_NUM_FORMS": 1000}


def show_data(things, **extra):
    data = {
        "title": "Next Party", "starts_at": "2027-01-09T22:00", "duration_hours": "5",
        "venue": things["venue"].pk, "genres": [things["techno"].pk], "price": "15",
        "status": PUBLISHED, "slug": "",
        **management("lineup", 2), **management("presenters", 1), **management("links", 1),
        "lineup-0-artist": "mc two", "lineup-0-order": "2",
        "lineup-1-artist": "DJ Blue Funk", "lineup-1-order": "1",
        "presenters-0-kind": "promoter", "presenters-0-name": "Jumpsuit",
        "links-0-url": "https://example.com/party",
    }
    data.update(extra)
    return data


def test_anonymous_is_sent_to_login(client):
    response = client.get("/show/add")
    assert response.status_code == 302 and response["Location"].startswith("/accounts/login/")


def test_members_cannot_edit_or_delete_yet(client, things):
    client.force_login(User.objects.create_user("member", "m@example.com", "pw"))
    assert client.get("/show/add").status_code == 403
    assert client.get(f"/artist/{things['dj'].slug}/edit").status_code == 403
    assert client.post(f"/artist/{things['dj'].slug}/delete").status_code == 403
    assert Artist.objects.filter(pk=things["dj"].pk).exists()


def test_add_show_with_lineup_presenter_and_link(client, staff, things):
    response = client.post("/show/add", show_data(things))
    event = Event.objects.get(title="Next Party")
    assert response.status_code == 302 and response["Location"] == event.get_absolute_url()
    assert event.created_by == staff and event.status == PUBLISHED
    assert event.ends_at - event.starts_at == __import__("datetime").timedelta(hours=5)
    assert [s.artist.title for s in event.lineup.all()] == ["DJ Blue Funk", "MC Two"]  # by order
    assert [s.order for s in event.lineup.all()] == [1, 2]
    assert event.presenters.get().promoter == things["promoter"]
    assert event.links.get().url == "https://example.com/party"
    assert list(event.genres.all()) == [things["techno"]]


def test_unknown_artist_is_an_error_not_a_save(client, staff, things):
    response = client.post("/show/add", show_data(things, **{"lineup-0-artist": "Nobody Known"}))
    assert response.status_code == 200
    assert "No artist called" in response.content.decode()
    assert not Event.objects.filter(title="Next Party").exists()


def test_end_and_length_together_is_an_error(client, staff, things):
    response = client.post("/show/add", show_data(things, ends_at="2027-01-10T03:00"))
    assert "not both" in response.content.decode()


def test_rich_text_is_sanitized(client, staff, things):
    client.post("/show/add", show_data(things, body='<p onclick="x()">Hi<script>bad()</script></p>'))
    assert Event.objects.get(title="Next Party").body == "<p>Hi</p>"


def test_changing_the_address_keeps_the_old_one_working(client, staff, things):
    artist = things["dj"]
    old = artist.get_absolute_url()
    data = {"title": artist.title, "sort_name": artist.sort_name, "status": PUBLISHED,
            "slug": "blue-funk", **management("links")}
    assert client.post(f"/artist/{artist.slug}/edit", data).status_code == 302
    assert LegacyPath.objects.get(path=old).target == "/artist/blue-funk"
    assert client.get(old)["Location"] == "/artist/blue-funk"


def test_reserved_slug_is_refused(client, staff, things):
    data = {"title": "Add", "sort_name": "", "status": PUBLISHED, "slug": "add", **management("links")}
    response = client.post(f"/artist/{things['dj'].slug}/edit", data)
    assert "reserved" in response.content.decode()


def test_drafts_are_previewed_by_staff_only(client, staff, things):
    draft = Artist.objects.create(title="Secret Act", status=Status.DRAFT)
    page = client.get(draft.get_absolute_url())
    assert page.status_code == 200 and "Only staff can see this page" in page.content.decode()
    client.logout()
    assert client.get(draft.get_absolute_url()).status_code == 404


def test_edit_link_only_for_editors(client, staff, things):
    url = things["dj"].get_absolute_url()
    assert f'href="/artist/{things["dj"].slug}/edit"' in client.get(url).content.decode()
    client.logout()
    assert "/edit" not in client.get(url).content.decode()


def test_delete_blocked_while_in_use(client, staff, things):
    client.post("/show/add", show_data(things))
    response = client.post(f"/artist/{things['dj'].slug}/delete")
    assert response.status_code == 200 and "Next Party" in response.content.decode()
    assert Artist.objects.filter(pk=things["dj"].pk).exists()


def test_delete(client, staff, things):
    response = client.post(f"/artist/{things['mc'].slug}/delete")
    assert response.status_code == 302 and response["Location"] == "/artists"
    assert not Artist.objects.filter(pk=things["mc"].pk).exists()


def test_recording_player_link_is_checked(client, staff):
    data = {"kind": "performance", "title": "Live Set", "status": PUBLISHED, "slug": "",
            "embed_url": "https://example.com/not-a-player", **management("credits"), **management("links")}
    assert "be played here" in client.post("/audio/add", data).content.decode()
    data["embed_url"] = "https://soundcloud.com/someone/live-set"
    assert client.post("/audio/add", data).status_code == 302
    assert Release.objects.get(title="Live Set").embed_url.startswith("https://w.soundcloud.com/player/")


def test_back_office_sends_content_to_the_shared_form(client, staff, things):
    staff.is_superuser = True
    staff.save()
    response = client.get(f"/admin/directory/artist/{things['dj'].pk}/change/")
    assert response["Location"] == f"/artist/{things['dj'].slug}/edit"
