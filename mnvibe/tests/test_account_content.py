"""Account → Content: what each member sees, the filters, sorting by name, and paging."""

import re
from datetime import timedelta

import pytest
from django.utils import timezone

from mnvibe.accounts import roles
from mnvibe.accounts.models import User
from mnvibe.core.formatting import short_date
from mnvibe.core.models import Genre, Status, Tagline
from mnvibe.directory.models import Artist, Venue
from mnvibe.moderation.models import Submission
from mnvibe.network.models import NetworkLink

from .helpers import member, on_team

pytestmark = pytest.mark.django_db
PUBLISHED = Status.PUBLISHED


def names(client, **params):
    page = client.get("/account/", params).content.decode()
    return re.findall(r'<th scope="row">(?:<a href="[^"]*">)?([^<]+)', page)


@pytest.fixture
def site():
    ann = member("ann", roles.USER, roles.CONTRIBUTOR)
    mine = Artist.objects.create(title="Night Shift", status=PUBLISHED)
    on_team(ann, mine)
    Artist.objects.create(title="Day Shift", status=Status.DRAFT)
    Venue.objects.create(title="Black Hart", status=PUBLISHED)
    Genre.objects.create(name="Techno")
    NetworkLink.objects.create(title="Alpha Records", url="https://alpha.example/")
    Tagline.objects.create(text="Bass in your face")
    return ann


def test_tab_is_called_content(client, site):
    client.force_login(site)
    page = client.get("/account/").content.decode()
    assert "<title>Account: Content | mnVibe</title>" in page and '<h2 class="visually-hidden">Content</h2>' in page
    assert '<a href="/account/" aria-current="page">Content</a>' in page and ">Submissions<" not in page


def test_who_sees_what(client, site):
    client.force_login(site)
    assert names(client) == ["Night Shift"]  # only what they're on the team of

    client.force_login(member("mod", roles.USER, roles.CONTRIBUTOR, roles.MODERATOR))
    assert set(names(client)) == {"Night Shift", "Day Shift", "Black Hart", "Techno"}  # not links or taglines
    assert "<td>Moderator</td>" in client.get("/account/").content.decode()

    client.force_login(member("boss", is_superuser=True, is_staff=True))
    assert set(names(client)) == {"Night Shift", "Day Shift", "Black Hart", "Techno", "Alpha Records",
                                  "Bass in your face"}
    page = client.get("/account/", {"type": "tagline"}).content.decode()
    tagline = Tagline.objects.get()
    assert f'<a href="/tagline/{tagline.pk}/edit" aria-label="Edit Bass in your face">Edit</a>' in page
    assert '<th scope="row">Bass in your face</th>' in page  # no page of its own


def test_filters(client, site):
    client.force_login(member("boss", is_superuser=True, is_staff=True))
    assert set(names(client, type="artist")) == {"Night Shift", "Day Shift"}
    assert names(client, status="draft") == ["Day Shift"]
    assert "Alpha Records" in names(client, status="published")  # no status of their own: published
    assert names(client, name="night shift") == ["Night Shift"]  # case doesn't matter
    assert names(client, name="shift", type="artist", status="published") == ["Night Shift"]
    assert names(client, name="nite shift") == []  # no close spellings
    assert set(names(client, role="Admin")) == {"Night Shift", "Day Shift", "Black Hart", "Techno",
                                                 "Alpha Records", "Bass in your face"}
    on_team(User.objects.get(username="boss"), Artist.objects.get(title="Day Shift"))
    assert names(client, role="Owner") == ["Day Shift"]
    page = client.get("/account/").content.decode()
    form = page[page.index('<details class="list-filter"'):page.index("</details>")]
    assert (form.index('name="type"') < form.index('name="status"') < form.index('name="name"')
            < form.index('name="role"') < form.index('name="from"') < form.index('name="to"'))
    head = page[page.index("<thead>"):page.index("</thead>")]
    assert (head.index(">Edit<") < head.index(">Type<") < head.index(">Status<") < head.index(">Name")
            < head.index(">Role<") < head.index(">Last changed<"))
    assert re.search(r'<td class="when">\d{4}/\d\d/\d\d \d\d:\d\d[ap]m</td>', page)


def test_date_range_on_last_changed(client, site):
    client.force_login(member("boss", is_superuser=True, is_staff=True))
    long_ago = timezone.now() - timedelta(days=100)
    Artist.objects.filter(title="Day Shift").update(updated_at=long_ago)
    day = timezone.localdate(long_ago).isoformat()
    assert names(client, **{"from": day, "to": day}) == ["Day Shift"]
    assert "Day Shift" not in names(client, **{"from": timezone.localdate().isoformat()})
    assert "Techno" not in names(client, to=timezone.localdate().isoformat())  # genres have no date
    page = client.get("/account/", {"from": day}).content.decode()
    assert f'name="from" id="filter-from" value="{day}"' in page and "<details class=\"list-filter\" open>" in page
    assert len(names(client, **{"from": "not a date"})) == 6  # ignored
    page = client.get("/account/", {"type": "artist"}).content.decode()
    assert '<details class="list-filter" open>' in page and '<option value="artist" selected>Artist</option>' in page
    assert "<p>Nothing matches.</p>" in client.get("/account/", {"name": "zzz"}).content.decode()
    assert len(names(client, type="nonsense", status="nonsense", role="nonsense")) == 6  # unknown values are ignored


