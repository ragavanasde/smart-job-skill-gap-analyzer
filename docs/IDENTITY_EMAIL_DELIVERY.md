# Phase 03-B3 — Durable Verification Email Delivery

## Scope and status

Phase 03-B3 is subdivided into:

1. **B3.1 — Architecture and cryptography dependency review.** PASS.
2. **B3.2 — Versioned schema migration and fencing.** PASS for offline
   implementation and disposable PostgreSQL verification.
3. **B3.3 — Encrypted payloads and atomic delivery intents.** CLOSED/PASS by
   owner confirmation of all verification gates.
4. **B3.4 — Delivery worker, retries, recovery and offline closure.**
   CLOSED/PASS by owner confirmation. Codex evidence remains separately
   preserved as 76 targeted and 347 full-backend tests.
5. **B4 — Verification enforcement and integration closure.** CLOSED/PASS for
   the approved offline scope by owner confirmation; Codex evidence remains
   separately recorded as 135 targeted and 361 full-backend tests. Production
   activation remains blocked.

B3.1 was documentation/design only. B3.2 added the immutable delivery schema
migration and fencing. The owner has confirmed all R1 gates, so R1 is
CLOSED/PASS; this owner confirmation is distinct from Codex's recorded 42-test
targeted and 309-test full-backend runtime evidence. B3.3 installs the reviewed
AEAD set and adds only encrypted payload/atomic-intent behavior. Its preserved
Codex evidence is 62 targeted tests with one warning and 333 full-backend tests
with two warnings; owner closure is recorded separately. B3.4 adds an injected
provider boundary and explicitly invoked bounded worker/reconciliation
functions. It creates no production key or live provider integration and
leaves public issuance and production delivery disabled.

The owner approved the exact reviewed dependencies, offline development key
management and B3.4 fake-provider worker scope. Production keys, automatic
scheduling, secret-store selection and live provider activation remain
unauthorized.

## Pre-B3.2 schema review

The immutable A3 migration owns `verification_delivery_intents` and originally
provided:

- a challenge foreign key with `ON DELETE CASCADE`, unique challenge and unique
  100-character deduplication key;
- status, non-negative attempt count, lease expiry, next-attempt timestamp,
  protected `BYTEA` payload, positive payload-key version, sanitized failure
  class, sent timestamp and audit timestamps;
- a `(status, next_attempt_at)` index; and
- a payload/key null-pair constraint.

Its historical DDL permits `PENDING`, `SENDING`, `SENT`, `RETRY`, `FAILED` and
`CANCELLED` and has no lease owner or fencing generation. The approved B3
contract requires `LEASED`, `RETRY_WAIT` and `FAILED_REVIEW` and stale-worker
fencing. The original A3 migration remains unchanged; B3.2 adds a new ordered
migration rather than editing historical DDL.

The table remains intentionally unused by B2. B3.2 adds an ORM mapping matching
the migration-owned schema, but there is still no payload writer or worker and
registration does not issue a public challenge. Those boundaries are not
evidence that another target database contains no delivery rows.

## Complete state machine

```text
                         definitive provider acceptance
PENDING ──claim──> LEASED ─────────────────────────────> SENT
                      │
                      ├─ definitive retryable failure ─> RETRY_WAIT ──claim──┐
                      ├─ ambiguous outcome ─────────────> RETRY_WAIT ──claim──┤
                      ├─ expired lease ─────────────────> RETRY_WAIT ──claim──┘
                      └─ permanent/max-attempt failure ─> FAILED_REVIEW

PENDING / LEASED / RETRY_WAIT ── invalid, expired, used or superseded
                               challenge ───────────────────────> CANCELLED
```

Allowed transitions and invariants are:

| State/transition | Required behavior |
| --- | --- |
| Create `PENDING` | Challenge and intent commit atomically; attempt count is zero; encrypted payload/key version and due `next_attempt_at` are present; no lease exists. |
| Claim to `LEASED` | One due eligible row is locked with `FOR UPDATE SKIP LOCKED`; attempt count and fencing generation each increment; bounded lease expiry and opaque lease owner are recorded; transaction commits before provider I/O. |
| `LEASED` to `SENT` | Only the matching unexpired owner/generation may record a definitive provider acceptance. `sent_at` is set and payload/key/lease fields are erased. `SENT` means provider acceptance, not inbox delivery. |
| `LEASED` to `RETRY_WAIT` | Matching owner/generation records a controlled retryable or ambiguous class, clears lease fields and schedules bounded backoff before challenge expiry. The same challenge and link are retained. |
| Expired `LEASED` recovery | A recovery transaction consumes the crashed attempt. It moves to `RETRY_WAIT` if budget remains; otherwise to `FAILED_REVIEW`. It never restores the prior fencing generation. |
| Any retry path to `FAILED_REVIEW` | Maximum attempts, invalid ciphertext, unavailable decryption key or permanent delivery failure ends automatic work. Payload/key/lease fields are erased and the challenge is cancelled atomically. |
| Any nonterminal state to `CANCELLED` | Replacement, identity change, verification, challenge use/expiry/cancellation, inactive account or key-compromise response cancels the intent. Payload/key/lease fields are erased. |
| Terminal states | `SENT`, `FAILED_REVIEW` and `CANCELLED` never transition back. A later resend creates one new challenge and one new intent. |

An ambiguous provider result is not marked `SENT`. Retrying may send the same
one-time link more than once, so the system offers at-least-once attempts with
bounded duplicates, not exactly-once delivery. It must never create another
valid challenge merely to retry the same delivery.

## B3.2 migration implementation

### Transactional preflight

B3.2 must take the migration advisory lock and run all preflight checks before
DDL or data changes in the same PostgreSQL transaction. It must block on:

- an unknown status, negative attempt count, invalid payload/key pairing or
  otherwise inconsistent row;
- any legacy `SENDING` row, because a safe lease owner and fencing generation
  cannot be invented;
- any existing protected payload, because no approved B3 envelope writer exists
  before this migration; or
- a conflicting column, constraint or index shape.

Expected production preflight is zero delivery rows, but zero must be measured
on the approved target and never inferred from source code or pytest.

### Backward-compatible upgrade

The immutable `20261201_01_verification_delivery_fencing` migration:

1. adds nullable `lease_owner VARCHAR(100)` and non-null
   `lease_generation BIGINT DEFAULT 0` with a non-negative check;
