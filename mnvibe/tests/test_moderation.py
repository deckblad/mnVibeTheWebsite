"""The review queue: approving, rejecting, held changes to published items,
discarding them, and the notification emails."""

import re
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from django.core.files.storage import default_storage

from mnvibe.accounts import roles
from mnvibe.accounts.models import Notifications
from mnvibe.core.models import Status
from mnvibe.directory.models import Artist
from mnvibe.moderation import notify
from mnvibe.moderation.models import Change, Submission

from .helpers import artist_data, member, on_team, png

pytestmark = pytest.mark.django_db
CHICAGO = ZoneInfo("America/Chicago")


@pytest.fixture
def people():
    ann = member("ann", roles.USER, roles.CONTRIBUTOR)
    mod = member("mod", roles.USER, roles.CONTRIBUTOR, roles.MODERATOR)
    return ann, mod


def opt_in(user, **choices):
    Notifications.objects.update_or_create(user=user, defaults=choices)


def published_artist(owner, title="Night Shift"):
    act = Artist.objects.create(title=title, status=Status.PUBLISHED, index_letter="N")
    on_team(owner, act)
    return act


def edit_data(act, **extra):
    return artist_data(**{"title": act.title, "slug": act.slug, **extra})


# --- New items ------------------------------------------------------------
def test_new_item_waits_in_the_queue_and_approving_publishes_it(client, people, mailoutbox,
                                                                django_capture_on_commit_callbacks):
    ann, mod = people
    opt_in(mod, queue=Notifications.Queue.EACH)
    opt_in(ann, published=True, rejected=True)
    client.force_login(ann)
    with django_capture_on_commit_callbacks(execute=True):
        client.post("/artist/add", artist_data())
    act = Artist.objects.get()
    submission = Submission.objects.get()
    assert [m.to for m in mailoutbox] == [["mod@example.com"]]
    assert "Waiting for review: Night Shift" in mailoutbox[0].subject
    assert f"/moderation/{submission.pk}/" in mailoutbox[0].body

    assert client.get("/moderation/").status_code == 403  # members don't moderate
    client.force_login(mod)
    queue = client.get("/moderation/").content.decode()
    assert f'<a href="/moderation/{submission.pk}/">Night Shift</a>' in queue
    assert "<td>Artist</td>" in queue and "<td>Pending review</td>" in queue and "<td>ann (ann)</td>" in queue
    menu = client.get("/account/").content.decode().split('aria-label="Account menu"')[1].split("</nav>")[0]
    assert menu.index('<a href="/account/profile">Account</a>') < menu.index('<a href="/moderation/">Moderation (1)</a>')         < menu.index(">Log out<")
    assert '<nav aria-label="Account menu" data-waiting="1">' in client.get("/account/").content.decode()  # badge
    page = client.get(f"/moderation/{submission.pk}/").content.decode()
    assert "Preview the page" in page and ">Approve</button>" in page
    # The way back to the list sits first on the line with the preview link, inside the card.
    assert '<a href="/moderation/">Back to Moderation</a> · <a href="' in page and "Back to Content" not in page

    with django_capture_on_commit_callbacks(execute=True):
        response = client.post(f"/moderation/{submission.pk}/", {"decision": "approve"})
    assert response["Location"] == "/moderation/"
    act.refresh_from_db()
    submission.refresh_from_db()
    assert act.status == Status.PUBLISHED
    assert (submission.state, submission.reviewed_by) == (Submission.State.APPROVED, mod)
    assert mailoutbox[-1].to == ["ann@example.com"] and mailoutbox[-1].subject.endswith("Published: Night Shift")
    assert "approved" not in mailoutbox[-1].body.lower()
    assert "No submissions." in client.get("/moderation/").content.decode()


def test_no_emails_unless_asked_for(client, people, mailoutbox, django_capture_on_commit_callbacks):
    ann, mod = people
    client.force_login(ann)
    with django_capture_on_commit_callbacks(execute=True):
        client.post("/artist/add", artist_data())
    client.force_login(mod)
    with django_capture_on_commit_callbacks(execute=True):
        client.post(f"/moderation/{Submission.objects.get().pk}/", {"decision": "approve"})
    assert mailoutbox == []


