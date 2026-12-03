# Deployment

mnVibe runs as one Docker Compose stack per environment. Each server
environment is its own small Debian VM on Proxmox, and the database lives in
the same stack as the app. Environments are isolated from each other, which
matters more than separating the database from the web server at this scale.

```
 Developer PC (Docker Desktop)     Proxmox
 ┌───────────────────────┐        ┌──────────────────────┐   ┌──────────────────────┐
 │ DEV                   │  push  │ STAGING VM           │   │ PRODUCTION VM        │
 │ code reloads on save  │ ─────► │ same stack as prod   │──►│ db · web · worker ·  │
 │ db · web · mailpit    │  main  │ anonymized prod copy │tag│ caddy                │
 └───────────────────────┘        │ via Cloudflare Tunnel│   │                      │
                                  └──────────────────────┘   └──────────────────────┘
```

| | Dev | Staging | Production |
|---|---|---|---|
| Runs on | Your PC (Docker Desktop) | Proxmox VM, 2 vCPU / 2 GB | Proxmox VM, 2 vCPU / 4 GB |
| Deployed from | Your working copy | `main` | A release tag (`v0.3.0`) |
| Data | Fresh Drupal import or a copy | Anonymized copy of production | Live |
| Email | Mailpit (nothing leaves) | Mailpit (nothing leaves) | Gmail SMTP |
| Reachable | Your PC only | Internet, through Cloudflare Tunnel | Internet |

Two rules keep this trustworthy:

1. **The same code and image go everywhere.** Only `.env` differs.
2. **Data only flows downhill.** Production is copied to staging, never the reverse.

## The stack

`docker-compose.yml` defines:

| Service | What it does |
|---|---|
| `db` | PostgreSQL 17. Never exposed outside the stack |
| `web` | Django + gunicorn |
| `worker` | Background jobs (`manage.py db_worker`) |
| `caddy` | Serves static and uploaded files, proxies to `web`, and handles HTTPS when the VM faces the internet directly |
| `cloudflared` | *Optional* (`COMPOSE_PROFILES=tunnel`): Cloudflare Tunnel connector |
| `mailpit` | *Optional* (`COMPOSE_PROFILES=mailpit`): catches all outgoing email in a web inbox on port 8025 |

Everything that must survive lives in `./data/` (database, uploads, Caddy
certificates, backups) and `.env`. Containers themselves are disposable.

## Development (your PC)

