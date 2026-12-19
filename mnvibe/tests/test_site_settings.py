"""Site settings: one back-office page, and the site following it."""

from datetime import timedelta

import pytest
from django.utils import timezone

from mnvibe.core.models import Genre, SiteSettings, Status, site_settings
from mnvibe.directory.models import Artist
from mnvibe.events.models import Event

from .helpers import change_settings

pytestmark = pytest.mark.django_db


def test_one_page_in_the_back_office(client, staff):
    response = client.get("/admin/core/sitesettings/")
    assert response.status_code == 302 and response["Location"] == f"/admin/core/sitesettings/{site_settings().pk}/change/"
    page = client.get(response["Location"]).content.decode()
    order = ["General", "Analytics", "Email", "Home page", "Lists", "Shows", "Members", "Moderation", "Uploads"]
    positions = [page.index(f">{name}</h2>") for name in order]
    assert positions == sorted(positions)
    assert client.get("/admin/core/sitesettings/add/").status_code == 403
    assert SiteSettings.objects.count() == 1


def test_defaults(settings):
    values = site_settings()
    assert (values.home_shows, values.per_page, values.series_ahead, values.trusted_threshold) == (10, 10, 4, 10)
    assert values.from_email == settings.DEFAULT_FROM_EMAIL
    assert values.image_max_bytes == 20 * 1024 ** 2


def test_site_follows_the_settings(client, mailoutbox):
    change_settings(site_description="Twin Cities dance music.", per_page=2, home_shows=1, az_per_page=1,
           email_sender="Vibe Bot <bot@example.com>")
    assert '<meta name="description" content="Twin Cities dance music.">' in client.get("/").content.decode()
    techno = Genre.objects.create(name="Techno")
    for days in (1, 2, 3):
        starts = timezone.now() + timedelta(days=days)
        Event.objects.create(title=f"Party {days}", starts_at=starts, ends_at=starts + timedelta(hours=2),
                             status=Status.PUBLISHED).genres.add(techno)
    assert client.get("/").content.decode().count('href="/show/party-') == 1
    assert 'aria-label="Page 1 of 2"' in client.get("/genre/techno").content.decode()
    Artist.objects.create(title="Alpha", status=Status.PUBLISHED)
    Artist.objects.create(title="Alto", status=Status.PUBLISHED)
    assert 'aria-label="Page 1 of 2"' in client.get("/artists/a").content.decode()
    assert "Twin Cities dance music." in client.get("/rss.xml").content.decode()

    from mnvibe.moderation.notify import send_email

    send_email.call("ann@example.com", "Hello", "Body")
    assert mailoutbox[-1].from_email == "Vibe Bot <bot@example.com>"


def test_three_across_lists_fill_whole_rows():
    from django.core.exceptions import ValidationError

    values = site_settings()
    assert (values.az_per_page, values.search_per_page) == (30, 24)
    values.az_per_page = 31
    with pytest.raises(ValidationError) as problem:
        values.full_clean()
    assert problem.value.message_dict["az_per_page"] == ["Use a multiple of 3."]


def test_google_analytics_on_production_only(client, settings):
    assert site_settings().google_analytics_id == "UA-207509467-1"  # the legacy site's
    settings.ENVIRONMENT = "production"
    assert "gtag/js?id=UA-207509467-1" in client.get("/").content.decode()
    change_settings(google_analytics_id="G-ABC123XYZ")
    assert 'gtag("config", "G-ABC123XYZ"' in client.get("/").content.decode()
    change_settings(google_analytics_id="")
    assert "googletagmanager" not in client.get("/").content.decode()
    change_settings(google_analytics_id="G-ABC123XYZ")
    settings.ENVIRONMENT = "staging"
    assert "googletagmanager" not in client.get("/").content.decode()


def test_umami_on_production_only(client, settings):
    assert "/stats/script.js" not in client.get("/").content.decode()  # no website ID yet
    change_settings(umami_website_id="0f6a1c2e-4b8d-4e3a-9c1f-2a7b5d8e9f01")
    settings.ENVIRONMENT = "production"
    assert ('<script src="/stats/script.js" data-website-id="0f6a1c2e-4b8d-4e3a-9c1f-2a7b5d8e9f01" defer>'
            in client.get("/").content.decode())
    settings.ENVIRONMENT = "staging"
    assert "/stats/script.js" not in client.get("/").content.decode()


def test_google_analytics_id_is_checked():
    from django.core.exceptions import ValidationError

    values = site_settings()
    values.google_analytics_id = "<script>"
    with pytest.raises(ValidationError) as problem:
        values.full_clean()
    assert "google_analytics_id" in problem.value.message_dict


def test_blank_sender_falls_back_to_the_server_setting(settings):
    change_settings(email_sender="")
    assert site_settings().from_email == settings.DEFAULT_FROM_EMAIL
