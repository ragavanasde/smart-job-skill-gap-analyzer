[CmdletBinding()]
param([switch]$SkipBrowserTests)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$repoRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
$python = Join-Path $repoRoot ".venv\Scripts\python.exe"
$vault = Join-Path $PSScriptRoot "isolated-e2e-vault.ps1"
$provisioner = Join-Path $PSScriptRoot "provision_isolated_e2e.py"
$handoff = Join-Path $env:LOCALAPPDATA "SmartJobSkillGapAnalyzer\dev-secrets\isolated-enrollment-handoff.json"

function Status([string]$Message) { Write-Host "[sjsg-e2e-setup] $Message" }
function Fail([string]$Message) { throw $Message }
function Checked([string]$Label, [scriptblock]$Operation) {
    & $Operation
    if ($LASTEXITCODE -ne 0) { Fail "$Label failed with exit code $LASTEXITCODE." }
}

try {
    if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { Fail "The existing .venv Python interpreter is missing." }
    if ($env:ALLOW_DISPOSABLE_DATABASE_RESET -or $env:TEST_DATABASE_URL) { Fail "Reset authority and TEST_DATABASE_URL must be unset." }
    $env:SJSG_ISOLATED_E2E = "1"
    Checked "DPAPI vault initialization" { & $vault -Action Initialize -Scope Provisioning }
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
    Remove-Item Env:ALLOW_DISPOSABLE_DATABASE_RESET -ErrorAction SilentlyContinue
    Remove-Item Env:TEST_DATABASE_URL -ErrorAction SilentlyContinue

    Checked "isolated database creation and migrations" { & $python $provisioner databases }
    Remove-Item -LiteralPath $handoff -Force -ErrorAction SilentlyContinue
    Checked "synthetic account, MFA, and fixture provisioning" { & $python $provisioner provision --handoff $handoff }
    if (-not (Test-Path -LiteralPath $handoff -PathType Leaf)) { Fail "Private enrollment handoff was not created." }
    try {
        $material = Get-Content -LiteralPath $handoff -Raw -Encoding UTF8 | ConvertFrom-Json
        foreach ($name in @(
            "SJSG_E2E_CANDIDATE_ID", "SJSG_E2E_ADMIN_ID", "SJSG_E2E_ADMIN_TOTP_SECRET", "SJSG_E2E_ADMIN_RECOVERY_CODES",
            "SJSG_E2E_EMPLOYER_ID", "SJSG_E2E_EMPLOYER_TOTP_SECRET", "SJSG_E2E_EMPLOYER_RECOVERY_CODES",
            "SJSG_E2E_EMPLOYER_ORGANIZATION_ID", "SJSG_E2E_EMPLOYER_PUBLICATION_ID"
        )) {
            $value = [string]$material.$name
            if ([string]::IsNullOrWhiteSpace($value)) { Fail "Private enrollment handoff is incomplete." }
            [Environment]::SetEnvironmentVariable($name, $value, "Process")
        }
        Checked "DPAPI enrollment persistence" { & $vault -Action Update -Scope E2E }
    } finally {
        Remove-Item -LiteralPath $handoff -Force -ErrorAction SilentlyContinue
    }

    # A separate PowerShell process proves the persisted vault survives a new
    # CMD/PowerShell session. Values are validated there but never returned.
    Checked "independent DPAPI restore" {
        & powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File $vault -Action Restore -Scope All
    }
    Checked "read-only isolated fixture verification" { & $python $provisioner verify }
    Status "Fresh isolated databases, MFA, fixtures, and cross-session DPAPI restoration PASS."

    if (-not $SkipBrowserTests) {
        Checked "authenticated Edge R7 suite" { & "$env:ComSpec" /d /c (Join-Path $repoRoot "test-e2e.cmd") }
    }
    Status "Setup complete. The preserved legacy database and vault were not accessed or changed."
    exit 0
} catch {
    Remove-Item -LiteralPath $handoff -Force -ErrorAction SilentlyContinue
    Write-Host "[sjsg-e2e-setup] ERROR: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host "[sjsg-e2e-setup] No secret was displayed; the legacy database and vault were not modified."
    exit 1
}
