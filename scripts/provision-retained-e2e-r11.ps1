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
$provisioner = Join-Path $PSScriptRoot "provision_retained_e2e_r11.py"

function Fail([string]$message) { throw $message }
function Checked([string]$label, [scriptblock]$operation) {
    & $operation
    if ($LASTEXITCODE -ne 0) { Fail "$label failed with exit code $LASTEXITCODE." }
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
function Require([string]$value, [string]$name) {
    if ([string]::IsNullOrWhiteSpace($value)) { Fail "$name is required." }
}

try {
    Guard-Common
    switch ($Action) {
        "Backup" {
            Require $BackupDirectory "-BackupDirectory"
            Checked "R11 migration-16 backup" {
                & $backupTool -Action Backup -BackupDirectory $BackupDirectory -Profile R11
            }
        }
        "Verify" {
            Require $BackupDirectory "-BackupDirectory"
            Require $ManifestPath "-ManifestPath"
            Checked "R11 independent backup verification" {
                & $backupTool -Action Verify -BackupDirectory $BackupDirectory -ManifestPath $ManifestPath -Profile R11
            }
        }
        "Upgrade" {
            if ($ApprovalToken -ne "UPGRADE-sjsg_e2e_r7_isolated-16-to-17") {
                Fail "Exact R11 migration-16-to-17 approval token is required."
            }
            Require $ManifestPath "-ManifestPath"
            $env:SJSG_E2E_BACKUP_MANIFEST = [IO.Path]::GetFullPath($ManifestPath)
            $env:SJSG_E2E_RETAINED_UPGRADE_APPROVAL = $ApprovalToken
            Checked "R11 migration-16-to-17 upgrade" { & $python $provisioner upgrade }
        }
        "Provision" {
            if ($ApprovalToken -ne "PROVISION-sjsg_e2e_r7_isolated-r11-credential") {
                Fail "Exact R11 credential provisioning approval token is required."
            }
            Checked "scoped DPAPI E2E restore" {
                & $vault -Action Restore -Scope E2E
            }
            $env:SJSG_E2E_R11_PROVISION_APPROVAL = $ApprovalToken
            Checked "deterministic R11 catalog and credential provisioning" { & $python $provisioner provision }
        }
        "VerifyFixture" {
            Checked "R11 read-only fixture verification" { & $python $provisioner verify }
        }
        "Restore" {
            if ($ApprovalToken -ne "RESTORE-sjsg_e2e_r7_isolated-to-verified-migration16-backup") {
                Fail "Exact R11 migration-16 restore approval token is required."
            }
            Require $ManifestPath "-ManifestPath"
            Checked "verified R11 migration-16 restoration" {
                & $restoreTool -ManifestPath $ManifestPath -Profile R11 -ApprovalToken $ApprovalToken
            }
        }
    }
    Write-Host "[sjsg-r11-retained] $Action PASS."
    exit 0
}
catch {
    Write-Host "[sjsg-r11-retained] BLOCKED: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host "[sjsg-r11-retained] No secret value was printed and no unrelated process was terminated."
    exit 1
}
