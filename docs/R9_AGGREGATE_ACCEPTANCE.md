# R9 Aggregate Acceptance

## Current status

R9.1-R9.4 and aggregate R9 are **CLOSED/PASS** on owner-confirmed guarded
acceptance evidence dated 2026-12-17.

The owner-confirmed additive retained-fixture upgrade and read-only verification
are complete. The `sjsg_e2e_r7_isolated` database now has the exact twelve-entry
migration ledger with existing fixture data preserved.

## Acceptance checklist

- [x] R9.3 owner runtime: 21 passed in 6.34 seconds; database isolation PASS.
- [x] R9.4 frontend lint, TypeScript/E2E TypeScript and production build PASS.
- [x] R9.4 non-database portal contracts PASS (6/6).
- [x] All 12 immutable migration SHA-256 hashes match their pinned values.
- [x] Guarded full Python regression PASS: 634 tests passed with three
  non-blocking deprecation warnings in 722.10 seconds (expected collection: 634,
  derived from the owner-confirmed R8 baseline of 582 plus 52 R9 tests:
  12 R9.1, 13 R9.2, 21 R9.3 and 6 R9.4).
- [x] Explicit isolated browser fixture additive upgrade reaches the exact
  12-version migration ledger without reset.
- [x] Read-only retained-fixture verification PASS for the two synthetic
  identities, administrator MFA, resume, active target, custom application and
  coding evidence. The exact ledger includes the retained R8 provenance
  migration and the R9.1 organization migration.
- [x] Full one-worker installed Edge/Chrome browser workflow PASS, including
  the focused employer organization spec (2/2 PASS).
- [x] Launcher-owned shutdown/restart and frontend/backend readiness PASS.
- [x] Browser artifacts remain secret-safe and contain no legal identifiers,
  invitation tokens, credentials or MFA material.

All mandatory items have owner-confirmed PASS evidence. The three deprecation
warnings are retained for future framework maintenance and do not block R9.

## Retained execution procedure (completed)

The isolated fixture is already upgraded and verified; do not repeat that
operation. From the repository root in a normal owner CMD session, first run
only the corrected employer organization browser spec through the guarded
launcher:

```cmd
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\scripts\run-e2e.ps1" -Suite Full -TestFile "employer-organizations.spec.ts" -VerifyLauncherRestart
```

Expected evidence: the exact 12-migration read-only browser guard passes and
both tests in `employer-organizations.spec.ts` pass. If that focused run passes,
repeat the aggregate workflow:

```cmd
test-all.cmd
```

   Expected evidence: browser database guard PASS with twelve migrations,
   frontend static gates PASS, 15/15 browser tests PASS with one worker, the
   guarded full Python regression PASS with 634 tests (plus only documented
   non-blocking warnings), and launcher lifecycle PASS.

These commands completed successfully for R9 acceptance. Do not rerun them for
closure or repeat the fixture upgrade. Never substitute
the main database, the protected legacy browser database, or one isolated
database for the other.
