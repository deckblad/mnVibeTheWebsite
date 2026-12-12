"""Duplicates on save (editing/duplicates.py): artists, promoters, labels and venues can't share a name; shows on
the same day and media with the same name ask first, with OK and Cancel."""

from datetime import datetime

import pytest
from django.utils import timezone

from mnvibe.core.models import Status
from mnvibe.directory.models import Artist, Venue
from mnvibe.editing import duplicates
from mnvibe.events.models import Event
from mnvibe.releases.models import Release

from .helpers import artist_data, member, png
from .test_editing import management, show_data

pytestmark = pytest.mark.django_db
PUBLISHED = Status.PUBLISHED


def test_an_artist_with_a_name_taken_is_refused_with_a_toast_listing_it(client, staff):
    kyle = Artist.objects.create(title="Kyle King", index_letter="K", status=PUBLISHED)
    data = artist_data(title="  kyle   KING ", index_letter="K", status=PUBLISHED, slug="", **management("links"))
    page = client.post("/artist/add", data).content.decode()
    assert Artist.objects.count() == 1 and "This artist already exists." in page
    assert f'<a href="{kyle.get_absolute_url()}" target="_blank" rel="noopener">Kyle King</a>' in page


def test_items_already_sharing_a_name_can_still_be_edited_but_not_renamed_to_another():
    from mnvibe.editing.forms import ArtistForm

    one, _ = (Artist.objects.create(title="Twin", index_letter="T", status=PUBLISHED) for _ in range(2))
    Artist.objects.create(title="Other", index_letter="O", status=PUBLISHED)
    data = {"title": "Twin", "index_letter": "T", "status": PUBLISHED, "slug": one.slug, "body": "", "image_alt": ""}
    assert "title" not in ArtistForm(data, instance=one, user=member("ann")).errors
    renamed = ArtistForm({**data, "title": "other"}, instance=one, user=member("bea"))
    assert renamed.errors["title"] == ["This artist already exists."]


def test_rejected_and_archived_ones_dont_count():
    Venue.objects.create(title="Black Hart", index_letter="B", status=Status.REJECTED)
    Venue.objects.create(title="Black Hart", index_letter="B", status=Status.ARCHIVED)
    assert duplicates.others(Venue, "black hart") == []


def test_shows_match_by_name_and_day_media_by_name():
    day = timezone.make_aware(datetime(2027, 1, 9, 22))
    show = Event.objects.create(title="Next Party", starts_at=day, status=PUBLISHED)
    assert duplicates.others(Event, "next party", day=day.date()) == [show]
    assert duplicates.others(Event, "next party", day=datetime(2027, 1, 16).date()) == []
    ep = Release.objects.create(title="Liquid Sun", kind="release", status=PUBLISHED)
    assert duplicates.others(Release, "LIQUID SUN") == [ep]


def test_a_show_like_another_asks_first_then_saves_on_ok(client, staff, things, media):
    Event.objects.create(title="Next Party", starts_at=timezone.make_aware(datetime(2027, 1, 9, 20)), status=PUBLISHED)
    data = show_data(things, flyer=png(), flyer_alt="x")
    page = client.post("/show/add", data).content.decode()
    assert "A show with this name on this day already exists." in page and Event.objects.count() == 1
    assert 'form="edit-form" name="warnings_ok" value="1" data-toast-close>OK</button>' in page
    assert ">Cancel</button>" in page and 'id="edit-form"' in page and "Nothing was saved yet" not in page
    client.post("/show/add", {**show_data(things, flyer=png(), flyer_alt="x"), duplicates.CONFIRMED: "1"})
    assert Event.objects.filter(title="Next Party").count() == 2


def test_items_waiting_for_review_are_named_without_a_link():
    hidden = Artist.objects.create(title="Quiet One", index_letter="Q", status=Status.PENDING)
    html = duplicates.refused("artist", [hidden], member("ann"))
    assert "<li>Quiet One (waiting for review)</li>" in html and "<a " not in html
