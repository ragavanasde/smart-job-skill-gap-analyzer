[CmdletBinding()]
param(
    [ValidateSet("Initialize", "Restore", "Update", "SelfTest")]
    [string]$Action = "Restore",
    [ValidateSet("Development", "Provisioning", "E2E", "All")]
    [string]$Scope = "All"
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
Add-Type -AssemblyName System.Security
$script:RepoRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
$script:StoreRoot = Join-Path $env:LOCALAPPDATA "SmartJobSkillGapAnalyzer\dev-secrets"
$script:VaultPath = Join-Path $script:StoreRoot "isolated-e2e.v1.json"
$script:Entropy = [Text.Encoding]::UTF8.GetBytes("sjsg.isolated-e2e.v1|current-user|2026-12")
$script:DatabaseName = "sjsg_e2e_r7_isolated"
$script:PytestDatabaseName = "sjsg_pytest_r7_isolated"
$script:DevelopmentNames = @(
    "PGPASSWORD", "JWT_SECRET_KEY", "AUTH_ABUSE_HMAC_KEY",
    "MFA_TOTP_ACTIVE_KEY_VERSION", "MFA_TOTP_KEYS", "RESUME_LOCAL_STORAGE_ROOT",
    "SJSG_E2E_DATABASE_NAME", "SJSG_E2E_DATABASE_URL"
)
$script:IdentityNames = @(
    "SJSG_E2E_CANDIDATE_EMAIL", "SJSG_E2E_CANDIDATE_PASSWORD",
    "SJSG_E2E_ADMIN_EMAIL", "SJSG_E2E_ADMIN_PASSWORD",
    "SJSG_E2E_EMPLOYER_EMAIL", "SJSG_E2E_EMPLOYER_PASSWORD"
)
$script:PytestNames = @("SJSG_PYTEST_DATABASE_NAME", "SJSG_PYTEST_DATABASE_URL")
$script:ProvisioningNames = @($script:IdentityNames + $script:PytestNames)
$script:E2EFinalNames = @(
    "SJSG_E2E_CANDIDATE_ID", "SJSG_E2E_ADMIN_ID", "SJSG_E2E_ADMIN_TOTP_SECRET",
    "SJSG_E2E_EMPLOYER_ID", "SJSG_E2E_EMPLOYER_TOTP_SECRET",
    "SJSG_E2E_EMPLOYER_ORGANIZATION_ID", "SJSG_E2E_EMPLOYER_PUBLICATION_ID"
)
$script:OptionalNames = @("MFA_TOTP_REVOKED_KEY_VERSIONS", "SJSG_E2E_CANDIDATE_TOTP_SECRET", "SJSG_E2E_ADMIN_RECOVERY_CODES", "SJSG_E2E_EMPLOYER_RECOVERY_CODES")
$script:AllNames = @($script:DevelopmentNames + $script:ProvisioningNames + $script:E2EFinalNames + $script:OptionalNames)

function Write-Status([string]$Message) { Write-Host "[sjsg-e2e-vault] $Message" }
function Fail([string]$Message) { throw $Message }

function New-RandomBase64Url([int]$Bytes) {
    $buffer = New-Object byte[] $Bytes
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($buffer); return [Convert]::ToBase64String($buffer).TrimEnd("=").Replace("+", "-").Replace("/", "_") }
    finally { $rng.Dispose(); [Array]::Clear($buffer, 0, $buffer.Length) }
}

function Set-PrivateAcl([string]$Path, [switch]$Directory) {
    $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User
    if ($Directory) {
        $security = New-Object Security.AccessControl.DirectorySecurity
        $rule = New-Object Security.AccessControl.FileSystemAccessRule($sid, "FullControl", "ContainerInherit,ObjectInherit", "None", "Allow")
    } else {
        $security = New-Object Security.AccessControl.FileSecurity
        $rule = New-Object Security.AccessControl.FileSystemAccessRule($sid, "FullControl", "Allow")
    }
    $security.SetOwner($sid)
    $security.SetAccessRuleProtection($true, $false)
    [void]$security.AddAccessRule($rule)
    if ($Directory) { [IO.Directory]::SetAccessControl($Path, $security) }
    else { [IO.File]::SetAccessControl($Path, $security) }
}

