# R13 Durable Tasks, Notifications and Privacy Lifecycle Preflight

## Status and approval boundary

Updated 2026-12-23 after owner-confirmed R13.2 acceptance. R13.1 is
**CLOSED/PASS** on 72 passed tests in 221.08 seconds, with zero failures,
errors or warnings. The latest owner summary did not include guard/hash
markers; the separately verified `pytest_database_guard=PASS` and immutable
migration hashes **19/19** (18 predecessors unchanged) remain the authoritative
database-integrity evidence. Migration 19 SHA-256 remains
`d238e229380657930063c40439fcb847eadeaa357c1d44e233700b2eb9de442b`.

R13.2 is **CLOSED/PASS** on owner-confirmed **81 passed, zero
failures/errors/skips/warnings in 318.69 seconds**. The latest summary did not
repeat guard/hash markers; separately verified `pytest_database_guard=PASS` and
immutable migration hashes **20/20** (19 predecessors unchanged) remain the
authoritative database-integrity evidence. Migration 20 adds private export
artifact metadata, subject access-generation fencing and append-only
disposition evidence; candidate privacy routes, fenced workers and the
privacy/data page are accepted. No retained fixture or production deletion was
enabled.
Migration 20 currently hashes to
`40627db715a695d32bb265b09860596462bee6bffc78e365252ab985b0027ca3`; all 19
predecessor files remain unchanged.

R1-R12 remain CLOSED/PASS for their approved offline/disposable scopes. Live
payment activation, external mail/SMS providers and irreversible production
deletion remain gated. R13.1 through R13.3 are **CLOSED/PASS** for their
approved offline/disposable scope. R13.3 owner evidence is **88 passed, zero
reported failures/errors/skips/warnings in 400.83 seconds**; the latest summary
did not repeat guard/hash markers, so those are not inferred from the count.
R13.4 is **CLOSED/PASS** on split owner evidence: 114 previously passing tests
and a corrected 52-test run passed in 62.88 seconds with no reported
failures/errors/skips/warnings. The latest summary omitted guard/hash markers;
separately verified migration hashes are **21/21 PASS** with 20 predecessors
unchanged. R13.5 is **OPEN/PREPARED** pending a separately approved retained
fixture backup and independent verification.
The owner-approved additive migration-21 boundary is implemented locally and
hashes to `78cfcd31f1f7c0b460d4477aede61472464afcd6ec7b7acf560a6cd0063ab6c8`.

R13.2 local implementation evidence supersedes the historical R13.1-only
checkpoint wording below: migration-hash verification is 20/20, frontend and
Python static gates pass, and guarded PostgreSQL acceptance is still pending.

The prior owner R13.2 run reached **75 passed, 6 failed and 1 warning in
202.70 seconds**. The failures were traced to post-insert privacy task linkage,
a test that bypassed the subject deletion state machine, and entitlement test
doubles that omitted `User.is_active`. The local correction now inserts the
task-linked request atomically before its first immutable event, uses the real
deletion service and fenced worker in the webhook regression, and supplies
realistic active-user doubles. The subsequent 81/81 owner run resolved all
three causes and is the accepted runtime result.

### R13.3 local implementation checkpoint

R13.3 organization closure is **CLOSED/PASS**. Migration 19
already provides organization-scoped `CLOSE_ORGANIZATION` privacy requests,
immutable request events and an `ORGANIZATION_CLOSURE` durable task; no
migration 21 was created. Closure uses owner-scoped opaque version tokens
derived from the trigger-protected organization and membership rows, recent
TOTP + CSRF, exact idempotency and a lock order of organization, membership,
request/task, then publication/disclosure/subscription rows. Acceptance closes
the organization immediately, withholds publications, removes current
disclosures and cancels sensitive tenant tasks while leaving payment
reconciliation tasks and immutable financial evidence intact. Delayed webhooks
record reconciliation-required evidence without restoring a closed tenant, and
reactivation is denied when closure evidence exists. The typed frontend adds a
confirmation dialog and status/error handling. Irreversible production closure
remains disabled pending retention, legal and operational approval.

The focused R13.3 manifest collected **88 tests**. Closure regressions cover
owner isolation, publication/disclosure revocation, financial and delayed-
webhook fencing, lease recovery and concurrent idempotency; the frontend clears
closure state on tenant changes and logout. R13.3 is closed on the owner
runtime result above.

