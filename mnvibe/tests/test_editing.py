"""The shared editing forms: who may use them, and that saving works."""

from pathlib import Path

import pytest
from django.conf import settings
from django.core.files.storage import default_storage
from django.utils import timezone

from mnvibe.accounts.models import User
from mnvibe.core.models import Status
from mnvibe.directory.models import Artist, Label
from mnvibe.events.models import Event
from mnvibe.legacy.models import LegacyPath
from mnvibe.releases.models import Release

from .helpers import artist_data, png

pytestmark = pytest.mark.django_db
PUBLISHED = Status.PUBLISHED


def management(prefix, total=0, initial=0):
    return {f"{prefix}-TOTAL_FORMS": total, f"{prefix}-INITIAL_FORMS": initial,
            f"{prefix}-MIN_NUM_FORMS": 0, f"{prefix}-MAX_NUM_FORMS": 1000}


def show_data(things, **extra):
    data = {
        "title": "Next Party", "starts_at_0": "2027-01-09", "starts_at_1": "22:00",
        "ends_at_0": "2027-01-10", "ends_at_1": "03:00",
        "venue": "black hart", "genres": "Techno",
        "status": PUBLISHED, "slug": "",
        **management("prices", 2), **management("lineup", 3), **management("presenters", 1), **management("links", 1),
        "prices-0-description": "Day of", "prices-0-amount": "20", "prices-0-order": "2",
        "prices-1-description": "Presale", "prices-1-amount": "15", "prices-1-order": "1",
        "lineup-0-artist": "mc two", "lineup-0-order": "2",
        "lineup-1-artist": "DJ Blue Funk", "lineup-1-order": "1",
        "lineup-2-artist": "", "lineup-2-order": "3",  # an empty row, numbered by the reorder script
        "presenters-0-name": "Jumpsuit (Promoter)",
        "links-0-url": "example.com/party",  # https:// is added
    }
    data.update(extra)
    return data


def test_anonymous_is_sent_to_login(client):
    response = client.get("/show/add")
    assert response.status_code == 302 and response["Location"].startswith("/accounts/login/")


def test_members_cannot_edit_or_delete_yet(client, things):
    client.force_login(User.objects.create_user("member", "m@example.com", "pw"))
    assert client.get("/show/add").status_code == 403
    assert client.get(f"/artist/{things['dj'].slug}/edit").status_code == 403
    assert client.post(f"/artist/{things['dj'].slug}/delete").status_code == 403
    assert Artist.objects.filter(pk=things["dj"].pk).exists()


def test_add_show_with_lineup_presenter_and_link(client, staff, things):
    response = client.post("/show/add", show_data(things))
    event = Event.objects.get(title="Next Party")
    assert response.status_code == 302 and response["Location"] == event.get_absolute_url()
    assert event.created_by == staff and event.status == PUBLISHED
    assert event.ends_at - event.starts_at == __import__("datetime").timedelta(hours=5)
    assert [s.artist.title for s in event.lineup.all()] == ["DJ Blue Funk", "MC Two"]  # by order
    assert [s.order for s in event.lineup.all()] == [1, 2]
    assert event.presenters.get().promoter == things["promoter"]
    assert event.links.get().url == "https://example.com/party"
    assert list(event.genres.all()) == [things["techno"]]
    assert event.venue == things["venue"]
    assert [str(p) for p in event.prices.all()] == ["Presale: $15.00", "Day of: $20.00"]
    assert "Presale: $15.00" in client.get(event.get_absolute_url()).content.decode()


def test_price_unknown_or_free(client, staff, things):
    client.post("/show/add", show_data(things, **management("prices")))
    event = Event.objects.get(title="Next Party")
    assert not event.prices.exists()
    assert "<h2>Price</h2>" not in client.get(event.get_absolute_url()).content.decode()
    client.post("/show/add", show_data(things, title="Free Party", **management("prices", 1), **{"prices-0-amount": "0", "prices-0-description": ""}))
    assert "<dd>Free</dd>" in client.get(Event.objects.get(title="Free Party").get_absolute_url()).content.decode()


