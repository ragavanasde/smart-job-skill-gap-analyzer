[CmdletBinding()]
param(
    [ValidateSet("Setup", "Restore", "SelfTest")]
    [string]$Action = "Restore",
    [ValidateSet("Development", "E2E", "All")]
    [string]$Scope = "Development"
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
Add-Type -AssemblyName System.Security
$script:RepoRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
$script:StoreRoot = Join-Path $env:LOCALAPPDATA "SmartJobSkillGapAnalyzer\dev-secrets"
$script:VaultPath = Join-Path $script:StoreRoot "current-user.v1.json"
$script:VaultSchema = 1
$script:Entropy = [System.Text.Encoding]::UTF8.GetBytes("sjsg.dev-secrets.v1|current-user|2026-12")
$script:DevelopmentNames = @(
    "PGPASSWORD", "JWT_SECRET_KEY", "AUTH_ABUSE_HMAC_KEY",
    "MFA_TOTP_ACTIVE_KEY_VERSION", "MFA_TOTP_KEYS",
    "RESUME_LOCAL_STORAGE_ROOT"
)
$script:OptionalDevelopmentNames = @("MFA_TOTP_REVOKED_KEY_VERSIONS")
$script:E2ENames = @(
    "SJSG_E2E_CANDIDATE_EMAIL", "SJSG_E2E_CANDIDATE_PASSWORD", "SJSG_E2E_CANDIDATE_ID",
    "SJSG_E2E_ADMIN_EMAIL", "SJSG_E2E_ADMIN_PASSWORD", "SJSG_E2E_ADMIN_TOTP_SECRET",
    "SJSG_E2E_ADMIN_ID"
)
$script:OptionalE2ENames = @("SJSG_E2E_CANDIDATE_TOTP_SECRET")
$script:PytestNames = @("SJSG_PYTEST_DATABASE_NAME", "SJSG_PYTEST_DATABASE_URL")
$script:AllNames = @($script:DevelopmentNames + $script:OptionalDevelopmentNames +
    $script:E2ENames + $script:OptionalE2ENames + $script:PytestNames)

function Write-SecretStatus([string]$Message) { Write-Host "[sjsg-secrets] $Message" }
function Fail([string]$Message) { throw $Message }

function ConvertFrom-PrivateInput([Security.SecureString]$SecureValue) {
    $pointer = [IntPtr]::Zero
    try {
        $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($SecureValue)
        return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer)
    }
    finally {
        if ($pointer -ne [IntPtr]::Zero) {
            [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer)
        }
    }
}

function Read-PrivateValue([string]$Label, [switch]$Optional) {
    $secure = Read-Host $Label -AsSecureString
    $value = ConvertFrom-PrivateInput $secure
    if (-not $Optional -and [string]::IsNullOrWhiteSpace($value)) {
        Fail "$Label is required. Setup stopped without changing the encrypted vault."
    }
    return $value
}

function Set-PrivateDirectoryAcl([string]$Path) {
    $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User
    $security = New-Object Security.AccessControl.DirectorySecurity
    $security.SetOwner($sid)
    $security.SetAccessRuleProtection($true, $false)
    $rule = New-Object Security.AccessControl.FileSystemAccessRule(
        $sid,
        [Security.AccessControl.FileSystemRights]::FullControl,
        ([Security.AccessControl.InheritanceFlags]::ContainerInherit -bor [Security.AccessControl.InheritanceFlags]::ObjectInherit),
        [Security.AccessControl.PropagationFlags]::None,
        [Security.AccessControl.AccessControlType]::Allow
    )
    [void]$security.AddAccessRule($rule)
    [IO.Directory]::SetAccessControl($Path, $security)
}

function Set-PrivateFileAcl([string]$Path) {
    $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User
    $security = New-Object Security.AccessControl.FileSecurity
    $security.SetOwner($sid)
    $security.SetAccessRuleProtection($true, $false)
    $rule = New-Object Security.AccessControl.FileSystemAccessRule(
        $sid,
        [Security.AccessControl.FileSystemRights]::FullControl,
        [Security.AccessControl.AccessControlType]::Allow
    )
    [void]$security.AddAccessRule($rule)
    [IO.File]::SetAccessControl($Path, $security)
}

