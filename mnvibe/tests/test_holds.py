"""New content from Contributors and Trusted members waits 24 hours after their last change before it goes live,
and they may add at most 5 shows and media items an hour (mnvibe.moderation.holds)."""

from datetime import timedelta

import pytest
from django.contrib.contenttypes.models import ContentType
from django.utils import timezone

from mnvibe.accounts import roles
from mnvibe.accounts.models import Notifications
from mnvibe.core.models import Status
from mnvibe.directory.models import Artist
from mnvibe.events.models import Event
from mnvibe.moderation import actions, holds
from mnvibe.moderation.models import Change, Submission

from .helpers import artist_data, member

pytestmark = pytest.mark.django_db


def add_artist(client, user, title="Night Shift"):
    client.force_login(user)
    client.post("/artist/add", artist_data(title))
    return Artist.objects.get(title=title)


def later(hours):
    return timezone.now() + timedelta(hours=hours)


def test_a_trusted_members_new_item_goes_live_24_hours_later(client):
    tess = member("tess", roles.USER, roles.CONTRIBUTOR, roles.TRUSTED)
    act = add_artist(client, tess)
    assert act.status == Status.PENDING and act.published_at is None
    page = client.get(act.get_absolute_url()).content.decode()
    assert "Waiting to go live" in page and "It goes live in 23\xa0hours" in page
    assert "24 hours after the last change to it. Changing it again starts the 24 hours over." in page
    assert "<strong>Goes live " in client.get("/account/").content.decode()  # Account > Content
    client.logout()
    assert client.get(act.get_absolute_url()).status_code == 404  # nobody else sees it yet
    assert holds.release_due(later(23)) == 0
    assert holds.release_due(later(25)) == 1
    act.refresh_from_db()
    assert act.status == Status.PUBLISHED and act.published_at > timezone.now() - timedelta(minutes=1)
    assert holds.release_due(later(26)) == 0


def test_the_members_own_changes_start_the_24_hours_over(client):
    tess = member("tess", roles.USER, roles.CONTRIBUTOR, roles.TRUSTED)
    act = add_artist(client, tess)
    submission = Submission.objects.get()
    Submission.objects.filter(pk=submission.pk).update(hold_until=later(1))  # nearly over
    client.post(act.edit_url, artist_data("Night Shift", slug=act.slug, body="<p>New words.</p>"))
    submission.refresh_from_db()
    assert submission.hold_until > later(23) and Submission.objects.count() == 1
    assert holds.release_due(later(2)) == 0


def test_a_contributors_item_approved_early_waits_out_its_hold(client, mailoutbox,
                                                               django_capture_on_commit_callbacks):
    ann = member("ann", roles.USER, roles.CONTRIBUTOR)
    mod = member("mod", roles.USER, roles.CONTRIBUTOR, roles.MODERATOR)
    Notifications.objects.update_or_create(user=ann, defaults={"published": True})
    act = add_artist(client, ann)
    page = client.get(act.get_absolute_url()).content.decode()
    assert "Pending review" in page and "Once a moderator publishes it, it goes live in 23\xa0hours" in page
    submission = Submission.objects.get()
    # A moderator's changes don't start it over.
    client.force_login(mod)
    before = submission.hold_until
    client.post(act.edit_url, artist_data("Night Shift", slug=act.slug, status=Status.PENDING, body="<p>Fixed.</p>"))
    submission.refresh_from_db()
    act.refresh_from_db()
    assert submission.hold_until == before and act.status == Status.PENDING and "Fixed." in act.body
    with django_capture_on_commit_callbacks(execute=True):
        actions.approve(submission, mod)
    act.refresh_from_db()
    submission.refresh_from_db()
    assert submission.state == Submission.State.APPROVED and act.status == Status.PENDING
    assert mailoutbox == []  # told once it's live
    with django_capture_on_commit_callbacks(execute=True):
        assert holds.release_due(later(25)) == 1
    act.refresh_from_db()
    assert act.status == Status.PUBLISHED and [m.subject for m in mailoutbox] == [
        f"[{mailoutbox[0].subject.split(']')[0][1:]}] Published: Night Shift"]


def test_one_unchanged_in_the_queue_for_24_hours_goes_live_on_approval(client):
    ann = member("ann", roles.USER, roles.CONTRIBUTOR)
    mod = member("mod", roles.USER, roles.CONTRIBUTOR, roles.MODERATOR)
    act = add_artist(client, ann)
    submission = Submission.objects.get()
    Submission.objects.filter(pk=submission.pk).update(hold_until=later(-1))
    assert "It goes live as soon as a moderator publishes it." in client.get(act.get_absolute_url()).content.decode()
    actions.approve(Submission.objects.get(), mod)
    act.refresh_from_db()
    assert act.status == Status.PUBLISHED


def test_writers_and_moderators_are_not_held(client):
    for name, role in (("wren", roles.WRITER), ("mod", roles.MODERATOR)):
        who = member(name, roles.USER, roles.CONTRIBUTOR, role)
        client.force_login(who)
        data = artist_data(f"{name} act")
        if role == roles.MODERATOR:
            data["status"] = Status.PUBLISHED
        client.post("/artist/add", data)
        assert Artist.objects.get(title=f"{name} act").status == Status.PUBLISHED


def test_at_most_five_new_shows_and_media_an_hour(client):
    ann = member("ann", roles.USER, roles.CONTRIBUTOR)
    event_type = ContentType.objects.get_for_model(Event)
    for n in range(5):
        submission = Submission.objects.create(submitter=ann, state=Submission.State.PENDING)
        submission.changes.create(content_type=event_type, object_id=1000 + n, action=Change.Action.CREATE)
    client.force_login(ann)
    page = client.get("/show/add").content.decode()
    assert "added 5 shows and media items in the last hour. You can add another at" in page
    client.post("/show/add", {"title": "One Too Many"})
    assert not Event.objects.filter(title="One Too Many").exists()
    assert holds.next_post_at(ann, later(1.01)) is None  # an hour on
    # Artists, venues, promoters and labels aren't limited.
    assert add_artist(client, ann).status == Status.PENDING


def test_backfill_gives_approved_items_their_approval_time():
    from importlib import import_module

    from django.apps import apps

    ann = member("ann", roles.USER, roles.CONTRIBUTOR)
    act = Artist.objects.create(title="Night Shift", status=Status.PUBLISHED)
    other = Artist.objects.create(title="No Record", status=Status.PUBLISHED)
    Artist.objects.filter(pk__in=[act.pk, other.pk]).update(published_at=None)  # as approving left them
    approved = later(-48)
    submission = Submission.objects.create(submitter=ann, state=Submission.State.APPROVED, reviewed_at=approved)
    submission.changes.create(content_type=ContentType.objects.get_for_model(Artist), object_id=act.pk,
                              action=Change.Action.CREATE)
    import_module("mnvibe.moderation.migrations.0006_backfill_announced_times").backfill(apps, None)
    act.refresh_from_db()
    other.refresh_from_db()
    assert act.published_at == approved and other.published_at is None
