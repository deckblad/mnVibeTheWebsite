#!/usr/bin/env bash
# Dump the database to $BACKUP_DIR/mnvibe-YYYYmmdd-HHMMSS.sql.gz, copy .env
# alongside it, and keep the newest $KEEP dumps. Run nightly from cron, and
# automatically before every deploy:
#
#   15 3 * * *  cd /srv/mnvibe && bash scripts/backup.sh >> /tmp/mnvibe-backup.log 2>&1
#
# BACKUP_DIR comes from .env (default ./data/deployBackups). Point it at a NAS
# mount so the dumps leave the VM. See docs/deployment.md.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/lib.sh

KEEP="${KEEP:-14}"
BACKUP_DIR="$(env_value BACKUP_DIR ./data/deployBackups)"
mkdir -p "$BACKUP_DIR"
STAMP="$(date +%Y%m%d-%H%M%S)"
OUT="$BACKUP_DIR/mnvibe-$STAMP.sql.gz"

# Credentials come from the db container's own environment (set from .env).
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner' \
  | gzip > "$OUT.partial"
mv "$OUT.partial" "$OUT"
# A copy rather than a symlink: network shares often don't support symlinks.
cp "$OUT" "$BACKUP_DIR/latest.sql.gz"
# .env holds the secrets needed to rebuild this VM. Keep it with the dumps.
cp .env "$BACKUP_DIR/env.backup"
chmod 600 "$BACKUP_DIR/env.backup" 2>/dev/null || true
echo "Backup written: $OUT ($(du -h "$OUT" | cut -f1))"

# Keep only the newest $KEEP dumps.
ls -1t "$BACKUP_DIR"/mnvibe-*.sql.gz | tail -n +"$((KEEP + 1))" | xargs -r rm --
