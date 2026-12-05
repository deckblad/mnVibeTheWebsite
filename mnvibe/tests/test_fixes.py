"""Post-release fixes: one-click log out, Cancel on forms, picture
previews that open the full picture, and name boxes set up for our own
suggestion list."""

import pytest
from django.urls import reverse

from mnvibe.core.models import Status
from mnvibe.directory.models import Artist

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


def test_cancel_goes_back_to_the_item_or_my_page(client, staff):
    act = Artist.objects.create(title="Night Shift", status=Status.PUBLISHED, index_letter="N")
    edit = client.get(f"/artist/{act.slug}/edit").content.decode()
    assert f'<a href="{act.get_absolute_url()}" class="cancel" data-cancel>Cancel</a>' in edit
    add = client.get("/artist/add").content.decode()
    assert '<a href="/account/" class="cancel" data-cancel>Cancel</a>' in add


def test_cancel_always_asks_when_the_form_came_back_with_problems(client, staff):
    page = client.post("/artist/add", {"title": ""}).content.decode()
    assert 'class="cancel" data-cancel data-unsaved>Cancel</a>' in page


def test_a_newly_chosen_picture_links_to_the_full_picture(client, staff):
    page = client.get("/artist/add").content.decode()
    assert '<a class="new-preview-link" target="_blank" rel="noopener"><img class="new-preview"' in page


def test_name_boxes_keep_their_suggestions_without_javascript(client, staff, things):
    page = client.get("/show/add").content.decode()
    assert 'name="venue"' in page and 'list="' in page and "<datalist id=" in page


def test_back_office_is_in_the_account_settings_menu_for_staff(client, staff):
    assert '<a href="/admin/">Back office</a>' in client.get("/account/settings").content.decode()


def test_article_summary_comes_after_the_description(client, staff):
    page = client.get("/article/add").content.decode()
    assert page.index('name="body"') < page.index('name="summary"')
