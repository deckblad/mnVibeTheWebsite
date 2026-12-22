"""Applying to be a Contributor: the Apply to Post tab, /moderation/applications, the emails, and the
migration that split the old roles."""

from importlib import import_module

import pytest
from django.apps import apps
from django.utils import timezone

from mnvibe.accounts import roles
from mnvibe.accounts.models import Application, Notifications, User
from mnvibe.articles.models import Article
from mnvibe.core import permissions
from mnvibe.core.models import Genre
from mnvibe.directory.models import Artist
from mnvibe.moderation import notify

from .helpers import member

pytestmark = pytest.mark.django_db

ANSWERS = {"wants_to_post": "Our weekly shows.", "guidelines": "on"}


def applied(person, **extra):
    return Application.objects.create(user=person, wants_to_post="My mixes.", **extra)


def mod():
    return member("mod", roles.USER, roles.MODERATOR)


def fresh(person):
    return User.objects.get(pk=person.pk)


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
def test_users_have_an_apply_tab_in_place_of_content(client):
    client.force_login(member("ann", roles.USER))
    assert client.get("/account/")["Location"] == "/account/apply"
    assert client.get("/show/add")["Location"] == "/account/apply"
    page = client.get("/account/apply").content.decode()
    assert '<a href="/account/apply" aria-current="page">Apply to Post</a>' in page
    tabs = page.split('aria-label="Account settings"')[1].split("</nav>")[0]
    assert ">Content<" not in tabs and "My Rejected Content" not in tabs and ">Profile<" in tabs
    assert page.index('id="guidelines-title">Submission Guidelines</h3>') < page.index("<h3>General</h3>") < page.index('name="guidelines"')

    client.force_login(member("con", roles.USER, roles.CONTRIBUTOR))
    assert client.get("/account/apply")["Location"] == "/account/"
    assert "Apply to Post" not in client.get("/account/").content.decode()
    client.force_login(member("blocked"))
    assert client.get("/account/apply").status_code == 403
    assert client.get("/account/").status_code == 200


def test_applying_needs_every_answer_and_waits_for_review(client):
    ann = member("ann", roles.USER)
    client.force_login(ann)
    for missing in ("wants_to_post", "guidelines"):
        page = client.post("/account/apply", {k: v for k, v in ANSWERS.items() if k != missing})
        assert page.status_code == 200 and "Nothing was sent yet." in page.content.decode()
    assert not Application.objects.exists()
    page = client.post("/account/apply", ANSWERS, follow=True).content.decode()
    application = Application.objects.get()
    assert (application.user, application.wants_to_post, application.state) == (ann, "Our weekly shows.", "pending")
    assert fresh(ann).guidelines_accepted_at is not None
    assert "Your application is waiting for review." in page and "<textarea" not in page
    client.post("/account/apply", ANSWERS)
    assert Application.objects.count() == 1  # one at a time


# --- Deciding ------------------------------------------------------------
def test_only_moderators_and_admins_decide(client):
    application = applied(member("ann", roles.USER))
    client.force_login(member("tia", roles.USER, roles.CONTRIBUTOR, roles.TRUSTED))
    assert client.get("/moderation/applications").status_code == 403
    assert client.post("/moderation/applications", {"application": application.pk, "decision": "approve"}).status_code == 403
    for person in (mod(), member("boss", is_superuser=True)):
        client.force_login(person)
        page = client.get("/moderation/applications").content.decode()
        assert "ann (ann)</h3>" in page and "My mixes." in page
        assert ">Applications (1)</a>" in page and ">Moderation (1)</a>" in page


def test_approving_makes_a_contributor(client):
    ann, reviewer = member("ann", roles.USER), mod()
    application = applied(ann)
    client.force_login(reviewer)
    decision = {"application": application.pk, "decision": "approve"}
    assert "ann is now a Contributor." in client.post("/moderation/applications", decision, follow=True).content.decode()
    application.refresh_from_db()
    assert (application.state, application.reviewed_by) == ("approved", reviewer)
    assert roles.listed(fresh(ann)) == ["User", "Contributor"]
    assert "Nothing was decided." in client.post("/moderation/applications", decision, follow=True).content.decode()
    assert "ann (ann)</h3>" in client.get("/moderation/applications?status=approved").content.decode()


