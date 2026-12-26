# PowerShell 5.1-compatible native process wrapper. Native stderr is
# diagnostic output, not a failure signal; only the process exit code decides
# success. The wrapper never throws for a process result: callers must inspect
# Code/Succeeded, which preserves diagnostics even when a command fails.
function ConvertTo-R14NativeDiagnostic {
    param(
        [string]$FilePath,
        [int]$Code,
        [object[]]$Output
    )
    $lines = @($Output | ForEach-Object { [string]$_ } | Where-Object {
        -not [string]::IsNullOrWhiteSpace($_)
    })
    if ($lines.Count -gt 8) { $lines = $lines[($lines.Count - 8)..($lines.Count - 1)] }
    $text = ($lines -join " | ")
    if ($text.Length -gt 3000) { $text = $text.Substring($text.Length - 3000) }
    # Keep useful stderr while preventing credentials, bearer values and URLs
    # with embedded secrets from becoming diagnostics.
    $text = $text -replace '(?i)(postgres(?:ql)?(?:\+[^:]+)?://)[^\s''"]+', '$1<redacted>'
    $text = $text -replace '(?i)([A-Z0-9_]*(?:PASSWORD|TOKEN|SECRET|API[_-]?KEY|PRIVATE[_-]?KEY)[A-Z0-9_]*)\s*[:=]\s*[^\s,;|]+', '$1=<redacted>'
    $text = $text -replace '(?i)(password|passwd|token|secret|api[_-]?key|authorization|private[_-]?key)\s*[:=]\s*[^\s,;|]+', '$1=<redacted>'
    $text = $text -replace '(?i)(Bearer\s+)[^\s,;|]+', '$1<redacted>'
    if ([string]::IsNullOrWhiteSpace($text)) { $text = 'no stderr/output captured' }
    $leaf = Split-Path -Leaf $FilePath
    return ("command=$leaf; exit_code=$Code; diagnostic=$text")
}

function Invoke-R14Native {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [string[]]$Arguments = @(),
        # Retained for call-site compatibility. Results are always returned so
        # a caller can inspect the code and sanitized diagnostic first.
        [switch]$AllowFailure
    )
    $previousAction = $ErrorActionPreference
    $stdout = @()
    $stderr = @()
    $exitCode = 127
    $process = $null
    try {
        function ConvertTo-WindowsArgument([string]$Value) {
            if ($null -eq $Value -or $Value.Length -eq 0) { return '""' }
            if ($Value -notmatch '[\s"]') { return $Value }
            # CommandLineToArgvW-compatible escaping for ProcessStartInfo on
            # Windows PowerShell 5.1. This preserves embedded quotes in shell
            # commands without using PowerShell's native invocation parser.
            $escaped = $Value -replace '(\\*)"', '$1$1\"'
            $escaped = $escaped -replace '(\\+)$', '$1$1'
            return ('"' + $escaped + '"')
        }

        $available = (Get-Command $FilePath -ErrorAction SilentlyContinue) -ne $null
        if (-not $available -and -not (Test-Path -LiteralPath $FilePath)) {
            $stderr = @("executable not found: $FilePath")
        } else {
            $psi = New-Object System.Diagnostics.ProcessStartInfo
            $psi.FileName = $FilePath
            $psi.Arguments = (($Arguments | ForEach-Object { ConvertTo-WindowsArgument ([string]$_) }) -join ' ')
            $psi.UseShellExecute = $false
            $psi.CreateNoWindow = $true
            $psi.RedirectStandardOutput = $true
            $psi.RedirectStandardError = $true
            $process = New-Object System.Diagnostics.Process
            $process.StartInfo = $psi
            if (-not $process.Start()) { throw "unable to start executable: $FilePath" }
            $stdoutTask = $process.StandardOutput.ReadToEndAsync()
            $stderrTask = $process.StandardError.ReadToEndAsync()
            $process.WaitForExit()
            $exitCode = [int]$process.ExitCode
            $stdoutText = $stdoutTask.Result
            $stderrText = $stderrTask.Result
            if (-not [string]::IsNullOrEmpty($stdoutText)) { $stdout = @($stdoutText -split "\r?\n" | Where-Object { $_ -ne '' }) }
            if (-not [string]::IsNullOrEmpty($stderrText)) { $stderr = @($stderrText -split "\r?\n" | Where-Object { $_ -ne '' }) }
        }
    } catch {
        $stderr += $_.Exception.Message
    } finally {
        if ($null -ne $process) { $process.Dispose() }
        $ErrorActionPreference = $previousAction
    }
    $output = @($stdout) + @($stderr)
    $diagnostic = ConvertTo-R14NativeDiagnostic -FilePath $FilePath -Code $exitCode -Output $output
    [pscustomobject]@{
        Code = $exitCode
        Succeeded = ($exitCode -eq 0)
        Output = $output
        Stdout = $stdout
        Stderr = $stderr
        Diagnostic = $diagnostic
    }
}

function Assert-R14NativeSuccess {
    param(
        [Parameter(Mandatory = $true)]$Result,
        [Parameter(Mandatory = $true)][string]$Operation
    )
    if (-not $Result.Succeeded) {
        throw "$Operation failed; $($Result.Diagnostic)"
    }
    return $Result
}
