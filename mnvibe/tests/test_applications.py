"""Applying to be a Contributor: Account -> Content's Apply, the Application case it opens and its decision,
the emails, and the migration that split the old roles. Other cases are in test_cases."""

from importlib import import_module

import pytest
from django.apps import apps

from mnvibe.accounts import roles
from mnvibe.accounts.models import Notifications, User
from mnvibe.articles.models import Article
from mnvibe.cases import actions
from mnvibe.cases.models import Case
from mnvibe.core import permissions
from mnvibe.core.models import Genre
from mnvibe.directory.models import Artist

from .helpers import member

pytestmark = pytest.mark.django_db

ANSWERS = {"wants_to_post": "Our weekly shows.", "guidelines": "on"}


def applied(person, text="My mixes."):
    return actions.open_case(person, person, Case.Kind.APPLICATION, "Application to post", text)


def mod():
    return member("mod", roles.USER, roles.MODERATOR)


def fresh(person):
    return User.objects.get(pk=person.pk)


def decide(client, case, decision, body=""):
    return client.post(f"/help/cases/{case.pk}", {"decision": decision, "body": body}, follow=True)


# --- Who may do what -----------------------------------------------------
def test_users_apply_contributors_post_and_writers_write():
    ann, con, wes = member("ann", roles.USER), member("con", roles.USER, roles.CONTRIBUTOR), member("wes", roles.USER, roles.WRITER)
    assert permissions.can_apply(ann) and not permissions.can_submit(ann) and not permissions.can_add(ann, Artist)
    assert permissions.can_add(con, Artist) and not permissions.can_add(con, Article)
    assert not permissions.publishes_directly(con) and not permissions.can_apply(con)
    assert permissions.can_add(wes, Article) and permissions.publishes_directly(wes)
    assert not permissions.can_add(wes, Artist) and not permissions.can_add(wes, Genre)
    assert not permissions.can_apply(member("blocked")) and not permissions.can_apply(mod())


# --- Applying ------------------------------------------------------------
def test_users_apply_from_the_content_tab(client):
    client.force_login(member("ann", roles.USER))
    page = client.get("/account/").content.decode()
    tabs = page.split('aria-label="Account settings"')[1].split("</nav>")[0]
    assert '<a href="/account/" aria-current="page">Content</a>' in tabs
    assert "Apply to Post" not in tabs and "My Rejected Content" not in tabs
    assert '<a class="button" href="/account/apply">Apply</a>' in page
    assert client.get("/account/rejected")["Location"] == "/account/"
    assert client.get("/show/add")["Location"] == "/account/apply"
    page = client.get("/account/apply").content.decode()
    assert '<a href="/account/" aria-current="page">Content</a>' in page
    assert page.index('id="guidelines-title">Submission Guidelines</h4>') < page.index("<h3>General</h3>") < page.index('name="guidelines"')

    client.force_login(member("con", roles.USER, roles.CONTRIBUTOR))
    assert client.get("/account/apply")["Location"] == "/account/"
    assert "/account/apply" not in client.get("/account/").content.decode()
    client.force_login(member("blocked"))
    assert client.get("/account/apply").status_code == 403
    assert client.get("/account/").status_code == 200


def test_applying_needs_every_answer_and_opens_one_case(client):
    ann = member("ann", roles.USER)
    client.force_login(ann)
    for missing in ("wants_to_post", "guidelines"):
        page = client.post("/account/apply", {k: v for k, v in ANSWERS.items() if k != missing})
        assert page.status_code == 200 and "Nothing was sent yet." in page.content.decode()
    assert not Case.objects.exists()
    response = client.post("/account/apply", ANSWERS)
    case = Case.objects.get()
    assert response["Location"] == f"/help/cases/{case.pk}"
    assert (case.member, case.kind, case.state, case.messages.get().body) == (ann, "application", "new", "Our weekly shows.")
    assert fresh(ann).guidelines_accepted_at is not None
    assert client.get("/account/apply")["Location"] == f"/help/cases/{case.pk}"  # one at a time
    client.post("/account/apply", ANSWERS)
    assert Case.objects.count() == 1
    page = client.get("/account/").content.decode()
    assert f'<a href="/help/cases/{case.pk}">Your application</a>: New' in page and "/account/apply" not in page


