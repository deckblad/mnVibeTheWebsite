"""Support cases (mnvibe.cases): Help -> Cases, the Support Case link and the footer's Report a problem, the
staff's Cases inbox (also at /help/cases), statuses, approvals, the one read mark all staff share, the counts and the emails.
Applications are in test_applications."""

from importlib import import_module

import pytest
from django.contrib.contenttypes.models import ContentType
from django.utils import timezone

from mnvibe.accounts import roles
from mnvibe.accounts.models import Notifications
from mnvibe.cases import actions
from mnvibe.cases.access import DAILY_LIMIT
from mnvibe.cases.models import Case
from mnvibe.core.models import Status
from mnvibe.core.permissions import owner
from mnvibe.directory.models import Artist
from mnvibe.moderation import notify

from .helpers import member, on_team

pytestmark = pytest.mark.django_db

Kind = Case.Kind


def contributor(name="con"):
    return member(name, roles.USER, roles.CONTRIBUTOR)


def admin(name="boss"):
    return member(name, is_superuser=True)


def mod(name="mod"):
    return member(name, roles.USER, roles.MODERATOR)


def artist(title="Night Shift"):
    return Artist.objects.create(title=title, status=Status.PUBLISHED)


def item_param(item):
    return f"{ContentType.objects.get_for_model(item).pk}.{item.pk}"


def opened(person, kind=Kind.QUESTION, item=None, subject="Help me", body="How?"):
    return actions.open_case(person, person, kind, subject, body, item=item)


def send(client, url, **fields):
    return client.post(url, {"kind": "question", "subject": "Help me", "body": "How?", **fields}, follow=True)


# --- The links to a new case --------------------------------------------------
def test_contributors_and_up_get_a_support_case_link_beside_edit(client):
    night = artist()
    link = f'href="/help/cases/new?item={item_param(night)}"'
    for person, shown in ((member("use", roles.USER), False), (contributor(), True),
                          (member("wes", roles.USER, roles.WRITER), True), (admin(), True)):
        client.force_login(person)
        assert (link in client.get(night.get_absolute_url()).content.decode()) is shown, person
    client.logout()
    assert "Support Case" not in client.get(night.get_absolute_url()).content.decode()
    client.force_login(contributor("con2"))
    assert "Support Case" not in client.get("/help").content.decode()  # a site page


def test_report_a_problem_opens_a_site_problem_case_about_the_page(client):
    ann = member("ann", roles.USER)
    client.force_login(ann)
    assert 'href="/help/cases/new?type=problem&amp;page=/shows"' in client.get("/shows").content.decode()
    page = client.get("/help/cases/new?type=problem&page=/shows").content.decode()
    assert 'value="problem" selected' in page and 'value="Problem on /shows"' in page and '<a href="/shows">/shows</a>' in page
    send(client, "/help/cases/new?type=problem&page=/shows", kind="problem", subject="Broken", body="It broke.")
    case = Case.objects.get()
    assert (case.kind, case.page, case.state, case.member) == ("problem", "/shows", "new", ann)
    send(client, "/help/cases/new?type=problem&page=https://elsewhere.example/", kind="problem")
    assert Case.objects.latest("pk").page == "/"  # only pages on this site


def test_what_each_member_may_open(client):
    night = artist()
    client.force_login(member("use", roles.USER))
    page = client.get(f"/help/cases/new?item={item_param(night)}").content.decode()
    assert 'value="question"' in page and 'value="problem"' in page and 'value="account"' in page
    assert 'value="correction"' not in page and 'value="ownership"' not in page and 'value="application"' not in page
    con = contributor()
    client.force_login(con)
    assert 'value="ownership"' in client.get(f"/help/cases/new?item={item_param(night)}").content.decode()
    assert 'value="ownership"' not in client.get("/help/cases/new").content.decode()  # nothing named to own
    assert "Select a valid choice" in send(client, "/help/cases/new", kind="ownership").content.decode()
    on_team(con, night)
    assert 'value="ownership"' not in client.get(f"/help/cases/new?item={item_param(night)}").content.decode()  # theirs
    client.force_login(member("blocked"))
    assert client.get("/help/cases/new").status_code == 403