2. replaces the legacy status check, mapping `FAILED` to `FAILED_REVIEW` and
   defining `RETRY` to `RETRY_WAIT`; because the preflight rejects protected
   payloads and unsafe nonterminal rows, no legacy `RETRY` row is guessed safe
   in B3.2; `SENT` and `CANCELLED` retain their names;
3. rejects rather than maps `SENDING`;
4. enforces that `LEASED` has a non-empty owner, positive generation and lease
   expiry, while every other state has null owner/expiry;
5. requires payload/key and `next_attempt_at` for nonterminal `PENDING` and
   `RETRY_WAIT`, require payload/key for `LEASED`, and require erased payload/key
   for every terminal state;
6. requires `sent_at` only for `SENT` and preserves the unique challenge and
   deduplication constraints; and
7. adds claim/recovery indexes covering `(status, next_attempt_at, id)` and
   leased expiry without removing the established ownership foreign key.

The migration runner remains idempotent: an applied ledger entry performs
no DDL, while a partial or mismatched structure fails closed. A synthetic
forced error after the first structural change must prove PostgreSQL rolls back
the complete migration and ledger write.

### Guarded downgrade

Downgrade would discard fencing history and state semantics. It is permitted
only when `verification_delivery_intents` is empty. Otherwise it raises the
migration safety error without changing data or DDL. An allowed downgrade
removes only the B3.2 indexes/constraints/columns, restores the exact A3 status
constraint and leaves the A3-owned table intact.

## Worker ownership, fencing and lock order

- `lease_owner` is an opaque, bounded worker-instance identifier. It contains
  no hostname, account, address, credential or provider detail.
- `lease_generation` is a monotonic per-row fencing token. Every claim,
  including recovery and a claim by the same worker name, atomically increments
  it and returns the new value.
- Completion, retry and failure updates match `id`, `status = 'LEASED'`, owner,
  generation and an unexpired `lease_expires_at`. Zero updated rows means the
  worker is stale and must discard its result without another state change.
- A worker never holds a database transaction open during provider I/O. The
  provider timeout is strictly shorter than the lease. B3.4 initially has no
  lease heartbeat; work that cannot fit the bounded lease is rejected.
- Claim uses `FOR UPDATE OF verification_delivery_intents SKIP LOCKED`. It
  checks the joined challenge/user/identity eligibility but locks only the
  intent and commits quickly.
- Issuance and cancellation lock in the established order: user, email
  identity/challenge, then intent. A delivery worker never locks a challenge or
  user after locking an intent. Cancellation may update a just-leased intent;
  any in-flight provider call can finish, but its fenced completion is rejected
  and the cancelled challenge makes a delivered link unusable.

This design prevents two workers from claiming the same row, prevents an old
worker from overwriting a later lease, and avoids challenge/intent lock-order
cycles.

## AEAD dependency decision record

### Preferred candidate

Use PyCA `cryptography` and its `AESGCM` primitive with 256-bit keys. Do not
implement AES, GCM, tags, padding or a custom construction. Never reuse JWT,
SMTP, password-reset or CSRF secrets as payload-encryption keys.

Proposed pins for a later separately approved installation are:

| Package | Proposed version | Relationship | License | Compatibility/evidence |
| --- | --- | --- | --- | --- |
| `cryptography` | `50.0.2` | Direct | Apache-2.0 OR BSD-3-Clause | PyPI declares Python 3.12, Windows and Linux; CPython ABI3 wheels exist. Official 50.0.2 docs support Python 3.9+ and list tested Windows Server and Linux targets. |
| `cffi` | `2.1.1` | Transitive on CPython (`cryptography` metadata requires `cffi>=2.0.0`) | MIT-0 | PyPI declares Python 3.12 and has CPython 3.12 Windows/Linux wheels. |
| `pycparser` | `3.12` | Transitive through CFFI on CPython | BSD-3-Clause | Pure-Python universal wheel; PyPI declares Python 3.12 and no external runtime dependencies. |

The exact resolver result is **not verified** because installation and lockfile
changes are prohibited in B3.1. At B3.3 approval, resolve in an isolated Python
3.12 environment, inspect installed `METADATA`, pin the complete result, retain
license/notice material and run `pip check` plus the approved vulnerability
scanner before accepting these versions.

### Wheels, deployment and estimated transfer

- Windows x86-64 CPython 3.12 can use the 3.9 MB
  `cryptography-50.0.2-cp39-abi3-win_amd64` wheel, the 185.9 kB CFFI 2.1.1
  CPython 3.12 wheel and the 62.6 kB universal pycparser wheel: approximately
  **4.15 MB** total compressed transfer, excluding index metadata and pip cache.
- Linux x86-64 can use the 4.7 MB manylinux glibc 2.17+ cryptography wheel,
  the 221.8 kB CFFI wheel and the 62.6 kB pycparser wheel: approximately
  **4.98 MB**. The glibc 2.34+ cryptography wheel is 4.8 MB; musl artifacts are
  also published. Actual platform selection must be recorded during install.
- Official binary wheels statically include their cryptographic library. A
  source build is not approved by this design; it would introduce Rust (minimum
  1.83 in the reviewed installation guide), C toolchain, OpenSSL/libffi header
  and platform-library responsibilities. Production must use a compatible,
  hash-verified binary wheel or return for approval.
- Installed disk size, container-layer growth, Windows ARM64 behavior and the
  exact deployment base image are **not verified**. Download size is not an
  installed-size claim.

### Security review

The PyCA advisory list and release changelog were reviewed on 2026-12-01.
`50.0.2` is above the reviewed fixes for the non-contiguous-buffer issue
(`46.0.7`), bundled-OpenSSL advisory (`48.0.1`), duplicate certificate-chain
path building (`49.0.0`) and PKCS#7 oracle (`50.0.0`). Version 50.0.2 wheels
were rebuilt with OpenSSL 4.0.3. These reviewed advisories do not establish an
AES-GCM-specific defect in the proposed use.

This is a point-in-time manual review, **not** a complete vulnerability scan.
No package was downloaded, installed, imported or scanned; CFFI/pycparser and
platform OpenSSL advisory databases were not exhaustively audited. A current
machine-readable direct/transitive scan, artifact hash verification and
deployment-image scan remain mandatory immediately before installation and at
release. Any newer release or advisory reopens this decision.

### Alternatives

The standard library provides no AEAD primitive. Custom cryptography is
prohibited. Provider-specific SDK encryption would couple core delivery to a
paid/external service and would not satisfy offline operation. PyCA
`cryptography` is therefore the preferred established, provider-independent
candidate; approval of this design is not approval to install it.

