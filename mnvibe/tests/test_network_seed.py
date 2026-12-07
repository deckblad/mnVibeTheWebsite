"""Network links packaged with the code (mnvibe/network/seed/) and loaded on every deploy."""

import json

import pytest
from django.core.management import call_command

from mnvibe.network import seed
from mnvibe.network.models import NetworkLink

from .helpers import png

pytestmark = pytest.mark.django_db


def test_export_then_load_into_an_empty_database(tmp_path):
    folder = tmp_path / "package"
    link = NetworkLink(title="Kyatchi", url="https://kyatchi.example/", description="Sustainable Sushi",
                       image_alt="Kyatchi logo")
    link.image.save("logo.PNG", png("logo.PNG"), save=False)
    link.save()
    assert seed.export(folder) == 1
    entries = json.loads((folder / "links.json").read_text(encoding="utf-8"))
    assert entries == [{"slug": "kyatchi", "title": "Kyatchi", "url": "https://kyatchi.example/",
                        "description": "Sustainable Sushi", "image_alt": "Kyatchi logo", "image": "kyatchi.png"}]
    assert (folder / "images" / "kyatchi.png").read_bytes() == link.image.open("rb").read()

    NetworkLink.objects.all().delete()
    assert seed.load(folder) == ["Kyatchi"]
    loaded = NetworkLink.objects.get()
    assert (loaded.slug, loaded.description, loaded.image_alt) == ("kyatchi", "Sustainable Sushi", "Kyatchi logo")
    assert loaded.image.open("rb").read() == (folder / "images" / "kyatchi.png").read_bytes()


def test_load_leaves_existing_links_alone(tmp_path):
    folder = tmp_path / "package"
    (folder / "images").mkdir(parents=True)
    (folder / "images" / "kyatchi.png").write_bytes(png().read())
    (folder / "links.json").write_text(json.dumps([
        {"slug": "kyatchi", "title": "Kyatchi", "url": "https://kyatchi.example/", "description": "",
         "image_alt": "", "image": "kyatchi.png"},
    ]), encoding="utf-8")
    NetworkLink.objects.create(title="Kyatchi Sushi", slug="kyatchi", url="https://edited.example/")
    assert seed.load(folder) == []  # edited on the server: kept as it is
    assert NetworkLink.objects.get().url == "https://edited.example/"
    assert seed.load(tmp_path / "missing") == []


def test_the_shipped_package_loads(capsys):
    call_command("load_network_links")
    shipped = json.loads((seed.FOLDER / "links.json").read_text(encoding="utf-8"))
    assert NetworkLink.objects.count() == len(shipped)
    assert all(link.image for link in NetworkLink.objects.all())
    call_command("load_network_links")  # a second deploy adds nothing
    assert NetworkLink.objects.count() == len(shipped)
    assert capsys.readouterr().out.strip().endswith("Added 0 Network links.")
