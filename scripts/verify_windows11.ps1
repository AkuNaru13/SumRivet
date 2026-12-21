# Run only in a disposable, clean Windows 11 guest, from a new Git clone.
[CmdletBinding()]
param([switch]$RegisterProfile)
$ErrorActionPreference = 'Stop'
if (-not $RegisterProfile) {
    throw 'Read the VM instructions first. Pass -RegisterProfile only in a fresh test guest.'
}
$os = Get-CimInstance Win32_OperatingSystem
if ($os.ProductType -ne 1 -or [int]$os.BuildNumber -lt 22000 -or
    $os.Caption -notmatch 'Windows 11' -or $env:PROCESSOR_ARCHITECTURE -ne 'AMD64') {
    throw 'This test requires Windows 11 x64, not Windows Server.'
}
Push-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
try {
    foreach ($path in @('.venv', '.cache', '.local', 'frontend/node_modules', 'frontend/dist')) {
        if (Test-Path -LiteralPath $path) { throw 'Use a fresh checkout in the guest.' }
    }
    $commit = git rev-parse HEAD
    if ($LASTEXITCODE) { throw 'Cannot identify the source revision.' }
    $changes = git status --porcelain
    if ($LASTEXITCODE -or $changes) { throw 'Use an unmodified Git checkout.' }
    Write-Output "$($os.Caption) build $($os.BuildNumber) | SumRivet $commit"
    & .\scripts\setup.ps1 -RegisterProfile | Tee-Object -Variable setupOutput
    if ($setupOutput -notcontains 'Dedicated profile registered.') {
        throw 'First registration was not confirmed. Restore the clean VM snapshot.'
    }
    & .\.venv\Scripts\python.exe -m pytest -q tests/test_launcher.py tests/test_flow.py::test_flow tests/test_arithmetic.py
    if ($LASTEXITCODE) { throw 'Launcher or invoice checks failed.' }
    & npm.cmd --prefix frontend test -- journey.spec.ts -g 'local synthetic review'
    if ($LASTEXITCODE) { throw 'Synthetic Edge review failed.' }
    Write-Output 'Automated checks passed. Run .\SumRivet.cmd and verify the sample in the default browser.'
} finally {
    Pop-Location
}
