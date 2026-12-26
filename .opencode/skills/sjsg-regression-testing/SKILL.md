---
name: SJSG Regression Testing
description: Use when running or planning verification for the Smart Job Skill Gap Analyzer - choosing the correct test tier (database-free contracts, guarded disposable PostgreSQL, browser workflow) and preserving guarded acceptance evidence.
---

# SJSG Regression Testing

Verification tiers, cheapest first. Never skip tiers without recording the
blocker. A collection result is never a runtime result.

## Tier 1 — Database-free contracts (always safe to run locally)

```cmd
.venv\Scripts\python.exe -m pytest --noconftest -q tests\test_r13_razorpay_adapter.py tests\test_r12_payment_webhooks.py tests\test_performance_acceptance.py
```

Expected: 24 passed with only the known Starlette 422/413 deprecation
warnings. Release contracts:

```cmd
.venv\Scripts\python.exe -m pytest --noconftest -q tests\test_r14a_production_readiness.py tests\test_r14b_production_readiness.py tests\test_r14c_release_readiness.py
```

Expected: 50 passed. Combined subset: 74 passed.

Supporting static checks:

```cmd
.venv\Scripts\python.exe -m compileall -q app scripts
.venv\Scripts\python.exe -m pytest --collect-only -q tests
```

Collection must remain 970 tests unless an approved change adds tests.

## Tier 2 — Guarded disposable PostgreSQL (owner runtime; Docker required)

Prerequisites, verified in order:

1. Docker Desktop running; disposable PostgreSQL reachable on
   `127.0.0.1:55432` (the native service on 5432 is NOT the approved target).
2. DPAPI restore succeeds:
   `scripts\isolated-e2e-vault.ps1 -Action Restore -Scope All`.
3. Restored `SJSG_PYTEST_DATABASE_URL`/`SJSG_PYTEST_DATABASE_NAME` match the
   disposable contract (`^sjsg_pytest_[a-z0-9_]+$` at `127.0.0.1:55432`).
4. `scripts\pytest_database_guard.py` and `scripts\verify_migration_hashes.py`
   pass (migration ledger currently 22/22).

The canonical guarded command lives at the current owner action at the top of
`docs/SESSION_HANDOFF.md`. Never substitute ports, databases or identities.

## Tier 3 — Browser workflow

`test-all.cmd` runs the backend-profile probe, full pytest aggregate, launcher
restart, exactly 30 retained browser tests (R13 fixture profile, `@e1|@e2`
excluded) and launcher shutdown. Retain emitted guard/hash markers and the
final exit code; none may be inferred.

## Rules

- One task at a time; run static/collection gates before expensive runtime.
- Do not weaken tests, skip failing tests, inflate timeouts or reset fixtures.
- Preserve all pre-existing uncommitted changes (`git status` before/after).
- Record exact counts, executed vs inspected checks, and every blocker in
  `docs/PROJECT_STATE.md` and `docs/SESSION_HANDOFF.md`.
- Classify mandatory gates PASS / FAIL / BLOCKED / NOT APPLICABLE; an
  unexecuted required check is not PASS. Never fabricate results.
- E2E fixture data stays in the guarded disposable database; destructive
  pytest initialization only against `sjsg_pytest_*` databases.
