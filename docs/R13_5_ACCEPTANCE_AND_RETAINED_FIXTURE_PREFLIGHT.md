# R13.5 Aggregate Acceptance and Retained-Fixture Readiness

## Status and safety boundary

Prepared 2026-12-24 after R13.4 owner correction. R13.4 is CLOSED/PASS on
split evidence: 114 previously passing tests and a corrected 52-test run passed
in 62.88 seconds with no reported failures, errors, skips or warnings. The
latest 52-test summary did not repeat guard/hash markers; separately verified
immutable migration hashes are 21/21 with all 20 predecessors unchanged.
R13.5 is **OPEN/STABILIZATION**. Infrastructure gates remain owner-confirmed, but
focused R13 acceptance subsequently passed 4/4, confirming that notification
overlay behavior. The next full backend aggregate reached 635 passed, 61 failed
and 219 errors in 579.71s with 9 warnings; browser execution did not start. A
historical teardown can leave the disposable ledger below migration 21, after
which the existing privacy dependency correctly returns 503 and current-schema
tests encounter missing R11 tables. The guarded pytest-boundary repair requires
exact disposable identity and reset authority before rebuilding. Two frontend
contracts were stale and are corrected without changing production behavior.
Synthetic-user teardown now uses a disposable-only helper that removes only
untouched default R13 subject rows after re-validating the exact disposable
identity/reset authority; non-default privacy state refuses cleanup and
requires guarded schema restoration rather than bypassing retention
constraints.
Changed test infrastructure is limited to the guarded boundary helper,
synthetic-user cleanup helper, affected teardown paths and regression
contracts; no application or migration file changed.
Affiliate integration is cancelled and excluded from future commercial scope;
existing learning recommendations and credential functionality remain
preserved and are not changed by this stabilization.
The earlier focused R13 run reached 3/4 because the test asserted the trigger
while the MUI Popover overlay was open. The later 4/4 owner run confirmed the
modal aria-hiding, Escape close and focus restoration behavior. The test now
validates the visible overlay and then asserts the exact bounded count label.
Opt-in diagnostics expose only trigger visibility, aria-hidden ancestry,
accessibility-tree presence, overlay role and focus owner. The route still matches suffixes and synchronizes
on the intercepted HTTP 200; no production behavior is changed by this test
correction.

Local validation after the correction passes E2E TypeScript, frontend lint,
production build, 30-test guarded Playwright collection, Python compilation,
pytest collection **879 tests** (including four cleanup-boundary regressions),
migration hashes 21/21 and `git diff --check`.
Database-backed pytest and browser runtime remain owner-only gates; collection
is not execution evidence. The latest owner backend attempt reached 226
passed, 14 warnings and 8 errors in 340.99s, all eight errors being retained
fixture safety contracts that were wrapped by global schema recovery while
their tests monkeypatched disposable URL/reset authority. The corrected eight
tests are explicitly marked `database_guard_contract`; the dedicated
`--r13-safety-contracts` mode accepts only that marker and skips database
session/schema recovery. It passed all eight together in clean and
synthetic-inherited environments (8 passed, 32 deselected) with no database
connection. Normal tests retain fail-closed disposable identity, reset
authority and restoration checks. The full aggregate owner action at the top
of `docs/SESSION_HANDOFF.md` executes each contract exactly once through
normal `pytest -q`; R13.5 remains open.
The previously reported 915-test count has no retained collection manifest in
the repository or local temporary evidence. The available local
`r13collect.txt`, `r13collect2.txt`, `r13_collect_venv.txt` and
`r13_collect_venv2.txt` manifests recorded 872, 873, 873 and 875 items during
prior edits; the current manifest is 879. The owner
focused module set now collects 226 tests, superseding the earlier 183
manifest. The intentionally ignored manual/import-time files collect zero
tests when explicitly checked, and no executable test file was removed here.
The owner has completed the retained backup and
independent verification at
`%LOCALAPPDATA%\SmartJobSkillGapAnalyzer\backups\r13-m18-preupgrade-20261224-01`:
backup hashes and archived resume manifest PASS, and `[sjsg-r13-retained]
Verify PASS`. No database-guard or migration-hash marker was reported by the
owner, so none is inferred. No upgrade, provisioning, restore, database,
launcher or vault operation has been executed by Codex. The owner subsequently
confirmed immutable hashes 21/21, stopped-writer PASS,
`isolated_e2e_upgrade-retained-r13=PASS` and `[sjsg-r13-retained] Upgrade PASS`.
The owner subsequently confirmed stopped-writer checks,
`isolated_e2e_r13_fixture_verify=PASS`,
`isolated_e2e_r13_synthetic_fixture_provision=PASS` (read-only),
`[sjsg-r13-retained] Provision PASS` and `[sjsg-r13-retained] VerifyFixture
PASS`. Focused R13 acceptance previously passed 4/4; targeted acceptance
reached 10/11 before opt-in diagnostics identified the repeated axe
`label-content-name-mismatch` on the shared notification IconButton. The
visible Badge count is now always included in the bounded accessible name and
the browser contract covers zero, single-digit, double-digit, 99 and 99+
counts, while navigation checks the visible Avatar initial in the profile
button name. The next operation is the full aggregate command at the top of
`docs/SESSION_HANDOFF.md`; the eight safety contracts execute once through its
normal `pytest -q` path. R13.5 remains open.

