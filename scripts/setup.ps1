[CmdletBinding()]
param([switch]$RegisterProfile)
$ErrorActionPreference='Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
foreach ($file in @('backend/main.py','frontend/package-lock.json','requirements.lock','LICENSE.txt')) {
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { throw 'Incomplete SumRivet source checkout.' }
}
foreach ($tool in @('node.exe','npm.cmd','npx.cmd')) {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
        throw "Missing $tool. Install Node.js and npm as described in README.md and reopen PowerShell."
    }
}
function Confirm-SumRivetPython([string]$Executable) {
    if (-not (Get-Command $Executable -ErrorAction SilentlyContinue)) {
        throw "Cannot find $Executable. Check the Python installation and PATH in README.md."
    }
    & $Executable -c "import sys, platform; sys.exit(0 if sys.version_info[:2] == (3,13) and sys.implementation.name == 'cpython' and sys.maxsize > 2**32 and platform.machine().upper() == 'AMD64' else 1)"
    if ($LASTEXITCODE -ne 0) {
        throw "$Executable must run CPython 3.13 x64. Check PATH before setup. For an incompatible .venv, use a fresh checkout."
    }
}
$python='.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath '.venv')) { Confirm-SumRivetPython 'python' }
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
Confirm-SumRivetPython $python
Write-Output 'Installing Python dependencies...'
& $python -m pip install --only-binary=:all: -r requirements.lock
Confirm-LocalCommand
& $python -m pip check
Confirm-LocalCommand
$model='.cache\eng.traineddata'
$expected = & $python -c "from scripts.package_preview import OCR; print(OCR)"
Confirm-LocalCommand
if (-not (Test-Path -LiteralPath $model -PathType Leaf) -or (Get-FileHash -LiteralPath $model -Algorithm SHA256).Hash -ne $expected) {
    Write-Output 'Downloading and checking English OCR data...'
    $download = Join-Path '.cache' ("ocr-" + [guid]::NewGuid().ToString('N') + ".tmp")
    try {
        Invoke-WebRequest -UseBasicParsing -Uri 'https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/4.1.0/eng.traineddata' -OutFile $download
        if ((Get-FileHash -LiteralPath $download -Algorithm SHA256).Hash -ne $expected) {
            throw 'OCR checksum mismatch. Check the download connection and rerun setup.'
        }
        Move-Item -LiteralPath $download -Destination $model -Force
    } finally {
        if (Test-Path -LiteralPath $download) { Remove-Item -LiteralPath $download }
    }
}
if ($RegisterProfile) {
    & $python -m backend.register
    Confirm-LocalCommand
}
Write-Output 'Preparing and verifying the isolated parser...'
& $python -m backend.prepare
Confirm-LocalCommand
& $python -c "from backend.isolation import verify; import sys; sys.exit(0 if verify() else 1)"
if ($LASTEXITCODE -ne 0) {
    throw 'Parser isolation failed. Check the profile instructions in README.md before retrying.'
}
Write-Output 'Installing frontend dependencies and building SumRivet...'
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
