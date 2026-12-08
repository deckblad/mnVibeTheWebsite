"""Each item's one owner, and un-publishing."""

import re

import pytest

from mnvibe.accounts import roles
from mnvibe.accounts.models import Membership
from mnvibe.core.models import Status
from mnvibe.directory.models import Artist
from mnvibe.moderation.models import Submission

from .helpers import artist_data, member, on_team

pytestmark = pytest.mark.django_db


@pytest.fixture
def people():
    return {
        "ann": member("ann", roles.USER),
        "bob": member("bob", roles.USER),
        "tia": member("tia", roles.USER, roles.TRUSTED),
        "mod": member("mod", roles.USER, roles.MODERATOR),
        "boss": member("boss", is_superuser=True, is_staff=True),
    }


def artist(title="Night Shift", status=Status.PUBLISHED):
    return Artist.objects.create(title=title, status=status, index_letter=title[0])


# --- One owner --------------------------------------------------------------
def test_whoever_adds_an_item_owns_it_and_only_they_edit_it(client, people):
    client.force_login(people["ann"])
    client.post("/artist/add", artist_data())
    act = Artist.objects.get()
    assert [m.user for m in Membership.objects.all()] == [people["ann"]]
    assert client.get(f"/artist/{act.slug}/edit").status_code == 200
    client.force_login(people["bob"])
    assert client.get(f"/artist/{act.slug}/edit").status_code == 403


def test_an_item_has_one_owner_at_most(people):
    from django.db import IntegrityError, transaction

    act = artist()
    on_team(people["ann"], act)
    with pytest.raises(IntegrityError), transaction.atomic():
        on_team(people["bob"], act)


def test_owner_shows_on_the_edit_page_for_moderators_and_admins(client, people):
    act = artist()
    on_team(people["ann"], act)
    edit_url = f"/artist/{act.slug}/edit"
    for name in ("mod", "boss"):
        client.force_login(people[name])
        page = client.get(edit_url).content.decode()
        assert "<legend>Owner</legend>" in page and "<p>ann</p>" in page, name
    client.force_login(people["ann"])
    assert "<legend>Owner</legend>" not in client.get(edit_url).content.decode()
    assert client.get(f"/artist/{act.slug}/authors").status_code == 404
    assert client.get("/account/invites").status_code == 404


# --- Un-publishing ------------------------------------------------------------
def edit_data(act, **extra):
    from .helpers import artist_data

    return artist_data(**{"title": act.title, "slug": act.slug, **extra})


def test_owner_unpublishes_on_the_edit_form(client, people):
    act = artist()
    on_team(people["ann"], act)
    client.force_login(people["ann"])
    form = client.get(f"/artist/{act.slug}/edit").content.decode()
    options = re.findall(r'<option value="(\w+)"', form.split('name="status"')[1].split("</select>")[0])
    assert options == ["published", "draft"]
    client.post(f"/artist/{act.slug}/edit", edit_data(act, status="draft"))
    act.refresh_from_db()
    assert act.status == Status.DRAFT  # straight away, not held for review
    assert not Submission.objects.filter(state="pending").exists()
    client.logout()
    assert client.get(act.get_absolute_url()).status_code == 404

    # A User publishing it again: it waits for review.
    client.force_login(people["ann"])
    client.post(f"/artist/{act.slug}/edit", edit_data(act, status="published"))
    act.refresh_from_db()
    assert act.status == Status.PENDING and Submission.objects.filter(state="pending").count() == 1


def test_trusted_owner_publishes_again_straight_away(client, people):
    act = artist(status=Status.DRAFT)
    on_team(people["tia"], act)
    client.force_login(people["tia"])
    client.post(f"/artist/{act.slug}/edit", edit_data(act, status="published"))
    act.refresh_from_db()
    assert act.status == Status.PUBLISHED


def test_owner_status_box_left_out_keeps_the_status(client, people):
    """Changes saved without the status box (say, before owners had it)
    reopen and save without a "required" error, and the status stays."""
    act = artist()
    on_team(people["ann"], act)
    client.force_login(people["ann"])
    page = client.post(f"/artist/{act.slug}/edit", edit_data(act, body="<p>New.</p>"), follow=True).content.decode()
    assert "This field is required." not in page
    act.refresh_from_db()
    assert act.status == Status.PUBLISHED and Submission.objects.filter(state="pending").count() == 1  # held
    assert "This field is required." not in client.get(f"/artist/{act.slug}/edit").content.decode()
