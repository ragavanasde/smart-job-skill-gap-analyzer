# Phase 03-A3 — Versioned Identity Schema Migration

## Scope and status

Phase 03-A3 adds only the migration-owned identity foundation approved by the
Phase 03-A1 architecture and Phase 03-A2 inventory. It does not enable email
verification, OAuth, browser cookies, MFA, organization membership or any new
authentication API behavior.

Phase 03-A3 is **PASS for offline implementation and runtime verification**.
After the fixture remediation, the owner confirmed 46 targeted tests passed
with 2 warnings in 76.42 seconds and all 283 backend tests passed with 2 warnings
in 111.55 seconds. The SQL preflight reported zero incompatible password hashes,
email collisions, token-integrity findings and ownership orphans. Standalone
migration check exited 0 twice, both migrations are applied, repeated upgrade
applied zero migrations with exit 0, compilation and `git diff --check` exited
0, and temporary database variables were cleared.

The failure was caused by ordinary synthetic ORM fixtures storing descriptive
placeholder strings instead of bcrypt hashes. The migration validator matches
the format produced and verified by the existing authentication primitives,
and its deliberate invalid-hash regression remains rollback-scoped. Static
inspection found explicit cleanup for the affected fixture families and no
missing teardown path. The correction gives all ordinary synthetic users one
non-secret, valid bcrypt test hash; it neither deletes users nor changes the
migration validator. A source-level regression rejects future literal
placeholder hashes in `User(...)` fixtures. The count-only disposable SQL check
now uses the migration's complete bcrypt-format rule.

Phase 03-A2 is closed as PASS for its repository assessment and confirmed
disposable preflight. Owner evidence: the disposable identity guard passed;
five core tables, 33 columns, 35 constraints and 15 indexes were reported;
email-collision and token-integrity counts were zero; all 18 ownership edges had
zero orphans; four nullable administrative audit actors were preserved; no
known legacy identity remnants were found; `ROLLBACK` completed with exit 0;
and the disposable `users` total was zero. Actual historical account clearance
remains **NOT VERIFIED**.

## Ordered migration and concurrency

The ordered ledger version is `20261130_01_identity_foundation`, after the
resume-storage migration. One PostgreSQL transaction performs preflight,
additive DDL, backfill validation and ledger insertion. A transaction-scoped
advisory lock serializes migration runners. A five-second lock timeout bounds
lock acquisition. `SHARE ROW EXCLUSIVE` locks on `users` and every present
ownership table prevent registration, login updates, token writes or ownership
writes from crossing the preflight/commit boundary.

The migration:

- adds non-null, non-negative `users.security_version`, default zero;
- creates `email_identities`, backfilling exactly one primary, unverified row
  per collision-free account while retaining the original email;
- creates `authentication_sessions` with opaque IDs, digest/family state,
  security version, assurance, expiry, revocation and reuse timestamps;
- creates `oauth_identities` with unique `(issuer, subject)` identity;
- creates digest-only `verification_challenges` and protected-payload durable
  `verification_delivery_intents`;
- creates protected TOTP `mfa_factors` and digest-only
  `mfa_recovery_codes`; and
- creates minimal redacted `security_events` with nullable user/actor links.

No plaintext password, OAuth token, refresh secret, verification token, TOTP
seed or recovery code has a storage column. No organization/tenant table is
created before Phase 05.

## Frozen normalizer and compatibility

`normalize_identity_email(value)` is exactly Python `value.strip().lower()`.
The existing registration/login validators and A3 preflight/backfill share this
function. There is no provider-specific plus/dot rewriting, Unicode
normalization or domain rewriting. Original `users.email` strings are never
rewritten.

The migration does not remove or change `users.id`, `users.email`,
`users.password_hash`, role, active state, timestamps, legacy refresh/reset
tables or any existing foreign key. Existing emails are never inferred to be
verified, and no role or privilege is added.

## Fail-closed preflight

Upgrade is blocked before DDL for any of these categories:

- missing core identity tables or an unledgered migration-owned identity table;
- known obsolete authentication tables/columns;
- non-positive user IDs, invalid email identifiers, exact duplicates or
  collisions under the frozen normalizer;
- null or structurally incompatible bcrypt hashes;
- roles outside the existing `ADMIN` and `USER` database enum values;
- malformed or cross-table duplicate refresh/reset SHA-256 digests; or
- any non-null orphan across the 18 inventoried ownership edges.

Nullable historical audit/ownership actors remain nullable and are not treated
as orphans. Preflight returns category counts only; it does not return emails,
hashes, digests, paths or row contents. It never invokes
`_remove_obsolete_auth_schema()` and never drops an old object as remediation.

## Bootstrap, interruption and rollback

Legacy `Base.metadata.create_all()` excludes every migration-owned identity
table, including after later ORM models register them. Fresh bootstrap creates
the legacy schema first; only the ordered migration creates identity objects.

PostgreSQL transactional DDL means an interrupted upgrade leaves neither
identity objects nor the ledger version. Re-running the command is idempotent.
Pre-existing unledgered identity objects are blockers, not silently adopted.

Downgrade is permitted only when every migration-owned table is empty and every
`users.security_version` remains zero. Any populated identity/session/security
structure blocks downgrade. Because populated legacy accounts are backfilled,
a populated database is intentionally not eligible for automatic downgrade.

## Regression coverage

`tests/test_identity_schema_migration.py` covers clean/idempotent upgrade,
ledger ordering, fresh bootstrap exclusion, populated-account and token
preservation, four nullable audit actors, case/trim/Python-lower Unicode and
exact collisions, invalid identifiers/hashes/roles/digests, orphan/legacy/
partial-schema blockers, interruption recovery, concurrent runners, the write
barrier and guarded rollback. The existing resume-migration tests are now
migration-order aware. No resume safety rule was weakened.

