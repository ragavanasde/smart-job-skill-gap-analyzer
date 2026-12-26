[CmdletBinding()]
param(
    [ValidateSet("8.30.1")]
    [string]$Version = "8.30.1",
    [switch]$Offline
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

# Pinned to the official GitHub release metadata.  The archive is accepted
# only after its downloaded checksums file and its matching published entry
# both verify.  No arbitrary URL, certificate bypass or unverified executable
# is accepted by this helper.
$release = @{
    Version = "8.30.1"
    ZipName = "gitleaks_8.30.1_windows_x64.zip"
    ZipSha256 = "d29144deff3a68aa93ced33dddf84b7fdc26070add4aa0f4513094c8332afc4e"
    ChecksumsName = "gitleaks_8.30.1_checksums.txt"
    ChecksumsSha256 = "061476c21adaf5441516f96f185c1a4706a83cd6329b9b38762271b3d4a52fae"
}
$cacheRoot = Join-Path $env:LOCALAPPDATA "SmartJobSkillGapAnalyzer\security-scanners\gitleaks\v$($release.Version)"
$zipPath = Join-Path $cacheRoot $release.ZipName
$checksumsPath = Join-Path $cacheRoot $release.ChecksumsName
$extractPath = Join-Path $cacheRoot "extracted"

function Fail([string]$Message) { throw $Message }

try {
    New-Item -ItemType Directory -Path $cacheRoot -Force | Out-Null
    if (-not (Test-Path -LiteralPath $zipPath -PathType Leaf) -or -not (Test-Path -LiteralPath $checksumsPath -PathType Leaf)) {
        if ($Offline) { Fail "official Gitleaks release is not cached" }
        $base = "https://github.com/gitleaks/gitleaks/releases/download/v$($release.Version)"
        Invoke-WebRequest -Uri "$base/$($release.ChecksumsName)" -OutFile $checksumsPath -UseBasicParsing
        Invoke-WebRequest -Uri "$base/$($release.ZipName)" -OutFile $zipPath -UseBasicParsing
    }
    $checksumsHash = (Get-FileHash -LiteralPath $checksumsPath -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($checksumsHash -ne $release.ChecksumsSha256) { Fail "official Gitleaks checksum manifest hash mismatch" }
    $entry = Get-Content -LiteralPath $checksumsPath | Where-Object { $_ -match [regex]::Escape($release.ZipName) } | Select-Object -First 1
    if (-not $entry) { Fail "published Gitleaks Windows x64 checksum entry is missing" }
    $publishedHash = ($entry -split "\s+")[0].ToLowerInvariant()
    if ($publishedHash -ne $release.ZipSha256) { Fail "published Gitleaks checksum does not match pinned release metadata" }
    $archiveHash = (Get-FileHash -LiteralPath $zipPath -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($archiveHash -ne $publishedHash) { Fail "Gitleaks archive SHA-256 verification failed" }
    if (Test-Path -LiteralPath $extractPath) { Remove-Item -LiteralPath $extractPath -Recurse -Force }
    Expand-Archive -LiteralPath $zipPath -DestinationPath $extractPath -Force
    $binary = Join-Path $extractPath "gitleaks.exe"
    if (-not (Test-Path -LiteralPath $binary -PathType Leaf)) { Fail "verified Gitleaks archive lacks gitleaks.exe" }
    $binaryHash = (Get-FileHash -LiteralPath $binary -Algorithm SHA256).Hash.ToLowerInvariant()
    & $binary version *> $null
    if ($LASTEXITCODE -ne 0) { Fail "verified Gitleaks binary did not execute" }
    Write-Output "gitleaks_release=PASS version=$($release.Version) asset=windows_x64 archive_sha256=$archiveHash"
    Write-Output "gitleaks_path=$binary"
    Write-Output "gitleaks_binary_sha256=$binaryHash"
}
catch {
    [Console]::Error.WriteLine("gitleaks_prepare=FAIL; reason=$($_.Exception.Message)")
    exit 1
}
