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
$provisioner = Join-Path $PSScriptRoot "provision_retained_e2e_r13.py"
$savedEnvironment = @{}
foreach ($name in @("SJSG_E2E_R13_PROVISION_APPROVAL", "SJSG_E2E_RETAINED_UPGRADE_APPROVAL", "SJSG_E2E_BACKUP_MANIFEST")) {
    $savedEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, "Process")
}

function Fail([string]$message) { throw $message }
function Require([string]$value, [string]$name) { if ([string]::IsNullOrWhiteSpace($value)) { Fail "$name is required." } }
function Checked([string]$label, [scriptblock]$operation) { & $operation; if ($LASTEXITCODE -ne 0) { Fail "$label failed with exit code $LASTEXITCODE." } }
function Guard-Common {
    if ($env:TEST_DATABASE_URL -or $env:ALLOW_DISPOSABLE_DATABASE_RESET) { Fail "Destructive pytest authority must remain unset." }
    Checked "stopped-writer precondition" { & powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $launcher -Action AssertStopped }
    Checked "isolated container and DPAPI vault precondition" { & $vault -Action Restore -Scope Provisioning }
}

try {
    Guard-Common
    switch ($Action) {
        "Backup" { Require $BackupDirectory "-BackupDirectory"; Checked "R13 migration-18 backup" { & $backupTool -Action Backup -BackupDirectory $BackupDirectory -Profile R13 } }
        "Verify" { Require $BackupDirectory "-BackupDirectory"; Require $ManifestPath "-ManifestPath"; Checked "R13 independent backup verification" { & $backupTool -Action Verify -BackupDirectory $BackupDirectory -ManifestPath $ManifestPath -Profile R13 } }
        "Upgrade" {
            if ($ApprovalToken -ne "UPGRADE-sjsg_e2e_r7_isolated-18-to-21") { Fail "Exact R13 migration-18-to-21 approval token is required." }
            Require $ManifestPath "-ManifestPath"
            $env:SJSG_E2E_BACKUP_MANIFEST = [IO.Path]::GetFullPath($ManifestPath)
            $env:SJSG_E2E_RETAINED_UPGRADE_APPROVAL = $ApprovalToken
            Checked "R13 migration-18-to-21 upgrade" { & $python $provisioner upgrade }
        }
        "Provision" {
            if ($ApprovalToken -ne "PROVISION-sjsg_e2e_r7_isolated-r13-privacy-reconciliation") { Fail "Exact R13 synthetic provisioning approval token is required." }
            $env:SJSG_E2E_R13_PROVISION_APPROVAL = $ApprovalToken
            Checked "deterministic R13 synthetic fixture provisioning" { & $python $provisioner provision }
        }
        "VerifyFixture" { Checked "R13 read-only fixture verification" { & $python $provisioner verify } }
        "Restore" {
            if ($ApprovalToken -ne "RESTORE-sjsg_e2e_r7_isolated-to-verified-migration18-backup") { Fail "Exact R13 migration-18 restore approval token is required." }
            Require $ManifestPath "-ManifestPath"
            Checked "verified R13 migration-18 restoration" { & $restoreTool -ManifestPath $ManifestPath -Profile R13 -ApprovalToken $ApprovalToken }
        }
    }
    Write-Host "[sjsg-r13-retained] $Action PASS."
    exit 0
}
catch {
    Write-Host "[sjsg-r13-retained] BLOCKED: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host "[sjsg-r13-retained] No secret value was printed and no unrelated process was terminated."
    exit 1
}
finally {
    foreach ($name in $savedEnvironment.Keys) { [Environment]::SetEnvironmentVariable($name, $savedEnvironment[$name], "Process") }
}
