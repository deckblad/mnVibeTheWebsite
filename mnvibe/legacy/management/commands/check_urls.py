"""Check that the new site answers the old site's addresses itself.

    python manage.py check_urls path/to/drupal-dump.sql.gz path/to/sitemap.xml

The sitemap is the old site's /sitemap.xml, saved to a file. Addresses
that aren't in the dump (content added to the old site afterwards) are
ignored. Each remaining address is requested from this site, in-process
and signed out, and sorted into:

* **served**: the page opens at the same address (what we want);
* **event → show**: an old /event/ address redirected to its show under
  /show/ (by design: shows live under /show/);
* **audio → media**: an old /audio/ address redirected to the same slug under
  /media/ (by design: Performances and Releases can be video too);
* **mixes → performances**: the old /mixes list, now /performances (and from there /media);
* **lists → media**: the old /releases and /performances lists, now rows on /media;
* **redirected**: any other redirect (fix the slug rules or the import so
  the page lives at its original address, unless it's a slug clash);
* **not migrated**: the old item was deliberately left out (unpublished,
  an unused type, or excluded), so "not found" is right;
* **migrated but hidden**: imported, but not published here;
* **missing**: imported, yet the address doesn't open it.

Writes a Markdown report (default .ignored/url-parity-report.md).
"""

import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from urllib.parse import unquote, urlsplit

from django.conf import settings
from django.core.management.base import BaseCommand
from django.test import Client

from mnvibe.articles.models import Article
from mnvibe.core.models import Genre
from mnvibe.directory.models import Artist, Label, Promoter, Venue
from mnvibe.events.models import Event
from mnvibe.legacy.dump import read_tables
from mnvibe.releases.models import Release

MODELS = (Event, Artist, Venue, Promoter, Label, Release, Article)
SITEMAP_NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
ORDER = ("served", "event → show", "audio → media", "mixes → performances", "lists → media", "redirected", "missing", "migrated but hidden", "not migrated")


#: Old prefixes that redirect to a new one by design: old -> (new, category).
MOVED = {"/event/": ("/show/", "event → show"), "/audio/": ("/media/", "audio → media"),
         "/mixes": ("/performances", "mixes → performances"),
         "/releases": ("/media", "lists → media"), "/performances": ("/media", "lists → media")}


def _by_design(path, location):
    """The category of a redirect: one of the planned prefix moves, or "redirected"."""
    for old, (new, kind) in MOVED.items():
        if path.startswith(old) and location.startswith(new):
            return kind
    return "redirected"


def sitemap_paths(path):
    for loc in ET.parse(path).getroot().iter(f"{SITEMAP_NS}loc"):
        yield unquote(urlsplit(loc.text.strip()).path).rstrip("/") or "/"


class Command(BaseCommand):
    help = "Check that the old site's addresses (from its sitemap) open the same pages here."

    def add_arguments(self, parser):
        parser.add_argument("dump", help="Path to the Drupal mysqldump the site was migrated from.")
        parser.add_argument("sitemap", help="The old site's sitemap.xml, saved to a file.")
        parser.add_argument("--report", default=str(Path(settings.BASE_DIR) / ".ignored" / "url-parity-report.md"))

    def handle(self, *args, dump, sitemap, report, **options):
        tables = read_tables(dump, ["path_alias", "node_field_data"])
        source = {a["alias"].rstrip("/"): a["path"] for a in tables["path_alias"]}
        nodes = {n["nid"]: n for n in tables["node_field_data"]}
        imported = {}
        for model in MODELS:
            for nid, status in model.objects.filter(legacy_nid__isnull=False).values_list("legacy_nid", "status"):
                imported[nid] = (model.__name__, status)
        genres = set(Genre.objects.filter(legacy_tid__isnull=False).values_list("legacy_tid", flat=True))

        client = Client(HTTP_HOST=settings.ALLOWED_HOSTS[0] if settings.ALLOWED_HOSTS else "localhost")
        found = defaultdict(list)
        ignored = 0
        for path in dict.fromkeys(sitemap_paths(sitemap)):
            if path != "/" and path not in source:
                ignored += 1  # newer than the dump
                continue
            response = client.get(path)
            target = source.get(path, "/")
            node = re.fullmatch(r"/node/(\d+)", target)
            term = re.fullmatch(r"/taxonomy/term/(\d+)", target)
            what = target
            if node:
                n = nodes.get(int(node.group(1)), {})
                what = f"{n.get('type', '?')} #{node.group(1)}"
            if response.status_code == 200:
                kind = "served"
            elif response.status_code in (301, 302):
                kind = _by_design(path, response["Location"])
                what += f" → {response['Location']}"
            elif node and int(node.group(1)) not in imported:
                kind = "not migrated"
            elif node and imported[int(node.group(1))][1] != "published":
                kind = "migrated but hidden"
                what += f" ({imported[int(node.group(1))][1]})"
            elif term and int(term.group(1)) not in genres:
                kind = "not migrated"
            else:
                kind = "missing"
                what += f" (HTTP {response.status_code})"
            found[kind].append((path, what))

        total = sum(len(v) for v in found.values())
        lines = ["# URL parity report", "",
                 f"Old sitemap addresses checked: {total}. Ignored as newer than the dump: {ignored}.", ""]
        lines += [f"- {kind}: {len(found[kind])}" for kind in ORDER]
        for kind in ORDER[1:]:
            if found[kind]:
                lines += ["", f"## {kind.capitalize()} ({len(found[kind])})", ""]
                lines += [f"- `{path}`: {what}" for path, what in sorted(found[kind])]
        Path(report).parent.mkdir(parents=True, exist_ok=True)
        Path(report).write_text("\n".join(lines) + "\n", encoding="utf-8")
        for kind in ORDER:
            self.stdout.write(f"{kind}: {len(found[kind])}")
        self.stdout.write(f"ignored (newer than the dump): {ignored}")
        self.stdout.write(f"Report: {report}")
