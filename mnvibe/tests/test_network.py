"""The Network page: links to other sites of the scene, alphabetical, three across. Only Admins manage them."""

import pytest

from mnvibe.accounts import roles
from mnvibe.network.models import NetworkLink

from .helpers import member, png

pytestmark = pytest.mark.django_db


def link_data(**extra):
    return {"title": "Twin Cities Techno", "url": "https://www.tctechno.example/", "image_alt": "", **extra}


def test_network_page_lists_links_alphabetically_and_links_out(client):
    NetworkLink.objects.create(title="zeta Radio", url="https://zeta.example/")
    NetworkLink.objects.create(title="Alpha Records", url="https://www.alpha.example/shop",
                               description="Records & tapes.\nOpen Saturdays.")
    html = client.get("/network").content.decode()
    assert "<title>Network | mnVibe</title>" in html and "<h1>Network</h1>" in html
    assert html.index("Alpha Records") < html.index("zeta Radio")  # case doesn't change the order
    assert '<div class="row-grid three link-cards">' in html
    assert '<h2><a href="https://www.alpha.example/shop" rel="noopener">Alpha Records</a></h2>' in html
    assert "<p>Records &amp; tapes.<br>Open Saturdays.</p>" in html  # the description, under the name
    assert "alpha.example</p>" not in html  # the address itself isn't shown
    assert '<a href="/network" aria-current="page">Network</a>' in html  # in the main menu
    assert "Add a link" not in html and "/edit" not in html
    assert client.get("/network/alpha-records").status_code == 404  # no page of its own


def test_no_links_yet(client):
    assert "<p>No links.</p>" in client.get("/network").content.decode()


def test_admins_add_edit_and_delete_links(client, staff):
    assert '<a href="/network/add">Add a link</a>' in client.get("/network").content.decode()
    page = client.get("/network/add").content.decode()
    assert "<h1>Add a Link</h1>" in page and 'name="title"' in page and 'name="url"' in page and 'name="image"' in page
    assert '<textarea name="description"' in page
    response = client.post("/network/add", link_data(image=png("logo.png")))
    assert response.status_code == 302 and response["Location"] == "/network"
    link = NetworkLink.objects.get()
    assert link.slug == "twin-cities-techno" and link.image and link.image_alt == "Twin Cities Techno"
    html = client.get("/network").content.decode()
    assert f'<a href="{link.edit_url}" class="edit-link" aria-label="Edit Twin Cities Techno">Edit</a>' in html
    edit_page = client.get(link.edit_url).content.decode()
    assert "<h1>Edit link: Twin Cities Techno</h1>" in edit_page and "<legend>Authors</legend>" not in edit_page
    assert client.get(f"/network/{link.slug}/authors").status_code == 403  # no authors to manage

    # The adding Admin owns it: it's in their Content, and Link is among the things they can add.
    account = client.get("/account/").content.decode()
    assert '<li><a href="/network/add">Link</a></li>' in account
    assert '<th scope="row"><a href="/network">Twin Cities Techno</a></th>' in account
    assert f'<a href="{link.edit_url}" aria-label="Edit Twin Cities Techno">Edit</a>' in account

    client.post(link.edit_url, link_data(title="TC Techno", slug=link.slug))
    assert NetworkLink.objects.get().title == "TC Techno"
    delete_page = client.get(f"/network/{link.slug}/delete").content.decode()
    assert "Archived" not in delete_page  # links have no status to archive
    assert client.post(f"/network/{link.slug}/delete")["Location"] == "/network"
    assert not NetworkLink.objects.exists()


def test_only_admins_manage_links(client):
    link = NetworkLink.objects.create(title="Alpha Records", url="https://alpha.example/")
    for role in (roles.USER, roles.TRUSTED, roles.CONTRIBUTOR, roles.MODERATOR):
        client.force_login(member(f"m-{role.lower()}", roles.USER, role))
        assert client.get("/network/add").status_code == 403
        assert client.post("/network/add", link_data()).status_code == 403
        assert client.get(link.edit_url).status_code == 403
        assert "Add a link" not in client.get("/network").content.decode()
        assert '<a href="/network/add">' not in client.get("/account/").content.decode()
    assert NetworkLink.objects.count() == 1


def test_picture_and_web_address_are_required(client, staff):
    page = client.post("/network/add", link_data(url="javascript:alert(1)", image=png())).content.decode()
    assert "Enter a valid URL." in page
    page = client.post("/network/add", link_data(url="", image=png())).content.decode()
    assert page.count("This field is required.") == 1
    page = client.post("/network/add", link_data()).content.decode()
    assert page.count("This field is required.") == 1  # the picture
    form = client.get("/network/add").content.decode()
    assert form.count('<div class="field required">') >= 3  # name, web address, picture
    assert not NetworkLink.objects.exists()


def test_every_admin_sees_every_link_in_their_content(client, staff):
    client.post("/network/add", link_data(image=png("logo.png")))  # owned by staff
    other = member("other-admin", is_superuser=True, is_staff=True)
    client.force_login(other)
    account = client.get("/account/").content.decode()
    name = account.index('<th scope="row"><a href="/network">Twin Cities Techno</a></th>')
    row = account[account.rindex("<tr>", 0, name):account.index("</tr>", name)]
    assert "<td>Admin</td>" in row and 'aria-label="Edit Twin Cities Techno">Edit</a>' in row
    client.force_login(staff)
    assert "<td>Owner</td>" in client.get("/account/").content.decode()
    client.force_login(member("mod", roles.USER, roles.MODERATOR))
    assert "Twin Cities Techno" not in client.get("/account/").content.decode()


def test_kept_picture_stands_in_for_the_required_file_box(client, staff):
    """After an error the picture waits on the server; the empty box mustn't block sending the form again."""
    import re
    page = client.post("/network/add", link_data(url="not a web address", image=png("logo.png"))).content.decode()
    box = re.search(r'<input type="file" name="image"[^>]*>', page).group(0)
    assert not re.search(r"\srequired[\s>]", box) and "data-required" in box
    token = re.search(r'name="image_pending" value="([^"]+)"', page).group(1)
    response = client.post("/network/add", link_data(image_pending=token))
    assert response.status_code == 302 and NetworkLink.objects.get().image
    box = re.search(r'<input type="file" name="image"[^>]*>', client.get("/network/add").content.decode()).group(0)
    assert re.search(r"\srequired[\s>]", box) and "data-required" not in box
