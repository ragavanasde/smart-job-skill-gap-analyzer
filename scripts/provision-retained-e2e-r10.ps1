[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)]
    [string]$ApprovalToken
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$repoRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
$python = Join-Path $repoRoot ".venv\Scripts\python.exe"
$vault = Join-Path $PSScriptRoot "isolated-e2e-vault.ps1"
$provisioner = Join-Path $PSScriptRoot "provision_isolated_e2e.py"
$launcher = Join-Path $PSScriptRoot "dev-launcher.ps1"
$handoff = Join-Path $env:LOCALAPPDATA "SmartJobSkillGapAnalyzer\dev-secrets\r10-retained-handoff.json"
$mfaCheckpoint = [IO.Path]::ChangeExtension($handoff, ".mfa.json")
$success = $false

function Fail([string]$message) { throw $message }
function Checked([string]$label, [scriptblock]$operation) {
    & $operation
    if ($LASTEXITCODE -ne 0) { Fail "$label failed with exit code $LASTEXITCODE." }
}

try {
    if ($ApprovalToken -ne "PROVISION-sjsg_e2e_r7_isolated-r10-synthetic") {
        Fail "Exact retained-fixture provisioning approval token is required."
    }
    if ($env:TEST_DATABASE_URL -or $env:ALLOW_DISPOSABLE_DATABASE_RESET) {
        Fail "Destructive pytest authority must remain unset."
    }
    Checked "stopped-writer precondition" { & powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $launcher -Action AssertStopped }
    Checked "DPAPI vault extension" { & $vault -Action Initialize -Scope Provisioning }
    Checked "DPAPI provisioning restore" { & $vault -Action Restore -Scope Provisioning }
    $env:DATABASE_URL = $env:SJSG_E2E_DATABASE_URL
    $env:ENVIRONMENT = "development"
    $env:FRONTEND_URL = "http://127.0.0.1:5174"
    $env:BACKEND_URL = "http://127.0.0.1:8000"
    $env:CORS_ORIGINS = "http://127.0.0.1:5174"
    $env:AUTH_SESSION_SECURITY_ENABLED = "true"
    $env:MFA_AUTHENTICATION_ENABLED = "true"
    $env:MFA_ADMIN_BOOTSTRAP_CLI_ENABLED = "false"
    $env:RESUME_STORAGE_BACKEND = "local"
    $env:CODE_EXECUTION_ENABLED = "false"
    $env:UNSAFE_LOCAL_EXECUTION_ACKNOWLEDGED = "false"
    $env:EMAIL_VERIFICATION_PUBLIC_ISSUANCE_ENABLED = "false"
    $env:EMAIL_VERIFICATION_ENFORCEMENT_ENABLED = "false"
    $env:SMTP_HOST = "127.0.0.1"
    $env:SMTP_PORT = "1"
    $env:SMTP_USERNAME = ""
    $env:SMTP_PASSWORD = ""
    $env:SMTP_FROM_EMAIL = ""

    Checked "exact migration-16 retained boundary" { & $python $provisioner postupgrade }
    Checked "deterministic synthetic R10 provisioning" { & $python $provisioner provision --handoff $handoff }
    if (-not (Test-Path -LiteralPath $handoff -PathType Leaf)) { Fail "Private provisioning handoff is missing." }
    $material = Get-Content -LiteralPath $handoff -Raw -Encoding UTF8 | ConvertFrom-Json
    foreach ($name in @(
        "SJSG_E2E_CANDIDATE_ID", "SJSG_E2E_ADMIN_ID", "SJSG_E2E_ADMIN_TOTP_SECRET", "SJSG_E2E_ADMIN_RECOVERY_CODES",
        "SJSG_E2E_EMPLOYER_ID", "SJSG_E2E_EMPLOYER_TOTP_SECRET", "SJSG_E2E_EMPLOYER_RECOVERY_CODES",
        "SJSG_E2E_EMPLOYER_ORGANIZATION_ID", "SJSG_E2E_EMPLOYER_PUBLICATION_ID"
    )) {
        $value = [string]$material.$name
        if ([string]::IsNullOrWhiteSpace($value)) { Fail "Private provisioning handoff is incomplete." }
        [Environment]::SetEnvironmentVariable($name, $value, "Process")
    }
    Checked "DPAPI synthetic identity persistence" { & $vault -Action Update -Scope E2E }
    Checked "read-only retained fixture verification" { & $python $provisioner verify }
    Write-Host "[sjsg-e2e-provision] Migration-16 synthetic R10 fixture provisioning and read-only verification PASS."
    $success = $true
    exit 0
}
catch {
    Write-Host "[sjsg-e2e-provision] ERROR: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host "[sjsg-e2e-provision] No secret value was printed and no database reset was attempted."
    exit 1
}
finally {
    if ($success) {
        Remove-Item -LiteralPath $handoff -Force -ErrorAction SilentlyContinue
        Remove-Item -LiteralPath $mfaCheckpoint -Force -ErrorAction SilentlyContinue
    } else {
        Write-Host "[sjsg-e2e-provision] Private handoff/checkpoint retained for deterministic owner-approved retry; no secret was printed."
    }
}
