[CmdletBinding()]
param(
    [ValidateSet("Smoke", "Full")]
    [string]$Suite = "Full",
    [switch]$VerifyLauncherRestart,
    [switch]$RunStatic,
    [switch]$RunPytest,
    [switch]$ValidateBackendProfile,
    [ValidateSet("R11", "R12", "R13", "E1")]
    [string]$Fixture = "R13",
    [ValidateSet("auth-role-security.spec.ts", "navigation-accessibility.spec.ts", "candidate-workflows.spec.ts", "readiness-privacy.spec.ts", "employer-organizations.spec.ts", "employer-recruitment.spec.ts", "r11-learning-credentials.spec.ts", "r12-subscription.spec.ts", "r13-privacy-reconciliation.spec.ts", "e1-role-skill-catalog.spec.ts", "e2-employer-job.spec.ts")]
    [string]$TestFile
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$repoRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
$frontendRoot = Join-Path $repoRoot "frontend"
$python = Join-Path $repoRoot ".venv\Scripts\python.exe"
$playwrightCli = Join-Path $frontendRoot "node_modules\@playwright\test\cli.js"
$nodeExecutable = "node.exe"
$runRoot = Join-Path $env:TEMP ("sjsg-e2e-" + [Guid]::NewGuid().ToString("N"))
$browserDatabaseName = if ([string]::IsNullOrWhiteSpace($env:SJSG_E2E_DATABASE_NAME)) { "sjsg_e2e_r7_isolated" } else { $env:SJSG_E2E_DATABASE_NAME.Trim() }
if ($browserDatabaseName -notmatch '^sjsg_e2e_[a-z0-9_]+$' -or $browserDatabaseName -eq "sjsg_test_db") { Fail "Browser database name is not an approved isolated E2E identity." }
$browserDatabaseUrl = "postgresql+psycopg2://sjsg_test@127.0.0.1:55432/$browserDatabaseName"
$savedEnvironment = @{}
$secretStore = Join-Path $PSScriptRoot "isolated-e2e-vault.ps1"
$provisioner = Join-Path $PSScriptRoot "provision_isolated_e2e.py"
$r11RetainedWrapper = Join-Path $PSScriptRoot "provision-retained-e2e-r11.ps1"
$r12RetainedWrapper = Join-Path $PSScriptRoot "provision-retained-e2e-r12.ps1"
$r13RetainedWrapper = Join-Path $PSScriptRoot "provision-retained-e2e-r13.ps1"
$migrationHashVerifier = Join-Path $PSScriptRoot "verify_migration_hashes.py"
$resultRoot = Join-Path $env:LOCALAPPDATA "SmartJobSkillGapAnalyzer\e2e-results"
$resultPath = Join-Path $resultRoot "last-sanitized-result.log"
$launcherStatePath = Join-Path $env:LOCALAPPDATA "SmartJobSkillGapAnalyzer\dev-launcher-isolated-e2e\services.json"

function Write-Status([string]$message) { Write-Host "[sjsg-e2e] $message" }
function Fail([string]$message) { throw $message }

function Save-Environment([string]$name) {
    if (-not $savedEnvironment.ContainsKey($name)) {
        $savedEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, "Process")
    }
}

function Set-TemporaryEnvironment([string]$name, [string]$value) {
    Save-Environment $name
    [Environment]::SetEnvironmentVariable($name, $value, "Process")
}

function Restore-Environment {
    foreach ($name in $savedEnvironment.Keys) {
        [Environment]::SetEnvironmentVariable($name, $savedEnvironment[$name], "Process")
    }
}

function Require-Environment([string]$name) {
    if ([string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($name, "Process"))) {
        Fail "Required secret environment setting $name is missing."
    }
}

