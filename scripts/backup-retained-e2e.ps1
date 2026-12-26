[CmdletBinding()]
param(
    [ValidateSet("Backup", "Verify")]
    [string]$Action,
    [Parameter(Mandatory=$true)]
    [string]$BackupDirectory,
    [string]$ManifestPath,
    [switch]$RequireEncryptedManifest,
    [ValidateSet("R10", "R11", "R12", "R13")]
    [string]$Profile = "R10"
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$repoRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
$backupRoot = [IO.Path]::GetFullPath($BackupDirectory)
$python = Join-Path $repoRoot ".venv\Scripts\python.exe"
$provisioner = Join-Path $PSScriptRoot "provision_isolated_e2e.py"
$r11Provisioner = Join-Path $PSScriptRoot "provision_retained_e2e_r11.py"
$launcher = Join-Path $PSScriptRoot "dev-launcher.ps1"
$database = "sjsg_e2e_r7_isolated"
$r10Ledger = @(
    "20261128_01_active_schema_baseline", "20261129_01_resume_storage_metadata",
    "20261130_01_identity_foundation", "20261201_01_verification_delivery_fencing",
    "20261201_02_authentication_session_security", "20261203_01_mfa_foundation",
    "20261203_02_mfa_privileged_recovery", "20261204_01_ownership_integrity",
    "20261205_01_application_target_role_integrity", "20261211_01_catalog_lifecycle_evidence_integrity",
    "20261213_01_job_source_provenance", "20261214_01_employer_organization_foundation"
)
$r11Ledger = @(
    "20261128_01_active_schema_baseline", "20261129_01_resume_storage_metadata",
    "20261130_01_identity_foundation", "20261201_01_verification_delivery_fencing",
    "20261201_02_authentication_session_security", "20261203_01_mfa_foundation",
    "20261203_02_mfa_privileged_recovery", "20261204_01_ownership_integrity",
    "20261205_01_application_target_role_integrity", "20261211_01_catalog_lifecycle_evidence_integrity",
    "20261213_01_job_source_provenance", "20261214_01_employer_organization_foundation",
    "20261217_01_employer_job_drafts", "20261217_02_employer_job_publication_lifecycle",
    "20261217_03_employer_candidate_submissions", "20261218_01_employer_recruitment_workspace"
)
$r12Ledger = @($r11Ledger + "20261219_01_learning_catalog_credentials")
$r13Ledger = @($r12Ledger + "20261220_01_subscription_payment_foundation")
$expectedLedger = if ($Profile -eq "R13") { $r13Ledger } elseif ($Profile -eq "R12") { $r12Ledger } elseif ($Profile -eq "R11") { $r11Ledger } else { $r10Ledger }

function Fail([string]$message) { throw $message }
function Checked([string]$label, [scriptblock]$operation) {
    & $operation
    if ($LASTEXITCODE -ne 0) { Fail "$label failed with exit code $LASTEXITCODE." }
}
function Assert-OutsideRepository([string]$path) {
    $repoPrefix = $repoRoot.TrimEnd("\") + "\"
    if ($path.StartsWith($repoPrefix, [StringComparison]::OrdinalIgnoreCase)) {
        Fail "Retained fixture backups must remain outside the repository."
    }
}
function File-Hash([string]$path) { return (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant() }
function Relative-Path([string]$root, [string]$path) {
    $rootFull = [IO.Path]::GetFullPath($root).TrimEnd('\') + '\'
    $pathFull = [IO.Path]::GetFullPath($path)
    if (-not $pathFull.StartsWith($rootFull, [StringComparison]::OrdinalIgnoreCase)) {
        Fail "Resume file escaped the canonical storage root."
    }
    $relative = $pathFull.Substring($rootFull.Length).Replace('\', '/')
    if ([string]::IsNullOrWhiteSpace($relative) -or $relative -match '(^|/)\.\.?(/|$)' -or $relative.StartsWith('/')) {
        Fail "Resume file produced an unsafe relative path."
    }
    return $relative
}
function Resume-Hashes([string]$root) {
    $values = [ordered]@{}
    foreach ($file in Get-ChildItem -LiteralPath $root -File -Recurse | Sort-Object FullName) {
        $relative = Relative-Path $root $file.FullName
        $values[$relative] = File-Hash $file.FullName
    }
    return $values
}
function Verify-Manifest([string]$path, [switch]$RecordIndependentVerification) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { Fail "Backup manifest is missing." }
    $manifest = Get-Content -LiteralPath $path -Raw -Encoding UTF8 | ConvertFrom-Json
    $profileMatches = ($Profile -eq "R10" -and ([string]::IsNullOrWhiteSpace([string]$manifest.profile) -or $manifest.profile -eq "R10")) -or ($Profile -eq "R11" -and $manifest.profile -eq "R11") -or ($Profile -eq "R12" -and $manifest.profile -eq "R12") -or ($Profile -eq "R13" -and $manifest.profile -eq "R13")
    if ($manifest.database -ne $database -or -not $profileMatches -or ((@($manifest.source_ledger) -join "|") -ne ($expectedLedger -join "|"))) { Fail "Backup ledger identity is invalid." }
    foreach ($item in @(@($manifest.database_dump, $manifest.database_sha256), @($manifest.resume_archive, $manifest.resume_sha256))) {
        if (-not (Test-Path -LiteralPath $item[0] -PathType Leaf) -or (File-Hash $item[0]) -ne $item[1]) { Fail "Backup artifact integrity verification failed." }
    }
    $containerVerify = "/tmp/sjsg-r10-verify-" + [Guid]::NewGuid().ToString("N") + ".pgcustom"
    try {
        Checked "copy backup for PostgreSQL archive validation" { & docker.exe cp $manifest.database_dump "sjsg-test-postgres:$containerVerify" }
        Checked "PostgreSQL archive catalog validation" { & docker.exe exec sjsg-test-postgres pg_restore -l $containerVerify }
    } finally {
        & docker.exe exec sjsg-test-postgres rm -f $containerVerify | Out-Null
    }
    $verifyRoot = Join-Path $env:TEMP ("sjsg-r10-backup-verify-" + [Guid]::NewGuid().ToString("N"))
    try {
        Expand-Archive -LiteralPath $manifest.resume_archive -DestinationPath $verifyRoot
        $resumeFolder = Join-Path $verifyRoot ([IO.Path]::GetFileName($manifest.resume_root))
        $actual = Resume-Hashes $resumeFolder
        foreach ($property in $manifest.resume_file_hashes.PSObject.Properties) {
            if (-not $actual.Contains($property.Name) -or $actual[$property.Name] -ne [string]$property.Value) { Fail "Resume archive content integrity verification failed." }
            $actual.Remove($property.Name)
        }
        if ($actual.Count -ne 0) { Fail "Resume archive contains unexpected files." }
    } finally {
        if (Test-Path -LiteralPath $verifyRoot) { Remove-Item -LiteralPath $verifyRoot -Recurse -Force }
    }
    if ($RecordIndependentVerification) {
        $verification = [ordered]@{
            schema = 1
            profile = $Profile
            database = $database
            manifest_sha256 = File-Hash $path
            verified_at_utc = [DateTime]::UtcNow.ToString("o")
        }
        $verificationPath = Join-Path (Split-Path -Parent $path) "verification.json"
        [IO.File]::WriteAllText($verificationPath, ($verification | ConvertTo-Json -Depth 4), (New-Object Text.UTF8Encoding($false)))
    }
    Write-Host "[sjsg-e2e-backup] Backup hashes and archived resume file manifest PASS."
}

Assert-OutsideRepository $backupRoot
if ($env:TEST_DATABASE_URL -or $env:ALLOW_DISPOSABLE_DATABASE_RESET) { Fail "Destructive pytest authority must remain unset." }
Checked "stopped-writer precondition" { & powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $launcher -Action AssertStopped }

if ($Action -eq "Verify") {
    if ([string]::IsNullOrWhiteSpace($ManifestPath)) { Fail "-ManifestPath is required for verification." }
    Verify-Manifest ([IO.Path]::GetFullPath($ManifestPath)) -RecordIndependentVerification
    if ($RequireEncryptedManifest) {
        Checked "external backup encryption attestation" {
            & $python (Join-Path $PSScriptRoot "verify_backup_manifest.py") `
                ([IO.Path]::GetFullPath($ManifestPath)) --require-encryption
        }
    }
    exit 0
}

if ($RequireEncryptedManifest) {
    Fail "Encrypted manifest verification is only valid for an externally encrypted backup; create the backup with the approved encryption wrapper first."
}

if (Test-Path -LiteralPath $backupRoot) { Fail "Backup destination already exists; refusing overwrite." }
New-Item -ItemType Directory -Path $backupRoot | Out-Null
$dumpPath = Join-Path $backupRoot "$database.pgcustom"
$archivePath = Join-Path $backupRoot "resume-storage.zip"
$manifestOutput = Join-Path $backupRoot "manifest.json"
$containerDump = "/tmp/sjsg-r10-" + [Guid]::NewGuid().ToString("N") + ".pgcustom"
$resumeRoot = [IO.Path]::GetFullPath($env:RESUME_LOCAL_STORAGE_ROOT)
if (-not (Test-Path -LiteralPath $resumeRoot -PathType Container)) { Fail "Isolated resume storage is missing." }

    if ($Profile -eq "R13") {
        Checked "migration-18 retained fixture preflight" { & $python (Join-Path $PSScriptRoot "provision_retained_e2e_r13.py") preupgrade }
    } elseif ($Profile -eq "R12") {
        Checked "migration-17 retained fixture preflight" { & $python (Join-Path $PSScriptRoot "provision_retained_e2e_r12.py") preupgrade }
    } elseif ($Profile -eq "R11") {
    Checked "migration-16 retained fixture preflight" { & $python $r11Provisioner preupgrade }
} else {
    Checked "migration-12 retained fixture preflight" { & $python $provisioner preupgrade }
}
try {
    Checked "PostgreSQL custom-format backup" { & docker.exe exec sjsg-test-postgres pg_dump -U sjsg_test -d $database -Fc -f $containerDump }
    Checked "copy PostgreSQL backup" { & docker.exe cp "sjsg-test-postgres:$containerDump" $dumpPath }
} finally {
    & docker.exe exec sjsg-test-postgres rm -f $containerDump | Out-Null
}
Compress-Archive -LiteralPath $resumeRoot -DestinationPath $archivePath -CompressionLevel Optimal
$manifest = [ordered]@{
    schema = 1
    profile = $Profile
    database = $database
    source_ledger = $expectedLedger
    created_at_utc = [DateTime]::UtcNow.ToString("o")
    database_dump = [IO.Path]::GetFullPath($dumpPath)
    database_sha256 = File-Hash $dumpPath
    resume_root = $resumeRoot
    resume_archive = [IO.Path]::GetFullPath($archivePath)
    resume_sha256 = File-Hash $archivePath
    resume_file_hashes = Resume-Hashes $resumeRoot
}
[IO.File]::WriteAllText($manifestOutput, ($manifest | ConvertTo-Json -Depth 8), (New-Object Text.UTF8Encoding($false)))
Verify-Manifest $manifestOutput
Write-Host "[sjsg-e2e-backup] Retained $Profile fixture backup created and verified; no database mutation occurred."