The latest owner R13.3 attempt reached **86 passed and 2 failed**. Both were
isolated regression-fixture defects: an undefined replay actor variable and an
unscoped membership query in a fixture with multiple roles. The tests now bind
the authenticated owner, verify actor attribution and membership cardinality,
and cover cross-organization token isolation. No production schema or
migration was changed; the corrected owner run subsequently passed **88/88**
and R13.3 is CLOSED/PASS.

The implementation checkpoint records Python compilation, immutable hash
verification (20/20), current-schema import/OpenAPI checks, frontend lint,
production build and E2E TypeScript checks. Focused R13.2 contract collection
contracts and PowerShell script parsing as PASS. The owner’s 72-test guarded
acceptance supplies the PostgreSQL runtime result; its latest summary does not
repeat guard/hash markers, so those markers are not inferred from the count.

The first owner PostgreSQL run (45 passed, 4 failed, 17 errors, 1 warning)
identified only integration/test-boundary defects: coarse worker clocks
reused `updated_at`, mixed Session/Connection ownership de-associated a
transaction, and committed R13 evidence was not isolated before historical
downgrade tests. These are corrected in the service and focused test fixture;
the immutable migration is unchanged. That historical failure record is
superseded by the 88-test R13.3 acceptance above.

### R13.4 migration-21 implementation boundary

Migration 20 is sufficient for server-created in-app notifications, bounded
recipient reads, read/dismiss transitions, task-linked deduplication and
expiry. It is not sufficient for the requested administrative reconciliation
mutation. `payment_event_processing` has no actor identity, idempotency key,
expected-version field or append-only action evidence. `payment_reconciliation`
has only mutable financial totals/state and no administrative actor or reason.
`subscription_commands` has actor-bound idempotency, but its database check
allows only `CHECKOUT`, `CANCEL`, `RESUME` and `REFUND`, and it has no
payment-event foreign key. The legacy `security_events` table is mutable,
allows actor nulling and has no immutable trigger. Reusing any of these columns
would either lose audit authority or mislabel a financial operation.

The owner approved the additive boundary; R13.4 uses only the new tables and
processing-version column below. Existing mutable financial tables are not
overloaded:

1. `r13_reconciliation_commands`: restrictive `actor_user_id`,
   `subscription_id`, `payment_event_id`, optional `organization_id`/`user_id`
   with an exactly-one-owner check, bounded `action_code`, expected processing
   state/version, payload digest, actor/owner/action/idempotency uniqueness,
   explicit command state/version timestamps and an immutable identity trigger.
   It must reject cross-tenant targets and changed-payload replays.
2. `r13_reconciliation_events`: append-only actor, command, payment-event and
   subscription references, from/to command state, versions, reason code and
   server timestamp, with `(command_id, to_version)` uniqueness and an
   immutable trigger. No provider payload, secret, instrument or raw personal
   data is stored.
3. Add a monotonic `state_version` to `payment_event_processing` with a trigger
   requiring `NEW.state_version = OLD.state_version + 1` for every mutation;
   reconciliation commands compare the expected version under the existing
   owner/subscription/payment lock order. Extend the notification template
   allowlist only with semantically accurate server codes for subscription
   status and closure completion; preserve existing notification identity and
   read-state triggers.

The implemented R13.4 route contract is `GET /admin/reconciliation` plus
`POST /admin/reconciliation/{payment_event_id}/actions`, both bounded and
sanitized. Mutations require existing admin authorization, recent TOTP, CSRF,
expected processing version and payload-bound idempotency. A command may
perform only an approved offline lookup/review transition; it may not
synthesize capture, grant entitlement, reopen a closed organization or restore
a deleted subject. Ambiguous outcomes remain reconciliation-required until an
authorized action is committed. The migration must protect populated-schema
downgrade and preserve all 20 predecessor hashes.

## Evidence-backed inventory

The design reuses existing implementation rather than creating a second task
or identity system:

