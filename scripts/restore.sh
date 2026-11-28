#!/bin/sh
# PSMS restore: replaces the database and private files with a backup set.
# Usage: scripts/restore.sh backups/psms-db-YYYYmmdd-HHMMSS.dump backups/psms-files-YYYYmmdd-HHMMSS.tar.gz
# DESTRUCTIVE: the current database is dropped. Stop counter work first.
set -eu
DUMP="$1"; FILES="${2:-}"
. ./.env 2>/dev/null || true
DB="${POSTGRES_DB:-psms}"; USER="${POSTGRES_USER:-psms}"
printf "This will REPLACE database '%s' with %s. Type RESTORE to continue: " "$DB" "$DUMP"; read -r ans
[ "$ans" = "RESTORE" ] || { echo "Aborted"; exit 1; }
docker compose stop frontend worker backend
docker compose exec -T db dropdb -U "$USER" --if-exists "$DB"
docker compose exec -T db createdb -U "$USER" "$DB"
docker compose exec -T db pg_restore -U "$USER" -d "$DB" --no-owner --exit-on-error < "$DUMP"
if [ -n "$FILES" ]; then
  docker compose run --rm --no-deps -T --entrypoint sh backend -c "rm -rf /var/lib/psms/files/* && tar -C /var/lib/psms -xzf -" < "$FILES"
fi
docker compose up -d
echo "Restore complete. Verify with: docker compose exec backend python -m app.integrity"
