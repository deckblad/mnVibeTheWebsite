#!/usr/bin/env bash
# Refresh this STAGING or DEV copy with production's newest content.
#
#   bash scripts/refresh-from-prod.sh                 # database only
#   bash scripts/refresh-from-prod.sh --media         # database + media
#   bash scripts/refresh-from-prod.sh some-dump.sql.gz   # a specific dump
#
# Database: loads production's latest pre-deploy dump ($PROD_BACKUP_DIR/
# latest.sql.gz), applies newer migrations, then anonymizes members (emails
# replaced, passwords disabled; staff accounts unchanged).
#
# Media (--media): makes MEDIA_DIR an exact copy of $PROD_MEDIA_DIR. Files
# added in dev or staging are DELETED. Dev and staging share one media
# folder, so running this on staging refreshes dev's media too.
#
# Refuses to run unless .env says DJANGO_ENV=staging or dev. Data only ever
# flows production -> staging/dev, never back. See docs/deployment.md.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/lib.sh

MEDIA=false
DUMP=""
for arg in "$@"; do
  case "$arg" in
    --media) MEDIA=true ;;
    -*) echo "Unknown option: $arg" >&2; exit 2 ;;
    *) DUMP="$arg" ;;
  esac
done

DJANGO_ENV="$(env_value DJANGO_ENV)"
case "$DJANGO_ENV" in
  staging|dev) ;;
  *) echo "Refusing: DJANGO_ENV in .env is '${DJANGO_ENV:-unset}', not staging or dev." >&2; exit 1 ;;
esac

PROD_BACKUP_DIR="$(env_value PROD_BACKUP_DIR)"
DUMP="${DUMP:-${PROD_BACKUP_DIR:+$PROD_BACKUP_DIR/latest.sql.gz}}"
if [ -z "$DUMP" ] || [ ! -f "$DUMP" ]; then
  echo "No dump found${DUMP:+ at $DUMP}. Set PROD_BACKUP_DIR in .env, or pass a dump file." >&2
  exit 1
fi

if $MEDIA; then
  PROD_MEDIA_DIR="$(env_value PROD_MEDIA_DIR)"
  MEDIA_DIR="$(env_value MEDIA_DIR ./data/media)"
  if [ -z "$PROD_MEDIA_DIR" ] || [ ! -d "$PROD_MEDIA_DIR" ]; then
    echo "Set PROD_MEDIA_DIR in .env to production's media folder (read-only mount)." >&2
    exit 1
  fi
  if ! command -v rsync >/dev/null; then
    echo "--media needs rsync. Run it on the staging VM; dev shares staging's media folder." >&2
    exit 1
  fi
  if [ "$(cd "$PROD_MEDIA_DIR" && pwd -P)" = "$(cd "$MEDIA_DIR" && pwd -P)" ]; then
    echo "Refusing: MEDIA_DIR and PROD_MEDIA_DIR are the same folder." >&2
    exit 1
  fi
fi

echo "==> Refreshing $DJANGO_ENV from production"
echo "    database: $DUMP ($(du -h "$DUMP" | cut -f1))"
$MEDIA && echo "    media:    $PROD_MEDIA_DIR -> $MEDIA_DIR (extra files deleted)"

echo "==> Stopping the app"
docker compose stop web worker

echo "==> Loading the database"
docker compose up -d --wait db
gunzip -c "$DUMP" | docker compose exec -T db sh -c 'psql -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'

echo "==> Applying any newer migrations"
docker compose run --rm web python manage.py migrate --noinput

echo "==> Anonymizing member accounts"
docker compose run --rm web python manage.py anonymize_users --yes

if $MEDIA; then
  echo "==> Copying media"
  rsync -rt --delete --info=stats1 "$PROD_MEDIA_DIR/" "$MEDIA_DIR/"
fi

echo "==> Starting the app"
docker compose up -d

echo "==> Queueing any missing thumbnails"
docker compose exec -T web python manage.py make_thumbnails

echo "Done: $DJANGO_ENV now has production's content (members anonymized; staff logins unchanged)."
