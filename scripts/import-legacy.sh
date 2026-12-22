#!/usr/bin/env bash
# Import (or re-import) the old Drupal site's content from a mysqldump.
#
#   ./scripts/import-legacy.sh                      # newest dump in ~/import
#   ./scripts/import-legacy.sh path/to/dump.sql.gz  # a specific dump
#   ./scripts/import-legacy.sh --dry-run            # run it, then roll back
#   ./scripts/import-legacy.sh --fresh              # wipe the database first (asks for the environment's name)
#
# --fresh: backs the database up (scripts/backup.sh), stops the site, empties the database, runs the migrations,
# imports, then starts the site again. Everything made on the new site is gone afterwards, except what the code
# brings back (Help, Submission Guidelines, packaged Network links and Stuff articles, Site settings defaults).
# --confirm ENV answers the question for it, e.g. --fresh --confirm staging.
#
# Needs the private exclusions file beside the dump, named
# migration-exclusions.toml (or pass --exclusions FILE). Copy both from your
# PC first, in bash:
#
#   scripts/copy-import-files.sh   # to staging; add the IP for another VM
#
# Safe to re-run: items are matched on their Drupal IDs. Everywhere except
# production, members are anonymized afterwards (emails replaced, passwords
# disabled; staff unchanged). Delete the private copies when done.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/lib.sh

DUMP=""
EXCLUSIONS=""
DRY_RUN=""
FRESH=false
CONFIRM=""
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY_RUN="--dry-run" ;;
    --fresh) FRESH=true ;;
    --confirm) CONFIRM="${2:?--confirm needs the environment name}"; shift ;;
    --exclusions) EXCLUSIONS="${2:?--exclusions needs a file}"; shift ;;
    -*) echo "Unknown option: $1" >&2; exit 2 ;;
    *) DUMP="$1" ;;
  esac
  shift
done

if [ -z "$DUMP" ]; then
  DUMP="$(ls -t "$HOME"/import/*.sql.gz "$HOME"/import/*.mysql.gz 2>/dev/null | head -n1 || true)"
fi
if [ -z "$DUMP" ] || [ ! -f "$DUMP" ]; then
  echo "No dump found${DUMP:+ at $DUMP}. Copy one to ~/import/ or pass its path." >&2
  exit 1
fi
EXCLUSIONS="${EXCLUSIONS:-$(dirname "$DUMP")/migration-exclusions.toml}"
if [ ! -f "$EXCLUSIONS" ]; then
  echo "No exclusions file at $EXCLUSIONS. It must never be skipped." >&2
  exit 1
fi

DJANGO_ENV="$(env_value DJANGO_ENV)"
DUMP="$(cd "$(dirname "$DUMP")" && pwd)/$(basename "$DUMP")"
EXCLUSIONS="$(cd "$(dirname "$EXCLUSIONS")" && pwd)/$(basename "$EXCLUSIONS")"
if command -v cygpath >/dev/null; then
  # Git Bash on Windows: give Docker Windows paths, and stop Git Bash from
  # rewriting the in-container /import/... paths.
  DUMP="$(cygpath -m "$DUMP")"
  EXCLUSIONS="$(cygpath -m "$EXCLUSIONS")"
  export MSYS_NO_PATHCONV=1
fi

if $FRESH; then
  [ -z "$DRY_RUN" ] || { echo "--fresh and --dry-run don't go together." >&2; exit 2; }
  [ -n "$DJANGO_ENV" ] || { echo "DJANGO_ENV isn't set in .env." >&2; exit 1; }
  if [ -z "$CONFIRM" ]; then
    read -r -p "This deletes everything in ${DJANGO_ENV}'s database. Type ${DJANGO_ENV} to go on: " CONFIRM
  fi
  [ "$CONFIRM" = "$DJANGO_ENV" ] || { echo "Not wiped: that isn't ${DJANGO_ENV}." >&2; exit 1; }
  echo "==> Backing the database up"
  bash scripts/backup.sh
  echo "==> Stopping the site"
  docker compose stop web worker scheduler
  echo "==> Emptying the database"
  docker compose exec -T db sh -c 'dropdb -U "$POSTGRES_USER" --if-exists "$POSTGRES_DB" && createdb -U "$POSTGRES_USER" "$POSTGRES_DB"'
  echo "==> Running migrations"
  docker compose run --rm web python manage.py migrate --noinput
fi

echo "==> Importing into ${DJANGO_ENV:-unknown} ${DRY_RUN:+(dry run)}"
echo "    dump:       $DUMP"
echo "    exclusions: $EXCLUSIONS"

# Each file is mounted read-only into a throwaway container. Both exist
# (checked above), so Docker never creates root-owned folders in their place.
docker compose run --rm \
  -v "$DUMP:/import/dump.sql.gz:ro" \
  -v "$EXCLUSIONS:/import/exclusions.toml:ro" \
  web python manage.py import_drupal /import/dump.sql.gz \
  --exclusions /import/exclusions.toml $DRY_RUN

[ -n "$DRY_RUN" ] && exit 0

if [ "$DJANGO_ENV" != "production" ]; then
  echo "==> Anonymizing member accounts"
  docker compose run --rm web python manage.py anonymize_users --yes
fi

echo "==> Adding any packaged Network links"
docker compose run --rm web python manage.py load_network_links

echo "==> Adding any packaged Stuff articles"
docker compose run --rm web python manage.py load_articles

# "run", not "exec": the site may be stopped (a wiped database being refilled); the worker picks the jobs up once it runs.
echo "==> Queueing any missing thumbnails"
docker compose run --rm web python manage.py make_thumbnails
echo "==> Queueing any missing audio waveforms"
docker compose run --rm web python manage.py make_waveforms

echo "Done. Delete the private copies when finished: rm -r $(dirname "$DUMP")"

if $FRESH; then
  echo "==> Starting the site"
  docker compose up -d
fi
