#!/usr/bin/env bash
# Deploy a version of mnVibe on this VM (staging or production).
#
#   bash scripts/deploy.sh            # latest main (staging)
#   bash scripts/deploy.sh v0.3.0     # a release tag (production)
#
# Steps: back up the database, check out the version, build the image,
# run migrations, collect static files, restart the containers.
# Downtime is a few seconds while containers restart.
set -euo pipefail
cd "$(dirname "$0")/.."

REF="${1:-origin/main}"

if [ ! -f .env ]; then
  echo "No .env here. Copy .env.example to .env and fill it in first." >&2
  exit 1
fi

echo "==> Backing up the database"
if docker compose ps -q --status running db | grep -q .; then
  bash scripts/backup.sh
else
  echo "    (database not running yet, skipping backup)"
fi

echo "==> Checking out $REF"
git fetch --tags --prune origin
git checkout --detach "$REF"
IMAGE_TAG="$(git describe --tags --always)"
export IMAGE_TAG
echo "    version $IMAGE_TAG"

echo "==> Preparing data folders"
mkdir -p data/media data/backups
# The app runs as uid 1000 inside the container and must be able to write uploads.
chown -R 1000:1000 data/media 2>/dev/null || sudo chown -R 1000:1000 data/media

echo "==> Building image mnvibe:$IMAGE_TAG"
docker compose build web

echo "==> Starting the database"
docker compose up -d --wait db

echo "==> Running migrations"
docker compose run --rm web python manage.py migrate --noinput

echo "==> Collecting static files"
docker compose run --rm web python manage.py collectstatic --noinput

echo "==> Restarting services"
docker compose up -d --remove-orphans

echo "==> Cleaning up old images"
docker image prune -f >/dev/null

echo "Deployed $IMAGE_TAG."
