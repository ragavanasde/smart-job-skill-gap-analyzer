# R10.5 Retained Browser Fixture Upgrade and Restore Procedure

## Status and safety boundary

Prepared 2026-12-18 for separate owner review. None of these commands has been
executed by Codex. The retained `sjsg_e2e_r7_isolated` database remains at its
verified migration-12 boundary. Run the upgrade only after the owner explicitly
authorizes the exact backup directory and migration 12-to-16 command below.

The procedure is additive: it never invokes pytest initialization, resets the
fixture, downgrades a migration or uses the main database. `TEST_DATABASE_URL`
and `ALLOW_DISPOSABLE_DATABASE_RESET` must stay unset throughout. Stop on the
first nonzero exit code and do not provision fixtures unless the migration-16
ledger check passes.

Synthetic provisioning uses a deterministic private handoff path and a
two-phase MFA checkpoint. Factor material is atomically checkpointed before
the confirming database commit; a retry reuses it only when the corresponding
factor is present. Failed runs retain the private checkpoint for the next
guarded retry, while successful runs update the existing DPAPI vault and remove
the handoff. A checkpoint without its committed factor is never promoted or
used to bypass MFA.

An incomplete backup directory from a failed attempt must be retained for
owner review and must not be reused or deleted. Use a new, unused destination
for any retry after the PowerShell 5.1 compatibility correction.

## Focused employer diagnostic (owner-only)

This diagnostic does not enable Playwright traces, screenshots, video or raw
network logging. It restores only the scoped E2E DPAPI values and runs the
existing guarded browser spec with `SJSG_E2E_DIAGNOSTIC=1`. The test-side
diagnostic prints only HTTP status, organization item count, whether the
configured synthetic organization appears, the selected synthetic-organization
match for the drafts request, draft item count and expected-title presence. It
never prints headers, tokens, credentials, response bodies, applicant data or
organization identifiers. It does not reset, reprovision, upgrade or modify
the fixture.

Run from repository root in CMD with the retained fixture already running:

```bat
set "TEST_DATABASE_URL="
set "ALLOW_DISPOSABLE_DATABASE_RESET="
set "SJSG_E2E_DIAGNOSTIC=1"
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\run-e2e.ps1 -Suite Full -TestFile employer-recruitment.spec.ts
if errorlevel 1 exit /b %errorlevel%
set "SJSG_E2E_DIAGNOSTIC="
```

Expected diagnostic lines are limited to `organizations status=...`,
`job_drafts status=...`, `job_drafts request_not_initiated`,
`job_drafts request_failed`, `job_drafts unmatched_response`,
`job_drafts request_initiated_without_response`, `item_count=...`,
`synthetic_org_match=...`, `selected_synthetic_org_match=...` and
`expected_title_present=...`. Keep R10.5 blocked until these values establish
the tenant/API root cause.

Source review identified a frontend request-generation race: the initial empty
tenant workspace effect was clearing the shared sensitive-request scope and
invalidating the organization response before `selectedId` could trigger the
job-drafts request. Employer jobs and recruitment now skip that clear until a
tenant is selected; tenant/user scope changes still clear stale sensitive
state. This is a narrowly scoped frontend correction and does not alter
backend authorization or fixture data.

## Exact owner commands, in order

Run from repository root in one Windows CMD session. The backup destination is
outside the repository and must not already exist.

### 1. Stop application writers and establish the owner-controlled backup path

```bat
call stop-dev.cmd
if errorlevel 1 exit /b %errorlevel%
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\dev-launcher.ps1 -Action AssertStopped
if errorlevel 1 exit /b %errorlevel%
set "TEST_DATABASE_URL="
set "ALLOW_DISPOSABLE_DATABASE_RESET="
set "SJSG_R10_BACKUP_ROOT=%LOCALAPPDATA%\SmartJobSkillGapAnalyzer\backups\r10-m12-preupgrade-20261218"
```

### 2. Restore only scoped DPAPI material, verify all source hashes, and create the backup

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "& '.\scripts\isolated-e2e-vault.ps1' -Action Initialize -Scope Provisioning; if ($LASTEXITCODE) { exit $LASTEXITCODE }; & '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope Provisioning; if ($LASTEXITCODE) { exit $LASTEXITCODE }; .\.venv\Scripts\python.exe .\scripts\verify_migration_hashes.py; if ($LASTEXITCODE) { exit $LASTEXITCODE }; & '.\scripts\backup-retained-e2e.ps1' -Action Backup -BackupDirectory $env:SJSG_R10_BACKUP_ROOT"
```

Required confirmation before continuing: the command reports source migration
hashes `16/16 PASS`, exact migration-12 preflight PASS, PostgreSQL archive
catalog validation PASS, resume-file hash validation PASS and creation of
`manifest.json`. Retain the entire backup directory.

The PostgreSQL catalog listing and artifact/file hashes prove archive identity
and readability only; they do not prove a full semantic restore of every row.
Any stronger restore assurance requires a separately approved disposable
restore validation. The DPAPI vault is intentionally not archived: recovery
requires the existing Windows CurrentUser vault and its original MFA/key
material. A missing vault is a hard stop; credentials and encryption keys are
never regenerated for retained-fixture recovery.

### 3. Independently reverify the restore point

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "& '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope Provisioning; if ($LASTEXITCODE) { exit $LASTEXITCODE }; & '.\scripts\backup-retained-e2e.ps1' -Action Verify -BackupDirectory $env:SJSG_R10_BACKUP_ROOT -ManifestPath (Join-Path $env:SJSG_R10_BACKUP_ROOT 'manifest.json')"
```