function Assert-PrivateAcl([string]$Path, [switch]$Directory) {
    $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    $security = if ($Directory) { [IO.Directory]::GetAccessControl($Path) } else { [IO.File]::GetAccessControl($Path) }
    if (-not $security.AreAccessRulesProtected) { Fail "The development secret store ACL permits inherited access." }
    $rules = @($security.GetAccessRules($true, $false, [Security.Principal.SecurityIdentifier]))
    $foreignAllow = @($rules | Where-Object {
        $_.AccessControlType -eq [Security.AccessControl.AccessControlType]::Allow -and
        $_.IdentityReference.Value -ne $sid
    })
    $currentAllow = @($rules | Where-Object {
        $_.AccessControlType -eq [Security.AccessControl.AccessControlType]::Allow -and
        $_.IdentityReference.Value -eq $sid
    })
    if ($foreignAllow.Count -ne 0 -or $currentAllow.Count -eq 0) {
        Fail "The development secret store ACL is not restricted to the current Windows user."
    }
}

function Protect-Values([hashtable]$Values) {
    $payload = [ordered]@{
        Schema = $script:VaultSchema
        Values = $Values
        UpdatedAtUtc = [DateTime]::UtcNow.ToString("o")
    } | ConvertTo-Json -Depth 5 -Compress
    $plain = [Text.Encoding]::UTF8.GetBytes($payload)
    try {
        $protected = [Security.Cryptography.ProtectedData]::Protect(
            $plain, $script:Entropy, [Security.Cryptography.DataProtectionScope]::CurrentUser
        )
        return [Convert]::ToBase64String($protected)
    }
    finally {
        [Array]::Clear($plain, 0, $plain.Length)
    }
}

function Unprotect-Values([string]$Ciphertext) {
    try {
        $protected = [Convert]::FromBase64String($Ciphertext)
        $plain = [Security.Cryptography.ProtectedData]::Unprotect(
            $protected, $script:Entropy, [Security.Cryptography.DataProtectionScope]::CurrentUser
        )
        try { $payload = [Text.Encoding]::UTF8.GetString($plain) | ConvertFrom-Json }
        finally { [Array]::Clear($plain, 0, $plain.Length) }
    }
    catch { Fail "The development secret vault cannot be decrypted by the current Windows user or was altered." }
    if ([int]$payload.Schema -ne $script:VaultSchema -or $null -eq $payload.Values) {
        Fail "The development secret vault schema is unsupported."
    }
    $values = @{}
    foreach ($property in $payload.Values.PSObject.Properties) {
        if ($property.Name -notin $script:AllNames) { Fail "The development secret vault contains an unsupported setting." }
        $values[$property.Name] = [string]$property.Value
    }
    return $values
}

function Write-Vault([hashtable]$Values, [string]$Path = $script:VaultPath) {
    $root = Split-Path -Parent $Path
    if (-not (Test-Path -LiteralPath $root -PathType Container)) {
        New-Item -ItemType Directory -Path $root -Force | Out-Null
    }
    Set-PrivateDirectoryAcl $root
    $document = [ordered]@{
        Schema = $script:VaultSchema
        Protection = "Windows-DPAPI-CurrentUser"
        Ciphertext = Protect-Values $Values
    } | ConvertTo-Json -Compress
    $temporary = Join-Path $root ("vault-" + [Guid]::NewGuid().ToString("N") + ".tmp")
    try {
        [IO.File]::WriteAllText($temporary, $document, (New-Object Text.UTF8Encoding($false)))
        Set-PrivateFileAcl $temporary
        Move-Item -LiteralPath $temporary -Destination $Path -Force
        Set-PrivateFileAcl $Path
        Assert-PrivateAcl $root -Directory
        Assert-PrivateAcl $Path
    }
    finally { Remove-Item -LiteralPath $temporary -Force -ErrorAction SilentlyContinue }
}

