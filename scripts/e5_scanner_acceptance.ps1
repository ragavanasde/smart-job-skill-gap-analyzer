[CmdletBinding()]
param(
    [string]$Wheelhouse = "",
    [string]$GitleaksPath = "",
    [string]$GitleaksSha256 = "",
    [switch]$PrepareGitleaks,
    [ValidateSet("https://api.osv.dev/v1/query", "")]
    [string]$PipAuditOsvUrl = "https://api.osv.dev/v1/query"
)

$ErrorActionPreference = "Stop"
$previousOsvUrl = [Environment]::GetEnvironmentVariable("SJSG_PIP_AUDIT_OSV_URL", "Process")
if ($previousOsvUrl -and $previousOsvUrl -ne $PipAuditOsvUrl) {
    throw "conflicting inherited pip-audit advisory URL"
}
[Environment]::SetEnvironmentVariable("SJSG_PIP_AUDIT_OSV_URL", $PipAuditOsvUrl, "Process")
try {
$repoRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
$manifest = Join-Path $repoRoot "scripts\security_scanner_requirements.txt"
$manifestHash = (Get-FileHash -LiteralPath $manifest -Algorithm SHA256).Hash
if (-not $Wheelhouse) {
    $Wheelhouse = Join-Path $env:LOCALAPPDATA ("SmartJobSkillGapAnalyzer\security-scanners\" + $manifestHash.ToLowerInvariant())
}

& (Join-Path $PSScriptRoot "prepare_security_scanners.ps1") -Wheelhouse $Wheelhouse
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

if ($PrepareGitleaks -and -not $GitleaksPath) {
    $prepared = & (Join-Path $PSScriptRoot "prepare_gitleaks.ps1")
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $GitleaksPath = ($prepared | Where-Object { $_ -like "gitleaks_path=*" } | Select-Object -First 1) -replace "^gitleaks_path=", ""
    $GitleaksSha256 = ($prepared | Where-Object { $_ -like "gitleaks_binary_sha256=*" } | Select-Object -First 1) -replace "^gitleaks_binary_sha256=", ""
    if (-not $GitleaksPath -or -not $GitleaksSha256) { Write-Error "Gitleaks preparation did not return verified binary metadata"; exit 1 }
}

$gate = Join-Path $PSScriptRoot "security_scanner_gate.ps1"
if ($GitleaksPath) {
    & $gate -Wheelhouse $Wheelhouse -Manifest $manifest -ManifestSha256 $manifestHash -GitleaksPath $GitleaksPath -GitleaksSha256 $GitleaksSha256
}
else {
    & $gate -Wheelhouse $Wheelhouse -Manifest $manifest -ManifestSha256 $manifestHash
}
exit $LASTEXITCODE
}
finally {
    [Environment]::SetEnvironmentVariable("SJSG_PIP_AUDIT_OSV_URL", $previousOsvUrl, "Process")
}
