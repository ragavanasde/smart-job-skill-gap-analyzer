[CmdletBinding()]
param(
    [ValidatePattern('^$|^sjsg-r14a-[a-z0-9-]{12,64}$')]
    [string]$ProjectName = ""
)

# R14-A disposable runtime rehearsal.  This script deliberately creates a
# private Compose project and volume, never uses the retained fixture, and
# restores the caller's environment before returning.
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "r14a_native.ps1")
. (Join-Path $PSScriptRoot "r14a_project_recovery.ps1")
. (Join-Path $PSScriptRoot "r14a_compose_diagnostics.ps1")
. (Join-Path $PSScriptRoot "r14a_container_health.ps1")
if ([string]::IsNullOrWhiteSpace($ProjectName)) {
    $ProjectName = "sjsg-r14a-" + [Guid]::NewGuid().ToString("N").Substring(0, 12)
}
$repo = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$composeFile = Join-Path $repo "docker-compose.r14.yml"
$work = Join-Path ([System.IO.Path]::GetTempPath()) ("sjsg-r14a-" + [Guid]::NewGuid().ToString("N"))
$dumpPath = Join-Path $work "database.pgcustom"
$resumePath = Join-Path $work "resume-storage.zip"
$manifestPath = Join-Path $work "manifest.json"
$python = Join-Path $repo ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python)) { $python = "python" }
$saved = @{}
$failed = $false
$cleanupFailed = $false
$phase = "initialization"
$scopedNames = @(
    "POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD", "DATABASE_URL",
    "ENVIRONMENT", "JWT_SECRET_KEY", "FRONTEND_URL", "BACKEND_URL",
    "CORS_ORIGINS", "TRUSTED_PROXY_IPS", "R14_AUTO_MIGRATE",
    "TEST_DATABASE_URL", "ALLOW_DISPOSABLE_DATABASE_RESET",
    "SJSG_BROWSER_FIXTURE_DATABASE_URL", "SJSG_PYTEST_DATABASE_URL",
    "SJSG_PYTEST_DATABASE_NAME", "SJSG_E2E_DATABASE_URL", "SJSG_E2E_DATABASE_NAME",
    "PAYMENT_WEBHOOK_SIGNING_KEY", "PAYMENT_WEBHOOK_OFFLINE_ENABLED",
    "PAYMENT_WEBHOOK_SIGNING_KEY_ID"
)

function Save-And-Set([string]$Name, [string]$Value) {
    if (-not $saved.ContainsKey($Name)) {
        $saved[$Name] = [Environment]::GetEnvironmentVariable($Name, "Process")
    }
    [Environment]::SetEnvironmentVariable($Name, $Value, "Process")
}

function Clear-ScopedEnvironment {
    foreach ($name in $scopedNames) {
        if (-not $saved.ContainsKey($name)) {
            $saved[$name] = [Environment]::GetEnvironmentVariable($name, "Process")
        }
        [Environment]::SetEnvironmentVariable($name, $null, "Process")
    }
}

function Restore-Environment {
    foreach ($name in $scopedNames) {
        [Environment]::SetEnvironmentVariable($name, $saved[$name], "Process")
    }
}

function Invoke-Compose([string[]]$Arguments, [switch]$AllowFailure) {
    $all = @("compose", "-p", $ProjectName, "-f", $composeFile) + $Arguments
    $result = Invoke-R14Native "docker.exe" $all -AllowFailure:$AllowFailure
    if (-not $AllowFailure -and -not $result.Succeeded) {
        throw "Docker Compose $($Arguments[0]) failed; $($result.Diagnostic)"
    }
    return $result
}

function Invoke-ComposeShell([string]$Command, [switch]$AllowFailure) {
    $result = Invoke-Compose @("exec", "-T", "postgres", "sh", "-lc", $Command) -AllowFailure:$AllowFailure
    if (-not $AllowFailure -and -not $result.Succeeded) {
        throw "Compose shell command failed; $($result.Diagnostic)"
    }
    return $result
}

function Get-ReadyProbe {
    return Get-R14AHttpProbe -Uri ([Uri]"http://127.0.0.1:8000/ready") -TimeoutMilliseconds 3000
}

