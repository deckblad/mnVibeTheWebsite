"""The back office's Problems list (mnvibe/core/problems.py): missing pages, form errors, failed sign-ins, slow
pages and member reports, with repeats counted on one row and no personal data."""

from datetime import timedelta
from unittest import mock

import pytest
from django.utils import timezone

from mnvibe.core import problems
from mnvibe.core.models import Problem

from .helpers import change_settings, member

pytestmark = pytest.mark.django_db


def test_a_missing_page_is_recorded_with_the_page_that_linked_to_it(client):
    client.get("/no-such-page", HTTP_REFERER="https://example.com/flyers")
    client.get("/no-such-page")
    row = Problem.objects.get()
    assert (row.kind, row.page, row.count, row.referrer, row.role) == (
        "404", "/no-such-page", 2, "https://example.com/flyers", "Visitor")


def test_bots_probes_and_redirected_old_addresses_are_not_recorded(client):
    for path in ("/wp-login.php", "/.env", "/.git/config", "/cgi-bin/x", "/phpmyadmin/", "/event/old-show"):
        client.get(path)
    assert not Problem.objects.exists()


def test_a_repeat_reopens_a_resolved_problem(client):
    client.get("/gone")
    Problem.objects.update(resolved=True)
    client.get("/gone")
    assert Problem.objects.get().resolved is False


def test_failed_sign_ins_are_recorded_without_the_username(client):
    client.post("/accounts/login/", {"login": "somebody", "password": "wrong"})
    row = Problem.objects.get()
    assert row.kind == "sign-in" and row.page == "/accounts/login/"
    assert "somebody" not in row.detail and "wrong" not in row.detail


def test_form_errors_name_the_form_and_field_but_not_what_was_typed(client):
    client.force_login(member("ann"))
    client.post("/report-a-problem", {"page": "/shows", "description": "x" * 2001})
    row = Problem.objects.get()
    assert row.kind == "form" and row.page == "/report-a-problem"
    assert row.detail.startswith("ReportForm: What went wrong?: ") and "xxx" not in row.detail


def test_slow_pages_are_recorded_by_their_address_pattern(client):
    change_settings(slow_page_ms=500)
    times = iter([0.0, 0.9])
    with mock.patch.object(problems, "monotonic", lambda: next(times)):
        client.get("/genre/nothing-here")
    slow = Problem.objects.get(kind="slow")
    assert slow.page == "/genre/<str:slug>" and slow.last_url == "/genre/nothing-here"
    assert slow.detail == "GET, 0.9 s"


def test_quick_pages_are_not_recorded(client):
    client.get("/")
    assert not Problem.objects.exists()


def test_the_back_office_is_left_out(staff, client):
    client.get("/admin/no-such-page/")
    assert not Problem.objects.exists()


def test_signed_in_members_see_report_a_problem_beside_contact(client):
    assert "Report a problem" not in client.get("/").content.decode()
    client.force_login(member("ann"))
    page = client.get("/shows").content.decode()
    assert page.index(">Contact<") < page.index('href="/report-a-problem?page=/shows">Report a problem<')


def test_visitors_must_sign_in_to_report(client):
    response = client.get("/report-a-problem?page=/shows")
    assert response.status_code == 302 and response["Location"].startswith("/accounts/login/")


def test_a_member_report_is_saved_and_returns_to_the_page(client):
    ann = member("ann")
    client.force_login(ann)
    assert "/shows" in client.get("/report-a-problem?page=/shows").content.decode()
    response = client.post("/report-a-problem", {"page": "/shows", "description": "The flyer won't load."})
    assert response.status_code == 302 and response["Location"] == "/shows"
    row = Problem.objects.get()
    assert (row.kind, row.page, row.detail, row.member) == ("report", "/shows", "The flyer won't load.", ann)


def test_a_report_never_returns_to_another_site(client):
    client.force_login(member("ann"))
    response = client.post("/report-a-problem", {"page": "https://evil.example/", "description": "Hi"})
    assert response["Location"] == "/"


def test_rows_not_seen_for_90_days_are_deleted():
    old = timezone.now() - timedelta(days=91)
    Problem.objects.create(kind="404", page="/old", first_seen=old, last_seen=old)
    Problem.objects.create(kind="404", page="/new")
    assert problems.clear_old() == 1
    assert list(Problem.objects.values_list("page", flat=True)) == ["/new"]


def test_the_back_office_lists_problems(staff, client):
    problems.record("404", "/gone", referrer="/shows")
    page = client.get("/admin/core/problem/").content.decode()
    assert "/gone" in page and "Missing page" in page
