[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidatePattern('^sjsg-r14c-[a-f0-9]{12}$')]
    [string]$ProjectName,
    [Parameter(Mandatory = $true)]
    [ValidateNotNullOrEmpty()]
    [string]$ApprovalToken,
    [switch]$ValidateComposeOnly
)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$expectedToken = [Environment]::GetEnvironmentVariable('SJSG_R14C_APPROVAL_TOKEN', 'Process')
if ([string]::IsNullOrWhiteSpace($expectedToken) -or $ApprovalToken -cne $expectedToken) {
    throw 'R14-C staging approval token is missing or invalid; no runtime operation was started.'
}

. (Join-Path $PSScriptRoot 'r14a_native.ps1')

Push-Location $root
try {
    & '.\.venv\Scripts\python.exe' 'scripts\r14c_release_gate.py'
    if ($LASTEXITCODE -ne 0) { throw 'R14-C release gate failed' }
    & '.\.venv\Scripts\python.exe' 'scripts\verify_migration_hashes.py'
    if ($LASTEXITCODE -ne 0) { throw 'immutable migration verification failed' }
    if ($ValidateComposeOnly) {
        $result = Invoke-R14Native 'docker' @('compose', '-p', $ProjectName, '-f', 'docker-compose.r14.yml', 'config', '--quiet')
        if (-not $result.Succeeded) { throw $result.Diagnostic }
        Write-Output 'r14c_compose_config=PASS'
        Write-Output 'r14c_runtime=OWNER_STAGING_REQUIRED'
    } else {
        Write-Output 'r14c_runtime=BLOCKED; explicit staging runtime invocation is required'
        Write-Output 'r14c_security_review=OWNER_REQUIRED'
    }
} finally {
    Pop-Location
}
