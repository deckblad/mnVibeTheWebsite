#!/usr/bin/env bash
# Import (or re-import) the old Drupal site's content from a mysqldump.
#
#   ./scripts/import-legacy.sh                      # newest dump in ~/import
#   ./scripts/import-legacy.sh path/to/dump.sql.gz  # a specific dump
#   ./scripts/import-legacy.sh --dry-run            # run it, then roll back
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
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY_RUN="--dry-run" ;;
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

echo "==> Queueing any missing thumbnails"
docker compose exec -T web python manage.py make_thumbnails
echo "==> Queueing any missing audio waveforms"
docker compose exec -T web python manage.py make_waveforms

echo "Done. Delete the private copies when finished: rm -r $(dirname "$DUMP")"
