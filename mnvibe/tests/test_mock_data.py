"""The mock_data command: mock members and their submissions for trying out moderation."""

import pytest
from django.core.management import CommandError, call_command

from mnvibe.accounts import roles
from mnvibe.accounts.models import User
from mnvibe.core.models import Status
from mnvibe.core.permissions import owner
from mnvibe.directory.models import Artist, Venue
from mnvibe.events.models import Event, EventSeries
from mnvibe.moderation.models import Submission
from mnvibe.releases.models import Release

pytestmark = pytest.mark.django_db


def test_adds_members_whose_work_waits_for_review_and_removes_it_all(settings):
    settings.ENVIRONMENT = "dev"
    Venue.objects.create(title="Black Hart", status=Status.PUBLISHED)
    Artist.objects.create(title="DJ Blue Funk", status=Status.PUBLISHED)
    boss = User.objects.create_superuser("boss", "boss@example.com", "x" * 20)
    call_command("mock_data", stdout=None)
    mock = User.objects.filter(username__startswith="mock-")
    assert mock.count() == 6 and not any(u.has_usable_password() for u in mock)
    fay = mock.get(username="mock-fay")  # can't post yet: an application waiting
    assert roles.listed(fay) == ["User"] and fay.cases.get().kind == "application"
    assert mock.get(username="mock-ben").cases.get().kind == "ownership"  # of DJ Blue Funk
    assert mock.get(username="mock-cy").cases.get().kind == "question"
    waiting = Submission.objects.filter(state=Submission.State.PENDING, submitter__in=mock)
    assert waiting.count() == 10
    one = Event.objects.get(title="Mock Night One")
    assert one.status == Status.PENDING and one.venue.title == "Mock Warehouse"
    assert Event.objects.get(title="Mock Night Two").venue.title == "Black Hart"
    assert set(Release.objects.values_list("kind", flat=True)) == {"release", "performance"}
    # Mock Dee is past the Trusted threshold: a Trusted review case waits.
    dee = User.objects.get(username="mock-dee")
    assert Submission.objects.filter(submitter=dee, state=Submission.State.APPROVED).count() == 10
    assert dee.cases.get().kind == "trusted"
    # Mock Eve's three weekly shows, published: four dates each, on their weekday.
    runs = EventSeries.objects.order_by("title")
    assert [run.describe() for run in runs] == ["Every Thursday", "Every Sunday", "Every Tuesday"]
    assert all(run.events.filter(status=Status.PUBLISHED).count() == 4 for run in runs)
    with pytest.raises(CommandError):
        call_command("mock_data")  # already there
    # Each Admin has a rejected artist on their own My Rejected Content.
    from mnvibe.accounts.views import recent_rejections

    [rejected] = recent_rejections(boss)
    assert rejected.moderator_note.startswith("Mock note") and Artist.objects.get(title="Mock Rejected Artist")
    assert owner(rejected.changes.get().item) == boss  # so it opens even if they stop being an Admin

    call_command("mock_data", "--remove", stdout=None)
    assert list(User.objects.all()) == [boss] and not Submission.objects.exists()
    assert not Event.objects.exists() and not EventSeries.objects.exists() and not Release.objects.exists()
    assert list(Venue.objects.values_list("title", flat=True)) == ["Black Hart"]
    assert list(Artist.objects.values_list("title", flat=True)) == ["DJ Blue Funk"]


def test_removing_keeps_a_real_page_a_mock_member_was_given(settings):
    from mnvibe.cases import actions
    from mnvibe.cases.models import Case

    settings.ENVIRONMENT = "dev"
    funk = Artist.objects.create(title="DJ Blue Funk", status=Status.PUBLISHED)
    boss = User.objects.create_superuser("boss", "boss@example.com", "x" * 20)
    call_command("mock_data", stdout=None)
    actions.decide(Case.objects.get(kind="ownership"), boss, approve=True)  # Mock Ben now owns DJ Blue Funk
    call_command("mock_data", remove=True, stdout=None)
    assert Artist.objects.filter(pk=funk.pk).exists() and owner(funk) is None


def test_never_on_production(settings):
    settings.ENVIRONMENT = "production"
    with pytest.raises(CommandError):
        call_command("mock_data")
    assert not User.objects.exists()


def test_mock_items_get_copies_of_existing_pictures_and_audio(settings, django_capture_on_commit_callbacks):
    from django.core.files.base import ContentFile
    from django.core.files.storage import default_storage

    from .helpers import png

    settings.ENVIRONMENT = "dev"
    Artist.objects.create(title="DJ Blue Funk", status=Status.PUBLISHED,
                          image=default_storage.save("2026-01/photo.png", png("photo.png")))
    Release.objects.create(title="Old Mix", kind="performance", status=Status.PUBLISHED,
                           audio_file=default_storage.save("2026-01/mix.mp3", ContentFile(b"ID3" + b"\0" * 64)))
    call_command("mock_data", stdout=None)
    show = Event.objects.get(title="Mock Night One")
    mix = Release.objects.get(title="Mock Live Set")
    assert show.flyer and show.flyer.name != "2026-01/photo.png" and default_storage.exists(show.flyer.name)
    assert mix.audio_file and mix.cover
    copies = [show.flyer.name, mix.audio_file.name]
    with django_capture_on_commit_callbacks(execute=True):
        call_command("mock_data", remove=True, stdout=None)
    assert not any(default_storage.exists(path) for path in copies)
    assert default_storage.exists("2026-01/photo.png")  # the originals stay
