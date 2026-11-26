# install_to_anki.ps1
# Copies/updates the anki_ai_supporter add-on into %APPDATA%\Anki2\addons21\anki_ai_supporter
# Preserves user_files/config.json if it already exists in the installed add-on directory.

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$SourceDir = Join-Path $RepoRoot "anki_ai_supporter"
$AnkiAddonsDir = Join-Path $env:APPDATA "Anki2\addons21"
$TargetDir = Join-Path $AnkiAddonsDir "anki_ai_supporter"

Write-Host "=== Anki AI Supporter Installer ===" -ForegroundColor Cyan
Write-Host "Source : $SourceDir"
Write-Host "Target : $TargetDir"

if (-not (Test-Path $SourceDir)) {
    throw "Source add-on directory not found: $SourceDir"
}

if (-not (Test-Path $AnkiAddonsDir)) {
    New-Item -ItemType Directory -Path $AnkiAddonsDir -Force | Out-Null
}

# Backup existing user_files if present
$BackupUserFiles = $null
$ExistingUserFiles = Join-Path $TargetDir "user_files"
if (Test-Path $ExistingUserFiles) {
    $BackupUserFiles = Join-Path $env:TEMP ("anki_ai_supporter_user_files_" + [guid]::NewGuid().ToString("N"))
    Copy-Item -Path $ExistingUserFiles -Destination $BackupUserFiles -Recurse -Force
}

if (Test-Path $TargetDir) {
    # Remove old code files except user_files
    Get-ChildItem -Path $TargetDir -Force | Where-Object { $_.Name -ne "user_files" -and $_.Name -ne "meta.json" } | Remove-Item -Recurse -Force
} else {
    New-Item -ItemType Directory -Path $TargetDir -Force | Out-Null
}

# Copy all add-on files
Get-ChildItem -Path $SourceDir -Force | Where-Object { $_.Name -ne "__pycache__" } | ForEach-Object {
    Copy-Item -Path $_.FullName -Destination $TargetDir -Recurse -Force
}

# Ensure user_files directory exists and restore backup if needed
$NewUserFiles = Join-Path $TargetDir "user_files"
if (-not (Test-Path $NewUserFiles)) {
    New-Item -ItemType Directory -Path $NewUserFiles -Force | Out-Null
}
if ($BackupUserFiles -and (Test-Path $BackupUserFiles)) {
    Copy-Item -Path (Join-Path $BackupUserFiles "*") -Destination $NewUserFiles -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item -Path $BackupUserFiles -Recurse -Force -ErrorAction SilentlyContinue
}

Write-Host "[OK] Installed anki_ai_supporter to $TargetDir" -ForegroundColor Green
Write-Host "Restart Anki (or reload add-on) to see 'Tools -> ✨ Anki AI Supporter' and '⚡ AI Fill' in the Editor." -ForegroundColor Yellow