1. Install [Docker Desktop](https://www.docker.com/products/docker-desktop/).
2. In the repo:
   ```sh
   cp .env.example .env
   ```
   Then edit `.env` with the **DEV** values from the bottom of the file
   (`DJANGO_DEBUG=true`, `COMPOSE_FILE=docker-compose.yml;compose.dev.yml`, ...).
3. Start everything:
   ```sh
   docker compose up -d
   docker compose exec web python manage.py migrate
   docker compose exec web python manage.py createsuperuser
   ```
4. Open http://localhost:8000. Email sent by the app shows up at http://localhost:8025.

Your source folder is mounted into the containers, so saved changes reload
immediately. To load the legacy content:

```sh
docker compose exec web python manage.py import_drupal .ignored/<dump>.sql.gz \
    --exclusions .ignored/migration-exclusions.toml
```

Useful commands:

| Command | Does |
|---|---|
| `docker compose ps` | What's running |
| `docker compose logs -f web` | Follow the app's log |
| `docker compose exec web python manage.py shell` | Django shell |
| `docker compose exec web pytest` | Run the tests |
| `docker compose down` | Stop everything (data in `./data` is kept) |

## Creating a server VM (staging or production)

### 1. A reusable Proxmox template (once)

1. Create a VM from the Debian 13 (or 12) netinst ISO. 2 vCPU, 2 GB RAM, 32 GB disk is plenty. Enable the QEMU guest agent.
2. Install Debian with SSH server only, then as root:
   ```sh
   apt-get install -y qemu-guest-agent
   bash bootstrap-vm.sh          # copy scripts/bootstrap-vm.sh over first
   ```
3. Shut it down and **Convert to template** in Proxmox.

Every environment VM is then a **Full Clone** of the template, so they start out identical.

### 2. Per environment

On the cloned VM (give it a hostname such as `mnvibe-staging`):

```sh
sudo mkdir -p /srv/mnvibe && sudo chown "$USER" /srv/mnvibe
git clone https://github.com/deckblad/mnVibeTheWebsite /srv/mnvibe
cd /srv/mnvibe
cp .env.example .env
nano .env                       # STAGING or PRODUCTION values, new secrets
bash scripts/deploy.sh          # staging: latest main
```

Then create the first admin account:

```sh
docker compose exec web python manage.py createsuperuser
```

## Staging through Cloudflare Tunnel

Cloudflare Tunnel needs **no open ports on your router**. The `cloudflared`
container makes an outbound connection to Cloudflare, and visitors to
`staging.mnvibe.com` reach the VM through it. Cloudflare provides HTTPS.

1. In the Cloudflare dashboard: **Zero Trust → Networks → Tunnels → Create a tunnel** (type *Cloudflared*). Copy the token.
2. Add a **public hostname**: `staging.mnvibe.com` → service `HTTP` → `caddy:80`.
3. In the staging `.env`:
   ```
   SITE_DOMAIN=staging.mnvibe.com
   SITE_APEX_DOMAIN=
   SITE_ADDRESS=:80
   ROBOTS_TAG="noindex, nofollow"
   COMPOSE_PROFILES=tunnel,mailpit
   TUNNEL_TOKEN=<token>
   ```
4. `docker compose up -d`.
5. **Recommended:** put staging behind **Cloudflare Access** (Zero Trust → Access → Applications) so only you and invited testers can open it. It's free for small teams and needs no code.

Staging also sends `X-Robots-Tag: noindex` so search engines ignore it.

Production can use a tunnel the same way (`SITE_ADDRESS=:80`,
`COMPOSE_PROFILES=tunnel`), or face the internet directly on ports 80/443
with Caddy's automatic HTTPS.

## Releasing

```
work on main ──push──► deploy to staging ──check it──► tag vX.Y.Z ──► deploy tag to production
```

1. Push to `main`.
2. On the staging VM: `cd /srv/mnvibe && bash scripts/deploy.sh`
3. Check staging.
4. Tag the release (on your PC):
   ```sh
   git tag -a v0.3.0 -m "v0.3.0" && git push origin v0.3.0
   ```
5. On the production VM: `cd /srv/mnvibe && bash scripts/deploy.sh v0.3.0`

`deploy.sh` backs up the database, checks out the version, builds the image,
runs migrations, collects static files and restarts the containers. Expect
a few seconds of downtime.

**Rolling back:** deploy the previous tag (`bash scripts/deploy.sh v0.2.0`).
If a migration must be undone, restore the backup `deploy.sh` made just
before (`data/backups/`).

**Later, automated:** a GitHub Actions workflow with a self-hosted runner on
Proxmox can run the same script automatically: staging on every push to
`main`, production on a tag after manual approval. The script stays the same.

## Backups

| Layer | How | Restores |
|---|---|---|
| Whole VM | Proxmox Backup Server or scheduled `vzdump` snapshots | The entire machine, quickly |
| Database | `scripts/backup.sh`, nightly via cron + before every deploy. Keeps 14 dumps in `data/backups/` | Database onto any machine |
| Off-site | `restic` (or `borg`) copies `data/backups/` and `data/media/` to another disk or host | Everything after losing the Proxmox box |

Nightly cron on production (`crontab -e`):

```
15 3 * * *  cd /srv/mnvibe && bash scripts/backup.sh >> data/backups/backup.log 2>&1
```

**Restoring on a new machine:** clone the repo, put back `.env` and `data/`,
then `bash scripts/deploy.sh <tag>`.

## Refreshing staging with production data

```sh
# on the staging VM
scp prod-vm:/srv/mnvibe/data/backups/latest.sql.gz /tmp/prod.sql.gz
bash scripts/restore-to-staging.sh /tmp/prod.sql.gz
```

The script refuses to run unless `.env` says `DJANGO_ENV=staging` (or
`dev`). After loading, it runs `anonymize_users`, which replaces every
member's email with a placeholder and disables their password. Staging is
public, so it must not hold members' real logins. Staff accounts are left
unchanged.
