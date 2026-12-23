# Deployment

mnVibe runs as one Docker Compose stack per environment. Each server
environment is its own small Debian VM on Proxmox, and the database lives in
the same stack as the app. Environments are isolated from each other, which
matters more than separating the database from the web server at this scale.

```
 Developer PC (Docker Desktop)     Proxmox
 ┌───────────────────────┐        ┌──────────────────────┐   ┌──────────────────────┐
 │ DEV                   │staging │ STAGING VM           │   │ PRODUCTION VM        │
 │ feature branches      │ ─────► │ same stack as prod   │   │ db · web · worker ·  │
 │ db·web·worker·mailpit │ branch │ anonymized prod copy │   │ scheduler · caddy    │
 └───────────┬───────────┘        │ via Cloudflare Tunnel│   └──────────▲───────────┘
             │                    └──────────────────────┘              │
             └─────────────────── main + version tag ───────────────────┘
```

Features go from dev to staging to be tried out, and separately from dev
to `main` (production) when released; see [Branches and
releases](#branches-and-releases).

| | Dev | Staging | Production |
|---|---|---|---|
| Runs on | Your PC (Docker Desktop) | Proxmox VM, 2 vCPU / 2 GB | Proxmox VM, 2 vCPU / 4 GB |
| Deployed from | Your working copy (a `feature/` branch) | The `staging` branch | The newest version tag on `main` (`v0.2.0`) |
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
| `worker` | Background jobs (`manage.py db_worker`): thumbnails, waveforms, and every email the site sends. Sending only queues an email (`mnvibe/core/mail.py`); the worker hands it to the mail server, and one turned away for now (unreachable, a 4xx answer, Gmail's daily limit) is tried again after 5, 30, 120, 360 and 1,440 minutes before the error goes to GlitchTip |
| `scheduler` | Hourly jobs (`manage.py run_scheduler`): the next dates of repeating shows, deleting abandoned uploads, the daily review-queue summary email (sent once, after 8am), My Feed emails, backups, the daily storage snapshot and clearing old records. Each run is recorded for the back office's Scheduled job runs |
| `caddy` | Serves static and uploaded files, proxies to `web`, and handles HTTPS when the VM faces the internet directly |
| `cloudflared` | *Optional* (`COMPOSE_PROFILES=tunnel`): Cloudflare Tunnel connector |
| `mailpit` | *Optional* (`COMPOSE_PROFILES=mailpit`): catches all outgoing email in a web inbox on port 8025 |
| `validator` | *Dev only* (`compose.dev.yml`): the W3C's HTML checker. `test_html_valid.py` sends it every kind of page and fails on any HTML error; without it running those tests fail, and outside dev (no `VALIDATOR_URL`) they're skipped |

Everything that must survive is the database and Caddy certificates in
`./data/`, uploaded media (`MEDIA_DIR`), database dumps (`BACKUP_DIR`) and
`.env`. The last three default to `./data/` too, but can point at a NAS.
Containers themselves are disposable.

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
immediately. To load the legacy content (in Git Bash; members are
anonymized afterwards, as on staging):

```sh
./scripts/import-legacy.sh .ignored/<dump>.sql.gz
```

### Real images in dev (optional)

A fresh dev setup has no image files, so pictures don't show. If the
images are on a NAS, `compose.nas.yml` mounts a NAS folder as dev's media
folder. Dev and staging can share staging's folder: uploads and thumbnails
from either land in the same place. In `.env`:

```
COMPOSE_FILE=docker-compose.yml;compose.dev.yml;compose.nas.yml
NAS_MEDIA=//<nas-ip>/<share>/<path>/staging/media
NAS_USER=<nas-user>
NAS_PASSWORD=<nas-password>
```

Then `docker compose up -d`. Docker mounts the share itself; nothing needs
mapping in Windows. Notes:

- The password can't contain a comma (it's passed in a comma-separated option string).
- Docker remembers a volume's settings. After changing any `NAS_` value: `docker compose down`, `docker volume rm mnvibethewebsite_nas_media`, then `up -d` again.
- Never point it at production's media folder. Dev and staging media never go to production.
- Don't run any "delete unused files" cleanup against a shared folder: each environment would see the other's files as unused.
- Site design assets (CSS, logos) live in the code (`mnvibe/core/static/`), never in the media folder.
- Remove `;compose.nas.yml` to go back to the local `./data/media`.

Useful commands:

| Command | Does |
|---|---|
| `docker compose ps` | What's running |
| `docker compose logs -f web` | Follow the app's log |
| `docker compose exec web python manage.py shell` | Django shell |
| `docker compose exec web pytest` | Run the tests |
| `docker compose down` | Stop everything (data in `./data` is kept) |

## Creating a server VM (staging or production)

VMs are built from Debian's official **cloud image** rather than the
installer ISO. It's a ready-made disk, and Proxmox's built-in **cloud-init**
support sets the hostname, login user, SSH key and IP address of each
clone, so there is no installer to click through.

Suggested sizes. The app is small, and these leave room to grow:

| VM | vCPU | RAM | Disk | Storage |
|---|---|---|---|---|
| Staging | 2 | 2 GB | 32 GB | Local SSD/NVMe (`local-lvm`) |
| Production | 2 | 4 GB | 32 GB | Local SSD/NVMe (`local-lvm`) |

The VM disk holds the OS, the code and the database, and should be on local
storage: running a database off a network share makes every write wait on
the network. Uploaded files and database dumps can live on a NAS instead
(see [step 3](#3-files-on-a-nas-optional)), which keeps the VM small and
disposable.

A template made on `local-lvm` belongs to the node it was made on. To create
VMs on another node in a cluster, make a template there too (or migrate a
stopped VM afterwards, which takes about a minute).

### 1. A reusable Proxmox template (once)

On the Proxmox host, as root. Put your PC's SSH **public** key in
`/root/deploy.pub` first, and pick a free VM ID for the template (9000 here):

```sh
wget -P /root https://cloud.debian.org/images/cloud/trixie/latest/debian-13-genericcloud-amd64.qcow2

qm create 9000 --name debian13-docker --ostype l26 \
  --cores 2 --memory 2048 --cpu x86-64-v2-AES \
  --net0 virtio,bridge=vmbr0,firewall=1 \
  --scsihw virtio-scsi-single --agent enabled=1 \
  --serial0 socket --vga serial0
qm set 9000 --scsi0 local-lvm:0,import-from=/root/debian-13-genericcloud-amd64.qcow2,iothread=1,discard=on,ssd=1
qm set 9000 --boot order=scsi0 --ide2 local-lvm:cloudinit
qm set 9000 --ciuser deploy --sshkeys /root/deploy.pub --ipconfig0 ip=dhcp
qm resize 9000 scsi0 32G
qm template 9000
```

- `--cpu x86-64-v2-AES` is a generic CPU model that any modern x86 host supports, so VMs can be live-migrated between cluster nodes with different CPUs. `--cpu host` is slightly faster but ties a running VM to identical hardware.
- `--vga serial0`: Debian's cloud image prints its console to a serial port. In Proxmox, use **Console → xterm.js**.
- `deploy` is the login user. It can `sudo` and logs in with your SSH key only (no password).

### 2. A VM from the template

Still on the Proxmox host. Pick an ID and a fixed IP on your LAN that is
outside your router's DHCP range:

```sh
qm clone 9000 110 --name mnvibe-staging --full
qm set 110 --memory 2048 --onboot 1 \
  --ipconfig0 ip=<static-ip>/24,gw=<router-ip> --nameserver <router-ip>
qm start 110
```

For production, use another ID and IP, `--name mnvibe-prod` and `--memory 4096`.

Then from your PC:

```sh
ssh deploy@<static-ip>
curl -fsSL https://raw.githubusercontent.com/deckblad/mnVibeTheWebsite-production/main/scripts/bootstrap-vm.sh -o bootstrap-vm.sh
sudo bash bootstrap-vm.sh       # Docker, git, guest agent, NAS mount tools, auto security updates
exit                            # log back in so the docker group applies
```

### 3. Files on a NAS (optional)

Uploaded images, audio and video, plus the database dumps, can be
stored on a NAS share instead of the VM's disk. The NAS's own RAID and
off-site backup then protects them, and the VM holds nothing you can't
rebuild from git and the latest dump.

Give each environment **its own folder** on the share, so staging can never
touch production's files. For example, a share `mnvibe-site` with folders
`prod/` and `staging/`, each with `media/`, `deployBackups/` (dumps made
before each deploy) and `rollingBackups/` (the nightly backups) inside.

On the VM:

```sh
sudo mkdir -p /mnt/nas
sudo tee /etc/nas-credentials >/dev/null <<'EOF'
username=<nas-user>
password=<nas-password>
EOF
sudo chmod 600 /etc/nas-credentials
```

Add one line to `/etc/fstab` (`sudo nano /etc/fstab`). Use `prod` or
`staging` to match the VM:

```
//<nas-ip>/mnvibe-site/prod  /mnt/nas  cifs  credentials=/etc/nas-credentials,uid=1000,gid=1000,file_mode=0664,dir_mode=0775,vers=3.0,_netdev,nofail  0  0
```

`uid=1000` makes every file appear to belong to the app's user (uid 1000 in
the container, and the `deploy` login user on the VM).

Docker must not start before the share is mounted. Otherwise uploads land
on the VM's disk under the empty mount point and seem to vanish once the
share comes back:

```sh
sudo mkdir -p /etc/systemd/system/docker.service.d
printf '[Unit]\nRequiresMountsFor=/mnt/nas\n' | sudo tee /etc/systemd/system/docker.service.d/nas.conf
sudo systemctl daemon-reload
sudo mount -a && mkdir -p /mnt/nas/media /mnt/nas/deployBackups /mnt/nas/rollingBackups && ls -la /mnt/nas
```

If the NAS is down when the VM boots, Docker waits, so the site stays down
rather than running without its files.

Then, in step 4, set these in `.env`:

```
MEDIA_DIR=/mnt/nas/media
BACKUP_DIR=/mnt/nas/deployBackups
ROLLING_BACKUP_DIR=/mnt/nas/rollingBackups
```

Caddy serves media straight from the share. Over a gigabit LAN that's fine
for images, audio and video, which are read far more often than written.

### 4. Install the site

Servers deploy from the **production** repository (see [Two repositories](#two-repositories)),
reading it with a deploy key of their own: an SSH key made on the VM that can read that one
repository and nothing else, and can't push.

On the VM:

```sh
ssh-keygen -t ed25519 -N '' -C 'mnvibe <environment> VM deploy key' -f ~/.ssh/mnvibe_deploy
ssh-keyscan -t ed25519 github.com >> ~/.ssh/known_hosts
ssh-keygen -lf ~/.ssh/known_hosts   # github.com must show SHA256:+DiY3wvvV6TuJJhbpZisF/zLDA0zPMSvHdkr4UvCOqU
cat ~/.ssh/mnvibe_deploy.pub
```

Add that public key to the production repository, read-only (on your PC:
`gh repo deploy-key add <file> --repo deckblad/mnVibeTheWebsite-production --title "<environment> VM (read-only)"`,
or the repository's Settings → Deploy keys, leaving "Allow write access" off). Then on the VM:

```sh
sudo mkdir -p /srv/mnvibe && sudo chown "$USER" /srv/mnvibe
GIT_SSH_COMMAND='ssh -i ~/.ssh/mnvibe_deploy -o IdentitiesOnly=yes' \
  git clone git@github.com:deckblad/mnVibeTheWebsite-production.git /srv/mnvibe
cd /srv/mnvibe
git config core.sshCommand 'ssh -i ~/.ssh/mnvibe_deploy -o IdentitiesOnly=yes'   # deploy.sh's fetches use the key too
cp .env.example .env
nano .env                       # STAGING or PRODUCTION values, new secrets
./scripts/deploy.sh          # staging: the staging branch; production: the newest version tag
./scripts/deploy.sh --version   # which version is running here (changes nothing)
```

Then create the first admin account:

```sh
docker compose exec web python manage.py createsuperuser
```

### 5. Load the old Drupal content

Copy the dump and the private exclusions file from your PC to the VM, then
import. Re-running is safe: items are matched on their Drupal IDs.

```bash
# On your PC (Git Bash on Windows, or any bash). Uses PuTTY's plink and
# pscp with your Pageant key if plink is installed, otherwise ssh and scp
# (MNV_SSH picks, as for scripts/mnv). Copies the newest .ignored/*.sql.gz
# by default; pass --dump <file> for another. Goes to staging (10.0.0.150)
# unless you name another server.
scripts/copy-import-files.sh              # staging
scripts/copy-import-files.sh 10.0.0.160   # production
```

If it says it can't write to `~/import`, the folder is owned by root. On the
VM: `sudo chown deploy:deploy ~/import`.

```sh
# On the VM
cd /srv/mnvibe
./scripts/import-legacy.sh --dry-run   # optional: run it, then roll back
./scripts/import-legacy.sh             # newest dump in ~/import
rm -r ~/import                            # delete the private copies
```

Everywhere except production, the script anonymizes members afterwards
(emails replaced, passwords disabled;
staff keep their email and password; names are kept). Staging is public,
so it must not hold members' real logins.

### 6. Audio files and waveforms

Uploaded audio plays in a waveform player. Nothing needs installing on the
VM: the waveform program comes inside the Docker image. See
[audio.md](audio.md) for how it works and what to check.

### 7. Venue maps (Google Maps)

Venue pages, and the venue form, show a Google map of the venue. Google
places the pin itself from the venue's name and address; nothing is stored.
It needs a Google "Maps Embed API" key. One key can serve every copy of the
site (dev, staging, production). Without a key, venue pages show only the
"Map on Google Maps" link.

Getting the key (once):

1. Go to <https://console.cloud.google.com/>, and create a project (e.g.
   "mnVibe website"). Google asks for a billing account on the project; the
   Maps Embed API itself is free, with no usage limit.
2. **APIs & Services → Library**: find **Maps Embed API** and click **Enable**.
3. **APIs & Services → Credentials → Create credentials → API key**.
4. Click the new key to restrict it. Anyone can read the key in a page's
   source, so restrict it to this site:
   - **Application restrictions**: *Websites*, and add
     `https://mnvibe.com/*`, `https://www.mnvibe.com/*`,
     `https://staging.mnvibe.com/*` and `http://localhost:8000/*`.
   - **API restrictions**: *Restrict key*, and tick only **Maps Embed API**.
   - Save. Changes can take a few minutes to start working.

Then, on your PC and on each VM, put the key in `.env`:

```sh
GOOGLE_MAPS_EMBED_KEY=AIza...
```

and restart the site: `docker compose up -d` on your PC, or
`./scripts/deploy.sh` on a VM. The key is a secret setting like the others: it lives only in `.env`,
which is never committed.

### 8. Sign-up check

The check is switched on by a pair of keys in `.env`. Without them, the
sign-up form has no check. Like every key, they live only in `.env`. After
adding keys, restart: `docker compose up -d` on your PC, or
`./scripts/deploy.sh` on a VM.

**Cloudflare Turnstile** (the "are you a person?" check on sign-up):

1. In the Cloudflare dashboard, open **Turnstile** and choose **Add widget**.
2. Name it "mnVibe". Under hostnames, add `mnvibe.com` (it covers
   www.mnvibe.com and staging.mnvibe.com). Widget mode: **Managed**.
3. Create it, and copy the **Site Key** and **Secret Key** into `.env` on
   staging and production:

   ```sh
   TURNSTILE_SITE_KEY=0x4AAA...
   TURNSTILE_SECRET_KEY=0x4AAA...
   ```

On your PC, use Cloudflare's test keys instead. They always pass, and
show "For testing only" in the box:
`TURNSTILE_SITE_KEY=1x00000000000000000000AA` and
`TURNSTILE_SECRET_KEY=1x0000000000000000000000000000000AA`.

### 9. The back office

The back office is at `/admin/` on the site's own address (e.g.
`https://staging.mnvibe.com/admin/`), so passkeys work there. Its sign-in
is the site's own, with the attempt limits and the required two-factor step.

To keep strangers from even reaching it, put Cloudflare in front of the
path: **Zero Trust → Access → Applications → Self-hosted**, the domain with
path `admin*`, and a policy allowing your email address (Cloudflare emails
a one-time code). Or a **WAF custom rule** blocking `/admin` except from
your home's internet address.

## Staging through Cloudflare Tunnel

Cloudflare Tunnel needs **no open ports on your router**. The `cloudflared`
container makes an outbound connection to Cloudflare, and visitors to
`staging.mnvibe.com` reach the VM through it. Cloudflare provides HTTPS.

1. In the Cloudflare dashboard: **Zero Trust → Networks → Tunnels → Create a tunnel** (type *Cloudflared*). Copy the token.
2. Tell the tunnel which website it carries and where to deliver it. Cloudflare calls this a **public hostname** (newer dashboards: **published application route**):

   | Field | Value |
   |---|---|
   | Subdomain | `staging` |
   | Domain | `mnvibe.com` |
   | Path | *(empty)* |
   | Service type | `HTTP` (if the form has this field) |
   | URL | `http://caddy:80` (older forms: `caddy:80`) |

   Requests for `staging.mnvibe.com` travel down the tunnel to the `cloudflared` container, which hands them to Caddy on port 80. `caddy` is Caddy's name *inside the Docker stack*, not a LAN address. Don't use `localhost`: inside the `cloudflared` container, `localhost` is that container itself. It's plain `HTTP` because this last hop never leaves the VM. Visitors still get HTTPS, which Cloudflare provides.

   Cloudflare creates the DNS record itself: a **proxied** (orange-cloud) CNAME pointing at the tunnel. It must stay proxied, because the tunnel address only works through Cloudflare. Don't create or change it by hand.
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
5. **Recommended:** put staging behind **Cloudflare Access** (Zero Trust → Access → Applications) so only you and invited testers can open it. It's free for small teams and needs no code. To reach it without signing in from a fixed address (your own public IP), add a **Bypass** policy for that IP to the application.

Staging also sends `X-Robots-Tag: noindex` so search engines ignore it.

Production can use a tunnel the same way (`SITE_ADDRESS=:80`,
`COMPOSE_PROFILES=tunnel`), or face the internet directly on ports 80/443
with Caddy's automatic HTTPS.

Either way Caddy passes the visitor's real address to Django in
`X-Client-IP` (from Cloudflare's `CF-Connecting-IP` when the request comes
through the tunnel), and allauth's sign-in limits count by it. See
[security.md](security.md) for the other headers.

## Branches and releases

### Two repositories

| Remote (on your PC) | Repository | What's there |
|---|---|---|
| `origin` | [deckblad/mnVibeTheWebsite-production](https://github.com/deckblad/mnVibeTheWebsite-production), the **production** repo: public, a GitHub fork of the community repo, and only you can push to it | Everything below: feature branches, `staging`, `main`, the version tags. Staging and production deploy from it, each reading it with its own read-only deploy key |
| `public` | [mnVibe/mnVibeTheWebsite](https://github.com/mnVibe/mnVibeTheWebsite), the **community** repo, in the mnVibe organization | The community project. It can change freely: nothing there reaches the servers until you bring it in |

- **From the public repo:** `scripts/mnv upstream` merges the public `main`'s new commits into a new feature branch (from `main`), which then goes through `deploy` and `release` like any other.
- **To the public repo:** pull requests on GitHub. `scripts/mnv pr` pushes the feature branch you're on to the production repo and opens a pull request from it into the community repo's `main`. Releases never push to `public` by themselves.

A clone set up this way: `git remote rename origin public`, then
`git remote add origin https://github.com/deckblad/mnVibeTheWebsite-production`
and `git fetch origin`; point local branches at it with `git branch -u origin/<branch>`.

| Branch | What it is | Deployed to |
|---|---|---|
| `main` | **Production.** Only released features reach it; new work starts from it | Production, as version tags (`v0.2.0`) |
| `feature/<name>` | One feature in progress, branched from `main` | Dev (your PC) |
| `staging` | Features being tried out (user testing and deploy testing). **Never merged into `main`** | Staging |

```
            ┌──merge──► staging ──deploy──► staging VM (try it out)
feature/x ──┤
            └──merge──► main ──tag v0.2.0──► production VM
```

Several features can be on staging at once, and one can be released while
others are still being tested, or abandoned. Releasing merges the feature
branch itself into `main`, never `staging`.

**Start a feature** (on your PC):

```sh
git switch main && git pull
git switch -c feature/member-signup
# work, commit, push as usual: git push -u origin feature/member-signup
```

**Try it on staging:**

```sh
git switch staging && git pull
git merge --no-ff feature/member-signup && git push
```

Then on the staging VM: `cd /srv/mnvibe && ./scripts/deploy.sh`.

**Abandon it:** take its merge back out of `staging`. The feature branch is
kept in case it's picked up again.

```sh
git switch staging && git pull
git revert -m 1 <the merge commit> && git push
```

**Release it:**

```sh
git switch main && git pull
git merge --no-ff feature/member-signup
git tag -a v0.2.0 -m "Member sign-up"
git push && git push origin v0.2.0
```

Then on the production VM: `cd /srv/mnvibe && ./scripts/deploy.sh`, which
deploys the newest tag.

**Version numbers.** `v0.MINOR.PATCH` until launch, which is `v1.0.0`. A
release with new features raises the middle number (`v0.2.0` → `v0.3.0`);
a release of fixes only raises the last (`v0.3.0` → `v0.3.1`).

**Refreshing staging.** Reverted and abandoned features pile up on
`staging`. Every so often, rebuild it from `main` plus the features still
being tested. This rewrites the branch, so it's done on request only:

```sh
git switch staging
git reset --hard origin/main
git merge --no-ff feature/still-testing-1 feature/still-testing-2   # one at a time if they conflict
git push --force-with-lease
```

(This is the code. Staging's *data* is refreshed separately, with
`refresh-from-prod.sh`; see below.)

**Deploying.** `deploy.sh` reads `DJANGO_ENV` from `.env`: staging deploys
the `staging` branch, production the newest version tag. It backs up the
database, checks out the code, builds the image, runs migrations, adds any
packaged Network links and Stuff articles the database doesn't have
(`load_network_links` and `load_articles`, see [data-model.md](data-model.md)), makes Help and Submission Guidelines
match the text saved from dev (`site_pages`), collects static files and restarts the
containers. Once the new version is checked out, the rest of the deploy runs from
*its* `deploy.sh` (the checkout replaces the script, but bash would keep
reading the old copy), so a step added in a release runs on the deploy that
brings it. Expect a few seconds of downtime.

**Rolling back:** deploy the previous version (`./scripts/deploy.sh v0.1.0`).
If a migration must be undone, restore the backup `deploy.sh` made just
before (in `BACKUP_DIR`).

**Later:** pull requests into `main` (planned closer to launch), release
branches, and a GitHub Actions runner on Proxmox that deploys
automatically. `deploy.sh` stays the same.

### Deploy tools (`scripts/mnv`)

The everyday steps above, as one script you run on your PC from Git Bash
(or any bash), from anywhere in the repository. Each command prints the
commands it runs; add `-n` to see them without changing anything.

| Command | What it does |
|---|---|
| `scripts/mnv check` | Tests (`pytest`) and lint (`ruff`) in the dev web container. |
| `scripts/mnv stage` | From a feature branch: `check`, push the branch, merge it (`--no-ff`) into `staging`, push, and come back. Prints staging's version. |
| `scripts/mnv deploy` | `stage`, then runs `deploy.sh` on the staging VM, checks it deployed the version just pushed, and lists the containers. |
| `scripts/mnv release major` / `minor` / `patch` / `vX.Y.Z` | From a feature branch: `check`, then merges it into `main`, tags the next version (`major` for v1.0.0 and later breaks, `minor` for new features, `patch` for fixes, or the version given, which must come after the latest; `-m "notes"` adds notes to the tag: `v0.18.0: notes`), pushes both, and lists what production needs (new migrations; changes to `.env.example`, `Caddyfile` or `docker-compose.yml`). Asks first. |
| `scripts/mnv reset staging` | Makes an environment's branch the same as `main` again (`reset --hard origin/main`, `push --force-with-lease`): anything only there is dropped. Asks first. `staging` is the only environment for now; one added later (say, integration) goes in the script's `ENVIRONMENTS` list. Production can't be reset. |
| `scripts/mnv ship major` / `minor` / `patch` / `vX.Y.Z` | Works out the new version first, then `stage`, deploys staging labeled with that version (`DEPLOY_VERSION`, which `deploy.sh` uses instead of `git describe`), `release`s it with that tag and `reset`s staging (git only: staging already runs the code). One deploy; the usual end of a feature (`-m "notes"` too). The tests run once, at the start. |
| `scripts/mnv status` | The branch you're on, `main` and `staging` versions, the newest tag (what production deploys), how many of the public repo's commits `main` doesn't have yet, the version the staging VM is running, and feature branches (marking those already on `main`). |
| `scripts/mnv upstream [name]` | Brings the public repo's new commits in: lists them, then merges `public/main` into a new branch, `feature/upstream-<date>` (or `feature/<name>`), made from `main`. Says so and does nothing when there's nothing new. Check, `deploy` and `release` it as usual. |
| `scripts/mnv pr` | From a feature branch: pushes it to the public repo and opens a pull request into its `main` with GitHub's `gh` tool (title and text from the commits; edit them on GitHub). |

Options: `-y` skips the questions, `-n` (`--dry-run`) changes nothing,
`--no-tests` skips `check` (when you've just run it), `-m "notes"` for
`release` and `ship`.

The server scripts (`backup.sh`, `deploy.sh`, `import-legacy.sh`,
`refresh-from-prod.sh`) share their helpers, such as reading a value from
`.env` without running it, in `scripts/lib.sh`, which is sourced, not run.

Starting a feature branch and committing are plain git (see above). The
script never deletes branches: `status` marks the feature branches already
on `main`, which you can delete with `git branch -d` and
`git push origin --delete`.

`stage`, `deploy`, `release` and `ship` run the tests first and stop if any
fail, before anything is merged. They refuse to start with uncommitted
changes, and only run from a `feature/...` branch. A failed merge is undone
and nothing is pushed. After switching branches the script restarts the
dev web container, so dev serves the branch you're on.

**Production is never touched.** After a release, run `deploy.sh` on the
production VM yourself.

The staging VM is reached as `deploy@10.0.0.150`, through PuTTY's `plink` and
Pageant if `plink` is installed, otherwise `ssh`. Change these with
`MNV_STAGING_SSH`, `MNV_STAGING_DIR` (default `/srv/mnvibe`) and `MNV_SSH`
(`plink` or `ssh`). `MNV_PUBLIC` names the public repo's remote (default `public`).

**Mock data for testing moderation.** A deploy doesn't load it. To add it
on staging (or dev), run `python manage.py mock_data` in the web container:
four mock members (`mock-ana` … `mock-dee`) and ten pending submissions with
pictures and audio copied from existing items. `--reset` removes and remakes
it; `--remove` deletes it and its copied files. It refuses to run on
production.

```bash
plink -batch deploy@10.0.0.150 "cd /srv/mnvibe && docker compose exec -T web python manage.py mock_data --reset"
```

## Backups

The site is backed up as files, not as VM images. Four things make up
everything:

| What | Where it lives | Protected by |
|---|---|---|
| Code | GitHub | git. Every release is a tag |
| Database | VM disk; dumped to `BACKUP_DIR` before every deploy (`scripts/backup.sh`, keeps 14), and nightly to `ROLLING_BACKUP_DIR` and Backblaze B2 ([below](#nightly-database-backups-nas-and-backblaze-b2)) | The dumps' location (NAS → its own off-site copy); B2 |
| Uploaded media | `MEDIA_DIR`; production's copied nightly to Backblaze B2 ([below](#media-in-backblaze-b2)) | Its location (NAS → its own off-site copy); B2 |
| `.env` (secrets, settings) | VM; copied to `BACKUP_DIR/env.backup` by every backup | Same as the dumps |

With `MEDIA_DIR`, `BACKUP_DIR` and `ROLLING_BACKUP_DIR` on a NAS, everything except the code is
on the NAS, and the VM itself needs no backup. If they stay in `./data/`,
copy `./data/` off the VM yourself (e.g. with `restic` or `rsync`).

`env.backup` contains passwords and keys. Make sure wherever it ends up,
including any off-site copy, is private or encrypted.

### Nightly database backups (NAS and Backblaze B2)

The scheduler dumps the database every day after 4 am Central and saves it
as `mnvibe-<date>.sql.gz` in each place that's set up: `ROLLING_BACKUP_DIR`
on the NAS, and a B2 bucket (as `<DJANGO_ENV>/database/mnvibe-<date>.sql.gz`,
encrypted by B2, SSE-B2). After saving, it deletes the copies no longer
kept there:

- the last 7 days
- the first backup of each of the last 4 weeks (Sundays)
- the first of each of the last 3 months (the 1st)
- the first of every year (January 1st), never deleted

If one place fails, the other still gets the backup, and the whole backup
is tried again the next hour. Site settings shows the last result; Admins
can choose to be emailed about failures (Account → Notifications →
**Backup failed**), once a day at most.

**The NAS folder:** `ROLLING_BACKUP_DIR=/mnt/nas/rollingBackups` in `.env`
([step 3](#3-files-on-a-nas-optional)); the web and scheduler containers
mount it at `/data/rolling-backups`. Site settings → Backups shows it.

**Backblaze B2**, once per server:

1. In Backblaze, create a **private** bucket (e.g. `mnvibe-backups`). Leave
   its lifecycle at "Keep all versions"; the site deletes old files itself.
2. Create an **application key** that can reach only that bucket, with
   read and write access. Note the key ID and the key (shown once).
3. In the back office, **Site settings → Backups**: the B2 bucket name,
   key ID and application key, then **Save and back up now**. The message
   shows what was saved where, or why it failed.

Staging and production can share a bucket. A refresh of staging from
production clears the B2 keys (`anonymize_users`), and the key is encrypted
with a key made from `SECRET_KEY`, so a copy of the database can't reach
the bucket. Changing `SECRET_KEY` means entering the application key again.

To restore one, take it from `rollingBackups/` or download it from the
Backblaze website, and load it like `latest.sql.gz` below. Two-factor
secrets in it only work with the same `SECRET_KEY`, so keep `.env` safe too.

### Media in Backblaze B2

On production only, when B2 is set up, the worker also copies the media files to
`<DJANGO_ENV>/media/<path>` in the bucket, every day after 4 am (and after
**Save and back up now**). One copy of each file, kept for ever:

- new files are uploaded
- a changed file (other size or modification time) replaces its copy
- a file deleted from the site stays in B2
- `pending/` (abandoned uploads) is skipped

The first copy uploads everything (about 4 GB) and can take hours; later
ones only send what's new. It runs on the worker, one at a time, and the
worker's other jobs (picture copies, waveforms, emails) wait behind it, so
the first one is best started in the evening: **Save and back up now**, or
`docker compose exec web python manage.py back_up --media` to run it in the
foreground. **Media result** in Site settings shows how it went. Staging and dev
never copy media: staging's is a copy of production's, and dev's media
folder is a mount of staging's.

To restore, download the folder with the `b2` command line tool
(`b2 sync b2://<bucket>/<env>/media/ /mnt/nas/media/`).

**Rebuilding from nothing:** create a VM ([above](#creating-a-server-vm-staging-or-production)),
mount the NAS, clone the repo, copy `env.backup` to `.env`, run
`./scripts/deploy.sh <tag>`, then load the latest dump:

```sh
gunzip -c /mnt/nas/deployBackups/latest.sql.gz | docker compose exec -T db \
  sh -c 'psql -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
docker compose restart web worker
```

## Problems list (back office)

Back office > Core > Problems lists what goes wrong for visitors besides errors (`mnvibe/core/problems.py`):
missing pages (with the page that linked to them; bots' probes left out), form errors (form, field and message,
never what was typed), failed sign-ins (no usernames), pages slower than Site settings > Problems > "Slow page",
and member reports from before the footer's "Report a problem" opened a Site problem case instead (they go after
90 days). Repeats add to one row's
count and reopen it if it was marked resolved; rows not seen for 90 days are deleted by the scheduler
(`clear_problems`). The back office itself isn't recorded. Server logs (`docker compose logs web`) show warnings
and worse, plus mnVibe's own info lines.

## Site health (back office)

Back office > Core > **Site health** (Admins only, `mnvibe/core/health.py`) shows one light per thing that can
quietly stop: OK, Warning, Problem or Off (not set up here).

- **Database backup** and **Media backup**: the last results from Site settings (media on production only).
- **Scheduler**: its heartbeat (written each hourly loop) and failed job runs in the last 24 hours.
- **Worker**: its heartbeat (a job the scheduler queues each hour) or last finished job, jobs waiting over 15
  minutes, failed in the last 24 hours, or running over 6 hours (probably stuck).
- **Email**: sent, failed and waiting to try again in the last 24 hours.
- **Disk space**: free space on the server disk, the media folder and the NAS backups folder; under 15% free is a
  warning, under 5% a problem.
- **Media growth**: the media folder's size from the latest storage snapshot and how much it grew; on production,
  growth over Site settings > Site health > "Media growth warning" (1 GB a day to start) is a warning.
- **Problems**: open rows in the Problems list.

It links to the pages behind the lights, all read-only, also listed under Core:

- **Background jobs**: every worker job (django_tasks_db's results): pictures, waveforms, emails, backups, with
  status, run time, what it was about (the file, or an email's recipients) and any error. Finished ones are
  deleted after 30 days (`clear_old_records`, hourly). **Ignore** (the list's action menu) takes jobs off Site
  health's counts, such as one left marked running by a worker restart, and leaves their records as they are;
  **Stop ignoring** puts them back. The list's Ignored column, and a job's page, show which. A job marked running
  for over 24 hours is left alone too, but the Admins who ticked **Stuck job** under Account > Notifications are
  emailed about it, once (`clear_old_records`).
- **Scheduled job runs**: each hourly job's run, whether it worked, how long it took and what it printed; 30 days.
- **Emails**: every email the site sent, with its kind (Account, Notification or My Feed), subject, recipients,
  result, tries and any error, and a table of the last 14 days' counts by kind; 90 days. The sending code marks
  the kind with an `X-Mnvibe-Kind` header that's taken off before sending; anything unmarked (allauth's sign-in
  and password emails) is an account email.
- **Storage**: one snapshot a day, kept for ever, taken by the worker (`check_storage` queues it hourly until
  the day has one; `manage.py check_storage --now` measures straight away): the media folder's size and file
  count, size by top folder, its 25 biggest files, the database's size, and the whole B2 bucket's (every
  environment and old version, which is what's billed) with a monthly cost at Site settings' price per TB. The
  list also shows the disks' free space now.

When production's media folder grows more than the warning in a day (or the warning times the days since the last
snapshot), Admins who ticked **Media growth** under Account > Notifications are emailed once, with the biggest
files. The page also links to GlitchTip and Umami (`GLITCHTIP_URL` and `UMAMI_URL` in `.env`, which default to
their addresses on the local network).

## Error tracking (GlitchTip)

Errors from staging and production go to **GlitchTip**, a self-hosted error tracker, on its own VM at
**http://10.0.0.170:8000** (VM 130, reached on the local network only). It groups errors by cause, counts them and
how many people hit them, shows the page, browser and stack trace, and can email when something new appears.

- The server's errors go straight to it (`sentry-sdk`, set up in `settings.py`).
- Visitors' browsers send theirs to the site's `/errors/`, which passes them on (`mnvibe/core/errors.py`), so
  GlitchTip never has to be on the internet and never sees visitors' addresses. It only passes on reports for
  mnVibe's own project.
- No personal data goes with them: no IP addresses, cookies, request bodies, local variables or user details. Each
  error carries the member's highest role (Visitor, User ... Admin), the environment and the release version.
- Dev has no `SENTRY_DSN`, so nothing is sent from it.

**The VM** is made like the others (`qm clone 9000 130 --name glitchtip --full`, 2 GB, 2 cores, its address set
with `--ipconfig0`), set up with `scripts/bootstrap-vm.sh`, and runs `ops/glitchtip/compose.yml` from
`/srv/glitchtip`: one GlitchTip container (web and worker together) and Postgres, about 300 MB of memory.

```sh
# On the GlitchTip VM, once (files from ops/glitchtip/)
cd /srv/glitchtip
cp .env.example .env && chmod 600 .env
# fill in SECRET_KEY and POSTGRES_PASSWORD (openssl rand -hex 32), and EMAIL_URL for alert emails
docker compose up -d
```

Then in GlitchTip (http://10.0.0.170:8000): sign up (only the first account can; others are invited), make an
organization and a **Django** project called mnVibe, and copy its **DSN** into the site's `.env` as `SENTRY_DSN`
on staging and production, then `docker compose up -d` there. Alert emails need `EMAIL_URL` in GlitchTip's `.env`
(the same Gmail line as the site's); until then they're only written to its log. Errors are kept 90 days.

Like the site's VMs, GlitchTip is refreshed by building a new VM rather than updating in place.

## Visitor stats (Umami and Google Analytics)

Production pages carry two trackers, both set in the back office under **Site settings > Analytics**: Google
Analytics (the tracking ID) and **Umami** (the website ID), our own cookie-free visitor stats. Either one left
blank is switched off. Dev and staging never load them.

Umami runs beside GlitchTip on VM 130, from `/srv/umami` (`ops/umami/compose.yml`: Umami and its own Postgres),
with its dashboard at **http://10.0.0.170:3000** on the local network only. Visitors' browsers reach it through the
site's `/stats/`, where Caddy passes on only the tracker script and its hits (`/stats/script.js`,
`/stats/api/send`) to `UMAMI_UPSTREAM`. Umami gets each visitor's address from Caddy but keeps only the country and
region.

```sh
# On the GlitchTip VM, once (files from ops/umami/)
cd /srv/umami
cp .env.example .env && chmod 600 .env
# fill in APP_SECRET and POSTGRES_PASSWORD (openssl rand -hex 32)
docker compose up -d
```

Then in Umami (http://10.0.0.170:3000): sign in as `admin` / `umami` and change the password straight away, add a
website for mnvibe.com, and copy its **Website ID** into Site settings > Analytics. On production, set
`UMAMI_UPSTREAM=10.0.0.170:3000` in `.env` and `docker compose up -d`.

## Refreshing staging and dev with production data

Data only flows downhill: production is copied to staging and dev, never
the reverse. On request:

```sh
./scripts/refresh-from-prod.sh            # database only
./scripts/refresh-from-prod.sh --media    # database + media
```

- **Database:** loads production's newest nightly dump (`latest.sql.gz` in `PROD_BACKUP_DIR`), applies newer migrations, then runs `anonymize_users`: every member's email becomes a placeholder (so test environments never email real people) and their password is disabled. Staff accounts keep their email and password. Names, display names included, are kept, so content reads the same as on production. Staging is public, so it must not hold members' real logins.
- **Media (`--media`, staging only):** makes the media folder an exact copy of production's. Anything added in dev or staging is **deleted**. Dev and staging share one media folder, so this refreshes dev's media too.
- Missing thumbnails are queued afterwards.
- The script refuses to run unless `.env` says `DJANGO_ENV=staging` or `dev`.

**One-time setup on the staging VM:** mount production's NAS folder
**read-only** (staging can read it, never change it), then point `.env`
at it:

```sh
sudo mkdir -p /mnt/prod
echo '//<nas-ip>/<share>/<path>/prod  /mnt/prod  cifs  ro,credentials=/etc/nas-credentials,uid=1000,gid=1000,vers=3.0,_netdev,nofail  0  0' | sudo tee -a /etc/fstab
sudo mount -a && ls /mnt/prod
```

```
PROD_BACKUP_DIR=/mnt/prod/deployBackups
PROD_MEDIA_DIR=/mnt/prod/media
```

**Dev (Windows):** the script runs in Git Bash, reading the dump through
Windows' own access to the share. In `.env`:

```
PROD_BACKUP_DIR=//<nas-ip>/<share>/<path>/prod/deployBackups
```

Production only has dumps once it's live. Before that, refresh
with a fresh Drupal import instead (see [migration.md](migration.md)).
