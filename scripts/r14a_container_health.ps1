# Bounded Docker lifecycle synchronization for the R14-A rehearsal.
# Dot-source this file; it never mutates Docker resources.
. (Join-Path $PSScriptRoot "r14a_native.ps1")

function Convert-R14ADurationSeconds {
    param([object]$Value)

    if ($Value -is [ValueType] -and -not ($Value -is [string])) {
        # Docker inspect serializes Healthcheck durations as nanoseconds.
        return ([double]$Value / 1000000000.0)
    }
    $text = ([string]$Value).Trim()
    if ([string]::IsNullOrWhiteSpace($text) -or $text -eq "0") { return 0.0 }
    if ($text -match '^[0-9]+$') {
        return ([double]$text / 1000000000.0)
    }
    if ($text -notmatch '^([0-9]+(?:\.[0-9]+)?)(ns|us|µs|ms|s|m|h)$') {
        throw "Unsupported Docker healthcheck duration"
    }
    $number = [double]::Parse($Matches[1], [Globalization.CultureInfo]::InvariantCulture)
    switch ($Matches[2]) {
        "ns" { return $number / 1000000000.0 }
        "us" { return $number / 1000000.0 }
        "µs" { return $number / 1000000.0 }
        "ms" { return $number / 1000.0 }
        "s" { return $number }
        "m" { return $number * 60.0 }
        "h" { return $number * 3600.0 }
    }
    throw "Unsupported Docker healthcheck duration"
}

function Get-R14AHealthDeadlineSeconds {
    param([object]$Healthcheck)

    if ($null -eq $Healthcheck -or $null -eq $Healthcheck.Test -or @($Healthcheck.Test).Count -eq 0) {
        return $null
    }
    $interval = Convert-R14ADurationSeconds $Healthcheck.Interval
    $timeout = Convert-R14ADurationSeconds $Healthcheck.Timeout
    $startPeriod = Convert-R14ADurationSeconds $Healthcheck.StartPeriod
    $retries = 1
    try { $retries = [int]$Healthcheck.Retries } catch { $retries = 1 }
    if ($retries -lt 1) { $retries = 1 }

    # Allow the configured start period, every configured retry window and one
    # final probe interval. No fixed sleep or arbitrary one-shot assertion is
    # used; the upper bound is derived from the image healthcheck contract.
    $derived = $startPeriod + (($timeout * $retries) + ($interval * ($retries + 1)))
    if ($derived -le 0) { throw "Docker healthcheck has no usable timing configuration" }
    return [Math]::Ceiling($derived)
}

function Get-R14AHealthLogDiagnostic {
    param([object]$Health)

    if ($null -eq $Health -or $null -eq $Health.Log) { return "health_log=none" }
    $entries = @($Health.Log)
    if ($entries.Count -gt 3) { $entries = $entries[($entries.Count - 3)..($entries.Count - 1)] }
    $parts = @()
    foreach ($entry in $entries) {
        $code = 0
        try { $code = [int]$entry.ExitCode } catch { $code = 1 }
        $safe = ConvertTo-R14NativeDiagnostic -FilePath "docker-health" -Code $code -Output @([string]$entry.Output)
        $parts += $safe
    }
    if ($parts.Count -eq 0) { return "health_log=empty" }
    return "health_log=" + ($parts -join " || ")
}

function Get-R14AHealthHistoryDiagnostic {
    param([object]$History)

    $entries = @($History)
    if ($entries.Count -eq 0) { return "health_history=empty" }
    if ($entries.Count -gt 6) { $entries = $entries[($entries.Count - 6)..($entries.Count - 1)] }
    return "health_history=" + ($entries -join " || ")
}

function Invoke-R14AContainerInspect {
    param(
        [Parameter(Mandatory = $true)][string]$ContainerId,
        [Parameter(Mandatory = $true)][scriptblock]$NativeInvoker
    )
    $result = & $NativeInvoker "docker.exe" @("inspect", "--type", "container", $ContainerId) $true
    if (-not $result.Succeeded) {
        return [pscustomobject]@{
            Succeeded = $false
            Inspection = $null
            Diagnostic = "container_inspect_failed; " + $result.Diagnostic
        }
    }
    $json = (@($result.Stdout) -join [Environment]::NewLine).Trim()
    if ([string]::IsNullOrWhiteSpace($json)) {
        return [pscustomobject]@{
            Succeeded = $false
            Inspection = $null
            Diagnostic = "container_inspect_failed; empty_json"
        }
    }
    try { $objects = @(ConvertFrom-Json -InputObject $json) }
    catch {
        return [pscustomobject]@{
            Succeeded = $false
            Inspection = $null
            Diagnostic = "container_inspect_failed; malformed_json"
        }
    }
    if ($objects.Count -ne 1) {
        return [pscustomobject]@{
            Succeeded = $false
            Inspection = $null
            Diagnostic = "container_inspect_failed; unexpected_object_count"
        }
    }
    return [pscustomobject]@{
        Succeeded = $true
        Inspection = $objects[0]
        Diagnostic = "container_inspect=PASS"
    }
}

