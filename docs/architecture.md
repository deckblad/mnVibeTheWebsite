# Architecture

mnVibe is a server-rendered Django application backed by PostgreSQL, run with
Docker Compose behind Caddy. It is deliberately boring: every piece is a
widely used open-source component with good documentation.

## Components

```
            Internet
               │ 80/443
        ┌──────▼──────┐   static files, uploaded media,
        │    Caddy    │   automatic HTTPS, legacy /sites/default/files paths
        └──────┬──────┘
               │ :8000
        ┌──────▼──────┐        ┌──────────────┐
        │ web (Django │        │ worker       │  email, image resizing,
        │  + gunicorn)│        │ (db_worker)  │  recurring-event dates,
        └──────┬──────┘        └──────┬───────┘  geocoding, cross-posting
               │                      │
        ┌──────▼──────────────────────▼──┐
        │ PostgreSQL 17                  │  data, full-text search,
        │                                │  background job queue
        └────────────────────────────────┘
```

| Concern | Choice | Why |
|---|---|---|
| Framework | Django 5.2 LTS | Admin, auth, ORM, forms, feeds and sitemaps built in |
| Database | PostgreSQL 17 | Relational content; built-in full-text search |
| Background jobs | `django-tasks` (database backend) | Postgres-backed queue, so no Redis |
| Accounts | `django-allauth` | Registration, email verification, password reset |
| Web server | Caddy 2 | Automatic TLS, simple config, serves files |
| Rich text editor | TinyMCE 7 via `django-tinymce` | Familiar editor, self-hosted (no Tiny Cloud), GPL-compatible. Minimal toolbar |
| HTML sanitizing | `nh3` | Rich-text fields are cleaned on save to the same tags the toolbar offers |
| Recurrence | RFC 5545 RRULE via `python-dateutil` | The iCalendar standard. Also feeds iCal export |
| Packaging | Docker Compose | `git clone`, configure `.env`, `docker compose up` |

## Django apps

| App | Contents |
|---|---|
| `core` | `Publishable` base model (title, slug, status, audit), `Genre`, `Link`, `Tagline`, slug and sort-name helpers, home page, feeds, sitemap, search |
| `accounts` | Custom `User` with trust level, `Membership` (owner/editor of an item), member dashboard |
| `directory` | `Artist`, `Venue`, `Promoter`, `Label` and their A–Z indexes |
| `events` | `Event`, `LineupSlot`, `Presenter`, `EventSeries` (recurring) |
| `releases` | `Release` (Performance or Release), `ReleaseCredit` |
| `articles` | `Article` (news / "Stuff") |
| `moderation` | `Submission` and `Change`: drafts, the review queue, history |
| `legacy` | `LegacyPath` redirects, Drupal password hashers, `import_drupal` command |

See [data-model.md](data-model.md) for fields and relationships.

## Two front doors, one backend

- **Django admin** (`/admin/`): the owner and moderators only. Moderation queue, user management, everything.
- **Member dashboard** (`/my/`): ordinary forms for registered users to create and edit the items they own or edit, see the status of their submissions, and manage their item's team.

Both use the same models and the same permission rules.

## Permissions and moderation

**Site-wide roles**

| Role | How | Can |
|---|---|---|
| Visitor | — | Read published content |
| Member (new) | Self-registered, email verified | Create items. Edit items they own or edit. **New items and edits are held as drafts until a moderator approves them** |
| Member (trusted) | Automatic after `TRUST_THRESHOLD` approved submissions, or promoted by staff | Same, but changes go live immediately (still logged for review) |
| Restricted | Set by staff | Sign in only |
| Moderator | Django group + `is_staff` | Approve or reject submissions, manage items and members |
| Admin | `is_superuser` | Everything, including articles and cross-posting |

**Per-item roles** (`Membership`): several people per item.

| Role | Can |
|---|---|
| Owner | Edit. Invite or remove editors and owners. Archive |
| Editor | Edit only |

- A member who creates an item becomes its owner.
- An item with no owner can be **claimed** by a member. The claim is a pending membership that a moderator approves, unless the member is trusted.

**Drafts and the review queue** (`mnvibe/moderation`)

A new member can do the whole job in one go: create an event, add artists to the lineup, pick or create the venue and promoters, and submit. Everything saved together forms one **Submission**, which a moderator approves or rejects as a unit.

- **New items** (the event, plus any new artist or venue created along the way) are real rows with status `draft` → `pending`. They can be linked to straight away, but nothing unpublished is shown publicly. Approval publishes them all.
- **Edits to published items** never touch the live page. The proposed values are stored as a draft **Change**, so the member sees their version and the public sees the current one until it's approved. If the live item changed in the meantime, the moderator is warned about the conflict.
- **Trusted members** use the same path, but their submissions are approved automatically and kept as history.
- Each approval counts towards the submitter becoming trusted.

**Content status** of the live row: `draft`, `pending`, `published`, `rejected` (new item declined, with a note) and `archived` (taken down, URL returns 404).

## URLs and slugs

- Public URLs match the legacy site exactly, e.g. `/show/<slug>`, `/artist/<slug>`, `/audio/<slug>`. See [migration.md](migration.md#url-map).
- Slugs are generated with the legacy Drupal rules (`mnvibe/core/slugs.py`), which reproduce 3,545 of 3,546 existing URLs.
- Any slug can be set by hand. Uniqueness is validated per URL prefix.

## Environments

The same `docker-compose.yml` runs every environment. Only `.env` differs.

| Environment | Where | Data |
|---|---|---|
| dev | Developer machine (`DJANGO_DEBUG=true`) | Anonymized copy, or a fresh import |
| test (optional) | Clone of the prod LXC on Proxmox | Restored from the latest prod backup |
| prod | LXC/VM on Proxmox | Live |

## Backups

Everything stateful lives in `./data/` (Postgres, media, Caddy certificates) plus `.env`.

1. **Machine level:** Proxmox snapshots or Proxmox Backup Server for the whole LXC/VM.
2. **App level (portable):** a nightly `pg_dump` plus `./data/media`, pushed to a restic or borg repository. Restoring onto a fresh machine is `git clone` + `.env` + restore dump + restore media + `docker compose up`.

## Deliberately not included (yet)

- Galleries: after the first launch.
- Public REST API: planned for a future mobile app. The models are ready for it.
- Social cross-posting: an optional module for articles, added after launch.
- Analytics: a separate self-hosted container (Umami / Plausible / Matomo), not part of this app.