## Ciphertext envelope and context binding

B3.3 must use an explicitly versioned, bounded envelope stored in the existing
`BYTEA` column. Version 1 is canonical UTF-8 JSON with fixed keys and no
whitespace:

```json
{"v":1,"alg":"A256GCM","kid":1,"nonce":"<base64url>","ciphertext":"<base64url>"}
```

- `kid` must equal the positive database `payload_key_version`.
- The nonce is exactly 12 bytes from `secrets.token_bytes(12)` for every
  encryption. A nonce is never accepted from a caller and is never reused with
  a key. Tests use an injected deterministic source only inside test fixtures.
- `AESGCM.encrypt()` supplies and appends the 16-byte authentication tag. No
  separate or truncated tag is permitted.
- Plaintext is a bounded versioned object containing only the opaque
  verification token and its challenge identifier. Recipient email, display
  name, rendered email, URL and provider data are derived after decryption and
  are not duplicated in the payload.
- Authenticated associated data is a canonical ASCII domain string binding
  envelope version, algorithm, key version, intent ID, challenge ID, account
  ID, email-identity ID and purpose `verify_email`. All values come from
  trusted persisted rows. Any mismatch fails authentication.
- Parsing rejects duplicate/unknown/missing keys, unsupported version or
  algorithm, noncanonical base64url, wrong nonce/tag bounds, oversized envelope,
  key-version mismatch and trailing data before decryption.
- Envelope and plaintext types must have redacted representations. Exceptions,
  metrics and logs emit only intent/challenge IDs and controlled reason codes.

Because the R1 lifecycle constraint rejects a null payload on `PENDING`, B3.3
allocates the PostgreSQL intent sequence value inside the transaction, includes
that ID in AAD, then inserts one already-valid encrypted row. Sequence gaps on
rollback are harmless and contain no secret. A savepoint rolls back challenge,
intent and replacement/cancellation changes together even when a caller catches
an encryption or persistence exception.

## Environment-injected key management

B3.3 will define two secret settings, without values in repository examples:

- `EMAIL_VERIFICATION_PAYLOAD_ACTIVE_KEY_VERSION`: one positive integer; and
- `EMAIL_VERIFICATION_PAYLOAD_KEYS`: a bounded JSON object mapping decimal
  versions to canonical base64url-encoded 32-byte random keys.

The keyring setting is treated as a secret value from first read, parsed with
duplicate-key rejection and never included in configuration dumps, validation
errors or object representations. Key material exists only in process memory.
Keys are injected by the deployment environment/approved secret facility, not
stored in PostgreSQL, source, images, `.env.example`, logs or command history.
Production keys are not generated during B3 work.

### Selection, retention and rotation

1. Startup validates every key and the unique active version before enabling
   internal issuance or workers. The active key is encryption-only selection;
   any retained version may decrypt its matching envelope.
2. Add a new decryption key to every worker, deploy readers, then switch the
   active version. Never overwrite key bytes under an existing version.
3. Because payload lifetime is short, allow old nonterminal intents to drain or
   cancel them; removal is blocked while any nonterminal row references that
   version. Online mass re-encryption is not required for B3.
4. After zero references are transactionally confirmed and the approved
   recovery window ends, remove the old environment key in a controlled
   deployment. Database backups contain ciphertext but not keys.

### Revocation and emergency recovery

- Suspected compromise immediately disables issuance and workers. A controlled
  transaction cancels every nonterminal intent using that key version, erases
  payloads and cancels its challenge before the key is removed. Users receive a
  new challenge only after recovery through the normal bounded issuance path.
- Emergency restoration may re-inject the exact retained key only from the
  owner-approved secret backup/custody process. It is never recovered from the
  database, JWT secret, provider credential or application logs.
- If the key is unavailable or trust cannot be restored, affected work becomes
  `FAILED_REVIEW`/cancelled and payload is erased. The system does not guess,
  substitute a different key or expose ciphertext for manual decryption.

Owner approval is still required for the actual secret-store/custodian,
backup-access controls, rotation rehearsal, compromise authority and emergency
runbook before production delivery can be enabled.

## Fail-closed and retention behavior

- Missing/invalid active key: startup/configuration health fails for delivery;
  challenge-plus-intent issuance performs no write. Existing unrelated
  registration, authentication and core functions remain available while
  public issuance is disabled.
- Missing decryption key, malformed envelope, AAD/tag failure or unsupported
  version: no provider call. Under the matching fenced lease, transition to
  `FAILED_REVIEW`, cancel the challenge and erase payload using a controlled
  reason code.
- Compromised key: stop, cancel and erase as described above; never continue
  sending merely because ciphertext still decrypts.
- Payload retention: ciphertext exists only while `PENDING`, `LEASED` or
  `RETRY_WAIT`. It is erased on every terminal transition. Challenge digest and
  minimal non-secret audit state follow the approved identity retention policy.
- Default B3.4 policy proposal: maximum five claims, 60-second lease, 30-second
  base exponential backoff capped at five minutes with injected full jitter,
  and a provider timeout below the lease. Backoff never schedules at/after
  challenge expiry; it cancels instead. These constants must be configuration
  bounded and tested before B3.4 acceptance.
- Provider responses are classified into a small allowlist such as accepted,
  retryable, ambiguous and permanent. Raw exception text, SMTP response,
  credentials, recipient, subject/body and verification URL never persist or
  enter logs.

## Offline operations runbook for B3.2–B3.4

This runbook is a design input, not an instruction to operate a worker during
B3.1.

1. **Preflight:** prove the target is disposable PostgreSQL, confirm the B2
   migration evidence is closed, inspect delivery-row counts and run the B3.2
   migration check before upgrade. Never infer an empty table.
2. **Migration:** apply only the ordered migration runner, verify the ledger and
   exact constraints/indexes, run the check again and confirm a repeat upgrade
   applies zero. On a preflight or structural error, stop; do not hand-edit DDL.
3. **Key readiness:** load only synthetic environment keys for offline tests.
   Validate the active version and all retained keys without printing values.
   A missing key disables issuance/worker startup rather than degrading to
   plaintext or a JWT secret.
4. **Worker drain:** enable only the internal fake-provider drain command with a
   bounded batch and timeout. Observe aggregate counts by controlled state and
   reason code, never recipient, token, URL, message or provider text.
