[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)]
    [string]$ManifestPath,
    [ValidateSet("R10", "R11", "R12", "R13")]
    [string]$Profile = "R10",
    [Parameter(Mandatory=$true)]
    [string]$ApprovalToken
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$repoRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
$manifestFile = [IO.Path]::GetFullPath($ManifestPath)
$backupTool = Join-Path $PSScriptRoot "backup-retained-e2e.ps1"
$python = Join-Path $repoRoot ".venv\Scripts\python.exe"
$provisioner = Join-Path $PSScriptRoot "provision_isolated_e2e.py"
$r11Provisioner = Join-Path $PSScriptRoot "provision_retained_e2e_r11.py"
$r12Provisioner = Join-Path $PSScriptRoot "provision_retained_e2e_r12.py"
$launcher = Join-Path $PSScriptRoot "dev-launcher.ps1"
$database = "sjsg_e2e_r7_isolated"

function Fail([string]$message) { throw $message }
function Checked([string]$label, [scriptblock]$operation) {
    & $operation
    if ($LASTEXITCODE -ne 0) { Fail "$label failed with exit code $LASTEXITCODE." }
}

$expectedApproval = if ($Profile -eq "R13") {
    "RESTORE-sjsg_e2e_r7_isolated-to-verified-migration18-backup"
} elseif ($Profile -eq "R12") {
    "RESTORE-sjsg_e2e_r7_isolated-to-verified-migration17-backup"
} elseif ($Profile -eq "R11") {
    "RESTORE-sjsg_e2e_r7_isolated-to-verified-migration16-backup"
} else {
    "RESTORE-sjsg_e2e_r7_isolated-to-verified-migration12-backup"
}
if ($ApprovalToken -ne $expectedApproval) {
    Fail "Exact destructive retained-fixture restore approval token is required."
}
if ($env:TEST_DATABASE_URL -or $env:ALLOW_DISPOSABLE_DATABASE_RESET) {
    Fail "Destructive pytest authority must remain unset."
}
Checked "stopped-writer precondition" { & powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $launcher -Action AssertStopped }
if (-not (Test-Path -LiteralPath $manifestFile -PathType Leaf)) { Fail "Backup manifest is missing." }
$manifest = Get-Content -LiteralPath $manifestFile -Raw -Encoding UTF8 | ConvertFrom-Json
$profileMatches = ($Profile -eq "R10" -and ([string]::IsNullOrWhiteSpace([string]$manifest.profile) -or $manifest.profile -eq "R10")) -or ($Profile -eq "R11" -and $manifest.profile -eq "R11") -or ($Profile -eq "R12" -and $manifest.profile -eq "R12") -or ($Profile -eq "R13" -and $manifest.profile -eq "R13")
if ($manifest.database -ne $database -or -not $profileMatches) { Fail "Backup database or profile identity mismatch." }
$resumeRoot = [IO.Path]::GetFullPath($env:RESUME_LOCAL_STORAGE_ROOT)
if ($resumeRoot -ne [IO.Path]::GetFullPath([string]$manifest.resume_root)) { Fail "Resume restore target mismatch." }
$repoPrefix = $repoRoot.TrimEnd("\") + "\"
if ($resumeRoot.StartsWith($repoPrefix, [StringComparison]::OrdinalIgnoreCase)) { Fail "Resume restore target is inside the repository." }

Checked "verified backup integrity" { & $backupTool -Action Verify -BackupDirectory (Split-Path -Parent $manifestFile) -ManifestPath $manifestFile -Profile $Profile }
# A failed/partial additive upgrade is a valid recovery reason. The destructive
# operation is still constrained to the exact named database and the manifest-
# bound resume root; the restored result is verified at the profile boundary below.
$restoreRoot = Join-Path $env:TEMP ("sjsg-r10-restore-" + [Guid]::NewGuid().ToString("N"))
$containerDump = "/tmp/sjsg-r10-restore-" + [Guid]::NewGuid().ToString("N") + ".pgcustom"
$resumeQuarantine = $resumeRoot + ".pre-restore-" + [DateTime]::UtcNow.ToString("yyyyMMddHHmmss")
try {
    New-Item -ItemType Directory -Path $restoreRoot | Out-Null
    Expand-Archive -LiteralPath $manifest.resume_archive -DestinationPath $restoreRoot
    $expandedResume = Join-Path $restoreRoot ([IO.Path]::GetFileName($resumeRoot))
    if (-not (Test-Path -LiteralPath $expandedResume -PathType Container)) { Fail "Verified resume archive layout is invalid." }
    Checked "copy verified database archive" { & docker.exe cp $manifest.database_dump "sjsg-test-postgres:$containerDump" }
    Checked "terminate exact retained fixture sessions" { & docker.exe exec sjsg-test-postgres psql -U sjsg_test -d postgres -v ON_ERROR_STOP=1 -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '$database' AND pid <> pg_backend_pid();" }
    Checked "drop exact retained fixture database" { & docker.exe exec sjsg-test-postgres dropdb -U sjsg_test --if-exists $database }
    Checked "recreate exact retained fixture database" { & docker.exe exec sjsg-test-postgres createdb -U sjsg_test -O sjsg_test $database }
    Checked "restore verified PostgreSQL archive" { & docker.exe exec sjsg-test-postgres pg_restore -U sjsg_test -d $database --exit-on-error $containerDump }
    if (Test-Path -LiteralPath $resumeQuarantine) { Fail "Resume quarantine target already exists." }
    Move-Item -LiteralPath $resumeRoot -Destination $resumeQuarantine
    Move-Item -LiteralPath $expandedResume -Destination $resumeRoot
    if ($Profile -eq "R13") {
        Checked "restored migration-18 ledger" { & $python (Join-Path $PSScriptRoot "provision_retained_e2e_r13.py") preupgrade }
    } elseif ($Profile -eq "R12") {
        Checked "restored migration-17 ledger" { & $python $r12Provisioner preupgrade }
    } elseif ($Profile -eq "R11") {
        Checked "restored migration-16 ledger" { & $python $r11Provisioner preupgrade }
    } else {
        Checked "restored migration-12 ledger" { & $python $provisioner preupgrade }
    }
    Write-Host "[sjsg-e2e-restore] Verified $Profile database and resume fixture restore PASS."
    Write-Host "[sjsg-e2e-restore] Previous resume files remain quarantined at the reported non-repository path for owner-reviewed removal."
}
finally {
    & docker.exe exec sjsg-test-postgres rm -f $containerDump 2>$null | Out-Null
    if (Test-Path -LiteralPath $restoreRoot) { Remove-Item -LiteralPath $restoreRoot -Recurse -Force }
}
