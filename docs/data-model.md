# Data model

```
                       ┌──────────┐
                       │  Genre   │
                       └────┬─────┘
                  many-to-many │ many-to-many
        ┌───────────────────┴───────────────────┐
┌───────▼────────┐  LineupSlot (ordered)  ┌─────▼──────┐  ReleaseCredit  ┌────────┐
│     Event      │◄──────────────────────►│   Artist   │◄───────────────►│Release │
│ /show/<slug>   │                        │/artist/... │   (ordered)     │/audio/ │
└─┬──────┬───────┘                        └────────────┘                 └───┬────┘
  │      │ Presenter (ordered, any number):                                  │ label
  │      └──► exactly one of Promoter │ Artist │ Label                       ▼
  │ venue                                                               ┌────────┐
  ▼                                                                     │ Label  │
┌────────┐        ┌───────────────┐                                     └────────┘
│ Venue  │        │ EventSeries   │──► generates Event rows (one per date)
└────────┘        │ RRULE         │
                  └───────────────┘

User ──Membership(role: owner|editor)──► any item (Artist, Venue, Event, ...)
```

## Shared base: `Publishable`

Every content type has:

| Field | Notes |
|---|---|
| `title` | |
| `slug` | Generated from the title with the legacy rules, or entered by hand. Unique per URL prefix |
| `status` | `draft`, `pending`, `published`, `rejected`, `archived` |
| `moderation_note` | Shown to the submitter on rejection |
| `published_at`, `created_at`, `updated_at`, `created_by` | |
| `legacy_nid` | Drupal node id (import and `/node/N` redirects) |
| `memberships` | Owners and editors |

Directory entries (`Artist`, `Venue`, `Promoter`, `Label`) add `index_letter` (the A–Z page; the form's required "Letter to sort by"), `sort_name` (order within the letter; made from the name and that letter), `body`, `image`, `image_alt` and `links`.

## Types

| Model | URL | Key fields |
|---|---|---|
| `Event` | `/show/<slug>` (legacy `/event/<slug>` redirects) | `starts_at`, `ends_at` (form accepts an end time or a duration), `venue`, lineup (ordered artists), presenters (any number of promoters, artists or labels), `genres`, `age_limit`, `prices` (ordered rows: description + amount; none shows nothing, a $0 row shows "Free"), `tickets_url`, `flyer`, `body`, `links`, `series`, `cancelled` |
| `EventSeries` | — | `rrule` (iCalendar), `first_start`, `duration`, `until`, `template` event. Planned (model only so far): dates generated ahead as real `Event` rows with the date in the slug (`/show/second-saturdays-2027-01-09`). An edited date is detached from the series |
| `Submission` / `Change` | — | Moderation (Phase B; models only so far): everything saved together is reviewed as one unit. New items are unpublished rows. Edits to published items are held as JSON drafts until approved |
| `Release` | `/audio/<slug>` | `kind` (performance → `/mixes`, release → `/releases`), credited artists (ordered), `label`, `genres`, `embed_url` (SoundCloud, Bandcamp, Mixcloud, YouTube, Traxsource, Beatport… from an allow-list), `audio_file` (waveform player, see [audio.md](audio.md)), `cover`, `body` |
| `Artist` | `/artist/<slug>` | (directory fields only) |
| `Venue` | `/venue/<slug>` | street (or a note such as "DM for address"), city, state, postal code, country. The map comes from Google using the name and address. `latitude`/`longitude` exist but are unused, kept for a planned map of upcoming shows |
| `Promoter` | `/promoter/<slug>` | |
| `Label` | `/label/<slug>` | |
| `Article` | `/article/<slug>` | `byline` (user), `summary`, `body`, `image`, `featured` |
| `Genre` | `/genre/<slug>` | `name`, `legacy_tid` |
| `Link` | — | URL + optional title on any item, ordered |
| `Tagline` | — | footer catch phrases |
| `Upload` | — | log of uploads started (back office, kept 90 days); used for the upload limits |

## What changed from Drupal, and why

| Drupal | Now | Why |
|---|---|---|
| "node" of type X | One Django model per type | Plain Python objects. Typed fields and relations |
| `field_alpha` (hand-picked letter) | `sort_name` + derived `index_letter` | Sorts within a letter. Defaults sensibly |
| `field_promoter` → artist/promoter/label, max 4 | `Presenter` rows, any number | Same flexibility, enforced by the database |
| `field_type` term (Performance/Release) | `Release.kind` choice | Two fixed values don't need a taxonomy |
| `age_limit` vocabulary | `Event.age_limit` choice | Same |
| `field_soundcloud` + `field_media_embed` | one `embed_url` | One player field, provider detected from the URL |
| One author (`uid`) per item | `Membership` owners and editors | Bands, venue staff and promoter teams |
| No recurrence | `EventSeries` | Weekly and monthly nights |
| Price only | `prices` rows (description + amount) | Presale/door details had been stuffed into the body |