def test_rejecting_keeps_the_item_with_the_note(client, people, mailoutbox, django_capture_on_commit_callbacks):
    ann, mod = people
    opt_in(ann, published=True, rejected=True)
    client.force_login(ann)
    client.post("/artist/add", artist_data())
    act = Artist.objects.get()
    client.force_login(mod)
    with django_capture_on_commit_callbacks(execute=True):
        client.post(f"/moderation/{Submission.objects.get().pk}/", {"decision": "reject", "note": "Add a photo."})
    act.refresh_from_db()
    assert act.status == Status.REJECTED and act.moderation_note == "Add a photo."
    assert "Not published: Night Shift" in mailoutbox[-1].subject and "Add a photo." in mailoutbox[-1].body

    client.force_login(ann)
    page = client.get(act.get_absolute_url()).content.decode()
    assert "<strong>Publication Status:</strong> Rejected" in page and "Add a photo." in page
    my = client.get("/account/rejected").content.decode()
    assert '<h2 class="visually-hidden">My Rejected Content</h2>' in my and "Note: Add a photo." in my and ">My Rejected Content (1)</a>" in my

    # Fixing it sends it back for review.
    client.post(f"/artist/{act.slug}/edit", edit_data(act, body="<p>Now with more.</p>"))
    act.refresh_from_db()
    assert act.status == Status.PENDING
    assert Submission.objects.filter(state=Submission.State.PENDING).count() == 1


# --- Changes to published items ------------------------------------------
def test_changes_to_a_published_item_are_held(client, people):
    ann, _ = people
    act = published_artist(ann)
    client.force_login(ann)
    form = client.get(f"/artist/{act.slug}/edit").content.decode()
    assert "A moderator reviews your changes before they appear" in form
    response = client.post(f"/artist/{act.slug}/edit", edit_data(act, title="Night Shift Crew"))
    assert response["Location"] == act.get_absolute_url()
    act.refresh_from_db()
    assert act.title == "Night Shift" and act.status == Status.PUBLISHED  # the public page is unchanged
    change = Change.objects.get()
    assert change.action == Change.Action.UPDATE and change.submission.submitter == ann

    page = client.get(act.get_absolute_url()).content.decode()
    assert "Your changes to this page are waiting for review" in page
    assert "your changes are waiting for review" in client.get("/account/").content.decode()
    again = client.get(f"/artist/{act.slug}/edit").content.decode()
    assert 'value="Night Shift Crew"' in again and "Discard my changes" in again

    # Saving again replaces the held version; still one submission.
    client.post(f"/artist/{act.slug}/edit", edit_data(act, title="The Night Shift"))
    assert Change.objects.count() == 1 and Change.objects.get().data["post"]["title"] == ["The Night Shift"]
    client.logout()
    assert "waiting for review" not in client.get(act.get_absolute_url()).content.decode()


def test_review_shows_what_would_change_and_approving_applies_it(client, people):
    ann, mod = people
    act = published_artist(ann)
    client.force_login(ann)
    client.post(f"/artist/{act.slug}/edit", edit_data(act, title="Night Shift Crew"))
    submission = Submission.objects.get()
    client.force_login(mod)
    assert "<td>Published, changes waiting</td>" in client.get("/moderation/").content.decode()
    page = client.get(f"/moderation/{submission.pk}/").content.decode()
    assert "Published now" in page and "<td>Night Shift</td><td>Night Shift Crew</td>" in page
    client.post(f"/moderation/{submission.pk}/", {"decision": "approve"})
    act.refresh_from_db()
    assert act.title == "Night Shift Crew" and act.status == Status.PUBLISHED
    assert Submission.objects.get().state == Submission.State.APPROVED


