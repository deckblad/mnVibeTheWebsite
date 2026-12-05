"""/moderation/members: members to consider for Trusted, Make Trusted and
Remove Trust, the Role change email, and hiding Published/Rejected
notification choices from members who publish straight away."""

import pytest

from mnvibe.accounts import roles
from mnvibe.accounts.models import Notifications
from mnvibe.moderation.models import ModerationSettings, Submission

from .test_members import member

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def run_tasks_now(settings):
    settings.TASKS = {"default": {"BACKEND": "django_tasks.backends.immediate.ImmediateBackend"}}


def sent(person, *states):
    for state in states:
        Submission.objects.create(submitter=person, state=state)


def names(page):
    return [line.split(">", 1)[1].split("<", 1)[0] for line in page.splitlines() if 'id="name-' in line]


def test_only_moderators_and_admins_see_the_list(client):
    client.force_login(member("ann", roles.USER, roles.TRUSTED))
    assert client.get("/moderation/members").status_code == 403
    client.force_login(member("mod", roles.USER, roles.MODERATOR))
    assert client.get("/moderation/members").status_code == 200
    client.force_login(member("boss", is_superuser=True))
    assert client.get("/moderation/members").status_code == 200


def test_lists_untrusted_members_by_published_then_rejected(client):
    A, R, P = Submission.State.APPROVED, Submission.State.REJECTED, Submission.State.PENDING
    sent(member("ann", roles.USER), A, R, R)
    sent(member("bob", roles.USER), A, A, P)
    sent(member("cat", roles.USER), A)
    member("dan", roles.USER)  # never submitted
    sent(member("eve", roles.USER, roles.TRUSTED), A)
    sent(member("fay", roles.USER, roles.CONTRIBUTOR), A)
    sent(member("gus"), A)  # banned: no User role
    sent(member("hal", roles.USER, is_superuser=True), A)
    client.force_login(member("mod", roles.USER, roles.MODERATOR))
    page = client.get("/moderation/members?role=not").content.decode()
    assert names(page) == ["bob (bob)", "cat (cat)", "ann (ann)"]
    assert "<td>2</td>" in page and "<td>1</td>" in page

    trusted = client.get("/moderation/members?role=trusted").content.decode()
    assert names(trusted) == ["eve (eve)"]
    everyone = client.get("/moderation/members?role=all").content.decode()
    assert names(everyone) == ["bob (bob)", "cat (cat)", "eve (eve)", "ann (ann)"]


def test_past_threshold_is_the_default_and_set_in_the_back_office(client):
    A = Submission.State.APPROVED
    sent(member("ann", roles.USER), *[A] * 10)
    sent(member("bob", roles.USER), *[A] * 9)
    sent(member("eve", roles.USER, roles.TRUSTED), *[A] * 12)
    mod = member("mod", roles.USER, roles.MODERATOR)
    client.force_login(mod)
    page = client.get("/moderation/members").content.decode()
    assert names(page) == ["ann (ann)"]
    assert '<option value="past" selected>Past Threshold</option>' in page
    assert '>Members (1)</a>' in page and '>Content (0)</a>' in page
    assert '<a href="/moderation/">Moderation (1)</a>' in page

    client.force_login(member("boss", is_superuser=True, is_staff=True))
    assert client.get("/admin/moderation/moderationsettings/").status_code == 302
    url = f"/admin/moderation/moderationsettings/{ModerationSettings.load().pk}/change/"
    client.post(url, {"trusted_threshold": "9"})
    assert ModerationSettings.load().trusted_threshold == 9
    client.force_login(mod)
    assert names(client.get("/moderation/members").content.decode()) == ["ann (ann)", "bob (bob)"]


def test_make_trusted_and_remove_trust(client, mailoutbox, django_capture_on_commit_callbacks):
    ann, bob = member("ann", roles.USER), member("bob", roles.USER)
    sent(ann, Submission.State.APPROVED)
    sent(bob, Submission.State.APPROVED)
    Notifications.objects.create(user=ann, role_changes=True)
    client.force_login(member("mod", roles.USER, roles.MODERATOR))

    with django_capture_on_commit_callbacks(execute=True):
        response = client.post("/moderation/members", {"action": "trust", "selected": [ann.pk, bob.pk]}, follow=True)
    assert "Made Trusted: ann, bob." in response.content.decode()
    assert roles.has_role(type(ann).objects.get(pk=ann.pk), roles.TRUSTED)
    assert [m.to for m in mailoutbox] == [["ann@example.com"]]  # bob didn't ask
    assert mailoutbox[0].subject.endswith("Role change: Trusted")
    assert "given the Trusted role" in mailoutbox[0].body

    with django_capture_on_commit_callbacks(execute=True):
        response = client.post("/moderation/members?role=trusted", {"action": "untrust", "selected": [ann.pk]},
                               follow=True)
    assert response.redirect_chain[-1][0] == "/moderation/members?role=trusted"
    assert "Removed Trust: ann." in response.content.decode()
    assert not roles.has_role(type(ann).objects.get(pk=ann.pk), roles.TRUSTED)
    assert "no longer have the Trusted role" in mailoutbox[-1].body


def test_cannot_change_admins_moderators_or_contributors(client):
    fay = member("fay", roles.USER, roles.CONTRIBUTOR)
    boss = member("boss", roles.USER, is_superuser=True)
    client.force_login(member("mod", roles.USER, roles.MODERATOR))
    response = client.post("/moderation/members", {"action": "trust", "selected": [fay.pk, boss.pk]}, follow=True)
    assert "Tick at least one member first." in response.content.decode()
    assert not fay.groups.filter(name=roles.TRUSTED).exists()


def test_back_office_role_changes_email_too(mailoutbox, django_capture_on_commit_callbacks):
    ann = member("ann", roles.USER)
    Notifications.objects.create(user=ann, role_changes=True)
    with django_capture_on_commit_callbacks(execute=True):
        roles.give(ann, roles.USER)  # not announced
        roles.give(ann, roles.MODERATOR)
    assert len(mailoutbox) == 1 and mailoutbox[0].subject.endswith("Role change: Moderator")


def test_trusted_members_dont_get_submission_notification_choices(client):
    ann = member("ann", roles.USER, roles.TRUSTED)
    Notifications.objects.create(user=ann, published=True)
    client.force_login(ann)
    page = client.get("/account/settings/notifications").content.decode()
    assert "<legend>Submissions</legend>" not in page and "Role change" in page
    client.post("/account/settings/notifications", {"role_changes": "on"})
    choices = Notifications.objects.get(user=ann)
    assert choices.published and choices.role_changes  # the hidden choice is kept

    client.force_login(member("bob", roles.USER))
    assert "<legend>Submissions</legend>" in client.get("/account/settings/notifications").content.decode()
