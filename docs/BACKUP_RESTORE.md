# Backup and restore

Two things must be backed up together: the **PostgreSQL database** and the **private file volume** (customer documents,
item photos, generated PDFs). Keep a separate secure copy of `.env` (especially `ID_ENCRYPTION_KEY`).

## Back up
Windows (PowerShell, from the repository root, stack running):
```powershell
powershell -ExecutionPolicy Bypass -File scripts\backup.ps1 -OutDir D:\psms-backups
```
Linux / Git Bash:
```sh
scripts/backup.sh /srv/psms-backups
```
Each run writes `psms-db-<ts>.dump` (pg_dump custom format), `psms-files-<ts>.tar.gz` and a SHA-256 checksum file.

### Encryption (NFR-BKP-003)
Create a key once and keep it **away from the backups** (password manager, or a file readable only by the backup user):
```powershell
docker compose exec backend python -m app.backup_crypto new-key
```
Then run the backup with `-KeyFile C:\secure\psms-backup.key` (PowerShell) or `BACKUP_KEY_FILE=/secure/psms-backup.key`
(shell). Both files are written as `.enc` (AES-256-GCM, 1 MiB authenticated chunks — tampering or truncation is
detected). Without a key the script warns that the backup is not encrypted. `restore.sh` decrypts `.enc` files with
the same key.

### Schedule (Windows Task Scheduler)
Create a task running daily after close of business: Program `powershell.exe`, arguments
`-ExecutionPolicy Bypass -File C:\path\PSMS-BMS\scripts\backup.ps1 -OutDir D:\psms-backups`, start in the repository folder.
Linux: cron `30 21 * * * cd /srv/PSMS-BMS && scripts/backup.sh /srv/psms-backups`.

Retention proposal (NFR-BKP-007): daily 30 days, monthly 12 months. Copy each (encrypted) set **off-site** to storage
not reachable with the production credentials.

## Restore (destructive)
```sh
scripts/restore.sh backups/psms-db-<ts>.dump.enc backups/psms-files-<ts>.tar.gz.enc   # BACKUP_KEY_FILE set
docker compose exec backend python -m app.integrity
```
On Windows run it from Git Bash, or run the same `pg_restore` commands shown in the script.

## Verified drill (28 Nov 2026, this repository)
`scripts/backup.ps1` produced a 269 KB dump and a 155 KB file archive. The dump was restored into a separate scratch
database `psms_restore_drill` (`pg_restore --exit-on-error` succeeded) and `python -m app.integrity` against it reported
5 contracts, 3 payments, 159 audit entries and **no differences**; the archive listed 31 file entries. The destructive
`restore.sh` path (dropping the live database and replacing the file volume) has **not** been executed.

## Not covered
Continuous WAL archiving / point-in-time recovery (NFR-BKP-001, RPO 15 min) is not configured; with daily dumps the
recovery point is up to 24 hours. RTO has not been measured.