| Existing boundary | Evidence | R13 use |
| --- | --- | --- |
| Durable delivery intent and lease/fencing state | `app/models/identity.py:559-671`, `app/services/email_delivery_worker.py`, `tests/test_email_delivery_worker.py` | Template for bounded claims, retries, crash recovery and redacted failure classes. |
| Verification delivery API and protected payload lifecycle | `app/services/email_verification_service.py`, `app/db/migrations/versions/v20261201_01_verification_delivery_fencing.py` | Reuse encryption/key-version, lease-generation and terminal erasure rules; do not expose verification payloads. |
| Resume deletion lifecycle | `app/services/resume_storage_migration_service.py`, `app/services/resume_file_service.py`, `app/api/resume_api.py:266-280`, `app/models/resume_history.py:10-130` | R13 deletion orchestration must revoke disclosure first, quarantine files, then delete or anonymize metadata according to policy. |
| Admin export and audit | `app/services/admin_export_service.py`, `app/api/admin_api.py:526-548`, `app/models/admin.py` | Reuse allowlisted export shapes, row limits, recent-TOTP authorization and audit events. |
| Organization lifecycle and audit | `app/models/organization.py:57-430`, `app/services/organization_lifecycle_service.py`, `app/services/organization_authorization_service.py` | Closure is an explicit owner-authorized state transition; membership and employer disclosure fail closed immediately. |
| Financial evidence and entitlements | `app/models/subscription.py`, `app/services/payment_webhook_service.py`, `app/services/subscription_service.py` | Preserve immutable payment evidence and derived entitlement decisions; R13 never deletes or rewrites financial events. |
| Session and sensitive-state cleanup | `app/services/authentication_session_service.py`, `frontend/src/hooks/useSensitiveRequestScope.ts` | Every new endpoint and UI request must inherit revocation, tenant-switch and stale-response rules. |

No generic notification, privacy-request or account-deletion aggregate exists;
R13 therefore needs a small additive schema. Existing `verification_delivery_intents`
must not be overloaded with user notifications or deletion requests.

## Goals and non-goals

R13 will provide durable internal tasks, bounded in-app notices, candidate
privacy export/deletion requests, organization closure orchestration and
retention-aware operational evidence. It will not add Redis/Celery, WebSockets,
SMS, a new identity system, a marketing CRM, broad analytics, live payment
providers, automatic legal decisions or a second resume store.

## Proposed minimal architecture

### One durable task engine

The existing PostgreSQL lease/fencing pattern becomes a narrow shared service
for approved task kinds. Workers claim with `FOR UPDATE SKIP LOCKED`, increment
`lease_generation`, execute external I/O outside the transaction, and commit a
result only when the owner/generation still matches. A stale worker can never
complete a newer lease. Tasks are deterministic and idempotent by a unique
`deduplication_key`; ambiguous provider outcomes become `RECONCILIATION_REQUIRED`
or `FAILED_REVIEW`, never an automatic success.

Allowed initial kinds: `EMAIL_NOTIFICATION`, `PRIVACY_EXPORT`,
`RESUME_PURGE`, `ORGANIZATION_CLOSURE`, and `PAYMENT_RECONCILIATION_REMINDER`.
Each kind has a dedicated handler and bounded payload schema. No handler may
perform authentication, grant a role, publish a job or grant an entitlement.

### Notification model

In-app notifications are server-created, recipient-scoped, bounded and
dismissible. They contain a template code and allowlisted parameters, not raw
provider responses, secrets, resume content or arbitrary HTML. Email delivery
continues through the existing protected delivery mechanism. External delivery
is disabled until a separately approved provider and operational policy exist.

### Privacy and lifecycle model

Candidate account deletion is a request/approval workflow, not an immediate
cascade. It first revokes sessions, current disclosures, resume object URLs and
pending sensitive tasks; then applies the approved disposition to personal
tables. Immutable security, consent, recruitment-access and financial evidence
remains as minimal pseudonymized evidence where legal/operational retention
requires it. Organization closure similarly revokes publication/recruitment
access, cancels pending employer work, preserves financial evidence and records
an immutable closure event. No closure silently reactivates on later membership
changes.

## Cross-module dependency matrix

