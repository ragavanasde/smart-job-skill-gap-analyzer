[CmdletBinding()]
param()

# Guarded local E3 acceptance.  This command deliberately separates the
# provider-free payment runtime from optional scanner availability: scanner
# blockers are reported and make the overall gate nonzero, but never prevent
# the disposable PostgreSQL payment lifecycle from executing.
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$repoRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
$python = Join-Path $repoRoot ".venv\Scripts\python.exe"
$names = @(
    "TEST_DATABASE_URL", "ALLOW_DISPOSABLE_DATABASE_RESET", "DATABASE_URL",
    "ENVIRONMENT", "PAYMENT_PROVIDER", "RAZORPAY_TEST_MODE_ENABLED",
    "RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET",
    "RAZORPAY_PLAN_MAP", "PAYMENT_WEBHOOK_OFFLINE_ENABLED",
    "PAYMENT_WEBHOOK_SIGNING_KEY", "PAYMENT_WEBHOOK_SIGNING_KEY_ID",
    "PAYMENT_WEBHOOK_PREVIOUS_SIGNING_KEY", "PAYMENT_WEBHOOK_PREVIOUS_SIGNING_KEY_ID",
    "PAYMENT_WEBHOOK_PREVIOUS_KEY_EXPIRES_AT", "AUTH_SESSION_SECURITY_ENABLED",
    "MFA_AUTHENTICATION_ENABLED", "MFA_ADMIN_BOOTSTRAP_CLI_ENABLED",
    "PGPASSWORD", "JWT_SECRET_KEY", "AUTH_ABUSE_HMAC_KEY",
    "MFA_TOTP_ACTIVE_KEY_VERSION", "MFA_TOTP_KEYS", "MFA_TOTP_REVOKED_KEY_VERSIONS",
    "EMAIL_VERIFICATION_PAYLOAD_ACTIVE_KEY_VERSION", "EMAIL_VERIFICATION_PAYLOAD_KEYS",
    "RESUME_LOCAL_STORAGE_ROOT", "SJSG_PYTEST_DATABASE_NAME", "SJSG_PYTEST_DATABASE_URL",
    "SJSG_E2E_DATABASE_NAME", "SJSG_E2E_DATABASE_URL", "SJSG_E2E_FIXTURE_PROFILE",
    "SJSG_BROWSER_FIXTURE_DATABASE_URL", "SJSG_E2E_RUN_ROOT", "SJSG_E2E_BASE_URL",
    "SJSG_E2E_AUTH_NAMESPACE", "SJSG_E2E_DIAGNOSTIC",
    "SJSG_E2E_CANDIDATE_EMAIL", "SJSG_E2E_CANDIDATE_PASSWORD", "SJSG_E2E_CANDIDATE_ID",
    "SJSG_E2E_ADMIN_EMAIL", "SJSG_E2E_ADMIN_PASSWORD", "SJSG_E2E_ADMIN_ID",
    "SJSG_E2E_EMPLOYER_EMAIL", "SJSG_E2E_EMPLOYER_PASSWORD", "SJSG_E2E_EMPLOYER_ID",
    "SJSG_E2E_EMPLOYER_ORGANIZATION_ID", "SJSG_E2E_EMPLOYER_PUBLICATION_ID"
)
$exitCode = 1
$scannerBlocked = $false
$saved = @{}
foreach ($name in $names) {
    $saved[$name] = [Environment]::GetEnvironmentVariable($name, "Process")
}

function Invoke-Checked([string]$label, [scriptblock]$operation) {
    & $operation
    if ($LASTEXITCODE -ne 0) { throw "$label failed with exit code $LASTEXITCODE" }
}