def test_a_rejected_member_sees_the_note_and_can_apply_again(client):
    ann, reviewer = member("ann", roles.USER), mod()
    application = applied(ann)
    client.force_login(reviewer)
    client.post("/moderation/applications", {"application": application.pk, "decision": "reject", "note": "Add a link."})
    assert roles.listed(fresh(ann)) == ["User"]
    client.force_login(ann)
    assert "Note: Add a link." in client.get("/account/apply").content.decode()
    client.post("/account/apply", ANSWERS)
    assert Application.objects.count() == 2
    client.force_login(reviewer)
    assert "by mod: Add a link." in client.get("/moderation/applications").content.decode()  # the earlier one


def test_blocked_members_and_new_contributors_leave_the_list(client):
    blocked, given = member("ann", roles.USER), member("bob", roles.USER)
    application = applied(blocked)
    applied(given)
    roles.take(blocked, roles.USER)
    roles.give(given, roles.CONTRIBUTOR)
    client.force_login(mod())
    assert "No applications." in client.get("/moderation/applications").content.decode()
    client.post("/moderation/applications", {"application": application.pk, "decision": "approve"})
    assert roles.listed(fresh(blocked)) == []


# --- Emails --------------------------------------------------------------
def test_moderators_choose_emails_and_applicants_hear_the_decision_unless_turned_off(client, mailoutbox, django_capture_on_commit_callbacks):
    ann, bob, reviewer = member("ann", roles.USER), member("bob", roles.USER), mod()
    member("quiet", roles.USER, roles.MODERATOR)
    Notifications.objects.create(user=reviewer, queue=Notifications.Queue.EACH)
    cat = member("cat", roles.USER)
    Notifications.objects.create(user=cat, role_changes=False)  # (ann and bob have the defaults)
    with django_capture_on_commit_callbacks(execute=True):
        client.force_login(ann)
        client.post("/account/apply", ANSWERS)
    assert [m.to for m in mailoutbox] == [["mod@example.com"]] and "Our weekly shows." in mailoutbox[0].body

    client.force_login(reviewer)
    with django_capture_on_commit_callbacks(execute=True):
        for application in (Application.objects.get(), applied(bob), applied(cat)):
            client.post("/moderation/applications", {"application": application.pk, "decision": "reject", "note": "Why?"})
    assert [m.to for m in mailoutbox[1:]] == [["ann@example.com"], ["bob@example.com"]]
    assert all("Why?" in m.body and "/account/apply" in m.body for m in mailoutbox[1:])
    with django_capture_on_commit_callbacks(execute=True):
        client.post("/moderation/applications", {"application": applied(ann).pk, "decision": "approve"})
    # One email, not a "Role change" one as well.
    assert len(mailoutbox) == 4 and mailoutbox[3].subject.endswith("Application approved")


def test_the_daily_summary_lists_applications(mailoutbox, django_capture_on_commit_callbacks):
    Notifications.objects.create(user=mod(), queue=Notifications.Queue.DAILY)
    applied(member("ann", roles.USER))
    with django_capture_on_commit_callbacks(execute=True):
        assert notify.send_daily_summaries(timezone.localtime().replace(hour=23)) == 1
    assert "1 application to be a Contributor:" in mailoutbox[0].body and "submission" not in mailoutbox[0].body


# --- The old roles -------------------------------------------------------
def test_the_migration_keeps_what_everyone_could_do(mailoutbox):
    old = {"use": ("User",), "tru": ("User", "Trusted"), "con": ("User", "Contributor"), "mod": ("User", "Moderator"), "blocked": ()}
    people = {name: member(name, *held) for name, held in old.items()}
    import_module("mnvibe.accounts.migrations.0018_writer_role").split(apps, None)
    assert {name: roles.listed(fresh(person)) for name, person in people.items()} == {
        "use": ["User", "Contributor"], "tru": ["User", "Contributor", "Trusted"],
        "con": ["User", "Contributor", "Writer"], "mod": ["User", "Contributor", "Moderator"], "blocked": []}