5. **Interrupted worker:** wait for the documented lease expiry, run recovery,
   and confirm generation increments before a new claim. Never clear a lease or
   decrement an attempt manually.
6. **Backlog/failed review:** stop claiming when controlled failure counts or
   oldest-due age exceed approved thresholds. Investigate configuration using
   IDs and reason classes. Recovery creates no replacement challenge except via
   the normal bounded issuer.
7. **Key compromise:** disable issuer and worker, transactionally cancel and
   erase affected nonterminal payloads/challenges, rotate through the approved
   secret custodian, and preserve only redacted incident evidence.
8. **Shutdown:** stop new claims, allow only work within the lease/provider
   timeout to finish, then exit. Later workers recover expired leases through
   fencing; no exactly-once claim is made.

Production scheduling, monitoring thresholds, secret-custody contacts,
provider configuration, sandbox rehearsal and live activation remain blocked
until separately approved.

## Acceptance criteria for B3.2–B3.4

### B3.2 — migration and fencing

- Clean upgrade, ledger entry, repeat-upgrade no-op and empty-table guarded
  downgrade pass on disposable PostgreSQL.
- Safe legacy states map exactly; unknown, inconsistent, protected-payload and
  `SENDING` rows block before mutation.
- Forced migration failure rolls back DDL, data mapping and ledger atomically.
- Concurrent migration runners serialize; constraints and claim/recovery
  indexes have the documented shape.
- Non-empty downgrade refuses without changing any row or structure.

### B3.3 — encrypted atomic intents

- One transaction creates/replaces the challenge and exactly one deduplicated
  intent; injected failures at every boundary leave neither partial object nor
  accidental cancellation.
- Database searches, ORM representations, exceptions and captured logs contain
  no plaintext token, URL, recipient or rendered email.
- AES-256-GCM round trip works with synthetic keys; nonce/ciphertext/AAD/key ID,
  intent/challenge/identity/purpose tampering all fail closed before delivery.
- Missing/invalid/duplicate key configuration, missing decryption key and key
  rotation/retention rules pass with fake environment values only.
- Concurrent issuance preserves the B2 replacement and five-per-hour limits,
  one challenge/intent winner, identity binding and rollback behavior.

### B3.4 — provider-independent worker and recovery

- Provider interface tests use fakes only. No socket, SMTP or external provider
  is used.
- Concurrent workers claim distinct intents; exactly one owns a row. Stale
  owner/generation and expired lease completions update zero rows.
- Retryable failures use bounded exponential backoff/jitter; crashes consume an
  attempt; lease recovery and maximum-attempt `FAILED_REVIEW` are deterministic
  with injected clocks/randomness.
- Ambiguous outcomes are never labelled exactly-once or inbox-delivered; retry
  uses the same challenge/link and may duplicate only that message.
- Expired, used, superseded, identity-changed and key-compromised challenges
  cancel safely, including races with an in-flight lease.
- Terminal transitions erase payloads. Rollback and provider-exception paths
  cannot expose tokens, credentials, email contents, addresses or raw provider
  errors.
- Existing registration, verification consumption and authentication behavior
  plus the full backend suite pass. Public issuance and production delivery
  remain disabled through offline closure.

## B3.3 implementation and acceptance result

`app/core/email_verification_payload.py` implements the fixed version-1
`A256GCM` envelope with 32-byte keys, 12-byte CSPRNG nonces, the full 16-byte
tag, canonical JSON/base64url parsing and authenticated binding to delivery,
challenge, account, email identity and purpose. Unsupported, noncanonical,
tampered or context-mismatched input fails closed without exposing payloads.

The keyring is immutable and redacted. It accepts at most 16 positive 32-bit
key versions from a bounded JSON secret, selects one active encryption version,
retains older decryption versions and rejects missing, malformed, duplicate,
unknown or revoked versions. The internal issuer also rejects direct reuse of
the configured JWT secret as an encryption key. The repository contains no key
value. Approved environments inject only these settings:

```text
EMAIL_VERIFICATION_PAYLOAD_ACTIVE_KEY_VERSION=<positive-key-version>
EMAIL_VERIFICATION_PAYLOAD_KEYS=<secret JSON mapping versions to base64url 32-byte keys>
```

`issue_email_verification_challenge()` still has no public route. Under the
owning user lock it preserves the B2 five-per-hour limit and ownership checks,
cancels/erases superseded nonterminal intents, inserts the digest-only
challenge, encrypts the opaque token and inserts exactly one R1-valid `PENDING`
intent. A nested transaction rolls back every service mutation on encryption
or persistence failure. Challenge consumption also cancels and erases any
still-nonterminal associated intent. Terminal states are not rewritten.

| Criterion | Result |
| --- | --- |
| Exact approved dependency resolution/install and `pip check` | PASS — `cryptography==50.0.2`, `cffi==2.1.1`, `pycparser==3.12`; binary wheels; no broken requirements. |
| AES-256-GCM envelope, nonce, strict parsing and context binding | PASS — synthetic round-trip, uniqueness, tamper and context tests. |
| Missing/invalid/revoked keys and retained-key rotation | PASS. |
| JWT-key separation and secret-safe representations/errors/log capture | PASS. |
| Atomic challenge/intent create, failure rollback and R1 constraints | PASS on disposable PostgreSQL. |
| Concurrent issuance, replacement cancellation and terminal erasure | PASS. |
| Targeted runtime | PASS — 62 tests, 1 warning, 44.37s. |
| Full backend runtime | PASS — 333 tests, 2 warnings, 132.21s. |
| Migration status/check/idempotent upgrade | PASS — disposable identity confirmed, all three applied, check exit 0, repeat upgrade applied zero. |
| Compilation, diff and environment cleanup | PASS — line-ending notices only; no temporary database/key variables remained. |
| Public issuance, worker, provider or production key | NOT APPLICABLE — prohibited and absent. |
| Machine-readable vulnerability scan | BLOCKED — no approved scanner is installed; manual primary-project advisory review only. |

## B3.2 acceptance result

