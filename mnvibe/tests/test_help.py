"""Help and Submission Guidelines: articles shown only at /help and /help/guidelines; the guidelines are accepted when
applying to post (test_applications)."""

import pytest
from django.urls import reverse

from mnvibe.articles.models import Article

from .helpers import member

pytestmark = pytest.mark.django_db

def test_the_help_article_comes_with_the_site_and_shows_at_help(client):
    help_article = Article.help()
    assert help_article.title == "Help" and help_article.page == Article.HELP
    page = client.get("/help").content.decode()
    assert "<h1>Help</h1>" in page and "<title>Help" in page and "<h2>About</h2>" in page
    assert client.get(f"/article/{help_article.slug}").url == "/help"
    assert "https://github.com/mnVibe/mnVibeTheWebsite" in page and "github.com/deckblad" not in page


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


def test_the_guidelines_article_shows_only_at_guidelines_and_heads_every_add_and_edit_form(client, django_user_model):
    guidelines = Article.guidelines()
    assert guidelines.title == "Submission Guidelines" and guidelines.page == Article.GUIDELINES
    page = client.get("/help/guidelines").content.decode()
    assert "<h1>Help</h1>" in page and "<title>Help: Submission Guidelines" in page and "<h3>General</h3>" in page
    assert '<a href="/help/guidelines" aria-current="page">Submission Guidelines</a>' in page  # Help's tab
    assert '<a href="/help">About</a>' in page and "Cases (" not in page  # signed out: no Cases tab
    assert client.get(f"/article/{guidelines.slug}").url == "/help/guidelines"
    old = client.get("/guidelines")
    assert old.status_code == 301 and old.url == "/help/guidelines"  # its address at launch
    assert not Article.objects.published().filter(page=Article.GUIDELINES).exists()
    client.force_login(django_user_model.objects.create_superuser("boss", "boss@example.com", "x" * 20))
    link = '<p class="guidelines-link"><a href="/help/guidelines">Submission Guidelines</a></p>'
    assert link in client.get("/show/add").content.decode()
    assert link in client.get(f"/article/{guidelines.slug}/edit").content.decode()


def test_members_from_before_have_no_acceptance_recorded():
    assert member("old").guidelines_accepted_at is None


def test_the_editor_headings_are_h2_h3_and_h4_and_survive_saving(settings):
    from mnvibe.core.html import clean_html

    assert settings.TINYMCE_DEFAULT_CONFIG["block_formats"] == "Paragraph=p; Heading=h2; Subheading=h3; Small heading=h4"
    assert clean_html("<h2>One</h2><h3>Two</h3><h4>Old</h4>") == "<h2>One</h2><h3>Two</h3><h4>Old</h4>"
