"""Import content from a legacy Drupal 10 mysqldump.

Run through ``manage.py import_drupal``. Idempotent: rows are matched on their
legacy ids (legacy_nid / legacy_tid / legacy_uid) and updated in place, and a
re-run reproduces the same result.

What is imported: published content, genres, taglines, users, authorship,
and image references (the files themselves are copied into MEDIA_DIR
separately, keeping Drupal's YYYY-MM/ layout).
What is not: unpublished content and anything listed in the private
exclusions file.
"""

from __future__ import annotations

import re
import tomllib
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.contrib.contenttypes.models import ContentType
from django.db import transaction

from mnvibe.accounts.models import Membership, Role, TrustLevel, User
from mnvibe.articles.models import Article
from mnvibe.core import slugs
from mnvibe.core.html import clean_html
from mnvibe.core.models import Genre, Link, Status, Tagline
from mnvibe.core.sort_names import default_sort_name, index_letter
from mnvibe.directory.models import Artist, Label, Promoter, Venue
from mnvibe.events.models import AgeLimit, Event, LineupSlot, Presenter
from mnvibe.releases.models import Release, ReleaseCredit

from .dump import read_tables
from .models import LegacyPath

FIELD_TABLES = [
    "body", "address", "age_limit", "alpha", "artist", "artists", "by",
    "featured_image_new", "genre", "homepage", "label", "media_embed", "price",
    "promoter", "soundcloud", "tickets", "time", "type", "venue", "website",
]
TABLES = [
    "node_field_data", "path_alias", "taxonomy_term_field_data", "file_managed",
    "users_field_data", "user__roles",
    *(f"node__field_{f}" if f != "body" else "node__body" for f in FIELD_TABLES),
]

DIRECTORY_MODELS = {"artist": Artist, "venue": Venue, "promoter": Promoter, "label": Label}
AGE_LIMITS = {"All Ages": AgeLimit.ALL_AGES, "16+": AgeLimit.SIXTEEN, "18+": AgeLimit.EIGHTEEN, "21+": AgeLimit.TWENTY_ONE}
RELEASE_KINDS = {"Performance": Release.Kind.PERFORMANCE, "Release": Release.Kind.RELEASE}

#: Accounts with the Drupal "contributor" role already publish directly today,
#: so they keep that ability as trusted members.
CONTRIBUTOR_TRUST = TrustLevel.TRUSTED


# --------------------------------------------------------------------------
# Exclusions
# --------------------------------------------------------------------------
@dataclass
class Exclusions:
    skip_uids: set[int] = field(default_factory=set)
    reassign: dict[int, int] = field(default_factory=dict)
    skip_nids: set[int] = field(default_factory=set)
    skip_owned_by: dict[int, set[str]] = field(default_factory=dict)
    skip_title_patterns: dict[str, list[str]] = field(default_factory=dict)
    sort_names: dict[int, str] = field(default_factory=dict)

    @classmethod
    def load(cls, path: str | Path | None) -> Exclusions:
        if not path:
            return cls()
        data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
        users, content = data.get("users", {}), data.get("content", {})
        return cls(
            skip_uids=set(users.get("skip", [])),
            reassign={int(k): int(v) for k, v in users.get("reassign", {}).items()},
            skip_nids=set(content.get("skip_nids", [])),
            skip_owned_by={int(k): set(v) for k, v in content.get("skip_owned_by", {}).items()},
            skip_title_patterns={k: [p.lower() for p in v] for k, v in content.get("skip_title_patterns", {}).items()},
            sort_names={int(k): v for k, v in data.get("sort_names", {}).items()},
        )

    def skips_node(self, node: dict) -> bool:
        if node["nid"] in self.skip_nids:
            return True
        if node["type"] in self.skip_owned_by.get(node["uid"], ()):
            return True
        title = (node["title"] or "").lower()
        return any(p in title for p in self.skip_title_patterns.get(node["type"], ()))


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
def ts(value) -> datetime | None:
    return datetime.fromtimestamp(int(value), UTC) if value else None