function Set-IsolatedAuthenticationFlags {
    # These are non-secret, process-scoped E2E policy flags.  They are not
    # stored in the DPAPI vault: the vault owns secrets and synthetic identity
    # material, while this runner owns the explicit authentication boundary
    # required by both the browser preflight and the launcher child.  Missing
    # values are supplied here; conflicting inherited values fail closed so a
    # stale caller cannot silently weaken MFA or session security.
    foreach ($name in @("AUTH_SESSION_SECURITY_ENABLED", "MFA_AUTHENTICATION_ENABLED")) {
        Save-Environment $name
        $current = [Environment]::GetEnvironmentVariable($name, "Process")
        if ([string]::IsNullOrWhiteSpace($current)) {
            Set-TemporaryEnvironment $name "true"
        }
        elseif ($current.Trim().ToLowerInvariant() -ne "true") {
            Fail "$name must be true for isolated browser acceptance."
        }
    }
    Write-Status "Isolated authentication policy flags PASS (session security and MFA enabled)."
}

function Enter-BackendRegressionProfile {
    # Browser acceptance deliberately enables these policy flags in the
    # parent runner. Backend pytest owns its own test profile (conftest.py
    # enables session security explicitly and leaves MFA opt-in), so browser
    # values must not cross this subprocess boundary. Clear only these two
    # non-secret flags; Restore-Environment returns caller values afterward.
    foreach ($name in @("AUTH_SESSION_SECURITY_ENABLED", "MFA_AUTHENTICATION_ENABLED")) {
        Save-Environment $name
        [Environment]::SetEnvironmentVariable($name, $null, "Process")
    }
    if ([Environment]::GetEnvironmentVariable("AUTH_SESSION_SECURITY_ENABLED", "Process") -or
        [Environment]::GetEnvironmentVariable("MFA_AUTHENTICATION_ENABLED", "Process")) {
        Fail "Backend regression profile retained browser authentication flags."
    }
    Write-Status "Backend regression profile isolated from browser authentication flags."
}