| Dependency | Required invariant before R13 use | Verification boundary |
| --- | --- | --- |
| R3 delivery and R5 sessions/MFA | Claims are fenced, payloads are protected, and logout/revocation wins over queued work | Existing delivery-worker concurrency tests plus new R13 lease/revocation tests |
| R7 learning/roadmap and R11 credentials | Exports use allowlists; progress, credentials and evidence are not rewritten by notifications | API serialization, ownership and historical migration tests |
| R8/R10 applications, submissions and recruitment | Withdrawal, disclosure revocation and recruitment evidence remain intact during deletion/closure | PostgreSQL restrictive-FK and concurrent revocation tests |
| R12 subscriptions/payments | Payment evidence is immutable; entitlement is derived and never restored by a stale task | Webhook/entitlement compatibility suite and retention tests |
| Admin and organization routes | Recent TOTP, CSRF, membership version and tenant scope are rechecked on replay | Exact route allowlists and cross-tenant behavioral tests |
| Frontend workers and browser fixtures | Sensitive requests clear on logout/tenant switch; migration boundaries and fixture identities are explicit | TypeScript, Playwright collection and worker-isolated browser acceptance |

## Proposed migration 19 boundary (approval required)

Migration 19 is proposed as one additive migration after migration 18. All 18
predecessor files and hashes remain byte-for-byte unchanged. No table is
reachable from an API until its service and route contract are implemented.

### `r13_task_intents` (implemented migration-19 shape)

`id BIGSERIAL PRIMARY KEY`, `public_id UUID NOT NULL UNIQUE`,
`task_kind VARCHAR(40) NOT NULL`, `handler_key VARCHAR(80) NOT NULL`,
`deduplication_key VARCHAR(160) NOT NULL`, `side_effect_key VARCHAR(180) NOT NULL`,
`aggregate_type VARCHAR(40) NOT NULL`, `aggregate_id VARCHAR(120) NOT NULL`,
`user_id INTEGER NULL REFERENCES users(id) ON DELETE RESTRICT`,
`organization_id BIGINT NULL REFERENCES organizations(id) ON DELETE RESTRICT`,
`state VARCHAR(28) NOT NULL DEFAULT 'QUEUED'`, `attempt_count INTEGER NOT NULL
DEFAULT 0`, `lease_generation BIGINT NOT NULL DEFAULT 0`, `lease_owner
VARCHAR(120) NULL`, `lease_expires_at TIMESTAMPTZ NULL`, `next_attempt_at
TIMESTAMPTZ NULL`, `payload_ciphertext BYTEA NULL`, `payload_key_version
INTEGER NULL`, `payload_digest CHAR(64) NULL`, `failure_class VARCHAR(48) NULL`,
`created_at/updated_at TIMESTAMPTZ NOT NULL`.

Constraints require bounded attempts, lease-generation fencing, exactly one
owner scope when required by task kind, valid state/lease combinations,
terminal timestamps, terminal payload erasure and ciphertext/key-version
consistency. Unique `(task_kind, deduplication_key)` is the replay boundary and
`(handler_key, side_effect_key)` is the handler-specific side-effect boundary.
Identity, scope, aggregate and payload digest are immutable; only a terminal
transition may erase encrypted payload bytes. Raw email bodies, resume
material, payment instruments and provider secrets are prohibited.

### `r13_notifications`

`id BIGSERIAL PRIMARY KEY`, `public_id UUID NOT NULL UNIQUE`, `user_id INTEGER
NOT NULL REFERENCES users(id) ON DELETE RESTRICT`, optional restrictive
`organization_id`, `notification_kind VARCHAR(40) NOT NULL`, `template_code
VARCHAR(80) NOT NULL`, `parameters JSONB NOT NULL DEFAULT '{}'`, `state
VARCHAR(16) NOT NULL DEFAULT 'UNREAD'`, `source_task_id BIGINT NULL REFERENCES
r13_task_intents(id) ON DELETE RESTRICT`, `created_at`, `read_at`, and
`expires_at` as timezone timestamps. Checks bound template codes, JSON size and
allowlisted parameter keys. A unique `(source_task_id, user_id)` prevents
duplicate notices. A trigger rejects identity/recipient/template changes; read
state is the only mutable user action.

### `r13_privacy_requests` (foundation only; no API in R13.1)

`id BIGSERIAL PRIMARY KEY`, `public_id UUID NOT NULL UNIQUE`, `subject_user_id
INTEGER NULL REFERENCES users(id) ON DELETE RESTRICT`, `organization_id INTEGER
NULL REFERENCES organizations(id) ON DELETE RESTRICT`, `request_kind
VARCHAR(24) NOT NULL` (`EXPORT`, `DELETE_ACCOUNT`, `CLOSE_ORGANIZATION`),
`state VARCHAR(28) NOT NULL` (`REQUESTED`, `PROCESSING`, `COMPLETED`,
`REJECTED`, `FAILED_REVIEW`, `CANCELLED`), `requested_by_user_id INTEGER NOT
NULL REFERENCES users(id) ON DELETE RESTRICT`, `idempotency_key VARCHAR(120)
NOT NULL`, `payload_digest CHAR(64) NOT NULL`, `state_version INTEGER NOT NULL
DEFAULT 1`, `reason_code VARCHAR(48) NULL`, timestamps and `completed_at`.

