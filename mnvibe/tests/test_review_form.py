"""The review page: each submission in its own edit form, which a moderator may correct before approving."""

import re

import pytest

from mnvibe.accounts import roles
from mnvibe.core.models import Status
from mnvibe.directory.models import Artist
from mnvibe.moderation.models import Change, Submission

from .helpers import artist_data, member, on_team, png

pytestmark = pytest.mark.django_db


@pytest.fixture
def people():
    return member("ann", roles.USER, roles.CONTRIBUTOR), member("mod", roles.USER, roles.CONTRIBUTOR, roles.MODERATOR)


def as_sent(data, n=0):
    """The edit form's fields as the review page names them (each item's form has its own prefix)."""
    return {f"p{n}-{key}": value for key, value in data.items()}


def sent_in(client, ann, mod, **extra):
    client.force_login(ann)
    client.post("/artist/add", artist_data(**extra))
    client.force_login(mod)
    return Submission.objects.get()


def test_review_page_shows_the_members_edit_form_and_a_decision(client, people):
    submission = sent_in(client, *people)
    page = client.get(f"/moderation/{submission.pk}/").content.decode()
    assert 'enctype="multipart/form-data"' in page
    assert re.search(r'<input type="text" name="p0-title" value="Night Shift"', page)
    assert "<legend>Decision</legend>" in page and 'name="note"' in page
    assert 'value="approve">Approve</button>' in page
    assert 'value="reject" formnovalidate>Reject</button>' in page


def test_corrections_are_saved_when_approving(client, people):
    submission = sent_in(client, *people)
    client.post(f"/moderation/{submission.pk}/",
                {**as_sent(artist_data(title="Night Shift Crew")), "decision": "approve"})
    act = Artist.objects.get()
    assert act.title == "Night Shift Crew" and act.status == Status.PUBLISHED
    assert Submission.objects.get().state == Submission.State.APPROVED


def test_a_correction_with_problems_publishes_nothing(client, people):
    submission = sent_in(client, *people)
    page = client.post(f"/moderation/{submission.pk}/",
                       {**as_sent(artist_data(title="")), "decision": "approve"}).content.decode()
    assert "Nothing was published yet." in page
    act = Artist.objects.get()
    assert act.title == "Night Shift" and act.status == Status.PENDING
    assert Submission.objects.get().state == Submission.State.PENDING


def test_rejecting_ignores_corrections(client, people):
    submission = sent_in(client, *people)
    client.post(f"/moderation/{submission.pk}/",
                {**as_sent(artist_data(title="Something Else")), "decision": "reject", "note": "No."})
    act = Artist.objects.get()
    assert (act.title, act.status) == ("Night Shift", Status.REJECTED)


def test_corrected_held_changes_are_published_as_corrected(client, people):
    ann, mod = people
    act = Artist.objects.create(title="Night Shift", status=Status.PUBLISHED, index_letter="N")
    on_team(ann, act)
    client.force_login(ann)
    client.post(f"/artist/{act.slug}/edit", artist_data(title="Night Shift Crw", slug=act.slug))
    submission = Submission.objects.get()
    client.force_login(mod)
    page = client.get(f"/moderation/{submission.pk}/").content.decode()
    assert 'name="p0-title" value="Night Shift Crw"' in page  # their changes, not the live page
    client.post(f"/moderation/{submission.pk}/",
                {**as_sent(artist_data(title="Night Shift Crew", slug=act.slug)), "decision": "approve"})
    act.refresh_from_db()
    assert act.title == "Night Shift Crew"
    assert Submission.objects.get().state == Submission.State.APPROVED
    assert Change.objects.get().applied_at is not None


def test_a_held_picture_comes_along_on_the_review_page(client, people):
    ann, mod = people
    act = Artist.objects.create(title="Night Shift", status=Status.PUBLISHED, index_letter="N")
    on_team(ann, act)
    client.force_login(ann)
    client.post(f"/artist/{act.slug}/edit",
                {**artist_data(slug=act.slug), "image": png("new.png"), "image_alt": "New photo"})
    submission = Submission.objects.get()
    client.force_login(mod)
    page = client.get(f"/moderation/{submission.pk}/").content.decode()
    token = re.search(r'name="p0-image_pending" value="([^"]+)"', page).group(1)
    client.post(f"/moderation/{submission.pk}/", {
        **as_sent(artist_data(title="Night Shift Live", slug=act.slug, image_alt="New photo", image_pending=token)),
        "decision": "approve",
    })
    act.refresh_from_db()
    assert act.title == "Night Shift Live"
    assert act.image and act.image.name.endswith(".png") and act.image_alt == "New photo"


def test_changes_made_while_reviewing_stop_the_decision(client, people):
    ann, mod = people
    submission = sent_in(client, ann, mod)
    page = client.get(f"/moderation/{submission.pk}/").content.decode()
    seen = re.search(r'name="seen" value="([^"]+)"', page).group(1)
    act = Artist.objects.get()
    act.title = "Night Shift Live"  # the member edits it meanwhile
    act.save()
    page = client.post(f"/moderation/{submission.pk}/", {"decision": "approve", "seen": seen}).content.decode()
    assert "ann changed this while you were reviewing it." in page
    assert 'name="p0-title" value="Night Shift Live"' in page  # the latest version
    assert Submission.objects.get().state == Submission.State.PENDING
    seen = re.search(r'name="seen" value="([^"]+)"', page).group(1)
    client.post(f"/moderation/{submission.pk}/", {"decision": "approve", "seen": seen})
    assert Submission.objects.get().state == Submission.State.APPROVED