function Read-Vault([string]$Path = $script:VaultPath) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        Fail "Encrypted development secrets are not configured. Run setup-dev-secrets.cmd once."
    }
    $root = Split-Path -Parent $Path
    Assert-PrivateAcl $root -Directory
    Assert-PrivateAcl $Path
    try { $document = Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json }
    catch { Fail "The development secret vault is unreadable or malformed." }
    if ([int]$document.Schema -ne $script:VaultSchema -or
        $document.Protection -ne "Windows-DPAPI-CurrentUser" -or
        [string]::IsNullOrWhiteSpace([string]$document.Ciphertext)) {
        Fail "The development secret vault metadata is invalid."
    }
    return Unprotect-Values ([string]$document.Ciphertext)
}

function Assert-MfaKeyring([hashtable]$Values) {
    $version = $Values["MFA_TOTP_ACTIVE_KEY_VERSION"]
    if ($version -notmatch '^[1-9][0-9]*$') { Fail "MFA_TOTP_ACTIVE_KEY_VERSION is invalid." }
    try { $keyring = $Values["MFA_TOTP_KEYS"] | ConvertFrom-Json }
    catch { Fail "MFA_TOTP_KEYS is not a valid keyring. The existing key must not be replaced." }
    $properties = @($keyring.PSObject.Properties)
    if ($properties.Count -lt 1 -or $properties.Count -gt 16) { Fail "MFA_TOTP_KEYS is not a valid keyring." }
    $hasActive = $false
    foreach ($property in $properties) {
        if ($property.Name -notmatch '^[1-9][0-9]*$') { Fail "MFA_TOTP_KEYS contains an invalid version." }
        if ($property.Name -eq $version) { $hasActive = $true }
        $encoded = [string]$property.Value
        if ($encoded -notmatch '^[A-Za-z0-9_-]+$' -or $encoded.Contains("=")) { Fail "MFA_TOTP_KEYS contains invalid key material." }
        try {
            $base64 = $encoded.Replace("-", "+").Replace("_", "/")
            $base64 += "=" * ((4 - ($base64.Length % 4)) % 4)
            $decoded = [Convert]::FromBase64String($base64)
        }
        catch { Fail "MFA_TOTP_KEYS contains invalid key material." }
        if ($decoded.Length -ne 32) { Fail "MFA_TOTP_KEYS must retain 32-byte encryption keys." }
        [Array]::Clear($decoded, 0, $decoded.Length)
    }
    if (-not $hasActive) { Fail "The active MFA encryption key version is absent from the keyring." }
}

function Assert-Values([hashtable]$Values, [string]$RequestedScope) {
    $required = @($script:DevelopmentNames)
    if ($RequestedScope -in @("E2E", "All")) { $required += $script:E2ENames }
    if ($RequestedScope -eq "All") { $required += $script:PytestNames }
    foreach ($name in $required) {
        if (-not $Values.ContainsKey($name) -or [string]::IsNullOrWhiteSpace([string]$Values[$name])) {
            Fail "Encrypted development setting $name is missing. Run setup-dev-secrets.cmd; no key was generated."
        }
    }
    if ([Text.Encoding]::UTF8.GetByteCount($Values["AUTH_ABUSE_HMAC_KEY"]) -lt 32 -or
        (@([Text.Encoding]::UTF8.GetBytes($Values["AUTH_ABUSE_HMAC_KEY"]) | Select-Object -Unique)).Count -lt 12) {
        Fail "The stored abuse-control key does not satisfy the application contract."
    }
    if ($Values["JWT_SECRET_KEY"] -eq $Values["AUTH_ABUSE_HMAC_KEY"]) { Fail "JWT and abuse-control keys must remain independent." }
    Assert-MfaKeyring $Values
    $resumeRoot = [IO.Path]::GetFullPath($Values["RESUME_LOCAL_STORAGE_ROOT"])
    if ($resumeRoot.StartsWith($script:RepoRoot, [StringComparison]::OrdinalIgnoreCase)) {
        Fail "Resume storage must remain outside the repository."
    }
    if (-not (Test-Path -LiteralPath $resumeRoot -PathType Container)) { Fail "Stored isolated resume storage no longer exists." }
    if ($RequestedScope -in @("E2E", "All")) {
        foreach ($name in @("SJSG_E2E_CANDIDATE_ID", "SJSG_E2E_ADMIN_ID")) {
            if ($Values[$name] -notmatch '^[1-9][0-9]*$') { Fail "$name must be a positive synthetic account ID." }
        }
        if ($Values["SJSG_E2E_ADMIN_TOTP_SECRET"] -notmatch '^[A-Z2-7]{32}$') {
            Fail "The stored administrator TOTP material does not satisfy the enrolled Base32 contract."
        }
        if ($Values["SJSG_E2E_CANDIDATE_EMAIL"] -eq $Values["SJSG_E2E_ADMIN_EMAIL"] -or
            $Values["SJSG_E2E_CANDIDATE_PASSWORD"] -eq $Values["SJSG_E2E_ADMIN_PASSWORD"]) {
            Fail "Candidate and administrator E2E credentials must remain distinct."
        }
    }
    if ($RequestedScope -eq "All") {
        if ($Values["SJSG_PYTEST_DATABASE_NAME"] -eq "sjsg_test_db") { Fail "Pytest may not use the browser fixture database." }
        $expected = "postgresql+psycopg2://sjsg_test@127.0.0.1:55432/$($Values['SJSG_PYTEST_DATABASE_NAME'])"
        if ($Values["SJSG_PYTEST_DATABASE_URL"] -ne $expected) { Fail "The stored pytest database URL is outside the isolated contract." }
    }
}

