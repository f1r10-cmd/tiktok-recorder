#requires -Version 5.1
<#
.SYNOPSIS
    Start the TikTok Recorder Management Platform (backend + built dashboard).

.DESCRIPTION
    Launches the FastAPI backend with Uvicorn in the background. The backend
    also serves the compiled React dashboard from frontend\dist, so a single
    process is enough. Refuses to start a second instance and writes a PID file
    so scripts\stop.ps1 can shut it down safely.

.PARAMETER ListenHost
    Bind address. Defaults to TR_HOST or 127.0.0.1.
    (Named ListenHost because $Host is a read-only PowerShell automatic variable.)

.PARAMETER Port
    TCP port. Defaults to TR_PORT or 8787.

.PARAMETER Open
    Open the dashboard in the default browser once the backend is ready.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\start.ps1 -Open
#>
[CmdletBinding()]
param(
    [string]$ListenHost = "",
    [int]$Port = 0,
    [switch]$Open
)

$ErrorActionPreference = "Stop"

$ScriptDir  = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root       = Split-Path -Parent $ScriptDir
$Management = Join-Path $Root "management"
$LogsDir    = Join-Path $Root "logs"
$VenvPython = Join-Path $Management ".venv\Scripts\python.exe"
$PidFile    = Join-Path $LogsDir "backend.pid"
$OutLog     = Join-Path $LogsDir "backend.out.log"
$ErrLog     = Join-Path $LogsDir "backend.err.log"

function Write-Step([string]$m) { Write-Host "==> $m" -ForegroundColor Cyan }
function Write-Ok([string]$m)   { Write-Host "    OK   $m" -ForegroundColor Green }
function Write-Fail([string]$m) { Write-Host "    FAIL $m" -ForegroundColor Red }

# --- Resolve host/port (CLI > environment > .env > default) ------------
function Get-EnvOrDefault([string]$Key, [string]$Default) {
    $value = [System.Environment]::GetEnvironmentVariable($Key)
    if ([string]::IsNullOrWhiteSpace($value)) {
        $envFile = Join-Path $Root ".env"
        if (Test-Path $envFile) {
            $line = Select-String -Path $envFile -Pattern ("^" + [regex]::Escape($Key) + "=(.*)$") | Select-Object -First 1
            if ($line) { $value = $line.Matches[0].Groups[1].Value.Trim() }
        }
    }
    if ([string]::IsNullOrWhiteSpace($value)) { return $Default }
    return $value
}

$BindHost = $ListenHost
if (-not $BindHost) { $BindHost = Get-EnvOrDefault "TR_HOST" "127.0.0.1" }
if ($Port -le 0) { $Port = [int](Get-EnvOrDefault "TR_PORT" "8787") }

New-Item -ItemType Directory -Force -Path $LogsDir | Out-Null

if (-not (Test-Path $VenvPython)) {
    Write-Fail "backend environment missing. Run: powershell -ExecutionPolicy Bypass -File scripts\setup.ps1"
    exit 1
}

# --- Avoid duplicate instances ----------------------------------------
if (Test-Path $PidFile) {
    $existing = (Get-Content $PidFile -ErrorAction SilentlyContinue | Select-Object -First 1)
    if ($existing -and (Get-Process -Id $existing -ErrorAction SilentlyContinue)) {
        Write-Fail "backend already running (PID $existing). Use scripts\stop.ps1 first."
        exit 1
    }
    Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
}

Write-Step "Starting backend on http://${BindHost}:${Port}"
$proc = Start-Process -FilePath $VenvPython `
    -ArgumentList @("-m", "uvicorn", "app.main:app", "--host", $BindHost, "--port", "$Port") `
    -WorkingDirectory $Management `
    -RedirectStandardOutput $OutLog `
    -RedirectStandardError $ErrLog `
    -WindowStyle Hidden `
    -PassThru

$proc.Id | Out-File -FilePath $PidFile -Encoding ascii -Force
Write-Ok "backend PID $($proc.Id) (logs: logs\backend.out.log / logs\backend.err.log)"

# --- Wait until healthy ------------------------------------------------
Write-Step "Waiting for the backend to become ready"
$ready = $false
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Milliseconds 700
    if ($proc.HasExited) { break }
    try {
        $null = Invoke-RestMethod -Uri "http://${BindHost}:${Port}/api/health" -TimeoutSec 3
        $ready = $true
        break
    } catch { }
}

if (-not $ready) {
    Write-Fail "backend did not become ready. See logs\backend.err.log"
    if (-not $proc.HasExited) { Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue }
    Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
    exit 1
}

$url = "http://${BindHost}:${Port}/"
Write-Host ""
Write-Host "Platform is running." -ForegroundColor Green
Write-Host "  Dashboard : $url" -ForegroundColor White
Write-Host "  API docs  : http://${BindHost}:${Port}/docs" -ForegroundColor DarkGray
Write-Host "  Stop with : powershell -ExecutionPolicy Bypass -File scripts\stop.ps1" -ForegroundColor DarkGray
Write-Host ""

if ($Open) { Start-Process $url }
