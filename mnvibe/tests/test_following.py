"""Following: the Follow button, Account > Following, My Feed (home page, /feed, the member's RSS feed) and the
RSS buttons beside titles."""

import pytest

from mnvibe.accounts import following
from mnvibe.articles.models import Article
from mnvibe.core.models import Status
from mnvibe.directory.models import Artist, Label, Promoter, Venue
from mnvibe.events.models import LineupSlot, Presenter
from mnvibe.releases.models import Release

from .helpers import member, show

pytestmark = pytest.mark.django_db
PUBLISHED = Status.PUBLISHED


def follow(client, kind, item=None, on=True, next="/feed"):
    return client.post("/account/follow", {"kind": kind, "id": item.pk if item else "", "follow": "1" if on else "0",
                                           "next": next})


def test_follow_button_and_unfollow_undo(client):
    artist = Artist.objects.create(title="DJ Blue", status=PUBLISHED)
    page = client.get(artist.get_absolute_url()).content.decode()
    # Signed out: RSS, then a Follow link to log in and come back.
    assert page.index('href="/artist/dj-blue/rss.xml" title="RSS feed"') < page.index("/accounts/login/?next=/artist/dj-blue")
    fan = member("fan")
    client.force_login(fan)
    assert 'aria-pressed="false"' in client.get(artist.get_absolute_url()).content.decode()
    assert follow(client, "artist", artist, next=artist.get_absolute_url())["Location"] == artist.get_absolute_url()
    assert 'aria-pressed="true"' in client.get(artist.get_absolute_url()).content.decode()
    assert [row.name for row in following.following(fan)] == ["DJ Blue"]
    follow(client, "artist", artist, on=False)
    assert following.following(fan) == [] and [row.name for row in following.recently_unfollowed(fan)] == ["DJ Blue"]
    tab = client.get("/account/following").content.decode()
    assert "Recently Unfollowed" in tab and "DJ Blue" in tab
    follow(client, "artist", artist)  # undo
    assert following.recently_unfollowed(fan) == []
    # Only the last five unfollowed are offered back; off-site next addresses go to the Following tab.
    for n in range(7):
        venue = Venue.objects.create(title=f"Room {n}", status=PUBLISHED)
        follow(client, "venue", venue)
        follow(client, "venue", venue, on=False)
    assert len(following.recently_unfollowed(fan)) == 5
    assert follow(client, "stuff", next="//evil.example")["Location"] == "/account/following"
    # Unpublished things can't be followed, and nothing shows follower numbers.
    draft = Artist.objects.create(title="Secret", status=Status.DRAFT)
    assert follow(client, "artist", draft).status_code == 404
    assert follow(client, "nothing").status_code == 404


def test_signed_out_cannot_follow(client):
    artist = Artist.objects.create(title="DJ Blue", status=PUBLISHED)
    assert follow(client, "artist", artist)["Location"].startswith("/accounts/login/")
    page = client.get("/feed").content.decode()
    assert "Log in or create an account</a> to follow new posts." in page and "/accounts/signup/" not in page.split("<main")[1].split("</main>")[0]
    assert "My Feed" not in client.get("/").content.decode().split("<main")[1]