Checks require exactly the appropriate subject scope, positive versions and
valid request/state combinations. Unique `(requested_by_user_id, request_kind,
idempotency_key)` gives exact replay semantics. A request cannot be deleted
while evidence exists.

### `r13_privacy_request_events`

Append-only minimal evidence: request ID, subject/organization IDs,
actor ID, event type, previous/new state, versions, reason code, payload digest
and server timestamp. A unique `(request_id, to_version)` and immutable trigger
prevent rewriting or deletion. Events contain no export payload, resume body,
email content, payment data or raw evidence URLs.

The migration adds only restrictive foreign keys, bounded indexes for worker
claims and owner-scoped reads, immutable triggers and a protected downgrade.
Downgrade is allowed only when all four R13 tables are empty and no non-default
metadata exists; otherwise it refuses rather than discarding privacy or task
evidence. Existing payment, consent, recruitment and resume rows are never
backfilled or rewritten.

## Authorization and state invariants

- Candidate identity is always session-derived. A candidate can request/export
  their own data and request deletion, but cannot delete immutable security,
  consent, recruitment-access or financial evidence.
- Organization closure requires an active verified organization OWNER, recent
  TOTP, CSRF and a current membership version. Revocation or organization
  inactivation wins over queued work and immediately denies employer routes.
- Administrator export/reconciliation requires existing admin authorization,
  recent TOTP, bounded resource allowlists and audited reason codes.
- Every command uses actor/owner/operation/idempotency/payload binding and
  rechecks authorization on replay. Changed payloads or stale versions fail
  closed.
- Task and privacy transitions are explicit and monotonic. Terminal states
  (`COMPLETED`, `REJECTED`, `FAILED_REVIEW`, `CANCELLED`) cannot be silently
  reopened; correction requires a new linked request.
- Lock order is owner or organization, request/task row, then related resume,
  disclosure, subscription and idempotency rows. No transaction remains open
  across email, object-storage or provider I/O.

## Privacy, retention and R13 compatibility

Retain only the minimum evidence needed to prove consent, authorization,
financial effects and deletion decisions. An export is generated from explicit
allowlists and served through a bounded, expiring task result; it is never
written to logs or browser storage. Raw resumes are deleted/quarantined through
the existing storage lifecycle. Current employer disclosures disappear before
account or organization state changes commit.

R13 must resolve, with owner/legal review, the retention period and
pseudonymization strategy for payment events, subscription commands,
submission consent/withdrawal, recruitment access, security events and privacy
request events. Restrictive foreign keys intentionally block account deletion
until this disposition is applied; no `ON DELETE CASCADE` may erase evidence.
R13 does not claim legal compliance without external review of Indian privacy,
tax, accounting, consumer-protection and data-retention obligations.

## Ordered implementation batches and gates

### R13.1 — Durable task core and notification contract

Approve migration 19, task vocabulary, lease/fencing semantics and redaction
policy. Add schema/ORM ownership, one worker service and in-app notification
read contracts. Gate: clean/repeat upgrade, protected downgrade, exact hashes,
claim race, stale lease recovery, duplicate task, bounded payload and no-secret
serialization tests.

### R13.2 — Privacy export and candidate deletion workflow

Add owner-scoped request/receipt endpoints and allowlisted export generation.
Gate: cross-user denial, CSRF/session revocation, exact replay/conflict,
interrupted export recovery, resume/disclosure revocation, browser state
cleanup, no raw PII in events/logs and account-deletion compatibility tests.

### R13.3 — Organization closure and employer lifecycle integration

Add OWNER/TOTP/CSRF closure command, membership-race protection and queued-task
cancellation. Gate: publication/recruitment denial at commit, no silent
restoration, financial evidence preservation, cross-tenant isolation and
concurrent revocation/closure tests.

### R13.4 — Notifications and operational reconciliation (implemented locally)

