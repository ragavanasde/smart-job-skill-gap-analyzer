# Label-bound, Compose-independent recovery for one disposable R14-A project.
# Dot-source this file; it performs no work until Invoke-R14AProjectRecovery is
# called. It never removes images or uses a global Docker prune.
. (Join-Path $PSScriptRoot "r14a_native.ps1")

function Invoke-R14AProjectRecovery {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)]
        [ValidatePattern('^sjsg-r14a-[a-z0-9-]{12,64}$')]
        [string]$ProjectName,
        [scriptblock]$NativeInvoker
    )

    if ($null -eq $NativeInvoker) {
        $NativeInvoker = {
            param([string]$FilePath, [string[]]$Arguments, [bool]$AllowFailure)
            Invoke-R14Native -FilePath $FilePath -Arguments $Arguments -AllowFailure:$AllowFailure
        }
    }

    function Invoke-RecoveryNative([string[]]$Arguments) {
        return (& $NativeInvoker "docker.exe" $Arguments $true)
    }

    function Get-InspectionObject([object]$Result, [string]$Kind, [string]$ResourceId) {
        if (-not $Result.Succeeded) {
            return $null
        }
        $json = (@($Result.Stdout) -join [Environment]::NewLine).Trim()
        if ([string]::IsNullOrWhiteSpace($json)) {
            throw "Refusing $Kind cleanup: Docker inspect returned no JSON for resource $ResourceId"
        }
        try {
            $objects = @(ConvertFrom-Json -InputObject $json)
        } catch {
            throw "Refusing $Kind cleanup: Docker inspect returned invalid JSON for resource $ResourceId"
        }
        if ($objects.Count -ne 1) {
            throw "Refusing $Kind cleanup: Docker inspect returned an unexpected object count for resource $ResourceId"
        }
        return $objects[0]
    }

    function Get-ProjectLabel([object]$Inspection, [string]$Kind) {
        if ($Kind -eq "container") { $labels = $Inspection.Config.Labels }
        else { $labels = $Inspection.Labels }
        if ($null -eq $labels) { return $null }
        return [string]$labels.'com.docker.compose.project'
    }

    function New-Failure([object]$Result, [string]$Operation) {
        [pscustomobject]@{
            Code = [int]$Result.Code
            Succeeded = $false
            Resources = 0
            Diagnostic = "$Operation failed; $($Result.Diagnostic)"
        }
    }

    # Do not use a Go template here. PowerShell 5.1 can strip embedded quotes
    # from native arguments; the daemon probe only needs the exit code.
    $info = Invoke-RecoveryNative @("info")
    if (-not $info.Succeeded) { return (New-Failure $info "Docker daemon probe") }

    $resourceSets = @{}
    foreach ($kind in @("container", "network", "volume")) {
        $listArgs = switch ($kind) {
            "container" { @("ps", "-aq", "--filter", "label=com.docker.compose.project=$ProjectName") }
            "network" { @("network", "ls", "-q", "--filter", "label=com.docker.compose.project=$ProjectName") }
            "volume" { @("volume", "ls", "-q", "--filter", "label=com.docker.compose.project=$ProjectName") }
        }
        $listed = Invoke-RecoveryNative $listArgs
        if (-not $listed.Succeeded) { return (New-Failure $listed "List $kind resources") }
        $volumePrefix = [regex]::Escape($ProjectName) + '[_-]'
        $resourceSets[$kind] = @($listed.Stdout | ForEach-Object { ([string]$_).Trim() } | Where-Object {
            if ([string]::IsNullOrWhiteSpace($_)) { return $false }
            if ($kind -eq "volume") { return $_ -match ("^" + $volumePrefix + "[A-Za-z0-9_.-]+$") }
            return $_ -match '^[0-9a-f]{12,64}$'
        } | Select-Object -Unique)
    }

    $total = ($resourceSets.Values | ForEach-Object { $_.Count } | Measure-Object -Sum).Sum
    if ($null -eq $total) { $total = 0 }

    # Verify every candidate's exact Compose project label before any removal.
    # A missing/mismatched label fails closed and leaves all resources intact.
    foreach ($id in $resourceSets["container"]) {
        $inspected = Invoke-RecoveryNative @("inspect", "--type", "container", $id)
        if (-not $inspected.Succeeded) { return (New-Failure $inspected "Inspect container ownership") }
        $inspectionObject = Get-InspectionObject $inspected "container" $id
        if ((Get-ProjectLabel $inspectionObject "container") -ne $ProjectName) {
            throw "Refusing container cleanup: project label mismatch for resource $id"
        }
    }
    foreach ($kind in @("network", "volume")) {
        foreach ($id in $resourceSets[$kind]) {
            $inspected = Invoke-RecoveryNative @("inspect", $id)
            if (-not $inspected.Succeeded) { return (New-Failure $inspected "Inspect $kind ownership") }
            $inspectionObject = Get-InspectionObject $inspected $kind $id
            if ((Get-ProjectLabel $inspectionObject $kind) -ne $ProjectName) {
                throw "Refusing $kind cleanup: project label mismatch for resource $id"
            }
        }
    }

    foreach ($id in $resourceSets["container"]) {
        $removed = Invoke-RecoveryNative @("rm", "-f", $id)
        if (-not $removed.Succeeded) { return (New-Failure $removed "Remove owned container") }
    }
    foreach ($id in $resourceSets["network"]) {
        $removed = Invoke-RecoveryNative @("network", "rm", $id)
        if (-not $removed.Succeeded) { return (New-Failure $removed "Remove owned network") }
    }
    foreach ($id in $resourceSets["volume"]) {
        $removed = Invoke-RecoveryNative @("volume", "rm", $id)
        if (-not $removed.Succeeded) { return (New-Failure $removed "Remove owned volume") }
    }

    [pscustomobject]@{
        Code = 0
        Succeeded = $true
        Resources = [int]$total
        Diagnostic = "project=$ProjectName; resources_removed=$total"
    }
}