The retained browser fixture is now owner-confirmed at migration 21 after the
verified migration-18 backup and guarded upgrade. R11 and R12 profiles remain
unchanged at migrations 17 and 18. Recovery
is verified restoration from that manifest; destructive downgrade is not an
approved recovery path.

## Integration audit and safeguards

- R13.1 durable tasks/notifications, R13.2 privacy export/deletion, R13.3
  organization closure and R13.4 reconciliation all retain server-side
  authorization, immutable evidence, generation/version fencing and free
  workflow independence. The current R13.4 owner evidence is split rather
  than a fabricated aggregate; guard/hash markers are not inferred from the
  latest summary.
- `provision_isolated_e2e.py` now names explicit R12 (18), R13.1 (19), R13.2
  (20) and current R13 (21) ledgers. Historical verifiers pass their declared
  boundary; the current verifier requires all 21 entries.
- The read-only database guard and launcher accept the same explicit profiles:
  `r11` = 17, `r12` = 18, `r13_1` = 19, `r13_2` = 20 and `r13`/`current` =
  21. No profile accepts an arbitrary ledger or silently substitutes the
  retained browser database for the disposable test database.
- `provision-retained-e2e-r13.ps1` and
  `provision_retained_e2e_r13.py` reuse the R10 backup/restore machinery,
  require stopped launcher writers, exact `sjsg_e2e_r7_isolated` identity,
  migration-18 source ledger, manifest hashes and independent verification.
  Provisioning is read-only and repeatable: it verifies existing R11/R12
  identities, resume files, learning/progress, credential, recruitment and
  subscription prerequisites plus all R13 tables; it does not fabricate
  deletion, closure, notification or payment evidence.
- `run-e2e.ps1 -Fixture R13` uses the migration-21 guard and R13 verifier.
  Four `@r13` browser checks are excluded from R11/R12 runs and included in
  R13 runs. Existing test-e2e/test-all defaults remain R11 so historical
  fixture boundaries cannot be silently changed; set the profile explicitly
  for R13 acceptance.

## Focused browser coverage

`frontend/e2e/specs/r13-privacy-reconciliation.spec.ts` collects four tests
using the existing worker-scoped candidate, employer and administrator
synthetic identities:

1. Candidate privacy page exposes bounded export/deletion controls and no
   credential, secret or payment-instrument material.
2. Employer organization closure is OWNER-scoped and requires an explicit
   confirmation dialog; the test cancels before any mutation.
3. Candidate notification center is recipient-scoped and exposes only
   allowlisted in-app content.
4. Administrator reconciliation is accessible and shows the server-owned
   empty/evidence state without invoking a financial mutation.

Destructive lifecycle, concurrency, idempotency, retention and financial
fencing remain covered by the R13 PostgreSQL suites. Browser diagnostics are
opt-in, status/branch-only and never print response bodies, identifiers,
credentials, evidence URLs or tokens.

## Ordered owner operations

Run each operation in a fresh Windows CMD session or continue only after the
previous command reports its PASS marker. The only current owner action is the
focused accessibility retest at the top of `docs/SESSION_HANDOFF.md`; the
backup, upgrade and provisioning commands below are historical records.

### 1. Stop writers and prepare a new backup path (read-only setup)

Prerequisite: owner confirms the path is outside the repository and does not
already exist. No database write is performed.

```bat
cd /d C:\Users\rsrag\PycharmProjects\smart-job-skill-gap-analyzer
call stop-dev.cmd || exit /b 1
set "TEST_DATABASE_URL="
set "ALLOW_DISPOSABLE_DATABASE_RESET="
set "SJSG_R13_BACKUP_ROOT=%LOCALAPPDATA%\SmartJobSkillGapAnalyzer\backups\r13-m18-preupgrade-20261224-01"
if exist "%SJSG_R13_BACKUP_ROOT%" (echo Backup destination already exists; choose a new suffix.& exit /b 1)
```

Expected marker: launcher stopped. Stop on any shutdown failure, existing
destination, missing vault configuration or unexpected listener.