def test_rejected_changes_go_back_to_the_member(client, people, django_capture_on_commit_callbacks, mailoutbox):
    ann, mod = people
    opt_in(ann, published=True, rejected=True)
    act = published_artist(ann)
    client.force_login(ann)
    client.post(f"/artist/{act.slug}/edit", edit_data(act, title="Wrong Name"))
    rejected = Submission.objects.get()
    client.force_login(mod)
    with django_capture_on_commit_callbacks(execute=True):
        client.post(f"/moderation/{rejected.pk}/", {"decision": "reject", "note": "That's not their name."})
    act.refresh_from_db()
    assert act.title == "Night Shift" and act.status == Status.PUBLISHED  # the page never changed
    assert "your changes are kept for you" in mailoutbox[-1].body

    # Ann sees them sent back, with the note, and can fix and send them again.
    client.force_login(ann)
    assert "sent your changes to this page back to you" in client.get(act.get_absolute_url()).content.decode()
    assert "your changes were sent back to you" in client.get("/account/").content.decode()
    form = client.get(f"/artist/{act.slug}/edit").content.decode()
    assert 'value="Wrong Name"' in form and "not their name." in form and "Discard my changes" in form
    client.post(f"/artist/{act.slug}/edit", edit_data(act, title="Night Shift Crew"))
    rejected.refresh_from_db()
    assert rejected.state == Submission.State.REJECTED  # still on record
    assert Change.objects.get(submission=rejected).data is None
    again = Submission.objects.get(state=Submission.State.PENDING)
    assert Change.objects.get(submission=again).data["post"]["title"] == ["Night Shift Crew"]
    assert "sent your changes" not in client.get(act.get_absolute_url()).content.decode()


def test_sent_back_changes_can_be_discarded(client, people):
    ann, mod = people
    act = published_artist(ann)
    client.force_login(ann)
    client.post(f"/artist/{act.slug}/edit", edit_data(act, title="Wrong Name"))
    client.force_login(mod)
    client.post(f"/moderation/{Submission.objects.get().pk}/", {"decision": "reject"})
    client.force_login(ann)
    client.post(f"/artist/{act.slug}/discard")
    assert Submission.objects.get().state == Submission.State.REJECTED
    form = client.get(f"/artist/{act.slug}/edit").content.decode()
    assert 'value="Night Shift"' in form and "Discard my changes" not in form


def test_discard_my_changes(client, people):
    ann, _ = people
    act = published_artist(ann)
    client.force_login(ann)
    client.post(f"/artist/{act.slug}/edit", edit_data(act, title="Night Shift Crew"))
    response = client.post(f"/artist/{act.slug}/discard")
    assert response["Location"] == act.get_absolute_url()
    assert Submission.objects.get().state == Submission.State.WITHDRAWN
    form = client.get(f"/artist/{act.slug}/edit").content.decode()
    assert 'value="Night Shift"' in form and "Discard my changes" not in form


def test_a_held_picture_survives_until_published(client, people):
    ann, mod = people
    act = published_artist(ann)
    client.force_login(ann)
    client.post(f"/artist/{act.slug}/edit", {**edit_data(act), "image": png("new.png"), "image_alt": "New photo"})
    held_path = Change.objects.get().data["files"]["image"]
    assert held_path.startswith("held/") and default_storage.exists(held_path)
    act.refresh_from_db()
    assert not act.image
    client.force_login(mod)
    client.post(f"/moderation/{Submission.objects.get().pk}/", {"decision": "approve"})
    act.refresh_from_db()
    assert act.image and act.image.name.endswith(".png") and act.image_alt == "New photo"
    assert not default_storage.exists(held_path)


def test_changes_that_no_longer_fit_are_not_published(client, people):
    ann, mod = people
    act = published_artist(ann)
    client.force_login(ann)
    client.post(f"/artist/{act.slug}/edit", edit_data(act, title="Night Shift Crew"))
    change = Change.objects.get()
    change.data["post"]["title"] = [""]  # as if the form had changed underneath it
    change.save()
    client.force_login(mod)
    page = client.post(f"/moderation/{change.submission.pk}/", {"decision": "approve"}).content.decode()
    assert "can't be published as they are" in page
    act.refresh_from_db()
    assert act.title == "Night Shift" and Submission.objects.get().state == Submission.State.PENDING