function Get-ReadyStatus {
    return (Get-ReadyProbe).Status
}

function Wait-Ready([int]$ExpectedStatus = 200) {
    $result = Wait-R14AHttpStatus -ExpectedStatus $ExpectedStatus -Request { Get-ReadyProbe }
    if (-not $result.Succeeded) { throw "Disposable readiness did not reach expected status $ExpectedStatus; $($result.Diagnostic)" }
}

function Invoke-ContainerPython([string]$Code) {
    # Base64 keeps PowerShell 5.1 quoting deterministic and limits output to
    # sanitized timing/class diagnostics.
    $bytes = [Text.Encoding]::UTF8.GetBytes($Code)
    $encoded = [Convert]::ToBase64String($bytes)
    return Invoke-Compose @(
        "exec", "-T", "api", "python", "-c",
        ("exec(__import__('base64').b64decode('" + $encoded + "'))")
    ) -AllowFailure
}

function Write-ExecDiagnostic([string]$Name, [object]$Result) {
    if ($null -eq $Result) { throw "Missing diagnostic result for $Name" }
    $text = ([string]$Result.Diagnostic).Trim()
    if ([string]::IsNullOrWhiteSpace($text)) { $text = "no_output" }
    if ($text.Length -gt 1200) { $text = $text.Substring($text.Length - 1200) }
    $text = $text -replace '(?i)(postgres(?:ql)?(?:\+[^:]+)?://)[^\s''"]+', '$1<redacted>'
    $text = $text -replace '(?i)(password|token|secret|authorization|api[_-]?key)\s*[:=]\s*[^\s,;|]+', '$1=<redacted>'
    Write-Output ("r14a_readiness_container=$Name; exit_code=$($Result.Code); " + $text)
}

function Write-HostProbe([string]$Name, [string]$Path, [int]$TimeoutMilliseconds) {
    $started = [Diagnostics.Stopwatch]::GetTimestamp()
    $probe = Get-R14AHttpProbe -Uri ([Uri]("http://127.0.0.1:8000" + $Path)) -TimeoutMilliseconds $TimeoutMilliseconds
    $elapsed = ([Diagnostics.Stopwatch]::GetTimestamp() - $started) * 1000.0 / [Diagnostics.Stopwatch]::Frequency
    Write-Output ("r14a_readiness_host_probe=$Name; status=$($probe.Status); kind=$($probe.Kind); elapsed_ms=$([Math]::Round($elapsed, 1)); diagnostic=$($probe.Diagnostic)")
    return $probe
}