function Assert-PrivateAcl([string]$Path, [switch]$Directory) {
    $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    $security = if ($Directory) { [IO.Directory]::GetAccessControl($Path) } else { [IO.File]::GetAccessControl($Path) }
    if (-not $security.AreAccessRulesProtected) { Fail "The isolated vault ACL permits inherited access." }
    $rules = @($security.GetAccessRules($true, $false, [Security.Principal.SecurityIdentifier]))
    if (@($rules | Where-Object { $_.AccessControlType -eq "Allow" -and $_.IdentityReference.Value -ne $sid }).Count -ne 0) {
        Fail "The isolated vault ACL permits another principal."
    }
    if (@($rules | Where-Object { $_.AccessControlType -eq "Allow" -and $_.IdentityReference.Value -eq $sid }).Count -eq 0) {
        Fail "The isolated vault ACL does not grant the current user access."
    }
}

function Write-Vault([hashtable]$Values, [string]$Path = $script:VaultPath) {
    $payloadBytes = [Text.Encoding]::UTF8.GetBytes((@{Schema=1; Values=$Values} | ConvertTo-Json -Depth 6 -Compress))
    try {
        $cipher = [Security.Cryptography.ProtectedData]::Protect($payloadBytes, $script:Entropy, "CurrentUser")
        $document = @{Schema=1; Protection="Windows-DPAPI-CurrentUser"; Ciphertext=[Convert]::ToBase64String($cipher)} | ConvertTo-Json -Compress
    } finally { [Array]::Clear($payloadBytes, 0, $payloadBytes.Length) }
    $root = Split-Path -Parent $Path
    if (-not (Test-Path -LiteralPath $root)) { New-Item -ItemType Directory -Path $root -Force | Out-Null }
    Set-PrivateAcl $root -Directory
    $temporary = Join-Path $root ("isolated-" + [Guid]::NewGuid().ToString("N") + ".tmp")
    try {
        [IO.File]::WriteAllText($temporary, $document, (New-Object Text.UTF8Encoding($false)))
        Set-PrivateAcl $temporary
        Move-Item -LiteralPath $temporary -Destination $Path -Force
        Set-PrivateAcl $Path
    } finally { Remove-Item -LiteralPath $temporary -Force -ErrorAction SilentlyContinue }
}

function Read-Vault([string]$Path = $script:VaultPath) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { Fail "The isolated E2E vault is missing. Run setup-e2e-environment.cmd once." }
    Assert-PrivateAcl (Split-Path -Parent $Path) -Directory
    Assert-PrivateAcl $Path
    try {
        $document = Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($document.Schema -ne 1 -or $document.Protection -ne "Windows-DPAPI-CurrentUser") { throw "metadata" }
        $plain = [Security.Cryptography.ProtectedData]::Unprotect([Convert]::FromBase64String($document.Ciphertext), $script:Entropy, "CurrentUser")
        try { $payload = [Text.Encoding]::UTF8.GetString($plain) | ConvertFrom-Json }
        finally { [Array]::Clear($plain, 0, $plain.Length) }
    } catch { Fail "The isolated E2E vault is altered or unavailable to this Windows user." }
    $values = @{}
    foreach ($property in $payload.Values.PSObject.Properties) {
        if ($property.Name -notin $script:AllNames) { Fail "The isolated E2E vault contains an unsupported setting." }
        $values[$property.Name] = [string]$property.Value
    }
    return $values
}

