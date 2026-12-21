# Invoked from frontend with the project npm cache.
[CmdletBinding()]
param([switch]$Prepare)
$ErrorActionPreference = 'Stop'
$tool = 'knip@6.56.2'
if ($Prepare) {
    npx.cmd --yes --ignore-scripts $tool --version
} else {
    npx.cmd --offline --yes --ignore-scripts $tool
}
if ($LASTEXITCODE -ne 0) { throw "$tool failed. Run scripts\setup.ps1 if the project cache is missing." }
