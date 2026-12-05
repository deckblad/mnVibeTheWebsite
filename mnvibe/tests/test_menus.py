"""The top menu, log out, and the account settings menu."""

import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db


def test_log_out_is_a_button_that_posts(client, staff):
    page = client.get(reverse("home")).content.decode()
    assert f'<form method="post" action="{reverse("account_logout")}" class="inline">' in page
    assert '<button type="submit" class="link">Log out</button>' in page


def test_account_and_log_out_are_in_the_top_menu_after_stuff(client, staff):
    page = client.get(reverse("home")).content.decode()
    menu = page.split('aria-label="Main menu"')[1].split("</nav>")[0]
    assert menu.index(">Stuff<") < menu.index('<a href="/account/">Account</a>') < menu.index(">Log out<")
    assert ">My page<" not in page
    footer = page.split("<footer>")[1]
    assert ">Account<" not in footer and ">Log out<" not in footer
    client.logout()
    page = client.get(reverse("home")).content.decode()
    menu = page.split('aria-label="Main menu"')[1].split("</nav>")[0]
    assert ">Account<" not in page and menu.index(">Stuff<") < menu.index(">Log in<") < menu.index(">Sign up<")
    assert ">Log in<" not in page.split("<footer>")[1]


def test_log_out_signs_out_and_shows_the_log_in_page(client, staff):
    response = client.post(reverse("account_logout"))
    assert response.status_code == 302 and response.url == reverse("account_login")
    assert "_auth_user_id" not in client.session


def test_back_office_is_in_the_account_settings_menu_for_staff(client, staff):
    assert '<a href="/admin/">Back office</a>' in client.get("/account/settings").content.decode()


def test_search_box_is_in_the_main_menu(client):
    page = client.get("/").content.decode()
    menu = page.split('aria-label="Main menu"')[1].split("</nav>")[0]
    assert 'role="search"' in menu and 'name="keys"' in menu
    assert 'role="search"' not in page.split("<footer>")[1]
