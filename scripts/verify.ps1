[CmdletBinding()]
param([switch]$Quick, [switch]$Advisories, [switch]$Release, [string]$PreviousInstall)
if ($Quick -and $Release) { throw 'Quick checks cannot approve a release.' }
if ($Release -and -not $PreviousInstall) { throw 'Provide -PreviousInstall with the prior verified M24 rehearsal path.' }
$ErrorActionPreference='Stop'
if ($Release -and -not $Advisories) { throw 'Release checks require -Advisories to check public dependency versions.' }
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$env:TEMP="$PWD\.tmp"
$env:TMP=$env:TEMP
$env:PIP_CACHE_DIR="$PWD\.cache\pip"
$env:npm_config_cache="$PWD\.cache\npm"
$env:PYTHONUTF8='1'
function Confirm-LocalCheck {
    if ($LASTEXITCODE -ne 0) { throw "Verification failed ($LASTEXITCODE)." }
}
if (-not (Test-Path -LiteralPath '.venv\Scripts\python.exe') -or
    -not (Test-Path -LiteralPath 'frontend\node_modules\.bin\vite.cmd')) {
    throw 'Missing local tools. Run scripts\setup.ps1 from the project root.'
}
.venv\Scripts\python -m scripts.check_history
Confirm-LocalCheck
.venv\Scripts\python -m pip check
Confirm-LocalCheck
.venv\Scripts\ruff check backend tests scripts
Confirm-LocalCheck
.venv\Scripts\ruff format --check backend tests scripts
Confirm-LocalCheck
.venv\Scripts\mypy --strict backend tests scripts
Confirm-LocalCheck
Push-Location frontend
try {
    npm.cmd run format:check
    Confirm-LocalCheck
    & "$PSScriptRoot\knip.ps1"
    npm.cmd run lint
    Confirm-LocalCheck
    npm.cmd run build
    Confirm-LocalCheck
    if ($Quick) {
        npm.cmd test -- gstCsv.spec.ts documentQueue.spec.ts --reporter=list
        Confirm-LocalCheck
    }
} finally {
    Pop-Location
}

if ($Release) {
    .venv\Scripts\python -m scripts.preflight $PreviousInstall
    Confirm-LocalCheck
}
if ($Advisories) {
    .venv\Scripts\python -m pip_audit -r requirements.lock --disable-pip --no-deps --cache-dir .cache/audit --progress-spinner off
    Confirm-LocalCheck
    Push-Location frontend
    try {
        npm.cmd audit --registry=https://registry.npmjs.org
        Confirm-LocalCheck
    } finally { Pop-Location }
}
if ($Quick) {
    .venv\Scripts\python -m pytest -q --tb=short tests/test_base.py tests/test_gst_history.py tests/test_private_downloads.py
    Confirm-LocalCheck
    Write-Output 'Quick checks passed. Full tests and release rehearsal were skipped.'
    return
}
.venv\Scripts\python -m pytest -q --tb=short -W error::pytest.PytestUnhandledThreadExceptionWarning
Confirm-LocalCheck
Push-Location frontend
try {
    npm.cmd test -- --reporter=list
    Confirm-LocalCheck
} finally { Pop-Location }
if ($Release) {
    .venv\Scripts\python -m scripts.gst_benchmark --rows 5000 25000 --repeat 3
    Confirm-LocalCheck
    .venv\Scripts\python -m scripts.pilot_load --seconds 300
    Confirm-LocalCheck
    $archive, $kit = & .venv\Scripts\python -m scripts.pilot_package --pair
    Confirm-LocalCheck
    $kitHash = ((Get-Content -LiteralPath "$kit.sha256" -Raw) -split ' ')[0]
    $expected = ((Get-Content -LiteralPath "$archive.sha256" -Raw) -split ' ')[0]
    & "$PSScriptRoot\clean_install_test.ps1" -Archive $archive -ExpectedSha256 $expected -PreviousInstall (Resolve-Path -LiteralPath $PreviousInstall).Path -Kit $kit -ExpectedKitSha256 $kitHash
    Confirm-LocalCheck
    Write-Output "Verification kit SHA-256 $kitHash"
    Write-Output "Independent release gates remain open."
    Write-Output "Local preview only. No distribution. SHA-256 $expected"
}
