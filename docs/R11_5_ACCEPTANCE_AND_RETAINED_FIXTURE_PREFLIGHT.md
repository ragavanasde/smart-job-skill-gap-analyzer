# R11.5 Acceptance and Retained-Fixture Upgrade Preflight

## Status and safety boundary

Tooling and acceptance recorded 2026-12-20. R11.1 through R11.5 and aggregate
R11 are **CLOSED/PASS** on owner-confirmed guarded evidence: 772 backend tests
passed with 9 warnings in 1121.60 seconds, the full browser workflow passed,
the targeted PostgreSQL regression passed 59/59, migration integrity passed
17/17, and retained-fixture backup, verification, upgrade, provisioning and
focused R11 browser acceptance passed. This document remains the retained
fixture safety and recovery record; it does not authorize production activation
or future fixture mutation. The nine warnings are non-blocking framework
maintenance debt.

Migration integrity remains a read-only prerequisite: all 17 migration files
must continue to hash exactly, including migration 17
`20261219_01_learning_catalog_credentials` SHA-256
`c4b2db4e0133ee11e040383d58aba8e329ab6b0be21cd7d286b9e17f1c5afba2` and all
sixteen predecessor hashes byte-for-byte.

## Evidence ledger and audit result

| Batch | Preserved evidence | Current classification |
|---|---|---|
| R11.1 | DPAPI restoration, database guard, 8 focused tests in 19.00s, migration ledger 17/17 | CLOSED/PASS |
| R11.2 | 37 tests in 25.13s, database guard, migration ledger 17/17, one Starlette warning | CLOSED/PASS |
| R11.3 | 46 tests in 28.30s, database guard, migration ledger 17/17, one Starlette warning | CLOSED/PASS |
| R11.4 | 51-test PostgreSQL gate, full browser workflow, static checks and retained-fixture acceptance | CLOSED/PASS |
| R11.5 | 772-test backend aggregate, 59/59 targeted PostgreSQL regression, full browser workflow, retained-fixture lifecycle and 17/17 hashes | CLOSED/PASS |

Source review confirms that R11.4 uses the existing target/skill-gap and
progress boundaries rather than a second roadmap system. Recommendation API
contracts are implemented in `app/api/learning_api.py` and
`app/services/learning_recommendation_service.py`; credential ownership and
manual-review contracts are in `app/api/credential_api.py` and
`app/services/credential_service.py`; typed clients and sensitive-state
cleanup are in `frontend/src/api/learningApi.ts`,
`frontend/src/api/credentialApi.ts`, `frontend/src/hooks/useSensitiveRequestScope.ts`
and the learning/credential/admin pages. Existing contract coverage includes
`tests/test_r11_catalog_contract.py`, `tests/test_r11_recommendations.py`,
`tests/test_r11_credentials.py`, migration tests and
`tests/test_r11_frontend_contract.py`.

Before aggregate execution, the owner must verify the remaining browser and
compatibility gaps: recommendation free-alternative reservation and stable
cursor paging; stale-target and unsafe-link behavior; exact credential retries,
conflicts, withdrawal and same-owner resubmission; admin recent-TOTP review,
expiry and revocation; account/tenant isolation; logout and stale-sensitive
response clearing; responsive layouts; keyboard, screen-reader and contrast
states; and preservation of all R7-R10 workflows. Exact route allowlists,
historical migration boundaries and current-schema fixtures must be collected
explicitly. An unexecuted gate is not PASS.

## Retained fixture prerequisites

The retained identity is exactly `sjsg_e2e_r7_isolated` on the approved
disposable PostgreSQL instance. The source restore point for this batch must be
the migration-16 ledger (the first sixteen entries in
`scripts/provision_isolated_e2e.py`), with the existing CurrentUser DPAPI vault
intact. Use a new backup directory outside the repository, for example
`%LOCALAPPDATA%\SmartJobSkillGapAnalyzer\backups\r11-m16-preupgrade-20261220-01`;
the owner must confirm it does not already exist. Preserve all prior backups.

The R10.5 scripts already enforce the stopped-writer guard, exact database
identity, manifest-bound archive hashes, resume-file hashes, approval tokens,
and unset `TEST_DATABASE_URL`/`ALLOW_DISPOSABLE_DATABASE_RESET`. Their archive
catalog/hash checks do not prove semantic restore correctness. Recovery still
requires the original Windows CurrentUser DPAPI vault; a missing vault blocks
recovery and must never regenerate credentials. Restore is the only rollback
path; destructive downgrade is prohibited.

