#!/bin/sh
# PSMS backup (Linux/macOS or Git Bash): PostgreSQL custom-format dump + private file volume, timestamped.
# Usage: scripts/backup.sh [output_dir]        (run from the repository root, stack running)
set -eu
OUT="${1:-./backups}"
TS="$(date +%Y%m%d-%H%M%S)"
mkdir -p "$OUT"
. ./.env 2>/dev/null || true
DB="${POSTGRES_DB:-psms}"; USER="${POSTGRES_USER:-psms}"
docker compose exec -T db pg_dump -U "$USER" -d "$DB" -Fc --no-owner > "$OUT/psms-db-$TS.dump"
docker compose exec -T backend tar -C /var/lib/psms -czf - files > "$OUT/psms-files-$TS.tar.gz"
( cd "$OUT" && sha256sum "psms-db-$TS.dump" "psms-files-$TS.tar.gz" > "psms-$TS.sha256" )
echo "Backup written: $OUT/psms-db-$TS.dump, $OUT/psms-files-$TS.tar.gz (checksums in psms-$TS.sha256)"
echo "Copy these files off this machine (encrypted) — see docs/BACKUP_RESTORE.md."
