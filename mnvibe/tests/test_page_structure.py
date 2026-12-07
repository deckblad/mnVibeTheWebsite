"""Page structure: card headings follow on from the page's headings, and search forms are told apart."""

import re
from itertools import pairwise

import pytest
from django.utils import timezone

from mnvibe.articles.models import Article
from mnvibe.core.models import Genre, Status
from mnvibe.releases.models import Release

from .helpers import show

pytestmark = pytest.mark.django_db
PUBLISHED = Status.PUBLISHED


def levels(html):
    """The heading levels in the page's main content, in order."""
    main = html[html.index("<main"):html.index("</main>")]
    return [int(n) for n in re.findall(r"<h([1-6])[ >]", main)]


def no_skips(found):
    return all(b <= a + 1 for a, b in pairwise(found))


def test_list_pages_dont_skip_heading_levels(client):
    techno = Genre.objects.create(name="Techno")
    party = show("Warehouse Night", 5)
    party.genres.add(techno)
    mix = Release.objects.create(title="Night Mix", kind=Release.Kind.PERFORMANCE, status=PUBLISHED,
                                 published_at=timezone.now())
    mix.genres.add(techno)
    Release.objects.create(title="Moon EP", kind=Release.Kind.RELEASE, status=PUBLISHED, published_at=timezone.now())
    Article.objects.create(title="Scene Report", status=PUBLISHED)
    for url in ("/", "/shows", "/performances", "/releases", "/articles", "/genre/techno",
                "/genre/techno/performances", "/search?keys=night"):
        found = levels(client.get(url).content.decode())
        assert found and found[0] == 1 and no_skips(found), (url, found)


def test_each_search_form_has_its_own_name(client):
    page = client.get("/search", {"keys": "x"}).content.decode()
    names = re.findall(r'role="search"[^>]*aria-label="([^"]+)"', page)
    assert len(names) == 2 and len(set(names)) == 2
