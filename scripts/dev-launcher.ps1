[CmdletBinding()]
param(
    [ValidateSet("Start", "Stop", "Validate", "AssertStopped")]
    [string]$Action = "Start"
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$script:Utf8 = New-Object System.Text.UTF8Encoding($false)
[Console]::OutputEncoding = $script:Utf8
$OutputEncoding = $script:Utf8

$script:RepoRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
$script:StateRoot = Join-Path $env:LOCALAPPDATA "SmartJobSkillGapAnalyzer\dev-launcher-isolated-e2e"
$script:StatePath = Join-Path $script:StateRoot "services.json"
$script:StateSchema = 3
$script:ContainerName = "sjsg-test-postgres"
$script:ContainerImage = "postgres:15.5-alpine"
$script:IsolatedE2E = $true
$script:DatabaseName = if ([string]::IsNullOrWhiteSpace($env:SJSG_E2E_DATABASE_NAME)) { "sjsg_e2e_r7_isolated" } else { $env:SJSG_E2E_DATABASE_NAME.Trim() }
if ($script:DatabaseName -notmatch '^sjsg_e2e_[a-z0-9_]+$' -or $script:DatabaseName -eq "sjsg_test_db") {
    throw "The launcher database name is not an approved isolated E2E identity."
}
$script:DatabaseUrl = "postgresql+psycopg2://sjsg_test@127.0.0.1:55432/$($script:DatabaseName)"
$script:DatabaseGuardPath = Join-Path $PSScriptRoot "dev_database_guard.py"
$script:ProcessGuardPath = Join-Path $PSScriptRoot "dev_process_guard.py"
$script:SecretStorePath = Join-Path $PSScriptRoot "isolated-e2e-vault.ps1"

function Write-Status([string]$Message) { Write-Host "[sjsg-dev] $Message" }
function Fail([string]$Message) { throw $Message }

function Get-PythonPath {
    $candidates = @(
        (Join-Path $script:RepoRoot ".venv\Scripts\python.exe"),
        (Join-Path $script:RepoRoot "venv\Scripts\python.exe")
    )
    if ($env:VIRTUAL_ENV) { $candidates += Join-Path $env:VIRTUAL_ENV "Scripts\python.exe" }
    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate -PathType Leaf) {
            return [System.IO.Path]::GetFullPath($candidate)
        }
    }
    Fail "No existing Python virtual environment was found (.venv, venv, or VIRTUAL_ENV)."
}

function ConvertTo-NativeArgument([string]$Value) {
    if ($Value -notmatch '[\s"]') { return $Value }
    return '"' + ($Value -replace '(\\*)"', '$1$1\"' -replace '(\\+)$', '$1$1') + '"'
}

function Join-NativeArguments([string[]]$Values) {
    return (($Values | ForEach-Object { ConvertTo-NativeArgument $_ }) -join " ")
}

function Get-ListenerPid([int]$Port) {
    # Get-NetTCPConnection relies on a CIM provider that can deny ordinary
    # users on otherwise valid Windows installations. netstat is available
    # on every supported Windows release and exposes the owning PID directly.
    $listenerRows = @()
    foreach ($line in @(& "$env:SystemRoot\System32\netstat.exe" -ano -p TCP)) {
        if ($line -match '^\s*TCP\s+(\S+)\s+\S+\s+LISTENING\s+(\d+)\s*$') {
            $endpoint = $Matches[1]
            $candidatePort = $endpoint.Substring($endpoint.LastIndexOf(":") + 1)
            if ($candidatePort -eq [string]$Port) {
                $listenerRows += [pscustomobject]@{ Endpoint = $endpoint; Pid = [int]$Matches[2] }
            }
        }
    }
    $listenerRows = @($listenerRows | Sort-Object Endpoint, Pid -Unique)
    if ($listenerRows.Count -gt 1) { Fail "More than one listener was found on port $Port." }
    if ($listenerRows.Count -eq 1) {
        if ($listenerRows[0].Endpoint -ne "127.0.0.1:$Port") {
            Fail "Port $Port is bound to '$($listenerRows[0].Endpoint)', not required loopback 127.0.0.1."
        }
        return [int]$listenerRows[0].Pid
    }
    return $null
}

function Invoke-ProcessGuard([string[]]$Arguments, [switch]$AllowMissing) {
    $python = Get-PythonPath
    $output = @(& $python $script:ProcessGuardPath @Arguments 2>&1)
    $exitCode = $LASTEXITCODE
    if ($exitCode -eq 0) { return ($output -join "`n") }
    if ($AllowMissing -and $exitCode -eq 2) { return $null }
    Fail "Windows process identity inspection failed (exit $exitCode): $(($output -join ' ') -replace '[\r\n]+', ' ')"
}

function Get-ProcessIdentity([int]$ProcessId) {
    if ($ProcessId -le 0) { return $null }
    $json = Invoke-ProcessGuard -Arguments @("identity", "--pid", [string]$ProcessId) -AllowMissing
    if ([string]::IsNullOrWhiteSpace($json)) { return $null }
    return $json | ConvertFrom-Json
}

function Test-Identity([object]$Expected) {
    if ($null -eq $Expected -or [int]$Expected.Pid -le 0) { return $false }
    $actual = Get-ProcessIdentity -ProcessId ([int]$Expected.Pid)
    if ($null -eq $actual) { return $false }
    return [string]$actual.created_ticks -eq [string]$Expected.StartedTicks -and
        [string]$actual.path -eq [string]$Expected.Path
}

function New-Identity([int]$ProcessId) {
    $identity = Get-ProcessIdentity -ProcessId $ProcessId
    if ($null -eq $identity) { Fail "Process $ProcessId exited before its identity could be recorded." }
    return [ordered]@{
        Pid = [int]$identity.pid
        StartedTicks = [string]$identity.created_ticks
        Path = [string]$identity.path
    }
}

