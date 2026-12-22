"""Fixtures shared by the test modules."""

import pytest
from django.core.cache import cache

from mnvibe.accounts.models import User
from mnvibe.core.models import Genre, Status
from mnvibe.directory.models import Artist, Promoter, Venue

PUBLISHED = Status.PUBLISHED


@pytest.fixture(autouse=True)
def isolated(settings, tmp_path):
    """Every test: uploads go to a temporary folder, and background jobs
    (thumbnails, waveforms, emails) run straight away."""
    settings.MEDIA_ROOT = tmp_path
    cache.clear()  # e.g. picture sizes remembered from Site settings
    settings.ALLAUTH_TRUSTED_CLIENT_IP_HEADER = None  # no Caddy in tests, whatever DJANGO_ENV says
    settings.SKIP_TWO_FACTOR = False  # the real two-factor rules, whatever dev's .env says
    settings.TASKS = {"default": {"BACKEND": "django_tasks.backends.immediate.ImmediateBackend"}}
    # A fast hasher for the tests' own passwords: PBKDF2's million rounds cost a fraction of a second per member.
    # The Drupal hashers stay, so migrated passwords still check.
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher", *settings.PASSWORD_HASHERS[1:]]
    # Plain static addresses: dev's ?v=<modified time> looks up every file on disk for each {% static %}, which was
    # nine tenths of a page's time in tests.
    settings.STORAGES = {**settings.STORAGES,
                         "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}


@pytest.fixture(autouse=True)
def two_factor_set_up(request, monkeypatch):
    """Moderators and Admins count as having two-factor sign-in set up, so
    tests can sign them in directly. test_two_factor.py checks the real rule."""
    if request.module.__name__.endswith("test_two_factor"):
        return
    from mnvibe.accounts import two_factor

    monkeypatch.setattr(two_factor, "has_second_step", lambda user: True)


@pytest.fixture(autouse=True)
def no_content_hold(request, monkeypatch):
    """New content goes live without the 24-hour hold, as it did before the hold, so tests about other things
    needn't wait it out. test_holds.py turns it on."""
    if request.module.__name__.endswith("test_holds"):
        return
    from mnvibe.moderation import holds

    monkeypatch.setattr(holds, "on", lambda: False)


@pytest.fixture(autouse=True)
def pictures_optional(request, monkeypatch):
    """Forms don't insist on a picture, so tests about other things needn't upload one. test_content_rules.py and
    test_duplicates.py check the real rule (venues, shows, media and articles need one)."""
    if request.module.__name__.endswith(("test_content_rules", "test_duplicates")):
        return
    from mnvibe.editing import forms

    for form in (forms.VenueForm, forms.EventForm, forms.ReleaseForm):
        monkeypatch.setattr(form, "picture_required", False)
    monkeypatch.setattr(forms.ArticleForm, "picture_required", property(lambda self: False))


@pytest.fixture
def media(tmp_path):
    """The temporary media folder."""
    return tmp_path


@pytest.fixture
def staff(client):
    user = User.objects.create_user("boss", "boss@example.com", "pw", is_staff=True, is_superuser=True)
    client.force_login(user)
    return user


@pytest.fixture
def things():
    return {
        "venue": Venue.objects.create(title="Black Hart", status=PUBLISHED),
        "dj": Artist.objects.create(title="DJ Blue Funk", status=PUBLISHED),
        "mc": Artist.objects.create(title="MC Two", status=PUBLISHED),
        "promoter": Promoter.objects.create(title="Jumpsuit", status=PUBLISHED),
        "techno": Genre.objects.create(name="Techno"),
        "house": Genre.objects.create(name="House"),
    }
