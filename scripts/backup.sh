#!/usr/bin/env bash
# Dump the database to data/backups/mnvibe-YYYYmmdd-HHMMSS.sql.gz and keep
# the newest $KEEP dumps. Run nightly from cron, and automatically before
# every deploy:
#
#   15 3 * * *  cd /srv/mnvibe && bash scripts/backup.sh >> data/backups/backup.log 2>&1
#
# Off-site copies (restic/borg) and Proxmox snapshots are covered in
# docs/deployment.md.
set -euo pipefail
cd "$(dirname "$0")/.."

KEEP="${KEEP:-14}"
mkdir -p data/backups
STAMP="$(date +%Y%m%d-%H%M%S)"
OUT="data/backups/mnvibe-$STAMP.sql.gz"

# Credentials come from the db container's own environment (set from .env).
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner' \
  | gzip > "$OUT.partial"
mv "$OUT.partial" "$OUT"
ln -sf "$(basename "$OUT")" data/backups/latest.sql.gz
echo "Backup written: $OUT ($(du -h "$OUT" | cut -f1))"

# Keep only the newest $KEEP dumps.
ls -1t data/backups/mnvibe-*.sql.gz | tail -n +"$((KEEP + 1))" | xargs -r rm --