# --- Deciding ------------------------------------------------------------
def test_moderators_and_admins_decide_applications(client):
    case = applied(member("ann", roles.USER))
    client.force_login(member("tia", roles.USER, roles.CONTRIBUTOR, roles.TRUSTED))
    assert client.get(f"/help/cases/{case.pk}").status_code == 404
    assert client.post(f"/help/cases/{case.pk}", {"decision": "approve"}).status_code == 404
    for person in (mod(), member("boss", is_superuser=True)):
        client.force_login(person)
        page = client.get("/help/cases").content.decode()
        assert f'/help/cases/{case.pk}">Application to post</a>' in page
        assert "My mixes." in client.get(f"/help/cases/{case.pk}").content.decode()


def test_approving_makes_a_contributor(client):
    ann, reviewer = member("ann", roles.USER), mod()
    case = applied(ann)
    client.force_login(reviewer)
    assert "Approved." in decide(client, case, "approve").content.decode()
    case.refresh_from_db()
    assert (case.state, case.approval, case.decided_by) == ("closed", "approved", reviewer)
    assert roles.listed(fresh(ann)) == ["User", "Contributor"]
    assert "That case was already decided." in decide(client, case, "approve").content.decode()


def test_a_declined_member_sees_the_note_and_can_apply_again(client):
    ann, reviewer = member("ann", roles.USER), mod()
    case = applied(ann)
    client.force_login(reviewer)
    decide(client, case, "decline", "Add a link.")
    case.refresh_from_db()
    assert (case.state, case.approval) == ("closed", "declined") and roles.listed(fresh(ann)) == ["User"]
    client.force_login(ann)
    page = client.get(f"/help/cases/{case.pk}").content.decode()
    assert "Add a link." in page and "<dd>Declined</dd>" in page
    page = client.get("/account/").content.decode()
    assert "Your last application</a>: Declined" in page and 'href="/account/apply">Apply</a>' in page
    client.post("/account/apply", ANSWERS)
    again = Case.objects.latest("pk")
    client.force_login(reviewer)
    assert f'href="/help/cases/{case.pk}">#{case.pk}</a> (Declined)' in client.get(f"/help/cases/{again.pk}").content.decode()


def test_blocked_members_cant_be_approved(client):
    blocked = member("ann", roles.USER)
    case = applied(blocked)
    roles.take(blocked, roles.USER)
    client.force_login(mod())
    assert "This member is blocked or deactivated" in decide(client, case, "approve").content.decode()
    assert roles.listed(fresh(blocked)) == [] and Case.objects.get().approval == ""


# --- Emails --------------------------------------------------------------
def test_staff_choose_emails_and_applicants_hear_the_decision_unless_turned_off(client, mailoutbox, django_capture_on_commit_callbacks):
    ann, bob, reviewer = member("ann", roles.USER), member("bob", roles.USER), mod()
    member("quiet", roles.USER, roles.MODERATOR)
    Notifications.objects.create(user=reviewer, cases=Notifications.Queue.EACH)
    cat = member("cat", roles.USER)
    Notifications.objects.create(user=cat)  # (Role change starts off)
    for applicant in (ann, bob):
        Notifications.objects.create(user=applicant, role_changes=True)
    with django_capture_on_commit_callbacks(execute=True):
        client.force_login(ann)
        client.post("/account/apply", ANSWERS)
    assert [m.to for m in mailoutbox] == [["mod@example.com"]] and "Our weekly shows." in mailoutbox[0].body

    client.force_login(reviewer)
    waiting = [Case.objects.get(), applied(bob), applied(cat)]  # (outside the capture: no new-case emails)
    with django_capture_on_commit_callbacks(execute=True):
        for case in waiting:
            decide(client, case, "decline", "Why?")
    declined = mailoutbox[1:]
    assert [m.to for m in declined] == [["ann@example.com"], ["bob@example.com"]]
    assert all("Why?" in m.body and m.subject.endswith("Application declined") for m in declined)
    again = applied(ann)
    with django_capture_on_commit_callbacks(execute=True):
        decide(client, again, "approve")
    # One email, not a "Role change" one as well.
    assert len(mailoutbox) == 4 and mailoutbox[3].subject.endswith("Application approved")


# --- The old roles -------------------------------------------------------
def test_the_migration_keeps_what_everyone_could_do(mailoutbox):
    old = {"use": ("User",), "tru": ("User", "Trusted"), "con": ("User", "Contributor"), "mod": ("User", "Moderator"), "blocked": ()}
    people = {name: member(name, *held) for name, held in old.items()}
    import_module("mnvibe.accounts.migrations.0018_writer_role").split(apps, None)
    assert {name: roles.listed(fresh(person)) for name, person in people.items()} == {
        "use": ["User", "Contributor"], "tru": ["User", "Contributor", "Trusted"],
        "con": ["User", "Contributor", "Writer"], "mod": ["User", "Contributor", "Moderator"], "blocked": []}