function Import-E1PrivateHandoff {
    if ($Fixture -ne "E1") { return }
    $rawPath = [Environment]::GetEnvironmentVariable("SJSG_E2E_PRIVATE_HANDOFF", "Process")
    if ([string]::IsNullOrWhiteSpace($rawPath)) {
        Fail "E1 private fixture handoff is missing. Refusing retained identity reuse."
    }
    try {
        $resolved = [System.IO.Path]::GetFullPath($rawPath)
        $tempRoot = [System.IO.Path]::GetFullPath($env:TEMP).TrimEnd('\') + '\'
        if (-not $resolved.StartsWith($tempRoot, [System.StringComparison]::OrdinalIgnoreCase) -or
            ([System.IO.Path]::GetFileName($resolved) -notmatch '^sjsg-e1-handoff-[0-9a-f]{32}\.json$')) {
            Fail "E1 private fixture handoff path is outside the approved temporary boundary."
        }
        if (-not (Test-Path -LiteralPath $resolved -PathType Leaf)) {
            Fail "E1 private fixture handoff is unavailable."
        }
        $payload = Get-Content -LiteralPath $resolved -Raw -ErrorAction Stop | ConvertFrom-Json -ErrorAction Stop
    }
    catch {
        if ($_.Exception.Message -like "E1 private fixture handoff*") { throw }
        Fail "E1 private fixture handoff is invalid."
    }
    if ([string]$payload.SJSG_E2E_DATABASE_NAME -ne $browserDatabaseName) {
        Fail "E1 private fixture handoff database identity does not match the browser database."
    }
    $bounded = @{
        "SJSG_E2E_CANDIDATE_ID" = '^[1-9]\d*$'
        "SJSG_E2E_ADMIN_ID" = '^[1-9]\d*$'
        "SJSG_E2E_EMPLOYER_ID" = '^[1-9]\d*$'
        "SJSG_E2E_ADMIN_TOTP_SECRET" = '^[A-Z2-7]{32}$'
        "SJSG_E2E_EMPLOYER_TOTP_SECRET" = '^[A-Z2-7]{32}$'
        "SJSG_E2E_EMPLOYER_ORGANIZATION_ID" = '^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[1-5][0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$'
        "SJSG_E2E_EMPLOYER_PUBLICATION_ID" = '^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[1-5][0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$'
    }
    foreach ($name in $bounded.Keys) {
        $value = [string]$payload.$name
        if ([string]::IsNullOrWhiteSpace($value) -or $value -notmatch $bounded[$name]) {
            Fail "E1 private fixture handoff field $name is invalid."
        }
        Set-TemporaryEnvironment $name $value
    }
    Write-Status "E1 private fixture handoff imported for the verified disposable database; MFA values remain redacted."
}

function Invoke-Checked([string]$label, [scriptblock]$operation) {
    & $operation
    if ($LASTEXITCODE -ne 0) { Fail "$label failed with exit code $LASTEXITCODE." }
}

function Write-ReadinessDiagnostics([string]$label) {
    $backendListener = $false
    $frontendListener = $false
    try {
        $backendListener = @(
            Get-NetTCPConnection -LocalAddress "127.0.0.1" -LocalPort 8000 -State Listen -ErrorAction Stop
        ).Count -gt 0
        $frontendListener = @(
            Get-NetTCPConnection -LocalAddress "127.0.0.1" -LocalPort 5174 -State Listen -ErrorAction Stop
        ).Count -gt 0
    }
    catch {
        # Listener inspection is diagnostic only; the launcher remains the
        # authority for process ownership and readiness.
        $backendListener = "unavailable"
        $frontendListener = "unavailable"
    }
    $statePresent = Test-Path -LiteralPath $launcherStatePath -PathType Leaf
    $logRoot = Split-Path -Parent $launcherStatePath
    $logSummary = @()
    foreach ($name in @("backend.err.log", "frontend.err.log")) {
        $path = Join-Path $logRoot $name
        if (Test-Path -LiteralPath $path -PathType Leaf) {
            $logSummary += "$name=$((Get-Item -LiteralPath $path).Length)"
        }
        else { $logSummary += "$name=missing" }
    }
    Write-Status "readiness_diagnostic label=$label launcher_state=$statePresent backend_listener=$backendListener frontend_listener=$frontendListener logs=$($logSummary -join ',')"
}

function Assert-Http([string]$uri, [string]$label) {
    try {
        $response = Invoke-WebRequest -UseBasicParsing -Uri $uri -TimeoutSec 5
        if ($response.StatusCode -ne 200) { Fail "$label returned HTTP $($response.StatusCode)." }
    }
    catch {
        Write-ReadinessDiagnostics $label
        Fail "$label is not ready at its verified loopback URL."
    }
}

function Assert-LauncherReady([string]$label) {
    if (-not (Test-Path -LiteralPath $launcherStatePath -PathType Leaf)) {
        Write-ReadinessDiagnostics $label
        Fail "$label has no launcher-owned service state after startup."
    }
    Assert-Http "http://127.0.0.1:8000/health" "$label backend"
    Assert-Http "http://127.0.0.1:5174/" "$label frontend"
}

function Start-LauncherAndWait([string]$label) {
    try {
        Invoke-Checked "Launcher start" { & "$env:ComSpec" /d /c (Join-Path $repoRoot "start-dev.cmd") }
        Assert-LauncherReady $label
    }
    catch {
        # Preserve the original fail-closed exception while exposing only
        # ownership/listener/log-size metadata for the next owner diagnosis.
        Write-ReadinessDiagnostics "$label startup failure"
        throw
    }
}

function Ensure-LauncherReady([string]$label) {
    if (Test-Path -LiteralPath $launcherStatePath -PathType Leaf) {
        Assert-LauncherReady $label
        return
    }
    # Fixture verification intentionally leaves writers stopped. Focused and
    # smoke callers therefore start the owned launcher here rather than
    # assuming a pre-existing development server.
    Start-LauncherAndWait $label
}

function Assert-Environment {
    $requiredNames = @("PGPASSWORD", "SJSG_E2E_CANDIDATE_EMAIL", "SJSG_E2E_CANDIDATE_PASSWORD")
    if ($Fixture -ne "E1") {
        $requiredNames += @(
            "SJSG_E2E_CANDIDATE_ID",
            "SJSG_E2E_ADMIN_EMAIL", "SJSG_E2E_ADMIN_PASSWORD", "SJSG_E2E_ADMIN_TOTP_SECRET", "SJSG_E2E_ADMIN_ID",
            "SJSG_E2E_EMPLOYER_EMAIL", "SJSG_E2E_EMPLOYER_PASSWORD", "SJSG_E2E_EMPLOYER_TOTP_SECRET",
            "SJSG_E2E_EMPLOYER_ID", "SJSG_E2E_EMPLOYER_ORGANIZATION_ID", "SJSG_E2E_EMPLOYER_PUBLICATION_ID"
        )
    }
    $missing = @(
        $requiredNames | Where-Object {
            [string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($_, "Process"))
        }
    )
    if ($missing.Count -gt 0) {
        Fail "Required isolated E2E settings missing: $($missing -join ', ')."
    }
    if ($env:TEST_DATABASE_URL -or $env:ALLOW_DISPOSABLE_DATABASE_RESET) {
        Fail "TEST_DATABASE_URL and ALLOW_DISPOSABLE_DATABASE_RESET must be unset during browser tests."
    }
    if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { Fail "Repository virtual environment is missing." }
    if (-not (Test-Path -LiteralPath $playwrightCli -PathType Leaf)) { Fail "Playwright is not installed in frontend/node_modules." }
    if (-not (Get-Command $nodeExecutable -ErrorAction SilentlyContinue)) { Fail "Node.js is not available for the Playwright CLI." }
    if (-not (Test-Path -LiteralPath (Join-Path $frontendRoot "node_modules\@axe-core\playwright") -PathType Container)) {
        Fail "@axe-core/playwright is not installed."
    }
}

function Assert-BrowserDatabase {
    $migrationProfile = if ($Fixture -eq "E1") { "current" } elseif ($Fixture -eq "R13") { "r13" } elseif ($Fixture -eq "R12") { "r12" } else { "r11" }
    Invoke-Checked "Disposable browser database guard" {
        & $python (Join-Path $repoRoot "scripts\dev_database_guard.py") --database-url $browserDatabaseUrl --expected-database $browserDatabaseName --migration-profile $migrationProfile
    }
    Invoke-Checked "Immutable migration hashes" { & $python $migrationHashVerifier }
    if ($Fixture -eq "E1") {
        Invoke-Checked "Current-schema E1 catalog fixture verification" { & $python (Join-Path $repoRoot "scripts\provision_catalog_browser_fixture.py") --verify }
        Write-Status "Disposable browser database identity, migration 22 and E1 fixture evidence PASS (read-only guard)."
    }
    elseif ($Fixture -eq "R13") {
        Invoke-Checked "R13 retained synthetic fixture evidence" { & $r13RetainedWrapper -Action VerifyFixture }
        Write-Status "Disposable browser database identity, migration 21 and R13 fixture evidence PASS (read-only guard)."
    }
    elseif ($Fixture -eq "R12") {
        Invoke-Checked "R12 retained synthetic fixture evidence" { & $r12RetainedWrapper -Action VerifyFixture }
        Write-Status "Disposable browser database identity, migration 18 and R12 fixture evidence PASS (read-only guard)."
    }
    else {
        Invoke-Checked "Retained synthetic fixture evidence" { & $r11RetainedWrapper -Action VerifyFixture }
        Write-Status "Disposable browser database identity, migration 17 and R11 fixture evidence PASS (read-only guard)."
    }
}

function Assert-PytestDatabase {
    Require-Environment "SJSG_PYTEST_DATABASE_URL"
    $pytestName = if ($env:SJSG_PYTEST_DATABASE_NAME) { $env:SJSG_PYTEST_DATABASE_NAME } else { "sjsg_pytest_db" }
    if ($pytestName -eq "sjsg_test_db") { Fail "test-all refuses to reset the browser-fixture database." }
    Set-TemporaryEnvironment "SJSG_PYTEST_DATABASE_NAME" $pytestName
    Invoke-Checked "Isolated pytest database guard" {
        & $python (Join-Path $repoRoot "scripts\pytest_database_guard.py")
    }
    Write-Status "Dedicated pytest database identity PASS (read-only guard before reset)."
}

function Restart-Launcher {
    foreach ($name in @(
        "JWT_SECRET_KEY", "AUTH_ABUSE_HMAC_KEY", "MFA_TOTP_ACTIVE_KEY_VERSION",
        "MFA_TOTP_KEYS", "RESUME_LOCAL_STORAGE_ROOT"
    )) { Require-Environment $name }
    Set-TemporaryEnvironment "SJSG_DEV_NO_BROWSER" "1"
    Write-Status "Ensuring services are launcher-owned before restart verification..."
    Start-LauncherAndWait "Initial launcher start"
    Write-Status "Verifying launcher-owned shutdown and restart..."
    Invoke-Checked "Launcher shutdown" { & "$env:ComSpec" /d /c (Join-Path $repoRoot "stop-dev.cmd") }
    Start-LauncherAndWait "Launcher restart"
    Write-Status "Launcher shutdown/restart and HTTP readiness PASS."
}

function Invoke-FrontendStatic {
    Push-Location $frontendRoot
    try {
        Invoke-Checked "E2E TypeScript" { & npm.cmd run typecheck:e2e }
        Invoke-Checked "Frontend lint" { & npm.cmd run lint }
        Invoke-Checked "Frontend build" { & npm.cmd run build }
    }
    finally { Pop-Location }
}

function Invoke-BackendStatic {
    Push-Location $repoRoot
    try {
        Invoke-Checked "Python compilation" { & $python -m compileall -q app tests runner scripts }
        Invoke-Checked "Application OpenAPI import" {
            & $python -c "from app.main import app; schema=app.openapi(); assert schema['info']['title']; assert '/job-submissions' in schema['paths']; print('guarded_openapi_import=PASS')"
        }
    }
    finally { Pop-Location }
}

function Invoke-BrowserSuite {
    New-Item -ItemType Directory -Path $runRoot | Out-Null
    New-Item -ItemType Directory -Path $resultRoot -Force | Out-Null
    if ($env:SJSG_E2E_DIAGNOSTIC -eq "1") {
        # Start each explicitly diagnostic run with a fresh sanitized artifact;
        # normal runs never read or modify this file.
        Set-Content -LiteralPath $resultPath -Value "" -Encoding UTF8
    }
    Set-TemporaryEnvironment "SJSG_E2E_RUN_ROOT" $runRoot
    Set-TemporaryEnvironment "SJSG_E2E_BASE_URL" "http://127.0.0.1:5174"
    Set-TemporaryEnvironment "SJSG_E2E_RESULT_PATH" $resultPath
    Set-TemporaryEnvironment "SJSG_E2E_AUTH_NAMESPACE" ([Guid]::NewGuid().ToString("N"))
    Import-E1PrivateHandoff
    Assert-BrowserAuthenticationConfiguration
    $backendOnlyNames = @(
        "DATABASE_URL", "PGPASSWORD", "JWT_SECRET_KEY", "AUTH_ABUSE_HMAC_KEY",
        "MFA_TOTP_ACTIVE_KEY_VERSION", "MFA_TOTP_KEYS", "MFA_TOTP_REVOKED_KEY_VERSIONS",
        "EMAIL_VERIFICATION_PAYLOAD_ACTIVE_KEY_VERSION", "EMAIL_VERIFICATION_PAYLOAD_KEYS",
        "SMTP_HOST", "SMTP_PORT", "SMTP_USERNAME", "SMTP_PASSWORD", "SMTP_FROM_EMAIL",
        "RESUME_STORAGE_BACKEND", "RESUME_LOCAL_STORAGE_ROOT", "RESUME_S3_ENDPOINT_URL",
        "RESUME_S3_REGION", "RESUME_S3_BUCKET", "EXECUTION_SERVICE_URL",
        "EXECUTION_SERVICE_TOKEN", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY",
        "AWS_SESSION_TOKEN", "AWS_PROFILE", "OPENAI_API_KEY", "GEMINI_API_KEY",
        "GOOGLE_API_KEY", "ANTHROPIC_API_KEY", "PAYMENT_WEBHOOK_SIGNING_KEY",
        "PAYMENT_WEBHOOK_SIGNING_KEY_ID", "PAYMENT_WEBHOOK_OFFLINE_ENABLED"
    )
    $browserSavedEnvironment = @{}
    foreach ($name in $backendOnlyNames) {
        $browserSavedEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, "Process")
        [Environment]::SetEnvironmentVariable($name, $null, "Process")
    }
    $browserExitCode = 1
    $diagnosticAll = $Fixture -eq "E1" -or ($env:SJSG_E2E_DIAGNOSTIC -eq "1" -and (($Fixture -eq "R12" -and $TestFile -eq "r12-subscription.spec.ts") -or ($Fixture -eq "R13" -and $TestFile -eq "r13-privacy-reconciliation.spec.ts")))
    $maxFailuresArgument = @("--max-failures=1")
    if ($diagnosticAll) {
        # Diagnostic mode deliberately attempts all independent R12 scenarios
        # so one locator or rendering failure cannot hide later evidence. The
        # Playwright exit code remains authoritative; normal runs stay
        # fail-fast with --max-failures=1.
        $maxFailuresArgument = @()
        Write-Status "Diagnostic mode: collecting all independent browser scenarios."
    }
    $browserFilterArguments = @()
    if ($Fixture -eq "E1") {
        $browserFilterArguments = if ($TestFile -eq "e2-employer-job.spec.ts") { @("--grep", "@e2") } else { @("--grep", "@e1") }
    }
    elseif ($Fixture -eq "R13") {
        $browserFilterArguments = @("--grep-invert", "@e1|@e2")
    }
    else {
        $browserFilterArguments = @("--grep-invert", "@r13|@e1|@e2")
    }
    Push-Location $frontendRoot
    try {
        if ($TestFile -and $Suite -eq "Smoke") {
            # Invoke the installed CLI through node.exe instead of the .cmd
            # shim.  The shim reparses %* through cmd.exe, where the retained
            # exclusion expression `@e1|@e2` is treated as a pipe and causes
            # the second branch to execute as a command.
            & $nodeExecutable $playwrightCli test "e2e/specs/$TestFile" --config=playwright.config.ts --grep "@smoke" @browserFilterArguments @maxFailuresArgument
        }
        elseif ($TestFile) {
            & $nodeExecutable $playwrightCli test "e2e/specs/$TestFile" --config=playwright.config.ts @browserFilterArguments @maxFailuresArgument
        }
        elseif ($Suite -eq "Smoke") {
            & $nodeExecutable $playwrightCli test --config=playwright.config.ts --grep "@smoke" @browserFilterArguments @maxFailuresArgument
        }
        else {
            & $nodeExecutable $playwrightCli test --config=playwright.config.ts @browserFilterArguments @maxFailuresArgument
        }
        $browserExitCode = $LASTEXITCODE
    }
    finally {
        Pop-Location
        foreach ($name in $backendOnlyNames) {
            [Environment]::SetEnvironmentVariable($name, $browserSavedEnvironment[$name], "Process")
        }
    }
    # Diagnostics are explicitly opt-in. Do not replay a stale result artifact
    # or emit a misleading fallback when a normal aggregate run disables them.
    if ($env:SJSG_E2E_DIAGNOSTIC -eq "1") {
        if (Test-Path -LiteralPath $resultPath -PathType Leaf) {
            $diagnostics = @(Get-Content -LiteralPath $resultPath | Where-Object {
                $_ -match '^\[(?:r10\.5|r11|r12|r13)-diagnostic\] (accessibility|employer_organizations|e2_employer|organizations|job_drafts|recruitment(?:_list|_detail|)?|recommendations|credentials|admin_credentials|plans|candidate_entitlement|organization_entitlement|checkout|cancel|reconcile|subscription_ui|privacy|closure|notifications|reconciliation) '
            })
            if ($diagnostics.Count -eq 0) {
                Write-Status "[r10.5-diagnostic] job_drafts diagnostics_unavailable"
            }
            else {
                foreach ($line in $diagnostics) { Write-Host $line }
            }
        }
        else {
            Write-Status "[r10.5-diagnostic] no_matching_requests"
        }
    }
    if ($browserExitCode -ne 0) { Fail "Playwright $Suite suite failed with exit code $browserExitCode." }
    Assert-LauncherReady "Post-browser launcher"
}

