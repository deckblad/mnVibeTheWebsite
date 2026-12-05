"""Authors (owners and editors), invitations, and un-publishing."""

import re

import pytest

from mnvibe.accounts import roles
from mnvibe.accounts.models import Membership, Notifications, Role
from mnvibe.core.models import Status
from mnvibe.directory.models import Artist
from mnvibe.moderation.models import Submission

from .test_members import member, on_team

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def run_tasks_now(settings):
    settings.TASKS = {"default": {"BACKEND": "django_tasks.backends.immediate.ImmediateBackend"}}


@pytest.fixture
def people():
    return {
        "ann": member("ann", roles.USER),
        "bob": member("bob", roles.USER),
        "tia": member("tia", roles.USER, roles.TRUSTED),
        "tom": member("tom", roles.USER, roles.TRUSTED),
        "mod": member("mod", roles.USER, roles.MODERATOR),
        "boss": member("boss", is_superuser=True, is_staff=True),
    }


def artist(title="Night Shift", status=Status.PUBLISHED):
    return Artist.objects.create(title=title, status=status, index_letter=title[0])


def roles_on(item):
    return {m.user.username: (m.role, m.state) for m in Membership.objects.filter(object_id=item.pk)}


# --- The Authors list ------------------------------------------------------
def test_authors_list_is_on_the_edit_page_for_authors_moderators_and_admins(client, people):
    act = artist()
    on_team(people["ann"], act)
    on_team(people["bob"], act, Role.EDITOR)
    on_team(people["tia"], act, Role.EDITOR)
    edit_url = f"/artist/{act.slug}/edit"
    for name in ("ann", "bob", "mod", "boss"):
        client.force_login(people[name])
        assert "<legend>Authors</legend>" in client.get(edit_url).content.decode(), name
        assert "<legend>Authors</legend>" not in client.get(act.get_absolute_url()).content.decode(), name
    client.force_login(people["boss"])
    page = client.get(edit_url).content.decode()
    assert "<li>ann: Owner</li>" in page and "<li>bob: Editor</li>" in page
    assert f'<a href="/artist/{act.slug}/authors" data-leave>Edit</a>' in page


# --- Invitations ------------------------------------------------------------
def test_owner_invites_member_who_accepts(client, people, mailoutbox, django_capture_on_commit_callbacks):
    act = artist()
    on_team(people["tom"], act)
    Notifications.objects.update_or_create(user=people["bob"], defaults={"invitations": True})
    client.force_login(people["tom"])
    with django_capture_on_commit_callbacks(execute=True):
        client.post(f"/artist/{act.slug}/authors", {"action": "invite", "who": "BOB", "role": "editor"})
    assert roles_on(act)["bob"] == ("editor", "pending")
    assert [m.to for m in mailoutbox] == [["bob@example.com"]] and "Invitation: Night Shift" in mailoutbox[0].subject

    client.force_login(people["bob"])
    tabs = client.get("/account/").content.decode().split('aria-label="Account settings"')[1].split("</nav>")[0]
    assert tabs.index(">Submissions<") < tabs.index(">Rejected (0)<") < tabs.index(">Invites (1)<")
    page = client.get("/account/invites").content.decode()
    invite = Membership.objects.get(user=people["bob"])
    assert ">Night Shift</a></th>" in page and "<td>tom</td>" in page
    client.post("/account/invites", {"membership": invite.pk, "answer": "accept"})
    assert roles_on(act)["bob"] == ("editor", "active")
    assert ">Invites (0)<" in client.get("/account/").content.decode()


