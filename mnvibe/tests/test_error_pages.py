"""Error pages use the site's layout, and a login form sent twice doesn't end on an error."""

import pytest
from django.test import Client

from .helpers import member

pytestmark = pytest.mark.django_db


def csrf_client():
    return Client(enforce_csrf_checks=True)


def test_expired_form_gets_the_site_page():
    response = csrf_client().post("/accounts/login/", {"login": "x", "password": "y"})
    html = response.content.decode()
    assert response.status_code == 403
    assert "<h1>Form Expired</h1>" in html and 'class="site-top"' in html
    assert '<a href="/accounts/login/">Open it again</a>' in html


def test_second_login_copy_sends_a_signed_in_person_on():
    client = csrf_client()
    client.force_login(member("twice"))
    response = client.post("/accounts/login/?next=/shows", {"login": "x", "password": "y"})
    assert response.status_code == 302 and response["Location"] == "/shows"
    response = client.post("/accounts/login/?next=https://evil.example/", {"login": "x", "password": "y"})
    assert response["Location"] == "/account/profile"


def test_expired_form_elsewhere_still_fails_when_signed_in():
    client = csrf_client()
    client.force_login(member("someone"))
    response = client.post("/accounts/logout/")
    assert response.status_code == 403 and "<h1>Form Expired</h1>" in response.content.decode()


def test_permission_denied_gets_the_site_page(client):
    client.force_login(member("plain"))
    response = client.get("/network/add")
    assert response.status_code == 403
    assert "<h1>Not Allowed</h1>" in response.content.decode()