function Assert-BrowserAuthenticationConfiguration {
    # This is deliberately a non-consuming preflight: it validates the
    # process-scoped synthetic identity contract before Playwright opens a
    # browser, without attempting password/MFA login or changing rate limits.
    foreach ($name in @(
        "SJSG_E2E_CANDIDATE_EMAIL", "SJSG_E2E_CANDIDATE_PASSWORD",
        "SJSG_E2E_AUTH_NAMESPACE", "AUTH_SESSION_SECURITY_ENABLED",
        "MFA_AUTHENTICATION_ENABLED"
    )) { Require-Environment $name }
    if ($env:AUTH_SESSION_SECURITY_ENABLED.Trim().ToLowerInvariant() -ne "true" -or
        $env:MFA_AUTHENTICATION_ENABLED.Trim().ToLowerInvariant() -ne "true") {
        Fail "Browser authentication security settings are not enabled."
    }
    if ($env:SJSG_E2E_AUTH_NAMESPACE -notmatch '^[0-9a-f]{32}$') {
        Fail "Browser authentication namespace is invalid."
    }
    if ($Fixture -eq "E1" -and
        ($env:SJSG_E2E_FIXTURE_PROFILE -ne "E1" -or
         $browserDatabaseName -notmatch '^sjsg_e2e_catalog_[a-z0-9]+$')) {
        Fail "E1 browser authentication is not bound to the approved catalog profile."
    }
    Write-Status "Browser authentication configuration PASS (non-consuming preflight)."
}