def test_members_open_a_few_cases_a_day(client):
    client.force_login(member("ann", roles.USER))
    for _ in range(DAILY_LIMIT):
        send(client, "/help/cases/new")
    assert f"You can open {DAILY_LIMIT} cases a day." in send(client, "/help/cases/new").content.decode()
    assert Case.objects.count() == DAILY_LIMIT


def test_report_a_problem_on_the_new_case_page_keeps_the_page_it_was_about(client):
    client.force_login(member("ann", roles.USER))
    page = client.get("/help/cases/new?type=problem&page=/account/rejected").content.decode()
    assert 'href="/help/cases/new?type=problem&amp;page=/account/rejected"' in page  # not the new-case page itself


# --- Help -> Cases --------------------------------------------------------------
def test_help_has_about_and_cases_tabs_for_members(client):
    ann = member("ann", roles.USER)
    client.force_login(ann)
    page = client.get("/help").content.decode()
    assert '<a href="/help" aria-current="page">About</a>' in page and '<a href="/help/cases">Cases (0)</a>' in page
    case = opened(ann, subject="Where's my show?")
    page = client.get("/help/cases").content.decode()
    assert f'<a href="/help/cases/{case.pk}">Where&#x27;s my show?</a>' in page
    assert "<td>General question</td>" in page and "<td>New</td>" in page
    assert f'<td class="case-number">{case.pk}</td>' in page and ">#</th>" in page
    page = client.get("/help").content.decode()
    assert page.index(">About</a>") < page.index(">Submission Guidelines</a>") < page.index(">Cases (0)</a>", page.index(">About</a>"))
    client.logout()
    assert "Cases (" not in client.get("/help").content.decode()
    client.force_login(mod())
    page = client.get("/help").content.decode()
    assert '<a href="/help/cases">Cases (0)</a>' in page  # staff get the tabs too
    page = client.get("/help/cases").content.decode()
    assert page.count('<a href="/help/cases"') == 2 and '<label for="id_from">From</label>' in page  # the inbox


def test_members_see_only_their_own_cases(client):
    case = opened(member("ann", roles.USER))
    client.force_login(member("bob", roles.USER))
    assert client.get(f"/help/cases/{case.pk}").status_code == 404
    assert client.post(f"/help/cases/{case.pk}", {"close": "1"}).status_code == 404


def test_new_then_open_then_closed_and_open_again(client):
    ann, boss = member("ann", roles.USER), admin()
    case = opened(ann)
    assert case.state == "new"
    client.force_login(boss)
    client.post(f"/help/cases/{case.pk}", {"reply": "1", "body": "Like this."})
    case.refresh_from_db()
    assert case.state == "open"
    client.force_login(ann)
    page = client.get(f"/help/cases/{case.pk}").content.decode()
    assert "<strong>boss</strong>" in page and "Like this." in page
    client.post(f"/help/cases/{case.pk}", {"close": "1"})
    case.refresh_from_db()
    assert case.state == "closed" and "ann closed the case" in client.get(f"/help/cases/{case.pk}").content.decode()
    client.post(f"/help/cases/{case.pk}", {"reply": "1", "body": "One more thing."})
    case.refresh_from_db()
    assert case.state == "open"


def test_the_case_page_fetches_new_messages_and_sends_in_place(client):
    ann, boss = member("ann", roles.USER), admin()
    case = opened(ann)
    first = case.messages.get()
    client.force_login(ann)
    page = client.get(f"/help/cases/{case.pk}").content.decode()
    assert f'data-case-messages="/help/cases/{case.pk}/messages" data-last="{first.pk}"' in page
    assert client.get(f"/help/cases/{case.pk}/messages?after={first.pk}").json() == {
        "html": "", "last": first.pk, "state": "New"}
    answer = actions.reply(Case.objects.get(), boss, "Try this.")
    data = client.get(f"/help/cases/{case.pk}/messages?after={first.pk}").json()
    assert data["last"] == answer.pk and data["state"] == "Open" and "Try this." in data["html"]
    assert "case-message from-staff" in data["html"] and " mine" not in data["html"]
    assert not Case.objects.get().unread_by_member()  # seen as it arrived
    response = client.post(f"/help/cases/{case.pk}", {"reply": "1", "body": "Thanks!"}, HTTP_X_CASE_INLINE="1")
    assert response.json() == {"sent": True}
    assert 'case-message mine' in client.get(f"/help/cases/{case.pk}/messages?after={answer.pk}").json()["html"]
    assert client.post(f"/help/cases/{case.pk}", {"reply": "1", "body": " "}, HTTP_X_CASE_INLINE="1").status_code == 400
    client.force_login(member("bob", roles.USER))
    assert client.get(f"/help/cases/{case.pk}/messages").status_code == 404


