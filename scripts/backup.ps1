# PSMS backup for Windows (PowerShell). Run from the repository root with the stack running:
#   powershell -ExecutionPolicy Bypass -File scripts\backup.ps1 [-OutDir D:\psms-backups] [-KeyFile C:\secure\psms-backup.key]
# Schedule daily with Task Scheduler (see docs/BACKUP_RESTORE.md).
# Encryption (NFR-BKP-003): with -KeyFile, BACKUP_KEY_FILE or BACKUP_ENCRYPTION_KEY set, both files are written
# AES-256-GCM encrypted (.enc). Create a key once with: docker compose exec backend python -m app.backup_crypto new-key
param([string]$OutDir = ".\backups", [string]$KeyFile = "")
$ErrorActionPreference = "Stop"
$ts = Get-Date -Format "yyyyMMdd-HHmmss"
New-Item -ItemType Directory -Force $OutDir | Out-Null
$envVars = @{}
if (Test-Path .env) { Get-Content .env | Where-Object { $_ -match '^\s*([^#=]+)=(.*)$' } | ForEach-Object { $envVars[$Matches[1].Trim()] = $Matches[2].Trim() } }
$db = if ($envVars.POSTGRES_DB) { $envVars.POSTGRES_DB } else { "psms" }
$user = if ($envVars.POSTGRES_USER) { $envVars.POSTGRES_USER } else { "psms" }
if (-not $KeyFile -and $env:BACKUP_KEY_FILE) { $KeyFile = $env:BACKUP_KEY_FILE }
$key = if ($KeyFile) { (Get-Content $KeyFile -Raw).Trim() } elseif ($env:BACKUP_ENCRYPTION_KEY) { $env:BACKUP_ENCRYPTION_KEY } else { "" }
$suffix = if ($key) { ".enc" } else { "" }
if ($key) { $env:BACKUP_ENCRYPTION_KEY = $key } else { Write-Warning "No backup key: this backup is NOT encrypted." }

# Write the dumps inside the containers and copy them out, so binary data is never passed through the PowerShell
# pipeline. Encryption runs inside the backend container (the key is passed by name, never on a command line).
docker compose exec -T db pg_dump -U $user -d $db -Fc --no-owner -f "/tmp/psms-db-$ts.dump"
docker compose cp "db:/tmp/psms-db-$ts.dump" (Join-Path $env:TEMP "psms-db-$ts.dump")
docker compose exec -T db rm "/tmp/psms-db-$ts.dump"
docker compose cp (Join-Path $env:TEMP "psms-db-$ts.dump") "backend:/tmp/psms-db-$ts.dump"
Remove-Item (Join-Path $env:TEMP "psms-db-$ts.dump")
docker compose exec -T backend tar -C /var/lib/psms -czf "/tmp/psms-files-$ts.tar.gz" files
foreach ($f in @("psms-db-$ts.dump", "psms-files-$ts.tar.gz")) {
  if ($key) {
    docker compose exec -T -e BACKUP_ENCRYPTION_KEY backend sh -c "python -m app.backup_crypto encrypt < /tmp/$f > /tmp/$f.enc && rm /tmp/$f"
  }
  docker compose cp "backend:/tmp/$f$suffix" (Join-Path $OutDir "$f$suffix")
  docker compose exec -T backend rm "/tmp/$f$suffix"
}
Get-FileHash (Join-Path $OutDir "psms-db-$ts.dump$suffix"), (Join-Path $OutDir "psms-files-$ts.tar.gz$suffix") -Algorithm SHA256 |
  ForEach-Object { "$($_.Hash.ToLower())  $([IO.Path]::GetFileName($_.Path))" } | Set-Content (Join-Path $OutDir "psms-$ts.sha256")
Write-Host "Backup written to $OutDir (psms-db-$ts.dump$suffix, psms-files-$ts.tar.gz$suffix). Copy it off this machine."