@pytest.mark.parametrize("field, value", [
    ("lineup-2-artist", "DJ BLUE FUNK"),
    ("presenters-1-name", "jumpsuit"),
    ("links-1-url", "https://EXAMPLE.com/party"),
])
def test_duplicate_rows_are_refused(client, staff, things, field, value):
    data = show_data(things, **management("presenters", 2), **management("links", 2),
                     **{"presenters-1-name": "", "links-1-url": ""})
    data[field] = value
    response = client.post("/show/add", data)
    assert "Already in this list" in response.content.decode()
    assert not Event.objects.filter(title="Next Party").exists()


def test_duplicate_price_rows_are_refused(client, staff, things):
    response = client.post("/show/add", show_data(things, **{"prices-0-description": "presale", "prices-0-amount": "15"}))
    assert "Already in this list" in response.content.decode()


def test_genres_are_typed_with_commas(client, staff, things):
    client.post("/show/add", show_data(things, genres="house,  TECHNO, house"))
    assert set(Event.objects.get(title="Next Party").genres.all()) == {things["techno"], things["house"]}


def test_unknown_genre_is_an_error(client, staff, things):
    response = client.post("/show/add", show_data(things, genres="Techno, Polka"))
    assert "Unknown genre: Polka" in response.content.decode()
    assert not Event.objects.filter(title="Next Party").exists()


def test_presenter_box_finds_any_type(client, staff, things):
    label = Label.objects.create(title="Jumpsuit", status=PUBLISHED)  # same name as the promoter
    page = client.get("/show/add").content.decode()
    assert '<option value="Jumpsuit (Label)">' in page and '<option value="Jumpsuit (Promoter)">' in page
    assert "More than one" in client.post("/show/add", show_data(things, **{"presenters-0-name": "Jumpsuit"})).content.decode()
    client.post("/show/add", show_data(things, **{"presenters-0-name": "jumpsuit (label)"}))
    assert Event.objects.get(title="Next Party").presenters.get().label == label
    edit = client.get(Event.objects.get().get_absolute_url() + "/edit").content.decode()
    assert 'value="Jumpsuit (Label)"' in edit


def test_web_addresses_get_https(client, staff, things):
    client.post("/show/add", show_data(things, tickets_url="tickets.example.com/x"))
    event = Event.objects.get(title="Next Party")
    assert event.tickets_url == "https://tickets.example.com/x"
    assert 'type="url"' not in client.get(event.get_absolute_url() + "/edit").content.decode()


def test_unknown_artist_is_an_error_not_a_save(client, staff, things):
    response = client.post("/show/add", show_data(things, **{"lineup-0-artist": "Nobody Known"}))
    assert response.status_code == 200
    assert "No artist called" in response.content.decode()
    assert not Event.objects.filter(title="Next Party").exists()


def test_show_times(client, staff, things):
    # An end time earlier than the start on the same day is the next morning.
    client.post("/show/add", show_data(things, ends_at_0="2027-01-09", ends_at_1="02:00"))
    event = Event.objects.get(title="Next Party")
    assert timezone.localtime(event.ends_at).isoformat() == "2027-01-10T02:00:00-06:00"
    # Multi-day.
    client.post("/show/add", show_data(things, title="Festival", ends_at_0="2027-01-11", ends_at_1="23:00"))
    festival = Event.objects.get(title="Festival")
    assert festival.ends_at - festival.starts_at == __import__("datetime").timedelta(days=2, hours=1)
    # The end is required, and must be after the start.
    missing = client.post("/show/add", show_data(things, title="No End", ends_at_0="", ends_at_1=""))
    assert "This field is required" in missing.content.decode()
    before = client.post("/show/add", show_data(things, title="Backwards", ends_at_0="2027-01-08", ends_at_1="23:00"))
    assert "must end after it starts" in before.content.decode()
    same = client.post("/show/add", show_data(things, title="Same Time", ends_at_0="2027-01-09", ends_at_1="22:00"))
    assert "must end after it starts" in same.content.decode()  # not a 24-hour show
    missing_start = client.post("/show/add", show_data(things, title="No Start", starts_at_0="", starts_at_1=""))
    assert "This field is required" in missing_start.content.decode()
    assert not Event.objects.filter(title__in=["No End", "Backwards", "Same Time", "No Start"]).exists()