function Invoke-Restore([string]$RequestedScope, [string]$Path = $script:VaultPath, [switch]$Quiet) {
    $values = Read-Vault $Path
    Assert-Values $values $RequestedScope
    $names = @($script:DevelopmentNames + $script:OptionalDevelopmentNames)
    if ($RequestedScope -in @("E2E", "All")) { $names += $script:E2ENames + $script:OptionalE2ENames }
    if ($RequestedScope -eq "All") { $names += $script:PytestNames }
    foreach ($name in $names) {
        $existing = [Environment]::GetEnvironmentVariable($name, "Process")
        if (-not [string]::IsNullOrEmpty($existing) -and $values.ContainsKey($name) -and $existing -ne $values[$name]) {
            Fail "Process setting $name conflicts with the encrypted vault. Close the stale shell or rerun setup deliberately."
        }
    }
    foreach ($name in $names) {
        if ($values.ContainsKey($name)) { [Environment]::SetEnvironmentVariable($name, $values[$name], "Process") }
    }
    if (-not $Quiet) { Write-SecretStatus "$RequestedScope configuration restored with Windows DPAPI; no values were displayed." }
}

function ConvertFrom-DockerInspect([string]$Json) {
    try { $items = @(($Json | ConvertFrom-Json)) }
    catch { Fail "Docker returned unreadable container metadata." }
    if ($items.Count -ne 1) { Fail "Docker did not identify exactly one disposable container." }
    $item = $items[0]
    if ($item.Name -ne "/sjsg-test-postgres" -or $item.Config.Image -ne "postgres:15.5-alpine") {
        Fail "The PostgreSQL container identity or image is not approved."
    }
    $binding = @($item.HostConfig.PortBindings."5432/tcp")
    if ($binding.Count -ne 1 -or $binding[0].HostIp -ne "127.0.0.1" -or $binding[0].HostPort -ne "55432") {
        Fail "The disposable PostgreSQL container is not bound to 127.0.0.1:55432."
    }
    $containerValues = @{}
    foreach ($entry in @($item.Config.Env)) {
        $parts = [string]$entry -split "=", 2
        if ($parts.Count -eq 2) { $containerValues[$parts[0]] = $parts[1] }
    }
    if ($containerValues["POSTGRES_DB"] -ne "sjsg_test_db" -or
        $containerValues["POSTGRES_USER"] -ne "sjsg_test" -or
        [string]::IsNullOrEmpty($containerValues["POSTGRES_PASSWORD"])) {
        Fail "The disposable PostgreSQL container configuration is incomplete or has the wrong identity."
    }
    return $containerValues["POSTGRES_PASSWORD"]
}

