[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "r14a_project_recovery.ps1")

function New-MockResult([int]$Code, [object[]]$Output, [string]$Diagnostic, [object[]]$Stderr = @()) {
    [pscustomobject]@{
        Code = $Code
        Succeeded = ($Code -eq 0)
        Output = @($Output) + @($Stderr)
        Stdout = @($Output)
        Stderr = @($Stderr)
        Diagnostic = $Diagnostic
    }
}

$project = "sjsg-r14a-contract1234"
$state = @{ active = $true; removed = @(); calls = @() }
$mock = {
    param([string]$FilePath, [string[]]$Arguments, [bool]$AllowFailure)
    $command = ($Arguments -join " ")
    $state.calls += $command
    if ($Arguments[0] -eq "info") { return (New-MockResult 0 @("27.0") "mock daemon") }
    if ($Arguments[0] -eq "ps") {
        if ($state.active) { return (New-MockResult 0 @("abcdef123456") "mock containers" @("WARNING: Docker CLI progress")) }
        return (New-MockResult 0 @() "mock containers empty")
    }
    if ($Arguments[0] -eq "network" -and $Arguments[1] -eq "ls") {
        if ($state.active) { return (New-MockResult 0 @("fedcba654321") "mock networks" @("WARNING: Docker CLI progress")) }
        return (New-MockResult 0 @() "mock networks empty")
    }
    if ($Arguments[0] -eq "volume" -and $Arguments[1] -eq "ls") {
        if ($state.active) { return (New-MockResult 0 @("sjsg-r14a-contract1234_r14-postgres") "mock volumes" @("WARNING: Docker CLI progress")) }
        return (New-MockResult 0 @() "mock volumes empty")
    }
    if ($Arguments[0] -eq "inspect") {
        if ($Arguments -contains "--type") {
            return (New-MockResult 0 @('{"Config":{"Labels":{"com.docker.compose.project":"sjsg-r14a-contract1234"}}}') "mock ownership")
        }
        return (New-MockResult 0 @('{"Labels":{"com.docker.compose.project":"sjsg-r14a-contract1234"}}') "mock ownership")
    }
    if ($Arguments[0] -eq "rm" -or ($Arguments[0] -eq "network" -and $Arguments[1] -eq "rm") -or ($Arguments[0] -eq "volume" -and $Arguments[1] -eq "rm")) {
        $state.removed += $Arguments[$Arguments.Count - 1]
        $state.active = $false
        return (New-MockResult 0 @() "mock removal")
    }
    throw "Unexpected mock Docker invocation: $command"
}

$first = Invoke-R14AProjectRecovery -ProjectName $project -NativeInvoker $mock
if (-not $first.Succeeded -or $first.Resources -ne 3 -or $state.removed.Count -ne 3) {
    throw "Label-bound partial recovery contract failed"
}
if (($state.calls -join " ") -match "--format") {
    throw "Recovery regressed to fragile Docker Go-template inspection"
}
$second = Invoke-R14AProjectRecovery -ProjectName $project -NativeInvoker $mock
if (-not $second.Succeeded -or $second.Resources -ne 0 -or $state.removed.Count -ne 3) {
    throw "Repeated project cleanup was not idempotent"
}

$savedPassword = [Environment]::GetEnvironmentVariable("POSTGRES_PASSWORD", "Process")
try {
    [Environment]::SetEnvironmentVariable("POSTGRES_PASSWORD", $null, "Process")
    $noEphemeralConfig = Invoke-R14AProjectRecovery -ProjectName $project -NativeInvoker $mock
    if (-not $noEphemeralConfig.Succeeded) {
        throw "Recovery incorrectly required temporary Compose configuration"
    }
} finally {
    [Environment]::SetEnvironmentVariable("POSTGRES_PASSWORD", $savedPassword, "Process")
}

$mismatchMock = {
    param([string]$FilePath, [string[]]$Arguments, [bool]$AllowFailure)
    if ($Arguments[0] -eq "info") { return (New-MockResult 0 @("27.0") "mock daemon") }
    if ($Arguments[0] -eq "ps") { return (New-MockResult 0 @("abcdef123456") "mock container") }
    if ($Arguments[0] -eq "network") { return (New-MockResult 0 @() "mock no network") }
    if ($Arguments[0] -eq "volume") { return (New-MockResult 0 @() "mock no volume") }
    if ($Arguments[0] -eq "inspect") { return (New-MockResult 0 @('{"Config":{"Labels":{"com.docker.compose.project":"different-project"}}}') "mock mismatch") }
    throw "Removal occurred before ownership validation"
}
$mismatchThrew = $false
try { Invoke-R14AProjectRecovery -ProjectName $project -NativeInvoker $mismatchMock | Out-Null }
catch { $mismatchThrew = $_.Exception.Message -match "label mismatch" }
if (-not $mismatchThrew) { throw "Mismatched project ownership was not rejected" }

$malformedMock = {
    param([string]$FilePath, [string[]]$Arguments, [bool]$AllowFailure)
    if ($Arguments[0] -eq "info") { return (New-MockResult 0 @("27.0") "mock daemon") }
    if ($Arguments[0] -eq "ps") { return (New-MockResult 0 @("abcdef123456") "mock container") }
    if ($Arguments[0] -eq "network") { return (New-MockResult 0 @() "mock no network") }
    if ($Arguments[0] -eq "volume") { return (New-MockResult 0 @() "mock no volume") }
    if ($Arguments[0] -eq "inspect") { return (New-MockResult 0 @("not-json") "mock malformed ownership") }
    throw "Removal occurred before malformed ownership validation"
}
$malformedThrew = $false
try { Invoke-R14AProjectRecovery -ProjectName $project -NativeInvoker $malformedMock | Out-Null }
catch { $malformedThrew = $_.Exception.Message -match "invalid JSON" }
if (-not $malformedThrew) { throw "Malformed ownership JSON was not rejected" }

$daemonFailure = {
    param([string]$FilePath, [string[]]$Arguments, [bool]$AllowFailure)
    New-MockResult 17 @("daemon unavailable; password=hidden") "command=docker.exe; exit_code=17; diagnostic=daemon unavailable; password=<redacted>"
}
$failure = Invoke-R14AProjectRecovery -ProjectName $project -NativeInvoker $daemonFailure
if ($failure.Succeeded -or $failure.Code -ne 17 -or $failure.Diagnostic -notmatch "password=<redacted>") {
    throw "Daemon failure did not preserve a sanitized recovery diagnostic"
}

Write-Output "r14a_recovery_contracts=PASS"