## Mandatory quality gates

| Gate | Current result |
| --- | --- |
| Phase 03-A2 owner disposable preflight | PASS; historical clearance NOT VERIFIED |
| Python compilation | PASS |
| A3 targeted runtime | PASS; owner evidence: 46 tests, 2 warnings, 76.42s |
| Full backend runtime | PASS; owner evidence: 283 tests, 2 warnings, 111.55s |
| Frozen-normalizer/authentication compatibility smoke | PASS |
| `git diff --check` | PASS; line-ending notices only |
| Migration apply / repeated upgrade | PASS; owner evidence: both applied, then zero applied |
| Post-suite SQL integrity | PASS; hash, email, token and ownership findings zero |
| Standalone migration check | PASS twice, exit 0 |
| Temporary database variables cleared | PASS |
| Frontend gates | NOT APPLICABLE; no frontend change |
| Historical/main database preflight or upgrade | BLOCKED; unauthorized and NOT VERIFIED |
| Phase 03-B / live SMTP, Google and MFA | BLOCKED; separate approvals |

## Exact Windows CMD owner verification

Run each line from native Windows CMD. These commands select only the
already-running `postgres:15.5-alpine` container published on port 55432,
verify its database and user, and read its disposable password into libpq's
process environment without printing it. The password is omitted from the URL,
and all variables are cleared at the end. They never use `.env` or the
application database.

```cmd
cd /d C:\Users\rsrag\PycharmProjects\smart-job-skill-gap-analyzer
set "A3_PG_CONTAINER="
for /f "delims=" %I in ('docker ps --filter "ancestor=postgres:15.5-alpine" --filter "publish=55432" --format "{{.Names}}"') do @if not defined A3_PG_CONTAINER set "A3_PG_CONTAINER=%I"
if not defined A3_PG_CONTAINER (echo Approved disposable PostgreSQL container is not running & exit /b 1)
for /f "delims=" %U in ('docker exec %A3_PG_CONTAINER% printenv POSTGRES_USER') do @set "A3_PG_USER=%U"
for /f "delims=" %D in ('docker exec %A3_PG_CONTAINER% printenv POSTGRES_DB') do @set "A3_PG_DATABASE=%D"
if /i not "%A3_PG_USER%"=="sjsg_test" (echo Disposable PostgreSQL user mismatch & exit /b 1)
if /i not "%A3_PG_DATABASE%"=="sjsg_test_db" (echo Disposable PostgreSQL database mismatch & exit /b 1)
set "PGPASSWORD="
for /f "delims=" %P in ('docker exec %A3_PG_CONTAINER% printenv POSTGRES_PASSWORD') do @set "PGPASSWORD=%P"
if not defined PGPASSWORD (echo Disposable PostgreSQL password is unavailable & exit /b 1)
set "TEST_DATABASE_URL=postgresql+psycopg2://sjsg_test@127.0.0.1:55432/sjsg_test_db"
set "ALLOW_DISPOSABLE_DATABASE_RESET=sjsg_test_db@127.0.0.1:55432"
.venv\Scripts\python.exe -m pytest -q tests/test_identity_schema_migration.py tests/test_resume_storage_migration.py tests/test_auth_registration.py tests/test_password_recovery_security.py
.venv\Scripts\python.exe -m pytest -q
type docs\PHASE_03_A2_IDENTITY_PREFLIGHT.sql | docker exec -i %A3_PG_CONTAINER% psql -X -U sjsg_test -d sjsg_test_db -v ON_ERROR_STOP=1
docker exec -i %A3_PG_CONTAINER% psql -X -U sjsg_test -d sjsg_test_db -v ON_ERROR_STOP=1 -c "SELECT 'incompatible_password_hashes=' || count(*) FROM users WHERE password_hash IS NULL OR password_hash !~ '^\$2[aby]\$(0[4-9]|[12][0-9]|3[01])\$[./A-Za-z0-9]{53}$';" -c "SELECT 1 / ((count(*) = 0)::integer) AS incompatible_password_hash_guard FROM users WHERE password_hash IS NULL OR password_hash !~ '^\$2[aby]\$(0[4-9]|[12][0-9]|3[01])\$[./A-Za-z0-9]{53}$';"
set "DATABASE_URL=%TEST_DATABASE_URL%"
.venv\Scripts\python.exe -m app.db.migrations.runner status
.venv\Scripts\python.exe -m app.db.migrations.runner check
.venv\Scripts\python.exe -m app.db.migrations.runner upgrade
.venv\Scripts\python.exe -m compileall -q app tests
.venv\Scripts\python.exe -m pytest --collect-only -q
git diff --check
set "DATABASE_URL="
set "TEST_DATABASE_URL="
set "ALLOW_DISPOSABLE_DATABASE_RESET="
set "PGPASSWORD="
set "A3_PG_CONTAINER="
set "A3_PG_USER="
set "A3_PG_DATABASE="
```

Expected status lists both migrations as applied, repeated upgrade applies zero
migrations, and the final count is zero. Run the count-only SQL lines
immediately after the full suite, before any other test command.

## Production blockers and stop point

Production A3 remains blocked until separately authorized historical preflight
proves no blocking category, backup/restore evidence exists, a write-control
window is approved and the exact upgrade is rehearsed on an approved copy.
All Phase 02 live S3, permissions, scheduling, vulnerability, licensing and
actual historical resume-migration blockers remain unchanged. Phase 03-B1 is
separately documented; do not begin Phase 03-B2 without owner approval.
