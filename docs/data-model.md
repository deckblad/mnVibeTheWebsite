# Data model

```
                       ┌──────────┐
                       │  Genre   │
                       └────┬─────┘
                  many-to-many │ many-to-many
        ┌───────────────────┴───────────────────┐
┌───────▼────────┐  LineupSlot (ordered)  ┌─────▼──────┐  ReleaseCredit  ┌────────┐
│     Event      │◄──────────────────────►│   Artist   │◄───────────────►│Release │
│ /show/<slug>   │                        │/artist/... │   (ordered)     │/media/ │
└─┬──────┬───────┘                        └────────────┘                 └───┬────┘
  │      │ Presenter (ordered, any number):                                  │ label
  │      └──► exactly one of Promoter │ Artist │ Label                       ▼
  │ venue                                                               ┌────────┐
  ▼                                                                     │ Label  │
┌────────┐        ┌───────────────┐                                     └────────┘
│ Venue  │        │ EventSeries   │──► generates Event rows (one per date)
└────────┘        │ RRULE         │
                  └───────────────┘

User ──Membership (owner, one per item)──► any item (Artist, Venue, Event, ...)
```

## Shared base: `Publishable`

Every content type has:

| Field | Notes |
|---|---|
| `title` | |
| `slug` | Generated from the title with the legacy rules, or entered by hand (Admins only). Unique per URL prefix |
| `status` | `draft`, `pending`, `published`, `rejected`, `archived` |
| `moderation_note` | Shown to the submitter on rejection |
| `published_at`, `created_at`, `updated_at`, `created_by` | |
| `legacy_nid` | Drupal node id (import and `/node/N` redirects) |
| `memberships` | The item's owner (one at most) |

Directory entries (`Artist`, `Venue`, `Promoter`, `Label`) add `index_letter` (the A–Z page; the form's required "Letter to sort by"), `sort_name` (order within the letter; made from the name and that letter), `body`, `image`, `image_alt` and `links`.

## Types

| Model | URL | Key fields |
|---|---|---|
| `Event` | `/show/<slug>` (legacy `/event/<slug>` redirects) | `starts_at`, `ends_at` (both required on the form, as date + time; can span several days. Some imported shows lack them), `venue`, lineup (ordered artists), presenters (any number of promoters, artists or labels), `genres`, `age_limit`, `prices` (ordered rows: description + amount; none shows nothing, a $0 row shows "Free"), `tickets_url`, `flyer`, `body`, `links`, `cancelled`; for repeating shows `series`, `series_date` (its slot) and `detached_from_series` |
| `EventSeries` | `/show/<slug>` (shared with shows) | `rrule` (weekly, every N weeks, or monthly on the nth or last weekday), `first_start`, `duration` (clock time), `until` (required). The next few dates (4 by default, Site settings) exist as real `Event` rows, topped up hourly and whenever a series is saved (`extend_series`, run by the scheduler). Dates nobody edited link to the series page; a date edited on its own ("this date only") gets its own page, `/show/<title>-YYYY-MM-DD`. "This and later dates" changes later dates and never the past. A status change (e.g. publishing) reaches every current and future date either way, without detaching |
| `Submission` / `Change` | `/moderation/`, `/moderation/<id>/` | Moderation: everything saved together is reviewed as one unit. New items are unpublished rows. Edits to published items are held as JSON (the submitted form; new files under `held/`) until published or discarded; rejected ones go back to the member to fix |
| `Release` | `/media/<slug>` (legacy `/audio/<slug>` redirects); called "media" on the site | `kind` (performance or release: the two rows on `/media`), credited artists (ordered), `label`, `genres`, `embed_url` (SoundCloud, Bandcamp, Mixcloud, YouTube, Traxsource, Beatport… from an allow-list), `audio_file` (waveform player, see [audio.md](audio.md)), `cover`, `body` |
| `Artist` | `/artist/<slug>` | (directory fields only) |
| `Venue` | `/venue/<slug>` | street (or a note such as "DM for address"), city, state, postal code, country. The map comes from Google using the name and address. `latitude`/`longitude` exist but are unused, kept for a planned map of upcoming shows |
| `Promoter` | `/promoter/<slug>` | |
| `Label` | `/label/<slug>` | |
| `Article` | `/article/<slug>` | `byline` (user), `summary` (or, when blank, the start of `body` as its teaser), `body`, `image`, `featured` (at most one article, enforced by the database) |
| `Genre` | `/genre/<slug>` (+ `/performances`, `/releases` tabs) | `name`, `legacy_tid` |
| `NetworkLink` | listed on `/network` (no page of its own; edited at `/network/<slug>/edit`) | `title` ("Name"), `url` and `image` (both required), `description` (optional, plain text), `image_alt`, owner (`memberships`). Called "Link" on the site; Admins only |
| `Link` | — | URL + optional title on any item, ordered |
| `Tagline` | — | footer catch phrases |
| `ImageEdit` | — | the crop and turn applied to a picture, and the file as uploaded, so a later edit starts from the original (see the picture editor in [architecture.md](architecture.md)) |
| `Upload` | — | log of uploads started (back office, kept 90 days); used for the upload limits |
| `SiteSettings` | `/admin/` | one row of owner-adjustable values (from address, page sizes, limits, moderation threshold…), read with `site_settings()` |
| `LegacyPath` | — | old addresses that now live elsewhere (`/node/N`, `/taxonomy/term/N`, renamed pages, re-slugged items); each a 301 |

**Packaged Network links.** The links made on dev ship with the code in `mnvibe/network/seed/`: `links.json` (name, web address, description, picture description, slug, picture file) and the pictures in `images/`. After changing links on dev, run `python manage.py export_network_links` and commit the folder. `deploy.sh` (and `import-legacy.sh`) run `load_network_links`, which adds any packaged link the database doesn't have, matched by slug. Links already there are never changed or removed, so edits made on a server stay; a packaged link deleted on a server comes back on the next deploy unless it's also deleted on dev and exported again.

**Packaged Stuff articles.** Articles written on the new site that an import from the old site wouldn't bring (the launch welcome article, "It's That New New") ship the same way, in `mnvibe/articles/seed/`: `articles.json` (slug, title, summary, text, picture description, featured, status, published time, and the usernames of the byline and owner) and the pictures in `images/`. `python manage.py export_articles <slug>…` writes the package from dev (with no slugs, the ones already packaged again). `deploy.sh` and `import-legacy.sh` run `load_articles`, which adds any packaged article the database doesn't have, matched by slug, with its byline and owner when those members exist. A packaged featured article takes over from the one featured before. Articles already there are never changed, except that an empty byline or owner is filled in once that member exists.

## What changed from Drupal, and why

| Drupal | Now | Why |
|---|---|---|
| "node" of type X | One Django model per type | Plain Python objects. Typed fields and relations |
| `field_alpha` (hand-picked letter) | `sort_name` + derived `index_letter` | Sorts within a letter. Defaults sensibly |
| `field_promoter` → artist/promoter/label, max 4 | `Presenter` rows, any number | Same flexibility, enforced by the database |
| `field_type` term (Performance/Release) | `Release.kind` choice | Two fixed values don't need a taxonomy |
| `age_limit` vocabulary | `Event.age_limit` choice | Same |
| `field_soundcloud` + `field_media_embed` | one `embed_url` | One player field, provider detected from the URL |
| One author (`uid`) per item | One `Membership` owner per item | Same as before: one owner |
| No recurrence | `EventSeries` | Weekly and monthly nights |
| Price only | `prices` rows (description + amount) | Presale/door details had been stuffed into the body |