def test_rich_text_is_sanitized(client, staff, things):
    client.post("/show/add", show_data(things, body='<p onclick="x()">Hi<script>bad()</script></p>'))
    assert Event.objects.get(title="Next Party").body == "<p>Hi</p>"


def test_changing_the_address_keeps_the_old_one_working(client, staff, things):
    artist = things["dj"]
    old = artist.get_absolute_url()
    data = {"title": artist.title, "index_letter": artist.index_letter, "status": PUBLISHED,
            "slug": "blue-funk", **management("links")}
    assert client.post(f"/artist/{artist.slug}/edit", data).status_code == 302
    assert LegacyPath.objects.get(path=old).target == "/artist/blue-funk"
    assert client.get(old)["Location"] == "/artist/blue-funk"


def test_reserved_slug_is_refused(client, staff, things):
    data = {"title": "Add", "index_letter": "A", "status": PUBLISHED, "slug": "add", **management("links")}
    response = client.post(f"/artist/{things['dj'].slug}/edit", data)
    assert "reserved" in response.content.decode()


def test_drafts_are_previewed_by_moderators_only(client, staff, things):
    draft = Artist.objects.create(title="Secret Act", status=Status.DRAFT)
    page = client.get(draft.get_absolute_url())
    assert page.status_code == 200 and "<strong>Publication Status:</strong> Draft" in page.content.decode()
    client.logout()
    assert client.get(draft.get_absolute_url()).status_code == 404


def test_status_and_byline_sit_inside_the_content_card(client, staff):
    """Nothing between the title and the content card, so the card starts at the same height on every page."""
    from mnvibe.articles.models import Article

    article = Article.objects.create(title="Draft News", status=Status.DRAFT, byline=staff)
    artist = Artist.objects.create(title="Draft Act", status=Status.DRAFT)
    for item in (article, artist):
        page = client.get(item.get_absolute_url()).content.decode()
        between, card = page.split('<div class="content-card">', 1)
        assert "Publication Status" not in between and '<div class="notice item-status">' in card, item
    card = client.get(article.get_absolute_url()).content.decode().split('<div class="content-card">', 1)[1]
    assert card.index("Publication Status") < card.index(f"By {staff}")


def test_edit_link_only_for_editors(client, staff, things):
    """Beside the title, so the content below starts at the same height either way."""
    from mnvibe.cases.views import item_param

    dj = things["dj"]
    url = dj.get_absolute_url()
    title = client.get(url).content.decode().split('<div class="item-title">')[1].split("\n", 1)[0]
    # At the end of the title's line, after any RSS and Follow buttons; then Support Case (test_cases).
    assert title.startswith(f"<h1>{dj.title}</h1>") and title.endswith(
        f'<a class="title-edit" href="/artist/{dj.slug}/edit" aria-label="Edit {dj.title}">Edit</a>'
        f'<a class="title-edit" href="/help/cases/new?item={item_param(dj)}" aria-label="Support Case: {dj.title}">'
        'Support Case</a></div>')
    client.logout()
    assert "/edit" not in client.get(url).content.decode()


def test_delete_blocked_while_in_use(client, staff, things):
    client.post("/show/add", show_data(things))
    response = client.post(f"/artist/{things['dj'].slug}/delete")
    assert response.status_code == 200 and "Next Party" in response.content.decode()
    assert Artist.objects.filter(pk=things["dj"].pk).exists()


def test_delete(client, staff, things):
    response = client.post(f"/artist/{things['mc'].slug}/delete")
    assert response.status_code == 302 and response["Location"] == "/artists"
    assert not Artist.objects.filter(pk=things["mc"].pk).exists()


def test_back_office_sends_content_to_the_shared_form(client, staff, things):
    staff.is_superuser = True
    staff.save()
    response = client.get(f"/admin/directory/artist/{things['dj'].pk}/change/")
    assert response["Location"] == f"/artist/{things['dj'].slug}/edit"