function Wait-R14AContainerHealth {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][string]$ContainerId,
        [scriptblock]$NativeInvoker,
        [scriptblock]$Now,
        [scriptblock]$Sleep,
        [double]$PollSeconds = 0.5,
        [double]$DeadlineSeconds = 0
    )

    if ($null -eq $NativeInvoker) {
        $NativeInvoker = {
            param([string]$FilePath, [string[]]$Arguments, [bool]$AllowFailure)
            Invoke-R14Native -FilePath $FilePath -Arguments $Arguments -AllowFailure:$AllowFailure
        }
    }
    if ($null -eq $Now) {
        $Now = { [Diagnostics.Stopwatch]::GetTimestamp() / [double][Diagnostics.Stopwatch]::Frequency }
    }
    if ($null -eq $Sleep) {
        $Sleep = { param([double]$Seconds) Start-Sleep -Milliseconds ([int]([Math]::Max(1, $Seconds * 1000.0))) }
    }
    if ($PollSeconds -le 0) { throw "Container health poll interval must be positive" }

    $started = [double](& $Now)
    $deadline = if ($DeadlineSeconds -gt 0) { $DeadlineSeconds } else { $null }
    $history = New-Object System.Collections.Generic.List[string]
    $attempts = 0
    $lastInspection = $null

    while ($true) {
        $attempts++
        $inspectionResult = Invoke-R14AContainerInspect -ContainerId $ContainerId -NativeInvoker $NativeInvoker
        if (-not $inspectionResult.Succeeded) {
            return [pscustomobject]@{
                Succeeded = $false; Status = "inspect_failed"; Health = "unknown";
                Attempts = $attempts; ElapsedSeconds = ([double](& $Now) - $started);
                DeadlineSeconds = $deadline; History = @($history); Inspection = $null;
                Diagnostic = $inspectionResult.Diagnostic
            }
        }
        $lastInspection = $inspectionResult.Inspection
        $state = $lastInspection.State
        if ($null -eq $state) {
            return [pscustomobject]@{
                Succeeded = $false; Status = "unknown"; Health = "unknown";
                Attempts = $attempts; ElapsedSeconds = ([double](& $Now) - $started);
                DeadlineSeconds = $deadline; History = @($history); Inspection = $lastInspection;
                Diagnostic = "container_inspect_failed; missing_state"
            }
        }
        $status = if ($null -eq $state) { "unknown" } else { ([string]$state.Status).ToLowerInvariant() }
        $health = if ($null -eq $state -or $null -eq $state.Health) { "none" } else { ([string]$state.Health.Status).ToLowerInvariant() }
        $elapsed = [double](& $Now) - $started

        if ($null -eq $deadline) {
            try { $deadline = Get-R14AHealthDeadlineSeconds $lastInspection.Config.Healthcheck }
            catch {
                return [pscustomobject]@{
                    Succeeded = $false; Status = $status; Health = $health;
                    Attempts = $attempts; ElapsedSeconds = $elapsed; DeadlineSeconds = $null;
                    History = @($history); Inspection = $lastInspection;
                    Diagnostic = "missing_or_invalid_health_configuration"
                }
            }
            if ($null -eq $deadline) {
                return [pscustomobject]@{
                    Succeeded = $false; Status = $status; Health = $health;
                    Attempts = $attempts; ElapsedSeconds = $elapsed; DeadlineSeconds = $null;
                    History = @($history); Inspection = $lastInspection;
                    Diagnostic = "missing_health_configuration"
                }
            }
        }

        $history.Add(("status=$status; health=$health; elapsed_seconds=" + [Math]::Round($elapsed, 3)))
        if ($status -eq "exited" -or $status -eq "dead") {
            return [pscustomobject]@{
                Succeeded = $false; Status = $status; Health = $health;
                Attempts = $attempts; ElapsedSeconds = $elapsed; DeadlineSeconds = $deadline;
                History = @($history); Inspection = $lastInspection;
                Diagnostic = "container=$status; " + (Get-R14AHealthHistoryDiagnostic $history) + "; " + (Get-R14AHealthLogDiagnostic $state.Health)
            }
        }
        if ($health -eq "healthy") {
            return [pscustomobject]@{
                Succeeded = $true; Status = $status; Health = $health;
                Attempts = $attempts; ElapsedSeconds = $elapsed; DeadlineSeconds = $deadline;
                History = @($history); Inspection = $lastInspection;
                Diagnostic = "container_health=healthy; attempts=$attempts"
            }
        }
        if ($health -eq "unhealthy") {
            return [pscustomobject]@{
                Succeeded = $false; Status = $status; Health = $health;
                Attempts = $attempts; ElapsedSeconds = $elapsed; DeadlineSeconds = $deadline;
                History = @($history); Inspection = $lastInspection;
                Diagnostic = "container_health=unhealthy; " + (Get-R14AHealthHistoryDiagnostic $history) + "; " + (Get-R14AHealthLogDiagnostic $state.Health)
            }
        }
        if ($health -ne "starting") {
            return [pscustomobject]@{
                Succeeded = $false; Status = $status; Health = $health;
                Attempts = $attempts; ElapsedSeconds = $elapsed; DeadlineSeconds = $deadline;
                History = @($history); Inspection = $lastInspection;
                Diagnostic = "unknown_health_state=$health; " + (Get-R14AHealthHistoryDiagnostic $history) + "; " + (Get-R14AHealthLogDiagnostic $state.Health)
            }
        }
        if ($elapsed -ge $deadline) {
            return [pscustomobject]@{
                Succeeded = $false; Status = $status; Health = $health;
                Attempts = $attempts; ElapsedSeconds = $elapsed; DeadlineSeconds = $deadline;
                History = @($history); Inspection = $lastInspection;
                Diagnostic = "health_deadline_exceeded; " + (Get-R14AHealthHistoryDiagnostic $history) + "; " + (Get-R14AHealthLogDiagnostic $state.Health)
            }
        }
        & $Sleep $PollSeconds
    }
}

