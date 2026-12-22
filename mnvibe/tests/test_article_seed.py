"""Stuff articles packaged with the code (mnvibe/articles/seed/), added on every deploy and after a legacy import."""

import json

import pytest

from mnvibe.accounts.models import Membership
from mnvibe.articles import seed
from mnvibe.articles.models import Article
from mnvibe.core.models import Status

from .helpers import member, png

pytestmark = pytest.mark.django_db


def test_export_then_load_into_a_fresh_database_keeps_byline_owner_picture_and_feature(tmp_path):
    folder = tmp_path / "package"
    writer = member("writer")
    article = Article(title="It's That New New", slug="its-new-new", summary="Hello!", body="<p>Hello and welcome</p>",
                      image_alt="Party", featured=True, status=Status.PUBLISHED, byline=writer)
    article.image.save("party.JPG", png("party.JPG"), save=False)
    article.save()
    Membership.objects.create(user=writer, item=article)
    assert seed.export(["its-new-new"], folder) == 1
    entry = json.loads((folder / "articles.json").read_text(encoding="utf-8"))[0]
    assert entry["byline"] == entry["owner"] == "writer" and entry["image"] == "its-new-new.jpg"

    article.delete()
    other = Article.objects.create(title="Imported", slug="imported", featured=True, status=Status.PUBLISHED)
    assert seed.load(folder) == ["It's That New New"]
    loaded = Article.objects.get(slug="its-new-new")
    assert loaded.byline == writer and loaded.body == "<p>Hello and welcome</p>" and loaded.image
    assert Membership.objects.get(object_id=loaded.pk, content_type__model="article").user == writer
    other.refresh_from_db()
    assert loaded.featured and not other.featured


def test_loading_again_changes_nothing_and_an_unknown_byline_stays_empty(tmp_path):
    folder = tmp_path / "package"
    folder.mkdir()
    (folder / "articles.json").write_text(json.dumps([{"slug": "hello", "title": "Hello", "body": "<p>Hi</p>",
                                                        "status": "published", "byline": "nobody", "owner": "nobody",
                                                        "published_at": None}]), encoding="utf-8")
    assert seed.load(folder) == ["Hello"]
    Article.objects.filter(slug="hello").update(body="<p>Edited on the server</p>")
    assert seed.load(folder) == []
    hello = Article.objects.get(slug="hello")
    assert hello.body == "<p>Edited on the server</p>" and hello.byline is None


def test_a_byline_and_owner_left_empty_are_filled_in_once_the_member_is_here(tmp_path):
    folder = tmp_path / "package"
    folder.mkdir()
    (folder / "articles.json").write_text(json.dumps([{"slug": "hello", "title": "Hello", "body": "<p>Hi</p>",
                                                        "status": "published", "byline": "deckblad", "owner": "deckblad",
                                                        "published_at": None}]), encoding="utf-8")
    assert seed.load(folder) == ["Hello"]  # a fresh database: the import hasn't brought members in yet
    assert Article.objects.get(slug="hello").byline is None
    deckblad = member("deckblad")
    assert seed.load(folder) == []
    hello = Article.objects.get(slug="hello")
    assert hello.byline == deckblad and Membership.objects.get(object_id=hello.pk, content_type__model="article").user == deckblad