function Test-DescendantOrSelf([int]$RootPid, [int]$CandidatePid) {
    if ($RootPid -eq $CandidatePid) { return $true }
    $output = @(& (Get-PythonPath) $script:ProcessGuardPath is-descendant `
        --root-pid $RootPid --candidate-pid $CandidatePid 2>&1)
    if ($LASTEXITCODE -eq 0 -and ($output -join "").Trim() -eq "true") { return $true }
    if ($LASTEXITCODE -eq 3) { return $false }
    Fail "Windows process ancestry inspection failed (exit $LASTEXITCODE)."
}

function Get-DescendantPids([int]$RootPid) {
    $json = Invoke-ProcessGuard -Arguments @("tree", "--root-pid", [string]$RootPid)
    $tree = $json | ConvertFrom-Json
    return @($tree.descendants | ForEach-Object { [int]$_ })
}

function Get-SavedState {
    if (-not (Test-Path -LiteralPath $script:StatePath -PathType Leaf)) { return $null }
    try { return Get-Content -LiteralPath $script:StatePath -Raw -Encoding UTF8 | ConvertFrom-Json }
    catch { Fail "Launcher state is unreadable: $script:StatePath. Confirm ports are free before removing it." }
}

function Save-State([object]$State) {
    New-Item -ItemType Directory -Path $script:StateRoot -Force | Out-Null
    $temporary = "$($script:StatePath).$PID.tmp"
    try {
        $json = $State | ConvertTo-Json -Depth 8
        [System.IO.File]::WriteAllText($temporary, $json, $script:Utf8)
        Move-Item -LiteralPath $temporary -Destination $script:StatePath -Force
    }
    finally { Remove-Item -LiteralPath $temporary -Force -ErrorAction SilentlyContinue }
}

function Assert-ServiceImage([ValidateSet("Backend", "Frontend")][string]$Kind, [object]$Identity) {
    $fileName = [System.IO.Path]::GetFileName([string]$Identity.Path)
    if ($Kind -eq "Backend" -and $fileName -notin @("python.exe", "pythonw.exe")) {
        Fail "Backend listener PID $($Identity.Pid) is not a Python process."
    }
    if ($Kind -eq "Frontend" -and $fileName -ne "node.exe") {
        Fail "Frontend listener PID $($Identity.Pid) is not a Node process."
    }
}

function New-ServiceRecord(
    [ValidateSet("Backend", "Frontend")][string]$Kind,
    [int]$Port,
    [object]$RootIdentity
) {
    $listenerPid = Get-ListenerPid -Port $Port
    if (-not $listenerPid) { Fail "$Kind has no listener on port $Port after readiness." }
    if (-not (Test-DescendantOrSelf -RootPid ([int]$RootIdentity.Pid) -CandidatePid $listenerPid)) {
        Fail "$Kind listener PID $listenerPid is not in launcher root PID $($RootIdentity.Pid)'s process tree."
    }
    $listenerIdentity = New-Identity -ProcessId $listenerPid
    Assert-ServiceImage -Kind $Kind -Identity $listenerIdentity
    return [ordered]@{
        Kind = $Kind
        Port = $Port
        Root = $RootIdentity
        Listener = $listenerIdentity
    }
}

function Test-ServiceRecord([object]$Record, [switch]$Quiet) {
    if ($null -eq $Record -or $null -eq $Record.Root -or $null -eq $Record.Listener) { return $false }
    $listenerPid = Get-ListenerPid -Port ([int]$Record.Port)
    if ($listenerPid -ne [int]$Record.Listener.Pid -or -not (Test-Identity $Record.Listener)) { return $false }
    try { Assert-ServiceImage -Kind ([string]$Record.Kind) -Identity $Record.Listener }
    catch { if ($Quiet) { return $false }; throw }
    if (Test-Identity $Record.Root) {
        return Test-DescendantOrSelf -RootPid ([int]$Record.Root.Pid) -CandidatePid $listenerPid
    }
    # A root wrapper can exit after spawning. Exact listener identity still
    # prevents PID-reuse mistakes and permits safe reuse/shutdown.
    return $true
}

function Stop-VerifiedTree([object]$RootIdentity) {
    if (-not (Test-Identity $RootIdentity)) { return }
    $descendants = @(Get-DescendantPids -RootPid ([int]$RootIdentity.Pid))
    [array]::Reverse($descendants)
    foreach ($processId in $descendants) {
        $process = Get-Process -Id $processId -ErrorAction SilentlyContinue
        if ($null -ne $process) { Stop-Process -Id $processId -Force -ErrorAction SilentlyContinue }
    }
    if (Test-Identity $RootIdentity) {
        Stop-Process -Id ([int]$RootIdentity.Pid) -Force -ErrorAction SilentlyContinue
    }
}

function Stop-StartedService(
    [object]$RootIdentity,
    [ValidateSet("Backend", "Frontend")][string]$Kind,
    [int]$Port
) {
    if ($null -eq $RootIdentity) { return }
    if (Test-Identity $RootIdentity) {
        Stop-VerifiedTree $RootIdentity
        return
    }
    # A Windows launcher stub may have exited. Clean up its listener only when
    # the current TCP owner is still provably its child and has the right image.
    $listenerPid = Get-ListenerPid -Port $Port
    if ($listenerPid -and (Test-DescendantOrSelf -RootPid ([int]$RootIdentity.Pid) -CandidatePid $listenerPid)) {
        $listenerIdentity = New-Identity $listenerPid
        Assert-ServiceImage -Kind $Kind -Identity $listenerIdentity
        Stop-VerifiedTree $listenerIdentity
    }
}

function Stop-ServiceRecord([object]$Record) {
    if ($null -eq $Record) { return $true }
    $port = [int]$Record.Port
    $portPid = Get-ListenerPid -Port $port
    if ($portPid -and $portPid -ne [int]$Record.Listener.Pid) {
        Write-Status "$($Record.Kind) port $port now belongs to unrelated PID $portPid; leaving it untouched."
        return $false
    }
    if (Test-Identity $Record.Root) {
        if ($portPid -and -not (Test-ServiceRecord -Record $Record -Quiet)) { return $false }
        Stop-VerifiedTree -RootIdentity $Record.Root
    }
    elseif ($portPid -and (Test-Identity $Record.Listener)) {
        Stop-VerifiedTree -RootIdentity $Record.Listener
    }
    elseif ($portPid) { return $false }
    for ($attempt = 1; $attempt -le 20; $attempt++) {
        if (-not (Get-ListenerPid -Port $port)) { Write-Status "$($Record.Kind) stopped."; return $true }
        Start-Sleep -Milliseconds 250
    }
    return $false
}

function Assert-OfflineLayout([switch]$SecretSelfTest) {
    $required = @(
        "AGENTS.md", "app\main.py", "app\db\migrations\runner.py",
        "frontend\package.json", "frontend\node_modules\vite\bin\vite.js",
        "scripts\dev_database_guard.py", "scripts\dev_process_guard.py",
        "scripts\isolated-e2e-vault.ps1", "setup-e2e-environment.cmd", "start-dev.cmd", "stop-dev.cmd"
    )
    foreach ($relativePath in $required) {
        if (-not (Test-Path -LiteralPath (Join-Path $script:RepoRoot $relativePath))) {
            Fail "Required existing file is missing: $relativePath"
        }
    }
    $python = Get-PythonPath
    $validationDatabase = if ($script:IsolatedE2E) { $script:DatabaseName } else { "sjsg_e2e_static_validation" }
    $validationUrl = "postgresql+psycopg2://sjsg_test@127.0.0.1:55432/$validationDatabase"
    $validationOutput = @(& $python $script:DatabaseGuardPath --validate-only `
        --database-url $validationUrl --expected-database $validationDatabase --transport-marker "cmd-powershell-python transport")
    if ($LASTEXITCODE -ne 0 -or $validationOutput -notcontains "database_guard_transport=PASS") {
        Fail "The nonconnecting CMD-to-PowerShell-to-Python database-guard validation failed."
    }
    $ownIdentity = Get-ProcessIdentity -ProcessId $PID
    if ($null -eq $ownIdentity) { Fail "The Windows process identity helper failed its self-check." }
    if ($SecretSelfTest) { & $script:SecretStorePath -Action SelfTest }
    Write-Status "Offline launcher validation PASS. Docker and PostgreSQL were not accessed."
}