def test_conflict_warning_when_the_page_changed_meanwhile(client, people):
    ann, mod = people
    act = published_artist(ann)
    client.force_login(ann)
    client.post(f"/artist/{act.slug}/edit", edit_data(act, title="Night Shift Crew"))
    act.body = "<p>Edited by someone else.</p>"
    act.save()
    client.force_login(mod)
    page = client.get(f"/moderation/{Submission.objects.get().pk}/").content.decode()
    assert "after these changes were started" in page


def test_trusted_members_changes_are_not_held(client):
    tia = member("tia", roles.USER, roles.CONTRIBUTOR, roles.TRUSTED)
    act = published_artist(tia)
    client.force_login(tia)
    client.post(f"/artist/{act.slug}/edit", edit_data(act, title="Night Shift Crew"))
    act.refresh_from_db()
    assert act.title == "Night Shift Crew"
    # Recorded as history, published straight away; nothing waits.
    assert not Submission.objects.filter(state=Submission.State.PENDING).exists()


# --- Daily summary ---------------------------------------------------------
def test_daily_summary_goes_once_after_eight_with_something_waiting(client, people, mailoutbox,
                                                                    django_capture_on_commit_callbacks):
    ann, mod = people
    opt_in(mod, queue=Notifications.Queue.DAILY)
    client.force_login(ann)
    client.post("/artist/add", artist_data())
    early = datetime(2027, 1, 5, 7, 30, tzinfo=CHICAGO)
    later = datetime(2027, 1, 5, 9, 15, tzinfo=CHICAGO)
    with django_capture_on_commit_callbacks(execute=True):
        assert notify.send_daily_summaries(early) == 0
        assert notify.send_daily_summaries(later) == 1
        assert notify.send_daily_summaries(later) == 0  # once a day
    assert len(mailoutbox) == 1 and "1 waiting for review" in mailoutbox[0].subject
    assert "New artist: Night Shift" in mailoutbox[0].body


def test_review_lists_changed_rows_like_a_lineup(client, staff, things, people):
    ann, mod = people
    from mnvibe.events.models import Event

    from .test_editing import show_data
    from .test_series import edit_data as show_edit_data

    Artist.objects.create(title="Third Act", status=Status.PUBLISHED, index_letter="T")
    client.post("/show/add", show_data(things))  # by the Admin
    show = Event.objects.get()
    show.memberships.update(user=ann)  # handed to Ann
    client.force_login(ann)
    data = show_edit_data(things, show.slug, **{"lineup-TOTAL_FORMS": "1", "lineup-0-artist": "Third Act",
                                                "lineup-0-order": "3"})
    client.post(f"/show/{show.slug}/edit", {k: v for k, v in data.items() if k not in ("status", "slug")})
    change = Change.objects.get(action=Change.Action.UPDATE)
    client.force_login(mod)
    page = client.get(f"/moderation/{change.submission.pk}/").content.decode()
    rows = re.findall(r'<tr><th scope="row">(.*?)</th><td>(.*?)</td><td>(.*?)</td></tr>', page, re.DOTALL)
    assert rows == [("Lineup", "DJ Blue Funk<br>MC Two", "DJ Blue Funk<br>MC Two<br>Third Act")]


# --- Bulk actions on the queue ---------------------------------------------
def two_new_artists(client, ann):
    client.force_login(ann)
    client.post("/artist/add", artist_data("Night Shift"))
    client.post("/artist/add", artist_data("Day Shift"))
    return list(Submission.objects.order_by("pk"))


def test_queue_has_boxes_and_actions(client, people):
    ann, mod = people
    two_new_artists(client, ann)
    client.force_login(mod)
    page = client.get("/moderation/").content.decode()
    assert page.count('type="checkbox" name="selected"') == 2
    assert '<option value="approve">Approve</option>' in page and '<option value="reject">Reject</option>' in page
    assert 'value="delete"' not in page  # only Admins delete
    assert '<button type="submit">Submit</button>' in page and '<button type="reset">Reset</button>' in page


