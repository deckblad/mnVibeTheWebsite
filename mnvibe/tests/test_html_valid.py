"""Every kind of page is valid HTML, by the W3C's checker (the Nu Html Checker).

Dev's compose.dev.yml runs the checker beside the site and gives the web container its address (VALIDATOR_URL).
Where that isn't set the tests are skipped; where it's set but the checker doesn't answer, they fail. The pages hold
the test's own content, so what's checked is the templates, not what members typed into the old site.
"""

import json
import os
from urllib.error import URLError
from urllib.request import Request, urlopen

import pytest

from mnvibe.accounts import roles
from mnvibe.core.models import Status
from mnvibe.releases.models import Release
from mnvibe.tests.helpers import member
from mnvibe.tests.test_public_pages import site  # noqa: F401 (a fixture)

pytestmark = pytest.mark.django_db

VALIDATOR_URL = os.environ.get("VALIDATOR_URL", "")
needs_validator = pytest.mark.skipif(not VALIDATOR_URL, reason="no HTML checker: VALIDATOR_URL isn't set")


def problems(html: str) -> list[str]:
    """The checker's errors for a page, each with the line it's on. (Its warnings are advice, not invalid HTML.)"""
    request = Request(f"{VALIDATOR_URL}?out=json", data=html.encode(),
                      headers={"Content-Type": "text/html; charset=utf-8"})
    try:
        with urlopen(request, timeout=60) as answer:
            messages = json.load(answer)["messages"]
    except URLError as error:
        pytest.fail(f"The HTML checker at {VALIDATOR_URL} didn't answer ({error}). Start it: docker compose up -d validator")
    lines = html.splitlines()
    found = []
    for m in messages:
        if m["type"] == "error":
            line = m.get("lastLine", 0)
            context = lines[line - 1].strip()[:160] if 0 < line <= len(lines) else ""
            found.append(f"line {line}: {m['message']}\n    {context}")
    return found


def check(client, urls):
    failed = {}
    for url in urls:
        response = client.get(url)
        assert response.status_code == 200, url
        if found := problems(response.content.decode()):
            failed[url] = found
    assert not failed, "\n\n".join(f"{url}\n  " + "\n  ".join(found) for url, found in failed.items())


@needs_validator
def test_public_pages_are_valid_html(client, site):  # noqa: F811
    s = site
    # A recording with an uploaded file: its page has the waveform player.
    upload = Release.objects.create(title="Basement Tape", status=Status.PUBLISHED, kind=Release.Kind.PERFORMANCE,
                                    audio_file="audio/basement-tape.mp3")
    check(client, [
        upload.get_absolute_url(),
        "/", "/shows", "/shows?year=2026&month=12",
        "/media", "/articles", "/network", "/search?keys=party",
        "/artists", "/artists/d", "/venues", "/promoters", "/labels", f"/genre/{s['techno'].slug}",
        *(obj.get_absolute_url() for obj in (s["upcoming"], s["past"], s["mix"], s["record"], s["article"],
                                             s["artist"], s["venue"], s["promoter"], s["label"])),
        "/accounts/login/", "/accounts/signup/", "/accounts/password/reset/",
    ])


@needs_validator
def test_member_pages_and_forms_are_valid_html(client, site):  # noqa: F811
    client.force_login(member("ana", roles.USER, roles.CONTRIBUTOR, roles.WRITER))
    check(client, [
        "/account/", "/account/rejected", "/account/profile", "/account/settings/notifications", "/help/cases/new?type=problem&page=/account/",
        "/show/add", "/artist/add", "/venue/add", "/promoter/add", "/label/add", "/media/add", "/article/add",
    ])


@needs_validator
def test_case_pages_are_valid_html(client):
    from mnvibe.cases import actions
    from mnvibe.cases.models import Case

    ann = member("ann", roles.USER)
    client.force_login(ann)
    check(client, ["/account/", "/account/apply", "/help", "/help/cases", "/help/cases/new?type=problem&page=/shows"])
    case = actions.open_case(ann, ann, Case.Kind.APPLICATION, "Application to post", "My mixes.")
    check(client, ["/account/", f"/help/cases/{case.pk}", "/help/cases"])
    client.force_login(member("boss", is_superuser=True))
    check(client, ["/help/cases", f"/help/cases/{case.pk}", "/help/cases/new"])


@needs_validator
def test_moderation_pages_and_edit_forms_are_valid_html(client, site):  # noqa: F811
    client.force_login(member("boss", is_superuser=True))
    check(client, ["/moderation/",
                   *(f"{site[name].get_absolute_url()}/edit" for name in ("upcoming", "mix", "article", "venue"))])


@needs_validator
def test_error_page_is_valid_html(client):
    response = client.get("/no-such-page")
    assert response.status_code == 404
    assert not problems(response.content.decode())
