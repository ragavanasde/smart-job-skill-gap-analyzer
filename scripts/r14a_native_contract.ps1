[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "r14a_native.ps1")

$success = Invoke-R14Native "cmd.exe" @("/d", "/c", "echo diagnostic 1>&2 & exit /b 0")
if (-not $success.Succeeded -or $success.Code -ne 0 -or (($success.Stderr -join " ") -notmatch "diagnostic")) {
    throw "Native stderr from a successful command was not captured"
}
if (($success.Stdout -join " ") -match "diagnostic") {
    throw "Native stderr leaked into stdout"
}

$quotedArgument = Invoke-R14Native "powershell.exe" @(
    "-NoLogo", "-NoProfile", "-NonInteractive", "-Command",
    '[Console]::Write("argument with spaces")'
)
if (-not $quotedArgument.Succeeded -or (($quotedArgument.Stdout -join "") -ne "argument with spaces")) {
    throw "Native argument serialization did not preserve a quoted argument"
}

$expectedFailure = Invoke-R14Native "cmd.exe" @("/d", "/c", "echo expected-failure 1>&2 & exit /b 7") -AllowFailure
if ($expectedFailure.Succeeded -or $expectedFailure.Code -ne 7 -or (($expectedFailure.Stderr -join " ") -notmatch "expected-failure") -or $expectedFailure.Diagnostic -notmatch "expected-failure") {
    throw "Native failure exit code or diagnostic was not preserved"
}

$inspectableFailure = Invoke-R14Native "cmd.exe" @("/d", "/c", "echo inspectable-failure 1>&2 & exit /b 9")
if ($inspectableFailure.Succeeded -or $inspectableFailure.Code -ne 9 -or $inspectableFailure.Diagnostic -notmatch "inspectable-failure") {
    throw "Native failure was thrown before its result could be inspected"
}

$tracebackFailure = Invoke-R14Native "cmd.exe" @("/d", "/c", "echo Traceback (most recent call last^) 1>&2 & echo constraint failure 1>&2 & exit /b 1")
if ($tracebackFailure.Succeeded -or $tracebackFailure.Code -ne 1 -or $tracebackFailure.Diagnostic -notmatch "constraint failure") {
    throw "Traceback diagnostics or the native exit code were truncated"
}

$partialCleanup = Invoke-R14Native "cmd.exe" @("/d", "/c", "echo cleanup-diagnostic 1>&2 & exit /b 0")
if (-not $partialCleanup.Succeeded -or $partialCleanup.Code -ne 0 -or $partialCleanup.Diagnostic -notmatch "cleanup-diagnostic") {
    throw "Partial-cleanup diagnostic was not retained"
}

$redacted = Invoke-R14Native "cmd.exe" @("/d", "/c", "echo JWT_SECRET_KEY=secret-value 1>&2 & exit /b 4") -AllowFailure
if ($redacted.Diagnostic -match "secret-value" -or $redacted.Diagnostic -notmatch "JWT_SECRET_KEY=<redacted>") {
    throw "Credential-like native diagnostics were not redacted"
}

$missing = Invoke-R14Native "r14a-command-that-does-not-exist.exe" @() -AllowFailure
if ($missing.Succeeded -or $missing.Code -eq 0 -or $missing.Diagnostic -notmatch "not found") {
    throw "Missing native command did not fail with a sanitized diagnostic"
}

Write-Output "r14a_native_contracts=PASS"
