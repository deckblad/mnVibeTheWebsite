"""Help: the submission guidelines, an article shown only at /help, accepted by new members at sign-up."""

import pytest
from django.urls import reverse

from mnvibe.accounts.models import User
from mnvibe.articles.models import Article

from .helpers import member

pytestmark = pytest.mark.django_db

SIGNUP = {"email": "ann@example.com", "username": "ann", "display_name": "Ann Example",
          "password1": "a long Passphrase 42", "password2": "a long Passphrase 42"}


@pytest.fixture
def no_turnstile(settings):
    settings.TURNSTILE_SITE_KEY = settings.TURNSTILE_SECRET_KEY = ""


def test_the_help_article_comes_with_the_site_and_shows_at_help(client):
    help_article = Article.help()
    assert help_article.title == "Submission Guidelines" and help_article.page == Article.HELP
    page = client.get("/help").content.decode()
    assert "<h1>Help</h1>" in page and "<title>Help" in page and "Submission Guidelines" in page
    assert client.get(f"/article/{help_article.slug}").url == "/help"


def test_the_help_article_stays_out_of_the_article_lists(client):
    assert not Article.objects.published().filter(page=Article.HELP).exists()
    assert "Submission Guidelines" not in client.get(reverse("articles")).content.decode()
    assert "Submission Guidelines" not in client.get(reverse("feed-articles")).content.decode()
    assert "/help" not in client.get("/sitemap.xml").content.decode()


def test_the_account_menu_always_has_help_above_log_out_when_signed_in(client):
    signed_out = client.get("/").content.decode().split('aria-label="Account menu"')[1].split("</nav>")[0]
    assert signed_out.index(">Sign up</a></li>") < signed_out.index('<li><a href="/help">Help</a></li>')
    client.force_login(member("ann"))
    menu = client.get("/").content.decode().split('aria-label="Account menu"')[1].split("</nav>")[0]
    assert menu.index('<li><a href="/help">Help</a></li>') < menu.index(">Log out</button>")


def test_sign_up_shows_the_guidelines_and_needs_them_accepted(client, no_turnstile):
    page = client.get("/accounts/signup/").content.decode()
    assert '<section class="guidelines" tabindex="0" aria-labelledby="guidelines-title">' in page
    assert page.index('id="guidelines-title">Submission Guidelines</h2>') < page.index('name="guidelines"')
    refused = client.post("/accounts/signup/", SIGNUP)
    assert refused.status_code == 200 and not User.objects.exists()
    client.post("/accounts/signup/", {**SIGNUP, "guidelines": "on"})
    assert User.objects.get(username="ann").guidelines_accepted_at is not None


def test_members_from_before_have_no_acceptance_recorded():
    assert member("old").guidelines_accepted_at is None


def test_the_editor_headings_are_h2_h3_and_h4_and_survive_saving(settings):
    from mnvibe.core.html import clean_html

    assert settings.TINYMCE_DEFAULT_CONFIG["block_formats"] == "Paragraph=p; Heading=h2; Subheading=h3; Small heading=h4"
    assert clean_html("<h2>One</h2><h3>Two</h3><h4>Old</h4>") == "<h2>One</h2><h3>Two</h3><h4>Old</h4>"