def test_chosen_flyer_survives_a_form_with_errors(client, staff, things, media):
    import re
    bad = show_data(things, title="", flyer=png(), flyer_alt="A purple square")
    page = client.post("/show/add", bad).content.decode()
    assert "flyer.png</strong> is ready" in page
    token = re.search(r'name="flyer_pending" value="([^"]+)"', page)[1]
    pending = list((media / "pending").rglob("*.png"))
    assert len(pending) == 1

    client.post("/show/add", show_data(things, flyer_pending=token, flyer_alt="A purple square"))
    event = Event.objects.get(title="Next Party")
    assert event.flyer and default_storage.exists(event.flyer.name)
    assert not pending[0].exists()  # the waiting copy is gone


def test_pending_picture_belongs_to_its_uploader(client, staff, things, media):
    import re
    page = client.post("/show/add", show_data(things, title="", flyer=png(), flyer_alt="x")).content.decode()
    token = re.search(r'name="flyer_pending" value="([^"]+)"', page)[1]
    other = User.objects.create_user("other", "o@example.com", "pw", is_staff=True, is_superuser=True)
    client.force_login(other)
    client.post("/show/add", show_data(things, flyer_pending=token))
    assert not Event.objects.get(title="Next Party").flyer


def test_letter_to_sort_by_is_required(client, staff):
    data = {"title": "Sam Lofthus", "index_letter": "", "status": PUBLISHED, "slug": "", **management("links")}
    assert "This field is required" in client.post("/artist/add", data).content.decode()
    data["index_letter"] = "l"
    client.post("/artist/add", data)
    sam = Artist.objects.get(title="Sam Lofthus")
    assert (sam.index_letter, sam.sort_name) == ("L", "Lofthus, Sam")
    data.update(title="808 State", index_letter="8", slug="")
    client.post("/artist/add", data)
    assert Artist.objects.get(title="808 State").index_letter == "#"
    data.update(index_letter="?")
    assert "Use a letter A to Z" in client.post(f"/artist/{sam.slug}/edit", data).content.decode()


def test_alt_text_defaults_to_the_title(client, staff, things, media):
    client.post("/show/add", show_data(things, flyer=png(), flyer_alt=""))
    assert Event.objects.get(title="Next Party").flyer_alt == "Next Party"
    client.post("/show/add", show_data(things, title="Other Party", flyer=png(), flyer_alt="Purple flyer"))
    assert Event.objects.get(title="Other Party").flyer_alt == "Purple flyer"
    data = artist_data(image=png(), image_alt="", status=PUBLISHED, slug="", **management("links"))
    client.post("/artist/add", data)
    assert Artist.objects.get(title="Night Shift").image_alt == "Night Shift"
    page = client.get("/show/add").content.decode()
    assert 'data-default-from="id_title"' in page and not required(page, "flyer_alt")
    for name in ("starts_at", "ends_at"):
        assert required(page, name)


def required(page, name):
    """Is the field's box marked required (the asterisk)?"""
    return page.split(f'name="{name}')[0].rsplit('<div class="field', 1)[1].startswith(' required"')


def test_recording_type_and_label_by_name(client, staff):
    label = Label.objects.create(title="Æther Sound", status=PUBLISHED)
    data = {"kind": "", "title": "EP", "label": "æther sound", "status": PUBLISHED, "slug": "",
            **management("credits"), **management("links")}
    page = client.post("/media/add", data).content.decode()
    assert '<option value="" selected>—</option>' in page and not Release.objects.exists()  # Type is required
    data["kind"] = "release"
    assert client.post("/media/add", data).status_code == 302
    assert Release.objects.get(title="EP").label == label
    assert "No label called" in client.post("/media/add", {**data, "title": "EP2", "label": "Nobody"}).content.decode()


# --- The form itself: Cancel, previews, suggestions, field order --------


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
    assert '<a class="new-preview-link" data-alt="New picture, not saved yet (opens in a new tab)"></a>' in page
    rows = (Path(settings.BASE_DIR) / "mnvibe/editing/static/editing/rows.js").read_text()
    assert 'link.target = "_blank"' in rows and 'preview.alt = link.dataset.alt' in rows


def test_name_boxes_keep_their_suggestions_without_javascript(client, staff, things):
    page = client.get("/show/add").content.decode()
    assert 'name="venue"' in page and 'list="' in page and "<datalist id=" in page


def test_article_summary_comes_after_the_description(client, staff):
    page = client.get("/article/add").content.decode()
    assert page.index('name="body"') < page.index('name="summary"')


