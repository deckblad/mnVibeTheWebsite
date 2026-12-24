"""Error tracking (mnvibe/core/errors.py): browsers' reports pass through /errors/ to our GlitchTip, only for our
own project; pages load the browser's error tracking only when SENTRY_DSN is set; errors carry the member's role."""

import json
from unittest import mock

import pytest
from django.contrib.auth.models import Group

from mnvibe.core import errors

DSN = "http://abc123@10.0.0.170:8000/1"


def envelope(dsn=DSN):
    return (json.dumps({"dsn": dsn}) + "\n" + json.dumps({"type": "event"}) + "\n{}").encode()


@pytest.mark.django_db
def test_without_a_dsn_there_is_no_tunnel_and_no_browser_tracking(client, settings):
    settings.SENTRY_DSN = ""
    assert client.post("/errors/", envelope(), content_type="text/plain").status_code == 404
    page = client.get("/").content.decode()
    assert "vendor/sentry/bundle.min.js" not in page and "js/errors.js" not in page


@pytest.mark.django_db
def test_pages_load_browser_tracking_with_the_dsn_environment_release_and_role(client, settings):
    settings.SENTRY_DSN = DSN
    settings.ENVIRONMENT = "staging"
    settings.APP_VERSION = "v0.32.0"
    page = client.get("/").content.decode()
    assert page.index("vendor/sentry/bundle.min.js") < page.index("js/errors.js") < page.index("js/menu.js")
    assert f'data-dsn="{DSN}" data-environment="staging" data-release="v0.32.0" data-role="Visitor"' in page


def test_browser_tracking_ignores_errors_from_the_browsers_own_scripts():
    """Firefox and Brave on iOS put their own helpers in the page (window.__firefox__), and extensions call
    runtime.sendMessage; their errors aren't ours."""
    from pathlib import Path

    from django.conf import settings

    script = (Path(settings.BASE_DIR) / "mnvibe/core/static/js/errors.js").read_text()
    assert "ignoreErrors: [/__firefox__/, /runtime\\.sendMessage/]" in script


def test_the_tunnel_passes_reports_for_our_project_on_to_glitchtip(client, settings):
    settings.SENTRY_DSN = DSN
    answer = mock.MagicMock(status=200)
    answer.__enter__.return_value = answer
    with mock.patch.object(errors, "urlopen", return_value=answer) as sent:
        response = client.post("/errors/", envelope(), content_type="text/plain")
    assert response.status_code == 200
    forwarded = sent.call_args.args[0]
    assert forwarded.full_url == "http://10.0.0.170:8000/api/1/envelope/?sentry_key=abc123"
    assert forwarded.data == envelope() and forwarded.get_method() == "POST"


def test_the_tunnel_is_not_an_open_relay(client, settings):
    settings.SENTRY_DSN = DSN
    with mock.patch.object(errors, "urlopen") as sent:
        others = ("http://abc123@evil.example/1", "http://other@10.0.0.170:8000/1",
                  "http://abc123@10.0.0.170:8000/2")
        for other in others:
            assert client.post("/errors/", envelope(other), content_type="text/plain").status_code == 400
        assert client.post("/errors/", b"not json\n{}", content_type="text/plain").status_code == 400
        assert client.post("/errors/", b"x" * (errors.MAX_REPORT + 1), content_type="text/plain").status_code == 413
        assert client.get("/errors/").status_code == 405
    sent.assert_not_called()


@pytest.mark.django_db
def test_errors_carry_the_members_highest_role(django_user_model):
    assert errors.role(None) == "Visitor"
    member = django_user_model.objects.create_user("m", "m@example.com", "pw-long-enough-123")
    assert errors.role(member) == "Member"
    member.groups.add(Group.objects.get_or_create(name="User")[0], Group.objects.get_or_create(name="Moderator")[0])
    member = django_user_model.objects.get(pk=member.pk)
    assert errors.role(member) == "Moderator"
    admin = django_user_model.objects.get(pk=member.pk)
    admin.is_superuser = True
    assert errors.role(admin) == "Admin"


def test_vendored_scripts_point_to_no_source_maps():
    """collectstatic (ManifestStaticFilesStorage) fails a deploy on a sourceMappingURL to a file that isn't there."""
    from pathlib import Path

    vendor = Path(errors.__file__).parent / "static" / "vendor"
    for script in vendor.rglob("*.js"):
        assert "sourceMappingURL" not in script.read_text(encoding="utf-8"), script