# --- Staff ---------------------------------------------------------------------
def test_admins_see_every_case_and_moderators_their_kinds(client):
    ann = contributor("ann")
    question, correction = opened(ann, Kind.QUESTION, subject="Q"), opened(ann, Kind.CORRECTION, subject="C")
    client.force_login(admin())
    page = client.get("/help/cases").content.decode()
    assert f'/help/cases/{question.pk}">Q</a>' in page and f'/help/cases/{correction.pk}">C</a>' in page
    client.force_login(mod())
    page = client.get("/help/cases").content.decode()
    assert f'/help/cases/{question.pk}">Q</a>' not in page and f'/help/cases/{correction.pk}">C</a>' in page
    assert client.get(f"/help/cases/{question.pk}").status_code == 404
    assert 'value="question"' not in page and 'value="correction"' in page  # the Type filter
    client.force_login(ann)
    page = client.get("/help/cases").content.decode()
    assert f'/help/cases/{question.pk}">Q</a>' in page and 'id="id_from"' not in page  # her own list, not the inbox


def test_the_inbox_filters_by_status_and_type(client):
    ann = contributor("ann")
    done, open_one = opened(ann, subject="Done"), opened(ann, Kind.REMOVAL, subject="Open")
    actions.close(done, ann)
    client.force_login(admin())
    page = client.get("/help/cases").content.decode()
    assert "Done</a>" not in page and "Open</a>" in page  # Not closed, by default
    assert "Done</a>" in client.get("/help/cases?status=closed").content.decode()
    page = client.get("/help/cases?status=all&type=removal").content.decode()
    assert "Done</a>" not in page and f'/help/cases/{open_one.pk}">Open</a>' in page


def test_the_inbox_shows_and_filters_by_who_its_from(client):
    ann, bob = member("ann", roles.USER, display_name="Ann Example"), member("bob", roles.USER)
    hers, his = opened(ann, subject="Hers"), opened(bob, subject="His")
    client.force_login(admin())
    page = client.get("/help/cases").content.decode()
    head = page.split("<thead>")[1].split("</thead>")[0]
    assert head.index(">Status<") < head.index(">From<") < head.index(">Subject<")
    assert '<option value="Ann Example (ann)">' in page and "<td>Ann Example</td>" in page
    for typed in ("Ann Example (ann)", "ann", "Ann Example"):
        page = client.get("/help/cases", {"from": typed}).content.decode()
        assert f'/help/cases/{hers.pk}">Hers</a>' in page and f'/help/cases/{his.pk}">His</a>' not in page
    page = client.get("/help/cases", {"from": "nobody"}).content.decode()
    assert "Hers</a>" not in page and "No cases." in page


def test_a_case_links_what_its_about_and_enter_sends(client):
    night, ann = artist(), contributor("ann")
    case = opened(ann, Kind.CORRECTION, item=night)
    client.force_login(ann)
    page = client.get(f"/help/cases/{case.pk}").content.decode()
    assert f'About: <a href="{night.get_absolute_url()}">{night}</a>' in page
    assert "data-enter-sends" in page and "js/cases.js" in page
    assert 'class="panel case-message mine"' in page  # her own message, on the right
    shared = "Messages sent here are shared with all moderators and admins."
    assert page.index('name="body"') < page.index(shared) < page.index('name="reply"')
    page = client.get("/help/cases/new").content.decode()
    assert page.index('name="body"') < page.index(shared) < page.index(">Send</button>")  # (cases.js is on every page, for swaps)


