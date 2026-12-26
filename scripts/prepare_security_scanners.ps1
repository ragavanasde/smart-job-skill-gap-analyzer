[CmdletBinding()]
param(
    [string]$Wheelhouse = ""
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$repoRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
$python = Join-Path $repoRoot ".venv\Scripts\python.exe"
$manifest = Join-Path $repoRoot "scripts\security_scanner_requirements.txt"

if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { throw "repository Python environment is missing" }
if (-not (Test-Path -LiteralPath $manifest -PathType Leaf)) { throw "scanner manifest is missing" }

$manifestHash = (Get-FileHash -LiteralPath $manifest -Algorithm SHA256).Hash.ToLowerInvariant()
if (-not $Wheelhouse) {
    $cacheRoot = Join-Path $env:LOCALAPPDATA "SmartJobSkillGapAnalyzer\security-scanners"
    $Wheelhouse = Join-Path $cacheRoot $manifestHash
}
New-Item -ItemType Directory -Path $Wheelhouse -Force | Out-Null

$expectedHashes = @(
    Get-Content -LiteralPath $manifest |
        ForEach-Object { [regex]::Match($_, "--hash=sha256:([0-9a-fA-F]{64})").Groups[1].Value.ToUpperInvariant() } |
        Where-Object { $_ }
)
$presentHashes = @(
    Get-ChildItem -LiteralPath $Wheelhouse -File -Filter "*.whl" -ErrorAction SilentlyContinue |
        ForEach-Object { (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToUpperInvariant() }
)
$missingHashes = @($expectedHashes | Where-Object { $_ -notin $presentHashes })
if ($missingHashes.Count -eq 0) {
    Write-Output "scanner_wheelhouse=PASS cached"
    Write-Output "scanner_manifest_sha256=$manifestHash"
    exit 0
}

# The only network operation is an explicit, hash-constrained download from
# the official PyPI index.  No application dependency or repository file is
# installed or modified.  Existing wheel files are reused by pip's cache.
& $python -m pip download `
    --disable-pip-version-check --no-input --only-binary=:all: --no-deps `
    --require-hashes --index-url https://pypi.org/simple `
    --dest $Wheelhouse --requirement $manifest
if ($LASTEXITCODE -ne 0) { throw "official hash-pinned scanner download failed with exit code $LASTEXITCODE" }

Write-Output "scanner_wheelhouse=PASS path=$Wheelhouse"
Write-Output "scanner_manifest_sha256=$manifestHash"
exit 0
