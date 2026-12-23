#!/usr/bin/env bash
# Deploy a version of mnVibe on this VM (staging or production).
#
#   ./scripts/deploy.sh            # staging: the staging branch;
#                                     # production: the newest release tag
#   ./scripts/deploy.sh v0.3.0     # a particular version (e.g. to roll back)
#   ./scripts/deploy.sh --version  # show the version running here; changes nothing
#
# Which one this VM is comes from DJANGO_ENV in .env. See "Branches and
# releases" in docs/deployment.md.
#
# Steps: back up the database, check out the version, build the image,
# run migrations, collect static files, restart the containers.
# Downtime is a few seconds while containers restart.
#
# The checkout replaces this file, but bash keeps reading the copy it
# started with. So once the new version is checked out, the rest of the
# deploy is handed to its own deploy.sh (DEPLOY_CHECKED_OUT tells that copy
# the backup, fetch and checkout are done): a new step runs on the deploy
# that brings it.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/lib.sh

if [ "${1:-}" = "--version" ]; then
  CONTAINER="$(docker compose ps -q web 2>/dev/null || true)"
  if [ -n "$CONTAINER" ]; then
    RUNNING="$(docker inspect --format '{{.Config.Image}}' "$CONTAINER")"
    echo "$(env_value DJANGO_ENV production) is running ${RUNNING#*:}"
  else
    echo "The web container isn't running. Checked-out code: $(git describe --tags --always)"
  fi
  exit 0
fi

if [ ! -f .env ]; then
  echo "No .env here. Copy .env.example to .env and fill it in first." >&2
  exit 1
fi

if ! docker info >/dev/null 2>&1; then
  echo "Can't talk to Docker. If you just ran bootstrap-vm.sh, log out and back in" >&2
  echo "so your docker group membership applies (check with: groups)." >&2
  exit 1
fi

DJANGO_ENV="$(env_value DJANGO_ENV production)"
if [ -z "${DEPLOY_CHECKED_OUT:-}" ]; then
  echo "==> Backing up the database"
  if docker compose ps -q --status running db | grep -q .; then
    bash scripts/backup.sh
  else
    echo "    (database not running yet, skipping backup)"
  fi

  echo "==> Fetching the code"
  git fetch --tags --prune --force origin
  if [ -n "${1:-}" ]; then
    REF="$1"
  elif [ "$DJANGO_ENV" = "production" ]; then
    REF="$(git tag --list 'v*' --sort=-v:refname | head -n1)"
    if [ -z "$REF" ]; then
      echo "No release tags yet (v0.1.0...). Tag a release first; see docs/deployment.md." >&2
      exit 1
    fi
  else
    REF="origin/staging"
  fi
  echo "==> Checking out $REF ($DJANGO_ENV)"
  git checkout --detach "$REF"
  # Carry on with the deploy.sh just checked out (see the top of this file).
  DEPLOY_CHECKED_OUT="$REF" exec bash scripts/deploy.sh
fi
REF="$DEPLOY_CHECKED_OUT"
# The version it's labeled with: git's, or DEPLOY_VERSION when given (scripts/mnv ship passes the release it's about
# to tag, so staging shows it without deploying again once the tag exists).
if [ -n "${DEPLOY_VERSION:-}" ]; then
  if ! [[ "$DEPLOY_VERSION" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    echo "DEPLOY_VERSION must look like v1.2.3 (got \"$DEPLOY_VERSION\")." >&2
    exit 1
  fi
  IMAGE_TAG="$DEPLOY_VERSION"
else
  IMAGE_TAG="$(git describe --tags --always)"
fi
export IMAGE_TAG
if git show-ref --verify --quiet "refs/tags/$REF"; then
  WHAT="version tag $REF"
elif git show-ref --verify --quiet "refs/remotes/$REF"; then
  WHAT="branch ${REF#origin/}"
else
  WHAT="$REF"
fi
echo
echo "    Environment: $DJANGO_ENV (DJANGO_ENV in .env)"
echo "    Deploying:   $WHAT"
echo "    Version:     $IMAGE_TAG"
echo "    Commit:      $(git log -1 --format='%h %s (%ad)' --date=short)"
echo

echo "==> Preparing data folders"
MEDIA_DIR="$(env_value MEDIA_DIR ./data/media)"
mkdir -p data "$MEDIA_DIR"
# The app runs as uid 1000 inside the container and must be able to write
# uploads. (A NAS mount sets its owner with mount options, so this is skipped.)
if [ "$(stat -c %u "$MEDIA_DIR")" != "1000" ]; then
  chown -R 1000:1000 "$MEDIA_DIR" 2>/dev/null || sudo chown -R 1000:1000 "$MEDIA_DIR"
fi

echo "==> Building image mnvibe:$IMAGE_TAG"
docker compose build web
# Also tag it "latest", so hand-typed docker compose commands (which don't
# know IMAGE_TAG) use the deployed image instead of building a new one.
docker tag "mnvibe:$IMAGE_TAG" mnvibe:latest

echo "==> Starting the database"
docker compose up -d --wait db

echo "==> Running migrations"
docker compose run --rm web python manage.py migrate --noinput

echo "==> Adding any packaged Network links"
docker compose run --rm web python manage.py load_network_links

echo "==> Adding any packaged Stuff articles"
docker compose run --rm web python manage.py load_articles

echo "==> Updating Help and Submission Guidelines from the code"
docker compose run --rm web python manage.py site_pages

echo "==> Collecting static files"
docker compose run --rm web python manage.py collectstatic --noinput

echo "==> Restarting services"
docker compose up -d --remove-orphans
# Caddy reads the Caddyfile only at start, and a checkout replaces the file,
# which a running container doesn't see: restart it so a changed one applies.
docker compose restart caddy

# Quick when there's nothing to do: files that already have them are skipped.
echo "==> Queueing any missing audio waveforms"
docker compose exec -T web python manage.py make_waveforms

echo "==> Cleaning up old images and build cache"
# Images no container uses (each deploy tags a new mnvibe:<version>; a rollback
# rebuilds its own), and build cache unused for a week. Volumes are untouched.
docker image prune -af >/dev/null
docker builder prune -f --filter until=168h >/dev/null

echo "Deployed $WHAT ($IMAGE_TAG) to $DJANGO_ENV."
