[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)]
    [ValidateSet("Backup", "Verify", "Upgrade", "Provision", "VerifyFixture", "Restore")]
    [string]$Action,
    [string]$BackupDirectory,
    [string]$ManifestPath,
    [string]$ApprovalToken
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$repoRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
$backupTool = Join-Path $PSScriptRoot "backup-retained-e2e.ps1"
$restoreTool = Join-Path $PSScriptRoot "restore-retained-e2e-r10.ps1"
$vault = Join-Path $PSScriptRoot "isolated-e2e-vault.ps1"
$launcher = Join-Path $PSScriptRoot "dev-launcher.ps1"
$python = Join-Path $repoRoot ".venv\Scripts\python.exe"
$provisioner = Join-Path $PSScriptRoot "provision_retained_e2e_r12.py"
$savedEnvironment = @{}
foreach ($name in @(
    "PAYMENT_WEBHOOK_SIGNING_KEY", "PAYMENT_WEBHOOK_OFFLINE_ENABLED",
    "PAYMENT_WEBHOOK_SIGNING_KEY_ID", "SJSG_E2E_R12_PROVISION_APPROVAL",
    "SJSG_E2E_RETAINED_UPGRADE_APPROVAL", "SJSG_E2E_BACKUP_MANIFEST"
)) {
    $savedEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, "Process")
}

function Fail([string]$message) { throw $message }
function Checked([string]$label, [scriptblock]$operation) {
    & $operation
    if ($LASTEXITCODE -ne 0) { Fail "$label failed with exit code $LASTEXITCODE." }
}
function Require([string]$value, [string]$name) {
    if ([string]::IsNullOrWhiteSpace($value)) { Fail "$name is required." }
}
function Guard-Common {
    if ($env:TEST_DATABASE_URL -or $env:ALLOW_DISPOSABLE_DATABASE_RESET) {
        Fail "Destructive pytest authority must remain unset."
    }
    Checked "stopped-writer precondition" {
        & powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $launcher -Action AssertStopped
    }
    Checked "isolated container and DPAPI vault precondition" {
        & $vault -Action Restore -Scope Provisioning
    }
}
function Set-EphemeralOfflineConfiguration {
    if ($env:ENVIRONMENT -and $env:ENVIRONMENT.Trim().ToLowerInvariant() -eq "production") {
        Fail "R12 offline fixture operations are disabled in production."
    }
    $bytes = New-Object byte[] 32
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $rng.GetBytes($bytes)
        $env:PAYMENT_WEBHOOK_SIGNING_KEY = [Convert]::ToBase64String($bytes)
    }
    finally {
        $rng.Dispose()
        [Array]::Clear($bytes, 0, $bytes.Length)
    }
    $env:PAYMENT_WEBHOOK_OFFLINE_ENABLED = "1"
    $env:PAYMENT_WEBHOOK_SIGNING_KEY_ID = "r12-offline-v1"
}

try {
    Guard-Common
    switch ($Action) {
        "Backup" {
            Require $BackupDirectory "-BackupDirectory"
            Checked "R12 migration-17 backup" { & $backupTool -Action Backup -BackupDirectory $BackupDirectory -Profile R12 }
        }
        "Verify" {
            Require $BackupDirectory "-BackupDirectory"
            Require $ManifestPath "-ManifestPath"
            Checked "R12 independent backup verification" { & $backupTool -Action Verify -BackupDirectory $BackupDirectory -ManifestPath $ManifestPath -Profile R12 }
        }
        "Upgrade" {
            if ($ApprovalToken -ne "UPGRADE-sjsg_e2e_r7_isolated-17-to-18") { Fail "Exact R12 migration-17-to-18 approval token is required." }
            Require $ManifestPath "-ManifestPath"
            $env:SJSG_E2E_BACKUP_MANIFEST = [IO.Path]::GetFullPath($ManifestPath)
            $env:SJSG_E2E_RETAINED_UPGRADE_APPROVAL = $ApprovalToken
            Checked "R12 migration-17-to-18 upgrade" { & $python $provisioner upgrade }
        }
        "Provision" {
            if ($ApprovalToken -ne "PROVISION-sjsg_e2e_r7_isolated-r12-offline-subscription") { Fail "Exact R12 offline fixture provisioning approval token is required." }
            Set-EphemeralOfflineConfiguration
            $env:SJSG_E2E_R12_PROVISION_APPROVAL = $ApprovalToken
            Checked "deterministic R12 offline fixture provisioning" { & $python $provisioner provision }
        }
        "VerifyFixture" {
            Set-EphemeralOfflineConfiguration
            Checked "R12 read-only fixture verification" { & $python $provisioner verify }
        }
        "Restore" {
            if ($ApprovalToken -ne "RESTORE-sjsg_e2e_r7_isolated-to-verified-migration17-backup") { Fail "Exact R12 migration-17 restore approval token is required." }
            Require $ManifestPath "-ManifestPath"
            Checked "verified R12 migration-17 restoration" { & $restoreTool -ManifestPath $ManifestPath -Profile R12 -ApprovalToken $ApprovalToken }
        }
    }
    Write-Host "[sjsg-r12-retained] $Action PASS."
    exit 0
}
catch {
    Write-Host "[sjsg-r12-retained] BLOCKED: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host "[sjsg-r12-retained] No secret value was printed and no unrelated process was terminated."
    exit 1
}
finally {
    foreach ($name in $savedEnvironment.Keys) {
        [Environment]::SetEnvironmentVariable($name, $savedEnvironment[$name], "Process")
    }
}
