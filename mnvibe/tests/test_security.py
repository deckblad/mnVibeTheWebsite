"""Security settings from the audit: password rules, oversized pictures, and the
headers Caddy adds (the visitor's real address, sandboxed uploaded files)."""

from io import BytesIO
from pathlib import Path

import pytest
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from mnvibe.accounts.models import User
from mnvibe.core import thumbnails
from mnvibe.directory.models import Artist

from .helpers import artist_data, change_settings

pytestmark = pytest.mark.django_db

SIGNUP = {"email": "ann@example.com", "username": "ann", "display_name": "Ann Example", "guidelines": "on"}


@pytest.fixture
def no_turnstile(settings):
    settings.TURNSTILE_SITE_KEY = settings.TURNSTILE_SECRET_KEY = ""


@pytest.mark.parametrize("password", ["short1x", "password1234", "1234567890123", "ann@example.com"])
def test_weak_passwords_are_refused_at_sign_up(client, no_turnstile, password):
    response = client.post("/accounts/signup/", {**SIGNUP, "password1": password, "password2": password})
    assert response.status_code == 200 and not User.objects.exists()


def test_a_long_passphrase_is_accepted(client, no_turnstile):
    client.post("/accounts/signup/", {**SIGNUP, "password1": "a long Passphrase 42", "password2": "a long Passphrase 42"})
    assert User.objects.filter(username="ann").exists()


def test_password_rules_are_listed_only_at_sign_up(client, no_turnstile):
    assert "at least 15" in client.get("/accounts/signup/").content.decode()
    ann = User.objects.create_user("ann", "ann@example.com", "an old Passphrase 1")
    client.force_login(ann)
    assert "at least 15" not in client.get("/accounts/password/change/").content.decode()
    response = client.post("/accounts/password/change/", {"oldpassword": "an old Passphrase 1",
                                                          "password1": "short1x", "password2": "short1x"})
    assert "at least 15" in response.content.decode()
    ann.refresh_from_db()
    assert ann.check_password("an old Passphrase 1")


def test_sign_in_limits_count_the_address_caddy_passes(client, settings):
    from allauth.core.internal.httpkit import get_client_ip

    settings.ALLAUTH_TRUSTED_CLIENT_IP_HEADER = "X-Client-IP"
    request = client.get("/", headers={"X-Client-IP": "203.0.113.9", "X-Forwarded-For": "6.6.6.6"}).wsgi_request
    assert get_client_ip(request) == "203.0.113.9"


def png_bytes(size):
    buffer = BytesIO()
    Image.new("1", size).save(buffer, "PNG")  # one bit per pixel: a big picture in a small file
    return buffer.getvalue()


def test_a_picture_with_too_many_pixels_is_refused_when_sent(client, staff, media):
    change_settings(image_max_megapixels=1)
    picture = png_bytes((1500, 1000))
    response = client.post("/upload/chunk", {"kind": "image", "filename": "huge.png", "total": len(picture),
                                             "offset": 0, "token": "", "chunk": SimpleUploadedFile("blob", picture)})
    assert response.status_code == 400 and response.json()["error"] == "Pictures can be up to 1 megapixels."
    assert not list((media / "pending").rglob("*.png"))
    small = png_bytes((900, 900))
    response = client.post("/upload/chunk", {"kind": "image", "filename": "fine.png", "total": len(small),
                                             "offset": 0, "token": "", "chunk": SimpleUploadedFile("blob", small)})
    assert response.status_code == 200 and response.json()["done"]


def test_a_picture_with_too_many_pixels_is_refused_by_the_form(client, staff):
    change_settings(image_max_megapixels=1)
    upload = SimpleUploadedFile("huge.png", png_bytes((1500, 1000)), "image/png")
    response = client.post("/artist/add", artist_data(status="published", image=upload))
    assert response.status_code == 200 and "Pictures can be up to 1 megapixels." in response.content.decode()
    assert not Artist.objects.exists()


def test_thumbnails_are_not_made_from_pictures_over_the_limit(media):
    (media / "big.png").write_bytes(png_bytes((1500, 1000)))
    change_settings(image_max_megapixels=1)
    assert thumbnails.make("big.png") == []
    change_settings(image_max_megapixels=60)
    assert len(thumbnails.make("big.png")) == len(thumbnails.sizes())


def test_caddy_passes_the_real_visitor_address_and_sandboxes_uploads():
    caddyfile = (Path(settings.BASE_DIR) / "Caddyfile").read_text()
    assert "client_ip_headers CF-Connecting-IP" in caddyfile
    assert "header_up X-Client-IP {client_ip}" in caddyfile
    files = caddyfile[caddyfile.index("handle_path /files/*"):]
    files = files[: files.index("}")]
    assert "sandbox" in files and "X-Content-Type-Options nosniff" in files