Do not continue without owner confirmation that this independent verification
passed and that the backup location is available for recovery.

### 4. Apply only migrations 13-16 under the ordered migration lock

This is the separately approved database-changing command. It rechecks the
exact migration-12 ledger and verified backup manifest before the runner can
write anything.

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "& '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope Provisioning; if ($LASTEXITCODE) { exit $LASTEXITCODE }; $env:SJSG_E2E_BACKUP_MANIFEST=(Join-Path $env:SJSG_R10_BACKUP_ROOT 'manifest.json'); $env:SJSG_E2E_RETAINED_UPGRADE_APPROVAL='UPGRADE-sjsg_e2e_r7_isolated-12-to-16'; .\.venv\Scripts\python.exe .\scripts\provision_isolated_e2e.py upgrade-retained"
```

Required confirmation: `isolated_e2e_upgrade-retained=PASS`. A failure blocks
provisioning and browser execution.

### 5. Verify the additive ledger before provisioning

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "& '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope Provisioning; if ($LASTEXITCODE) { exit $LASTEXITCODE }; .\.venv\Scripts\python.exe .\scripts\verify_migration_hashes.py; if ($LASTEXITCODE) { exit $LASTEXITCODE }; .\.venv\Scripts\python.exe .\scripts\provision_isolated_e2e.py postupgrade"
```

Required confirmation: immutable hashes `16/16 PASS` and exact retained ledger
16/16 PASS.

### 6. Provision deterministic synthetic R10 fixtures only

This command requires its own explicit owner approval. It creates only the
reviewed employer, two first-party publications, an owned synthetic resume and
DPAPI-protected browser identities; it does not migrate or reset a database.
The real-backend browser tests create the two idempotent consent submissions.

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\provision-retained-e2e-r10.ps1 -ApprovalToken PROVISION-sjsg_e2e_r7_isolated-r10-synthetic
```

Required confirmation: deterministic provisioning and read-only fixture
verification PASS. Do not place the private handoff or DPAPI material in the
repository.

### 7. Run the one-clean-run aggregate acceptance

```bat
test-all.cmd
```

R10.5 and aggregate R10 remain open until this single command reports migration
hashes and ledger 16/16, retained evidence, database isolation, Python/frontend
static gates, full Python regression, the full one-worker browser workflow and
launcher stop/start/restart all PASS with exact counts recorded.

## Focused recruitment diagnostic (read-only owner verification)

When the employer recruitment spec fails before aggregate acceptance, run the
following from a new Windows CMD session after the retained fixture and launcher
are already in their verified state. It performs the existing guarded DPAPI,
database-identity and fixture checks; it does not reset, reprovision, upgrade or
enable tracing. With `SJSG_E2E_DIAGNOSTIC=1`, the employer spec emits only
recruitment request status, item counts and synthetic-title presence (never
headers, tokens, response bodies or applicant data), including missing or
failed list/detail requests. List/detail outcomes also classify intentional
aborts, unexpected cancellations, transport failures, HTTP failures and
stale-generation rejection without exposing raw error text.

```bat
set "TEST_DATABASE_URL="
set "ALLOW_DISPOSABLE_DATABASE_RESET="
set "SJSG_E2E_DIAGNOSTIC=1"
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\run-e2e.ps1 -Suite Full -TestFile employer-recruitment.spec.ts
set "SJSG_E2E_DIAGNOSTIC="
if errorlevel 1 exit /b 1
```

Keep R10.5 blocked until the focused run and the required one-clean-run
aggregate acceptance both pass.

## Owner-approved restore procedure

Restore is destructive to the named isolated browser fixture and must be used
only after a failed upgrade/provisioning decision and a fresh explicit recovery
approval. It first re-verifies archive hashes/catalog and the resume manifest;
it permits recovery from either the pre-upgrade or a partially upgraded state.
It then restores only
`sjsg_e2e_r7_isolated` and the manifest-bound resume root. The pre-restore
resume directory is quarantined outside the repository; it is not silently
deleted.

```bat
call stop-dev.cmd
if errorlevel 1 exit /b %errorlevel%
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\dev-launcher.ps1 -Action AssertStopped
if errorlevel 1 exit /b %errorlevel%
set "TEST_DATABASE_URL="
set "ALLOW_DISPOSABLE_DATABASE_RESET="
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "& '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope Provisioning; if ($LASTEXITCODE) { exit $LASTEXITCODE }; & '.\scripts\restore-retained-e2e-r10.ps1' -ManifestPath (Join-Path $env:SJSG_R10_BACKUP_ROOT 'manifest.json') -ApprovalToken 'RESTORE-sjsg_e2e_r7_isolated-to-verified-migration12-backup'"
```

Required confirmation after restore: backup verification PASS and restored
migration-12 ledger PASS. Do not delete the quarantined resume directory until
the owner compares it with the verified archive and explicitly approves that
cleanup. A restored migration-12 fixture is intentionally not browser-ready for
R10.5; repeat the separately authorized additive procedure before E2E.

The current partially provisioned migration-16 fixture cannot recover an
employer factor whose original TOTP was never checkpointed. The safe recovery
path is therefore a verified migration-12 restore, followed by the ordered
12-to-16 upgrade and corrected deterministic provisioning. The restore requires
a complete verified backup manifest; an incomplete backup directory is not a
valid restore source until the owner separately verifies or reconstructs that
manifest without changing its artifacts.
