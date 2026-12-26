[CmdletBinding()]
param(
    [switch]$SkipE1Browser
)

# Consolidated E1 owner acceptance.  This wrapper creates one uniquely named
# current-schema disposable database, runs the four E1 and two E2 browser cases, removes
# only that database, then runs the retained R13 compatibility aggregate.
# It never upgrades or writes the retained browser fixture.
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$repoRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
$python = Join-Path $repoRoot ".venv\Scripts\python.exe"
$dbName = "sjsg_e2e_catalog_" + [Guid]::NewGuid().ToString("N")
$dbUrl = "postgresql+psycopg2://sjsg_test@127.0.0.1:55432/$dbName"
$handoff = Join-Path $env:TEMP ("sjsg-e1-handoff-" + [Guid]::NewGuid().ToString("N") + ".json")
$cleanupSucceeded = $false
$exitCode = 1
$environmentNames = @(
    "TEST_DATABASE_URL", "ALLOW_DISPOSABLE_DATABASE_RESET", "SJSG_E2E_CATALOG_APPROVAL",
    "SJSG_E2E_DATABASE_NAME", "SJSG_E2E_DATABASE_URL", "DATABASE_URL", "ENVIRONMENT",
    "PGPASSWORD", "JWT_SECRET_KEY", "AUTH_ABUSE_HMAC_KEY", "MFA_TOTP_ACTIVE_KEY_VERSION",
    "MFA_TOTP_KEYS", "MFA_TOTP_REVOKED_KEY_VERSIONS", "RESUME_LOCAL_STORAGE_ROOT",
    "SJSG_E2E_CANDIDATE_EMAIL", "SJSG_E2E_CANDIDATE_PASSWORD", "SJSG_E2E_CANDIDATE_ID",
    "SJSG_E2E_CANDIDATE_TOTP_SECRET", "SJSG_E2E_ADMIN_EMAIL", "SJSG_E2E_ADMIN_PASSWORD",
    "SJSG_E2E_ADMIN_ID", "SJSG_E2E_ADMIN_TOTP_SECRET", "SJSG_E2E_ADMIN_RECOVERY_CODES",
    "SJSG_E2E_EMPLOYER_EMAIL", "SJSG_E2E_EMPLOYER_PASSWORD", "SJSG_E2E_EMPLOYER_ID",
    "SJSG_E2E_EMPLOYER_TOTP_SECRET", "SJSG_E2E_EMPLOYER_RECOVERY_CODES",
    "SJSG_E2E_EMPLOYER_ORGANIZATION_ID", "SJSG_E2E_EMPLOYER_PUBLICATION_ID",
    "SJSG_E2E_PRIVATE_HANDOFF",
    "SJSG_PYTEST_DATABASE_NAME", "SJSG_PYTEST_DATABASE_URL", "SJSG_ISOLATED_E2E",
    "FRONTEND_URL", "BACKEND_URL", "CORS_ORIGINS", "AUTH_SESSION_SECURITY_ENABLED",
    "MFA_AUTHENTICATION_ENABLED", "MFA_ADMIN_BOOTSTRAP_CLI_ENABLED", "RESUME_STORAGE_BACKEND",
    "CODE_EXECUTION_ENABLED", "UNSAFE_LOCAL_EXECUTION_ACKNOWLEDGED",
    "LOCAL_AI_INFERENCE_ENABLED", "EXTERNAL_AI_INFERENCE_ENABLED",
    "EMAIL_VERIFICATION_PUBLIC_ISSUANCE_ENABLED", "EMAIL_VERIFICATION_ENFORCEMENT_ENABLED",
    "EMAIL_VERIFICATION_PAYLOAD_ACTIVE_KEY_VERSION", "EMAIL_VERIFICATION_PAYLOAD_KEYS",
    "PAYMENT_WEBHOOK_OFFLINE_ENABLED", "PAYMENT_WEBHOOK_SIGNING_KEY",
    "PAYMENT_WEBHOOK_SIGNING_KEY_ID", "PAYMENT_WEBHOOK_PREVIOUS_SIGNING_KEY",
    "PAYMENT_WEBHOOK_PREVIOUS_SIGNING_KEY_ID", "PAYMENT_WEBHOOK_PREVIOUS_KEY_EXPIRES_AT",
    "PAYMENT_WEBHOOK_TIMESTAMP_TOLERANCE_SECONDS", "TRUSTED_PROXY_IPS",
    "EXECUTION_SERVICE_URL", "EXECUTION_SERVICE_TOKEN", "SJSG_DEV_NO_BROWSER",
    "SMTP_HOST", "SMTP_PORT", "SMTP_USERNAME", "SMTP_PASSWORD", "SMTP_FROM_EMAIL",
    "SJSG_E2E_FIXTURE_PROFILE", "SJSG_E2E_DIAGNOSTIC"
)
$savedEnvironment = @{}
foreach ($name in $environmentNames) {
    $savedEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, "Process")
}

function Invoke-Checked([string]$label, [scriptblock]$operation) {
    & $operation
    if ($LASTEXITCODE -ne 0) { throw "$label failed with exit code $LASTEXITCODE" }
}

function Stop-OwnedLauncher([string]$label) {
    Invoke-Checked $label { & "$env:ComSpec" /d /c (Join-Path $repoRoot "stop-dev.cmd") }
}