The R11-aware wrapper is now implemented in
`scripts/provision-retained-e2e-r11.ps1` and
`scripts/provision_retained_e2e_r11.py`. It extends the proven R10 backup and
restore scripts with a profile-bound migration-16 ledger, exact container and
launcher guards, an independently recorded manifest verification, a locked
16-to-17 upgrade action and an idempotent self-reported credential fixture.
The original R10 default remains unchanged. The owner separately approved and
completed the documented database/fixture operations; their PASS results are
recorded in the closure ledger above. Database-independent tooling contract
coverage was **17/17 PASS**, followed by the owner PostgreSQL/browser gates.

The browser fixture inventory now includes the dedicated R11 recommendation,
credential lifecycle and admin-review coverage. The owner confirmed focused R11
browser acceptance and the full browser workflow; no missing browser gate is
being treated as PASS.

## Safe owner command sequence (historical execution record)

The following first stages are read-only or backup creation and are provided
for separate owner approval. Do not continue after a failed command. Run from
the repository root in one fresh Windows CMD session:

### 1. Stop writers and select a new backup path

```bat
call stop-dev.cmd
if errorlevel 1 exit /b %errorlevel%
set "TEST_DATABASE_URL="
set "ALLOW_DISPOSABLE_DATABASE_RESET="
set "SJSG_R11_BACKUP_ROOT=%LOCALAPPDATA%\SmartJobSkillGapAnalyzer\backups\r11-m16-preupgrade-20261220-01"
if exist "%SJSG_R11_BACKUP_ROOT%" (echo Backup destination already exists; choose a new suffix.& exit /b 1)
```

The launcher must report a clean stopped-writer assertion. Do not kill
unrelated processes. If shutdown or listener verification fails, stop here.

### 2. Restore existing vault material and create the migration-16 backup

Do **not** run vault `Initialize`; it may extend a vault only in a separately
approved provisioning flow. Restore the existing provisioning scope, verify
the immutable ledger, then create the backup. This operation does not upgrade
or provision anything:

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "& '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope Provisioning; if ($LASTEXITCODE) { exit $LASTEXITCODE }; .\.venv\Scripts\python.exe .\scripts\verify_migration_hashes.py; if ($LASTEXITCODE) { exit $LASTEXITCODE }; & '.\scripts\provision-retained-e2e-r11.ps1' -Action Backup -BackupDirectory $env:SJSG_R11_BACKUP_ROOT; if ($LASTEXITCODE) { exit $LASTEXITCODE }"
```

After the R11-aware wrapper is approved, its separate backup command must
require the exact database name, migration-16 source ledger, 17/17 file hashes,
archive catalog validation, resume manifest hashes and a newly created
`manifest.json`. It must refuse an existing destination and must not upgrade.

### 3. Independent verification (required before any write)

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "& '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope Provisioning; if ($LASTEXITCODE) { exit $LASTEXITCODE }; & '.\scripts\provision-retained-e2e-r11.ps1' -Action Verify -BackupDirectory $env:SJSG_R11_BACKUP_ROOT -ManifestPath (Join-Path $env:SJSG_R11_BACKUP_ROOT 'manifest.json'); if ($LASTEXITCODE) { exit $LASTEXITCODE }"
```

The R11 wrapper performs this independently from backup creation; do not
substitute the R10 profile. Owner confirmation must include
archive/hash, migration-16 ledger, exact database identity and resume-storage
verification. Catalog/hash verification is not a semantic restore proof.

### 4. Approved upgrade and synthetic provisioning (separate owner approvals)

Only after stages 1-3 pass and the owner approves the exact wrapper and token:

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "& '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope Provisioning; if ($LASTEXITCODE) { exit $LASTEXITCODE }; & '.\scripts\provision-retained-e2e-r11.ps1' -Action Upgrade -ManifestPath (Join-Path $env:SJSG_R11_BACKUP_ROOT 'manifest.json') -ApprovalToken 'UPGRADE-sjsg_e2e_r7_isolated-16-to-17'; if ($LASTEXITCODE) { exit $LASTEXITCODE }"
```

The wrapper verifies the independently recorded manifest before the migration
runner acquires its ordered lock. A separate provisioning approval is required:

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "& '.\scripts\provision-retained-e2e-r11.ps1' -Action Provision -ApprovalToken 'PROVISION-sjsg_e2e_r7_isolated-r11-credential'; if ($LASTEXITCODE) { exit $LASTEXITCODE }"
```

