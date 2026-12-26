# Email Verification Challenges, Consumption and B4 Integration

## Historical B2 scope and status

The B2 material below is preserved at its original closure point. Phase 03-B4
is now PASS for offline integration; the current behavior and evidence are
recorded in the final B4 section.

Phase 03-B2 implements the offline verification-challenge lifecycle using the
A3 migration-owned `verification_challenges`, `email_identities` and
`security_events` tables. It does not deliver mail, expose a public issuance or
resend operation, enforce verification during authentication, or alter existing
accounts. B1 is PASS on owner-confirmed gates with the expected 288-test backend
baseline explicitly recorded as owner-reported.

B2 implementation, static verification and disposable runtime pass. The owner
reported 57 focused tests passing with 2 warnings in 88.53s and 298 full-backend
tests passing with 2 warnings in 134.78s. Compilation and `git diff --check`
also pass. Explicit migration status/check/idempotent-upgrade evidence remains
required before B2 can close as PASS.

## Challenge and transaction design

- Internal issuance draws 32 random bytes with `secrets.token_urlsafe(32)` and
  returns the bearer token only to the internal caller intended for B3 delivery.
  Only its SHA-256 digest is stored.
- Challenges are fixed to `verify_email`, one user and one exact email identity.
  The existing composite foreign key enforces identity ownership in PostgreSQL.
- Issuance locks the user and then the email identity. It replaces all active
  challenges for that binding before inserting the new row.
- One identity may receive at most five challenges in a rolling hour. The user
  row lock serializes that count and replacement across processes.
- Consumption performs a digest-only hint lookup, then locks the user, re-reads
  and locks the challenge, and locks the bound identity. Purpose, ownership,
  active account state, expiry, replacement, cancellation and prior use are all
  rechecked after locking.
- A successful transaction marks the challenge used, increments its attempt
  count once, marks only its bound email identity verified, cancels any
  unexpected parallel active challenges and writes a redacted security event.
  Failure rolls the complete unit back.
- Every invalid token state returns the same public 400 response. Tokens and
  email addresses are absent from responses and security events. The internal
  token handoff suppresses its value from object representation.

Existing historical identities remain unverified. Verification changes no role,
password, account ID, ownership relationship or authentication behavior.

## Public surface and B3 boundary

`POST /auth/verify-email` accepts a secret token and performs consumption. It
returns only `Email verified.` on success or the generic invalid/expired message
on any controlled rejection. There is intentionally no request/resend endpoint.
Registration does not create a challenge and no SMTP operation occurs. B3 must
atomically persist a protected delivery intent with challenge issuance before
any public request path may be enabled.

## Security review

| Property | Review result |
| --- | --- |
| Token secrecy | PASS (static): 256-bit opaque bearer; SHA-256 digest only in PostgreSQL; `SecretStr` request field; no token/email response, log or audit field; internal result representation redacts the token. |
| Expiration | PASS (static): fixed 30-minute TTL; expiry is rechecked after row locking and the boundary is fail-closed. |
| Replay prevention | PASS (static): `used_at`, replacement and cancellation are rechecked under lock; one successful transaction marks the challenge used. |
| Concurrency | PASS (design/static): the owning user row is the per-account serialization point across processes; the collected concurrent-consumption regression requires one winner. Runtime remains BLOCKED. |
| Lock ordering | PASS (static): issuance uses user, identity, challenges; consumption uses user, challenge, identity. Every B2 path takes the user lock first, so same-account operations cannot invert later locks. |
| Replacement and limits | PASS (static): issuance replaces every outstanding challenge for the exact binding and counts all challenges created for that binding in the preceding hour; maximum five. |
| Identity binding | PASS (static): service queries bind user and identity, and PostgreSQL enforces the composite `(email_identity_id, user_id)` foreign key. Verification changes no role or other account. |
| Transactional rollback | PASS (static/collection): service methods flush but never commit; the endpoint owns commit/rollback; the collected audit-failure regression verifies challenge, identity and event rollback. Runtime remains BLOCKED. |
| Public issuance before B3 | PASS (static): OpenAPI contains only `POST /auth/verify-email`; request/resend paths are absent, registration does not issue and no delivery call exists. |

No security defect was found in the reviewed B2 scope. Static review does not
replace the required disposable PostgreSQL concurrency and rollback runtime.

## Regression coverage and gates

`tests/test_email_verification_challenges.py` contains ten synthetic PostgreSQL
cases covering digest-only storage, exact binding, success, expiry, replay,
concurrent consumption, replacement, issuance bounds, absent public issuance,
cross-account isolation, role preservation, cancellation, purpose mismatch,
malformed input, rollback and response/audit redaction. The public-surface check
uses the generated OpenAPI paths so nested router wrappers cannot hide an
accidentally exposed issuance route.