def test_sort_by_name(client, site):
    client.force_login(member("boss", is_superuser=True, is_staff=True))
    everything = ["Alpha Records", "Bass in your face", "Black Hart", "Day Shift", "Night Shift", "Techno"]
    assert names(client, sort="name") == everything
    assert names(client, sort="-name") == everything[::-1]
    page = client.get("/account/", {"sort": "name", "type": "artist"}).content.decode()
    assert '<th scope="col" aria-sort="ascending"><a href="?type=artist&amp;sort=-name"' in page
    assert '<input type="hidden" name="sort" value="name">' in page  # filtering keeps the order
    page = client.get("/account/").content.decode()
    assert '<a href="?sort=name" class="sort-link">Name' in page


def test_newest_change_first_and_pages_of_twenty(client):
    boss = member("boss", is_superuser=True, is_staff=True)
    client.force_login(boss)
    for i in range(25):
        Artist.objects.create(title=f"Act {i:02}", status=PUBLISHED)
    Artist.objects.filter(title="Act 03").update(updated_at=timezone.now() + timedelta(days=1))
    first = names(client)
    assert len(first) == 20 and first[0] == "Act 03"
    assert len(names(client, page=2)) == 5
    page = client.get("/account/", {"type": "artist", "page": 2}).content.decode()
    assert 'href="?type=artist"' in page  # the pager keeps the filters
    assert client.get("/account/", {"page": 9}).status_code == 404


def test_rejected_submissions_page(client):
    ann = member("ann", roles.USER, roles.CONTRIBUTOR)
    client.force_login(ann)
    for i in range(22):
        Submission.objects.create(submitter=ann, state=Submission.State.REJECTED, reviewed_at=timezone.now())
    when = f"({short_date(timezone.now())})"
    first = client.get("/account/rejected").content.decode()
    assert first.count(when) == 20 and 'rel="next"' in first
    assert client.get("/account/rejected", {"page": 2}).content.decode().count(when) == 2
    assert client.get("/account/rejected", {"page": 3}).status_code == 404


def test_admins_add_edit_and_delete_taglines(client, staff):
    account = client.get("/account/").content.decode()
    assert '<li><a href="/tagline/add">Tagline</a></li>' in account
    assert "<h1>Add a Tagline</h1>" in client.get("/tagline/add").content.decode()
    response = client.post("/tagline/add", {"text": "Bass in your face"})
    assert response.status_code == 302 and response["Location"] == "/account/?type=tagline"
    tagline = Tagline.objects.get()
    page = client.get(tagline.edit_url).content.decode()
    assert "<h1>Edit tagline: Bass in your face</h1>" in page and "View this" not in page
    assert f'<a href="/tagline/{tagline.pk}/delete">Delete</a>' in page
    client.post(tagline.edit_url, {"text": "Treble in your ear"})
    assert Tagline.objects.get().text == "Treble in your ear"
    assert "Treble in your ear" in client.get("/").content.decode()  # the footer
    assert client.get("/tagline/999/edit").status_code == 404 and client.get("/tagline/x/edit").status_code == 404
    assert client.post(f"/tagline/{tagline.pk}/delete")["Location"] == "/account/"
    assert not Tagline.objects.exists()


def test_only_admins_manage_taglines(client):
    tagline = Tagline.objects.create(text="Bass in your face")
    for role in (roles.USER, roles.CONTRIBUTOR, roles.TRUSTED, roles.WRITER, roles.MODERATOR):
        client.force_login(member(f"m-{role.lower()}", roles.USER, roles.CONTRIBUTOR, role))
        assert client.get("/tagline/add").status_code == 403
        assert client.post("/tagline/add", {"text": "Nope"}).status_code == 403
        assert client.post(tagline.edit_url, {"text": "Nope"}).status_code == 403
        assert '<a href="/tagline/add">' not in client.get("/account/").content.decode()
    assert Tagline.objects.get().text == "Bass in your face"


def test_author_column_names_who_added_each_item(client, site):
    mine = Artist.objects.get(title="Night Shift")
    mine.created_by = site
    mine.save()
    client.force_login(site)
    page = client.get("/account/").content.decode()
    header = page[page.index("<thead>"):page.index("</thead>")]
    assert header.index(">Author<") < header.index(">Role<")
    assert f'<td class="author">{site}</td>' in page