def test_bulk_approve_and_reject(client, people):
    ann, mod = people
    night, day = two_new_artists(client, ann)
    client.force_login(mod)
    client.post("/moderation/", {"action": "approve", "selected": [night.pk, day.pk]})
    assert set(Artist.objects.values_list("status", flat=True)) == {Status.PUBLISHED}
    client.force_login(ann)
    client.post("/artist/add", artist_data("Late Shift"))
    client.force_login(mod)
    client.post("/moderation/", {"action": "reject", "selected": [Submission.objects.get(state="pending").pk]})
    assert Artist.objects.get(title="Late Shift").status == Status.REJECTED


def test_bulk_needs_an_action_and_a_tick(client, people):
    ann, mod = people
    night, _ = two_new_artists(client, ann)
    client.force_login(mod)
    response = client.post("/moderation/", {"action": "approve"}, follow=True)
    assert "Tick at least one submission first." in response.content.decode()
    response = client.post("/moderation/", {"selected": [night.pk]}, follow=True)
    assert "Choose an action first." in response.content.decode()
    response = client.post("/moderation/", {"action": "delete", "selected": [night.pk]}, follow=True)
    assert "Choose an action first." in response.content.decode()  # a Moderator can't delete
    assert Artist.objects.filter(status=Status.PENDING).count() == 2


def test_admins_bulk_delete_spam(client, staff, people):
    ann, _ = people
    night, day = two_new_artists(client, ann)
    client.force_login(staff)
    page = client.get("/moderation/").content.decode()
    assert '<option value="delete">Delete</option>' in page
    client.post("/moderation/", {"action": "delete", "selected": [night.pk]})
    assert list(Artist.objects.values_list("title", flat=True)) == ["Day Shift"]
    assert list(Submission.objects.all()) == [day]


def test_deleting_held_changes_keeps_the_published_page(client, staff, people):
    ann, _ = people
    act = published_artist(ann)
    client.force_login(ann)
    client.post(f"/artist/{act.slug}/edit", edit_data(act, title="Spam Spam"))
    client.force_login(staff)
    client.post("/moderation/", {"action": "delete", "selected": [Submission.objects.get().pk]})
    act.refresh_from_db()
    assert act.title == "Night Shift" and act.status == Status.PUBLISHED and not Submission.objects.exists()


def test_queue_status_filter_defaults_to_pending_review(client, people):
    ann, mod = people
    tia = member("tia", roles.USER, roles.CONTRIBUTOR, roles.TRUSTED)
    client.force_login(ann)
    client.post("/artist/add", artist_data("Night Shift"))
    client.post("/artist/add", artist_data("Day Job"))
    client.force_login(tia)
    client.post("/artist/add", artist_data("Swing Shift"))  # published straight away: not for review
    rejected, waiting = Submission.objects.filter(submitter=ann).order_by("pk")
    client.force_login(mod)
    client.post(f"/moderation/{rejected.pk}/", {"decision": "reject"})

    page = client.get("/moderation/").content.decode()
    assert '<label for="id_status">Status</label>' in page
    assert '<select name="status" id="id_status" form="queue-filter">' in page  # in the row with the actions
    assert "oldest first" not in page and "tick several" not in page
    options = re.findall(r'<option value="(\w+)"', page.split('id="id_status"')[1].split("</select>")[0])
    assert options == ["all", "draft", "pending", "published", "rejected", "archived"]
    assert '<option value="pending" selected>Pending review</option>' in page
    assert ">Day Job</a>" in page and ">Night Shift</a>" not in page

    page = client.get("/moderation/?status=all").content.decode()
    assert '<option value="all" selected>All</option>' in page
    assert ">Day Job</a>" in page and ">Night Shift</a>" in page and "Swing Shift" not in page
    assert "<td>Rejected</td>" in page and "<td>Pending review</td>" in page
    assert f'value="{waiting.pk}"' in page and f'value="{rejected.pk}"' in page and 'id="id_action"' in page
    assert page.index(">Day Job</a>") < page.index(">Night Shift</a>")  # newest first

    page = client.get("/moderation/?status=rejected").content.decode()
    assert ">Night Shift</a>" in page and ">Day Job</a>" not in page

    response = client.post("/moderation/?status=all", {"action": "approve", "selected": [waiting.pk]})
    assert response.url == "/moderation/?status=all"
    page = client.get("/moderation/?status=published").content.decode()
    assert ">Day Job</a>" in page and "<td>Published</td>" in page and ">Night Shift</a>" not in page
    assert "No submissions." in client.get("/moderation/?status=archived").content.decode()