| Criterion | Result |
| --- | --- |
| Immutable ordered migration and ledger | PASS — third migration applied after the unchanged A3 migration. |
| Transactional preflight and unsafe-state rejection | PASS — unknown, `SENDING`, protected-payload and unsafe nonterminal cases are covered. |
| Six states, lease owner and generation integrity | PASS — database constraints and exact ORM mapping are covered. |
| Safe terminal mapping and ownership preservation | PASS — `FAILED` maps to `FAILED_REVIEW`; `SENT`/`CANCELLED`, challenge and account ownership remain intact. |
| Atomic rollback, concurrent runners and repeat upgrade | PASS. |
| Empty-table downgrade and non-empty protection | PASS. |
| Targeted runtime | PASS — 42 tests, 1 warning, 45.71s. |
| Full backend runtime | PASS — 309 tests, 2 warnings, 131.01s. |
| Migration status/check/idempotent upgrade | PASS — all three applied; check exit 0; zero applied; exit 0. |
| Dependencies, encryption, worker and providers | NOT APPLICABLE — prohibited and not implemented. |

## B3.1 acceptance result

| Criterion | Result |
| --- | --- |
| Existing schema and constraints reviewed | PASS — static source inspection; target contents not inferred. |
| Complete state machine, fencing, migration and downgrade designed | PASS — subsequently implemented in B3.2. |
| AEAD candidate compatibility/license/manual advisory review | PASS for design review; install, resolver, scanner and artifact verification remain BLOCKED pending approval. |
| Envelope, nonce, AAD and key lifecycle designed | PASS — no key generated and no cryptographic code added. |
| Failure, retention, ambiguity, cancellation and concurrency behavior defined | PASS. |
| B3.2–B3.4 synthetic PostgreSQL acceptance requirements defined | PASS. |
| Runtime/schema/dependency/provider/database actions | NOT APPLICABLE — prohibited and not performed. |

## Exact native Windows CMD B3.2 verification

Run each line from a native `cmd.exe` prompt. These commands select only the
existing `postgres:15.5-alpine` container published on port 55432, verify its
disposable identity, avoid printing its password, run the guarded tests, and
clear every temporary variable. They install nothing and contact no provider:

```cmd
cd /d C:\Users\rsrag\PycharmProjects\smart-job-skill-gap-analyzer
set "B32_PG_CONTAINER="
for /f "delims=" %I in ('docker ps --filter "ancestor=postgres:15.5-alpine" --filter "publish=55432" --format "{{.Names}}"') do @if not defined B32_PG_CONTAINER set "B32_PG_CONTAINER=%I"
if not defined B32_PG_CONTAINER (echo Approved disposable PostgreSQL container is not running & exit /b 1)
for /f "delims=" %U in ('docker exec %B32_PG_CONTAINER% printenv POSTGRES_USER') do @set "B32_PG_USER=%U"
for /f "delims=" %D in ('docker exec %B32_PG_CONTAINER% printenv POSTGRES_DB') do @set "B32_PG_DATABASE=%D"
if /i not "%B32_PG_USER%"=="sjsg_test" (echo Disposable PostgreSQL user mismatch & exit /b 1)
if /i not "%B32_PG_DATABASE%"=="sjsg_test_db" (echo Disposable PostgreSQL database mismatch & exit /b 1)
set "PGPASSWORD="
for /f "delims=" %P in ('docker exec %B32_PG_CONTAINER% printenv POSTGRES_PASSWORD') do @set "PGPASSWORD=%P"
if not defined PGPASSWORD (echo Disposable PostgreSQL password is unavailable & exit /b 1)
set "TEST_DATABASE_URL=postgresql+psycopg2://sjsg_test@127.0.0.1:55432/sjsg_test_db"
set "ALLOW_DISPOSABLE_DATABASE_RESET=sjsg_test_db@127.0.0.1:55432"
.venv\Scripts\python.exe -m pytest -q tests/test_verification_delivery_migration.py tests/test_identity_schema_migration.py tests/test_resume_storage_migration.py tests/test_email_verification_challenges.py
.venv\Scripts\python.exe -m pytest -q
set "DATABASE_URL=%TEST_DATABASE_URL%"
.venv\Scripts\python.exe -m app.db.migrations.runner status
.venv\Scripts\python.exe -m app.db.migrations.runner check
.venv\Scripts\python.exe -m app.db.migrations.runner upgrade
.venv\Scripts\python.exe -m compileall -q app tests
.venv\Scripts\python.exe -m pytest --collect-only -q tests/test_verification_delivery_migration.py
git diff --check
git status --short
set "DATABASE_URL="
set "TEST_DATABASE_URL="
set "ALLOW_DISPOSABLE_DATABASE_RESET="
set "PGPASSWORD="
set "B32_PG_CONTAINER="
set "B32_PG_USER="
set "B32_PG_DATABASE="
```

Expected status lists all three migrations as applied, `check` exits 0 and the
repeat upgrade prints `Applied 0 migration(s).` `git diff --check` may print
existing line-ending conversion warnings; success requires exit code 0 and no
whitespace errors.

## Exact native Windows CMD B3.3 owner verification

Run each line from a native `cmd.exe` prompt. These commands select and verify
only the disposable PostgreSQL container, print no password/key, run no
provider and clear all temporary database and delivery-key variables:

```cmd
cd /d C:\Users\rsrag\PycharmProjects\smart-job-skill-gap-analyzer
set "B33_PG_CONTAINER="
for /f "delims=" %I in ('docker ps --filter "ancestor=postgres:15.5-alpine" --filter "publish=55432" --format "{{.Names}}"') do @if not defined B33_PG_CONTAINER set "B33_PG_CONTAINER=%I"
if not defined B33_PG_CONTAINER (echo Approved disposable PostgreSQL container is not running & exit /b 1)
for /f "delims=" %U in ('docker exec %B33_PG_CONTAINER% printenv POSTGRES_USER') do @set "B33_PG_USER=%U"
for /f "delims=" %D in ('docker exec %B33_PG_CONTAINER% printenv POSTGRES_DB') do @set "B33_PG_DATABASE=%D"
if /i not "%B33_PG_USER%"=="sjsg_test" (echo Disposable PostgreSQL user mismatch & exit /b 1)
if /i not "%B33_PG_DATABASE%"=="sjsg_test_db" (echo Disposable PostgreSQL database mismatch & exit /b 1)
for /f "delims=" %V in ('docker exec %B33_PG_CONTAINER% psql -U sjsg_test -d sjsg_test_db -Atc "SELECT current_database()"') do @set "B33_CONNECTED_DATABASE=%V"
for /f "delims=" %V in ('docker exec %B33_PG_CONTAINER% psql -U sjsg_test -d sjsg_test_db -Atc "SELECT current_user"') do @set "B33_CONNECTED_USER=%V"
for /f "delims=" %V in ('docker exec %B33_PG_CONTAINER% psql -U sjsg_test -d sjsg_test_db -Atc "SHOW server_version_num"') do @set "B33_PG_VERSION=%V"
if /i not "%B33_CONNECTED_DATABASE%"=="sjsg_test_db" (echo Connected database mismatch & exit /b 1)
if /i not "%B33_CONNECTED_USER%"=="sjsg_test" (echo Connected user mismatch & exit /b 1)
if not "%B33_PG_VERSION:~0,2%"=="15" (echo PostgreSQL major version mismatch & exit /b 1)
set "PGPASSWORD="
for /f "delims=" %P in ('docker exec %B33_PG_CONTAINER% printenv POSTGRES_PASSWORD') do @set "PGPASSWORD=%P"
if not defined PGPASSWORD (echo Disposable PostgreSQL password is unavailable & exit /b 1)
set "TEST_DATABASE_URL=postgresql+psycopg2://sjsg_test@127.0.0.1:55432/sjsg_test_db"
set "ALLOW_DISPOSABLE_DATABASE_RESET=sjsg_test_db@127.0.0.1:55432"
set "EMAIL_VERIFICATION_PAYLOAD_ACTIVE_KEY_VERSION="
set "EMAIL_VERIFICATION_PAYLOAD_KEYS="
.venv\Scripts\python.exe -c "import cryptography,cffi,pycparser; actual=(cryptography.__version__,cffi.__version__,pycparser.__version__); expected=('50.0.2','2.1.1','3.12'); assert actual==expected, actual; print(actual)"
.venv\Scripts\python.exe -m pip check
.venv\Scripts\python.exe -m pytest -q tests/test_email_verification_payloads.py tests/test_email_verification_delivery_intents.py tests/test_email_verification_challenges.py tests/test_verification_delivery_migration.py tests/test_identity_schema_migration.py
.venv\Scripts\python.exe -m pytest -q
set "DATABASE_URL=%TEST_DATABASE_URL%"
.venv\Scripts\python.exe -m app.db.migrations.runner status
.venv\Scripts\python.exe -m app.db.migrations.runner check
.venv\Scripts\python.exe -m app.db.migrations.runner upgrade
.venv\Scripts\python.exe -m compileall -q app tests
git diff --check
git status --short
set "DATABASE_URL="
set "TEST_DATABASE_URL="
set "ALLOW_DISPOSABLE_DATABASE_RESET="
set "EMAIL_VERIFICATION_PAYLOAD_ACTIVE_KEY_VERSION="
set "EMAIL_VERIFICATION_PAYLOAD_KEYS="
set "PGPASSWORD="
set "B33_PG_CONTAINER="
set "B33_PG_USER="
set "B33_PG_DATABASE="
set "B33_CONNECTED_DATABASE="
set "B33_CONNECTED_USER="
set "B33_PG_VERSION="
```

Expected results are the exact dependency tuple, `No broken requirements
found`, 62 targeted tests, 333 full tests, all three migrations applied,
`check` exit 0, and `Applied 0 migration(s).` on the repeat upgrade. Existing
line-ending conversion notices from `git diff --check` are non-blocking only
when its exit code is 0 and it reports no whitespace errors.

## B3.4 implementation and acceptance result

`app/services/email_delivery_worker.py` implements only an explicitly invoked,
bounded offline worker and reconciliation service. The provider is an injected
protocol; B3.4 includes no SMTP/client implementation, provider credential,
automatic scheduler or public route.

- Claims use PostgreSQL `FOR UPDATE OF verification_delivery_intents SKIP
  LOCKED`, increment attempts and fencing generation, and commit before payload
  preparation or provider I/O.
- Preparation reacquires locks in account, identity, challenge, intent order,
  revalidates ownership and challenge state, authenticates/decrypts the R2
  payload, and commits before calling the provider. Completion matches the
  exact owner, generation and unexpired lease; a stale result updates zero
  rows.
- Accepted, retryable, ambiguous and permanent results map to controlled
  lifecycle transitions. The five-attempt, 60-second lease, 30-second base and
  five-minute capped full-jitter policy is immutable-by-default but bounded and
  injectable for deterministic tests. Provider timeout is required to remain
  below the lease.
- An ambiguous call retries the same challenge and link. It may duplicate that
  message and never establishes exactly-once or inbox delivery.
- Recovery consumes the interrupted attempt, retains its generation until the
  next claim increments it, and schedules retry or enters terminal review.
  Expired, used, superseded, cancelled, verified-identity and inactive-account
  work is cancelled without dispatch.
- `SENT`, `FAILED_REVIEW` and `CANCELLED` erase ciphertext and key version.
  Invalid/tampered payloads and unavailable keys fail closed before provider
  invocation. Only allowlisted reason classes persist; token, key, recipient,
  content and raw provider errors are never logged or stored.

There is one unavoidable external-I/O race: cancellation after preparation
commits cannot recall a provider request that has already begun. Cancellation
erases/fences the intent, the delivered link is unusable, and the later worker
completion updates zero rows. This is explicitly tested and does not create an
exactly-once claim.

| B3.4 criterion | Result |
| --- | --- |
| Provider-independent boundary and fake-only tests | PASS — no socket, SMTP or external provider implementation/call. |
| Concurrent claim and one-row exclusion | PASS — distinct claims use `SKIP LOCKED`; one contested row has one owner. |
| Owner/generation/expiry fencing | PASS — mismatched and expired completions update zero rows. |
| Retry, backoff, attempt cap and recovery | PASS — deterministic clocks/jitter cover retry bounds, crash recovery and maximum-attempt review. |
| Ambiguous outcome policy | PASS — same challenge/token retries; no exactly-once claim. |
| Expiry, supersession and cancellation races | PASS — no invalid dispatch; already-started-I/O limitation is fenced and documented. |
| Payload/key failure and terminal erasure | PASS — provider is not called and protected fields are erased. |
| Redaction and transaction boundary | PASS — raw provider secrets are absent; a provider-side `NOWAIT` lock probe proves no worker transaction/row lock spans I/O. |
| Targeted runtime | PASS — 76 tests, 1 warning, 46.71s. |
| Full backend runtime | PASS — 347 tests, 2 warnings, 134.97s. |
| Dependencies, migrations, compilation and whitespace | PASS — exact pins and `pip check`; all three migrations applied/check clean/repeat upgrade zero; compile and diff exit 0. |
| Public issuance, scheduling and production/live delivery | NOT APPLICABLE — prohibited and absent. |

## Exact native Windows CMD B3.4 owner verification

