param()

$ErrorActionPreference = "Stop"
$code = 0
$packages = @()
$python = ".\.venv\Scripts\python.exe"
. (Join-Path $PSScriptRoot "r14a_native.ps1")
$sources = @(
    @{ Path = "D:\project\ESCO dataset - v1.2.1 - classification - en - csv.zip"; Key = "esco"; Version = "1.2.1"; Sha = "f9761b0b52be1828b38a3e5e0ae59a93a7b0ce358bc800f52f57a8b002adeb3e"; Uri = "https://esco.ec.europa.eu/en/use-esco/download"; License = "European Commission ESCO reuse policy"; Attribution = "European Commission ESCO v1.2.1" }
    @{ Path = "D:\project\db_31_1_csv.zip"; Key = "onet"; Version = "31.1"; Sha = "34cc83255d3b112094f404470b2b122dee955261c56fed4a5fc7271ec3edb9cf"; Uri = "https://www.onetcenter.org/db_releases.html"; License = "Creative Commons Attribution 4.0 International License"; Attribution = "U.S. Department of Labor O*NET 31.1" }
)

function Invoke-Checked([string]$FilePath, [string[]]$ArgumentList, [string]$FailureMessage) {
    # PowerShell 5.1 can promote native stderr to a terminating ErrorRecord
    # while ErrorActionPreference=Stop.  Run every child through the existing
    # ProcessStartInfo wrapper so stderr remains diagnostic-only and the real
    # exit code is available to the caller.
    $result = Invoke-R14Native -FilePath $FilePath -Arguments $ArgumentList
    foreach ($line in @($result.Stdout)) { if (-not [string]::IsNullOrWhiteSpace([string]$line)) { Write-Output $line } }
    if (-not $result.Succeeded) {
        throw "$FailureMessage; $($result.Diagnostic)"
    }
    return
}

function Invoke-CatalogProcess([string[]]$ArgumentList, [string]$SourceKey, [string]$Phase) {
    $result = Invoke-R14Native -FilePath $python -Arguments $ArgumentList
    if (-not $result.Succeeded) {
        throw "catalog phase failed; source=$SourceKey; phase=$Phase; $($result.Diagnostic)"
    }
    [pscustomobject]@{ Result = $result; Lines = @($result.Stdout) }
}