### 2. Create the migration-18 backup (separate owner approval)

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "& '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope Provisioning; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; .\.venv\Scripts\python.exe .\scripts\verify_migration_hashes.py; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; & '.\scripts\provision-retained-e2e-r13.ps1' -Action Backup -BackupDirectory $env:SJSG_R13_BACKUP_ROOT; exit $LASTEXITCODE"
```

Required markers: `immutable_migration_hashes=PASS 21/21`, migration-18
preflight PASS, PostgreSQL archive catalog validation PASS, resume hash
validation PASS and a new `manifest.json`. Stop and preserve the incomplete
directory if any stage fails; never overwrite or delete it.

### 3. Independently verify the backup (separate owner approval)

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "& '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope Provisioning; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; & '.\scripts\provision-retained-e2e-r13.ps1' -Action Verify -BackupDirectory $env:SJSG_R13_BACKUP_ROOT -ManifestPath (Join-Path $env:SJSG_R13_BACKUP_ROOT 'manifest.json'); exit $LASTEXITCODE"
```

Required marker: `[sjsg-r13-retained] Verify PASS` and independent
`verification.json` bound to the manifest hash. Do not continue without owner
confirmation that the archive and resume root are recoverable. Hash/catalog
verification does not prove full semantic restore integrity.

### 4. Apply migration 18-to-21 (separate destructive approval)

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "& '.\scripts\provision-retained-e2e-r13.ps1' -Action Upgrade -ManifestPath (Join-Path $env:SJSG_R13_BACKUP_ROOT 'manifest.json') -ApprovalToken 'UPGRADE-sjsg_e2e_r7_isolated-18-to-21'; exit $LASTEXITCODE"
```

Required marker: `isolated_e2e_upgrade-retained-r13=PASS`. The wrapper must
recheck the exact manifest, source ledger 18 and isolated identity before the
ordered migration runner writes. Any failure blocks provisioning.

### 5. Verify the additive ledger (read-only)

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "& '.\scripts\provision-retained-e2e-r13.ps1' -Action VerifyFixture; exit $LASTEXITCODE"
```

Required markers: `isolated_e2e_r13_fixture_verify=PASS` and a 21-entry
read-only ledger. Stop if any identity, schema, account, resume, catalog,
credential, recruitment or subscription prerequisite fails.

### 6. Run focused R13 browser acceptance

Prerequisites: steps 1–5 passed, launcher may then be started only by the
guarded runner, and all synthetic credentials are restored from DPAPI.

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\run-e2e.ps1 -Fixture R13 -Suite Full -TestFile r13-privacy-reconciliation.spec.ts -VerifyLauncherRestart
```

Expected collection: **4 tests**; required marker: `Full browser workflow PASS`
for the focused file. Stop on any database, migration, fixture, readiness,
authorization or accessibility failure. Do not reset or reprovision to mask a
failure.

### 7. Run clean full aggregate acceptance

Only after focused R13 browser PASS and the owner approves the aggregate:

```bat
set "SJSG_E2E_FIXTURE_PROFILE=R13"
call test-all.cmd
```

Expected gates: 21/21 hashes, exact R13 database guard, fixture verification,
frontend lint/build/E2E TypeScript, complete backend regression, all browser
specs including four R13 tests, launcher restart/readiness and sanitized
cleanup. The exact test count must be recorded from the command output; no
count is inferred here.

### 8. Emergency restoration (fresh explicit approval only)

Use only after a failed upgrade/provisioning decision. It is destructive to
the named isolated fixture and quarantines the existing resume root outside
the repository.

```bat
call stop-dev.cmd || exit /b 1
set "TEST_DATABASE_URL="
set "ALLOW_DISPOSABLE_DATABASE_RESET="
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "& '.\scripts\provision-retained-e2e-r13.ps1' -Action Restore -ManifestPath (Join-Path $env:SJSG_R13_BACKUP_ROOT 'manifest.json') -ApprovalToken 'RESTORE-sjsg_e2e_r7_isolated-to-verified-migration18-backup'; exit $LASTEXITCODE"
```

Required markers: backup verification PASS, restored migration-18 ledger
PASS, exact database identity and resume quarantine. Do not remove the
quarantined resume directory until the owner compares it with the verified
archive and separately approves cleanup.

## Local evidence and remaining gates

PASS: migration hashes 21/21; Python compilation; frontend lint/build/E2E
TypeScript; retained safety contract collection 33 tests; R13 browser
collection 4 tests (30 tests in the complete Playwright project); explicit
R11/R12/R13.1/R13.2/current profile transport **6/6 PASS**; OpenAPI/import and
diff validation. NOT RUN/BLOCKED:
disposable PostgreSQL runtime, retained backup/upgrade/provisioning/restore,
launcher runtime and browser runtime. R13.5 remains open until the owner has
independently verified the backup, approved the additive upgrade/provisioning,
passed focused R13 browser acceptance and completed one clean aggregate.
