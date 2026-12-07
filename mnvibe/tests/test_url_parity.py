"""The check_urls command: the old site's sitemap against this site."""

import gzip
from datetime import timedelta

import pytest
from django.core.management import call_command
from django.utils import timezone

from mnvibe.core.models import Status
from mnvibe.directory.models import Artist
from mnvibe.events.models import Event
from mnvibe.releases.models import Release

pytestmark = pytest.mark.django_db

DUMP = """CREATE TABLE `path_alias` (
  `id` int NOT NULL,
  `path` varchar(255) NOT NULL,
  `alias` varchar(255) NOT NULL
);
INSERT INTO `path_alias` VALUES (1,'/node/1','/artist/dj-blue'),(2,'/node/2','/artist/gone'),(3,'/node/3','/event/old-one'),(4,'/node/4','/artist/hidden'),(5,'/node/5','/artist/lost'),(6,'/node/6','/audio/old-mix');
CREATE TABLE `node_field_data` (
  `nid` int NOT NULL,
  `type` varchar(32) NOT NULL,
  `status` int NOT NULL
);
INSERT INTO `node_field_data` VALUES (1,'artist',1),(2,'artist',0),(3,'event',1),(4,'artist',1),(5,'artist',1),(6,'release',1);
"""


def test_check_urls_report(tmp_path):
    Artist.objects.create(title="DJ Blue", slug="dj-blue", status=Status.PUBLISHED, legacy_nid=1)
    Artist.objects.create(title="Hidden", slug="hidden", status=Status.DRAFT, legacy_nid=4)
    Artist.objects.create(title="Lost", slug="renamed", status=Status.PUBLISHED, legacy_nid=5)
    Event.objects.create(title="Old One", slug="old-one", starts_at=timezone.now() - timedelta(days=400),
                         status=Status.PUBLISHED, legacy_nid=3)
    Release.objects.create(title="Old Mix", slug="old-mix", status=Status.PUBLISHED, legacy_nid=6)
    dump = tmp_path / "dump.sql.gz"
    dump.write_bytes(gzip.compress(DUMP.encode()))
    sitemap = tmp_path / "sitemap.xml"
    locs = ["/", "/artist/dj-blue", "/artist/gone", "/event/old-one", "/artist/hidden", "/artist/lost",
            "/audio/old-mix", "/artist/brand-new"]
    sitemap.write_text('<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                       + "".join(f"<url><loc>https://mnvibe.com{p}</loc></url>" for p in locs) + "</urlset>")
    report = tmp_path / "report.md"
    call_command("check_urls", str(dump), str(sitemap), report=str(report))
    text = report.read_text(encoding="utf-8")
    assert "Old sitemap addresses checked: 7. Ignored as newer than the dump: 1." in text
    assert "- served: 2" in text  # / and /artist/dj-blue
    assert "- event → show: 1" in text and "`/event/old-one`: event #3 → /show/old-one" in text
    assert "- audio → media: 1" in text and "`/audio/old-mix`: release #6 → /media/old-mix" in text
    assert "- not migrated: 1" in text and "`/artist/gone`" in text
    assert "- migrated but hidden: 1" in text and "`/artist/hidden`: artist #4 (draft)" in text
    assert "- missing: 1" in text and "`/artist/lost`: artist #5 (HTTP 404)" in text
