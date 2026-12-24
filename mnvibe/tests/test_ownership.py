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
        "ann": member("ann", roles.USER, roles.CONTRIBUTOR),
        "bob": member("bob", roles.USER, roles.CONTRIBUTOR),
        "tia": member("tia", roles.USER, roles.CONTRIBUTOR, roles.TRUSTED),
        "mod": member("mod", roles.USER, roles.CONTRIBUTOR, roles.MODERATOR),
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
        assert "<legend>Owner</legend>" in page and 'name="owner" value="ann"' in page, name
    client.force_login(people["ann"])
    assert "<legend>Owner</legend>" not in client.get(edit_url).content.decode()
    assert client.get(f"/artist/{act.slug}/authors").status_code == 404
    assert client.get("/account/invites").status_code == 404


def owners(item):
    return [m.user.username for m in item.memberships.all()]


def test_moderators_and_admins_give_an_item_to_another_member(client, people):
    act = artist()
    on_team(people["ann"], act)
    client.force_login(people["mod"])
    client.post(f"/artist/{act.slug}/edit", edit_data(act, status="published", owner="bob"))
    assert owners(act) == ["bob"]
    client.force_login(people["boss"])
    client.post(f"/artist/{act.slug}/edit", edit_data(act, status="published", owner="tia"))
    assert owners(act) == ["tia"]


def test_the_new_owner_gets_a_closed_unread_ownership_case(client, people):
    from mnvibe.cases.models import Case

    act = artist()
    on_team(people["ann"], act)
    client.force_login(people["mod"])
    client.post(f"/artist/{act.slug}/edit", edit_data(act, status="published", owner="bob"))
    case = Case.objects.get()
    assert (case.member, case.opened_by, case.kind, case.state, case.approval, case.item) == (
        people["bob"], people["mod"], "ownership", "closed", "approved", act)
    assert case.unread_by_member() and not case.unread_by_staff()
    assert case.messages.get().body == (f"You have been granted ownership and editing rights to "
                                        f"[Artist: Night Shift]({act.get_absolute_url()}).")
    client.post(f"/artist/{act.slug}/edit", edit_data(act, status="published", owner="bob"))  # unchanged
    client.post(f"/artist/{act.slug}/edit", edit_data(act, status="published", owner="mod"))  # to themselves
    assert Case.objects.count() == 1
    client.force_login(people["bob"])
    assert ">Cases (1)</a>" in client.get("/help").content.decode()  # unread
    page = client.get(f"/help/cases/{case.pk}").content.decode()
    assert f'About: <a href="{act.get_absolute_url()}">Night Shift</a>' in page and "<dd>Ownership</dd>" in page
    assert f'editing rights to <a href="{act.get_absolute_url()}">Artist: Night Shift</a>.' in page


def test_case_messages_link_only_pages_on_the_site():
    from mnvibe.core.templatetags.mnvibe import case_plain, case_text

    assert str(case_text("See [Night <b>](/artist/x).\nThanks")) == (
        '<p>See <a href="/artist/x">Night &lt;b&gt;</a>.<br>Thanks</p>')
    assert "<a" not in str(case_text("[evil](https://example.com)")) and "<a" not in str(case_text("[x](javascript:1)"))
    assert case_plain("See [Night Shift](/artist/x).", "https://mnvibe.com") == (
        "See Night Shift (https://mnvibe.com/artist/x).")


def test_only_admins_leave_an_item_with_nobody(client, people):
    act = artist()
    on_team(people["ann"], act)
    client.force_login(people["mod"])
    page = client.post(f"/artist/{act.slug}/edit", edit_data(act, status="published", owner="")).content.decode()
    assert "Nothing was saved yet" in page
    assert owners(act) == ["ann"]
    client.force_login(people["boss"])
    client.post(f"/artist/{act.slug}/edit", edit_data(act, status="published", owner=""))
    assert owners(act) == []


def test_a_moderator_gives_an_item_to_an_admin_and_loses_it(client, people):
    act = artist()
    on_team(people["ann"], act)
    client.force_login(people["mod"])
    client.post(f"/artist/{act.slug}/edit", edit_data(act, status="published", owner="boss"))
    assert owners(act) == ["boss"]
    assert client.get(f"/artist/{act.slug}/edit").status_code == 403


def test_owner_box_takes_a_display_name_or_the_suggestion(client, people):
    people["bob"].display_name = "Bob Ross"
    people["bob"].save()
    act = artist()
    on_team(people["ann"], act)
    client.force_login(people["boss"])
    page = client.get(f"/artist/{act.slug}/edit").content.decode()
    assert '<option value="Bob Ross (bob)">' in page
    client.post(f"/artist/{act.slug}/edit", edit_data(act, status="published", owner="bob ross"))
    assert owners(act) == ["bob"]
    client.post(f"/artist/{act.slug}/edit", edit_data(act, status="published", owner="Tia (tia)"))
    assert owners(act) == ["tia"]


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
