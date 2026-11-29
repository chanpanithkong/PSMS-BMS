#!/bin/sh
# PSMS restore: replaces the database and private files with a backup set.
# Usage: scripts/restore.sh backups/psms-db-YYYYmmdd-HHMMSS.dump[.enc] [backups/psms-files-YYYYmmdd-HHMMSS.tar.gz[.enc]]
# Encrypted (.enc) files need BACKUP_ENCRYPTION_KEY or BACKUP_KEY_FILE, as for backup.sh.
# DESTRUCTIVE: the current database is dropped. Stop counter work first.
set -eu
DUMP="$1"; FILES="${2:-}"
. ./.env 2>/dev/null || true
DB="${POSTGRES_DB:-psms}"; USER="${POSTGRES_USER:-psms}"
KEY="${BACKUP_ENCRYPTION_KEY:-}"
if [ -z "$KEY" ] && [ -n "${BACKUP_KEY_FILE:-}" ]; then KEY="$(cat "$BACKUP_KEY_FILE")"; fi
export BACKUP_ENCRYPTION_KEY="$KEY"
plain() {   # decrypt .enc files on the fly with the backend image (the stack is stopped during restore)
  case "$1" in
    *.enc) [ -n "$KEY" ] || { echo "Set BACKUP_ENCRYPTION_KEY to restore $1" >&2; exit 1; }
           docker compose run --rm --no-deps -T -e BACKUP_ENCRYPTION_KEY backend python -m app.backup_crypto decrypt < "$1" ;;
    *) cat "$1" ;;
  esac
}
printf "This will REPLACE database '%s' with %s. Type RESTORE to continue: " "$DB" "$DUMP"; read -r ans
[ "$ans" = "RESTORE" ] || { echo "Aborted"; exit 1; }
docker compose stop frontend worker backend
docker compose exec -T db dropdb -U "$USER" --if-exists "$DB"
docker compose exec -T db createdb -U "$USER" "$DB"
plain "$DUMP" | docker compose exec -T db pg_restore -U "$USER" -d "$DB" --no-owner --exit-on-error
if [ -n "$FILES" ]; then
  plain "$FILES" | docker compose run --rm --no-deps -T --entrypoint sh backend -c "rm -rf /var/lib/psms/files/* && tar -C /var/lib/psms -xzf -"
fi
docker compose up -d
echo "Restore complete. Verify with: docker compose exec backend python -m app.integrity"