function Assert-ContainerAndPassword {
    if (-not (Get-Command docker.exe -ErrorAction SilentlyContinue)) { Fail "Docker CLI is unavailable." }
    $raw = @(& docker.exe inspect --type container sjsg-test-postgres 2>$null)
    if ($LASTEXITCODE -ne 0) { Fail "The exact disposable container sjsg-test-postgres is unavailable." }
    $item = @(($raw -join "`n") | ConvertFrom-Json)[0]
    if ($item.Name -ne "/sjsg-test-postgres" -or $item.Config.Image -ne "postgres:15.5-alpine") { Fail "Disposable container identity mismatch." }
    $binding = @($item.HostConfig.PortBindings."5432/tcp")
    if ($binding.Count -ne 1 -or $binding[0].HostIp -ne "127.0.0.1" -or $binding[0].HostPort -ne "55432") { Fail "Disposable container loopback binding mismatch." }
    $environment = @{}
    foreach ($entry in @($item.Config.Env)) { $parts = [string]$entry -split "=", 2; if ($parts.Count -eq 2) { $environment[$parts[0]] = $parts[1] } }
    if ($environment.POSTGRES_DB -ne "sjsg_test_db" -or $environment.POSTGRES_USER -ne "sjsg_test" -or [string]::IsNullOrWhiteSpace($environment.POSTGRES_PASSWORD)) { Fail "Disposable container configuration mismatch." }
    return [string]$environment.POSTGRES_PASSWORD
}

function Required-Names([string]$RequestedScope) {
    $names = @($script:DevelopmentNames)
    if ($RequestedScope -eq "Provisioning") { $names += $script:ProvisioningNames }
    if ($RequestedScope -in @("E2E", "All")) { $names += $script:IdentityNames }
    if ($RequestedScope -eq "All") { $names += $script:PytestNames }
    if ($RequestedScope -in @("E2E", "All")) { $names += $script:E2EFinalNames }
    return $names
}

function Assert-Values([hashtable]$Values, [string]$RequestedScope) {
    foreach ($name in Required-Names $RequestedScope) {
        if (-not $Values.ContainsKey($name) -or [string]::IsNullOrWhiteSpace($Values[$name])) { Fail "Isolated setting $name is missing; no replacement key was generated." }
    }
    if ($Values.SJSG_E2E_DATABASE_NAME -ne $script:DatabaseName -or $Values.SJSG_PYTEST_DATABASE_NAME -ne $script:PytestDatabaseName) { Fail "Isolated database names were altered." }
    if ($Values.SJSG_E2E_DATABASE_URL -ne "postgresql+psycopg2://sjsg_test@127.0.0.1:55432/$script:DatabaseName" -or
        $Values.SJSG_PYTEST_DATABASE_URL -ne "postgresql+psycopg2://sjsg_test@127.0.0.1:55432/$script:PytestDatabaseName") { Fail "Isolated database URLs were altered." }
    if ($Values.SJSG_E2E_DATABASE_NAME -eq "sjsg_test_db" -or $Values.SJSG_PYTEST_DATABASE_NAME -eq "sjsg_test_db") { Fail "The preserved legacy database is forbidden." }
    if ($Values.JWT_SECRET_KEY -eq $Values.AUTH_ABUSE_HMAC_KEY) { Fail "JWT and abuse-control keys must be independent." }
    $keyring = $Values.MFA_TOTP_KEYS | ConvertFrom-Json
    $active = $Values.MFA_TOTP_ACTIVE_KEY_VERSION
    if ($active -ne "1" -or $null -eq $keyring.PSObject.Properties[$active]) { Fail "The isolated MFA keyring is invalid." }
    $resume = [IO.Path]::GetFullPath($Values.RESUME_LOCAL_STORAGE_ROOT)
    if ($resume.StartsWith($script:RepoRoot, [StringComparison]::OrdinalIgnoreCase) -or -not (Test-Path -LiteralPath $resume -PathType Container)) { Fail "Isolated resume storage is unsafe or missing." }
    if ($RequestedScope -in @("E2E", "All")) {
        if ($Values.SJSG_E2E_CANDIDATE_ID -notmatch '^[1-9][0-9]*$' -or $Values.SJSG_E2E_ADMIN_ID -notmatch '^[1-9][0-9]*$' -or $Values.SJSG_E2E_EMPLOYER_ID -notmatch '^[1-9][0-9]*$') { Fail "Synthetic account IDs are invalid." }
        if ($Values.SJSG_E2E_ADMIN_TOTP_SECRET -notmatch '^[A-Z2-7]{32}$' -or $Values.SJSG_E2E_EMPLOYER_TOTP_SECRET -notmatch '^[A-Z2-7]{32}$') { Fail "Synthetic privileged TOTP material is invalid." }
        if ($Values.SJSG_E2E_EMPLOYER_ORGANIZATION_ID -notmatch '^[0-9a-fA-F-]{36}$' -or $Values.SJSG_E2E_EMPLOYER_PUBLICATION_ID -notmatch '^[0-9a-fA-F-]{36}$') { Fail "Synthetic employer fixture identities are invalid." }
    }
}