After a successful provisioning operation, run verification as a separate
owner-approved operation:

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "& '.\scripts\provision-retained-e2e-r11.ps1' -Action VerifyFixture; if ($LASTEXITCODE) { exit $LASTEXITCODE }"
```

Provisioning uses an existing DPAPI-restored candidate identity and the
approved credential service, creates only a `SELF_REPORTED` credential with a
stable idempotency key, and refuses an existing credential lacking matching
idempotency evidence. It also performs the explicit synthetic curation needed
after migration 17's conservative legacy backfill: two policy-approved `FREE`
learning resources for the retained Docker and REST API gaps, with `UNKNOWN`
certificate cost and no inferred provider or credential outcome. Replays keep
their stable catalog IDs and conflicting retained titles fail closed. It never
creates issuer-confirmed status, regenerates MFA factors or overwrites a
handoff/backups. Read-only verification applies the production recommendation
eligibility predicate to both rows before browser execution.

### 5. Aggregate execution after fixture approval

After upgrade and read-only fixture verification report `17/17 PASS`, run the
R11-focused browser specs first, then the retained R7-R10 browser workflow,
then the guarded full aggregate (`test-all.cmd`) exactly once for closure. Do
not reset or reprovision between a failed test and recovery; use the verified
backup restore procedure and a fresh owner decision.

The guarded disposable-PostgreSQL compatibility command retained from the
R11.4 handoff is the owner command for the backend gate (it is not executed by
this preflight):

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "& '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; if ([string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_URL) -or [string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_NAME)) { throw 'Missing guarded pytest database environment' }; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME + '@127.0.0.1:55432'; .\.venv\Scripts\python.exe .\scripts\pytest_database_guard.py; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; .\.venv\Scripts\python.exe .\scripts\verify_migration_hashes.py; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; .\.venv\Scripts\python.exe -m pytest -q tests\test_r11_credentials.py tests\test_r11_recommendations.py tests\test_r11_catalog_contract.py tests\test_r11_learning_catalog_migration.py tests\test_r11_frontend_contract.py tests\test_skill_gap_upgrade.py tests\test_learning_progress_integrity.py tests\test_regressions.py"
```

After separately approved fixture preparation, the final one-clean-run
aggregate command is exactly:

```bat
test-all.cmd
```

`test-all.cmd` reported the migration ledger, database isolation, Python
regression, frontend static/type/build checks, one-worker browser workflow and
launcher restart/stop gates. The focused R11 browser acceptance collection was
**5/5 PASS**; no browser gate is inferred from collection alone.

## Acceptance gates and recovery

R11.5 closure evidence is now recorded as follows:

- R11.1-R11.4 focused and compatibility suites pass, including the owner
  R11.4 PostgreSQL gate and independently confirmed frontend checks.
- Migration files 1-17 hash exactly, historical boundaries stop at their
  intended versions, route allowlists include only approved routes, and ORM
  ownership matches the latest schema.
- The isolated migration-16 backup has an independently verified manifest,
  archive catalog, resume hashes, database identity and DPAPI availability;
  additive upgrade reaches migration 17 and repeat upgrade is idempotent.
- Synthetic R11 credentials/resources are provisioned deterministically and
  interruption-safe without duplicate accounts, MFA factors, catalog rows or
  credentials. No sensitive material appears in logs or browser artifacts.
- Browser coverage passes recommendations, free alternatives, cursor paging,
  stale targets, safe links, credential lifecycle/retry/conflict/withdrawal/
  resubmission, admin recent-TOTP review/expiry/revocation, isolation, stale
  response clearing, responsive layouts and accessibility, while R7-R10 remain
  green.
- A clean guarded backend/frontend/browser aggregate, database isolation and
  launcher lifecycle passed. Production external providers, monetization and
  credential verification remain disabled.

Owner evidence: **772 backend tests passed with 9 warnings in 1121.60 seconds**;
the full browser workflow passed; the targeted PostgreSQL regression passed
**59/59**; migration integrity passed **17/17**; and retained-fixture backup,
independent verification, upgrade, provisioning, fixture verification and
focused R11 browser acceptance passed.

On failure, stop the pipeline, preserve the incomplete artifacts, and report
the failing stage without deleting the backup. Recovery requires owner
approval, the original DPAPI vault and the verified restore script bound to
`sjsg_e2e_r7_isolated`; never use a destructive downgrade or the main database.

## Owner approval required

Each R11-aware backup, independent verification, migration-16-to-17 upgrade,
synthetic credential provisioning, fixture verification and restore operation
was separately owner-approved for this acceptance record. Future fixture
mutation still requires fresh approval using the exact tokens above. R11.5 and
aggregate R11 are **CLOSED/PASS**; production activation remains blocked.

Preventive lessons for R12-R14: historical tests must use explicit migration
boundary helpers rather than the current latest runner, and synthetic identity
fixtures must use the shared password-hash contract. Retained-fixture recovery
must remain manifest-bound, DPAPI-dependent and fail closed.
