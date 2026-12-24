"""Trusted reviews (mnvibe.cases.trusted): publishing that takes a Contributor to the Past Threshold opens a
Trusted review case for the staff; Approve gives the Trusted role; one review per member; the member doesn't see
it unless it's approved. Also the Role change email from the back office."""

import pytest

from mnvibe.accounts import roles
from mnvibe.accounts.models import Notifications
from mnvibe.cases import actions as case_actions
from mnvibe.cases.models import Case
from mnvibe.cases.trusted import review_if_due
from mnvibe.moderation import actions
from mnvibe.moderation.models import Submission

from .helpers import change_settings, member

pytestmark = pytest.mark.django_db


def contributor(name, *more):
    return member(name, roles.USER, roles.CONTRIBUTOR, *more)


def mod():
    return member("mod", roles.USER, roles.CONTRIBUTOR, roles.MODERATOR)


def published(person, count):
    for _ in range(count):
        Submission.objects.create(submitter=person, state=Submission.State.APPROVED)


def publish_one(person):
    """Send one in and publish it (no reviewer named, as mock data does)."""
    actions.approve(Submission.objects.create(submitter=person, state=Submission.State.PENDING), None)


def test_publishing_up_to_the_threshold_opens_a_review(mailoutbox, django_capture_on_commit_callbacks):
    ann = contributor("ann")
    boss = member("boss", is_superuser=True)
    Notifications.objects.create(user=boss, cases=Notifications.Queue.EACH)
    published(ann, 8)
    publish_one(ann)
    assert not Case.objects.exists()  # 9 of 10
    with django_capture_on_commit_callbacks(execute=True):
        publish_one(ann)
    case = Case.objects.get()
    assert (case.member, case.kind, case.state, case.opened_by) == (ann, "trusted", "new", None)
    assert case.unread_by_staff()
    assert "reached the Trusted threshold: 10 published" in case.messages.get().body
    assert [m.to for m in mailoutbox] == [["boss@example.com"]] and "is up for Trusted review" in mailoutbox[0].body
    publish_one(ann)
    assert Case.objects.count() == 1  # one review ever


def test_the_threshold_is_set_in_the_back_office():
    ann = contributor("ann")
    change_settings(trusted_threshold=3)
    published(ann, 3)
    assert review_if_due(ann) is not None


def test_no_review_for_those_who_already_publish_straight_away():
    for person in (contributor("eve", roles.TRUSTED), contributor("fay", roles.WRITER), mod(),
                   member("hal", roles.USER, roles.CONTRIBUTOR, is_superuser=True), member("gus")):
        published(person, 10)
        assert review_if_due(person) is None
    assert not Case.objects.exists()


def test_the_member_sees_it_only_once_approved(client, mailoutbox, django_capture_on_commit_callbacks):
    ann, reviewer = contributor("ann"), mod()
    Notifications.objects.create(user=ann, case_replies=True, role_changes=True)
    published(ann, 10)
    case = review_if_due(ann)
    client.force_login(ann)
    assert "Trusted review" not in client.get("/help/cases").content.decode()
    assert client.get(f"/help/cases/{case.pk}").status_code == 404
    with django_capture_on_commit_callbacks(execute=True):
        case_actions.reply(case, reviewer, "Looks good to me.")
    assert not mailoutbox  # no reply emails before it's approved
    assert ">Cases (0)</a>" in client.get("/help").content.decode()
    with django_capture_on_commit_callbacks(execute=True):
        case_actions.decide(Case.objects.get(), reviewer, True, "Welcome.")
    assert "Trusted review" in client.get("/help/cases").content.decode()
    assert client.get(f"/help/cases/{case.pk}").status_code == 200
    assert mailoutbox[-1].subject.endswith("Trusted review approved")
    assert "given the Trusted role" in mailoutbox[-1].body


def test_moderators_approve_and_decline(client, mailoutbox, django_capture_on_commit_callbacks):
    ann, bob = contributor("ann"), contributor("bob")
    published(ann, 10)
    published(bob, 10)
    yes, no = review_if_due(ann), review_if_due(bob)
    client.force_login(mod())
    page = client.get("/help/cases").content.decode()
    assert f'/help/cases/{yes.pk}">Trusted review: ann</a>' in page and '<option value="trusted">Trusted review</option>' in page
    assert 'value="approve"' in client.get(f"/help/cases/{yes.pk}").content.decode()
    client.post(f"/help/cases/{yes.pk}", {"decision": "approve", "body": ""})
    with django_capture_on_commit_callbacks(execute=True):
        client.post(f"/help/cases/{no.pk}", {"decision": "decline", "body": "Not yet."})
    assert not [m for m in mailoutbox if m.to == ["bob@example.com"]]  # a decline isn't told
    assert roles.has_role(type(ann).objects.get(pk=ann.pk), roles.TRUSTED)
    assert not roles.has_role(type(bob).objects.get(pk=bob.pk), roles.TRUSTED)
    assert Case.objects.get(pk=no.pk).approval == "declined"
    client.force_login(bob)
    assert "Trusted review" not in client.get("/help/cases").content.decode()  # declines stay out of sight
    assert client.get(f"/help/cases/{no.pk}").status_code == 404
    published(bob, 5)
    assert review_if_due(bob) is None  # declined: no second review


def test_staff_cant_start_a_trusted_review(client):
    client.force_login(member("boss", is_superuser=True))
    assert 'value="trusted"' not in client.get("/help/cases/new").content.decode()


def test_the_members_tab_is_gone(client):
    client.force_login(mod())
    assert client.get("/moderation/members").status_code == 404
    assert ">Members (" not in client.get("/moderation/").content.decode()


def test_back_office_role_changes_email_too(mailoutbox, django_capture_on_commit_callbacks):
    ann = member("ann", roles.USER, roles.CONTRIBUTOR)
    Notifications.objects.create(user=ann, role_changes=True)
    with django_capture_on_commit_callbacks(execute=True):
        roles.give(ann, roles.USER)  # not announced
        roles.give(ann, roles.WRITER, quiet=True)
        roles.give(ann, roles.MODERATOR)
    assert len(mailoutbox) == 1 and mailoutbox[0].subject.endswith("Role change: Moderator")