function Invoke-ReadinessOutageRehearsal([string]$PostgresId) {
    # Keep the application pool untouched. These diagnostics are sequential so
    # a slow outage cannot create overlapping requests or exhaust worker threads.
    Write-ExecDiagnostic "pool_before_outage" (Invoke-ContainerPython @'
from app.db.database import engine
pool = engine.pool
checked_out = pool.checkedout() if hasattr(pool, "checkedout") else "unknown"
checked_in = pool.checkedin() if hasattr(pool, "checkedin") else "unknown"
print(f"pool_checked_out={checked_out}; pool_checked_in={checked_in}")
'@)
    Write-ExecDiagnostic "threads_before_outage" (Invoke-ContainerPython @'
from pathlib import Path
value = "unknown"
for line in Path("/proc/1/status").read_text().splitlines():
    if line.startswith("Threads:"):
        value = line.split(":", 1)[1].strip()
print(f"process_threads={value}")
'@)

    Invoke-Compose @("stop", "postgres") | Out-Null
    Write-Output "r14a_readiness_postgres_stop=PASS"
    Write-ExecDiagnostic "dns_after_stop" (Invoke-ContainerPython @'
import socket, time
started = time.monotonic()
try:
    count = len(socket.getaddrinfo("postgres", 5432))
    print(f"dns_result=resolved; addresses={count}; elapsed_ms={(time.monotonic()-started)*1000:.1f}")
except Exception as exc:
    print(f"dns_result=failed; exception={type(exc).__name__}; elapsed_ms={(time.monotonic()-started)*1000:.1f}")
'@)
    Write-ExecDiagnostic "db_acquisition_after_stop" (Invoke-ContainerPython @'
import signal, time
from app.db.database import engine
class BoundedDatabaseTimeout(Exception):
    pass
def alarm(_signum, _frame):
    raise BoundedDatabaseTimeout()
signal.signal(signal.SIGALRM, alarm)
signal.setitimer(signal.ITIMER_REAL, 8.0)
started = time.monotonic()
try:
    with engine.connect() as connection:
        connection.exec_driver_sql("SELECT 1")
    print(f"db_probe=connected; elapsed_ms={(time.monotonic()-started)*1000:.1f}")
except BoundedDatabaseTimeout:
    print(f"db_probe=bounded_timeout; exception=BoundedDatabaseTimeout; elapsed_ms={(time.monotonic()-started)*1000:.1f}")
except Exception as exc:
    print(f"db_probe=failed; exception={type(exc).__name__}; elapsed_ms={(time.monotonic()-started)*1000:.1f}")
finally:
    signal.setitimer(signal.ITIMER_REAL, 0)
'@)
    $ready1 = Write-HostProbe "outage_ready_1" "/ready" 10000
    $liveness = Write-HostProbe "outage_liveness" "/health" 3000
    $ready2 = Write-HostProbe "outage_ready_2" "/ready" 10000
    Write-ExecDiagnostic "internal_ready_after_stop" (Invoke-ContainerPython @'
import http.client, time
started = time.monotonic()
try:
    connection = http.client.HTTPConnection("127.0.0.1", 8000, timeout=10)
    connection.request("GET", "/ready")
    response = connection.getresponse()
    print(f"internal_ready_status={response.status}; kind=http; elapsed_ms={(time.monotonic()-started)*1000:.1f}")
except TimeoutError:
    print(f"internal_ready_status=0; kind=timeout; elapsed_ms={(time.monotonic()-started)*1000:.1f}")
except Exception as exc:
    print(f"internal_ready_status=0; kind=transport; exception={type(exc).__name__}; elapsed_ms={(time.monotonic()-started)*1000:.1f}")
'@)
    Write-ExecDiagnostic "pool_after_outage" (Invoke-ContainerPython @'
from app.db.database import engine
pool = engine.pool
checked_out = pool.checkedout() if hasattr(pool, "checkedout") else "unknown"
checked_in = pool.checkedin() if hasattr(pool, "checkedin") else "unknown"
print(f"pool_checked_out={checked_out}; pool_checked_in={checked_in}")
'@)
    Write-ExecDiagnostic "threads_after_outage" (Invoke-ContainerPython @'
from pathlib import Path
value = "unknown"
for line in Path("/proc/1/status").read_text().splitlines():
    if line.startswith("Threads:"):
        value = line.split(":", 1)[1].strip()
print(f"process_threads={value}")
'@)
    Write-Output ("r14a_readiness_outage_observed=ready1_status=$($ready1.Status); ready1_kind=$($ready1.Kind); ready2_status=$($ready2.Status); ready2_kind=$($ready2.Kind); liveness_status=$($liveness.Status)")
    if ($ready1.Status -ne 503 -or $ready2.Status -ne 503) { throw "Expected genuine HTTP 503 from both bounded outage readiness probes" }
    if ($liveness.Status -ne 200) { throw "Database-independent liveness did not remain HTTP 200 during outage" }
    Write-Output "r14a_readiness_outage_diagnostics=PASS"

    Invoke-Compose @("start", "postgres") | Out-Null
    $postgresRecovery = Wait-R14AContainerHealth -ContainerId $PostgresId
    if (-not $postgresRecovery.Succeeded) { throw "PostgreSQL did not recover; $($postgresRecovery.Diagnostic)" }
    $recovered = Write-HostProbe "recovered_ready" "/ready" 10000
    if ($recovered.Status -ne 200) { throw "Readiness did not recover to HTTP 200 without API restart" }
    Write-Output "r14a_readiness_recovery=PASS"
}

function Get-ContainerId([string]$Service) {
    # Include stopped/starting containers so diagnostics and health polling do
    # not race the default Compose "running only" view. A service must resolve
    # to exactly one project-owned container identity.
    $result = Invoke-Compose @("ps", "-aq", $Service)
    $ids = @($result.Stdout | ForEach-Object { ([string]$_).Trim() } | Where-Object {
        $_ -match '^[0-9a-f]{12,64}$'
    } | Select-Object -Unique)
    if ($ids.Count -eq 0) { throw "Missing disposable container identity for $Service" }
    if ($ids.Count -ne 1) { throw "Ambiguous disposable container identity for $Service" }
    return $ids[0]
}

function Get-ComposeFailureDiagnostics {
    $probe = Get-ReadyProbe
    $readiness = [int]$probe.Status
    $compose = Get-R14AComposeFailureDiagnostics -ProjectName $ProjectName -ComposeFile $composeFile `
        -ReadinessStatus $readiness -Phase $phase -NativeInvoker {
            param([string]$FilePath, [string[]]$Arguments, [bool]$AllowFailure)
            Invoke-R14Native -FilePath $FilePath -Arguments $Arguments -AllowFailure:$AllowFailure
        }
    return ($compose + "; readiness_kind=" + [string]$probe.Kind + "; readiness_probe=" + [string]$probe.Diagnostic)
}

function Invoke-ImagePreflight {
    $phase = "image_preflight"
    Write-Output "r14a_phase=$phase"
    # Build once, then validate the resulting images before any database or
    # API process is started. Docker's build cache remains reusable.
    Invoke-Compose @("build", "api", "frontend") | Out-Null
    $backendPreflight = Invoke-Compose @(
        "run", "--rm", "--no-deps", "--entrypoint", "python", "api",
        "-m", "scripts.r14a_image_preflight"
    )
    if (($backendPreflight.Output -join " ") -notmatch "r14a_image_preflight=PASS") {
        throw "Backend image preflight marker missing"
    }
    $frontendPreflight = Invoke-Compose @(
        "run", "--rm", "--no-deps", "--entrypoint", "nginx", "frontend", "-t"
    )
    if (-not $frontendPreflight.Succeeded) {
        throw "Frontend Nginx configuration preflight failed; $($frontendPreflight.Diagnostic)"
    }
    Write-Output "r14a_image_preflight=PASS"
}

try {
    # Never let inherited test, browser, payment or Compose credentials alter
    # this disposable project.  Restore the caller's process environment in
    # finally, including after a partial build/start failure.
    Clear-ScopedEnvironment
    New-Item -ItemType Directory -Path $work -Force | Out-Null
    Write-Output "r14a_phase=contract_validation"
    $nativeContract = Invoke-R14Native "powershell.exe" @(
        "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
        "-File", (Join-Path $PSScriptRoot "r14a_native_contract.ps1")
    )
    if (-not $nativeContract.Succeeded -or (($nativeContract.Output -join " ") -notmatch "r14a_native_contracts=PASS")) {
        throw "Native process wrapper contracts failed; $($nativeContract.Diagnostic)"
    }
    Write-Output "r14a_native_contracts=PASS"
    $recoveryContract = Invoke-R14Native "powershell.exe" @(
        "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
        "-File", (Join-Path $PSScriptRoot "r14a_recovery_contract.ps1")
    )
    if (-not $recoveryContract.Succeeded -or (($recoveryContract.Output -join " ") -notmatch "r14a_recovery_contracts=PASS")) {
        throw "Project recovery contracts failed; $($recoveryContract.Diagnostic)"
    }
    Write-Output "r14a_recovery_contracts=PASS"
    $diagnosticsContract = Invoke-R14Native "powershell.exe" @(
        "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
        "-File", (Join-Path $PSScriptRoot "r14a_compose_diagnostics_contract.ps1")
    )
    if (-not $diagnosticsContract.Succeeded -or (($diagnosticsContract.Output -join " ") -notmatch "r14a_compose_diagnostics_contracts=PASS")) {
        throw "Compose diagnostics contracts failed; $($diagnosticsContract.Diagnostic)"
    }
    Write-Output "r14a_compose_diagnostics_contracts=PASS"
    $healthContract = Invoke-R14Native "powershell.exe" @(
        "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
        "-File", (Join-Path $PSScriptRoot "r14a_container_health_contract.ps1")
    )
    if (-not $healthContract.Succeeded -or (($healthContract.Output -join " ") -notmatch "r14a_container_health_contracts=PASS")) {
        throw "Container health synchronization contracts failed; $($healthContract.Diagnostic)"
    }
    Write-Output "r14a_container_health_contracts=PASS"
    Save-And-Set "POSTGRES_DB" "r14a_disposable"
    Save-And-Set "POSTGRES_USER" "r14a_user"
    $databasePassword = "R14a-" + [Guid]::NewGuid().ToString("N")
    Save-And-Set "POSTGRES_PASSWORD" $databasePassword
    Save-And-Set "DATABASE_URL" ("postgresql+psycopg2://r14a_user:" + $databasePassword + "@postgres:5432/r14a_disposable")
    Save-And-Set "ENVIRONMENT" "development"
    Save-And-Set "JWT_SECRET_KEY" ("R14a-development-" + [Guid]::NewGuid().ToString("N"))
    Save-And-Set "FRONTEND_URL" "http://127.0.0.1:8080"
    Save-And-Set "BACKEND_URL" "http://127.0.0.1:8000"
    Save-And-Set "CORS_ORIGINS" "http://127.0.0.1:8080"
    Save-And-Set "TRUSTED_PROXY_IPS" "127.0.0.1/32"
    Save-And-Set "R14_AUTO_MIGRATE" "true"

    $phase = "compose_build_and_start"
    Write-Output "r14a_phase=$phase"
    Invoke-ImagePreflight
    $up = Invoke-Compose @("up", "-d")
    $apiId = Get-ContainerId "api"
    $apiHealthWait = Wait-R14AContainerHealth -ContainerId $apiId
    if (-not $apiHealthWait.Succeeded) { throw "Backend container health did not become ready; $($apiHealthWait.Diagnostic)" }
    Write-Output "r14a_backend_health=PASS"
    $frontendId = Get-ContainerId "frontend"
    $frontendHealthWait = Wait-R14AContainerHealth -ContainerId $frontendId
    if (-not $frontendHealthWait.Succeeded) { throw "Frontend container health did not become ready; $($frontendHealthWait.Diagnostic)" }
    Write-Output "r14a_frontend_health=PASS"
    Wait-Ready 200
    Write-Output "r14a_container_build_runtime=PASS"

    $phase = "runtime_hardening"
    $apiId = Get-ContainerId "api"
    $uid = (Invoke-Compose @("exec", "-T", "api", "id", "-u")).Stdout -join ""
    if ($uid.Trim() -eq "0") { throw "Backend container is running as root" }
    $apiTmpProbe = Invoke-Compose @(
        "exec", "-T", "api", "sh", "-c",
        'touch /tmp/.r14_api_tmp_probe; rm -f /tmp/.r14_api_tmp_probe'
    ) -AllowFailure
    if ($apiTmpProbe.Code -eq 0) { Write-Output "r14a_backend_tmpfs=PASS" }
    else { throw "Backend /tmp runtime path is unavailable; $($apiTmpProbe.Diagnostic)" }
    $write = Invoke-Compose @("exec", "-T", "api", "sh", "-c", "touch /srv/app/.r14_write_probe") -AllowFailure
    if ($write.Code -eq 0) { throw "Backend writable filesystem probe unexpectedly succeeded" }
    $frontendId = Get-ContainerId "frontend"
    $frontendUid = (Invoke-Compose @("exec", "-T", "frontend", "id", "-u")).Stdout -join ""
    if ($frontendUid.Trim() -eq "0") { throw "Frontend container is running as root" }
    if ($frontendUid.Trim() -ne "101") { throw "Frontend runtime UID is not the nginx-unprivileged UID 101" }
    $frontendTempProbe = Invoke-Compose @(
        "exec", "-T", "frontend", "sh", "-c",
        'for path in /tmp /var/cache/nginx /var/run; do test -w "$path" || exit 1; done; touch /tmp/.r14_tmp_probe; rm -f /tmp/.r14_tmp_probe'
    ) -AllowFailure
    if ($frontendTempProbe.Code -eq 0) { Write-Output "r14a_frontend_tmpfs=PASS" }
    else { throw "Frontend writable tmpfs paths are unavailable; $($frontendTempProbe.Diagnostic)" }
    $frontendWrite = Invoke-Compose @("exec", "-T", "frontend", "sh", "-c", "touch /usr/share/nginx/html/.r14_write_probe") -AllowFailure
    if ($frontendWrite.Code -eq 0) { throw "Frontend writable filesystem probe unexpectedly succeeded" }
    Write-Output "r14a_runtime_hardening=PASS"

    $phase = "ledger_repeat"
    Write-Output "r14a_phase=$phase"
    $repeat = Invoke-Compose @(
        "run", "--rm", "--no-deps", "--entrypoint", "python", "api",
        "-m", "scripts.deploy_bootstrap"
    )
    if (($repeat.Output -join " ") -notmatch "deployment_bootstrap=PASS") { throw "Repeated bootstrap marker missing" }
    Write-Output "r14a_ledger_repeat=PASS"

    $phase = "readiness_outage_recovery"
    Write-Output "r14a_phase=$phase"
    $postgresId = Get-ContainerId "postgres"
    Invoke-ReadinessOutageRehearsal -PostgresId $postgresId
    Write-Output "r14a_readiness_outage_recovery=PASS"

    $phase = "incompatible_ledger"
    Write-Output "r14a_phase=$phase"
    $insert = 'PGPASSWORD="$POSTGRES_PASSWORD" psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "INSERT INTO schema_migrations(version, description, applied_at) VALUES (''20990101_01_incompatible'', ''R14 disposable rejection'', NOW());"'
    Invoke-ComposeShell $insert
    Wait-Ready 503
    $incompatible = Invoke-Compose @(
        "run", "--rm", "--no-deps", "--entrypoint", "python", "api",
        "-m", "scripts.deploy_bootstrap"
    ) -AllowFailure
    if ($incompatible.Code -eq 0) { throw "Incompatible migration ledger was accepted" }
    Write-Output "r14a_incompatible_ledger=PASS"
    $delete = 'PGPASSWORD="$POSTGRES_PASSWORD" psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "DELETE FROM schema_migrations WHERE version = ''20990101_01_incompatible'';"'
    Invoke-ComposeShell $delete
    Wait-Ready 200

    $postgresId = Get-ContainerId "postgres"
    $dump = 'PGPASSWORD="$POSTGRES_PASSWORD" pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc -f /tmp/r14a.pgcustom'
    Invoke-ComposeShell $dump
    $copy = Assert-R14NativeSuccess (Invoke-R14Native "docker.exe" @("cp", ($postgresId + ":/tmp/r14a.pgcustom"), $dumpPath)) "Disposable backup copy"
    if (-not (Test-Path -LiteralPath $dumpPath)) { throw "Disposable backup copy failed" }
    $restoreDb = "r14a_restore_" + ([Guid]::NewGuid().ToString("N").Substring(0, 10))
    $createRestore = 'PGPASSWORD="$POSTGRES_PASSWORD" createdb -U "$POSTGRES_USER" "' + $restoreDb + '"'
    Invoke-ComposeShell $createRestore
    $copyBack = Assert-R14NativeSuccess (Invoke-R14Native "docker.exe" @("cp", $dumpPath, ($postgresId + ":/tmp/r14a-restore.pgcustom"))) "Disposable restore copy"
    $restore = 'PGPASSWORD="$POSTGRES_PASSWORD" pg_restore --exit-on-error -U "$POSTGRES_USER" -d "' + $restoreDb + '" /tmp/r14a-restore.pgcustom'
    Invoke-ComposeShell $restore
    $count = 'PGPASSWORD="$POSTGRES_PASSWORD" psql -At -U "$POSTGRES_USER" -d "' + $restoreDb + '" -c "SELECT count(*) FROM schema_migrations;"'
    $restoredCount = (Invoke-ComposeShell $count).Stdout -join ""
    if ([int]$restoredCount.Trim() -ne 21) { throw "Disposable restore ledger count is not 21" }
    Invoke-ComposeShell ('PGPASSWORD="$POSTGRES_PASSWORD" dropdb -U "$POSTGRES_USER" "' + $restoreDb + '"')

    $resumeRoot = Join-Path $work "resume"
    New-Item -ItemType Directory -Path $resumeRoot -Force | Out-Null
    Set-Content -LiteralPath (Join-Path $resumeRoot "synthetic.txt") -Value "R14 disposable resume rehearsal" -Encoding UTF8
    Compress-Archive -Path (Join-Path $resumeRoot "*") -DestinationPath $resumePath -Force
    $dbHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $dumpPath).Hash.ToLowerInvariant()
    $resumeHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $resumePath).Hash.ToLowerInvariant()
    $manifest = [ordered]@{
        schema = 1
        database_dump = $dumpPath
        database_sha256 = $dbHash
        resume_archive = $resumePath
        resume_sha256 = $resumeHash
        encryption = [ordered]@{ verified = $false; algorithm = "UNENCRYPTED_REHEARSAL"; key_source = "none" }
    }
    $manifestJson = $manifest | ConvertTo-Json -Depth 5
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($manifestPath, $manifestJson, $utf8NoBom)
    Assert-R14NativeSuccess (Invoke-R14Native $python @((Join-Path $repo "scripts\verify_backup_manifest.py"), $manifestPath)) "Backup manifest verification" | Out-Null
    Add-Content -LiteralPath $resumePath -Value "tamper"
    $tampered = Invoke-R14Native $python @((Join-Path $repo "scripts\verify_backup_manifest.py"), $manifestPath) -AllowFailure
    if ($tampered.Code -eq 0) { throw "Tampered disposable manifest was accepted" }
    Write-Output "r14a_backup_restore_tamper=PASS"

    $phase = "graceful_shutdown"
    Write-Output "r14a_phase=$phase"
    Invoke-Compose @("stop", "-t", "20", "api", "frontend") | Out-Null
    foreach ($containerId in @($apiId, $frontendId)) {
        $stopped = Wait-R14AContainerState -ContainerId $containerId -DesiredStates @("exited", "dead")
        if (-not $stopped.Succeeded) { throw "Container did not stop cleanly; $($stopped.Diagnostic)" }
    }
    Write-Output "r14a_graceful_shutdown=PASS"
} catch {
    $failed = $true
    $reason = ConvertTo-R14NativeDiagnostic -FilePath "r14a_compose_acceptance.ps1" -Code 1 -Output @($_.Exception.Message)
    try {
        $evidence = Get-ComposeFailureDiagnostics
        [Console]::Error.WriteLine("r14a_compose_acceptance=FAIL; reason=$reason; evidence=$evidence")
    } catch {
        [Console]::Error.WriteLine("r14a_compose_acceptance=FAIL; reason=$reason; evidence=unavailable")
    }
} finally {
    try {
        # Compose down re-evaluates required interpolation variables and can
        # therefore fail during recovery after the rehearsal has already lost
        # its temporary environment. Remove only resources bearing this exact
        # project label instead.
        $down = Invoke-R14AProjectRecovery -ProjectName $ProjectName
        if (-not $down.Succeeded) {
            $cleanupFailed = $true
            [Console]::Error.WriteLine("r14a_compose_cleanup=FAIL; " + $down.Diagnostic)
        } else {
            $remaining = Invoke-R14AProjectRecovery -ProjectName $ProjectName
            if (-not $remaining.Succeeded -or $remaining.Resources -ne 0) {
                $cleanupFailed = $true
                $remainingDiagnostic = if ($remaining) { $remaining.Diagnostic } else { "verification_unavailable" }
                [Console]::Error.WriteLine("r14a_compose_cleanup=FAIL; remaining_project_resources=$remainingDiagnostic")
            } else {
                Write-Output "r14a_compose_cleanup=PASS; resources_removed=$($down.Resources); remaining_project_resources=0"
            }
        }
    } catch {
        $cleanupFailed = $true
        [Console]::Error.WriteLine("r14a_compose_cleanup=FAIL; " + $_.Exception.Message)
    }
    Restore-Environment
    if (Test-Path -LiteralPath $work) { Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue }
}

if ($failed -or $cleanupFailed) { exit 1 }
Write-Output "r14a_compose_acceptance=PASS"