try {
    foreach ($name in @(
        "DATABASE_URL", "TEST_DATABASE_URL", "ALLOW_DISPOSABLE_DATABASE_RESET", "SJSG_ROLE_CATALOG_ARCHIVE",
        "SJSG_ROLE_CATALOG_ARCHIVE_SHA256", "SJSG_ROLE_CATALOG_SOURCE_URI", "SJSG_ROLE_CATALOG_LICENSE",
        "SJSG_ROLE_CATALOG_ATTRIBUTION", "SJSG_ROLE_CATALOG_SOURCE_KEY", "SJSG_ROLE_CATALOG_SOURCE_VERSION"
    )) { Remove-Item ("Env:" + $name) -ErrorAction SilentlyContinue }

    & ".\stop-dev.cmd"
    if ($LASTEXITCODE -ne 0) { throw "stop-dev failed" }
    & ".\scripts\isolated-e2e-vault.ps1" -Action Restore -Scope All
    if ($LASTEXITCODE -ne 0) { throw "DPAPI restore failed" }

    $required = @("SJSG_PYTEST_DATABASE_URL", "SJSG_PYTEST_DATABASE_NAME")
    $missing = @($required | Where-Object { [string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($_, "Process")) })
    if ($missing.Count -gt 0) { throw ("missing guarded disposable database environment: " + ($missing -join ",")) }
    $env:TEST_DATABASE_URL = $env:SJSG_PYTEST_DATABASE_URL
    # Standalone catalog CLIs do not receive pytest's conftest bootstrap. Bind
    # the process explicitly to the already-validated disposable URL so .env
    # or inherited development routing cannot influence engine construction.
    $env:DATABASE_URL = $env:SJSG_PYTEST_DATABASE_URL
    $env:ALLOW_DISPOSABLE_DATABASE_RESET = $env:SJSG_PYTEST_DATABASE_NAME + "@127.0.0.1:55432"

    Invoke-Checked $python @("scripts\pytest_database_guard.py") "pytest database guard failed"
    Invoke-Checked $python @("scripts\verify_migration_hashes.py") "migration hash verification failed"
    Invoke-Checked $python @("-m", "pytest", "-q", "--r14-catalog-contracts", "-m", "r14_catalog_contract", "tests\test_r14_role_skill_catalog.py") "catalog contracts failed"

    # This pytest session intentionally establishes migration 22 before any
    # real archive rows are imported.  Running it afterward would reset the
    # disposable schema and erase the records that the verifier must inspect.
    Invoke-Checked $python @("-m", "pytest", "-q", "tests\test_r14_role_skill_catalog_postgres.py") "catalog PostgreSQL schema/idempotency contracts failed"

    foreach ($source in $sources) {
        if (-not (Test-Path -LiteralPath $source.Path -PathType Leaf)) { throw ("catalog archive path is unavailable: " + $source.Key) }
        $env:SJSG_ROLE_CATALOG_ARCHIVE = $source.Path
        $env:SJSG_ROLE_CATALOG_ARCHIVE_SHA256 = $source.Sha
        $env:SJSG_ROLE_CATALOG_SOURCE_URI = $source.Uri
        $env:SJSG_ROLE_CATALOG_LICENSE = $source.License
        $env:SJSG_ROLE_CATALOG_ATTRIBUTION = $source.Attribution
        $env:SJSG_ROLE_CATALOG_SOURCE_KEY = $source.Key
        $env:SJSG_ROLE_CATALOG_SOURCE_VERSION = $source.Version
        $package = Join-Path $env:TEMP ("sjsg-catalog-" + $source.Key + "-" + [guid]::NewGuid().ToString("N") + ".json")
        $packages += $package

        $prepared = Invoke-CatalogProcess @("-m", "scripts.prepare_role_skill_catalog", $source.Path, "--source-key", $source.Key, "--expected-archive-sha256", $source.Sha, "--output", $package) $source.Key "prepare"
        foreach ($line in $prepared.Lines) { Write-Output $line }
        $packageSha = (Get-FileHash -Algorithm SHA256 -LiteralPath $package).Hash.ToLowerInvariant()
        $importArgs = @(
            "-m", "scripts.import_role_skill_catalog", $package,
            "--source-key", $source.Key, "--source-version", $source.Version,
            "--source-uri", $source.Uri, "--license-name", $source.License,
            "--attribution", $source.Attribution, "--source-sha256", $packageSha,
            "--archive-sha256", $source.Sha
        )
        $first = Invoke-CatalogProcess $importArgs $source.Key "import"
        foreach ($line in $first.Lines) { Write-Output $line }
        if (-not (($first.Lines -join "`n") -match "catalog_import=PASS")) { throw ("catalog import returned no PASS marker: " + $source.Key) }
        $replay = Invoke-CatalogProcess $importArgs $source.Key "replay"
        foreach ($line in $replay.Lines) { Write-Output $line }
        if (-not (($replay.Lines -join "`n") -match '"idempotent_replay": true')) { throw ("catalog replay returned no idempotent marker: " + $source.Key) }

        $verifyArgs = @(
            "-m", "scripts.verify_role_skill_catalog_import", $package,
            "--source-key", $source.Key, "--source-version", $source.Version,
            "--source-uri", $source.Uri, "--license-name", $source.License,
            "--attribution", $source.Attribution, "--source-sha256", $packageSha,
            "--archive-sha256", $source.Sha
        )
        $verified = Invoke-CatalogProcess $verifyArgs $source.Key "verify"
        foreach ($line in $verified.Lines) { Write-Output $line }
    }
    Write-Output "r14_catalog_acceptance=PASS sources=esco,onet"
} catch {
    $code = 1
    [Console]::Error.WriteLine("r14_catalog_acceptance=FAIL; reason=" + $_.Exception.Message)
} finally {
    foreach ($package in $packages) { Remove-Item -LiteralPath $package -Force -ErrorAction SilentlyContinue }
    foreach ($name in @(
        "DATABASE_URL", "TEST_DATABASE_URL", "ALLOW_DISPOSABLE_DATABASE_RESET", "SJSG_ROLE_CATALOG_ARCHIVE",
        "SJSG_ROLE_CATALOG_ARCHIVE_SHA256", "SJSG_ROLE_CATALOG_SOURCE_URI", "SJSG_ROLE_CATALOG_LICENSE",
        "SJSG_ROLE_CATALOG_ATTRIBUTION", "SJSG_ROLE_CATALOG_SOURCE_KEY", "SJSG_ROLE_CATALOG_SOURCE_VERSION"
    )) { Remove-Item ("Env:" + $name) -ErrorAction SilentlyContinue }
    & ".\stop-dev.cmd" | Out-Null
    if ($LASTEXITCODE -ne 0) {
        $code = 1
        [Console]::Error.WriteLine("r14_catalog_launcher_shutdown=FAIL")
    }
}
exit $code