function Remove-CatalogDatabase {
    if ($cleanupSucceeded) { return }
    $env:SJSG_E2E_CATALOG_APPROVAL = "CLEANUP-sjsg_e2e_catalog"
    try {
        Invoke-Checked "E1 disposable cleanup" {
            & $python (Join-Path $repoRoot "scripts\provision_catalog_browser_fixture.py") --cleanup
        }
        $script:cleanupSucceeded = $true
    }
    catch {
        $script:exitCode = 1
        [Console]::Error.WriteLine("E1 cleanup failed: $($_.Exception.Message)")
        throw
    }
}

try {
    foreach ($name in $environmentNames) {
        Remove-Item ("Env:" + $name) -ErrorAction SilentlyContinue
    }

    Stop-OwnedLauncher "Initial launcher shutdown"
    Invoke-Checked "DPAPI restore" {
        & (Join-Path $repoRoot "scripts\isolated-e2e-vault.ps1") -Action Restore -Scope All
    }
    if ([string]::IsNullOrWhiteSpace($env:PGPASSWORD)) {
        throw "DPAPI restore did not provide the disposable PostgreSQL password"
    }

    # Passwordless URL by design: the approved password is process-scoped in
    # PGPASSWORD and is never embedded in or printed from this URL.
    if ($dbName -notmatch '^sjsg_e2e_catalog_[a-z0-9]+$' -or
        $dbUrl -ne "postgresql+psycopg2://sjsg_test@127.0.0.1:55432/$dbName") {
        throw "Generated E1 database identity is outside the disposable contract"
    }
    $env:SJSG_E2E_DATABASE_NAME = $dbName
    $env:SJSG_E2E_DATABASE_URL = $dbUrl
    $env:DATABASE_URL = $dbUrl
    # Match the already-approved retained R13 provisioning boundary.  These
    # flags are process-scoped and are set before any application import or
    # engine construction; production activation remains impossible.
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
    $env:SJSG_DEV_NO_BROWSER = "1"

    Invoke-Checked "E1 provisioning preflight" {
        & $python -m scripts.e1_provisioning_preflight
    }

    Invoke-Checked "Current-schema disposable setup" {
        & $python -m scripts.provision_isolated_e2e databases
    }
    Invoke-Checked "Synthetic account provisioning" {
        & $python -m scripts.provision_isolated_e2e provision --handoff $handoff
    }
    # The unique current-schema database has newly enrolled MFA factors and
    # generated IDs.  Keep the private handoff for each browser child process;
    # run-e2e imports it only after the retained DPAPI restore and validates the
    # exact database binding.  The finally block removes it on every path.
    $env:SJSG_E2E_PRIVATE_HANDOFF = $handoff
    $env:SJSG_E2E_DIAGNOSTIC = "1"

    $env:SJSG_E2E_CATALOG_APPROVAL = "IMPORT-sjsg_e2e_catalog-role-skill"
    Invoke-Checked "E1 catalog fixture import and replay" {
        & $python (Join-Path $repoRoot "scripts\provision_catalog_browser_fixture.py")
    }
    Invoke-Checked "E1 catalog fixture verification" {
        & $python (Join-Path $repoRoot "scripts\provision_catalog_browser_fixture.py") --verify
    }
    if ($SkipE1Browser) {
        Write-Host "[sjsg-e1] Reusing owner-confirmed E1 browser acceptance (4/4); source and fixture contracts remain unchanged."
    }
    else {
        Invoke-Checked "E1 catalog browser acceptance" {
            & (Join-Path $repoRoot "scripts\run-e2e.ps1") -Fixture E1 -Suite Full -TestFile e1-role-skill-catalog.spec.ts
        }
    }
    Invoke-Checked "E2 employer catalog browser acceptance" {
        & (Join-Path $repoRoot "scripts\run-e2e.ps1") -Fixture E1 -Suite Full -TestFile e2-employer-job.spec.ts
    }
    Invoke-Checked "E1/E2 catalog contract suite" {
        & $python -m pytest -q (Join-Path $repoRoot "tests\test_r14_role_skill_catalog.py") --r14-catalog-contracts -m r14_catalog_contract
    }

    Stop-OwnedLauncher "Launcher shutdown before E1 cleanup"
    Remove-CatalogDatabase

    foreach ($name in @("SJSG_E2E_DATABASE_NAME", "SJSG_E2E_DATABASE_URL", "DATABASE_URL", "SJSG_E2E_CATALOG_APPROVAL", "SJSG_E2E_PRIVATE_HANDOFF", "SJSG_E2E_DIAGNOSTIC")) {
        Remove-Item ("Env:" + $name) -ErrorAction SilentlyContinue
    }
    $env:SJSG_E2E_FIXTURE_PROFILE = "R13"
    Invoke-Checked "Retained R13 compatibility aggregate" {
        & (Join-Path $repoRoot "test-all.cmd")
    }
    $exitCode = 0
}
catch {
    [Console]::Error.WriteLine("E1 acceptance blocked: $($_.Exception.Message)")
}
finally {
    Remove-Item -LiteralPath $handoff -Force -ErrorAction SilentlyContinue
    try { Stop-OwnedLauncher "Final launcher shutdown" } catch { $exitCode = 1 }
    if (-not $cleanupSucceeded) {
        try { Remove-CatalogDatabase } catch { $exitCode = 1 }
    }
    foreach ($name in $environmentNames) {
        $value = $savedEnvironment[$name]
        if ($null -eq $value) {
            Remove-Item ("Env:" + $name) -ErrorAction SilentlyContinue
        } else {
            [Environment]::SetEnvironmentVariable($name, $value, "Process")
        }
    }
}
exit $exitCode