function Get-DockerPassword {
    if ($null -eq (Get-Command docker.exe -ErrorAction SilentlyContinue)) { Fail "Docker CLI is required to recover the disposable PostgreSQL password." }
    $raw = @(& docker.exe inspect --type container sjsg-test-postgres 2>$null)
    if ($LASTEXITCODE -ne 0) { Fail "The exact disposable container sjsg-test-postgres is unavailable." }
    $password = ConvertFrom-DockerInspect ($raw -join "`n")
    Write-SecretStatus "Disposable container identity verified; its password was recovered in memory only."
    return $password
}

function Get-RepositoryEnvironmentCandidates {
    $candidates = @{}
    $path = Join-Path $script:RepoRoot ".env"
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { return $candidates }
    foreach ($line in Get-Content -LiteralPath $path -Encoding UTF8) {
        if ($line -notmatch '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)\s*$') { continue }
        $name = $Matches[1]
        if ($name -notin $script:AllNames -or $candidates.ContainsKey($name)) { continue }
        $value = $Matches[2].Trim()
        if (($value.StartsWith('"') -and $value.EndsWith('"')) -or ($value.StartsWith("'") -and $value.EndsWith("'"))) {
            $value = $value.Substring(1, $value.Length - 2)
        }
        if (-not [string]::IsNullOrWhiteSpace($value)) { $candidates[$name] = $value }
    }
    return $candidates
}

function Get-DetectedResumeRoot {
    $candidates = @(Get-ChildItem -LiteralPath $env:TEMP -Directory -Filter "sjsg-r7-browser-*" -ErrorAction SilentlyContinue |
        Where-Object {
            (Test-Path -LiteralPath (Join-Path $_.FullName "resume-storage") -PathType Container) -and
            (Test-Path -LiteralPath (Join-Path $_.FullName "synthetic-resume.pdf") -PathType Leaf)
        } | Sort-Object LastWriteTime -Descending)
    if ($candidates.Count -eq 0) { return $null }
    return Join-Path $candidates[0].FullName "resume-storage"
}

function Ensure-Value([hashtable]$Values, [string]$Name, [string]$Prompt, [switch]$Private, [switch]$Optional) {
    if ($Values.ContainsKey($Name) -and -not [string]::IsNullOrWhiteSpace([string]$Values[$Name])) { return }
    $value = if ($Private) { Read-PrivateValue $Prompt -Optional:$Optional } else { Read-Host $Prompt }
    if (-not $Optional -and [string]::IsNullOrWhiteSpace($value)) { Fail "$Name is required; setup did not change the vault." }
    $Values[$Name] = $value
}