def utc(value: str | None) -> datetime | None:
    """Drupal daterange values are naive ISO strings in UTC."""
    return datetime.fromisoformat(value).replace(tzinfo=UTC) if value else None


def decimal(value) -> Decimal | None:
    try:
        return Decimal(str(value)) if value not in (None, "") else None
    except InvalidOperation:
        return None


_FB_EMOJI_RE = re.compile(r'<img[^>]*src="[^"]*fbcdn\.net/images/emoji[^"]*"[^>]*>')
_ALT_RE = re.compile(r'alt="([^"]*)"')
_IFRAME_RE = re.compile(r'<iframe[^>]*src="([^"]+)"[^>]*>(?:</iframe>)?')
_YOUTUBE_EMBED_RE = re.compile(r"https?://(?:www\.)?youtube(?:-nocookie)?\.com/embed/([\w-]+)")


def clean_legacy_body(html: str | None) -> str:
    """Legacy-specific fixes, then the normal sanitizer.

    * Facebook emoji pasted as <img> become the emoji character (their alt).
    * YouTube iframes become a plain link to the video.
    """
    if not html:
        return ""

    def emoji(m):
        alt = _ALT_RE.search(m.group(0))
        return alt.group(1) if alt else ""

    def iframe(m):
        yt = _YOUTUBE_EMBED_RE.match(m.group(1))
        url = f"https://www.youtube.com/watch?v={yt.group(1)}" if yt else m.group(1)
        return f'<p><a href="{url}">{url}</a></p>'

    html = _FB_EMOJI_RE.sub(emoji, html)
    html = _IFRAME_RE.sub(iframe, html)
    return clean_html(html)


def seed_sort_name(title: str, alpha: str | None) -> tuple[str, bool]:
    """Pick a sort_name whose A-Z letter matches the legacy hand-picked letter.

    Returns (sort_name, matched). Tries the smart default first, then files
    the title under the first later word starting with that letter
    ("Sam Lofthus" + L -> "Lofthus, Sam").
    """
    default = default_sort_name(title)
    if not alpha:
        return default, True
    want = alpha.strip()[:1].upper()
    want = want if want.isalpha() else "#"
    if index_letter(default) == want:
        return default, True
    words = title.split()
    for i in range(1, len(words)):
        if index_letter(words[i]) == want:
            return f"{' '.join(words[i:])}, {' '.join(words[:i])}", True
    return default, False


