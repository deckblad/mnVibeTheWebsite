#!/usr/bin/env bash
# Copy the Drupal dump and the private exclusions file to a server VM, ready for scripts/import-legacy.sh.
# Run from your own PC (Git Bash on Windows, or any bash), from anywhere in the repository:
#
#   scripts/copy-import-files.sh                                    # to staging (10.0.0.150)
#   scripts/copy-import-files.sh 10.0.0.160                         # to production
#   scripts/copy-import-files.sh --dump .ignored/other-dump.sql.gz  # another dump
#
# Copies the newest .ignored/*.sql.gz or *.mysql.gz (mysqldump's, or Drupal's Backup and Migrate module's) and .ignored/migration-exclusions.toml to ~/import/ on the VM,
# creating that folder if needed.
#
# Options:
#   --dump FILE         the dump to copy (default: the newest .ignored/*.sql.gz)
#   --exclusions FILE   the exclusions file (default: .ignored/migration-exclusions.toml)
#   --user NAME         the VM account (default: deploy)
#
# Connects like scripts/mnv: PuTTY's plink and pscp with Pageant when plink is installed, otherwise ssh
# and scp. Set MNV_SSH=plink or MNV_SSH=ssh to choose.
set -euo pipefail
cd "$(dirname "$0")/.."

die() { echo "Error: $*" >&2; exit 1; }

SERVER="10.0.0.150"   # staging; production is 10.0.0.160
DUMP=""
EXCLUSIONS=".ignored/migration-exclusions.toml"
USER_NAME="deploy"
while [ $# -gt 0 ]; do
  case "$1" in
    --dump) DUMP="${2:?--dump needs a file}"; shift 2 ;;
    --exclusions) EXCLUSIONS="${2:?--exclusions needs a file}"; shift 2 ;;
    --user) USER_NAME="${2:?--user needs a name}"; shift 2 ;;
    -h|--help) sed -n '2,18p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    -*) die "Unknown option: $1" ;;
    *) SERVER="$1"; shift ;;
  esac
done

if [ -z "${MNV_SSH:-}" ]; then
  if command -v plink >/dev/null 2>&1; then MNV_SSH=plink; else MNV_SSH=ssh; fi
fi
case "$MNV_SSH" in
  plink) RUN=(plink -batch); COPY=(pscp -batch) ;;  # -batch: fail instead of prompting (no key in Pageant)
  ssh) RUN=(ssh -o BatchMode=yes); COPY=(scp -o BatchMode=yes) ;;
  *) die "MNV_SSH must be plink or ssh, not $MNV_SSH" ;;
esac
command -v "${COPY[0]}" >/dev/null 2>&1 || die "${COPY[0]} not found. Install it, or set MNV_SSH to the other choice."

if [ -z "$DUMP" ]; then
  DUMP="$(ls -t .ignored/*.sql.gz .ignored/*.mysql.gz 2>/dev/null | head -n1 || true)"
  [ -n "$DUMP" ] || die "No .sql.gz or .mysql.gz dump in .ignored/. Pass one with --dump."
fi
[ -f "$DUMP" ] || die "Dump not found: $DUMP"
[ -f "$EXCLUSIONS" ] || die "Exclusions file not found: $EXCLUSIONS"

TARGET="$USER_NAME@$SERVER"
echo "==> Copying to $TARGET:import/"
echo "    dump:       $DUMP"
echo "    exclusions: $EXCLUSIONS"

"${RUN[@]}" "$TARGET" "mkdir -p ~/import && test -w ~/import" \
  || die "Can't write to ~/import on $SERVER. If it exists but is owned by root, run there: sudo chown $USER_NAME:$USER_NAME ~/import"
"${COPY[@]}" "$DUMP" "$EXCLUSIONS" "$TARGET:/home/$USER_NAME/import/" || die "${COPY[0]} failed."

echo "Done. On the VM: cd /srv/mnvibe && ./scripts/import-legacy.sh"