function Invoke-Setup {
    Invoke-SelfTest -Quiet
    $values = @{}
    if (Test-Path -LiteralPath $script:VaultPath -PathType Leaf) {
        $values = Read-Vault
        Write-SecretStatus "Existing encrypted values loaded for an in-place, non-destructive update."
    }
    foreach ($name in $script:AllNames) {
        $current = [Environment]::GetEnvironmentVariable($name, "Process")
        if ([string]::IsNullOrEmpty($current)) { continue }
        if ($values.ContainsKey($name) -and $values[$name] -ne $current) {
            Fail "Process setting $name conflicts with the existing vault. No value was overwritten."
        }
        $values[$name] = $current
    }
    $repositoryCandidates = Get-RepositoryEnvironmentCandidates
    foreach ($name in @($repositoryCandidates.Keys)) {
        if ($values.ContainsKey($name)) { continue }
        $answer = Read-Host "Reuse existing $name from repository .env? Type YES to confirm"
        if ($answer -ceq "YES") {
            $values[$name] = $repositoryCandidates[$name]
            Write-SecretStatus "Confirmed reuse of existing $name without displaying it."
        }
    }
    $dockerPassword = Get-DockerPassword
    if ($values.ContainsKey("PGPASSWORD") -and $values["PGPASSWORD"] -ne $dockerPassword) {
        Fail "The existing PostgreSQL password conflicts with the verified disposable container."
    }
    $values["PGPASSWORD"] = $dockerPassword

    Ensure-Value $values "JWT_SECRET_KEY" "Existing JWT signing key (hidden)" -Private
    Ensure-Value $values "AUTH_ABUSE_HMAC_KEY" "Existing abuse-control HMAC key (hidden)" -Private
    Ensure-Value $values "MFA_TOTP_ACTIVE_KEY_VERSION" "Existing MFA key version"
    Ensure-Value $values "MFA_TOTP_KEYS" "Existing MFA encryption keyring JSON (hidden; never generate a replacement)" -Private
    if (-not $values.ContainsKey("MFA_TOTP_REVOKED_KEY_VERSIONS")) { $values["MFA_TOTP_REVOKED_KEY_VERSIONS"] = "" }
    if (-not $values.ContainsKey("RESUME_LOCAL_STORAGE_ROOT")) {
        $detected = Get-DetectedResumeRoot
        if ($detected) {
            $values["RESUME_LOCAL_STORAGE_ROOT"] = $detected
            Write-SecretStatus "Existing isolated R7 resume storage was located without moving data."
        }
        else { Ensure-Value $values "RESUME_LOCAL_STORAGE_ROOT" "Existing isolated resume-storage absolute path" }
    }

    Ensure-Value $values "SJSG_E2E_CANDIDATE_EMAIL" "Synthetic candidate email (hidden)" -Private
    Ensure-Value $values "SJSG_E2E_CANDIDATE_PASSWORD" "Synthetic candidate password (hidden)" -Private
    Ensure-Value $values "SJSG_E2E_CANDIDATE_ID" "Synthetic candidate numeric ID"
    Ensure-Value $values "SJSG_E2E_ADMIN_EMAIL" "Synthetic administrator email (hidden)" -Private
    Ensure-Value $values "SJSG_E2E_ADMIN_PASSWORD" "Synthetic administrator password (hidden)" -Private
    Ensure-Value $values "SJSG_E2E_ADMIN_TOTP_SECRET" "Enrolled administrator 32-character Base32 TOTP secret (hidden)" -Private
    Ensure-Value $values "SJSG_E2E_ADMIN_ID" "Synthetic administrator numeric ID"
    if (-not $values.ContainsKey("SJSG_E2E_CANDIDATE_TOTP_SECRET")) { $values["SJSG_E2E_CANDIDATE_TOTP_SECRET"] = "" }
    if (-not $values.ContainsKey("SJSG_PYTEST_DATABASE_NAME")) { $values["SJSG_PYTEST_DATABASE_NAME"] = "sjsg_pytest_db" }
    $values["SJSG_PYTEST_DATABASE_URL"] = "postgresql+psycopg2://sjsg_test@127.0.0.1:55432/$($values['SJSG_PYTEST_DATABASE_NAME'])"

    Assert-Values $values "All"
    Write-Vault $values
    Write-SecretStatus "Setup PASS. Secrets are DPAPI-protected for the current Windows user outside the repository."
    Write-SecretStatus "No database connection, key generation, account change, migration, or reset was performed."
}

