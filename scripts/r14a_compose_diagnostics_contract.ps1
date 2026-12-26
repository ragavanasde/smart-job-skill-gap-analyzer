[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "r14a_compose_diagnostics.ps1")

function New-DiagnosticMockResult([int]$Code, [object[]]$Stdout, [object[]]$Stderr = @()) {
    [pscustomobject]@{
        Code = $Code
        Succeeded = ($Code -eq 0)
        Stdout = @($Stdout)
        Stderr = @($Stderr)
        Output = @($Stdout) + @($Stderr)
        Diagnostic = ("mock; exit_code=$Code; " + (($Stdout + $Stderr) -join " | "))
    }
}

$project = "sjsg-r14a-diagnostics1234"
$mock = {
    param([string]$FilePath, [string[]]$Arguments, [bool]$AllowFailure)
    if ($Arguments -contains "-q") {
        return (New-DiagnosticMockResult 0 @("abcdef123456", "fedcba654321"))
    }
    if ($Arguments -contains "ps") {
        return (New-DiagnosticMockResult 0 @("api exited (1)", "postgres running (1)") @("compose progress"))
    }
    if ($Arguments[0] -eq "inspect") {
        $id = $Arguments[$Arguments.Count - 1]
        if ($id -eq "abcdef123456") {
            return (New-DiagnosticMockResult 0 @('{"Config":{"Labels":{"com.docker.compose.project":"sjsg-r14a-diagnostics1234","com.docker.compose.service":"api"}},"State":{"Status":"exited","ExitCode":78}}'))
        }
        return (New-DiagnosticMockResult 0 @('{"Config":{"Labels":{"com.docker.compose.project":"different-project","com.docker.compose.service":"postgres"}},"State":{"Status":"running","ExitCode":0,"Health":{"Status":"healthy"}}}'))
    }
    if ($Arguments[0] -eq "logs") {
        return (New-DiagnosticMockResult 0 @("JWT_SECRET_KEY=synthetic-secret must never appear"))
    }
    throw "Unexpected diagnostics invocation: $($Arguments -join ' ')"
}

$diagnostic = Get-R14AComposeFailureDiagnostics -ProjectName $project -ComposeFile "docker-compose.r14.yml" -ReadinessStatus 0 -Phase "compose_build_and_start" -NativeInvoker $mock
if ($diagnostic -notmatch "service=api; status=exited; exit_code=78") { throw "Exited service state was not retained" }
if ($diagnostic -notmatch "omitted=label-mismatch") { throw "Mismatched project was not omitted" }
if ($diagnostic -notmatch "compose_ps_all=") { throw "Compose --all output was not retained" }
if ($diagnostic -match "synthetic-secret") { throw "Sensitive diagnostic content was not redacted" }
Write-Output "r14a_compose_diagnostics_contracts=PASS"