function Invoke-Initialize {
    if (Test-Path -LiteralPath $script:VaultPath -PathType Leaf) {
        $existing = Read-Vault
        if (-not $existing.ContainsKey("SJSG_E2E_EMPLOYER_EMAIL")) {
            $existing.SJSG_E2E_EMPLOYER_EMAIL = "employer.r10.isolated@example.test"
            $existing.SJSG_E2E_EMPLOYER_PASSWORD = "Ee7!" + (New-RandomBase64Url 24)
            Write-Vault $existing
            Write-Status "Existing isolated vault extended with a distinct synthetic employer credential; established values were retained."
        }
        Assert-Values $existing "Provisioning"
        Write-Status "Existing isolated vault retained; no key or credential was regenerated."
        return
    }
    if ($Scope -eq "Provisioning") {
        Fail "Existing CurrentUser DPAPI vault is required for retained-fixture recovery; refusing credential generation."
    }
    $password = Assert-ContainerAndPassword
    $resumeRoot = Join-Path $env:LOCALAPPDATA "SmartJobSkillGapAnalyzer\isolated-e2e\resume-storage"
    New-Item -ItemType Directory -Path $resumeRoot -Force | Out-Null
    Set-PrivateAcl (Split-Path -Parent $resumeRoot) -Directory
    Set-PrivateAcl $resumeRoot -Directory
    $mfaKey = New-RandomBase64Url 32
    $values = @{
        PGPASSWORD=$password; JWT_SECRET_KEY=(New-RandomBase64Url 48); AUTH_ABUSE_HMAC_KEY=(New-RandomBase64Url 48)
        MFA_TOTP_ACTIVE_KEY_VERSION="1"; MFA_TOTP_KEYS=(@{"1"=$mfaKey} | ConvertTo-Json -Compress); MFA_TOTP_REVOKED_KEY_VERSIONS=""
        RESUME_LOCAL_STORAGE_ROOT=$resumeRoot
        SJSG_E2E_DATABASE_NAME=$script:DatabaseName; SJSG_E2E_DATABASE_URL="postgresql+psycopg2://sjsg_test@127.0.0.1:55432/$script:DatabaseName"
        SJSG_PYTEST_DATABASE_NAME=$script:PytestDatabaseName; SJSG_PYTEST_DATABASE_URL="postgresql+psycopg2://sjsg_test@127.0.0.1:55432/$script:PytestDatabaseName"
        SJSG_E2E_CANDIDATE_EMAIL="candidate.r7.isolated@example.test"; SJSG_E2E_CANDIDATE_PASSWORD=("Aa1!" + (New-RandomBase64Url 24))
        SJSG_E2E_ADMIN_EMAIL="administrator.r7.isolated@example.test"; SJSG_E2E_ADMIN_PASSWORD=("Zz9!" + (New-RandomBase64Url 24))
        SJSG_E2E_EMPLOYER_EMAIL="employer.r10.isolated@example.test"; SJSG_E2E_EMPLOYER_PASSWORD=("Ee7!" + (New-RandomBase64Url 24))
        SJSG_E2E_CANDIDATE_TOTP_SECRET=""; SJSG_E2E_ADMIN_RECOVERY_CODES=""; SJSG_E2E_EMPLOYER_RECOVERY_CODES=""
    }
    Assert-Values $values "Provisioning"
    Write-Vault $values
    Write-Status "Independent keys and synthetic credentials were protected with Windows DPAPI; no value was displayed."
}