def test_featuring_an_article_in_the_edit_form_unfeatures_the_last_one(client, staff):
    from mnvibe.articles.models import Article

    old = Article.objects.create(title="Old News", status=PUBLISHED, byline=staff, featured=True)
    new = Article.objects.create(title="New News", status=PUBLISHED, byline=staff)
    data = {"title": "New News", "byline": staff.pk, "summary": "", "image_alt": "", "body": "<p>Hi</p>",
            "featured": "on", "status": PUBLISHED, "slug": new.slug, **management("links")}
    response = client.post(f"{new.get_absolute_url()}/edit", data)
    assert response.status_code == 302
    old.refresh_from_db()
    new.refresh_from_db()
    assert new.featured and not old.featured
    new.save()  # saved again, it stays the featured one
    assert list(Article.objects.filter(featured=True)) == [new]


# --- Every add and edit page opens ------------------------------------------
def test_the_ticketing_url_is_at_the_bottom_of_the_price_section(client, staff, things):
    page = client.get("/show/add").content.decode()
    price = page.split('<fieldset data-rows="prices">')[1].split("</fieldset>")[0]
    assert price.index("data-add") < price.index("Ticketing URL") and 'name="tickets_url"' in price


def test_every_add_and_edit_page_opens(client, staff, things):
    """A smoke test: each kind's add form, and the edit form of one item of each kind."""
    from mnvibe.articles.models import Article
    from mnvibe.editing.views import KINDS

    for kind in KINDS:
        response = client.get(f"/{kind}/add")
        assert response.status_code == 200, kind
    items = [things["venue"], things["dj"], things["promoter"],
             Label.objects.create(title="Deep Cuts", status=Status.PUBLISHED),
             Event.objects.create(title="Night Out", status=Status.PUBLISHED),
             Release.objects.create(title="Mix One", status=Status.PUBLISHED),
             Article.objects.create(title="News", status=Status.PUBLISHED, byline=staff)]
    for item in items:
        assert client.get(f"{item.get_absolute_url()}/edit").status_code == 200, item
    assert client.get(f"/genre/{things['techno'].slug}/edit").status_code == 200


def test_editor_allows_no_inline_styles(settings):
    """Pasted colors and backgrounds are dropped in the editor too, not only on save."""
    assert settings.TINYMCE_DEFAULT_CONFIG["valid_styles"] == {"*": ""}


def test_editor_uses_the_browser_spell_checker(settings):
    """Spelling is checked by the browser, and a right-click opens the browser's menu with its suggestions."""
    config = settings.TINYMCE_DEFAULT_CONFIG
    assert config["browser_spellcheck"] is True
    assert config["contextmenu"] is False


def test_remove_picture_removes_it_at_once(client, staff):
    act = Artist.objects.create(title="Night Shift", status=PUBLISHED, index_letter="N",
                                image=default_storage.save("2026-01/photo.png", png("photo.png")))
    page = client.get(f"/artist/{act.slug}/edit").content.decode()
    url = f"/artist/{act.slug}/remove-picture/image"
    assert f'class="remove-picture" data-url="{url}"' in page
    assert client.get(url).status_code == 404  # only by POST
    response = client.post(url)
    assert response.json() == {"removed": True}
    act.refresh_from_db()
    assert not act.image and act.title == "Night Shift"  # nothing else was saved


def test_members_whose_changes_are_reviewed_remove_pictures_at_once_too(client):
    from mnvibe.accounts import roles

    from .helpers import member, on_team

    ann = member("ann", roles.USER, roles.CONTRIBUTOR)
    act = Artist.objects.create(title="Night Shift", status=PUBLISHED, index_letter="N",
                                image=default_storage.save("2026-01/photo.png", png("photo.png")))
    on_team(ann, act)
    client.force_login(ann)
    assert "remove-picture" in client.get(f"/artist/{act.slug}/edit").content.decode()
    assert client.post(f"/artist/{act.slug}/remove-picture/image").status_code == 200
    act.refresh_from_db()
    assert not act.image and act.status == PUBLISHED
    client.force_login(member("bob", roles.USER, roles.CONTRIBUTOR))  # not theirs
    assert client.post(f"/artist/{act.slug}/remove-picture/image").status_code == 403