def test_invite_emails_are_opt_in_and_a_decline_sticks(client, people, mailoutbox,
                                                     django_capture_on_commit_callbacks):
    act = artist()
    on_team(people["tom"], act)
    client.force_login(people["tom"])
    with django_capture_on_commit_callbacks(execute=True):
        client.post(f"/artist/{act.slug}/authors", {"action": "invite", "who": "bob", "role": "owner"})
    assert mailoutbox == []
    client.force_login(people["bob"])
    client.post("/account/invites", {"membership": Membership.objects.get(user=people["bob"]).pk, "answer": "decline"})
    assert roles_on(act)["bob"] == ("owner", "declined")
    client.force_login(people["tom"])
    assert "bob (bob)" not in client.get(f"/artist/{act.slug}/authors").content.decode()  # not listed
    page = client.post(f"/artist/{act.slug}/authors", {"action": "invite", "who": "bob", "role": "owner"},
                       follow=True).content.decode()
    assert "declined an invitation to this page" in page and roles_on(act)["bob"][1] == "declined"


def test_only_members_who_publish_directly_invite(client, people):
    act = artist()
    on_team(people["ann"], act)  # a User owner
    client.force_login(people["ann"])
    assert "Invite an author" not in client.get(f"/artist/{act.slug}/authors").content.decode()
    client.post(f"/artist/{act.slug}/authors", {"action": "invite", "who": "bob", "role": "editor"})
    assert "bob" not in roles_on(act)


def test_invitations_waiting_are_capped(client, people):
    from mnvibe.core.models import SiteSettings, site_settings

    SiteSettings.objects.filter(pk=site_settings().pk).update(invitations_max=1)
    first, second = artist(), artist("Day Job")
    on_team(people["tom"], first)
    on_team(people["tom"], second)
    client.force_login(people["tom"])
    client.post(f"/artist/{first.slug}/authors", {"action": "invite", "who": "bob", "role": "editor"})
    page = client.post(f"/artist/{second.slug}/authors", {"action": "invite", "who": "ann", "role": "editor"},
                       follow=True).content.decode()
    assert "invitations waiting for an answer" in page and "ann" not in roles_on(second)

def test_only_owners_manage_authors_and_last_owner_stays(client, people):
    act = artist()
    on_team(people["tom"], act)
    on_team(people["tia"], act, Role.EDITOR)
    client.force_login(people["tia"])
    page = client.get(f"/artist/{act.slug}/authors").content.decode()
    assert "Invite an author" not in page and "Stop being an author" in page
    client.post(f"/artist/{act.slug}/authors", {"action": "invite", "who": "ann", "role": "editor"})
    assert "ann" not in roles_on(act)

    client.force_login(people["tom"])
    page = client.post(f"/artist/{act.slug}/authors", {"action": "leave"}, follow=True).content.decode()
    assert "is the only owner" in page and roles_on(act)["tom"] == ("owner", "active")
    client.post(f"/artist/{act.slug}/authors", {"action": "role", "member": people["tom"].pk, "role": "editor"})
    assert roles_on(act)["tom"][0] == "owner"
    # Make Tia an owner too; then Tom can leave.
    client.post(f"/artist/{act.slug}/authors", {"action": "role", "member": people["tia"].pk, "role": "owner"})
    client.post(f"/artist/{act.slug}/authors", {"action": "leave"})
    assert roles_on(act) == {"tia": ("owner", "active")}


def test_editor_can_leave(client, people):
    act = artist()
    on_team(people["tom"], act)
    on_team(people["tia"], act, Role.EDITOR)
    client.force_login(people["tia"])
    client.post(f"/artist/{act.slug}/authors", {"action": "leave"})
    assert "tia" not in roles_on(act)


def test_authors_page_is_private(client, people):
    act = artist()
    on_team(people["ann"], act)
    client.force_login(people["tia"])
    assert client.get(f"/artist/{act.slug}/authors").status_code == 403


# --- Un-publishing ------------------------------------------------------------
def edit_data(act, **extra):
    from .test_members import artist_data

    return artist_data(**{"title": act.title, "slug": act.slug, **extra})


def test_owner_unpublishes_on_the_edit_form(client, people):
    act = artist()
    on_team(people["ann"], act)
    on_team(people["bob"], act, Role.EDITOR)
    client.force_login(people["bob"])  # editors don't get the status box
    assert 'name="status"' not in client.get(f"/artist/{act.slug}/edit").content.decode()
    assert ">Un-publish<" not in client.get(act.get_absolute_url()).content.decode()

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