function Invoke-Update {
    $values = Read-Vault
    foreach ($name in @($script:E2EFinalNames + $script:OptionalNames)) {
        $value = [Environment]::GetEnvironmentVariable($name, "Process")
        if ([string]::IsNullOrWhiteSpace($value)) { continue }
        if ($values.ContainsKey($name) -and -not [string]::IsNullOrWhiteSpace($values[$name]) -and $values[$name] -ne $value) { Fail "Refusing to overwrite established isolated value $name." }
        $values[$name] = $value
    }
    $validationScope = if ($Scope -eq "Provisioning") { "Provisioning" } else { "E2E" }
    Assert-Values $values $validationScope
    Write-Vault $values
    Write-Status "Enrollment material and synthetic IDs were added to the isolated DPAPI vault."
}

function Invoke-Restore([string]$RequestedScope) {
    $values = Read-Vault
    Assert-Values $values $RequestedScope
    $names = @(Required-Names $RequestedScope) + @("MFA_TOTP_REVOKED_KEY_VERSIONS")
    if ($RequestedScope -in @("E2E", "All")) { $names += "SJSG_E2E_CANDIDATE_TOTP_SECRET" }
    if ($RequestedScope -eq "Provisioning") {
        $names += $script:E2EFinalNames + @("SJSG_E2E_CANDIDATE_TOTP_SECRET", "SJSG_E2E_ADMIN_RECOVERY_CODES", "SJSG_E2E_EMPLOYER_RECOVERY_CODES")
    }
    foreach ($name in $names) {
        if (-not $values.ContainsKey($name)) { continue }
        $existing = [Environment]::GetEnvironmentVariable($name, "Process")
        if (-not [string]::IsNullOrEmpty($existing) -and $existing -ne $values[$name]) { Fail "Process setting $name conflicts with the isolated vault." }
        [Environment]::SetEnvironmentVariable($name, $values[$name], "Process")
    }
    Write-Status "$RequestedScope configuration restored by Windows DPAPI; no value was displayed."
}

function Invoke-SelfTest {
    $root = Join-Path $env:TEMP ("sjsg-vault-test-" + [Guid]::NewGuid().ToString("N"))
    $path = Join-Path $root "vault.json"
    try {
        $values = @{}
        foreach ($name in $script:AllNames) { $values[$name] = "mock" }
        Write-Vault $values $path
        $read = Read-Vault $path
        if ($read.Count -ne $values.Count) { Fail "DPAPI mock round trip failed." }
        Write-Status "DPAPI current-user encryption and private ACL self-test PASS."
    } finally { if (Test-Path $root) { Remove-Item -LiteralPath $root -Recurse -Force } }
}

try {
    switch ($Action) {
        "Initialize" { Invoke-SelfTest; Invoke-Initialize }
        "Restore" { Invoke-Restore $Scope }
        "Update" { Invoke-Update }
        "SelfTest" { Invoke-SelfTest }
    }
    exit 0
} catch {
    Write-Host "[sjsg-e2e-vault] ERROR: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host "[sjsg-e2e-vault] No secret value was displayed and the legacy vault was not changed."
    exit 1
}
