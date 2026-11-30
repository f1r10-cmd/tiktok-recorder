#requires -Version 5.1
<#
.SYNOPSIS
    Prepare the TikTok Live Recorder Management Platform on Windows 10/11.

.DESCRIPTION
    Verifies required tools (Python, uv, Node.js, npm, FFmpeg), installs the
    backend and frontend dependencies, clones/builds the external recorder
    engine if needed, creates the storage directories, initialises the SQLite
    database and runs basic health checks.

.PARAMETER NoBuild
    Skip building the frontend and the recorder engine.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
#>
[CmdletBinding()]
param(
    [switch]$NoBuild
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

$ScriptDir   = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root        = Split-Path -Parent $ScriptDir
$Management  = Join-Path $Root "management"
$Frontend    = Join-Path $Root "frontend"
$RecorderDir = Join-Path $Root "recorder-engine"
$RecorderNode= Join-Path $RecorderDir "node"
$VenvPython  = Join-Path $Management ".venv\Scripts\python.exe"

$RecorderRepo   = "https://github.com/tiktool/tiktok-live-recorder.git"
$RecorderCommit = "04e28af0d6ac1512cd3a40f3c968bb5a93c3ad44"

function Write-Step([string]$Message) { Write-Host "==> $Message" -ForegroundColor Cyan }
function Write-Ok([string]$Message)   { Write-Host "    OK   $Message" -ForegroundColor Green }
function Write-Warn([string]$Message) { Write-Host "    WARN $Message" -ForegroundColor Yellow }
function Write-Fail([string]$Message) { Write-Host "    FAIL $Message" -ForegroundColor Red }
function Test-Command([string]$Name)  { return [bool](Get-Command $Name -ErrorAction SilentlyContinue) }

function Get-PythonCommand {
    if (Test-Command "python") { return "python" }
    if (Test-Command "py")     { return "py" }
    throw "Python 3.11+ was not found on PATH. Install it from https://www.python.org/downloads/windows/"
}

$Python = Get-PythonCommand

Write-Host ""
Write-Host "TikTok Recorder Management Platform - setup" -ForegroundColor White
Write-Host "Workspace: $Root" -ForegroundColor DarkGray
Write-Host ""

# --- 1. Windows compatibility ------------------------------------------
Write-Step "Checking Windows"
if ($env:OS -ne "Windows_NT") {
    Write-Fail "This project targets Windows 10/11 only."
    exit 1
}
Write-Ok "Windows detected ($([System.Environment]::OSVersion.VersionString))"

# --- 2. Python ---------------------------------------------------------
Write-Step "Checking Python"
$pyVersion = (& $Python --version) 2>&1
if ($pyVersion -notmatch "Python (\d+)\.(\d+)") {
    Write-Fail "Could not determine the Python version."
    exit 1
}
$pyMajor = [int]$Matches[1]; $pyMinor = [int]$Matches[2]
if ($pyMajor -lt 3 -or ($pyMajor -eq 3 -and $pyMinor -lt 11)) {
    Write-Fail "Python 3.11+ is required (found $pyVersion)."
    exit 1
}
Write-Ok "$pyVersion"

# --- 3. Node.js / npm --------------------------------------------------
Write-Step "Checking Node.js and npm"
if (-not (Test-Command "node")) { Write-Fail "node was not found on PATH. Install Node.js LTS."; exit 1 }
if (-not (Test-Command "npm"))  { Write-Fail "npm was not found on PATH. Install Node.js LTS.";  exit 1 }
$nodeVersion = (& node --version)
$npmVersion  = (& npm --version)
$nodeMajor = [int](($nodeVersion -replace "^v", "") -split "\.")[0]
if ($nodeMajor -lt 18) { Write-Fail "Node.js 18+ is required (found $nodeVersion)."; exit 1 }
Write-Ok "node $nodeVersion / npm $npmVersion"

# --- 4. FFmpeg / FFprobe ----------------------------------------------
Write-Step "Checking FFmpeg and FFprobe"
if (-not (Test-Command "ffmpeg"))  { Write-Fail "ffmpeg was not found on PATH. Install it and re-open the terminal."; exit 1 }
if (-not (Test-Command "ffprobe")) { Write-Fail "ffprobe was not found on PATH."; exit 1 }
Write-Ok ((& ffmpeg -version 2>&1 | Select-Object -First 1))

# --- 5. uv -------------------------------------------------------------
Write-Step "Checking uv (Python environment manager)"
$script:UvIsBinary = $false
$hasUv = $false
if (Test-Command "uv") {
    $hasUv = $true; $script:UvIsBinary = $true
} else {
    & $Python -m uv --version *> $null
    if ($LASTEXITCODE -eq 0) { $hasUv = $true }
}
if (-not $hasUv) {
    Write-Warn "uv not found; installing it with pip --user"
    & $Python -m pip install --user uv
    & $Python -m uv --version *> $null
    if ($LASTEXITCODE -ne 0) { Write-Fail "Failed to install uv."; exit 1 }
}
$uvVersion = if ($script:UvIsBinary) { & uv --version } else { & $Python -m uv --version }
Write-Ok "$uvVersion"

function Invoke-Uv {
    param([Parameter(ValueFromRemainingArguments = $true)][string[]]$UvArgs)
    if ($script:UvIsBinary) { & uv @UvArgs } else { & $Python -m uv @UvArgs }
    if ($LASTEXITCODE -ne 0) { throw "uv command failed: $($UvArgs -join ' ')" }
}

# --- 6. Backend environment -------------------------------------------
Write-Step "Installing backend dependencies (uv sync)"
Push-Location $Management
try { Invoke-Uv sync --extra dev } finally { Pop-Location }
Write-Ok "backend environment ready at management\.venv"

# --- 7. Recorder engine (external, read-only) -------------------------
Write-Step "Preparing the external recorder engine"
if (-not (Test-Path (Join-Path $RecorderNode "package.json"))) {
    if (-not (Test-Command "git")) { Write-Fail "git is required to clone the recorder engine."; exit 1 }
    if (Test-Path $RecorderDir) { Write-Warn "recorder-engine/ exists but is incomplete; leaving it untouched." }
    else {
        Write-Warn "recorder-engine/ not found; cloning $RecorderRepo"
        & git clone $RecorderRepo $RecorderDir
        if ($LASTEXITCODE -ne 0) { Write-Fail "git clone failed."; exit 1 }
    }
}
if (Test-Path $RecorderDir) {
    Push-Location $RecorderDir
    try {
        $sha = (& git rev-parse HEAD) 2>$null
        if ($LASTEXITCODE -eq 0) { Write-Ok "recorder-engine at commit $sha" }
        if ($sha -and $sha.Trim() -ne $RecorderCommit) {
            Write-Warn "expected commit $RecorderCommit (any compatible build is fine)."
        }
    } finally { Pop-Location }
}
if (-not $NoBuild) {
    Write-Step "Installing recorder engine dependencies and building its CLI"
    Push-Location $RecorderNode
    try {
        if (Test-Path (Join-Path $RecorderNode "package-lock.json")) { & npm ci } else { & npm install }
        if ($LASTEXITCODE -ne 0) { throw "npm install failed for the recorder engine" }
        & npm run build
        if ($LASTEXITCODE -ne 0) { throw "npm run build failed for the recorder engine" }
    } finally { Pop-Location }
}
$RecorderCli = Join-Path $RecorderNode "dist\cli.js"
if (Test-Path $RecorderCli) { Write-Ok "recorder CLI present at recorder-engine\node\dist\cli.js" }
else { Write-Warn "recorder CLI not built yet (run: cd recorder-engine\node; npm install; npm run build)" }

# --- 8. Frontend -------------------------------------------------------
Write-Step "Installing frontend dependencies"
Push-Location $Frontend
try {
    if (Test-Path (Join-Path $Frontend "package-lock.json")) { & npm ci } else { & npm install }
    if ($LASTEXITCODE -ne 0) { throw "npm install failed for the frontend" }
} finally { Pop-Location }
if (-not $NoBuild) {
    Write-Step "Building the frontend"
    Push-Location $Frontend
    try {
        & npm run build
        if ($LASTEXITCODE -ne 0) { throw "frontend build failed" }
    } finally { Pop-Location }
}
Write-Ok "frontend ready (served by the backend from frontend\dist)"

# --- 9. Storage directories -------------------------------------------
Write-Step "Creating storage directories"
foreach ($d in @(
    (Join-Path $Root "data"),
    (Join-Path $Root "recordings"),
    (Join-Path $Root "recordings\staging"),
    (Join-Path $Root "recordings\completed"),
    (Join-Path $Root "recordings\failed"),
    (Join-Path $Root "logs")
)) { New-Item -ItemType Directory -Force -Path $d | Out-Null }
Write-Ok "data/, recordings/{staging,completed,failed}/, logs/"

# --- 10. Configuration file -------------------------------------------
Write-Step "Checking configuration"
$envFile = Join-Path $Root ".env"
if (-not (Test-Path $envFile)) {
    Write-Warn ".env not found; the backend will use built-in defaults."
    Write-Warn "Copy .env.example to .env and set TR_ADMIN_PASSWORD and TR_SECRET_KEY."
} else { Write-Ok ".env present" }

# --- 11. Database initialisation --------------------------------------
Write-Step "Initialising the database"
Push-Location $Management
try {
    & $VenvPython -c "import asyncio; from app.config import get_settings; from app.database.engine import init_engine, init_db; s=get_settings(); s.ensure_directories(); asyncio.run(init_db(init_engine(s))); print('database:', s.database_path)"
    if ($LASTEXITCODE -ne 0) { throw "database initialisation failed" }
} finally { Pop-Location }

# --- 12. Health checks -------------------------------------------------
Write-Step "Running basic health checks"
& (Join-Path $ScriptDir "health-check.ps1") -Quiet

Write-Host ""
Write-Host "Setup complete." -ForegroundColor Green
Write-Host "Start the platform with:" -ForegroundColor White
Write-Host "    powershell -ExecutionPolicy Bypass -File scripts\start.ps1" -ForegroundColor DarkGray
Write-Host "Then open http://127.0.0.1:8787" -ForegroundColor DarkGray
Write-Host ""
