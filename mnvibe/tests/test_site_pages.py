"""Help and Submission Guidelines ship with the code (mnvibe.articles.pages_sync): saved from dev, loaded on deploy."""

import json

import pytest
from django.core.management import CommandError, call_command

from mnvibe.articles import pages_sync
from mnvibe.articles.models import Article

pytestmark = pytest.mark.django_db


def test_save_then_load_makes_another_database_match(tmp_path):
    help_page = Article.help()
    help_page.body = "<p>Dev's words.</p>"
    help_page.save()
    assert pages_sync.save(tmp_path) == []
    assert json.loads((tmp_path / "help.json").read_text(encoding="utf-8"))["body"] == "<p>Dev's words.</p>"
    assert pages_sync.differences(tmp_path) == []
    help_page.body = "<p>Changed on the server.</p>"
    help_page.save()
    assert pages_sync.differences(tmp_path) == [Article.HELP]
    assert pages_sync.load(tmp_path) == ["Help"]
    assert Article.help().body == "<p>Dev's words.</p>"
    assert pages_sync.load(tmp_path) == []  # already current


def test_save_warns_about_uploaded_pictures(tmp_path):
    guidelines = Article.guidelines()
    guidelines.body = '<p><img src="/files/2026-12/x.png" alt=""></p>'
    guidelines.save()
    assert any("uploaded file" in warning for warning in pages_sync.save(tmp_path))


def test_the_command_wont_load_over_dev(settings):
    settings.ENVIRONMENT = "dev"
    with pytest.raises(CommandError):
        call_command("site_pages")


def test_the_saved_files_are_the_projects_text():
    for page in pages_sync.PAGES:
        values = pages_sync.saved(page)
        assert values is not None and values["title"] and values["body"]
