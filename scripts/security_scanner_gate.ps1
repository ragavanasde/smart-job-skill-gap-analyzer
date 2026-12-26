[CmdletBinding()]
param(
    # Optional owner-supplied, offline-only wheelhouse. The manifest must
    # include pinned application dependencies and scanner packages. It is
    # installed only in a temporary venv, never in .venv or the app environment.
    [string]$Wheelhouse = "",
    [string]$Manifest = "",
    [string]$ManifestSha256 = "",
    # Optional owner-supplied Gitleaks release binary.  A SHA-256 is mandatory
    # so a random executable cannot become a release gate dependency.
    [string]$GitleaksPath = "",
    [string]$GitleaksSha256 = ""
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$repoRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
$python = Join-Path $repoRoot ".venv\Scripts\python.exe"
$exitCode = 1
$blocked = $false
$tempRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("sjsg-security-scanners-" + [Guid]::NewGuid().ToString("N"))

function Fail([string]$Message) {
    throw $Message
}

function Invoke-Checked([string]$Label, [scriptblock]$Operation) {
    & $Operation
    if ($LASTEXITCODE -ne 0) { Fail "$Label failed with exit code $LASTEXITCODE" }
}

function Assert-HashPinnedManifest([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { Fail "scanner manifest is missing" }
    $lines = Get-Content -LiteralPath $Path | Where-Object {
        $trimmed = $_.Trim()
        $trimmed -and -not $trimmed.StartsWith("#") -and -not $trimmed.StartsWith("--")
    }
    if (-not $lines -or ($lines | Where-Object { $_ -notmatch "--hash=sha256:[0-9a-fA-F]{64}" })) {
        Fail "scanner manifest must contain SHA-256 hashes for every requirement"
    }
}

try {
    if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { Fail "repository Python environment is missing" }
    New-Item -ItemType Directory -Path $tempRoot -Force | Out-Null

    if (($Wheelhouse -and -not $Manifest) -or ($Manifest -and -not $Wheelhouse)) {
        Fail "Wheelhouse and Manifest must be supplied together"
    }

    if ($Manifest) {
        if (-not $ManifestSha256 -or $ManifestSha256 -notmatch "^[0-9a-fA-F]{64}$") {
            Fail "Manifest requires a 64-character SHA-256"
        }
        Assert-HashPinnedManifest $Manifest
        $manifestHash = (Get-FileHash -LiteralPath $Manifest -Algorithm SHA256).Hash
        if ($manifestHash -ine $ManifestSha256) { Fail "scanner manifest hash mismatch" }
        if (-not (Test-Path -LiteralPath $Wheelhouse -PathType Container)) { Fail "scanner wheelhouse is missing" }
        $scannerPython = Join-Path $tempRoot "venv\Scripts\python.exe"
        Invoke-Checked "scanner venv creation" { & $python -m venv (Join-Path $tempRoot "venv") }
        Invoke-Checked "offline scanner installation" {
            & $scannerPython -m pip install --no-index --require-hashes --find-links $Wheelhouse -r $Manifest
        }
        $env:PATH = (Join-Path $tempRoot "venv\Scripts") + [IO.Path]::PathSeparator + $env:PATH
        Write-Output "scanner_installation=PASS isolated-temp-venv"
    }
    else {
        Write-Output "scanner_installation=DEFERRED owner-hash-pinned-wheelhouse-not-supplied"
    }

    if ($GitleaksPath) {
        if (-not $GitleaksSha256 -or $GitleaksSha256 -notmatch "^[0-9a-fA-F]{64}$") {
            Fail "GitleaksPath requires a 64-character SHA-256"
        }
        if (-not (Test-Path -LiteralPath $GitleaksPath -PathType Leaf)) { Fail "Gitleaks binary is missing" }
        $actual = (Get-FileHash -LiteralPath $GitleaksPath -Algorithm SHA256).Hash
        if ($actual -ine $GitleaksSha256) { Fail "Gitleaks binary hash mismatch" }
        $env:PATH = (Split-Path -Parent $GitleaksPath) + [IO.Path]::PathSeparator + $env:PATH
        Write-Output "gitleaks_binary=PASS sha256-verified"
    }

    Push-Location $repoRoot
    try {
        $output = (& $python "scripts\dependency_audit.py" --run-scanners 2>&1 | Out-String)
        $scannerExit = $LASTEXITCODE
        # dependency_audit emits only sanitized status markers.  Preserve them
        # verbatim so owners can distinguish missing tools, findings and errors.
        Write-Output $output.TrimEnd()
        if ($scannerExit -ne 0) {
            Fail "one or more installed scanners reported a failure"
        }
        if ($output -match "(?m)^(pip_audit|pip_licenses|gitleaks|license_inventory|vulnerability_scan)=DEFERRED") {
            $blocked = $true
            Write-Output "e5_scanner_gate=BLOCKED; reason=mandatory scanner unavailable"
            $exitCode = 2
        }
        else {
            Write-Output "e5_scanner_gate=PASS"
            $exitCode = 0
        }
    }
    finally { Pop-Location }
}
catch {
    $exitCode = 1
    [Console]::Error.WriteLine("e5_scanner_gate=FAIL; reason=$($_.Exception.Message)")
}
finally {
    if (Test-Path -LiteralPath $tempRoot) {
        Remove-Item -LiteralPath $tempRoot -Recurse -Force -ErrorAction SilentlyContinue
    }
}
exit $exitCode