function Wait-R14AContainerState {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][string]$ContainerId,
        [Parameter(Mandatory = $true)][string[]]$DesiredStates,
        [scriptblock]$NativeInvoker,
        [scriptblock]$Now,
        [scriptblock]$Sleep,
        [double]$DeadlineSeconds = 20,
        [double]$PollSeconds = 0.5
    )

    if ($null -eq $NativeInvoker) {
        $NativeInvoker = {
            param([string]$FilePath, [string[]]$Arguments, [bool]$AllowFailure)
            Invoke-R14Native -FilePath $FilePath -Arguments $Arguments -AllowFailure:$AllowFailure
        }
    }
    if ($null -eq $Now) {
        $Now = { [Diagnostics.Stopwatch]::GetTimestamp() / [double][Diagnostics.Stopwatch]::Frequency }
    }
    if ($null -eq $Sleep) {
        $Sleep = { param([double]$Seconds) Start-Sleep -Milliseconds ([int]([Math]::Max(1, $Seconds * 1000.0))) }
    }

    $started = [double](& $Now)
    $history = New-Object System.Collections.Generic.List[string]
    while ($true) {
        $inspectionResult = Invoke-R14AContainerInspect -ContainerId $ContainerId -NativeInvoker $NativeInvoker
        if (-not $inspectionResult.Succeeded) {
            return [pscustomobject]@{ Succeeded = $false; History = @($history); Diagnostic = $inspectionResult.Diagnostic }
        }
        if ($null -eq $inspectionResult.Inspection.State) {
            return [pscustomobject]@{ Succeeded = $false; Status = "unknown"; History = @($history); Inspection = $inspectionResult.Inspection; Diagnostic = "container_state_missing" }
        }
        $status = ([string]$inspectionResult.Inspection.State.Status).ToLowerInvariant()
        $elapsed = [double](& $Now) - $started
        $history.Add(("status=$status; elapsed_seconds=" + [Math]::Round($elapsed, 3)))
        if ($DesiredStates -contains $status) {
            return [pscustomobject]@{ Succeeded = $true; Status = $status; History = @($history); Inspection = $inspectionResult.Inspection; Diagnostic = "container_state=$status" }
        }
        if ($elapsed -ge $DeadlineSeconds) {
            return [pscustomobject]@{ Succeeded = $false; Status = $status; History = @($history); Inspection = $inspectionResult.Inspection; Diagnostic = "container_state_deadline_exceeded; last_state=$status" }
        }
        & $Sleep $PollSeconds
    }
}

