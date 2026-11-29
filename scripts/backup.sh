#!/bin/sh
# PSMS backup (Linux/macOS or Git Bash): PostgreSQL custom-format dump + private file volume, timestamped.
# Usage: scripts/backup.sh [output_dir]        (run from the repository root, stack running)
# Encryption (NFR-BKP-003): set BACKUP_ENCRYPTION_KEY, or BACKUP_KEY_FILE pointing to a file holding it, and both
# files are written AES-256-GCM encrypted (.enc). Create a key once with:
#   docker compose exec backend python -m app.backup_crypto new-key
# Keep the key away from the backups (password manager / separate account): without it a backup cannot be restored.
set -eu
OUT="${1:-./backups}"
TS="$(date +%Y%m%d-%H%M%S)"
mkdir -p "$OUT"
. ./.env 2>/dev/null || true
DB="${POSTGRES_DB:-psms}"; USER="${POSTGRES_USER:-psms}"
KEY="${BACKUP_ENCRYPTION_KEY:-}"
if [ -z "$KEY" ] && [ -n "${BACKUP_KEY_FILE:-}" ]; then KEY="$(cat "$BACKUP_KEY_FILE")"; fi
if [ -n "$KEY" ]; then
  export BACKUP_ENCRYPTION_KEY="$KEY"           # passed by name, never on a command line
  enc() { docker compose exec -T -e BACKUP_ENCRYPTION_KEY backend python -m app.backup_crypto encrypt; }
  SUF=".enc"
else
  enc() { cat; }
  SUF=""
  echo "WARNING: BACKUP_ENCRYPTION_KEY is not set — this backup is NOT encrypted." >&2
fi
docker compose exec -T db pg_dump -U "$USER" -d "$DB" -Fc --no-owner | enc > "$OUT/psms-db-$TS.dump$SUF"
docker compose exec -T backend tar -C /var/lib/psms -czf - files | enc > "$OUT/psms-files-$TS.tar.gz$SUF"
( cd "$OUT" && sha256sum "psms-db-$TS.dump$SUF" "psms-files-$TS.tar.gz$SUF" > "psms-$TS.sha256" )
echo "Backup written: $OUT/psms-db-$TS.dump$SUF, $OUT/psms-files-$TS.tar.gz$SUF (checksums in psms-$TS.sha256)"
echo "Copy these files off this machine — see docs/BACKUP_RESTORE.md."
