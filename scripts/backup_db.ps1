$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$backupDir = Join-Path $repoRoot "backups"
if (-not (Test-Path -LiteralPath $backupDir)) {
    New-Item -ItemType Directory -Path $backupDir -Force | Out-Null
}

$timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$outFile = Join-Path $backupDir "aegis_db_$timestamp.sql"

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Write-Error "Backup failed: 'docker' command not found in PATH."
    exit 1
}

$stderrFile = [System.IO.Path]::GetTempFileName()
try {
    $proc = Start-Process -FilePath "docker" `
        -ArgumentList @("compose", "exec", "-T", "db", "pg_dump", "-U", "postgres", "aegis_db") `
        -WorkingDirectory $repoRoot `
        -RedirectStandardOutput $outFile `
        -RedirectStandardError $stderrFile `
        -NoNewWindow `
        -Wait `
        -PassThru

    if ($proc.ExitCode -ne 0) {
        $errText = if (Test-Path -LiteralPath $stderrFile) {
            (Get-Content -LiteralPath $stderrFile -Raw).Trim()
        } else {
            ""
        }
        if (Test-Path -LiteralPath $outFile) {
            Remove-Item -LiteralPath $outFile -Force
        }
        Write-Error "Backup failed (exit code $($proc.ExitCode)). $errText"
        exit $proc.ExitCode
    }

    if (-not (Test-Path -LiteralPath $outFile) -or (Get-Item -LiteralPath $outFile).Length -eq 0) {
        if (Test-Path -LiteralPath $outFile) {
            Remove-Item -LiteralPath $outFile -Force
        }
        Write-Error "Backup failed: pg_dump produced an empty file."
        exit 1
    }

    $sizeBytes = (Get-Item -LiteralPath $outFile).Length
    Write-Host "Backup saved: $outFile ($sizeBytes bytes)"
    exit 0
} finally {
    if (Test-Path -LiteralPath $stderrFile) {
        Remove-Item -LiteralPath $stderrFile -Force
    }
}
