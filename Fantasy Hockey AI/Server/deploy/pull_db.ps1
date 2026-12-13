<#
Brings this PC's SQL Server (NHLStats, which model training reads) up to the VPS's database: the
nightly copy-back, run from this side because the VPS cannot reach the PC. Opens an SSH tunnel
to the VPS's database (127.0.0.1:14330 there -> 127.0.0.1:14331 here) and runs Server/sync_back.py
through it, exactly as the container ran it before the move.

  .\pull_db.ps1               copy the new rows
  .\pull_db.ps1 -DryRun       what it would copy

Scheduled daily at 05:30 (after the VPS's 04:00 nightly; README.md has the Register command), with
"run as soon as possible after a missed start", so a PC that slept catches up when it wakes. SSH must
log in without a prompt (key in ssh-agent or an unencrypted deploy key). The VPS: -Vps fhockey@host
or $env:FH_VPS. Output appended to pipeline/logs/live/pull_db.log.
#>
param(
    [string]$Vps = $env:FH_VPS,
    [int]$LocalPort = 14331,
    [switch]$DryRun
)
$ErrorActionPreference = "Stop"
if (-not $Vps) { throw "Give -Vps fhockey@host or set FH_VPS" }

$server = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$repo = (Resolve-Path (Join-Path $server "..\..")).Path
$logDir = Join-Path $repo "pipeline\logs\live"
New-Item -ItemType Directory -Force $logDir | Out-Null
$log = Join-Path $logDir "pull_db.log"
Add-Content $log "`n===== $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') pull_db$(if ($DryRun) { ' (dry run)' }) ====="

$tunnel = Start-Process ssh -PassThru -WindowStyle Hidden -ArgumentList @(
    "-N", "-o", "ExitOnForwardFailure=yes", "-o", "BatchMode=yes", "-o", "ServerAliveInterval=30",
    "-L", "${LocalPort}:127.0.0.1:14330", $Vps)
try {
    $open = $false
    foreach ($i in 1..30) {
        if ($tunnel.HasExited) { throw "ssh to $Vps exited (code $($tunnel.ExitCode)): check the key and the address" }
        $client = New-Object Net.Sockets.TcpClient
        try { $client.Connect("127.0.0.1", $LocalPort); $open = $true } catch { } finally { $client.Close() }
        if ($open) { break }
        Start-Sleep -Seconds 1
    }
    if (-not $open) { throw "the tunnel to $Vps did not open in 30 s" }

    $arguments = @("sync_back.py", "--source", "127.0.0.1,$LocalPort", "--target", "localhost")
    if ($DryRun) { $arguments += "--dry-run" }
    Push-Location $server
    try {
        $env:PYTHONIOENCODING = "utf-8"
        & python @arguments *>&1 | ForEach-Object { "$_" } | Tee-Object -FilePath $log -Append
        $code = $LASTEXITCODE
    } finally { Pop-Location }
    if ($code -ne 0) { throw "sync_back.py failed (exit $code); see $log" }
} finally {
    if (-not $tunnel.HasExited) { Stop-Process -Id $tunnel.Id -Force }
}
