# Migrating from Drupal

On a server or in dev, use the wrapper script, which finds the dump, mounts
it into a container and anonymizes members outside production, then adds the
packaged Network links and Stuff articles and queues missing thumbnails and
waveforms (see [deployment.md](deployment.md#5-load-the-old-drupal-content)):

```sh
./scripts/import-legacy.sh [path/to/dump.sql.gz] [--dry-run]
```

The underlying command:

```sh
python manage.py import_drupal path/to/drupal-dump.sql.gz --exclusions path/to/exclusions.toml
python manage.py import_drupal ... --dry-run   # run everything, then roll back
python manage.py check_urls path/to/drupal-dump.sql.gz path/to/old-sitemap.xml   # after the import: old addresses open the same pages
```

The importer reads a `mysqldump` file directly (plain or gzipped), so no
MySQL server is needed. It is idempotent: rows are matched on their legacy
ids, so it can be re-run until the cut-over. It finishes with a verify step
that checks every imported Drupal URL resolves.

Only **published** content is migrated: content types, fields, taxonomy,
users and authorship. Unpublished items, Drupal's Views, blocks, menus,
caches, search index and revisions are not. Pictures and audio are linked
to their items by path; the files themselves are copied into the media
folder separately (step 3 of the cut-over checklist).

A full run on the final dump (2026-12-22) imports 3,535 items, 121 genres,
8 taglines and 29 users, with 0 unresolved URLs.

## Field mapping

| Drupal | New |
|---|---|
| `node.type = event` | `events.Event` |
| `field_time` (daterange, UTC) | `starts_at` / `ends_at` |
| `field_venue` | `venue` |
| `field_artists` (delta order) | `LineupSlot(order=delta)` |
| `field_promoter` → promoter / artist / label | `Presenter` with the matching FK |
| `field_genre` | `genres` |
| `field_age_limit` term | `age_limit` (All Ages / 16+ / 18+ / 21+) |
| `field_price`, `field_tickets`, `field_website` | one `prices` row, `tickets_url`, `links` |
| `node.type = release` | `releases.Release` |
| `field_type` term | `kind` (Performance / Release) |
| `field_artist` ("By") | `ReleaseCredit`. The single promoter credit is dropped (logged) |
| `field_label` | `label` |
| `field_soundcloud` / `field_media_embed` | `embed_url` |
| `node.type = artist / venue / promoter / label` | `directory.*` |
| `field_alpha` | `index_letter`, and seeds `sort_name` so the A–Z letter is unchanged ("Sam Lofthus" + L → "Lofthus, Sam"). 9 legacy letters that look like typos are not reproduced |
| `field_address` | venue address fields |
| `field_website` / `field_homepage` | `links` |
| `node.type = article`, `field_by` | `articles.Article`, `byline` |
| `body` (+ format) | `body`, sanitized with `nh3`. Facebook emoji pasted as images become emoji characters. YouTube iframes become links. External hot-linked images are dropped |
| `node.status` | published items only. Unpublished items are not imported |
| role `administrator` / `contributor` | staff + superuser (Admin) / User + Contributor + Trusted (they already published directly) |
| `node.uid` | `created_by` + `Membership` (owner) |
| taxonomy `genre` | `core.Genre` (all 121 kept) |
| taxonomy `random_catch_phrase` | `core.Tagline` |
| users | `accounts.User`. All Drupal password hashes (`$2y$` bcrypt and older `$S$` SHA-512) are kept and verified on first login, then upgraded |
| not migrated | `gallery` and `page` types, `tags`, `media_directories`, comments |

Site-specific exclusions (accounts or items deliberately left out) are passed
in a private file with `--exclusions` and are not part of this repository.
Excluded items leave no trace: their old URLs return the ordinary 404.

## URL map

Content URLs keep their exact path. Other legacy paths are served or redirected:

| Legacy path | New behaviour |
|---|---|
| `/show/<slug>` | Event page |
| `/event/<slug>` (18 events from before ~2022) | 301 → `/show/<slug>` by prefix rule (the owner's choice: shows live under /show/). The one clash, `/event/decadance`, was re-slugged `decadance-11` and has its own 301 |
| `/audio/<slug>` (all Performances and Releases) | 301 → `/media/<slug>` by prefix rule, same slug (the owner's choice: they can be video too) |
| `/artist/…`, `/venue/…`, `/promoter/…`, `/label/…`, `/article/…` | Same path |
| `/shows` | Same path |
| `/shows_upcoming`, `/shows-past`, `/shows-just-announced` | 301 → `/shows`: one list of every show from a chosen day on, in place of the separate lists |
| `/articles` | Same path |
| `/performances`, `/releases` | 301 → `/media`, one page with a row each (the owner's choice), keeping `?genre=`; `?page=N` becomes `?performances_page=N` or `?releases_page=N`. The old `/mixes` → 301 `/performances` (then on to `/media`), keeping `?genre=` and `?page=` |
| `/artists`, `/artists/<letter>` (also labels, promoters, venues) | Same paths. Entries starting with a digit, or with no letter, are under `/artists/%23`; the old digit pages (`/venues/1`) and `/artists/~` redirect there |
| `/artist/<slug>/releases`, `/artist/<slug>/artist-shows`, `/venue/<slug>/venue-shows`, `/promoter/<slug>/promoter-shows` | Same paths |
| `/taxonomy/term/<tid>` | 301 → `/genre/<slug>` |
| `/node/<nid>` | 301 → the item's URL |
| `?page=N` on listings | Same parameter, now counted from 1 (Drupal counted from 0), so old list links land one page off |
| `/rss.xml` | Site-wide feed (kept). Per-section feeds added: `/articles/rss.xml`, `/shows/rss.xml`, `/performances/rss.xml`, `/releases/rss.xml`, plus one per artist, venue, promoter and genre |
| `/sitemap.xml` | Same path |
| `/sites/default/files/…` | Not served any more (the owner's choice). The same files are at `/files/…`, same layout; pictures in imported text are rewritten to `/files/` by the importer |
| `/user/<uid>`, `/chillwat` | 404. No public user pages |
| Deliberately excluded items | 404 |

## Cut-over checklist

1. Final Drupal dump → import into prod: `./scripts/import-legacy.sh` (production keeps real emails).
2. Run the importer's verify step: every migrated Drupal alias returns 200 or 301.
   Then save the old site's `/sitemap.xml` and run `check_urls` (above). It checks the database of the site it runs in, so on a server run it there, with the dump and sitemap mounted like the import's:
   `docker compose run --rm -T -v $HOME/import:/import:ro web python manage.py check_urls /import/<dump>.sql.gz /import/old-sitemap.xml --report /tmp/report.md` (the report is written inside the throwaway container: add `&& cat /tmp/report.md` through `sh -c` to keep it).
   The old genre pages (`/taxonomy/term/<tid>`) have no named address in the dump, so the check skips them; they redirect to `/genre/<slug>`.
   Every old address should then be "served" (opens at the same address), "event → show", "audio → media", "mixes → performances" or "lists → media" (the old `/event/` and `/audio/` addresses and the `/mixes`, `/releases` and `/performances` lists, redirected by design); anything else needs a look, apart from items deliberately not migrated. Content added to the old site after the dump is ignored.
3. Copy `sites/default/files` into the media folder (`MEDIA_DIR`, default `./data/media`).
   Then queue the resized copies for the worker: `docker compose exec web python manage.py make_thumbnails`.
   Staging: copy them from production's folder (mounted read-only at `/mnt/prod`, see deployment.md) without deleting anything, since dev and staging share one media folder: `rsync -rt /mnt/prod/media/ /mnt/nas/media/`, then `make_thumbnails` there too. (`refresh-from-prod.sh --media` would also replace staging's database and delete files production doesn't have.)
4. Point the public hostname (Cloudflare Tunnel or DNS) at the new production VM.
5. Keep the Drupal server read-only for a few weeks as a fallback.
