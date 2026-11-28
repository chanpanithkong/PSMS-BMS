# PSMS backup for Windows (PowerShell). Run from the repository root with the stack running:
#   powershell -ExecutionPolicy Bypass -File scripts\backup.ps1 [-OutDir D:\psms-backups]
# Schedule daily with Task Scheduler (see docs/BACKUP_RESTORE.md).
param([string]$OutDir = ".\backups")
$ErrorActionPreference = "Stop"
$ts = Get-Date -Format "yyyyMMdd-HHmmss"
New-Item -ItemType Directory -Force $OutDir | Out-Null
$envVars = @{}
if (Test-Path .env) { Get-Content .env | Where-Object { $_ -match '^\s*([^#=]+)=(.*)$' } | ForEach-Object { $envVars[$Matches[1].Trim()] = $Matches[2].Trim() } }
$db = if ($envVars.POSTGRES_DB) { $envVars.POSTGRES_DB } else { "psms" }
$user = if ($envVars.POSTGRES_USER) { $envVars.POSTGRES_USER } else { "psms" }
# Write the dumps inside the containers and copy them out, so binary data is never passed through the PowerShell pipeline.
docker compose exec -T db pg_dump -U $user -d $db -Fc --no-owner -f "/tmp/psms-db-$ts.dump"
docker compose cp "db:/tmp/psms-db-$ts.dump" (Join-Path $OutDir "psms-db-$ts.dump")
docker compose exec -T db rm "/tmp/psms-db-$ts.dump"
docker compose exec -T backend tar -C /var/lib/psms -czf "/tmp/psms-files-$ts.tar.gz" files
docker compose cp "backend:/tmp/psms-files-$ts.tar.gz" (Join-Path $OutDir "psms-files-$ts.tar.gz")
docker compose exec -T backend rm "/tmp/psms-files-$ts.tar.gz"
Get-FileHash (Join-Path $OutDir "psms-db-$ts.dump"), (Join-Path $OutDir "psms-files-$ts.tar.gz") -Algorithm SHA256 |
  ForEach-Object { "$($_.Hash.ToLower())  $([IO.Path]::GetFileName($_.Path))" } | Set-Content (Join-Path $OutDir "psms-$ts.sha256")
Write-Host "Backup written to $OutDir (psms-db-$ts.dump, psms-files-$ts.tar.gz). Copy off this machine, encrypted."
