#requires -Version 5.1
<#
.SYNOPSIS
    Verify that every component required by the management platform is present.

.DESCRIPTION
    Checks Python, uv, Node.js, npm, FFmpeg/FFprobe, the backend virtual
    environment, the recorder engine CLI, the compiled frontend, storage
    directories and - when the backend is running - the /api/health endpoint.

.PARAMETER Quiet
    Only print failures and a final summary line.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\health-check.ps1
#>
[CmdletBinding()]
param(
    [switch]$Quiet,
    [int]$Port = 8787
)

$ErrorActionPreference = "Continue"

$ScriptDir   = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root        = Split-Path -Parent $ScriptDir
$Management  = Join-Path $Root "management"
$Frontend    = Join-Path $Root "frontend"
$RecorderCli = Join-Path $Root "recorder-engine\node\dist\cli.js"
$VenvPython  = Join-Path $Management ".venv\Scripts\python.exe"

$script:Failures = 0
$script:Warnings = 0

function Check([string]$Name, [scriptblock]$Test) {
    try {
        $detail = & $Test
        if (-not $Quiet) { Write-Host ("  [ OK ] {0,-14} {1}" -f $Name, $detail) -ForegroundColor Green }
        return $true
    } catch {
        Write-Host ("  [FAIL] {0,-14} {1}" -f $Name, $_.Exception.Message) -ForegroundColor Red
        $script:Failures++
        return $false
    }
}

function Warn2([string]$Name, [string]$Detail) {
    if (-not $Quiet) { Write-Host ("  [WARN] {0,-14} {1}" -f $Name, $Detail) -ForegroundColor Yellow }
    $script:Warnings++
}

# Well-known install directories. Windows shells/services frequently do not
# inherit an updated PATH, so a tool that is installed can look missing.
$script:ToolDirs = New-Object System.Collections.Generic.List[string]
if ($env:ProgramFiles)        { $script:ToolDirs.Add((Join-Path $env:ProgramFiles "nodejs")) }
if (${env:ProgramFiles(x86)}) { $script:ToolDirs.Add((Join-Path ${env:ProgramFiles(x86)} "nodejs")) }
if ($env:LOCALAPPDATA)        { $script:ToolDirs.Add((Join-Path $env:LOCALAPPDATA "Programs\nodejs")) }
if ($env:APPDATA)             { $script:ToolDirs.Add((Join-Path $env:APPDATA "npm")) }
$script:ToolDirs = @($script:ToolDirs | Where-Object { Test-Path $_ })
# Make the resolved directories visible to child tools (npm.cmd needs node.exe).
if ($script:ToolDirs.Count -gt 0) {
    $env:Path = (($script:ToolDirs + @($env:Path)) -join ";")
}

function Resolve-Tool([string]$Name) {
    $cmd = Get-Command $Name -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    foreach ($dir in $script:ToolDirs) {
        foreach ($base in @($Name, "$Name.exe", "$Name.cmd")) {
            $candidate = Join-Path $dir $base
            if (Test-Path $candidate) { return $candidate }
        }
    }
    return $null
}

function Test-CommandExists([string]$Name) { return [bool](Resolve-Tool $Name) }

if (-not $Quiet) { Write-Host "Health check" -ForegroundColor White }

Check "python" {
    $exe = Resolve-Tool "python"
    if (-not $exe) { throw "not found on PATH" }
    (& $exe --version) 2>&1
} | Out-Null

Check "uv" {
    $exe = Resolve-Tool "uv"
    if ($exe) { return (& $exe --version) }
    & python -m uv --version *> $null
    if ($LASTEXITCODE -ne 0) { throw "not installed (pip install --user uv)" }
    (& python -m uv --version)
} | Out-Null

Check "node" {
    $exe = Resolve-Tool "node"
    if (-not $exe) { throw "not found on PATH" }
    (& $exe --version)
} | Out-Null

Check "npm" {
    $exe = Resolve-Tool "npm"
    if (-not $exe) { throw "not found on PATH" }
    (& $exe --version)
} | Out-Null

Check "ffmpeg"  { $exe = Resolve-Tool "ffmpeg";  if (-not $exe) { throw "not found on PATH" } ((& $exe -version 2>&1 | Select-Object -First 1)) } | Out-Null
Check "ffprobe" { $exe = Resolve-Tool "ffprobe"; if (-not $exe) { throw "not found on PATH" } ((& $exe -version 2>&1 | Select-Object -First 1)) } | Out-Null

Check "backend venv" {
    if (-not (Test-Path $VenvPython)) { throw "missing (run scripts\setup.ps1)" }
    "management\.venv"
} | Out-Null

Check "recorder CLI" {
    if (-not (Test-Path $RecorderCli)) { throw "missing (build recorder-engine\node)" }
    "recorder-engine\node\dist\cli.js"
} | Out-Null

Check "frontend build" {
    $idx = Join-Path $Frontend "dist\index.html"
    if (-not (Test-Path $idx)) { throw "missing (run: cd frontend; npm run build)" }
    "frontend\dist\index.html"
} | Out-Null

Check "recordings dir" {
    $d = Join-Path $Root "recordings"
    if (-not (Test-Path $d)) { throw "missing (run scripts\setup.ps1)" }
    $d
} | Out-Null

# Backend HTTP health (only if something is listening).
$listening = $false
try {
    $client = New-Object System.Net.Sockets.TcpClient
    $client.Connect("127.0.0.1", $Port)
    $listening = $client.Connected
    $client.Close()
} catch { $listening = $false }

if ($listening) {
    try {
        $resp = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/health" -TimeoutSec 5
        if ($Quiet) { Write-Host ("  [ OK ] backend        running (status={0})" -f $resp.status) -ForegroundColor Green }
        else { Write-Host ("  [ OK ] {0,-14} http://127.0.0.1:{1} status={2} version={3}" -f "backend", $Port, $resp.status, $resp.version) -ForegroundColor Green }
    } catch {
        Write-Host ("  [FAIL] backend        /api/health failed: {0}" -f $_.Exception.Message) -ForegroundColor Red
        $script:Failures++
    }
} else {
    Warn2 "backend" "not running on port $Port (start with scripts\start.ps1)"
}

Write-Host ""
if ($script:Failures -gt 0) {
    Write-Host ("Health check FAILED: {0} problem(s), {1} warning(s)." -f $script:Failures, $script:Warnings) -ForegroundColor Red
    exit 1
}
Write-Host ("Health check passed: 0 problems, {0} warning(s)." -f $script:Warnings) -ForegroundColor Green
exit 0
