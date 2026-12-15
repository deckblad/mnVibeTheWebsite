"""Grouped reviews: a new show (or media item) with the new things it uses, reviewed as one."""

import pytest
from django.core.management import call_command

from mnvibe.core.models import Status
from mnvibe.directory.models import Artist, Promoter, Venue
from mnvibe.events.models import Event
from mnvibe.moderation import notify
from mnvibe.moderation.models import Submission

pytestmark = pytest.mark.django_db


@pytest.fixture
def mock(settings):
    settings.ENVIRONMENT = "dev"
    Venue.objects.create(title="Black Hart", status=Status.PUBLISHED)
    Artist.objects.create(title="DJ Blue Funk", status=Status.PUBLISHED)
    call_command("mock_data", stdout=None)


def ana_show():
    show = Event.objects.get(title="Mock Night One")
    lead = Submission.objects.get(changes__object_id=show.pk, changes__content_type__model="event")
    return show, lead


def used():
    return [Venue.objects.get(title="Mock Warehouse"), Promoter.objects.get(title="Mock Collective"),
            Artist.objects.get(title="DJ Mockingbird")]


def test_queue_groups_a_show_with_its_new_things_and_counts_it_once(client, staff, mock):
    _show, lead = ana_show()
    assert len(notify.waiting_for(staff)) == 5  # Ana's group, Ben's show, Cy's two media items and Cy's group
    page = client.get("/moderation/").content.decode()
    group = page.split(f'value="{lead.pk}"')[1].split('<input type="checkbox"')[0]
    for item in used():
        assert f">{item}</a>" in group
    assert page.count('name="selected"') == 5
    assert "Content (5)" in page


def test_approving_the_show_publishes_what_it_uses(client, staff, mock):
    show, lead = ana_show()
    page = client.post("/moderation/", {"action": "approve", "selected": [lead.pk]}, follow=True).content.decode()
    # The message links to what was published: the show, standing for the new things grouped under it.
    message = page.split('<div role="status" class="toasts">')[1].split("</div>\n</div>")[0]
    assert f'<li><a href="{show.get_absolute_url()}">Mock Night One</a></li>' in message
    assert "Mock Warehouse" not in message
    show.refresh_from_db()
    assert show.status == Status.PUBLISHED
    for item in used():
        item.refresh_from_db()
        assert item.status == Status.PUBLISHED, item
    assert Submission.objects.filter(submitter=lead.submitter, state=Submission.State.APPROVED).count() == 4


def test_rejecting_the_show_rejects_them_with_the_note_on_the_show_only(client, staff, mock):
    show, lead = ana_show()
    client.post(f"/moderation/{lead.pk}/", {"decision": "reject", "note": "Wrong date."})
    show.refresh_from_db()
    assert (show.status, show.moderation_note) == (Status.REJECTED, "Wrong date.")
    for item in used():
        item.refresh_from_db()
        assert (item.status, item.moderation_note) == (Status.REJECTED, ""), item
    # Fixed and sent again by the member, the show brings them back with it; approving publishes all four.
    client.force_login(lead.submitter)
    show.status = Status.PENDING
    show.save()
    again = Submission.objects.create(submitter=lead.submitter, state=Submission.State.PENDING,
                                      submitted_at=lead.submitted_at)
    again.changes.create(content_type=lead.changes.get().content_type, object_id=show.pk, action="create")
    client.force_login(staff)
    client.post(f"/moderation/{again.pk}/", {"decision": "approve"})
    for item in used():
        item.refresh_from_db()
        assert item.status == Status.PUBLISHED, item


def test_a_grouped_item_is_reviewed_with_its_show(client, staff, mock):
    _show, lead = ana_show()
    venue = Submission.objects.get(changes__object_id=used()[0].pk, changes__content_type__model="venue")
    page = client.get(f"/moderation/{venue.pk}/").content.decode()
    assert f'href="/moderation/{lead.pk}/"' in page and 'value="approve"' not in page
    client.post(f"/moderation/{venue.pk}/", {"decision": "approve"})  # ignored: decided with the show
    venue.refresh_from_db()
    assert venue.state == Submission.State.PENDING
    page = client.get(f"/moderation/{lead.pk}/").content.decode()
    assert all(f">{item}</a>" in page for item in used())