| Gate | Result |
| --- | --- |
| Phase 03-B1 closure | PASS; all prescribed gates owner-confirmed |
| Expected B1 backend baseline | 288 tests; owner-reported, not independently captured |
| B2 Python compilation | PASS |
| B2 focused runtime | PASS; owner evidence: 57 passed, 2 warnings in 88.53s |
| B2 full runtime | PASS; owner evidence: 298 passed, 2 warnings in 134.78s |
| B2 security review | PASS for static/design scope; no defect found |
| OpenAPI public surface | PASS; consumption present, request/resend absent |
| B2 compilation and diff check | PASS in current session |
| B2 migration status/check/repeat upgrade | BLOCKED; explicit output not supplied and container inspection was denied |
| Main database/provider access | NOT ACCESSED |
| Public challenge issuance/delivery | DISABLED; B3 not implemented |
| Verification enforcement | NOT STARTED; B4 scope |

## Exact native Windows CMD verification

Run from native Windows CMD. These commands discover the approved disposable
container password without printing it, verify the fixed database identity and
clear every temporary variable afterward.

```cmd
cd /d C:\Users\rsrag\PycharmProjects\smart-job-skill-gap-analyzer
set "B2_PG_CONTAINER="
set "B2_PG_USER="
set "B2_PG_DATABASE="
for /f "delims=" %I in ('docker ps --filter "ancestor=postgres:15.5-alpine" --filter "publish=55432" --format "{{.Names}}"') do @if not defined B2_PG_CONTAINER set "B2_PG_CONTAINER=%I"
if not defined B2_PG_CONTAINER (echo Approved disposable PostgreSQL container is not running & exit /b 1)
for /f "delims=" %U in ('docker exec %B2_PG_CONTAINER% printenv POSTGRES_USER') do @set "B2_PG_USER=%U"
for /f "delims=" %D in ('docker exec %B2_PG_CONTAINER% printenv POSTGRES_DB') do @set "B2_PG_DATABASE=%D"
if /i not "%B2_PG_USER%"=="sjsg_test" (echo Disposable PostgreSQL user mismatch & exit /b 1)
if /i not "%B2_PG_DATABASE%"=="sjsg_test_db" (echo Disposable PostgreSQL database mismatch & exit /b 1)
set "PGPASSWORD="
for /f "delims=" %P in ('docker exec %B2_PG_CONTAINER% printenv POSTGRES_PASSWORD') do @set "PGPASSWORD=%P"
if not defined PGPASSWORD (echo Disposable PostgreSQL password is unavailable & exit /b 1)
set "TEST_DATABASE_URL=postgresql+psycopg2://sjsg_test@127.0.0.1:55432/sjsg_test_db"
set "ALLOW_DISPOSABLE_DATABASE_RESET=sjsg_test_db@127.0.0.1:55432"
.venv\Scripts\python.exe -m pytest -q tests/test_email_verification_challenges.py
if errorlevel 1 (set "TEST_DATABASE_URL=" & set "ALLOW_DISPOSABLE_DATABASE_RESET=" & set "PGPASSWORD=" & set "B2_PG_CONTAINER=" & set "B2_PG_USER=" & set "B2_PG_DATABASE=" & exit /b 1)
.venv\Scripts\python.exe -m pytest -q tests/test_email_verification_challenges.py tests/test_registration_identity_integrity.py tests/test_auth_registration.py tests/test_identity_schema_migration.py tests/test_password_recovery_security.py
if errorlevel 1 (set "TEST_DATABASE_URL=" & set "ALLOW_DISPOSABLE_DATABASE_RESET=" & set "PGPASSWORD=" & set "B2_PG_CONTAINER=" & set "B2_PG_USER=" & set "B2_PG_DATABASE=" & exit /b 1)
.venv\Scripts\python.exe -m pytest -q
if errorlevel 1 (set "TEST_DATABASE_URL=" & set "ALLOW_DISPOSABLE_DATABASE_RESET=" & set "PGPASSWORD=" & set "B2_PG_CONTAINER=" & set "B2_PG_USER=" & set "B2_PG_DATABASE=" & exit /b 1)
.venv\Scripts\python.exe -m compileall -q app tests
if errorlevel 1 (set "TEST_DATABASE_URL=" & set "ALLOW_DISPOSABLE_DATABASE_RESET=" & set "PGPASSWORD=" & set "B2_PG_CONTAINER=" & set "B2_PG_USER=" & set "B2_PG_DATABASE=" & exit /b 1)
git diff --check
if errorlevel 1 (set "TEST_DATABASE_URL=" & set "ALLOW_DISPOSABLE_DATABASE_RESET=" & set "PGPASSWORD=" & set "B2_PG_CONTAINER=" & set "B2_PG_USER=" & set "B2_PG_DATABASE=" & exit /b 1)
set "TEST_DATABASE_URL="
set "ALLOW_DISPOSABLE_DATABASE_RESET="
set "PGPASSWORD="
set "B2_PG_CONTAINER="
set "B2_PG_USER="
set "B2_PG_DATABASE="
```

## Phase 03-B4 offline integration closure

B3.4 is CLOSED/PASS by owner confirmation. Its Codex evidence is preserved
separately as 76 targeted tests with one warning and 347 full-backend tests
with two warnings.

B4 adds generic registration, public request, authenticated resend and
owner-scoped status contracts around the existing challenge/delivery service:

- eligible and duplicate registration submissions return the same generic
  `202` and no token; registration no longer creates a session;
- request/resend return a generic `202`, schedule work after the response and
  reveal no existence, identity, token, provider or configuration detail;
- authenticated resend derives the identity from the current principal;
- public issuance retains user-row serialization, challenge replacement, the
  five-per-hour persisted limit and adds a 60-second resend cooldown;
- historical/unverified accounts retain password login, recovery and current
  product access; no account is auto-verified or silently locked out;
- the React consume page removes the query token from history before use and
  never writes it to browser storage; and
- a reusable verified-email dependency fails closed when enforcement/delivery
  configuration is not ready, but it is not attached to product routes because
  no exact feature-gate matrix has been approved.

Both activation flags default false. Production configuration rejects either
flag, and offline readiness additionally requires a valid independent delivery
keyring. Missing, malformed, unknown, revoked or JWT-reused keys fail closed.
No SMTP/provider client, scheduler, migration, dependency, session redesign or
TOTP behavior is part of B4.

Actual Codex evidence: 135 focused tests passed with two warnings in 101.25s;
361 full-backend tests passed with two warnings in 141.56s. Dependency,
migration status/check/repeat-upgrade, Python/TypeScript compilation, frontend
lint/build and `git diff --check` gates passed. Tests used only disposable
PostgreSQL, synthetic keys and injected fake providers.

Production rollout remains blocked by live-provider approval/evidence,
production key custody, an approved product feature-gate matrix, trusted-client
network/rate-control policy and the separately scoped session/browser closure.
The exact native Windows CMD verification procedure is in
`IDENTITY_EMAIL_DELIVERY.md` under the B4 owner verification heading.

## Blockers and stop point

B2 cannot close until explicit disposable migration status/check/repeated-upgrade
evidence confirms both migrations applied, check exit 0 and zero newly applied
migrations. Passing pytest is not substituted for this missing evidence.
Production identity remains blocked by the unverified
historical-account assessment, controlled production migration, verification
rollout, B3 durable delivery, B4 enforcement and every later Phase 03 security
gate. No SMTP/provider or production enablement is implied. Do not begin B3
without separate owner approval.

### Remaining B2 migration closure commands

Run these in native Windows CMD against only the approved disposable container.
They do not reset data. Expected results are both migrations `applied`, migration
check exit 0, and `Applied 0 migration(s).`

```cmd
cd /d C:\Users\rsrag\PycharmProjects\smart-job-skill-gap-analyzer
set "B2_PG_CONTAINER="
set "B2_PG_USER="
set "B2_PG_DATABASE="
for /f "delims=" %I in ('docker ps --filter "ancestor=postgres:15.5-alpine" --filter "publish=55432" --format "{{.Names}}"') do @if not defined B2_PG_CONTAINER set "B2_PG_CONTAINER=%I"
if not defined B2_PG_CONTAINER (echo Approved disposable PostgreSQL container is not running & exit /b 1)
for /f "delims=" %U in ('docker exec %B2_PG_CONTAINER% printenv POSTGRES_USER') do @set "B2_PG_USER=%U"
for /f "delims=" %D in ('docker exec %B2_PG_CONTAINER% printenv POSTGRES_DB') do @set "B2_PG_DATABASE=%D"
if /i not "%B2_PG_USER%"=="sjsg_test" (echo Disposable PostgreSQL user mismatch & exit /b 1)
if /i not "%B2_PG_DATABASE%"=="sjsg_test_db" (echo Disposable PostgreSQL database mismatch & exit /b 1)
set "PGPASSWORD="
for /f "delims=" %P in ('docker exec %B2_PG_CONTAINER% printenv POSTGRES_PASSWORD') do @set "PGPASSWORD=%P"
if not defined PGPASSWORD (echo Disposable PostgreSQL password is unavailable & exit /b 1)
set "DATABASE_URL=postgresql+psycopg2://sjsg_test@127.0.0.1:55432/sjsg_test_db"
.venv\Scripts\python.exe -m app.db.migrations.runner status
if errorlevel 1 (set "DATABASE_URL=" & set "PGPASSWORD=" & set "B2_PG_CONTAINER=" & set "B2_PG_USER=" & set "B2_PG_DATABASE=" & exit /b 1)
.venv\Scripts\python.exe -m app.db.migrations.runner check
if errorlevel 1 (set "DATABASE_URL=" & set "PGPASSWORD=" & set "B2_PG_CONTAINER=" & set "B2_PG_USER=" & set "B2_PG_DATABASE=" & exit /b 1)
.venv\Scripts\python.exe -m app.db.migrations.runner upgrade
if errorlevel 1 (set "DATABASE_URL=" & set "PGPASSWORD=" & set "B2_PG_CONTAINER=" & set "B2_PG_USER=" & set "B2_PG_DATABASE=" & exit /b 1)
set "DATABASE_URL="
set "PGPASSWORD="
set "B2_PG_CONTAINER="
set "B2_PG_USER="
set "B2_PG_DATABASE="
```