def test_one_read_mark_for_all_staff(client):
    ann, boss, other = member("ann", roles.USER), admin(), admin("other")
    case = opened(ann)
    client.force_login(other)
    assert ">Cases (1)</a>" in client.get("/").content.decode()
    assert 'class="unread"' in client.get("/help/cases").content.decode()
    client.force_login(boss)
    client.get(f"/help/cases/{case.pk}")  # read by one
    client.force_login(other)
    assert ">Cases (0)</a>" in client.get("/").content.decode()  # read for all
    actions.reply(Case.objects.get(), ann, "Hello?")
    assert ">Cases (1)</a>" in client.get("/").content.decode()


def test_the_menu_badge_adds_up_for_staff_and_counts_unread_replies_for_members(client):
    ann, boss = member("ann", roles.USER), admin()
    case = opened(ann)
    client.force_login(boss)
    assert 'data-waiting="1"' in client.get("/").content.decode()
    client.post(f"/help/cases/{case.pk}", {"reply": "1", "body": "Answer."})
    assert "data-waiting" not in client.get("/").content.decode()
    client.force_login(ann)
    page = client.get("/help").content.decode()
    assert 'data-waiting="1"' in page and ">Cases (1)</a>" in page
    menu = client.get("/").content.decode()
    assert menu.index('<a href="/help/cases">Cases (1)</a>') < menu.index('<a href="/help">Help</a>')  # in every member's menu
    assert 'class="unread"' in client.get("/help/cases").content.decode()
    client.get(f"/help/cases/{case.pk}")
    assert "data-waiting" not in client.get("/help").content.decode()


def test_staff_start_a_case_with_a_member(client):
    ann, boss = member("ann", roles.USER, display_name="Ann Example"), admin()
    client.force_login(boss)
    page = client.get("/help/cases/new?member=ann").content.decode()
    assert 'value="Ann Example (ann)"' in page and '<datalist id="member-names">' in page
    assert 'value="ownership"' not in page and 'value="application"' not in page
    send(client, "/help/cases/new", member="ann", kind="account", subject="Your email", body="It bounces.")
    case = Case.objects.get()
    assert (case.member, case.opened_by, case.state, case.kind) == (ann, boss, "open", "account")
    assert case.unread_by_member() and not case.unread_by_staff()
    client.force_login(mod())
    page = client.get("/help/cases/new").content.decode()
    assert 'value="correction"' in page and 'value="account"' not in page


# --- Ownership requests --------------------------------------------------------
def test_approving_an_ownership_request_gives_the_page_to_the_member(client):
    night, ann, old_owner = artist(), contributor("ann"), contributor("old")
    on_team(old_owner, night)
    client.force_login(ann)
    send(client, f"/help/cases/new?item={item_param(night)}", kind="ownership", subject="Mine", body="I'm the artist.")
    case = Case.objects.get()
    assert (case.kind, case.item) == ("ownership", night)
    client.force_login(admin())
    page = client.get(f"/help/cases/{case.pk}").content.decode()
    assert 'value="approve"' in page and 'value="decline"' in page
    page = client.post(f"/help/cases/{case.pk}", {"decision": "approve", "body": "Done."}, follow=True).content.decode()
    assert "Approved." in page and owner(night) == ann
    case.refresh_from_db()
    assert (case.state, case.approval) == ("closed", "approved")
    client.force_login(ann)
    page = client.get(f"/help/cases/{case.pk}").content.decode()
    assert "<dd>Approved</dd>" in page and "boss approved the request" in page and "Done." in page


def test_declining_closes_the_case_and_changes_nothing(client):
    night, ann = artist(), contributor("ann")
    case = opened(ann, Kind.OWNERSHIP, item=night)
    client.force_login(mod())
    client.post(f"/help/cases/{case.pk}", {"decision": "decline", "body": ""})
    case.refresh_from_db()
    assert (case.state, case.approval) == ("closed", "declined") and owner(night) is None


def test_only_requests_have_approve_and_decline(client):
    case = opened(contributor("ann"), Kind.CORRECTION)
    client.force_login(admin())
    assert 'value="approve"' not in client.get(f"/help/cases/{case.pk}").content.decode()
    assert client.post(f"/help/cases/{case.pk}", {"decision": "approve"}).status_code == 404