function Invoke-SelfTest([switch]$Quiet) {
    $root = Join-Path $env:TEMP ("sjsg-secret-selftest-" + [Guid]::NewGuid().ToString("N"))
    $path = Join-Path $root "mock-vault.json"
    $resume = Join-Path $root "resume-storage"
    $saved = @{}
    foreach ($name in $script:AllNames) { $saved[$name] = [Environment]::GetEnvironmentVariable($name, "Process") }
    try {
        New-Item -ItemType Directory -Path $resume -Force | Out-Null
        $bytes = New-Object byte[] 32
        for ($index = 0; $index -lt $bytes.Length; $index++) { $bytes[$index] = [byte]($index + 1) }
        $encoded = [Convert]::ToBase64String($bytes).TrimEnd("=").Replace("+", "-").Replace("/", "_")
        $values = @{
            PGPASSWORD = "mock-database-password"; JWT_SECRET_KEY = "mock-jwt-key-42-alpha-BETA-gamma-DELTA";
            AUTH_ABUSE_HMAC_KEY = "mock-abuse-key-93-alpha-BETA-gamma-DELTA";
            MFA_TOTP_ACTIVE_KEY_VERSION = "1"; MFA_TOTP_KEYS = ('{"1":"' + $encoded + '"}');
            MFA_TOTP_REVOKED_KEY_VERSIONS = ""; RESUME_LOCAL_STORAGE_ROOT = $resume;
            SJSG_E2E_CANDIDATE_EMAIL = "candidate@example.test"; SJSG_E2E_CANDIDATE_PASSWORD = "Mock-Candidate-93!";
            SJSG_E2E_CANDIDATE_ID = "383"; SJSG_E2E_CANDIDATE_TOTP_SECRET = "";
            SJSG_E2E_ADMIN_EMAIL = "admin@example.test"; SJSG_E2E_ADMIN_PASSWORD = "Mock-Admin-42!";
            SJSG_E2E_ADMIN_TOTP_SECRET = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"; SJSG_E2E_ADMIN_ID = "385";
            SJSG_PYTEST_DATABASE_NAME = "sjsg_pytest_db";
            SJSG_PYTEST_DATABASE_URL = "postgresql+psycopg2://sjsg_test@127.0.0.1:55432/sjsg_pytest_db"
        }
        $mockInspect = @([ordered]@{
            Name = "/sjsg-test-postgres"
            Config = [ordered]@{
                Image = "postgres:15.5-alpine"
                Env = @("POSTGRES_DB=sjsg_test_db", "POSTGRES_USER=sjsg_test", "POSTGRES_PASSWORD=mock-database-password")
            }
            HostConfig = [ordered]@{ PortBindings = [ordered]@{
                "5432/tcp" = @([ordered]@{ HostIp = "127.0.0.1"; HostPort = "55432" })
            }}
        }) | ConvertTo-Json -Depth 8 -Compress
        if ((ConvertFrom-DockerInspect $mockInspect) -ne $values.PGPASSWORD) {
            Fail "Verified Docker metadata password recovery failed."
        }
        $wrongInspect = $mockInspect.Replace("postgres:15.5-alpine", "postgres:latest")
        $wrongContainerRejected = $false
        try { ConvertFrom-DockerInspect $wrongInspect | Out-Null } catch { $wrongContainerRejected = $true }
        if (-not $wrongContainerRejected) { Fail "An unapproved Docker image was accepted." }
        Write-Vault $values $path
        foreach ($name in $script:AllNames) { [Environment]::SetEnvironmentVariable($name, $null, "Process") }
        Invoke-Restore "All" $path -Quiet
        foreach ($name in $script:DevelopmentNames + $script:E2ENames + $script:PytestNames) {
            if ([Environment]::GetEnvironmentVariable($name, "Process") -ne $values[$name]) { Fail "DPAPI mock restoration failed." }
        }
        $missing = $values.Clone()
        $missing.Remove("MFA_TOTP_KEYS")
        $missingRejected = $false
        try { Assert-Values $missing "Development" } catch { $missingRejected = $true }
        if (-not $missingRejected) { Fail "Missing critical MFA material was not rejected." }
        $document = Get-Content -LiteralPath $path -Raw -Encoding UTF8 | ConvertFrom-Json
        $altered = [Convert]::FromBase64String([string]$document.Ciphertext)
        $altered[0] = $altered[0] -bxor 1
        $document.Ciphertext = [Convert]::ToBase64String($altered)
        [IO.File]::WriteAllText($path, ($document | ConvertTo-Json -Compress), (New-Object Text.UTF8Encoding($false)))
        Set-PrivateFileAcl $path
        $tamperRejected = $false
        try { Read-Vault $path | Out-Null } catch { $tamperRejected = $true }
        if (-not $tamperRejected) { Fail "Altered DPAPI ciphertext was not rejected." }
        if (-not $Quiet) { Write-SecretStatus "DPAPI mock validation PASS: container identity, protect, ACL, restore, missing-key and tamper handling." }
    }
    finally {
        foreach ($name in $script:AllNames) { [Environment]::SetEnvironmentVariable($name, $saved[$name], "Process") }
        if (Test-Path -LiteralPath $root) { Remove-Item -LiteralPath $root -Recurse -Force -ErrorAction SilentlyContinue }
    }
}

try {
    switch ($Action) {
        "Setup" { Invoke-Setup }
        "Restore" { Invoke-Restore $Scope }
        "SelfTest" { Invoke-SelfTest }
    }
}
catch {
    Fail $_.Exception.Message
}