def test_my_feed(client):
    artist = Artist.objects.create(title="DJ Blue", status=PUBLISHED)
    venue = Venue.objects.create(title="The Warehouse", status=PUBLISHED)
    promoter = Promoter.objects.create(title="Night Crew", status=PUBLISHED)
    label = Label.objects.create(title="Deep Records", status=PUBLISHED)
    LineupSlot.objects.create(event=show("Artist Night"), artist=artist)
    show("Venue Night", venue=venue)
    Presenter.objects.create(event=show("Crew Night"), promoter=promoter)
    show("Someone Else's Night")
    show("Long Gone", days=-30, venue=venue)
    Release.objects.create(title="Label EP", kind=Release.Kind.RELEASE, label=label, status=PUBLISHED)
    mix = Release.objects.create(title="Blue Mix", kind=Release.Kind.PERFORMANCE, status=PUBLISHED)
    mix.artists.add(artist)
    staff = member("writer")
    Article.objects.create(title="Big News", status=PUBLISHED, byline=staff, featured=True)
    Article.objects.create(title="Small News", status=PUBLISHED, byline=staff)
    fan = member("fan")
    client.force_login(fan)
    assert "Nothing followed yet." in client.get("/feed").content.decode()
    follow(client, "venue", venue)
    page = client.get("/feed").content.decode()
    assert 'id="shows"' in page and 'id="releases"' not in page and 'id="articles"' not in page  # only what venues bring
    for kind, item in (("artist", artist), ("promoter", promoter), ("label", label)):
        follow(client, kind, item)
    found = following.lists(fan)
    assert list(found) == ["shows", "releases", "performances"]
    # Shows soonest first (a show 7 days off, then 8...), the rest newest announced first.
    assert {e.title for e in found["shows"]} == {"Artist Night", "Venue Night", "Crew Night"}
    assert [r.title for r in found["releases"]] == ["Label EP"] and [r.title for r in found["performances"]] == ["Blue Mix"]
    names = [item.title for item in following.feed(fan)[:25]]
    assert names[0] == "Blue Mix" and "Long Gone" not in names and "Someone Else's Night" not in names
    follow(client, "stuff")
    fan.refresh_from_db()
    feed_url = f"/feed/{fan.feed_token}/rss.xml"
    page = client.get("/feed").content.decode()
    order = [page.index(f'aria-label="{title}"') for title in ("New Articles", "Upcoming Shows", "New Releases", "New Performances")]
    assert order == sorted(order) and "Big News" in page and feed_url in page
    assert '[all shows]' in page and 'href="/media#releases"' in page and "[all articles]" not in page
    assert "My Feed" not in client.get("/").content.decode().split("<main")[1]  # not on the home page
    rss = client.get(feed_url).content.decode()
    assert "Big News" in rss and "Artist Night" in rss and "Someone Else" not in rss
    assert client.get("/feed/not-a-key/rss.xml").status_code == 404
    assert feed_url in client.get("/account/following").content.decode()


def test_my_feed_rows_load_more_to_the_right(client):
    venue = Venue.objects.create(title="The Warehouse", status=PUBLISHED)
    for n in range(12):
        show(f"Night {n:02}", days=n + 1, venue=venue)
    fan = member("fan")
    client.force_login(fan)
    follow(client, "venue", venue)
    page = client.get("/feed").content.decode()
    row = page.split('id="shows-row"')[1].split("</section>")[0]
    assert 'data-param="shows_page"' in page and row.count('class="show-cell" data-page="1"') == 10
    assert 'class="show-cell show-blank row-more" href="/feed?shows_page=2#shows"' in row and "row-newer" not in row
    assert "Night 10" in client.get("/feed?shows_page=2").content.decode().split('id="shows-row"')[1]


def test_rss_buttons_and_label_feed(client):
    label = Label.objects.create(title="Deep Records", status=PUBLISHED)
    Presenter.objects.create(event=show("Label Party"), label=label)
    Release.objects.create(title="Label EP", kind=Release.Kind.RELEASE, label=label, status=PUBLISHED)
    show("Other Party")
    feed = client.get("/label/deep-records/rss.xml").content.decode()
    assert "Label Party" in feed and "Label EP" in feed and "Other Party" not in feed
    home = client.get("/").content.decode()
    for url in ("/shows/rss.xml", "/releases/rss.xml", "/performances/rss.xml"):
        assert f'href="{url}" title="RSS feed"' in home
    media = client.get("/media").content.decode()
    assert 'href="/releases/rss.xml" title="RSS feed"' in media and 'href="/performances/rss.xml" title="RSS feed"' in media
    stuff = client.get("/articles").content.decode()
    assert 'href="/articles/rss.xml" title="RSS feed"' in stuff and "/accounts/login/?next=/articles" in stuff
    assert 'aria-current="page">My Feed' in client.get("/feed").content.decode()