# --- Emails ----------------------------------------------------------------------
def test_case_emails_are_opt_in(client, mailoutbox, django_capture_on_commit_callbacks):
    ann, boss = member("ann", roles.USER), admin()
    case = opened(ann)
    client.force_login(boss)
    with django_capture_on_commit_callbacks(execute=True):
        client.post(f"/help/cases/{case.pk}", {"reply": "1", "body": "Answer."})
    assert mailoutbox == []  # Case reply starts off
    Notifications.objects.create(user=ann, case_replies=True)
    Notifications.objects.create(user=boss, cases=Notifications.Queue.EACH)
    with django_capture_on_commit_callbacks(execute=True):
        client.post(f"/help/cases/{case.pk}", {"reply": "1", "body": "Another answer."})
        actions.reply(Case.objects.get(), ann, "Thanks!")
    assert [m.to for m in mailoutbox] == [["ann@example.com"], ["boss@example.com"]]
    assert "Another answer." in mailoutbox[0].body and f"/help/cases/{case.pk}" in mailoutbox[0].body
    assert "Thanks!" in mailoutbox[1].body and f"/help/cases/{case.pk}" in mailoutbox[1].body


def test_the_daily_summary_lists_unread_cases(mailoutbox, django_capture_on_commit_callbacks):
    Notifications.objects.create(user=admin(), cases=Notifications.Queue.DAILY)
    opened(member("ann", roles.USER), subject="Where's my show?")
    with django_capture_on_commit_callbacks(execute=True):
        assert notify.send_daily_summaries(timezone.localtime().replace(hour=23)) == 1
    body = mailoutbox[0].body
    assert "1 case to answer:" in body and "Where's my show?" in body and "submission" not in body


# --- The migration -------------------------------------------------------------
def test_the_migration_carries_applications_over_as_cases():
    from datetime import timedelta
    from types import SimpleNamespace

    from mnvibe.cases.models import Message

    carry_over = import_module("mnvibe.accounts.migrations.0025_applications_become_cases").carry_over
    ann, bob, cy, boss = member("ann", roles.USER, roles.CONTRIBUTOR), member("bob"), member("cy"), admin()
    sent = timezone.now() - timedelta(days=2)
    seen = sent + timedelta(days=1)

    def application(user, state, note="", reviewer=None):
        return SimpleNamespace(user=user, wants_to_post=f"{user} posts shows.", state=state, note=note,
                               created_at=sent, reviewed_at=seen if reviewer else None, reviewed_by=reviewer)

    assert carry_over([application(ann, "approved", reviewer=boss), application(bob, "rejected", "Not yet.", boss),
                       application(cy, "pending")], Case, Message) == 3
    approved, declined, waiting = (Case.objects.get(member=who) for who in (ann, bob, cy))
    assert (approved.kind, approved.state, approved.approval, approved.decided_by) == ("application", "closed",
                                                                                      "approved", boss)
    assert approved.created_at == sent and approved.updated_at == seen
    assert not approved.unread_by_member() and not approved.unread_by_staff()  # told at the time
    assert [(m.body, m.event) for m in approved.messages.all()] == [("ann posts shows.", False),
                                                                      ("approved the request", True)]
    assert declined.approval == "declined" and "Not yet." in declined.messages.values_list("body", flat=True)
    assert (waiting.state, waiting.approval) == ("new", "") and waiting.unread_by_staff()


@pytest.mark.django_db(transaction=True)
def test_the_real_migration_turns_an_approved_application_into_a_closed_case():
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor

    before = [("accounts", "0024_site_health_notifications"), ("cases", None)]
    executor = MigrationExecutor(connection)
    executor.migrate(before)
    old = executor.loader.project_state([before[0]]).apps
    User, Application = old.get_model("accounts", "User"), old.get_model("accounts", "Application")
    ann = User.objects.create(username="ann", email="ann@example.com")
    boss = User.objects.create(username="boss", email="boss@example.com", is_superuser=True)
    Application.objects.create(user=ann, wants_to_post="Our shows.", state="approved", reviewed_by=boss,
                               reviewed_at=timezone.now())
    executor = MigrationExecutor(connection)
    executor.migrate(executor.loader.graph.leaf_nodes())
    case = Case.objects.get()
    assert (case.member.username, case.kind, case.state, case.approval) == ("ann", "application", "closed", "approved")
    assert case.messages.first().body == "Our shows."
