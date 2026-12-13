<#
Copies data from this PC to the VPS's /srv/fh/data (the server's /data). Code never goes this way:
it ships in the image (GitHub Actions -> Deploy).

  .\push_data.ps1 models          after a retrain: Projections/models -> data/models
  .\push_data.ps1 simulation      Simulation/reports -> data/simulation (dispersion, goalie fit, correlations)
  .\push_data.ps1 season          Season/reports/boom_bust_* -> data/season (the draft board's boom/bust runs)
  .\push_data.ps1 settings        the Settings files this PC owns (strategy*, field, live, harness formats)
  .\push_data.ps1 projections -Files dispersion_2025-26.json,predictions_A_2025-26.parquet
                                  named files of Projections/reports (the server writes the rest nightly)
  .\push_data.ps1 seed            EVERYTHING the server keeps, for the trial and the cutover: the above
                                  plus ModelFeatures/data, Projections/reports, all of Settings (with
                                  secrets.json, whose key signs every user's cookie), Server/state,
                                  Server/reports, pipeline/data. Overwrites what the VPS has.

Settings left out of "settings" because the server writes them: secrets.json, returns-*.json (it
cleans them; edit them on the VPS once it is live), leagues/*.json, and every rosters/ or scoring/
file whose description starts "Detected from" (sync_league_settings.py keeps those current).

The VPS: -Vps fhockey@host, or $env:FH_VPS. Uses ssh/scp (Windows OpenSSH) and tar.exe; PowerShell
5.1 cannot pipe binary between programs, so the archive goes through a temp file.
#>
param(
    [Parameter(Mandatory = $true, Position = 0)]
    [ValidateSet("models", "simulation", "season", "settings", "projections", "seed")]
    [string]$What,
    [string[]]$Files = @(),
    [string]$Vps = $env:FH_VPS,
    [switch]$DryRun
)
$ErrorActionPreference = "Stop"
if (-not $Vps -and -not $DryRun) { throw "Give -Vps fhockey@host or set FH_VPS" }

$repo = (Resolve-Path (Join-Path $PSScriptRoot "..\..\..")).Path
$ai = Join-Path $repo "Fantasy Hockey AI"

function Get-OwnedSettings {
    $settings = Join-Path $ai "Settings"
    Get-ChildItem $settings -Recurse -File | Where-Object {
        $rel = $_.FullName.Substring($settings.Length + 1).Replace("\", "/")
        if ($rel -eq "secrets.json" -or $rel -like "returns-*.json" -or $rel -like "leagues/*") { return $false }
        if ($rel -like "rosters/*" -or $rel -like "scoring/*") {
            $description = (Get-Content $_.FullName -Raw | ConvertFrom-Json).description
            if ($description -and $description.StartsWith("Detected from")) { return $false }
        }
        return $true
    } | ForEach-Object { $_.FullName.Substring($settings.Length + 1).Replace("\", "/") }
}

# [source folder on this PC, folder under /srv/fh/data, files (relative; empty = the whole folder)]
$parts = @(switch ($What) {
    "models"      { , @("Projections\models", "models", @()) }
    "simulation"  { , @("Simulation\reports", "simulation", @()) }
    "season"      { , @("Season\reports", "season",
                        @(Get-ChildItem (Join-Path $ai "Season\reports") -Filter "boom_bust_*" | ForEach-Object Name)) }
    "settings"    { , @("Settings", "settings", @(Get-OwnedSettings)) }
    "projections" {
        if (-not $Files) { throw "projections needs -Files: the server writes most of Projections/reports itself" }
        , @("Projections\reports", "projections", $Files)
    }
    "seed" {
        @("Projections\models", "models", @()),
        @("Simulation\reports", "simulation", @()),
        @("Season\reports", "season", @(Get-ChildItem (Join-Path $ai "Season\reports") -Filter "boom_bust_*" | ForEach-Object Name)),
        @("Settings", "settings", @()),
        @("ModelFeatures\data", "modelfeatures", @()),
        @("Projections\reports", "projections", @()),
        @("Server\state", "state", @()),
        @("Server\reports", "reports", @()),
        @("..\pipeline\data", "pipeline-data", @())
    }
})

$temp = Join-Path $env:TEMP "fh-push"
New-Item -ItemType Directory -Force $temp | Out-Null
foreach ($part in $parts) {
    $source = Join-Path $ai $part[0]
    $dest = $part[1]
    $list = @($part[2])
    if (-not (Test-Path $source)) { Write-Warning "skipped $($part[0]): not on this PC"; continue }
    $archive = Join-Path $temp "$dest.tar.gz"
    $listFile = Join-Path $temp "$dest.txt"
    if ($list.Count -gt 0) {
        # tar's -T reads the names; written without a BOM (PowerShell 5.1's utf8 adds one)
        [IO.File]::WriteAllLines($listFile, [string[]]$list)
        $names = @("-T", $listFile)
    } else {
        $names = @(".")
    }
    $count = if ($list.Count -gt 0) { "$($list.Count) files" } else { "whole folder" }
    Write-Host "$($part[0]) -> /srv/fh/data/$dest ($count)"
    if ($DryRun) { if ($list.Count -gt 0) { $list | ForEach-Object { Write-Host "    $_" } }; continue }
    & tar.exe -czf $archive --exclude "__pycache__" -C $source @names
    if ($LASTEXITCODE -ne 0) { throw "tar failed for $($part[0])" }
    & scp -q $archive "${Vps}:/tmp/fh-push-$dest.tar.gz"
    if ($LASTEXITCODE -ne 0) { throw "scp failed for $($part[0])" }
    & ssh $Vps "mkdir -p /srv/fh/data/$dest && tar -xzf /tmp/fh-push-$dest.tar.gz -C /srv/fh/data/$dest && rm /tmp/fh-push-$dest.tar.gz"
    if ($LASTEXITCODE -ne 0) { throw "unpacking on the VPS failed for $($part[0])" }
    Remove-Item $archive
}
Write-Host "done. The server reads these on its next refresh; nothing to restart."