# --------------------------------------------------------------------------
# The importer
# --------------------------------------------------------------------------
class DrupalImporter:
    def __init__(self, dump_path, exclusions: Exclusions, log=print):
        self.dump_path = dump_path
        self.ex = exclusions
        self.log = log
        self.stats: Counter = Counter()
        self.warnings: list[str] = []

    # ---- loading ---------------------------------------------------------
    def load(self):
        self.log(f"Reading {self.dump_path} ...")
        t = read_tables(self.dump_path, TABLES)

        def by_entity(table, *, multi=True):
            out = defaultdict(list)
            for r in sorted(t[table], key=lambda r: r.get("delta", 0)):
                if not r.get("deleted"):
                    out[r["entity_id"]].append(r)
            return out if multi else {k: v[0] for k, v in out.items()}

        self.nodes = {n["nid"]: n for n in t["node_field_data"]}
        self.aliases = {}
        for a in t["path_alias"]:
            m = re.fullmatch(r"/node/(\d+)", a["path"])
            if m:
                self.aliases[int(m.group(1))] = a["alias"]
        self.terms = {r["tid"]: r for r in t["taxonomy_term_field_data"]}
        self.files = {r["fid"]: r["uri"] for r in t["file_managed"]}
        self.users = {u["uid"]: u for u in t["users_field_data"] if u["uid"]}
        self.roles = defaultdict(set)
        for r in t["user__roles"]:
            self.roles[r["entity_id"]].add(r["roles_target_id"])
        self.f = {name: by_entity("node__body" if name == "body" else f"node__field_{name}") for name in FIELD_TABLES}

        # Which nodes come across.
        self.keep: dict[int, dict] = {}
        for nid, n in self.nodes.items():
            if n["type"] in ("page", "gallery"):
                self.stats["skipped: unused type"] += 1
            elif not n["status"]:
                self.stats["skipped: unpublished"] += 1
            elif self.ex.skips_node(n):
                self.stats["skipped: excluded"] += 1
            else:
                self.keep[nid] = n

    # ---- small accessors -------------------------------------------------
    def one(self, field_name, nid, column=None):
        rows = self.f[field_name].get(nid)
        if not rows:
            return None
        return rows[0] if column is None else rows[0][column]

    def refs(self, field_name, nid, column):
        """Target ids of a reference field, in delta order, imported only."""
        return [r[column] for r in self.f[field_name].get(nid, [])]

    def slug_from_alias(self, nid) -> tuple[str, str]:
        alias = self.aliases[nid]
        prefix, _, slug = alias.strip("/").partition("/")
        return prefix, slug

    def owner_uid(self, uid):
        uid = self.ex.reassign.get(uid, uid)
        return None if uid in self.ex.skip_uids else uid

    # ---- run -------------------------------------------------------------
    def run(self):
        self.load()
        with transaction.atomic():
            self.import_genres()
            self.import_taglines()
            self.import_users()
            self.import_directory()
            self.import_releases()
            self.import_events()
            self.import_articles()
            self.import_memberships()
            self.import_legacy_paths()
        self.verify()

    # ---- steps -----------------------------------------------------------
    def import_genres(self):
        self.genres: dict[int, Genre] = {}
        taken = set(Genre.objects.exclude(legacy_tid__isnull=False).values_list("slug", flat=True))
        for tid, term in sorted(self.terms.items()):
            if term["vid"] != "genre":
                continue
            genre = Genre.objects.filter(legacy_tid=tid).first() or Genre(legacy_tid=tid)
            genre.name = term["name"]
            if not genre.slug:
                genre.slug = slugs.unique_slug(slugs.slugify(term["name"], "genre"), taken.__contains__)
            taken.add(genre.slug)
            genre.save()
            self.genres[tid] = genre
            self.stats["genres"] += 1

    def import_taglines(self):
        for term in self.terms.values():
            if term["vid"] == "random_catch_phrase":
                Tagline.objects.get_or_create(text=term["name"])
                self.stats["taglines"] += 1

    def import_users(self):
        self.user_map: dict[int, User] = {}
        from allauth.account.models import EmailAddress

        for uid, u in sorted(self.users.items()):
            if uid in self.ex.skip_uids:
                self.stats["skipped: excluded user"] += 1
                continue
            user = User.objects.filter(legacy_uid=uid).first() or User(legacy_uid=uid)
            user.username = u["name"]
            user.email = u["mail"] or ""
            if u.get("display_name") and u["display_name"] != u["name"]:
                user.display_name = u["display_name"]
            user.is_active = bool(u["status"])
            user.date_joined = ts(u["created"])
            user.last_login = ts(u["login"])
            pw = u["pass"] or ""
            if user.pk and not user.password.startswith(("drupal_", "!")):
                pass  # already changed on the new site; never overwrite on re-import
            elif pw.startswith("$2y$") or pw.startswith("$2b$"):
                user.password = "drupal_bcrypt$" + pw
            elif pw.startswith("$S$"):
                user.password = "drupal_sha512$" + pw
            else:
                user.set_unusable_password()
                self.warnings.append(f"user {u['name']}: unrecognised password hash, set unusable")
            roles = self.roles[uid]
            user.is_staff = user.is_superuser = "administrator" in roles
            if "contributor" in roles and user.trust_level == TrustLevel.NEW:
                user.trust_level = CONTRIBUTOR_TRUST
            user.save()
            # The Drupal address becomes the user's only address. On a re-import
            # this also replaces anonymize_users' placeholder, which would
            # otherwise be a second primary address (allauth allows one).
            EmailAddress.objects.filter(user=user).exclude(email__iexact=user.email).delete()
            if user.email:
                EmailAddress.objects.update_or_create(
                    user=user, email=user.email, defaults={"verified": True, "primary": True}
                )
            self.user_map[uid] = user
            self.stats["users"] += 1

    def _base(self, model, nid, *, slug: str | None = None):
        """Fetch-or-create by legacy_nid and fill the Publishable fields."""
        n = self.keep[nid]
        obj = model.objects.filter(legacy_nid=nid).first() or model(legacy_nid=nid)
        obj.title = n["title"].strip()
        if not obj.slug:
            obj.slug = slug if slug is not None else self.slug_from_alias(nid)[1]
        obj.status = Status.PUBLISHED
        obj.created_at = ts(n["created"])
        obj.published_at = ts(n["created"])
        owner = self.owner_uid(n["uid"])
        obj.created_by = self.user_map.get(owner) if owner else None
        return obj

    def _links(self, obj, rows, uri_col, title_col):
        ct = ContentType.objects.get_for_model(obj)
        Link.objects.filter(content_type=ct, object_id=obj.pk).delete()
        links = []
        for i, r in enumerate(rows):
            uri = (r[uri_col] or "").strip()
            if uri.startswith(("http://", "https://")):
                links.append(Link(content_type=ct, object_id=obj.pk, url=uri[:1000], title=(r[title_col] or "")[:255], order=i))
            elif uri:
                self.warnings.append(f"{obj}: skipped non-web link {uri!r}")
        Link.objects.bulk_create(links)

    def _image_alt(self, nid):
        return (self.one("featured_image_new", nid, "field_featured_image_new_alt") or "")[:255]

    def _image(self, nid) -> str:
        """Path of the item's featured image relative to MEDIA_DIR, e.g.
        "2023-10/flyer.jpg" (Drupal's public://2023-10/flyer.jpg)."""
        uri = self.files.get(self.one("featured_image_new", nid, "field_featured_image_new_target_id"), "")
        if not uri.startswith("public://"):
            if uri:
                self.warnings.append(f"node {nid}: image {uri!r} is not a public file, skipped")
            return ""
        self.stats["images linked"] += 1
        return uri.removeprefix("public://")

    def import_directory(self):
        self.dir_objs: dict[int, object] = {}
        for nid, n in sorted(self.keep.items()):
            model = DIRECTORY_MODELS.get(n["type"])
            if model is None:
                continue
            obj = self._base(model, nid)
            obj.body = clean_legacy_body(self.one("body", nid, "body_value"))
            obj.image = self._image(nid)
            obj.image_alt = self._image_alt(nid)
            if nid in self.ex.sort_names:
                obj.sort_name = self.ex.sort_names[nid]
                self.stats["sort_name: overridden"] += 1
            else:
                sort_name, matched = seed_sort_name(obj.title, self.one("alpha", nid, "field_alpha_value"))
                obj.sort_name = sort_name
                if not matched:
                    self.stats["sort_name: letter not matched"] += 1
            if model is Venue:
                a = self.one("address", nid)
                if a:
                    obj.street = ", ".join(x for x in (a["field_address_address_line1"], a["field_address_address_line2"]) if x)[:255]
                    obj.city = (a["field_address_locality"] or "")[:100]
                    obj.state = (a["field_address_administrative_area"] or "")[:2]
                    obj.postal_code = (a["field_address_postal_code"] or "")[:10]
                    obj.country = (a["field_address_country_code"] or "US")[:2]
            obj.save()
            if model is Promoter:
                self._links(obj, self.f["homepage"].get(nid, []), "field_homepage_uri", "field_homepage_title")
            else:
                self._links(obj, self.f["website"].get(nid, []), "field_website_uri", "field_website_title")
            self.dir_objs[nid] = obj
            self.stats[n["type"]] += 1

    def import_releases(self):
        for nid, n in sorted(self.keep.items()):
            if n["type"] != "release":
                continue
            obj = self._base(Release, nid)
            kind_tid = self.one("type", nid, "field_type_target_id")
            obj.kind = RELEASE_KINDS.get(self.terms.get(kind_tid, {}).get("name"), Release.Kind.PERFORMANCE)
            label = self.dir_objs.get(self.one("label", nid, "field_label_target_id"))
            obj.label = label if isinstance(label, Label) else None
            # Drupal had a SoundCloud-only field (a page URL) and a generic
            # embed field (a player URL). Both land in embed_url, which
            # Release.save() normalizes to a player URL.
            obj.embed_url = (self.one("soundcloud", nid, "field_soundcloud_url")
                             or self.one("media_embed", nid, "field_media_embed_url") or "")
            obj.body = clean_legacy_body(self.one("body", nid, "body_value"))
            obj.cover = self._image(nid)
            obj.cover_alt = self._image_alt(nid)
            obj.save()

            ReleaseCredit.objects.filter(release=obj).delete()
            credits, seen = [], set()
            for target in self.refs("artist", nid, "field_artist_target_id"):
                artist = self.dir_objs.get(target)
                if isinstance(artist, Artist) and artist.pk not in seen:
                    credits.append(ReleaseCredit(release=obj, artist=artist, order=len(credits)))
                    seen.add(artist.pk)
                elif target in self.keep and not isinstance(artist, Artist):
                    self.warnings.append(f"release {obj.title!r}: dropped non-artist credit {self.keep[target]['title']!r}")
            ReleaseCredit.objects.bulk_create(credits)
            obj.genres.set(self._genres(nid))
            self.stats["release"] += 1

    def _genres(self, nid):
        return [self.genres[t] for t in self.refs("genre", nid, "field_genre_target_id") if t in self.genres]

    def import_events(self):
        self.event_redirects: dict[str, str] = {}
        events = [(nid, n) for nid, n in self.keep.items() if n["type"] == "event"]
        # /show/ items first so they keep their slugs; legacy /event/ items
        # then join the same namespace, re-slugged only on a clash.
        events.sort(key=lambda x: (self.slug_from_alias(x[0])[0] != "show", x[0]))
        existing = dict(Event.objects.filter(legacy_nid__isnull=False).values_list("legacy_nid", "slug"))
        taken = set(Event.objects.values_list("slug", flat=True))

        for nid, n in events:
            prefix, slug = self.slug_from_alias(nid)
            if nid in existing:
                new_slug = existing[nid]
            elif slug in taken:
                new_slug = slugs.unique_slug(slug, taken.__contains__)
            else:
                new_slug = slug
            taken.add(new_slug)
            if prefix != "show" and new_slug != slug:
                self.event_redirects[f"/{prefix}/{slug}"] = f"/show/{new_slug}"

            obj = self._base(Event, nid, slug=new_slug)
            t = self.one("time", nid)
            obj.starts_at = utc(t["field_time_value"]) if t else None
            obj.ends_at = utc(t["field_time_end_value"]) if t else None
            venue = self.dir_objs.get(self.one("venue", nid, "field_venue_target_id"))
            obj.venue = venue if isinstance(venue, Venue) else None
            age = self.terms.get(self.one("age_limit", nid, "field_age_limit_target_id"), {}).get("name")
            obj.age_limit = AGE_LIMITS.get(age, "")
            obj.price = decimal(self.one("price", nid, "field_price_value"))
            obj.tickets_url = (self.one("tickets", nid, "field_tickets_uri") or "")[:1000]
            if not obj.tickets_url.startswith(("http://", "https://")):
                obj.tickets_url = ""
            obj.body = clean_legacy_body(self.one("body", nid, "body_value"))
            obj.flyer = self._image(nid)
            obj.flyer_alt = self._image_alt(nid)
            obj.save()

            LineupSlot.objects.filter(event=obj).delete()
            slots, seen = [], set()
            for target in self.refs("artists", nid, "field_artists_target_id"):
                artist = self.dir_objs.get(target)
                if isinstance(artist, Artist) and artist.pk not in seen:
                    slots.append(LineupSlot(event=obj, artist=artist, order=len(slots)))
                    seen.add(artist.pk)
            LineupSlot.objects.bulk_create(slots)

            Presenter.objects.filter(event=obj).delete()
            presenters = []
            for target in self.refs("promoter", nid, "field_promoter_target_id"):
                ent = self.dir_objs.get(target)
                kw = {Promoter: "promoter", Artist: "artist", Label: "label"}.get(type(ent))
                if kw:
                    presenters.append(Presenter(event=obj, order=len(presenters), **{kw: ent}))
            Presenter.objects.bulk_create(presenters)

            obj.genres.set(self._genres(nid))
            self._links(obj, self.f["website"].get(nid, []), "field_website_uri", "field_website_title")
            self.stats["event"] += 1

    def import_articles(self):
        for nid, n in sorted(self.keep.items()):
            if n["type"] != "article":
                continue
            obj = self._base(Article, nid)
            body = self.one("body", nid)
            obj.body = clean_legacy_body(body["body_value"] if body else "")
            obj.summary = clean_legacy_body(body["body_summary"] if body else "")
            by = self.owner_uid(self.one("by", nid, "field_by_target_id"))
            obj.byline = self.user_map.get(by) or obj.created_by
            obj.image = self._image(nid)
            obj.image_alt = self._image_alt(nid)
            obj.save()
            self.stats["article"] += 1

    def import_memberships(self):
        """Each item's Drupal author becomes its owner."""
        for model in (Artist, Venue, Promoter, Label, Release, Event, Article):
            ct = ContentType.objects.get_for_model(model)
            for pk, user_id in model.objects.filter(legacy_nid__isnull=False, created_by__isnull=False).values_list("pk", "created_by"):
                Membership.objects.update_or_create(
                    user_id=user_id, content_type=ct, object_id=pk,
                    defaults={"role": Role.OWNER, "state": Membership.State.ACTIVE},
                )
                self.stats["memberships"] += 1

    def import_legacy_paths(self):
        rows = {f"/taxonomy/term/{tid}": f"/genre/{g.slug}" for tid, g in self.genres.items()}
        rows.update(self.event_redirects)
        rows["/performances"] = "/mixes"
        for path, target in rows.items():
            LegacyPath.objects.update_or_create(path=path, defaults={"target": target})
        self.stats["legacy redirects"] = len(rows)

    # ---- verification ----------------------------------------------------
    def verify(self):
        """Every imported Drupal alias must resolve to an item or a redirect."""
        models = {"artist": Artist, "venue": Venue, "promoter": Promoter, "label": Label,
                  "audio": Release, "show": Event, "article": Article}
        slugs_by_prefix = {p: set(m.objects.values_list("slug", flat=True)) for p, m in models.items()}
        redirects = set(LegacyPath.objects.values_list("path", flat=True))
        missing = []
        for nid in self.keep:
            prefix, slug = self.slug_from_alias(nid)
            path = f"/{prefix}/{slug}"
            if path in redirects:
                continue
            if prefix == "event":
                prefix = "show"  # middleware prefix rule
            if slug not in slugs_by_prefix.get(prefix, ()):
                missing.append(path)
        self.stats["verify: aliases checked"] = len(self.keep)
        self.stats["verify: unresolved"] = len(missing)
        self.warnings.extend(f"unresolved legacy URL {p}" for p in missing)