function Assert-RequiredSecurityEnvironment {
    foreach ($name in @("PGPASSWORD", "JWT_SECRET_KEY", "AUTH_ABUSE_HMAC_KEY", "MFA_TOTP_ACTIVE_KEY_VERSION", "MFA_TOTP_KEYS")) {
        if ([string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($name, "Process"))) {
            Fail "Required existing setting $name is missing. Restore it in this CMD session; the launcher never generates secrets."
        }
    }
    if ($env:ALLOW_DISPOSABLE_DATABASE_RESET) { Fail "ALLOW_DISPOSABLE_DATABASE_RESET must remain unset." }
    if ([string]::IsNullOrWhiteSpace($env:RESUME_LOCAL_STORAGE_ROOT)) { Fail "RESUME_LOCAL_STORAGE_ROOT is missing." }
    $resumeRoot = [System.IO.Path]::GetFullPath($env:RESUME_LOCAL_STORAGE_ROOT)
    if ($resumeRoot.StartsWith($script:RepoRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
        Fail "RESUME_LOCAL_STORAGE_ROOT must remain outside the repository."
    }
    if (-not (Test-Path -LiteralPath $resumeRoot -PathType Container)) { Fail "Isolated resume storage does not exist: $resumeRoot" }
    $frontendEnvironment = Join-Path $script:RepoRoot "frontend\.env"
    if (-not (Test-Path -LiteralPath $frontendEnvironment -PathType Leaf)) {
        Fail "frontend\.env is missing."
    }
    $frontendLines = @(Get-Content -LiteralPath $frontendEnvironment | Where-Object { $_.Trim() -and -not $_.Trim().StartsWith("#") })
    if ($frontendLines.Count -ne 1 -or $frontendLines[0].Trim() -ne "VITE_API_URL=http://127.0.0.1:8000") {
        Fail "frontend\.env must contain only VITE_API_URL=http://127.0.0.1:8000."
    }
}

function Set-SafeBackendEnvironment {
    $env:DATABASE_URL = $script:DatabaseUrl
    $env:ENVIRONMENT = "development"
    $env:SJSG_ISOLATED_E2E = "1"
    $env:FRONTEND_URL = "http://127.0.0.1:5174"
    $env:BACKEND_URL = "http://127.0.0.1:8000"
    $env:CORS_ORIGINS = "http://127.0.0.1:5174"
    $env:AUTH_SESSION_SECURITY_ENABLED = "true"
    $env:MFA_AUTHENTICATION_ENABLED = "true"
    $env:MFA_ADMIN_BOOTSTRAP_CLI_ENABLED = "false"
    $env:RESUME_STORAGE_BACKEND = "local"
    $env:CODE_EXECUTION_ENABLED = "false"
    $env:UNSAFE_LOCAL_EXECUTION_ACKNOWLEDGED = "false"
    $env:EXECUTION_SERVICE_URL = ""
    $env:EXECUTION_SERVICE_TOKEN = ""
    Remove-Item Env:LOCAL_AI_INFERENCE_ENABLED -ErrorAction SilentlyContinue
    Remove-Item Env:EXTERNAL_AI_INFERENCE_ENABLED -ErrorAction SilentlyContinue
    $env:EMAIL_VERIFICATION_PUBLIC_ISSUANCE_ENABLED = "false"
    $env:EMAIL_VERIFICATION_ENFORCEMENT_ENABLED = "false"
    $env:SMTP_HOST = "127.0.0.1"
    $env:SMTP_PORT = "1"
    $env:SMTP_USERNAME = ""
    $env:SMTP_PASSWORD = ""
    $env:SMTP_FROM_EMAIL = ""
    Remove-Item Env:ALLOW_DISPOSABLE_DATABASE_RESET -ErrorAction SilentlyContinue
    Remove-Item Env:TEST_DATABASE_URL -ErrorAction SilentlyContinue
    # Browser-test credentials belong only to the Playwright worker. They are
    # never configuration inputs for FastAPI or Vite and must not be inherited
    # by either long-running service.
    foreach ($name in @(
        "SJSG_E2E_CANDIDATE_EMAIL", "SJSG_E2E_CANDIDATE_PASSWORD",
        "SJSG_E2E_CANDIDATE_TOTP_SECRET", "SJSG_E2E_CANDIDATE_ID",
        "SJSG_E2E_ADMIN_EMAIL", "SJSG_E2E_ADMIN_PASSWORD",
        "SJSG_E2E_ADMIN_TOTP_SECRET", "SJSG_E2E_ADMIN_ID",
        "SJSG_E2E_RUN_ROOT", "SJSG_E2E_BASE_URL", "SJSG_E2E_BROWSER_PATH",
        "SJSG_PYTEST_DATABASE_URL", "SJSG_PYTEST_DATABASE_NAME",
        "SJSG_BROWSER_FIXTURE_DATABASE_URL"
    )) { Remove-Item "Env:$name" -ErrorAction SilentlyContinue }
}

function Assert-DisposableContainer {
    if ($null -eq (Get-Command docker.exe -ErrorAction SilentlyContinue)) { Fail "Docker CLI was not found on PATH." }
    # Avoid Go-template arguments here. Windows PowerShell 5.1 can strip
    # embedded quotes while invoking Docker, turning a valid template into a
    # parser error. The exit code is sufficient for the daemon probe.
    & docker.exe info *> $null
    if ($LASTEXITCODE -ne 0) { Fail "Docker Desktop is unavailable." }
    $inspectOutput = @(& docker.exe inspect --type container $script:ContainerName 2>&1)
    if ($LASTEXITCODE -ne 0) { Fail "Existing container '$script:ContainerName' was not found." }
    try { $inspection = @($inspectOutput | ConvertFrom-Json) }
    catch { Fail "Disposable container inspection returned invalid JSON." }
    if ($inspection.Count -ne 1) { Fail "Disposable container inspection returned an unexpected object count." }
    $item = $inspection[0]
    $image = [string]$item.Config.Image
    if ($image -ne $script:ContainerImage) { Fail "Container image mismatch: expected $script:ContainerImage, found $image." }
    $port = (& docker.exe port $script:ContainerName "5432/tcp").Trim()
    if ($port -ne "127.0.0.1:55432") { Fail "Container port mismatch: expected 127.0.0.1:55432 -> 5432/tcp, found '$port'." }
    if (-not [bool]$item.State.Running) {
        Write-Status "Starting existing disposable PostgreSQL container..."
        & docker.exe start $script:ContainerName *> $null
        if ($LASTEXITCODE -ne 0) { Fail "Docker could not start $script:ContainerName." }
    }
    Write-Status "Disposable container identity PASS."
}

function Assert-DatabaseAndMigrations([string]$PythonPath) {
    New-Item -ItemType Directory -Path $script:StateRoot -Force | Out-Null
    $lastOutput = @()
    for ($attempt = 1; $attempt -le 20; $attempt++) {
        $profile = if ([string]::IsNullOrWhiteSpace($env:SJSG_MIGRATION_PROFILE)) { "current" } else { $env:SJSG_MIGRATION_PROFILE }
        if ($profile -notin @("current", "r13", "r13_2", "r13_1", "r12", "r11")) { Fail "Unsupported migration profile '$profile'." }
        $lastOutput = @(& $PythonPath $script:DatabaseGuardPath --database-url $script:DatabaseUrl --expected-database $script:DatabaseName --migration-profile $profile)
        if ($LASTEXITCODE -eq 0) {
            Write-Status "Database identity and migration profile '$profile' PASS (read-only)."
            return
        }
        if ($attempt -lt 20) { Start-Sleep -Seconds 1 }
    }
    Write-Host "[sjsg-dev] Sanitized database guard diagnostics:"
    foreach ($line in $lastOutput) { Write-Host "[sjsg-dev] $line" }
    Fail "Disposable database identity or migration verification failed. No migration was run."
}

function Write-SanitizedStartupDiagnostics([string]$Name, [string[]]$Paths) {
    $lines = @()
    foreach ($path in $Paths) {
        if (Test-Path -LiteralPath $path -PathType Leaf) {
            $lines += "--- $([System.IO.Path]::GetFileName($path)) ---"
            $lines += @(Get-Content -LiteralPath $path -Tail 160 -Encoding UTF8)
        }
    }
    if ($lines.Count -eq 0) { Write-Host "[sjsg-dev] $Name produced no startup log output."; return }
    $rendered = $lines -join [Environment]::NewLine
    foreach ($secretName in @("PGPASSWORD", "JWT_SECRET_KEY", "AUTH_ABUSE_HMAC_KEY", "MFA_TOTP_KEYS", "EMAIL_VERIFICATION_PAYLOAD_KEYS", "EXECUTION_SERVICE_TOKEN", "SMTP_PASSWORD")) {
        $value = [Environment]::GetEnvironmentVariable($secretName, "Process")
        if (-not [string]::IsNullOrEmpty($value)) { $rendered = $rendered.Replace($value, "[REDACTED]") }
    }
    $rendered = [regex]::Replace($rendered, "(postgresql(?:\+psycopg2)?://[^:/\s]+:)[^@\s]+(@)", '$1[REDACTED]$2', "IgnoreCase")
    Write-Host "[sjsg-dev] Sanitized $Name startup diagnostics:"
    foreach ($line in ($rendered -split "\r?\n")) { Write-Host "[sjsg-dev] $line" }
}

function Wait-HttpReady([string]$Uri, [string]$Name, [System.Diagnostics.Process]$Process, [int]$TimeoutSeconds) {
    $deadline = [DateTime]::UtcNow.AddSeconds($TimeoutSeconds)
    while ([DateTime]::UtcNow -lt $deadline) {
        $Process.Refresh()
        if ($Process.HasExited) { Fail "$Name exited with code $($Process.ExitCode) before readiness." }
        try {
            $response = Invoke-WebRequest -UseBasicParsing -Uri $Uri -TimeoutSec 2
            if ($response.StatusCode -ge 200 -and $response.StatusCode -lt 400) {
                Write-Status "$Name readiness PASS (HTTP $($response.StatusCode))."
                return
            }
        }
        catch { }
        $Process.Refresh()
        if ($Process.HasExited) { Fail "$Name exited with code $($Process.ExitCode) before readiness." }
        Start-Sleep -Seconds 1
    }
    Fail "$Name did not become ready at $Uri within $TimeoutSeconds seconds."
}

function Invoke-WithFrontendEnvironment([scriptblock]$Operation, [string]$PublicApiUrl) {
    $backendOnlyNames = @(
        "DATABASE_URL", "PGPASSWORD", "JWT_SECRET_KEY", "AUTH_ABUSE_HMAC_KEY",
        "AUTH_SESSION_SECURITY_ENABLED", "MFA_TOTP_ACTIVE_KEY_VERSION", "MFA_TOTP_KEYS",
        "MFA_TOTP_REVOKED_KEY_VERSIONS", "MFA_AUTHENTICATION_ENABLED", "MFA_ADMIN_BOOTSTRAP_CLI_ENABLED",
        "EMAIL_VERIFICATION_PAYLOAD_ACTIVE_KEY_VERSION", "EMAIL_VERIFICATION_PAYLOAD_KEYS",
        "EMAIL_VERIFICATION_PUBLIC_ISSUANCE_ENABLED", "EMAIL_VERIFICATION_ENFORCEMENT_ENABLED",
        "SMTP_HOST", "SMTP_PORT", "SMTP_USERNAME", "SMTP_PASSWORD", "SMTP_FROM_EMAIL",
        "RESUME_STORAGE_BACKEND", "RESUME_LOCAL_STORAGE_ROOT", "RESUME_S3_ENDPOINT_URL",
        "RESUME_S3_REGION", "RESUME_S3_BUCKET", "EXECUTION_SERVICE_URL", "EXECUTION_SERVICE_TOKEN",
        "CODE_EXECUTION_ENABLED", "UNSAFE_LOCAL_EXECUTION_ACKNOWLEDGED", "ALLOW_DISPOSABLE_DATABASE_RESET",
        "SJSG_ISOLATED_E2E",
        "TEST_DATABASE_URL", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN",
        "AWS_PROFILE", "OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "ANTHROPIC_API_KEY",
        "SJSG_E2E_CANDIDATE_EMAIL", "SJSG_E2E_CANDIDATE_PASSWORD",
        "SJSG_E2E_CANDIDATE_TOTP_SECRET", "SJSG_E2E_CANDIDATE_ID",
        "SJSG_E2E_ADMIN_EMAIL", "SJSG_E2E_ADMIN_PASSWORD",
        "SJSG_E2E_ADMIN_TOTP_SECRET", "SJSG_E2E_ADMIN_ID",
        "SJSG_PYTEST_DATABASE_URL", "SJSG_PYTEST_DATABASE_NAME",
        "SJSG_BROWSER_FIXTURE_DATABASE_URL"
    )
    $saved = @{}
    foreach ($name in $backendOnlyNames) {
        $saved[$name] = [Environment]::GetEnvironmentVariable($name, "Process")
        [Environment]::SetEnvironmentVariable($name, $null, "Process")
    }
    $savedVite = [Environment]::GetEnvironmentVariable("VITE_API_URL", "Process")
    $savedNoColor = [Environment]::GetEnvironmentVariable("NO_COLOR", "Process")
    [Environment]::SetEnvironmentVariable("VITE_API_URL", $PublicApiUrl, "Process")
    [Environment]::SetEnvironmentVariable("NO_COLOR", "1", "Process")
    try { return & $Operation }
    finally {
        [Environment]::SetEnvironmentVariable("VITE_API_URL", $savedVite, "Process")
        [Environment]::SetEnvironmentVariable("NO_COLOR", $savedNoColor, "Process")
        foreach ($name in $backendOnlyNames) { [Environment]::SetEnvironmentVariable($name, $saved[$name], "Process") }
    }
}

function Start-IsolatedFrontend([string]$NodePath, [string]$VitePath, [int]$Port, [string]$OutputPath, [string]$ErrorPath) {
    $argumentLine = Join-NativeArguments @($VitePath, "--host", "127.0.0.1", "--port", [string]$Port, "--strictPort")
    return Invoke-WithFrontendEnvironment -PublicApiUrl "http://127.0.0.1:8000" -Operation {
        Start-Process -FilePath $NodePath -ArgumentList $argumentLine `
            -WorkingDirectory (Join-Path $script:RepoRoot "frontend") -WindowStyle Hidden -PassThru `
            -RedirectStandardOutput $OutputPath -RedirectStandardError $ErrorPath
    }
}

function Open-BrowserSafely {
    try {
        Invoke-WithFrontendEnvironment -PublicApiUrl "http://127.0.0.1:8000" -Operation {
            Start-Process "http://127.0.0.1:5174/" | Out-Null
        } | Out-Null
        Write-Status "Browser open request sent."
    }
    catch { Write-Status "WARNING: Browser could not be opened automatically; open http://127.0.0.1:5174/ manually." }
}

function Assert-NoUnboundSavedRoot([object]$Record) {
    if ($null -ne $Record -and (Test-Identity $Record.Root)) {
        Fail "$($Record.Kind) has a saved launcher root without its expected listener. Run stop-dev.cmd before starting again."
    }
}

function Start-Services([string]$PythonPath) {
    New-Item -ItemType Directory -Path $script:StateRoot -Force | Out-Null
    $state = Get-SavedState
    if ($null -ne $state -and ([int]$state.Schema -ne $script:StateSchema -or $state.RepoRoot -ne $script:RepoRoot)) {
        Fail "Launcher state is from an incompatible version or repository. Review $script:StatePath; no process was changed."
    }
    $backendPid = Get-ListenerPid -Port 8000
    $frontendPid = Get-ListenerPid -Port 5174
    $backendRecord = if ($state) { $state.Backend } else { $null }
    $frontendRecord = if ($state) { $state.Frontend } else { $null }
    if ($backendPid -and -not (Test-ServiceRecord -Record $backendRecord -Quiet)) { Fail "Port 8000 is not a proven launcher-owned backend (PID $backendPid)." }
    if ($frontendPid -and -not (Test-ServiceRecord -Record $frontendRecord -Quiet)) { Fail "Port 5174 is not a proven launcher-owned frontend (PID $frontendPid)." }
    if (-not $backendPid) { Assert-NoUnboundSavedRoot $backendRecord }
    if (-not $frontendPid) { Assert-NoUnboundSavedRoot $frontendRecord }

    $backendRoot = $null
    $frontendRoot = $null
    $startedBackendRecord = $null
    $startedFrontendRecord = $null
    $backendProcess = $null
    $frontendProcess = $null
    $backendOut = Join-Path $script:StateRoot "backend.out.log"
    $backendErr = Join-Path $script:StateRoot "backend.err.log"
    $frontendOut = Join-Path $script:StateRoot "frontend.out.log"
    $frontendErr = Join-Path $script:StateRoot "frontend.err.log"
    try {
        if (-not $backendPid) {
            Write-Status "Starting FastAPI on 127.0.0.1:8000..."
            $arguments = Join-NativeArguments @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000")
            $backendProcess = Start-Process -FilePath $PythonPath -ArgumentList $arguments `
                -WorkingDirectory $script:RepoRoot -WindowStyle Hidden -PassThru `
                -RedirectStandardOutput $backendOut -RedirectStandardError $backendErr
            $backendRoot = New-Identity -ProcessId $backendProcess.Id
        }
        else {
            Write-Status "Reusing proven launcher-owned FastAPI listener (PID $backendPid)."
            $backendProcess = Get-Process -Id $backendPid -ErrorAction Stop
        }
        Wait-HttpReady -Uri "http://127.0.0.1:8000/health" -Name "Backend" -Process $backendProcess -TimeoutSeconds 120
        if (-not $backendPid) {
            $backendRecord = New-ServiceRecord -Kind Backend -Port 8000 -RootIdentity $backendRoot
            $startedBackendRecord = $backendRecord
        }

        if (-not $frontendPid) {
            $node = (Get-Command node.exe -ErrorAction Stop).Source
            $vite = Join-Path $script:RepoRoot "frontend\node_modules\vite\bin\vite.js"
            Write-Status "Starting Vite on 127.0.0.1:5174 with isolated credentials..."
            $frontendProcess = Start-IsolatedFrontend -NodePath $node -VitePath $vite -Port 5174 -OutputPath $frontendOut -ErrorPath $frontendErr
            $frontendRoot = New-Identity -ProcessId $frontendProcess.Id
        }
        else {
            Write-Status "Reusing proven launcher-owned Vite listener (PID $frontendPid)."
            $frontendProcess = Get-Process -Id $frontendPid -ErrorAction Stop
        }
        Wait-HttpReady -Uri "http://127.0.0.1:5174/" -Name "Frontend" -Process $frontendProcess -TimeoutSeconds 90
        if (-not $frontendPid) {
            $frontendRecord = New-ServiceRecord -Kind Frontend -Port 5174 -RootIdentity $frontendRoot
            $startedFrontendRecord = $frontendRecord
        }
        if (-not (Test-ServiceRecord $backendRecord -Quiet)) { Fail "Backend ownership changed after readiness." }
        if (-not (Test-ServiceRecord $frontendRecord -Quiet)) { Fail "Frontend ownership changed after readiness." }

        Save-State ([ordered]@{
            Schema = $script:StateSchema
            RepoRoot = $script:RepoRoot
            Backend = $backendRecord
            Frontend = $frontendRecord
            CreatedAtUtc = [DateTime]::UtcNow.ToString("o")
        })
        if ($env:SJSG_DEV_NO_BROWSER -eq "1") {
            Write-Status "Browser auto-open skipped for the automated test lifecycle."
        }
        else { Open-BrowserSafely }
        Write-Status "READY: http://127.0.0.1:5174/"
        Write-Status "Logs: $script:StateRoot"
    }
    catch {
        $startupFailure = $_
        Write-SanitizedStartupDiagnostics -Name "backend" -Paths @($backendOut, $backendErr)
        if ($frontendProcess -or $frontendRoot) { Write-SanitizedStartupDiagnostics -Name "frontend" -Paths @($frontendOut, $frontendErr) }
        try {
            if ($startedFrontendRecord) { Stop-ServiceRecord $startedFrontendRecord | Out-Null }
            elseif ($frontendRoot) { Stop-StartedService -RootIdentity $frontendRoot -Kind Frontend -Port 5174 }
        }
        catch { Write-Status "WARNING: frontend partial-start cleanup could not be proven safe; no unrelated process was stopped." }
        try {
            if ($startedBackendRecord) { Stop-ServiceRecord $startedBackendRecord | Out-Null }
            elseif ($backendRoot) { Stop-StartedService -RootIdentity $backendRoot -Kind Backend -Port 8000 }
        }
        catch { Write-Status "WARNING: backend partial-start cleanup could not be proven safe; no unrelated process was stopped." }
        throw $startupFailure
    }
}

function Stop-Services {
    $state = Get-SavedState
    if ($null -eq $state) { Write-Status "No launcher-owned state exists; nothing was stopped."; return }
    if ([int]$state.Schema -ne $script:StateSchema -or $state.RepoRoot -ne $script:RepoRoot) {
        Fail "Launcher state cannot be safely attributed to this launcher and repository. No process was stopped."
    }
    $frontendStopped = Stop-ServiceRecord $state.Frontend
    $backendStopped = Stop-ServiceRecord $state.Backend
    if (-not ($frontendStopped -and $backendStopped)) {
        Fail "At least one process was not proven launcher-owned. State retained for review: $script:StatePath"
    }
    Remove-Item -LiteralPath $script:StatePath -Force
    Write-Status "Launcher-owned process trees stopped. PostgreSQL, accounts, MFA and synthetic data were preserved."
}

function Assert-Stopped {
    $state = Get-SavedState
    if ($null -ne $state) { Fail "Launcher state exists; application writers are not proven stopped." }
    foreach ($port in @(8000, 5174)) {
        $listener = Get-ListenerPid -Port $port
        if ($listener) { Fail "Application listener remains on loopback port $port (PID $listener)." }
    }
    Write-Status "No launcher state or application listeners found; stopped-writer precondition PASS."
}

function Get-FreeAuditPort {
    $listener = New-Object System.Net.Sockets.TcpListener([System.Net.IPAddress]::Loopback, 0)
    $listener.Start()
    $port = ([System.Net.IPEndPoint]$listener.LocalEndpoint).Port
    $listener.Stop()
    return $port
}

function Assert-MockLifecycle {
    $python = Get-PythonPath
    $node = (Get-Command node.exe -ErrorAction Stop).Source
    $vite = Join-Path $script:RepoRoot "frontend\node_modules\vite\bin\vite.js"
    $auditRoot = Join-Path $env:TEMP ("sjsg-launcher-audit-" + [Guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Path $auditRoot | Out-Null
    $savedStateRoot = $script:StateRoot
    $savedStatePath = $script:StatePath
    $script:StateRoot = Join-Path $auditRoot "state"
    $script:StatePath = Join-Path $script:StateRoot "services.json"
    $backendRoot = $null
    $frontendRoot = $null
    $backendRecord = $null
    $frontendRecord = $null
    try {
        $backendPort = Get-FreeAuditPort
        $backendOut = Join-Path $auditRoot "python.out.log"
        $backendErr = Join-Path $auditRoot "python.err.log"
        $backendArgs = Join-NativeArguments @("-m", "http.server", [string]$backendPort, "--bind", "127.0.0.1")
        $backendProcess = Start-Process -FilePath $python -ArgumentList $backendArgs -WorkingDirectory $auditRoot `
            -WindowStyle Hidden -PassThru -RedirectStandardOutput $backendOut -RedirectStandardError $backendErr
        $backendRoot = New-Identity $backendProcess.Id
        Wait-HttpReady -Uri "http://127.0.0.1:$backendPort/" -Name "Mock backend" -Process $backendProcess -TimeoutSeconds 20
        $backendRecord = New-ServiceRecord -Kind Backend -Port $backendPort -RootIdentity $backendRoot
        if (-not (Test-ServiceRecord $backendRecord -Quiet)) { Fail "Mock backend ownership verification failed." }
        if (Test-ServiceRecord $null -Quiet) { Fail "An unrecorded port conflict was accepted." }
        $staleRecord = $backendRecord | ConvertTo-Json -Depth 8 | ConvertFrom-Json
        $staleRecord.Listener.StartedTicks = ([int64]$staleRecord.Listener.StartedTicks + 1).ToString()
        if (Test-ServiceRecord $staleRecord -Quiet) { Fail "A stale/PID-reused identity was accepted." }

        $frontendPort = Get-FreeAuditPort
        $frontendOut = Join-Path $auditRoot "vite.out.log"
        $frontendErr = Join-Path $auditRoot "vite.err.log"
        $frontendProcess = Start-IsolatedFrontend -NodePath $node -VitePath $vite -Port $frontendPort `
            -OutputPath $frontendOut -ErrorPath $frontendErr
        $frontendRoot = New-Identity $frontendProcess.Id
        Wait-HttpReady -Uri "http://127.0.0.1:$frontendPort/" -Name "Mock frontend" -Process $frontendProcess -TimeoutSeconds 40
        $frontendRecord = New-ServiceRecord -Kind Frontend -Port $frontendPort -RootIdentity $frontendRoot
        if (-not (Test-ServiceRecord $frontendRecord -Quiet)) { Fail "Mock frontend ownership verification failed." }
        $viteText = (Get-Content -LiteralPath $frontendOut -Raw -Encoding UTF8 -ErrorAction SilentlyContinue)
        if ($viteText -match 'âžœ|â†’') { Fail "UTF-8 Vite output was decoded as ANSI." }

        Save-State ([ordered]@{
            Schema = $script:StateSchema
            RepoRoot = $script:RepoRoot
            Backend = $backendRecord
            Frontend = $frontendRecord
            CreatedAtUtc = [DateTime]::UtcNow.ToString("o")
        })
        $reloaded = Get-SavedState
        if (-not (Test-ServiceRecord $reloaded.Backend -Quiet) -or -not (Test-ServiceRecord $reloaded.Frontend -Quiet)) {
            Fail "Atomic saved-state reload or repeated-start ownership verification failed."
        }
        $oldIdentity = $backendRecord.Listener
        Stop-Services
        if (Test-Path -LiteralPath $script:StatePath) { Fail "Mock shutdown retained stale state." }
        $frontendRoot = $null
        $frontendRecord = $null
        $backendRoot = $null
        $backendRecord = $null

        $restartOut = Join-Path $auditRoot "python-restart.out.log"
        $restartErr = Join-Path $auditRoot "python-restart.err.log"
        $restartProcess = Start-Process -FilePath $python -ArgumentList $backendArgs -WorkingDirectory $auditRoot `
            -WindowStyle Hidden -PassThru -RedirectStandardOutput $restartOut -RedirectStandardError $restartErr
        $backendRoot = New-Identity $restartProcess.Id
        Wait-HttpReady -Uri "http://127.0.0.1:$backendPort/" -Name "Mock restart" -Process $restartProcess -TimeoutSeconds 20
        $restartRecord = New-ServiceRecord -Kind Backend -Port $backendPort -RootIdentity $backendRoot
        $backendRecord = $restartRecord
        if ([string]$restartRecord.Listener.StartedTicks -eq [string]$oldIdentity.StartedTicks) { Fail "Restart did not produce a fresh process identity." }
        if (-not (Stop-ServiceRecord $restartRecord)) { Fail "Mock restart process tree did not stop." }
        $backendRoot = $null
        $backendRecord = $null
        Write-Status "Windows mock lifecycle PASS: child listeners, PID identity, port rejection, UTF-8, stop and restart."
    }
    finally {
        if ($frontendRecord) { Stop-ServiceRecord $frontendRecord | Out-Null }
        elseif ($frontendRoot) { Stop-StartedService -RootIdentity $frontendRoot -Kind Frontend -Port $frontendPort }
        if ($backendRecord) { Stop-ServiceRecord $backendRecord | Out-Null }
        elseif ($backendRoot) { Stop-StartedService -RootIdentity $backendRoot -Kind Backend -Port $backendPort }
        $script:StateRoot = $savedStateRoot
        $script:StatePath = $savedStatePath
        if ($auditRoot.StartsWith([System.IO.Path]::GetFullPath($env:TEMP), [System.StringComparison]::OrdinalIgnoreCase)) {
            for ($attempt = 1; $attempt -le 20; $attempt++) {
                Remove-Item -LiteralPath $auditRoot -Recurse -Force -ErrorAction SilentlyContinue
                if (-not (Test-Path -LiteralPath $auditRoot)) { break }
                Start-Sleep -Milliseconds 200
            }
            if (Test-Path -LiteralPath $auditRoot) {
                Fail "Mock lifecycle could not remove its verified temporary directory: $auditRoot"
            }
        }
    }
}

try {
    if ($Action -eq "Validate") {
        Assert-OfflineLayout -SecretSelfTest
        Assert-MockLifecycle
        exit 0
    }
    if ($Action -eq "AssertStopped") { Assert-Stopped; exit 0 }
    if ($Action -eq "Stop") { Stop-Services; exit 0 }
    Assert-OfflineLayout
    # E1 uses a caller-bound unique catalog database while the DPAPI vault
    # intentionally retains the R13 database identity.  Temporarily clear only
    # the three dynamic database variables during vault restoration, then put
    # the already-validated E1 binding back.  Every other vault failure remains
    # fatal and its exit code is preserved.
    $dynamicE1Name = $null
    $dynamicE1Url = $null
    $dynamicE1ApplicationUrl = $null
    $isE1 = $env:SJSG_E2E_FIXTURE_PROFILE -eq "E1"
    if ($isE1) {
        $dynamicE1Name = $env:SJSG_E2E_DATABASE_NAME
        $dynamicE1Url = $env:SJSG_E2E_DATABASE_URL
        $dynamicE1ApplicationUrl = $env:DATABASE_URL
        if ([string]::IsNullOrWhiteSpace($dynamicE1Name) -or
            [string]::IsNullOrWhiteSpace($dynamicE1Url) -or
            [string]::IsNullOrWhiteSpace($dynamicE1ApplicationUrl) -or
            $dynamicE1Name -ne $script:DatabaseName -or
            $dynamicE1ApplicationUrl -ne $script:DatabaseUrl) {
            Fail "E1 launcher database binding is incomplete or inconsistent."
        }
        Remove-Item Env:SJSG_E2E_DATABASE_NAME -ErrorAction SilentlyContinue
        Remove-Item Env:SJSG_E2E_DATABASE_URL -ErrorAction SilentlyContinue
        Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
    }
    try {
        & $script:SecretStorePath -Action Restore -Scope Development
        $vaultExitCode = $LASTEXITCODE
        if ($vaultExitCode -ne 0) { Fail "DPAPI development restore failed with exit code $vaultExitCode." }
    }
    finally {
        if ($isE1) {
            [Environment]::SetEnvironmentVariable("SJSG_E2E_DATABASE_NAME", $dynamicE1Name, "Process")
            [Environment]::SetEnvironmentVariable("SJSG_E2E_DATABASE_URL", $dynamicE1Url, "Process")
            [Environment]::SetEnvironmentVariable("DATABASE_URL", $dynamicE1ApplicationUrl, "Process")
        }
    }
    Assert-RequiredSecurityEnvironment
    Set-SafeBackendEnvironment
    $python = Get-PythonPath
    Assert-DisposableContainer
    Assert-DatabaseAndMigrations $python
    Start-Services $python
    exit 0
}
catch {
    Write-Host "[sjsg-dev] ERROR: $($_.Exception.Message)" -ForegroundColor Red
    if (-not [string]::IsNullOrWhiteSpace($_.ScriptStackTrace)) {
        Write-Host "[sjsg-dev] Sanitized launcher traceback:"
        foreach ($line in ($_.ScriptStackTrace -split "\r?\n")) {
            Write-Host "[sjsg-dev] $line"
        }
    }
    Write-Host "[sjsg-dev] No migrations, resets, dependency installs, or database repairs were attempted."
    exit 1
}
