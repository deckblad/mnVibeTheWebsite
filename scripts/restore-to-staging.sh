#!/usr/bin/env bash
# Replace the STAGING database with a production backup, then anonymize it.
# Run on the staging VM:
#
#   scp prod:/srv/mnvibe/data/backups/latest.sql.gz /tmp/prod.sql.gz
#   bash scripts/restore-to-staging.sh /tmp/prod.sql.gz
#
# Refuses to run unless .env says DJANGO_ENV=staging (or dev). Data only ever
# flows prod -> staging, never back.
set -euo pipefail
cd "$(dirname "$0")/.."

DUMP="${1:?usage: restore-to-staging.sh <dump.sql.gz>}"
DJANGO_ENV="$(grep -E '^DJANGO_ENV=' .env | tail -n1 | cut -d= -f2- | tr -d '"'"'" || true)"

case "$DJANGO_ENV" in
  staging|dev) ;;
  *) echo "Refusing: DJANGO_ENV in .env is '${DJANGO_ENV:-unset}', not staging or dev." >&2; exit 1 ;;
esac

echo "==> Stopping the app"
docker compose stop web worker

echo "==> Loading $DUMP"
docker compose up -d --wait db
gunzip -c "$DUMP" | docker compose exec -T db sh -c 'psql -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'

echo "==> Applying any newer migrations"
docker compose run --rm web python manage.py migrate --noinput

echo "==> Anonymizing member accounts"
docker compose run --rm web python manage.py anonymize_users --yes

echo "==> Starting the app"
docker compose up -d

echo "Staging now has production data (members anonymized; staff logins unchanged)."
