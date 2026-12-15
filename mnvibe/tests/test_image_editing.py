"""The picture editor: crops and quarter turns are made on the server from the file as uploaded, which is
kept; the edited copy ("-edited" in its name) is what the item shows."""

import json
from io import BytesIO

import pytest
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from mnvibe.accounts import roles
from mnvibe.core.models import Status
from mnvibe.directory.models import Artist
from mnvibe.editing.models import ImageEdit
from mnvibe.moderation.models import Submission

from .helpers import artist_data, member, on_team, png

pytestmark = pytest.mark.django_db


def picture(name="photo.png", size=(40, 20), kind="PNG"):
    """A picture with a red left half and a blue right half, so turns and crops can be checked."""
    image = Image.new("RGB", size, "blue")
    image.paste("red", (0, 0, size[0] // 2, size[1]))
    buffer = BytesIO()
    image.save(buffer, kind)
    return SimpleUploadedFile(name, buffer.getvalue(), f"image/{kind.lower()}")


def edit(turns=0, x=0, y=0, width=40, height=20, source=(40, 20)):
    return json.dumps({"turns": turns, "x": x, "y": y, "width": width, "height": height,
                       "source_width": source[0], "source_height": source[1]})


def data(**extra):
    """The artist form, as an Admin sends it."""
    return artist_data(status="published", **extra)


def opened(name):
    with default_storage.open(name, "rb") as f:
        image = Image.open(f)
        image.load()
        return image


def test_a_new_picture_is_cropped_and_the_upload_kept(client, staff):
    response = client.post("/artist/add", data(image=picture(), image_edit=edit(x=0, y=0, width=20, height=20)))
    assert response.status_code == 302
    act = Artist.objects.get()
    assert act.image.name.endswith("photo-edited.png")
    result = opened(act.image.name)
    assert result.size == (20, 20) and result.getpixel((10, 10)) == (255, 0, 0)  # the red half
    record = ImageEdit.objects.get()
    assert record.original.endswith("/photo.png") and opened(record.original).size == (40, 20)
    assert (record.turns, record.x, record.y, record.width, record.height) == (0, 0, 0, 20, 20)


def test_quarter_turns(client, staff):
    # One turn clockwise: the 40x20 picture stands 20x40 with red on top; keep the top half.
    client.post("/artist/add", data(image=picture(), image_edit=edit(turns=1, width=20, height=20)))
    result = opened(Artist.objects.get().image.name)
    assert result.size == (20, 20) and result.getpixel((10, 10)) == (255, 0, 0)
    client.post("/artist/add", data(title="Two", image=picture(), image_edit=edit(turns=2)))
    result = opened(Artist.objects.get(title="Two").image.name)
    assert result.size == (40, 20) and result.getpixel((5, 10)) == (0, 0, 255)  # upside down: blue on the left


def test_a_saved_picture_is_edited_again_from_the_upload(client, staff):
    client.post("/artist/add", data(image=picture(), image_edit=edit(width=20, height=20)))
    act = Artist.objects.get()
    original = ImageEdit.objects.get().original
    page = client.get(act.edit_url).content.decode()
    assert f'data-original="{default_storage.url(original)}"' in page
    assert 'data-saved-edit="{&quot;turns&quot;: 0, &quot;x&quot;: 0, &quot;y&quot;: 0, &quot;width&quot;: 20' in page
    assert 'name="image_edit"' in page

    # Now the blue half: made from the upload, not from the red crop.
    client.post(act.edit_url, data(slug=act.slug, image_edit=edit(x=20, width=20, height=20)))
    act.refresh_from_db()
    assert opened(act.image.name).getpixel((10, 10)) == (0, 0, 255)
    assert ImageEdit.objects.get().original == original and default_storage.exists(original)

    # Undoing the edit (the whole picture, unturned) goes back to the upload itself.
    client.post(act.edit_url, data(slug=act.slug, image_edit=edit()))
    act.refresh_from_db()
    assert act.image.name == original and not ImageEdit.objects.exists()


def test_a_new_upload_without_an_edit_forgets_the_old_edit(client, staff):
    client.post("/artist/add", data(image=picture(), image_edit=edit(width=20, height=20)))
    act = Artist.objects.get()
    client.post(act.edit_url, data(slug=act.slug, image=picture("other.png")))
    act.refresh_from_db()
    assert act.image.name.endswith("other.png") and not ImageEdit.objects.exists()


def test_saving_without_touching_the_picture_keeps_the_edit(client, staff):
    client.post("/artist/add", data(image=picture(), image_edit=edit(width=20, height=20)))
    act = Artist.objects.get()
    edited = act.image.name
    client.post(act.edit_url, data(slug=act.slug, title="Renamed"))
    act.refresh_from_db()
    assert act.image.name == edited and ImageEdit.objects.count() == 1


def test_removing_the_picture_forgets_the_edit(client, staff):
    client.post("/artist/add", data(image=picture(), image_edit=edit(width=20, height=20)))
    act = Artist.objects.get()
    client.post(act.edit_url, data(slug=act.slug, **{"image-clear": "on"}))
    act.refresh_from_db()
    assert not act.image and not ImageEdit.objects.exists()


def test_bad_edits_are_ignored_and_crops_stay_inside_the_picture(client, staff):
    for value in ("nonsense", json.dumps({"turns": 9}), edit(width=0)):
        client.post("/artist/add", data(title=f"T{value[:3]}", image=picture(), image_edit=value))
    assert not ImageEdit.objects.exists()
    assert all(not a.image.name.endswith("-edited.png") for a in Artist.objects.all())
    client.post("/artist/add", data(title="Big", image=picture(), image_edit=edit(x=30, width=500, height=500)))
    assert opened(Artist.objects.get(title="Big").image.name).size == (10, 20)


def test_crops_scale_when_the_browser_saw_another_size(client, staff):
    # The browser measured the picture at half size: the crop is scaled up to the real one.
    client.post("/artist/add", data(image=picture(), image_edit=edit(width=10, height=10, source=(20, 10))))
    assert opened(Artist.objects.get().image.name).size == (20, 20)


def test_jpegs_stay_jpegs(client, staff):
    client.post("/artist/add", data(image=picture("photo.jpg", kind="JPEG"), image_edit=edit(width=20, height=20)))
    name = Artist.objects.get().image.name
    assert name.endswith("photo-edited.jpg") and opened(name).format == "JPEG"


def test_animated_pictures_arent_edited(client, staff):
    frames = [Image.new("RGB", (40, 20), color) for color in ("red", "blue")]
    buffer = BytesIO()
    frames[0].save(buffer, "GIF", save_all=True, append_images=frames[1:])
    upload = SimpleUploadedFile("moving.gif", buffer.getvalue(), "image/gif")
    client.post("/artist/add", data(image=upload, image_edit=edit(width=20, height=20)))
    act = Artist.objects.get()
    assert act.image.name.endswith("moving.gif") and not ImageEdit.objects.exists()
    assert "data-original" not in client.get(act.edit_url).content.decode()


def test_held_changes_are_edited_when_published(client):
    ann, mod = member("ann", roles.USER, roles.CONTRIBUTOR), member("mod", roles.USER, roles.CONTRIBUTOR, roles.MODERATOR)
    act = Artist.objects.create(title="Night Shift", status=Status.PUBLISHED, index_letter="N", image=png())
    act.image.save("photo.png", picture(), save=True)
    on_team(ann, act)
    client.force_login(ann)
    client.post(act.edit_url, artist_data(slug=act.slug, image_edit=edit(x=20, width=20, height=20)))
    act.refresh_from_db()
    assert not act.image.name.endswith("-edited.png")  # held until a moderator publishes it
    client.force_login(mod)
    client.post(f"/moderation/{Submission.objects.get().pk}/", {"decision": "approve"})
    act.refresh_from_db()
    assert act.image.name.endswith("-edited.png") and opened(act.image.name).getpixel((10, 10)) == (0, 0, 255)


def test_media_form_calls_its_picture_image(client, staff):
    page = client.get("/media/add").content.decode()
    assert '<label for="id_cover">Image:</label>' in page and ">Cover:<" not in page