function New-R14AHttpProbeResult {
    param(
        [int]$Status,
        [ValidateSet("http", "transport", "timeout")][string]$Kind,
        [string]$Diagnostic
    )
    return [pscustomobject]@{
        Status = $Status
        Kind = $Kind
        Diagnostic = $Diagnostic
    }
}

function ConvertTo-R14AHttpResponseResult {
    param([object]$Response)

    if ($null -eq $Response) {
        return New-R14AHttpProbeResult 0 "transport" "transport_no_response"
    }
    try {
        $status = [int]$Response.StatusCode
        return New-R14AHttpProbeResult $status "http" ("http_status=$status")
    } catch {
        return New-R14AHttpProbeResult 0 "transport" "transport_response_status_unavailable"
    }
}

function Get-R14AHttpProbe {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][Uri]$Uri,
        [int]$TimeoutMilliseconds = 3000
    )

    $request = [System.Net.HttpWebRequest]::Create($Uri)
    $request.Method = "GET"
    $request.Timeout = $TimeoutMilliseconds
    $response = $null
    try {
        $response = [System.Net.HttpWebResponse]$request.GetResponse()
        return ConvertTo-R14AHttpResponseResult $response
    } catch [System.Net.WebException] {
        # PowerShell 5.1 surfaces non-2xx responses as WebException.  A
        # response object means HTTP (including 503), whereas a null response
        # means transport failure or timeout; never collapse those into an
        # invented HTTP status.
        $response = $_.Exception.Response
        if ($null -ne $response) {
            return ConvertTo-R14AHttpResponseResult $response
        }
        $kind = if ($_.Exception.Status -eq [System.Net.WebExceptionStatus]::Timeout) { "timeout" } else { "transport" }
        return New-R14AHttpProbeResult 0 $kind ("$kind`_failure")
    } catch {
        return New-R14AHttpProbeResult 0 "transport" "transport_failure"
    } finally {
        if ($null -ne $response) { $response.Dispose() }
    }
}

function Wait-R14AHttpStatus {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][int]$ExpectedStatus,
        [Parameter(Mandatory = $true)][scriptblock]$Request,
        [scriptblock]$Now,
        [scriptblock]$Sleep,
        [double]$DeadlineSeconds = 90,
        [double]$PollSeconds = 0.5
    )

    if ($null -eq $Now) {
        $Now = { [Diagnostics.Stopwatch]::GetTimestamp() / [double][Diagnostics.Stopwatch]::Frequency }
    }
    if ($null -eq $Sleep) {
        $Sleep = { param([double]$Seconds) Start-Sleep -Milliseconds ([int]([Math]::Max(1, $Seconds * 1000.0))) }
    }
    if ($DeadlineSeconds -le 0 -or $PollSeconds -le 0) { throw "HTTP readiness timings must be positive" }

    $started = [double](& $Now)
    $history = New-Object System.Collections.Generic.List[string]
    while ($true) {
        $status = 0
        $kind = "transport"
        $probeDiagnostic = "transport_failure"
        try {
            $probe = & $Request
            if ($probe -is [int] -or $probe -is [long]) {
                $status = [int]$probe
                $kind = if ($status -eq 0) { "transport" } else { "http" }
                $probeDiagnostic = "status=$status"
            } elseif ($null -ne $probe -and $null -ne $probe.PSObject.Properties["Status"]) {
                $status = [int]$probe.Status
                if ($null -ne $probe.PSObject.Properties["Kind"]) { $kind = [string]$probe.Kind }
                if ($null -ne $probe.PSObject.Properties["Diagnostic"]) { $probeDiagnostic = [string]$probe.Diagnostic }
            }
        } catch { $kind = "transport"; $probeDiagnostic = "transport_exception" }
        $elapsed = [double](& $Now) - $started
        $history.Add(("status=$status; kind=$kind; elapsed_seconds=" + [Math]::Round($elapsed, 3)))
        if ($status -eq $ExpectedStatus) {
            return [pscustomobject]@{ Succeeded = $true; Status = $status; Kind = $kind; History = @($history); Diagnostic = $probeDiagnostic }
        }
        if ($elapsed -ge $DeadlineSeconds) {
            return [pscustomobject]@{ Succeeded = $false; Status = $status; Kind = $kind; History = @($history); Diagnostic = "http_deadline_exceeded; expected_status=$ExpectedStatus; last_status=$status; last_kind=$kind; last_probe=$probeDiagnostic; " + (Get-R14AHealthHistoryDiagnostic $history) }
        }
        & $Sleep $PollSeconds
    }
}