def test_media_groups_its_new_artist_and_label(client, staff, mock):
    from mnvibe.directory.models import Label
    from mnvibe.releases.models import Release

    lp = Release.objects.get(title="Mock Debut LP")
    assert lp.label.title == "Mock Records"
    lead = Submission.objects.get(changes__object_id=lp.pk, changes__content_type__model="release")
    page = client.post(f"/moderation/{lead.pk}/", {"decision": "approve"}, follow=True).content.decode()
    message = page.split('<div role="status" class="toasts">')[1].split("</div>\n</div>")[0]
    assert '<a href="/media/mock-debut-lp">Mock Debut LP</a>' in message and "Mock Records" not in message
    for item in (lp, Artist.objects.get(title="Mock Synth Unit"), Label.objects.get(title="Mock Records")):
        item.refresh_from_db()
        assert item.status == Status.PUBLISHED, item


def test_deleting_the_show_deletes_what_it_brought(client, staff, mock):
    _show, lead = ana_show()
    client.post("/moderation/", {"action": "delete", "selected": [lead.pk]})
    assert not Event.objects.filter(title="Mock Night One").exists()
    assert not Venue.objects.filter(title="Mock Warehouse").exists()
    assert not Artist.objects.filter(title="DJ Mockingbird").exists()
    assert Venue.objects.filter(title="Black Hart").exists()


def test_new_things_a_waiting_show_drops_are_deleted(client, things):
    from mnvibe.accounts import roles

    from .helpers import member
    from .test_editing import show_data

    ann = member("ann", roles.USER, roles.CONTRIBUTOR)
    client.force_login(ann)
    client.post("/venue/add", {"title": "New Hall", "index_letter": "N", "body": "", "image_alt": "",
                               "street": "1 Main St", "city": "Minneapolis", "state": "MN", "postal_code": "55401",
                               "links-TOTAL_FORMS": "0", "links-INITIAL_FORMS": "0"})
    hall = Venue.objects.get(title="New Hall")
    client.post("/show/add", show_data(things, venue="New Hall"))
    show = Event.objects.get(title="Next Party")
    assert show.venue == hall and show.status == Status.PENDING
    unchanged_rows = {f"{p}-{k}": "0" for p in ("prices", "lineup", "presenters", "links")
                      for k in ("TOTAL_FORMS", "INITIAL_FORMS")}
    client.post(f"/show/{show.slug}/edit", show_data(things, venue="black hart", **unchanged_rows))  # a published one
    assert not Venue.objects.filter(pk=hall.pk).exists()
    assert not Submission.objects.filter(changes__object_id=hall.pk, changes__content_type__model="venue").exists()
    assert Venue.objects.filter(title="Black Hart").exists()


def test_dropped_new_things_stay_if_published_or_used_elsewhere(client, mock):
    from mnvibe.moderation import groups

    show, _lead = ana_show()
    venue = Venue.objects.get(title="Mock Warehouse")
    Event.objects.create(title="Other", starts_at=show.starts_at, ends_at=show.ends_at, venue=venue)
    dj = Artist.objects.get(title="DJ Mockingbird")
    before = groups.uses(show)
    show.venue = None
    show.save()
    show.lineup.all().delete()
    assert groups.drop_unused(show, before) == [dj]
    assert Venue.objects.filter(pk=venue.pk).exists()  # another show uses it
    assert not Artist.objects.filter(pk=dj.pk).exists()  # dropped, new, unused: deleted
    assert Promoter.objects.filter(title="Mock Collective").exists()  # still presenting it


def test_edit_form_knows_what_dropping_would_delete(client, mock):
    show, lead = ana_show()
    client.force_login(lead.submitter)
    page = client.get(f"/show/{show.slug}/edit").content.decode()
    assert 'id="only-here"' in page
    for label in ("Mock Warehouse (venue)", "DJ Mockingbird (artist)", "Mock Collective (promoter)"):
        assert label in page
    # Mock Night Two uses published things only: no warning to give.
    two = Event.objects.get(title="Mock Night Two")
    client.force_login(two.memberships.get().user)
    assert 'id="only-here"' not in client.get(f"/show/{two.slug}/edit").content.decode()
