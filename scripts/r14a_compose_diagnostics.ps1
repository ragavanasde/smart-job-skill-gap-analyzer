# Sanitized, non-destructive diagnostics for a failed R14-A Compose project.
# This helper is deliberately independent of Compose interpolation and never
# removes resources.  It inspects only containers belonging to the exact
# project label supplied by the caller.
. (Join-Path $PSScriptRoot "r14a_native.ps1")

function Get-R14AComposeFailureDiagnostics {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][string]$ProjectName,
        [Parameter(Mandatory = $true)][string]$ComposeFile,
        [int]$ReadinessStatus = 0,
        [string]$Phase = "unknown",
        [scriptblock]$NativeInvoker
    )

    if ($null -eq $NativeInvoker) {
        $NativeInvoker = {
            param([string]$FilePath, [string[]]$Arguments, [bool]$AllowFailure)
            Invoke-R14Native -FilePath $FilePath -Arguments $Arguments -AllowFailure:$AllowFailure
        }
    }

    function Invoke-DiagnosticNative([string[]]$Arguments) {
        return (& $NativeInvoker "docker.exe" $Arguments $true)
    }

    $prefix = @("compose", "-p", $ProjectName, "-f", $ComposeFile)
    $psAll = Invoke-DiagnosticNative ($prefix + @("ps", "--all"))
    $idsResult = Invoke-DiagnosticNative ($prefix + @("ps", "--all", "-q"))
    $psText = ConvertTo-R14NativeDiagnostic -FilePath "docker-compose.ps" -Code $psAll.Code -Output $psAll.Output
    $summaries = @()
    $ids = @($idsResult.Stdout | ForEach-Object { ([string]$_).Trim() } | Where-Object {
        $_ -match '^[0-9a-f]{12,64}$'
    } | Select-Object -Unique)

    foreach ($id in $ids) {
        $inspect = Invoke-DiagnosticNative @("inspect", "--type", "container", $id)
        if (-not $inspect.Succeeded) {
            $summaries += "container=$($id.Substring(0, [Math]::Min(12, $id.Length))); inspect=$($inspect.Diagnostic)"
            continue
        }
        try {
            $objects = @((@($inspect.Stdout) -join [Environment]::NewLine | ConvertFrom-Json))
            if ($objects.Count -ne 1) { throw "unexpected inspect object count" }
            $obj = $objects[0]
            $labels = $obj.Config.Labels
            $label = if ($null -eq $labels) { "" } else { [string]$labels.'com.docker.compose.project' }
            if ($label -ne $ProjectName) {
                $summaries += "container=$($id.Substring(0, [Math]::Min(12, $id.Length))); omitted=label-mismatch"
                continue
            }
            $service = if ($null -eq $labels) { "unknown" } else { [string]$labels.'com.docker.compose.service' }
            if ([string]::IsNullOrWhiteSpace($service)) { $service = "unknown" }
            $state = $obj.State
            $status = if ($null -eq $state) { "unknown" } else { [string]$state.Status }
            $exitCode = if ($null -eq $state) { "unknown" } else { [string]$state.ExitCode }
            $health = "none"
            if ($null -ne $state -and $null -ne $state.Health) { $health = [string]$state.Health.Status }
            $logs = Invoke-DiagnosticNative @("logs", "--tail", "80", $id)
            $logDiagnostic = ConvertTo-R14NativeDiagnostic -FilePath ("docker-logs-" + $service) -Code $logs.Code -Output $logs.Output
            $summaries += "service=$service; status=$status; exit_code=$exitCode; health=$health; logs=$logDiagnostic"
        } catch {
            $summaries += "container=$($id.Substring(0, [Math]::Min(12, $id.Length))); inspect=invalid-sanitized-state"
        }
    }
    if ($summaries.Count -eq 0) { $summaries = @("services=none-or-not-created") }
    return ("project=$ProjectName; phase=$Phase; readiness_status=$ReadinessStatus; " +
        "compose_ps_all=$psText; container_states=" + ($summaries -join " || "))
}
