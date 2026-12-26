[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$python = Join-Path $root '.venv\Scripts\python.exe'
Push-Location $root
$previousDatabaseUrl = [Environment]::GetEnvironmentVariable('DATABASE_URL', 'Process')
try {
    if ([string]::IsNullOrWhiteSpace($env:TEST_DATABASE_URL) -or
        [string]::IsNullOrWhiteSpace($env:ALLOW_DISPOSABLE_DATABASE_RESET) -or
        [string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_URL) -or
        $env:TEST_DATABASE_URL -ne $env:SJSG_PYTEST_DATABASE_URL) {
        throw 'worker acceptance requires the guarded disposable database environment'
    }
    & $python 'scripts\pytest_database_guard.py'
    if ($LASTEXITCODE -ne 0) { throw 'disposable database guard failed' }
    # The guard validated SJSG_PYTEST_DATABASE_URL in a separate process. Bind
    # the application engine to that exact URL for both the parent probe and
    # its child worker; restore any inherited browser/development URL below.
    $env:DATABASE_URL = $env:TEST_DATABASE_URL
    $env:R14_WORKER_OWNER = 'r14-owner-acceptance'
    $env:R14_WORKER_HANDLER_MODULE = 'app.services.r14_task_handlers:HANDLER_REGISTRY'
    # Invoke from the repository root as a module.  Direct script execution
    # places ``scripts`` (rather than the repository root) on sys.path and
    # breaks the intentional namespace-package import contract for ``app``.
    & $python -m scripts.r14b_worker_probe
    if ($LASTEXITCODE -ne 0) { throw 'durable worker process probe failed' }
    Write-Output 'r14b_worker_process=PASS'
} finally {
    if ([string]::IsNullOrEmpty($previousDatabaseUrl)) {
        Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
    } else {
        $env:DATABASE_URL = $previousDatabaseUrl
    }
    Remove-Item Env:R14_WORKER_OWNER,Env:R14_WORKER_HANDLER_MODULE -ErrorAction SilentlyContinue
    Pop-Location
}