function Invoke-PytestSuite {
    Enter-BackendRegressionProfile
    $pytestName = $env:SJSG_PYTEST_DATABASE_NAME
    Set-TemporaryEnvironment "SJSG_BROWSER_FIXTURE_DATABASE_URL" $browserDatabaseUrl
    Set-TemporaryEnvironment "TEST_DATABASE_URL" $env:SJSG_PYTEST_DATABASE_URL
    Set-TemporaryEnvironment "ALLOW_DISPOSABLE_DATABASE_RESET" "$pytestName@127.0.0.1:55432"
    Push-Location $repoRoot
    try { Invoke-Checked "Full pytest regression" { & $python -m pytest -q } }
    finally { Pop-Location }
}

function Set-EphemeralR12WebhookConfiguration {
    # The DPAPI vault intentionally stores identity, database and MFA material,
    # not a payment signing key.  Generate a disposable key only for this
    # pytest process; never persist or print it.
    $keyBytes = New-Object byte[] 32
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $rng.GetBytes($keyBytes)
        Set-TemporaryEnvironment "PAYMENT_WEBHOOK_SIGNING_KEY" ([Convert]::ToBase64String($keyBytes))
    }
    finally {
        $rng.Dispose()
        [Array]::Clear($keyBytes, 0, $keyBytes.Length)
    }
    Set-TemporaryEnvironment "PAYMENT_WEBHOOK_OFFLINE_ENABLED" "1"
    Set-TemporaryEnvironment "PAYMENT_WEBHOOK_SIGNING_KEY_ID" "r12-offline-v1"
    Write-Status "Ephemeral offline webhook signing key configured for disposable pytest only."
}