def test_bulk_actions_on_decided_submissions(client, people):
    ann, mod = people
    client.force_login(ann)
    client.post("/artist/add", artist_data("Night Shift"))
    client.post("/artist/add", artist_data("Day Job"))
    first, second = Submission.objects.order_by("pk")
    client.force_login(mod)
    client.post("/moderation/", {"action": "reject", "selected": [first.pk]})
    client.post("/moderation/", {"action": "approve", "selected": [second.pk]})

    # Rejecting what's already decided is refused, with the reason.
    page = client.post("/moderation/?status=all", {"action": "reject", "selected": [second.pk]}, follow=True)
    assert "Not done. Day Job: it isn&#x27;t waiting for review (it&#x27;s published)." in page.content.decode()
    # Approving a rejected one publishes it after all; approving it again is refused.
    page = client.post("/moderation/?status=rejected", {"action": "approve", "selected": [first.pk]}, follow=True)
    assert "Published 1 submission:" in page.content.decode()
    assert Artist.objects.get(title="Night Shift").status == Status.PUBLISHED
    page = client.post("/moderation/?status=all", {"action": "approve", "selected": [first.pk]}, follow=True)
    assert "Night Shift: it&#x27;s already published." in page.content.decode()


def test_moderators_and_admins_change_web_addresses(client, people):
    """Moderators and Admins set the web address; a slug a member sends anyway is ignored."""
    ann, mod = people
    client.force_login(ann)
    assert 'name="slug"' not in client.get("/artist/add").content.decode()
    client.post("/artist/add", artist_data(title="Night Shift", slug="hijacked"))
    assert Artist.objects.get(title="Night Shift").slug == "night-shift"
    client.force_login(mod)
    client.post("/artist/add", artist_data(title="Day Job", status=Status.PUBLISHED, slug="day-job-mn"))
    assert Artist.objects.get(title="Day Job").slug == "day-job-mn"


def test_use_default_url_slug(client, people):
    """Ticked on new items, with the web address box disabled and empty, and on saved items whose address is
    the one made from the title; unticked on others, showing their address. Ticked, saving makes the address
    from the title (the old one redirects)."""
    _, mod = people
    client.force_login(mod)
    page = client.get("/artist/add").content.decode()
    assert re.search(r'<input type="checkbox" name="default_slug"[^>]* checked', page)
    assert re.search(r'<input type="text" name="slug"(?![^>]*value=)[^>]* disabled', page)
    client.post("/artist/add", artist_data(title="Night Shift", status=Status.PUBLISHED, slug="ignored",
                                           default_slug="on"))
    act = Artist.objects.get()
    assert act.slug == "night-shift"
    page = client.get(f"/artist/{act.slug}/edit").content.decode()
    assert re.search(r'name="default_slug"[^>]* checked', page)
    assert re.search(r'<input type="text" name="slug" value="night-shift"[^>]* disabled', page)
    client.post(f"/artist/{act.slug}/edit", artist_data(status=Status.PUBLISHED, slug="night-shift-mn"))
    act.refresh_from_db()
    page = client.get(f"/artist/{act.slug}/edit").content.decode()
    assert not re.search(r'name="default_slug"[^>]* checked', page)
    assert re.search(r'<input type="text" name="slug" value="night-shift-mn"(?![^>]* disabled)', page)
    client.post(f"/artist/{act.slug}/edit", artist_data(title="Day Shift", status=Status.PUBLISHED,
                                                        default_slug="on"))
    act.refresh_from_db()
    assert act.slug == "day-shift"
    assert client.get("/artist/night-shift-mn").url == "/artist/day-shift"
