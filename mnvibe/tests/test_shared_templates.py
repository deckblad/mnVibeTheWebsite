"""The shared template pieces: the panel tag, linked names, edit addresses and teasers."""

import pytest
from django.template import Context, Template

from mnvibe.accounts import roles
from mnvibe.articles.models import Article
from mnvibe.core.models import Genre, Status
from mnvibe.directory.models import Artist, Label, Promoter
from mnvibe.moderation.models import Submission

from .helpers import artist_data, member
from .test_series import repeating

pytestmark = pytest.mark.django_db


def render(source, **context):
    return Template("{% load mnvibe %}" + source).render(Context(context))


def test_panel_heading_label_and_classes():
    html = render('{% panel title %}<p>{{ body }}</p>{% endpanel %}', title="Info & <More>", body="a < b")
    assert html == ('<section class="block">\n<h2>Info &amp; &lt;More&gt;</h2>\n<div class="panel">\n'
                    "<p>a &lt; b</p>\n</div>\n</section>")
    html = render('{% panel label="Audio" css="lineup-panel" %}x{% endpanel %}')
    assert html == '<section class="block lineup-panel" aria-label="Audio">\n<div class="panel">\nx\n</div>\n</section>'


def test_linked_names_are_escaped_links():
    a = Artist.objects.create(title="Tom & <Jerry>", status=Status.PUBLISHED)
    b = Artist.objects.create(title="Bea", status=Status.PUBLISHED)
    assert render("{% linked_names people %}", people=[a, b]) == (
        f'<a href="{a.get_absolute_url()}">Tom &amp; &lt;Jerry&gt;</a>, <a href="{b.get_absolute_url()}">Bea</a>')


def test_edit_url_for_content_and_genres():
    assert Artist.objects.create(title="Night Shift").edit_url == "/artist/night-shift/edit"
    assert Genre.objects.create(name="Deep House").edit_url == "/genre/deep-house/edit"


def test_teaser_is_the_summary_or_the_start_of_the_body():
    assert Article(summary="<p>Short.</p>", body="<p>Long.</p>").teaser == "<p>Short.</p>"
    words = " ".join(f"w{i}" for i in range(60))
    teaser = Article(summary="", body=f"<p>{words}</p>").teaser
    assert teaser.startswith("<p>w0 w1") and "w39 …</p>" in teaser and "w40" not in teaser


@pytest.mark.parametrize("model, kind", [(Artist, "artist"), (Label, "label"), (Promoter, "promoter")])
def test_directory_edit_forms(client, staff, model, kind):
    page = client.get(f"/{kind}/add").content.decode()
    assert f"<legend>{model._meta.verbose_name.title()}</legend>" in page
    assert 'name="title"' in page and 'name="index_letter"' in page and 'name="slug"' in page
    assert "<legend>Links</legend>" in page and "<legend>Publishing</legend>" in page
    assert client.post(f"/{kind}/add", artist_data(status="published")).status_code == 302
    assert model.objects.get().title == "Night Shift"


def test_delete_page_offers_editing_instead(client, staff):
    act = Artist.objects.create(title="Night Shift", status=Status.PUBLISHED)
    assert f'<a href="{act.edit_url}">edit it</a>' in client.get(f"/artist/{act.slug}/delete").content.decode()


def test_moderator_can_correct_a_submission_on_the_review_page(client):
    client.force_login(member("ann", roles.USER, roles.CONTRIBUTOR))
    client.post("/artist/add", artist_data())
    submission = Submission.objects.get()
    client.force_login(member("mod", roles.USER, roles.CONTRIBUTOR, roles.MODERATOR))
    page = client.get(f"/moderation/{submission.pk}/").content.decode()
    assert 'name="p0-title" value="Night Shift"' in page  # the edit form itself, on the review page


def test_series_dates_link_to_their_edit_pages(client, staff, things):
    client.post("/show/add", repeating(things))
    page = client.get("/show/next-party").content.decode()
    assert '<a href="/show/next-party-2027-02-13/edit" aria-label="Edit Sat, Feb 13th 2027, 10pm' in page
