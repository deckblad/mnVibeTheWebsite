"""Small helpers shared by the test modules (fixtures are in conftest.py)."""

from datetime import timedelta
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from PIL import Image

from mnvibe.accounts import roles
from mnvibe.accounts.models import Membership, User
from mnvibe.core.models import SiteSettings, Status, site_settings
from mnvibe.events.models import Event


def member(name, *role_names, **extra):
    """A member with the given roles (fetched fresh, so no roles are cached)."""
    user = User.objects.create_user(name, f"{name}@example.com", "pw", **extra)
    roles.give(user, *role_names)
    return User.objects.get(pk=user.pk)


def on_team(user, item):
    """Make ``user`` the item's owner."""
    Membership.objects.create(user=user, item=item)


def artist_data(title="Night Shift", **extra):
    """The artist form's fields, filled in."""
    from mnvibe.core.sort_names import default_sort_name, index_letter

    return {"title": title, "index_letter": index_letter(default_sort_name(title)), "body": "", "image_alt": "",
            "links-TOTAL_FORMS": "0", "links-INITIAL_FORMS": "0", **extra}


def png(name="flyer.png"):
    """A small picture, as an upload."""
    buffer = BytesIO()
    Image.new("RGB", (40, 30), "purple").save(buffer, "PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), "image/png")


def show(title="Warehouse Night", days=7, hours=4, **extra):
    """A published show ``days`` from now (negative: in the past)."""
    starts = timezone.now() + timedelta(days=days)
    return Event.objects.create(title=title, starts_at=starts, ends_at=starts + timedelta(hours=hours),
                                status=extra.pop("status", Status.PUBLISHED), **extra)


def change_settings(**fields):
    """Change Site settings for a test."""
    SiteSettings.objects.filter(pk=site_settings().pk).update(**fields)