Compose approved task outcomes into in-app notices and existing delivery
intents; add bounded admin reconciliation views. Gate: deduplication, retry,
ambiguous outcome, redaction, accessibility, notification expiry/read state and
no external provider activation.

### R13.5 — Aggregate and retained-fixture release readiness

Run historical-boundary, route allowlist, ORM ownership, migration, security,
privacy, concurrency, frontend, browser and full disposable-PostgreSQL gates.
Require one clean aggregate, a new migration-18 backup and independent
verification before any retained upgrade, explicit approval for migration
18-to-21 and deterministic provisioning, exact migration hashes, launcher
lifecycle and focused browser coverage for privacy, closure, notifications and
reconciliation. Recovery is verified restoration, never destructive downgrade;
R11/R12 retained profiles remain at migrations 17/18. Production deletion,
external delivery and live providers remain separate release gates.

## Regression and compatibility strategy

Before each batch, audit all migration helpers and exact schema boundaries,
synthetic password-hash fixtures, route allowlists, launcher ledgers, retained
fixture profiles, API response schemas, accessible names, pagination and worker
scope. Historical tests must stop at their declared migration; current R13.4
tests use migration 21 while R11/R12 profiles remain explicit. No source-string assertion is accepted for transaction
or authorization guarantees when an executable contract is possible.

Required behavioral coverage includes task claim races and crash recovery,
duplicate notifications, export allowlists, account deletion and organization
closure, restrictive-FK behavior, financial-evidence retention, disclosure
revocation, session/logout/tenant-switch cleanup, accessibility, redacted
diagnostics and production fail-closed configuration. Guarded disposable
PostgreSQL is mandatory for persistence/concurrency claims; browser acceptance
uses worker-scoped synthetic identities and never records secrets or raw
evidence URLs.

## Risks, unresolved decisions and approval gates

Owner approval remains required for R13.2+ retention/pseudonymization policy,
export format and expiry, organization-closure authority, notification delivery
scope beyond the read contract, and any external email/provider activation.
Open risks include
legal retention requirements, export volume, object-storage failure recovery,
operator review capacity and the distinction between deletion and statutory
financial retention. No later R13 batch should start until its decisions, exact
DDL, route allowlists and focused acceptance matrix are approved.

## Historical preflight result (superseded by the R13.3 checkpoint above)

### Final R13.1 DDL overrides

The migration is authoritative for the implemented boundary: task
`next_attempt_at` and `payload_digest` are NOT NULL; task rows also contain
`handler_key`, `side_effect_key`, `max_attempts`, `result_digest`,
`outcome_code` and `terminal_at`. Privacy requests contain
`requested_by_user_id`, `idempotency_key`, `reason_code`, `result_task_id` and
`completed_at`; their request kinds are `EXPORT`, `DELETE_ACCOUNT` and
`CLOSE_ORGANIZATION`. The four tables remain API-inaccessible except for the
owner-scoped notification GET route.

Task transitions are `QUEUED -> LEASED -> SUCCEEDED|RETRY_WAIT|
FAILED_REVIEW|RECONCILIATION_REQUIRED|CANCELLED`, with `RETRY_WAIT -> LEASED`
or `CANCELLED`; terminal states never reopen. `attempt_count` is bounded by
`max_attempts` (1-10), retry delay is capped exponential backoff, and an
expired lease increments `lease_generation` before requeue or terminal review.
Workers must commit a claim before external I/O and must fence completion by
owner plus generation. `AMBIGUOUS` outcomes become
`RECONCILIATION_REQUIRED` and are never blindly retried. The service stores
only caller-encrypted bytes plus a digest and erases ciphertext on every
terminal transition.

R13.1 implementation status: **CLOSED/PASS**. The older preflight prose below
is historical and superseded. R13.2 migration proposal and stop rationale are
in `docs/R13_2_PRIVACY_EXPORT_DELETION_MIGRATION_PROPOSAL.md`.

The earlier pre-approval status (“implementation blocked pending owner
approval”) is retained only as historical context and is not the current
status.
R12 closure evidence and R13.1/R13.2 guard/hash evidence are recorded
separately. R13.2 is now CLOSED/PASS; R13.3 is the active implementation
batch and remains open pending the guarded owner command at the top of
`docs/SESSION_HANDOFF.md`. No application-only workaround is permitted for
retention or irreversible production disposition.