def test_inviter_hears_accepted_or_declined_if_opted_in(client, people, mailoutbox,
                                                        django_capture_on_commit_callbacks):
    act, other = artist(), artist("Day Job")
    on_team(people["tom"], act)
    on_team(people["tom"], other)
    Notifications.objects.update_or_create(user=people["tom"], defaults={"answers": True})
    client.force_login(people["tom"])
    client.post(f"/artist/{act.slug}/authors", {"action": "invite", "who": "bob", "role": "editor"})
    client.post(f"/artist/{other.slug}/authors", {"action": "invite", "who": "bob", "role": "editor"})
    first, second = Membership.objects.filter(user=people["bob"]).order_by("pk")
    client.force_login(people["bob"])
    with django_capture_on_commit_callbacks(execute=True):
        client.post("/account/invites", {"membership": first.pk, "answer": "accept"})
        client.post("/account/invites", {"membership": second.pk, "answer": "decline"})
    assert [m.subject.split("] ")[1] for m in mailoutbox] == [
        "Invitation accepted: Night Shift", "Invitation declined: Day Job"]
    assert all(m.to == ["tom@example.com"] for m in mailoutbox)


def test_invite_by_display_name_with_suggestions(client, people):
    from mnvibe.accounts.models import User

    User.objects.filter(pk=people["bob"].pk).update(display_name="Bob Example")
    member("bob2", roles.USER, display_name="Bob Example")  # same display name
    act = artist()
    on_team(people["tom"], act)
    client.force_login(people["tom"])
    page = client.get(f"/artist/{act.slug}/authors").content.decode()
    assert '<label for="id_who">Display name</label>' in page and 'list="member-options"' in page

    assert client.get("/members/search", {"q": "b"}).json() == {"members": []}  # two letters first
    names = client.get("/members/search", {"q": "bob ex"}).json()["members"]
    assert names == ["Bob Example (bob)", "Bob Example (bob2)"]
    assert "@" not in str(names)

    page = client.post(f"/artist/{act.slug}/authors", {"action": "invite", "who": "Bob Example", "role": "editor"},
                       follow=True).content.decode()
    assert "More than one member is called" in page and "bob" not in roles_on(act)
    client.post(f"/artist/{act.slug}/authors", {"action": "invite", "who": "Bob Example (bob2)", "role": "editor"})
    assert roles_on(act)["bob2"] == ("editor", "pending")

    client.force_login(people["ann"])  # Users can't invite, so they can't search members either
    assert client.get("/members/search", {"q": "bob"}).status_code == 403


def test_authors_edit_link_only_for_members_who_publish_directly(client, people):
    act = artist()
    on_team(people["ann"], act)  # a User owner
    on_team(people["tia"], act, Role.EDITOR)  # a Trusted editor
    link = f'<a href="/artist/{act.slug}/authors" data-leave>Edit</a>'
    client.force_login(people["ann"])
    page = client.get(f"/artist/{act.slug}/edit").content.decode()
    assert "<legend>Authors</legend>" in page and link not in page
    client.force_login(people["tia"])
    assert link in client.get(f"/artist/{act.slug}/edit").content.decode()



def test_users_only_see_the_authors_list(client, people):
    act = artist()
    on_team(people["ann"], act)  # a User owner
    on_team(people["bob"], act, Role.EDITOR)  # a User editor
    for name in ("ann", "bob"):
        client.force_login(people[name])
        page = client.get(f"/artist/{act.slug}/authors").content.decode()
        assert "ann (ann)" in page and "bob (bob)" in page
        assert "Change role" not in page and "Invite an author" not in page and "Stop being an author" not in page
    client.post(f"/artist/{act.slug}/authors", {"action": "leave"})
    client.force_login(people["ann"])
    client.post(f"/artist/{act.slug}/authors", {"action": "remove", "member": people["bob"].pk})
    assert set(roles_on(act)) == {"ann", "bob"}
