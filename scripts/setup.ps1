[CmdletBinding()]
param([switch]$RegisterProfile)
$ErrorActionPreference='Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
foreach ($file in @('backend/main.py','frontend/package-lock.json','requirements.lock','LICENSE.txt')) {
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { throw 'Incomplete SumRivet source checkout.' }
}
foreach ($name in @('.cache','.tmp')) {
    if (-not (Test-Path -LiteralPath $name)) { New-Item -ItemType Directory -Path $name | Out-Null }
}
$env:TEMP="$PWD\.tmp"
$env:TMP=$env:TEMP
$env:PIP_CACHE_DIR="$PWD\.cache\pip"
$env:npm_config_cache="$PWD\.cache\npm"
$env:PYTHONUTF8='1'
function Confirm-LocalCommand {
    if ($LASTEXITCODE -ne 0) { throw "Setup command failed ($LASTEXITCODE)." }
}
if (-not (Test-Path -LiteralPath '.venv')) {
    python -m venv .venv
    Confirm-LocalCommand
}
$python='.venv\Scripts\python.exe'
& $python -c "import sys; assert sys.version_info[:2] == (3,13), 'Python 3.13 required'"
Confirm-LocalCommand
& $python -m pip install --only-binary=:all: -r requirements.lock
Confirm-LocalCommand
& $python -m pip check
Confirm-LocalCommand
if (-not (Test-Path -LiteralPath '.cache\eng.traineddata')) {
    Invoke-WebRequest -Uri 'https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/4.1.0/eng.traineddata' -OutFile '.cache\eng.traineddata'
}
if ($RegisterProfile) {
    & $python -m backend.register
    Confirm-LocalCommand
}
& $python -m backend.prepare
Confirm-LocalCommand
& $python -c "from backend.isolation import verify; assert verify(), 'Worker isolation failed'"
Confirm-LocalCommand
Push-Location frontend
try {
    # Refresh generated dependencies from the lock without rewriting it.
    npm.cmd ci --ignore-scripts --no-audit --no-fund
    Confirm-LocalCommand
    & "$PSScriptRoot\knip.ps1" -Prepare
    npm.cmd run build
    Confirm-LocalCommand
} finally {
    Pop-Location
}
Write-Output 'Local preview ready. Use synthetic documents only.'