Run each line from a native `cmd.exe` prompt. The commands select only the
existing PostgreSQL 15.5 container published on port 55432, validate both its
declared and connected identity, keep its test password out of output, call no
provider, and clear every temporary variable:

```cmd
cd /d C:\Users\rsrag\PycharmProjects\smart-job-skill-gap-analyzer
set "B34_PG_CONTAINER="
for /f "delims=" %I in ('docker ps --filter "ancestor=postgres:15.5-alpine" --filter "publish=55432" --format "{{.Names}}"') do @if not defined B34_PG_CONTAINER set "B34_PG_CONTAINER=%I"
if not defined B34_PG_CONTAINER (echo Approved disposable PostgreSQL container is not running & exit /b 1)
for /f "delims=" %U in ('docker exec %B34_PG_CONTAINER% printenv POSTGRES_USER') do @set "B34_PG_USER=%U"
for /f "delims=" %D in ('docker exec %B34_PG_CONTAINER% printenv POSTGRES_DB') do @set "B34_PG_DATABASE=%D"
if /i not "%B34_PG_USER%"=="sjsg_test" (echo Disposable PostgreSQL user mismatch & exit /b 1)
if /i not "%B34_PG_DATABASE%"=="sjsg_test_db" (echo Disposable PostgreSQL database mismatch & exit /b 1)
for /f "delims=" %V in ('docker exec %B34_PG_CONTAINER% psql -U sjsg_test -d sjsg_test_db -Atc "SELECT current_database()"') do @set "B34_CONNECTED_DATABASE=%V"
for /f "delims=" %V in ('docker exec %B34_PG_CONTAINER% psql -U sjsg_test -d sjsg_test_db -Atc "SELECT current_user"') do @set "B34_CONNECTED_USER=%V"
for /f "delims=" %V in ('docker exec %B34_PG_CONTAINER% psql -U sjsg_test -d sjsg_test_db -Atc "SHOW server_version_num"') do @set "B34_PG_VERSION=%V"
if /i not "%B34_CONNECTED_DATABASE%"=="sjsg_test_db" (echo Connected database mismatch & exit /b 1)
if /i not "%B34_CONNECTED_USER%"=="sjsg_test" (echo Connected user mismatch & exit /b 1)
if not "%B34_PG_VERSION:~0,2%"=="15" (echo PostgreSQL major version mismatch & exit /b 1)
set "PGPASSWORD="
for /f "delims=" %P in ('docker exec %B34_PG_CONTAINER% printenv POSTGRES_PASSWORD') do @set "PGPASSWORD=%P"
if not defined PGPASSWORD (echo Disposable PostgreSQL password is unavailable & exit /b 1)
set "TEST_DATABASE_URL=postgresql+psycopg2://sjsg_test@127.0.0.1:55432/sjsg_test_db"
set "ALLOW_DISPOSABLE_DATABASE_RESET=sjsg_test_db@127.0.0.1:55432"
set "EMAIL_VERIFICATION_PAYLOAD_ACTIVE_KEY_VERSION="
set "EMAIL_VERIFICATION_PAYLOAD_KEYS="
.venv\Scripts\python.exe -c "import cryptography,cffi,pycparser; actual=(cryptography.__version__,cffi.__version__,pycparser.__version__); expected=('50.0.2','2.1.1','3.12'); assert actual==expected, actual; print(actual)"
.venv\Scripts\python.exe -m pip check
.venv\Scripts\python.exe -m pytest -q tests/test_email_delivery_worker.py tests/test_email_verification_payloads.py tests/test_email_verification_delivery_intents.py tests/test_email_verification_challenges.py tests/test_verification_delivery_migration.py tests/test_identity_schema_migration.py
.venv\Scripts\python.exe -m pytest -q
set "DATABASE_URL=%TEST_DATABASE_URL%"
.venv\Scripts\python.exe -m app.db.migrations.runner status
.venv\Scripts\python.exe -m app.db.migrations.runner check
.venv\Scripts\python.exe -m app.db.migrations.runner upgrade
.venv\Scripts\python.exe -m compileall -q app tests
git diff --check
git status --short
set "DATABASE_URL="
set "TEST_DATABASE_URL="
set "ALLOW_DISPOSABLE_DATABASE_RESET="
set "EMAIL_VERIFICATION_PAYLOAD_ACTIVE_KEY_VERSION="
set "EMAIL_VERIFICATION_PAYLOAD_KEYS="
set "PGPASSWORD="
set "B34_PG_CONTAINER="
set "B34_PG_USER="
set "B34_PG_DATABASE="
set "B34_CONNECTED_DATABASE="
set "B34_CONNECTED_USER="
set "B34_PG_VERSION="
```

Expected results are the exact dependency tuple, `No broken requirements
found`, 76 targeted tests, 347 full tests, all three migrations applied,
`check` exit 0, and `Applied 0 migration(s).` on repeat upgrade. Existing
line-ending conversion notices are non-blocking only when `git diff --check`
exits 0 with no whitespace error.

## Historical B3.4 stop point and remaining approvals

This was the R3 stop point before B4 was separately approved. Its production
boundaries remain: no automatic scheduling/live provider, production key or
session-security change. Production delivery still requires approved secret
custody, vulnerability/image scanning and provider sandbox evidence.

## B4 integration and operational closure

B4 exposes no delivery worker or provider endpoint. It adds generic public
request, authenticated resend and owner status APIs around R2 atomic issuance,
while R3 remains explicitly invoked offline infrastructure.

- Registration eligible/duplicate paths both return a generic `202` without
  tokens. Existence-dependent issuance is scheduled after the response.
- Public request/resend retain account-row serialization, challenge
  replacement and the five-per-hour issuance bound; public calls add a
  60-second cooldown. Authenticated resend ignores caller-supplied target data
  and derives the exact primary identity from the principal.
- Issuance runs only in the test environment when the public flag, active key
  version and independent retained-key set validate. Enforcement additionally
  requires its own flag. Production configuration rejects either activation.
- Historical/unverified accounts keep login, recovery and current feature
  access. The fail-closed verified-email dependency is ready for an approved
  feature matrix but is not attached to product routes.
- Terminal delivery semantics, payload erasure, fencing, ambiguity and worker
  recovery are unchanged. No production provider, scheduler or key exists.
- Public background work can be lost if the process exits before the atomic
  challenge/intent commit. Once committed, R3 recovery applies. A production
  ingress design must explicitly resolve this residual window.

