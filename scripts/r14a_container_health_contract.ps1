[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "r14a_container_health.ps1")

function New-HealthMockResult([string]$Status, [object]$Healthcheck = $null, [string]$Output = "", [string]$ContainerState = "running") {
    $health = [pscustomobject]@{ Status = $Status; Log = @([pscustomobject]@{ ExitCode = if ($Status -eq "unhealthy") { 1 } else { 0 }; Output = $Output }) }
    $config = [pscustomobject]@{ Healthcheck = $Healthcheck; Labels = [pscustomobject]@{} }
    $payload = [pscustomobject]@{ Config = $config; State = [pscustomobject]@{ Status = $ContainerState; Health = $health } }
    [pscustomobject]@{
        Code = 0; Succeeded = $true; Stdout = @((ConvertTo-Json $payload -Compress));
        Stderr = @(); Output = @((ConvertTo-Json $payload -Compress)); Diagnostic = "mock"
    }
}

function New-HealthConfig {
    [pscustomobject]@{ Test = @("CMD-SHELL", "true"); Interval = "1s"; Timeout = "1s"; Retries = 2; StartPeriod = "0s" }
}

$numericDeadline = Get-R14AHealthDeadlineSeconds ([pscustomobject]@{
    Test = @("CMD-SHELL", "true"); Interval = 1000000000; Timeout = 1000000000;
    Retries = 2; StartPeriod = 0
})
if ($numericDeadline -ne 5) { throw "Docker nanosecond healthcheck durations were not converted correctly" }

function Invoke-Sequence([string[]]$statuses, [ref]$index, [string]$output = "") {
    $mock = {
        param([string]$FilePath, [string[]]$Arguments, [bool]$AllowFailure)
        $state = $statuses[[Math]::Min($index.Value, $statuses.Count - 1)]
        $index.Value++
        if ($state -eq "malformed") {
            return [pscustomobject]@{ Code = 0; Succeeded = $true; Stdout = @("not-json"); Stderr = @(); Output = @("not-json"); Diagnostic = "mock" }
        }
        $containerState = if ($state -eq "exited" -or $state -eq "dead") { $state } else { "running" }
        return New-HealthMockResult $state (New-HealthConfig) $output $containerState
    }
    return $mock.GetNewClosure()
}

$clock = [pscustomobject]@{ Value = 0.0 }
$now = { $clock.Value }.GetNewClosure()
$sleep = { param([double]$Seconds) $clock.Value += $Seconds }.GetNewClosure()

$index = 0
$result = Wait-R14AContainerHealth -ContainerId "abc" -NativeInvoker (Invoke-Sequence @("starting", "healthy") ([ref]$index)) -Now $now -Sleep $sleep
if (-not $result.Succeeded -or $result.Attempts -ne 2) { throw "starting-to-healthy transition was not bounded and successful" }

$clock.Value = 0.0; $index = 0
$result = Wait-R14AContainerHealth -ContainerId "abc" -NativeInvoker (Invoke-Sequence @("starting", "unhealthy") ([ref]$index) "TOKEN=synthetic-secret") -Now $now -Sleep $sleep
if ($result.Succeeded -or $result.Health -ne "unhealthy" -or $result.Diagnostic -match "synthetic-secret" -or $result.Diagnostic -notmatch "health_history=") { throw "unhealthy transition was not fail-closed or sanitized" }

$clock.Value = 0.0; $index = 0
$result = Wait-R14AContainerHealth -ContainerId "abc" -NativeInvoker (Invoke-Sequence @("exited") ([ref]$index)) -Now $now -Sleep $sleep
if ($result.Succeeded -or $result.Status -ne "exited") { throw "exited container was not rejected immediately" }

$clock.Value = 0.0; $index = 0
$result = Wait-R14AContainerHealth -ContainerId "abc" -NativeInvoker (Invoke-Sequence @("starting") ([ref]$index)) -Now $now -Sleep $sleep
if ($result.Succeeded -or $result.Diagnostic -notmatch "deadline_exceeded") { throw "prolonged starting state did not hit the derived deadline" }