function Remove-RunRoot {
    if (-not (Test-Path -LiteralPath $runRoot)) { return }
    $resolvedTemp = [System.IO.Path]::GetFullPath($env:TEMP).TrimEnd("\") + "\"
    $resolvedRun = [System.IO.Path]::GetFullPath($runRoot)
    if (-not $resolvedRun.StartsWith($resolvedTemp, [System.StringComparison]::OrdinalIgnoreCase) -or
        [System.IO.Path]::GetFileName($resolvedRun) -notmatch '^sjsg-e2e-[0-9a-f]{32}$') {
        Fail "Refusing unsafe E2E temporary cleanup target."
    }
    for ($attempt = 1; $attempt -le 20; $attempt++) {
        Remove-Item -LiteralPath $resolvedRun -Recurse -Force -ErrorAction SilentlyContinue
        if (-not (Test-Path -LiteralPath $resolvedRun)) { return }
        Start-Sleep -Milliseconds 200
    }
    Fail "E2E temporary artifacts could not be removed."
}

try {
    if ($ValidateBackendProfile) {
        Enter-BackendRegressionProfile
        Write-Status "Backend profile contract PASS."
        exit 0
    }
    Set-TemporaryEnvironment "SJSG_ISOLATED_E2E" "1"
    Set-TemporaryEnvironment "SJSG_E2E_FIXTURE_PROFILE" $Fixture
    $selectedMigrationProfile = if ($Fixture -eq "E1") { "current" } elseif ($Fixture -eq "R13") { "r13" } elseif ($Fixture -eq "R12") { "r12" } else { "r11" }
    Set-TemporaryEnvironment "SJSG_MIGRATION_PROFILE" $selectedMigrationProfile
    $e1DatabaseOverride = $null
    $e1DatabaseUrlOverride = $null
    $e1ApplicationUrlOverride = $null
    if ($Fixture -eq "E1") {
        # The DPAPI E2E scope contains the retained R13 identity.  A catalog
        # run is explicitly allowed to use its unique current-schema database,
        # but the vault must not see that temporary value as a conflict.  Clear
        # the three dynamic bindings only for restoration, then rebind and
        # validate the exact caller-selected identity before any application
        # import or launcher start.
        Save-Environment "SJSG_E2E_DATABASE_NAME"
        Save-Environment "SJSG_E2E_DATABASE_URL"
        Save-Environment "DATABASE_URL"
        $e1DatabaseOverride = $env:SJSG_E2E_DATABASE_NAME
        $e1DatabaseUrlOverride = $env:SJSG_E2E_DATABASE_URL
        $e1ApplicationUrlOverride = $env:DATABASE_URL
        Remove-Item Env:SJSG_E2E_DATABASE_NAME -ErrorAction SilentlyContinue
        Remove-Item Env:SJSG_E2E_DATABASE_URL -ErrorAction SilentlyContinue
        Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
    }
    if ($Fixture -eq "R11" -and $TestFile -eq "r12-subscription.spec.ts") {
        Fail "R12 browser spec requires -Fixture R12."
    }
    if ($Fixture -ne "R13" -and $TestFile -eq "r13-privacy-reconciliation.spec.ts") {
        Fail "R13 browser spec requires -Fixture R13."
    }
    if ($Fixture -ne "E1" -and $TestFile -eq "e1-role-skill-catalog.spec.ts") {
        Fail "E1 catalog browser spec requires -Fixture E1 and a current-schema disposable database."
    }
    $secretScope = if ($RunPytest) { "All" } else { "E2E" }
    Invoke-Checked "DPAPI E2E restore" { & $secretStore -Action Restore -Scope $secretScope }
    if ($Fixture -eq "E1") {
        if ($e1DatabaseOverride -ne $browserDatabaseName -or
            $e1DatabaseUrlOverride -ne $browserDatabaseUrl -or
            $e1ApplicationUrlOverride -ne $browserDatabaseUrl) {
            Fail "E1 dynamic database binding changed during DPAPI restoration."
        }
        Set-TemporaryEnvironment "SJSG_E2E_DATABASE_NAME" $e1DatabaseOverride
        Set-TemporaryEnvironment "SJSG_E2E_DATABASE_URL" $e1DatabaseUrlOverride
        Set-TemporaryEnvironment "DATABASE_URL" $e1ApplicationUrlOverride
    }
    Set-IsolatedAuthenticationFlags
    Assert-Environment
    Assert-BrowserDatabase
    if ($RunPytest) { Assert-PytestDatabase }
    if ($RunStatic) {
        Invoke-BackendStatic
        Invoke-FrontendStatic
    }
    if ($VerifyLauncherRestart) {
        if ($Fixture -eq "R12") { Set-EphemeralR12WebhookConfiguration }
        Restart-Launcher
    }
    else {
        if ($Fixture -eq "R12") { Set-EphemeralR12WebhookConfiguration }
        Ensure-LauncherReady "Launcher startup"
    }
    Invoke-BrowserSuite
    if ($RunPytest) {
        Set-EphemeralR12WebhookConfiguration
        Invoke-PytestSuite
    }
    Write-Status "$Suite browser workflow PASS."
    exit 0
}
catch {
    Write-Host "[sjsg-e2e] ERROR: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host "[sjsg-e2e] No secret values were printed; no main database was accessed."
    exit 1
}
finally {
    try { Remove-RunRoot } catch { Write-Host "[sjsg-e2e] WARNING: $($_.Exception.Message)" }
    Restore-Environment
}