try {
    foreach ($name in $names) {
        Remove-Item ("Env:" + $name) -ErrorAction SilentlyContinue
    }
    Push-Location $repoRoot
    try {
        Invoke-Checked "launcher shutdown" { & ".\stop-dev.cmd" }
        Invoke-Checked "DPAPI restore" {
            & ".\scripts\isolated-e2e-vault.ps1" -Action Restore -Scope All
        }

        $env:ENVIRONMENT = "development"
        $env:PAYMENT_PROVIDER = "offline"
        $env:RAZORPAY_TEST_MODE_ENABLED = "false"
        $env:PAYMENT_WEBHOOK_OFFLINE_ENABLED = "true"
        $env:PAYMENT_WEBHOOK_SIGNING_KEY_ID = "r12-offline-v1"
        $keyBytes = New-Object byte[] 32
        $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
        try {
            $rng.GetBytes($keyBytes)
            $env:PAYMENT_WEBHOOK_SIGNING_KEY = [Convert]::ToBase64String($keyBytes)
        }
        finally {
            $rng.Dispose()
            [Array]::Clear($keyBytes, 0, $keyBytes.Length)
        }
        $env:AUTH_SESSION_SECURITY_ENABLED = "true"
        $env:MFA_AUTHENTICATION_ENABLED = "true"
        $env:MFA_ADMIN_BOOTSTRAP_CLI_ENABLED = "false"

        if ([string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_URL) -or
            [string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_NAME)) {
            throw "DPAPI restore did not provide guarded disposable pytest configuration"
        }
        $expectedUrl = "postgresql+psycopg2://sjsg_test@127.0.0.1:55432/$($env:SJSG_PYTEST_DATABASE_NAME)"
        if ($env:SJSG_PYTEST_DATABASE_NAME -notmatch '^sjsg_pytest_[a-z0-9_]+$' -or
            $env:SJSG_PYTEST_DATABASE_URL -ne $expectedUrl) {
            throw "restored pytest identity is outside the disposable contract"
        }
        $env:TEST_DATABASE_URL = $env:SJSG_PYTEST_DATABASE_URL
        $env:ALLOW_DISPOSABLE_DATABASE_RESET = $env:SJSG_PYTEST_DATABASE_NAME + "@127.0.0.1:55432"

        Invoke-Checked "disposable database guard" {
            & $python "scripts\pytest_database_guard.py"
        }
        Invoke-Checked "migration hash verification" {
            & $python "scripts\verify_migration_hashes.py"
        }

        Write-Output "e3_provider_free_contracts=RUN"
        Invoke-Checked "provider-free payment contracts" {
            & $python -m pytest --noconftest -q `
                "tests\test_r13_razorpay_adapter.py" `
                "tests\test_r12_payment_webhooks.py" `
                "tests\test_performance_acceptance.py"
        }
        Write-Output "e3_provider_free_contracts=PASS"

        $scannerOutput = (& $python "scripts\dependency_audit.py" --run-scanners 2>&1 | Out-String)
        $scannerExit = $LASTEXITCODE
        Write-Output $scannerOutput.TrimEnd()
        if ($scannerExit -ne 0 -or $scannerOutput -match "=DEFERRED") {
            $scannerBlocked = $true
            Write-Output "e5_scanner_gate=BLOCKED"
        }
        else {
            Write-Output "e5_scanner_gate=PASS"
        }

        Invoke-Checked "release package contract" {
            & $python "scripts\r14c_release_gate.py"
        }
        Write-Output "e3_payment_runtime=RUN"
        Invoke-Checked "disposable payment lifecycle" {
            & $python -m pytest -q `
                "tests\test_r12_subscription_commands.py" `
                "tests\test_r12_webhook_lifecycle.py" `
                "tests\test_r12_payment_webhooks.py"
        }
        Write-Output "e3_payment_runtime=PASS"
        if ($scannerBlocked) {
            Write-Output "e3_e5_acceptance=BLOCKED; reason=mandatory vulnerability/license scanners unavailable or deferred"
            $exitCode = 2
        }
        else {
            Write-Output "e3_e5_acceptance=PASS"
            $exitCode = 0
        }
    }
    finally {
        Pop-Location
    }
}
catch {
    $exitCode = 1
    [Console]::Error.WriteLine("e3_payment_acceptance=FAIL; reason=$($_.Exception.Message)")
}
finally {
    foreach ($name in $names) {
        $value = $saved[$name]
        if ($null -eq $value) {
            Remove-Item ("Env:" + $name) -ErrorAction SilentlyContinue
        }
        else {
            [Environment]::SetEnvironmentVariable($name, $value, "Process")
        }
    }
    try {
        & (Join-Path $repoRoot "stop-dev.cmd") | Out-Null
        if ($LASTEXITCODE -ne 0) {
            $exitCode = 1
            [Console]::Error.WriteLine("e3_launcher_shutdown=FAIL")
        }
    }
    catch {
        $exitCode = 1
        [Console]::Error.WriteLine("e3_launcher_shutdown=FAIL")
    }
}
exit $exitCode