$clock.Value = 0.0; $index = 0
$missingHealth = {
    param([string]$FilePath, [string[]]$Arguments, [bool]$AllowFailure)
    return New-HealthMockResult "starting" $null
}
$result = Wait-R14AContainerHealth -ContainerId "abc" -NativeInvoker $missingHealth -Now $now -Sleep $sleep
if ($result.Succeeded -or $result.Diagnostic -notmatch "missing_health_configuration") { throw "missing health configuration was accepted" }

$clock.Value = 0.0; $index = 0
$result = Wait-R14AContainerHealth -ContainerId "abc" -NativeInvoker (Invoke-Sequence @("malformed") ([ref]$index)) -Now $now -Sleep $sleep
if ($result.Succeeded -or $result.Diagnostic -notmatch "malformed_json") { throw "malformed inspect JSON was not rejected" }

$clock.Value = 0.0; $index = 0
$missingState = {
    param([string]$FilePath, [string[]]$Arguments, [bool]$AllowFailure)
    $payload = [pscustomobject]@{ Config = [pscustomobject]@{ Healthcheck = (New-HealthConfig) } }
    $json = ConvertTo-Json @($payload) -Compress
    return [pscustomobject]@{ Code = 0; Succeeded = $true; Stdout = @($json); Stderr = @(); Output = @($json); Diagnostic = "mock" }
}
$result = Wait-R14AContainerHealth -ContainerId "abc" -NativeInvoker $missingState -Now $now -Sleep $sleep
if ($result.Succeeded -or $result.Diagnostic -notmatch "missing_state") { throw "missing inspect state was not rejected" }

$clock.Value = 0.0; $index = 0
$stateIndex = [pscustomobject]@{ Value = 0 }
$stateSequence = {
    param([string]$FilePath, [string[]]$Arguments, [bool]$AllowFailure)
    $stateIndex.Value++
    $containerState = if ($stateIndex.Value -lt 2) { "running" } else { "exited" }
    return New-HealthMockResult "starting" (New-HealthConfig) "" $containerState
}.GetNewClosure()
$result = Wait-R14AContainerState -ContainerId "abc" -DesiredStates @("exited", "dead") -NativeInvoker $stateSequence -Now $now -Sleep $sleep -DeadlineSeconds 5
if (-not $result.Succeeded -or $result.Status -ne "exited" -or $result.History.Count -ne 2) { throw "container stop transition was not synchronized" }

$clock.Value = 0.0; $readyIndex = [pscustomobject]@{ Value = 0 }
$readyRequest = { $readyIndex.Value++; if ($readyIndex.Value -lt 3) { return 503 }; return 200 }.GetNewClosure()
$result = Wait-R14AHttpStatus -ExpectedStatus 200 -Request $readyRequest -Now $now -Sleep $sleep -DeadlineSeconds 5
if (-not $result.Succeeded -or $result.History.Count -ne 3) { throw "HTTP readiness recovery was not synchronized" }

$clock.Value = 0.0
$http503 = Wait-R14AHttpStatus -ExpectedStatus 503 -Request {
    ConvertTo-R14AHttpResponseResult ([pscustomobject]@{ StatusCode = 503 })
} -Now $now -Sleep $sleep -DeadlineSeconds 2
if (-not $http503.Succeeded -or $http503.Status -ne 503 -or $http503.Kind -ne "http") {
    throw "PowerShell HTTP 503 response was not preserved as an HTTP result"
}

$clock.Value = 0.0
$transport = Wait-R14AHttpStatus -ExpectedStatus 503 -Request {
    New-R14AHttpProbeResult 0 "timeout" "timeout_failure"
} -Now $now -Sleep $sleep -DeadlineSeconds 1
if ($transport.Succeeded -or $transport.Status -ne 0 -or $transport.Kind -ne "timeout" -or $transport.Diagnostic -notmatch "last_kind=timeout") {
    throw "Transport/timeout failure was confused with HTTP 503"
}

Write-Output "r14a_container_health_contracts=PASS"