Actual Codex evidence is 135 targeted tests with two warnings in 101.25s and
361 full-backend tests with two warnings in 141.56s. Exact dependency checks,
all three migration status/check/repeat-upgrade gates, Python/TypeScript
compilation, frontend lint/build and whitespace validation passed. B3.4 closure
is owner confirmation, distinct from its preserved 76/347 Codex evidence.

## Exact native Windows CMD B4 owner verification

Run these commands from native `cmd.exe`. They select only the existing
PostgreSQL 15.5 disposable container on port 55432, verify its identity, use
fake providers/synthetic keys through tests, and clear all temporary values.

```cmd
cd /d C:\Users\rsrag\PycharmProjects\smart-job-skill-gap-analyzer
set "B4_PG_CONTAINER="
for /f "delims=" %I in ('docker ps --filter "ancestor=postgres:15.5-alpine" --filter "publish=55432" --format "{{.Names}}"') do @if not defined B4_PG_CONTAINER set "B4_PG_CONTAINER=%I"
if not defined B4_PG_CONTAINER (echo Approved disposable PostgreSQL container is not running & exit /b 1)
for /f "delims=" %U in ('docker exec %B4_PG_CONTAINER% printenv POSTGRES_USER') do @set "B4_PG_USER=%U"
for /f "delims=" %D in ('docker exec %B4_PG_CONTAINER% printenv POSTGRES_DB') do @set "B4_PG_DATABASE=%D"
if /i not "%B4_PG_USER%"=="sjsg_test" (echo Disposable PostgreSQL user mismatch & exit /b 1)
if /i not "%B4_PG_DATABASE%"=="sjsg_test_db" (echo Disposable PostgreSQL database mismatch & exit /b 1)
for /f "delims=" %V in ('docker exec %B4_PG_CONTAINER% psql -U sjsg_test -d sjsg_test_db -Atc "SELECT current_database()"') do @set "B4_CONNECTED_DATABASE=%V"
for /f "delims=" %V in ('docker exec %B4_PG_CONTAINER% psql -U sjsg_test -d sjsg_test_db -Atc "SELECT current_user"') do @set "B4_CONNECTED_USER=%V"
for /f "delims=" %V in ('docker exec %B4_PG_CONTAINER% psql -U sjsg_test -d sjsg_test_db -Atc "SHOW server_version_num"') do @set "B4_PG_VERSION=%V"
if /i not "%B4_CONNECTED_DATABASE%"=="sjsg_test_db" (echo Connected database mismatch & exit /b 1)
if /i not "%B4_CONNECTED_USER%"=="sjsg_test" (echo Connected user mismatch & exit /b 1)
if not "%B4_PG_VERSION:~0,2%"=="15" (echo PostgreSQL major version mismatch & exit /b 1)
set "PGPASSWORD="
for /f "delims=" %P in ('docker exec %B4_PG_CONTAINER% printenv POSTGRES_PASSWORD') do @set "PGPASSWORD=%P"
if not defined PGPASSWORD (echo Disposable PostgreSQL password is unavailable & exit /b 1)
set "TEST_DATABASE_URL=postgresql+psycopg2://sjsg_test@127.0.0.1:55432/sjsg_test_db"
set "ALLOW_DISPOSABLE_DATABASE_RESET=sjsg_test_db@127.0.0.1:55432"
set "EMAIL_VERIFICATION_PUBLIC_ISSUANCE_ENABLED=false"
set "EMAIL_VERIFICATION_ENFORCEMENT_ENABLED=false"
set "EMAIL_VERIFICATION_PAYLOAD_ACTIVE_KEY_VERSION="
set "EMAIL_VERIFICATION_PAYLOAD_KEYS="
.venv\Scripts\python.exe -c "import cryptography,cffi,pycparser; actual=(cryptography.__version__,cffi.__version__,pycparser.__version__); expected=('50.0.2','2.1.1','3.12'); assert actual==expected, actual; print(actual)"
.venv\Scripts\python.exe -m pip check
.venv\Scripts\python.exe -m pytest -q tests/test_email_verification_integration.py tests/test_email_delivery_worker.py tests/test_email_verification_payloads.py tests/test_email_verification_delivery_intents.py tests/test_email_verification_challenges.py tests/test_verification_delivery_migration.py tests/test_identity_schema_migration.py tests/test_registration_identity_integrity.py tests/test_auth_registration.py tests/test_password_recovery_security.py tests/test_frontend_execution_contract.py tests/test_secret_management.py
.venv\Scripts\python.exe -m pytest -q
set "DATABASE_URL=%TEST_DATABASE_URL%"
.venv\Scripts\python.exe -m app.db.migrations.runner status
.venv\Scripts\python.exe -m app.db.migrations.runner check
.venv\Scripts\python.exe -m app.db.migrations.runner upgrade
.venv\Scripts\python.exe -m app.db.migrations.runner check
.venv\Scripts\python.exe -m compileall -q app tests
cd frontend
node_modules\.bin\tsc.cmd -b --pretty false
npm run lint
npm run build
cd ..
git diff --check
git status --short
set "DATABASE_URL="
set "TEST_DATABASE_URL="
set "ALLOW_DISPOSABLE_DATABASE_RESET="
set "EMAIL_VERIFICATION_PUBLIC_ISSUANCE_ENABLED="
set "EMAIL_VERIFICATION_ENFORCEMENT_ENABLED="
set "EMAIL_VERIFICATION_PAYLOAD_ACTIVE_KEY_VERSION="
set "EMAIL_VERIFICATION_PAYLOAD_KEYS="
set "PGPASSWORD="
set "B4_PG_CONTAINER="
set "B4_PG_USER="
set "B4_PG_DATABASE="
set "B4_CONNECTED_DATABASE="
set "B4_CONNECTED_USER="
set "B4_PG_VERSION="
```

Expected results: the exact dependency tuple, `No broken requirements found`,
135 targeted tests, 361 full-backend tests, all three migrations applied,
both migration checks exit 0, repeat upgrade reports `Applied 0 migration(s).`,
and compilation/lint/build/diff exit 0. The two pytest warnings are existing
framework deprecations. Line-ending conversion notices are non-blocking only
when `git diff --check` exits 0 with no whitespace error.

## B4 stop point

Stop after B4. Do not begin the remaining R4 session/browser redesign or TOTP,
enable production issuance/enforcement, attach verification requirements to
product features, activate scheduling/live providers, generate/read production
keys or access the main database without separate approval.
