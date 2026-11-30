#requires -Version 5.1
<#
.SYNOPSIS
    Stop the TikTok Recorder Management Platform.

.DESCRIPTION
    Stops only the application-owned backend process recorded in
    logs\backend.pid, together with its child process tree (recorder engine
    and FFmpeg jobs). Unrelated user processes are never touched.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\stop.ps1
#>
[CmdletBinding()]
param()

$ErrorActionPreference = "Continue"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root      = Split-Path -Parent $ScriptDir
$LogsDir   = Join-Path $Root "logs"
$PidFile   = Join-Path $LogsDir "backend.pid"

if (-not (Test-Path $PidFile)) {
    Write-Host "No PID file found - the platform does not appear to be running." -ForegroundColor Yellow
    exit 0
}

$backendPid = (Get-Content $PidFile -ErrorAction SilentlyContinue | Select-Object -First 1)
if (-not $backendPid) {
    Write-Host "PID file is empty; removing it." -ForegroundColor Yellow
    Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
    exit 0
}

$proc = Get-Process -Id $backendPid -ErrorAction SilentlyContinue
if (-not $proc) {
    Write-Host "Backend process $backendPid is not running; removing stale PID file." -ForegroundColor Yellow
    Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
    exit 0
}

Write-Host "==> Stopping backend process tree (PID $backendPid)" -ForegroundColor Cyan
# /T terminates the whole tree (recorder + ffmpeg children); /F forces it.
& taskkill /PID $backendPid /T /F | Out-Null

# Wait briefly for the port to be released.
for ($i = 0; $i -lt 20; $i++) {
    Start-Sleep -Milliseconds 250
    if (-not (Get-Process -Id $backendPid -ErrorAction SilentlyContinue)) { break }
}

Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
Write-Host "    OK   platform stopped" -ForegroundColor Green
