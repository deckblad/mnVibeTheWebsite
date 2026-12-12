"""Content rules: pictures required on venues, shows, media and articles (not artists, promoters, labels or the Help page); titles without emoji, styled letters, "AAA" prefixes or ALL CAPS; the letter to sort by."""

import pytest

from mnvibe.articles.models import Article
from mnvibe.editing import forms

from .helpers import member

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("form, field", [(forms.VenueForm, "image"), (forms.EventForm, "flyer"), (forms.ReleaseForm, "cover"),
                                         (forms.ArticleForm, "image")])
def test_venues_shows_media_and_articles_need_a_picture(form, field):
    built = form(user=member("ann"))
    assert built.fields[field].required and built.fields[field].widget.is_required


@pytest.mark.parametrize("form", [forms.ArtistForm, forms.PromoterForm, forms.LabelForm])
def test_artists_promoters_and_labels_dont(form):
    assert not form(user=member("ann")).fields["image"].required


def test_the_help_page_doesnt():
    assert not forms.ArticleForm(instance=Article.help(), user=member("ann")).fields["image"].required


@pytest.mark.parametrize("title, ok", [("Warehouse Night", True), ("Night 🔥", False), ("𝐁𝐨𝐥𝐝 Night", False),
                                       ("AAA Rave", False), ("A.A.A Rave", False), ("Aaron", True), ("F♯ Minor", True)])
def test_titles_refuse_emoji_styled_letters_and_aaa_prefixes(title, ok):
    form = forms.ArtistForm(data={"title": title}, user=member("ann"))
    form.is_valid()
    assert ("title" not in form.errors) is ok


def test_all_caps_titles_are_refused_on_shows_media_and_venues_when_new_or_changed():
    from mnvibe.editing.titles import SHOUTING

    for form in (forms.EventForm, forms.ReleaseForm, forms.VenueForm):
        built = form(data={"title": "WAREHOUSE NIGHT"}, user=member(f"m{form.__name__}"))
        built.is_valid()
        assert SHOUTING in built.errors.get("title", [])
    built = forms.EventForm(data={"title": "DJ EP Night"}, user=member("dj"))
    built.is_valid()
    assert SHOUTING not in built.errors.get("title", [])


def test_an_all_caps_artist_name_is_asked_about_then_saved_on_ok(client, staff):
    from mnvibe.directory.models import Artist
    from mnvibe.editing import duplicates

    from .helpers import artist_data
    from .test_editing import management

    data = artist_data(title="SOPHIE", index_letter="S", status="published", slug="", **management("links"))
    page = client.post("/artist/add", data).content.decode()
    assert "This name is in ALL CAPS." in page and not Artist.objects.filter(title="SOPHIE").exists()
    client.post("/artist/add", {**data, duplicates.CONFIRMED: "1"})
    assert Artist.objects.filter(title="SOPHIE").exists()


def test_the_letter_to_sort_by_is_suggested_and_must_start_one_of_the_words():
    page = forms.ArtistForm(user=member("ann"))["index_letter"].as_widget()
    assert 'data-letter-from="id_title"' in page and 'data-skip="the dj dr mc mr mrs ms miss sir a an"' in page
    wrong = forms.ArtistForm(data={"title": "Danny Tenaglia", "index_letter": "Q"}, user=member("bea"))
    wrong.is_valid()
    assert wrong.errors["index_letter"] == ["Use the first letter of one of the name's words."]
    right = forms.ArtistForm(data={"title": "Danny Tenaglia", "index_letter": "t"}, user=member("cy"))
    right.is_valid()
    assert "index_letter" not in right.errors
