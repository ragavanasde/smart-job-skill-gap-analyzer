# Phase 03-B1 — Registration Integrity and Email Identity Synchronization

## Scope and status

Phase 03-B1 implements registration integrity only. It does not create or send
verification challenges, call SMTP, enforce email verification, add OAuth/MFA,
or redesign sessions. Phase 03-A3 is closed as PASS for offline implementation
and runtime verification using the confirmed 283-test owner baseline.

B1 is closed as PASS based on owner confirmation that every prescribed focused,
targeted, full-backend, compilation, frontend and diff gate succeeded after the
A3 test-only remediation. The expected 288-test full-backend baseline is
owner-reported; it was not independently captured in this workspace session.

## Account-creation inventory

Repository inspection found one runtime account-creation path:
`POST /auth/register`. Administrator endpoints update existing accounts but do
not create them. Direct `User(...)` construction is confined to synthetic tests.
Future account-creation paths must call the same candidate-account service or
provide equivalent reviewed atomic identity guarantees.

## Transaction and uniqueness design

The route validates and normalizes email with the A3 `strip().lower()`
normalizer, hashes the password with the existing bcrypt primitive, and calls
`create_candidate_account()`. One SQLAlchemy transaction:

1. inserts a `Role.USER` account using the normalized email;
2. flushes only to obtain the preserved database-assigned `users.id`;
3. inserts one primary `email_identities` row for that user with the same email
   and normalized email and `verified_at = NULL`;
4. stages the existing refresh-token response; and
5. commits all records together.

Any failure rolls the transaction back. Missing A3 structures fail closed;
registration never falls back to a user-only record. Existing account IDs,
hashes, roles, states, timestamps and ownership rows are untouched.

The pre-query duplicate check was removed because it had a time-of-check race.
PostgreSQL's exact `users.email` unique constraint and canonical
`email_identities.normalized_email` unique constraint are final authorities.
An `IntegrityError` rolls back every staged row and becomes a controlled generic
409 response. Concurrent normalized variants therefore create at most one user,
one email identity and one refresh record.

## Privilege and privacy decisions

- Public input cannot select a role; extra registration fields are rejected and
  the service has no role parameter. Every public account is `Role.USER`.
- New and migrated email identities remain unverified. No historical account is
  automatically verified.
- Duplicate conflicts return only `Registration could not be completed.` No
  email, password, hash, constraint name or provider/database detail is returned
  or logged. The frontend no longer replaces this with an account-existence
  disclosure.
- Successful registration retains the existing token response and login flow.
  This preserves current clients while B2–B4 remain disabled.
- A distinct 409 status remains observable for compatibility. Full
  status/body-equivalent enumeration resistance would require an approved API
  and frontend contract change in B4; no fake token or account takeover-prone
  behavior is introduced to conceal it.

## Historical unverified-account rollout

Production verification enforcement is not activated in B1. Historical users
continue to authenticate exactly as before, and their A3-backfilled primary
identity stays unverified. Before B4, an approved rollout must define which
features require verification, a notification/grace period, support and recovery
paths, and administrator/recruiter handling. Enforcement must be feature-scoped,
auditable, reversible without changing verification truth, and must never merge,
delete, disable or silently verify a historical account.

## Regression coverage and gates

`tests/test_registration_identity_integrity.py` covers canonical atomic account
and unverified identity creation, normalized duplicates, concurrent registration,
refresh-row singularity, rollback after interrupted token issuance, candidate-only
roles, login compatibility and sensitive-response redaction. Existing registration,
A3 migration and recovery regressions remain in the targeted set.

| Gate | Result |
| --- | --- |
| Phase 03-A3 offline closure | PASS; confirmed 46 targeted and 283 full backend |
| B1 Python compilation | PASS |
| B1 targeted collection | PASS; 47 tests, 1 existing warning |
| Full backend collection | PASS; 288 tests, 1 existing warning |
| Frontend lint | PASS |
| Frontend typecheck/build | PASS |
| `git diff --check` | PASS |
| B1 owner runtime after remediation | PASS; all prescribed gates owner-confirmed |
| B1 full-backend baseline | PASS; expected 288 tests, owner-reported rather than independently captured |
| Main/historical database | NOT ACCESSED; production clearance remains blocked |
| B2 challenge/delivery/provider work | NOT STARTED |

## Exact native Windows CMD verification

Run each line from native Windows CMD. Only the approved disposable PostgreSQL
identity is accepted, the password is not printed or embedded in the URL, and
all temporary variables are cleared.

```cmd
cd /d C:\Users\rsrag\PycharmProjects\smart-job-skill-gap-analyzer
set "B1_PG_CONTAINER="
for /f "delims=" %I in ('docker ps --filter "ancestor=postgres:15.5-alpine" --filter "publish=55432" --format "{{.Names}}"') do @if not defined B1_PG_CONTAINER set "B1_PG_CONTAINER=%I"
if not defined B1_PG_CONTAINER (echo Approved disposable PostgreSQL container is not running & exit /b 1)
for /f "delims=" %U in ('docker exec %B1_PG_CONTAINER% printenv POSTGRES_USER') do @set "B1_PG_USER=%U"
for /f "delims=" %D in ('docker exec %B1_PG_CONTAINER% printenv POSTGRES_DB') do @set "B1_PG_DATABASE=%D"
if /i not "%B1_PG_USER%"=="sjsg_test" (echo Disposable PostgreSQL user mismatch & exit /b 1)
if /i not "%B1_PG_DATABASE%"=="sjsg_test_db" (echo Disposable PostgreSQL database mismatch & exit /b 1)
set "PGPASSWORD="
for /f "delims=" %P in ('docker exec %B1_PG_CONTAINER% printenv POSTGRES_PASSWORD') do @set "PGPASSWORD=%P"
if not defined PGPASSWORD (echo Disposable PostgreSQL password is unavailable & exit /b 1)
set "TEST_DATABASE_URL=postgresql+psycopg2://sjsg_test@127.0.0.1:55432/sjsg_test_db"
set "ALLOW_DISPOSABLE_DATABASE_RESET=sjsg_test_db@127.0.0.1:55432"
.venv\Scripts\python.exe -m pytest -q tests/test_identity_schema_migration.py::test_legacy_create_all_cannot_create_migration_owned_identity_tables
.venv\Scripts\python.exe -m pytest -q tests/test_registration_identity_integrity.py tests/test_auth_registration.py tests/test_identity_schema_migration.py tests/test_password_recovery_security.py
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m compileall -q app tests
cd frontend
npm run lint
npm run build
cd ..
git diff --check
set "TEST_DATABASE_URL="
set "ALLOW_DISPOSABLE_DATABASE_RESET="
set "PGPASSWORD="
set "B1_PG_CONTAINER="
set "B1_PG_USER="
set "B1_PG_DATABASE="
```

## Stop point and blockers

B1 is complete for its offline scope. Production enablement remains blocked by unverified historical production
data, production migration rehearsal/backup evidence, the approved historical
verification rollout, and all existing identity and Phase 02 production gates.
No live SMTP or other provider access is authorized by B1.
