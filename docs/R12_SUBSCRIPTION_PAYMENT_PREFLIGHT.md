# R12 Subscription, Payment and Monetization Preflight

## Final R12 closure checkpoint (2026-12-21)

R12.1 through R12.5 and aggregate R12 are **CLOSED/PASS** for the approved
offline/disposable scope. Owner final evidence is **834 backend tests passed,
zero failures and 16 warnings in 1099.16 seconds**, with the full browser
workflow PASS. Focused browser evidence is **5/5 candidate** and **3/3
subscription**; the prior targeted regression is **147/147 PASS**.

Previously verified guarded evidence records `pytest_database_guard=PASS` and
`immutable_migration_hashes=PASS 18/18` with all 17 predecessors unchanged.
Those markers are not re-inferred from the latest aggregate summary. The 16
warnings are non-blocking R14 maintenance debt, including Starlette HTTP
422/413 and HTTPX TestClient compatibility deprecations; no dependency is
being replaced solely to remove them.

The accidental unguarded `SessionLocal` incident remains preserved with
database identity **UNCONFIRMED**. No independent assertion that mutation was
absent is made. Live payment activation, external providers, affiliate links
and production monetization remain disabled.

R13 planning is now the sole next task; see
`docs/R13_DURABLE_TASKS_PRIVACY_PREFLIGHT.md`. No R13 implementation or
migration 19 is authorized by this closure.
All subsequent R12 entries are historical evidence superseded by this closure.

## Historical R12 final aggregate correction checkpoint (superseded, 2026-12-22)

The first R12 final aggregate reported **826 passed, 6 failed and 16 warnings**
before reaching the browser stage. The six failures were historical contract
drift and test-environment isolation defects, not evidence to weaken runtime
security: the browser suite contains 26 cases including R12; launcher startup
is owned and ordered after stopped-fixture verification; the organization
client passes its abort signal; retained restore supports R10, R11 and R12
profiles; and production Settings tests now neutralize process-scoped offline
webhook variables while separately proving production rejection of inherited
offline activation. The known warning family is Starlette's deprecated HTTP
422/413 aliases; no new application warning class was identified from source
inspection.

The corrected database-independent contracts and compilation pass locally.
Guarded PostgreSQL execution of the affected modules is still **BLOCKED** and
R12 remains **OPEN**. The focused browser command is superseded until the
targeted regression command passes.

The prior database-independent direct sweep attempted the retained R11 catalog
test outside pytest. Its first `LearningResource` read failed on the missing
`resource_kind` column before curation, flush or commit; no sanitized database
identity was emitted, so identity is **UNCONFIRMED** and no reconnection was
made. No write, DDL or filesystem mutation is evidenced. The test-only
`tests.disposable_db_guard` now requires the exact isolated pytest URL,
`sjsg_test@127.0.0.1:55432` binding and reset token before opening a session;
the negative safety regression passes. Production `SessionLocal` is unchanged,
and adjacent pytest fixtures remain protected by the existing session-start
guard. R12 stays **OPEN** pending the guarded affected-module command.

The current exact affected-module manifest collects **147 tests** locally;
older 176-test counts are superseded historical manifests.

## R12.4 acceptance-audit checkpoint (2026-12-22)

Owner-confirmed offline compatibility is **170 passed, zero failures, errors or
skips in 341.13 seconds** with `pytest_database_guard=PASS` and migration
integrity **18/18** (all predecessors unchanged). The 11 warnings are the
known Starlette HTTP 422/413 deprecations and are R14 maintenance debt. A
comprehensive audit found and corrected the unauthenticated plan-catalog read;
the route now requires the existing candidate/employer session guard, while
the central entitlement gate remains the only premium authority. Added
behavioral gate/route tests cover active, ambiguous, tenant-scoped and malformed
feature decisions.

R12.4 remains **OPEN** pending browser runtime. R12 retained-fixture tooling is
prepared but no operation has run: the explicit R12 profile binds a migration-
17 backup and independent verification to migration 17, upgrades only to 18
with an exact token, verifies the server-owned plan catalog and existing R11
identities read-only, and restores only through the profile-bound emergency
path. Offline webhook configuration is process-scoped; production is denied.
The post-audit targeted compatibility collection is **176 tests**. The prior
170-test owner result is retained as pre-correction evidence; the six new
executable gate/route/fixture regressions require guarded owner execution.

## Current implementation status (2026-12-22)

R12.3 is **CLOSED/PASS** on the final guarded compatibility run: 161 collected,
161 passed, zero failures/errors/skips in 340.12 seconds, explicit disposable
database guard PASS, and immutable migration hashes 18/18 with all predecessors
unchanged. Nine HTTP 422 and two HTTP 413 Starlette deprecations are recorded
as R14 maintenance debt. R12.4 is authorized for offline implementation only;
production payment, affiliate links, live providers, migration 19 and retained
fixture upgrades remain prohibited.

Any older R12.3 OPEN/BLOCKED wording below is historical context and is
superseded by this final closure record.

R12.4 implementation is present and **OPEN pending owner runtime verification**:
the single typed subscription client, server-derived entitlement command
context, central feature gate, responsive billing surface, stale-request cleanup
and three browser acceptance tests are implemented. Frontend lint, build, E2E
TypeScript, 26-test Playwright collection, Python compilation, migration hashes
18/18 and diff validation pass locally. The retained browser fixture remains at
migration 17; R12.4 browser runtime therefore requires a separately approved
migration-18 fixture operation and is not claimed here.

## R12.3 compatibility closure gate (2026-12-22)

Owner supplied **161 passed, 0 failed, 0 errors and 11 warnings in 340.12
seconds**. The result is recorded, but no explicit `pytest_database_guard=PASS`
marker or warning listing was supplied. Accordingly, database isolation is
UNCONFIRMED and warning classification is incomplete: known Starlette HTTP
422/413 deprecations remain R14 maintenance debt, while four warnings require
the owner log before classification. Migration integrity is independently
**18/18 PASS** with all 17 predecessors unchanged. R12.3 remains BLOCKED for
formal closure and R12.4 remains unimplemented.

## R12.3 focused acceptance update (2026-12-21)

Owner-confirmed guarded disposable-PostgreSQL verification passed **39 tests
with zero failures and 7 Starlette deprecation warnings in 35.86 seconds**.
The evidence covers capture versus authorization, exact replay and conflict
rejection, aggregate causal revision ordering, expiry/stale-capture denial,
refund/reversal/chargeback semantics, concurrent delivery and cancellation,
transaction boundaries, fail-closed entitlements and schema isolation. The
warnings are recorded as non-blocking R14 maintenance debt. A further
regression now requires causal parents to have an `APPLIED` processing state;
the current focused collection is 40 and requires owner rerun. R12.3 remains
OPEN pending that rerun and the 161-test compatibility manifest; no R12.4 or
production payment activation is authorized.

## Historical R12.3 causal-expiry correction (superseded, 2026-12-21)

Owner focused runtime reported **38 passed, 1 failed and 7 warnings in 24.61
seconds**. The remaining failure is a real causal-ordering defect: a delayed
capture with a new provider payment identity created a sequence-zero
`PaymentReconciliation`, bypassing the subscription's previously applied
revision and extending an effectively expired period. The webhook service now
compares each revision against both the payment-local sequence and the maximum
prior immutable revision on the locked subscription. The lifecycle test asserts
that the delayed event is `NOOP_STALE` and leaves the paid period unchanged,
then verifies persisted `EXPIRED` state remains terminal. Candidate and
organization entitlement helpers accept the controlled evaluation instant;
production calls remain server-clock derived. No migration changed and all 18
hashes remain intact. Local PostgreSQL is unavailable (`TEST_DATABASE_URL`
absent), so R12.3 remains OPEN/BLOCKED pending the guarded 39-test owner run
and subsequent compatibility aggregate.

## R12.3 lifecycle correction checkpoint (2026-12-21)

The latest owner disposable-PostgreSQL run reported **130 passed, 3 failed and
11 warnings in 278.44 seconds**; prior historical migration isolation failures
are resolved. The remaining failures are addressed in the current working tree:
conflicting event digests no longer mutate an already-applied processing row;
expiry coverage uses a valid period plus a controlled evaluation instant; and
the webhook processor rechecks event identity after aggregate locks so exact
concurrent deliveries replay one committed effect while incompatible payment
identity reuse remains rejected. The targeted owner gate is the four-module
39-test lifecycle/command/foundation suite, with disposable database guard and
18/18 immutable hash verification. No provider, migration or retained-fixture
operation is enabled. The previous correction surfaced concurrent worker
exceptions but did not recheck event identity after the aggregate lock, and it
did not assert preservation of an applied winner after a conflicting digest;
those two transaction-boundary gaps are now covered explicitly.

## Historical R12.3/R12.4 checkpoint (superseded, 2026-12-21)

### Expanded lifecycle regression correction (latest)

The owner later supplied an expanded run with **111 passed, 13 failed, 37
errors and 12 warnings in 20.55 seconds**. The failures were traced to test
fixtures/contracts and shared disposable-test sequencing, not a changed
migration or a relaxed payment invariant. The lifecycle tests now derive expiry
assertions from the seeded plan interval, expect the intentional
`PLAN_VERSION_MISMATCH` 409 rejection, advance `state_version` and
`updated_at` for every direct fixture mutation, and surface all concurrent
worker exceptions. Because immutable payment evidence cannot be deleted, the
12-test lifecycle module rebuilds only the guarded disposable public schema at
module teardown and reapplies migration 18 before historical modules run.

Local static evidence remains PASS (39 focused tests and 161 expanded tests
collected, Python compilation, migration hashes 18/18 and diff check). Guarded
PostgreSQL execution is still BLOCKED here because `TEST_DATABASE_URL` is
absent. R12.3 remains OPEN/BLOCKED pending the owner command in
`docs/SESSION_HANDOFF.md`.

The owner reports **90 passed, 0 failed and 7 warnings in 127.93 seconds** for
the offline R12.3 runtime, ephemeral signing-key provisioning success and
immutable migration verification **18/18 PASS**. This is recorded as clean
reported runtime evidence, but formal R12.3 closure remains pending explicit
mapping of the executed tests to the approved concurrency, causal-ordering,
replay/conflict, refund, reversal, chargeback, crash-recovery and entitlement
acceptance categories. No category is inferred from a count alone. The seven
warnings are non-blocking framework-maintenance debt.

R12.4 implementation-ready preflight is now documented in
`docs/R12_4_ENTITLEMENT_FRONTEND_PREFLIGHT.md`; it is not approved for
implementation. It reuses the existing plan, entitlement, command and webhook
contracts, adds no migration 19, keeps the retained fixture at migration 17,
and preserves free workflows and production/provider/affiliate restrictions.

## R12.3 acceptance-gap correction (2026-12-21)

The initial visible R12.3/R12.2 focused collection was 27 tests (the earlier
26-test report preceded the missing-key regression). The owner’s final 90-test
aggregate had no function-level manifest, so its lifecycle coverage could not
be reconciled requirement by requirement. `tests/test_r12_webhook_lifecycle.py`
now adds 12 guarded PostgreSQL tests and raises the combined focused collection
to 39. It covers capture versus authorization, renewal/expiry, replay and
conflicting identity, amount/currency/plan mismatch, cross-tenant association,
causal gaps, concurrent delivery and cancellation, payment failure, partial/full refunds,
over-refund rejection, reversal, chargeback, stale-processing recovery,
immutable evidence and free candidate/employer entitlement denial.

The audit found and corrected a genuine fail-closed defect in
`app/services/subscription_service.py`: a valid-plan subscription with status
`RECONCILIATION_REQUIRED` could expose premium feature keys when no
reconciliation row existed. Candidate and organization entitlement paths now
return the free plan for that state. Migration 18 already contains the required
event/reconciliation fields and protected identities; no schema limitation or
migration change was necessary.

The later expanded run exposed a separate test-integration gap: lifecycle
contracts had been collected independently, so shared-process immutable
evidence contamination and trigger-aware fixture mutations were not exercised
together. The corrected lifecycle module uses the shared synthetic hash,
advances version/timestamp fields for direct fixture state changes, and
rebuilds only the guarded disposable schema before and after the lifecycle
module, before historical modules continue.

Local evidence is compilation PASS, 39-test focused collection PASS, 20
database-independent parser/command tests passed with six existing Starlette
warnings, migration hashes 18/18 PASS and diff check PASS. The expanded
manifest was previously collected at 161 tests; the current full-import retry
is blocked locally by missing `pyotp`. Guarded PostgreSQL
execution is BLOCKED here because `TEST_DATABASE_URL` is absent. R12.3 remains
open pending the explicit 39-test owner command in the session handoff and
owner-confirmed `pytest_database_guard=PASS`.
The corrected owner manifest below collects 133 tests and must report every
function result; the earlier 90-count run is not substituted for this evidence.

## Current R12.1/R12.2 closure and R12.3 implementation (2026-12-20)

R12.1 is formally **CLOSED/PASS** on owner-confirmed guarded disposable-
PostgreSQL evidence. The expanded regression recorded **112 passed, 1 failed
and 6 warnings in 192.29 seconds**; the single historical schema-ownership
failure was corrected in the test boundary without changing migration 18 or
any predecessor. The final targeted regression recorded **58/58 passed in
215.82 seconds** with `pytest_database_guard=PASS`. Immutable migration
verification is **18/18 PASS**, all seventeen predecessors are unchanged, and
migration 18 SHA-256 is
`263acfdc3e34e6f4a5936506584bf678504c0ffa2e925aedddea6b17a2920d5f`.

The accepted corrections were: audience-specific plan feature assertions;
behavioral expiry/reconciliation entitlement checks using the public
`EXPIRED` and `RECONCILIATION_REQUIRED` states; restoration of the missing
historical `upgrade_through` import; and an explicit migration-17 seed boundary
instead of crossing to the latest schema. The ownership test now derives all
post-catalog table groups from the ordered runner, preventing recurrence when
additive migrations are introduced.

The retained browser fixture remains at migration 17. Migration 18 is the
current disposable-schema boundary only. Production payment, providers,
affiliate links and monetization remain disabled.

R12.2 offline implementation is formally **CLOSED/PASS** on owner-confirmed
guarded evidence: the final corrected regression passed **81/81 in 223.35
seconds**, with one non-blocking warning, and migration integrity passed
**18/18**. The implementation remains confined to this approved offline
scope; it does not authorize provider calls, migration 19, retained-fixture
upgrades or production activation. R12.3 is separately authorized offline only
and adds no migration file.

The initial owner runtime evidence (2026-12-20) reached **75 passed, 1 failed and 1
warning in 223.35 seconds**, with migration integrity **18/18 PASS**. The
failure was a stale exact source-string assertion for the pre-commit reference
variable, not evidence that command durability was absent. The corrected tests
now exercise checkout/cancel adapter boundaries, interruption before local
persistence, reconciliation after an UNKNOWN commit and lock ordering. Source
review also found and corrected reconciliation's post-commit ORM attribute
reads, which could have implicitly reopened a transaction.

Current local evidence after R12.3 implementation: Python compilation PASS,
focused R12.3/R12.2 contract collection (**27 tests**, including missing-key
fail-closed coverage), the
database-independent parser/signature contract PASS, immutable migration
hashes 18/18 PASS and `git diff --check` PASS. Guarded PostgreSQL lifecycle
execution is BLOCKED here because `TEST_DATABASE_URL` is unavailable; owner
runtime must prove the full event/reconciliation boundary before R12.3 closes.
No provider, retained-fixture or production payment operation is implied.

The guarded environment review confirmed that the DPAPI vault intentionally
contains no persistent R12 webhook signing key. The owner verification command
therefore creates a cryptographically secure 32-byte process-local key after
restoring the disposable database settings, reports missing database variable
names without values, and removes all temporary payment variables on exit.
This avoids vault mutation and preserves existing credentials while keeping
production webhook activation fail-closed.

Implemented R12.2 files are `app/services/payment_adapter.py`,
`app/services/subscription_command_service.py`, `app/api/subscription_api.py`,
`app/schemas/subscription.py` and `tests/test_r12_subscription_commands.py`.
The service commits command identity before calling the deterministic offline
adapter, rechecks candidate/session or employer-owner/TOTP authority on replay,
uses owner → subscription → command locking, and leaves checkout success
without premium entitlement. `CREATED` commands can be explicitly marked
`UNKNOWN` for pre-execution interruption recovery; provider-requested and
ambiguous outcomes likewise require reconciliation rather than blind retry.

### R12.2 approved-scope contract (offline only)

Use the existing migration-18 `subscription_commands` table and subscription
ownership constraints; no additional migration is currently required. If
implementation discovers a schema gap, stop and submit a migration proposal
instead of changing migration 18. The likely affected boundaries are a new
provider-adapter module, checkout-command service/schemas, the existing
subscription API, route/OpenAPI contracts and focused regression tests.

R12.1 compatibility audit: `subscriptions` already stores candidate-versus-
organization ownership, audience, immutable plan/version/amount/currency/
interval snapshots, provider checkout/subscription identities, lifecycle
status and `state_version`; its partial current-owner uniqueness and composite
owner foreign keys are the database duplicate boundary. `subscription_commands`
already stores owner/actor, operation, normalized key, payload hash,
subscription/result references, command state and result version with separate
candidate and organization uniqueness indexes. `subscription_plans` is the
server-owned INR catalog. `payment_events`, `payment_event_processing` and
`payment_reconciliation` remain read-only evidence boundaries for R12.3 and
must not be mutated or treated as confirmed payment by R12.2. These columns
support the command lifecycle above without duplicating entitlement state or
adding migration 19.

The adapter is provider-neutral and deterministic. Its narrow interface is
`create_checkout_intent`, `cancel_subscription` and (only if needed by the
existing lifecycle) `resume_subscription`; it accepts server-owned INR plan
and immutable price snapshots plus one opaque idempotency reference, and
returns only sanitized provider references/status. The offline fake never
opens a network connection, stores card/UPI material or receives candidate PII.
The production adapter remains disabled.

Authorization is server-derived: candidate commands use the authenticated
candidate session and CSRF protection; employer commands derive an active
organization membership and require an active organization OWNER with recent
TOTP plus CSRF. Client user IDs, organization IDs, roles, plan audience and
price are not authority. Viewers, inactive/revoked members, cross-tenant
owners, stale sessions and ordinary administrators are denied. R12.2 does not
add refund, webhook or admin-payment routes.

Each command canonicalizes operation, owner, audience, plan/version, expected
subscription version and bounded request fields. The lock order is owner
subject (user or organization), current subscription row, then command
idempotency identity; payment evidence/reconciliation is reserved for R12.3.
No database transaction remains open across an adapter call. A short
transaction creates `CREATED`, a second marks `PROVIDER_REQUESTED`, the
adapter is called with the same opaque key, and a final short transaction
records `SUCCEEDED` or `FAILED`. A crash after the provider call leaves
`UNKNOWN`; it blocks blind retry and requires an explicit adapter lookup or
reconciliation decision. No checkout result grants premium entitlement;
R12.2 remains CLOSED/PASS, and R12.3 is the separate evidence boundary that
can record confirmed payment effects.

Exact replay requires the same authenticated actor/owner, operation,
normalized idempotency key and canonical payload hash, and rechecks current
authorization before returning the prior safe result. A changed payload,
different actor/owner, operation/key reuse, stale expected version or
conflicting terminal state returns a deterministic conflict without mutating
the subscription, command ledger or entitlement. Concurrent commands resolve
through the database uniqueness boundary to one canonical result; exact retry
does not issue a second provider call.

### R12.2 focused acceptance gate

Before any later R12 batch, owner-confirmed disposable PostgreSQL evidence must
cover: adapter determinism and no-network behavior; candidate and employer
authorization, CSRF, recent-TOTP and tenant isolation; immutable server price
snapshots; exact and changed idempotency replay; actor/owner mismatch;
concurrent checkout/cancel/resume; stale-version conflicts; lock-order and
transaction-boundary behavior; crash injection before and after each durable
command transition; `UNKNOWN` no-blind-retry handling; safe sanitized errors;
route/OpenAPI allowlists; and unchanged free applications, required
assessments, matching, R11 recommendations, credentials and recruitment.
Static checks must include Python compilation, migration hash 18/18 and
`git diff --check`; a required but unexecuted gate is BLOCKED. The retained
fixture remains untouched, and any future fixture migration requires separate
backup/approval.

### R12.3 implementation-ready boundary — signed offline webhook ledger

R12.3 offline lifecycle implementation is **PRESENT/OPEN pending owner runtime
verification** under explicit owner authorization. No live provider, webhook
secret, frontend billing or production payment activation is enabled. The
existing migration-18 schema is a compatible evidence foundation, but the
implementation must stop and submit a migration-19 proposal if exact
owner-bound reconciliation or crash recovery cannot be enforced with its
constraints. Migration 18 and all seventeen predecessor files remain
byte-for-byte immutable.

#### Event intake and immutable evidence

The only proposed route is `POST /webhooks/payment/{provider_key}`. It accepts
an exact raw body of at most 256 KiB, a bounded provider key and a versioned
signature header. The provider registry is offline-only and allowlisted. The
HTTP signature covers the exact raw bytes, key id, timestamp and canonical
`/webhooks/payment/{provider_key}` path;
verification accepts the current secret and at most one explicitly versioned
previous secret during a maximum 24-hour rotation overlap. Missing keys,
unknown providers, stale/future timestamps, malformed JSON, oversized bodies
and failed signatures return a generic sanitized error and never reach payment
mutation. Raw bodies, signatures, headers, secrets and provider error text are
never logged or stored.

Each accepted delivery inserts one immutable `payment_events` row identified
by `(provider_key, provider_event_id)`, with an allowlisted metadata digest,
provider checkout/payment/subscription identities, event kind, amount and
currency, `causal_parent_event_id`, provider revision, verification state and
server receipt/occurrence timestamps. Same identity plus the same digest is an
idempotent no-op; the same identity with a different digest is a retained
conflict and cannot produce a financial effect. Provider timestamps are
metadata only. A local monotonic ingestion sequence under the payment and
subscription locks, together with causal parent/revision checks, determines
ordering. Provider revision is compared with both the payment-local
reconciliation sequence and the maximum prior **APPLIED** revision for the
locked subscription aggregate; a new payment ID cannot reset causal history.
When `causal_parent_event_id` is supplied, the parent must belong to the same
subscription, have the immediately preceding provider revision and have an
`APPLIED` processing row. Rejected, stale and reconciliation-required parents
are not causal evidence. Gaps, ambiguous parents or conflicting revisions set
reconciliation required rather than guessing.

#### Lifecycle and financial semantics

Only a causally valid `CAPTURED` event may make a subscription eligible for a
premium entitlement. Checkout-created and authorized events never grant
access. A newer capture must match the immutable subscription owner, audience,
plan/version, amount and INR currency; duplicates are no-ops, while a mismatch
is a reconciliation conflict. Renewal extends the paid period only once for
that canonical capture identity. Expiry and `PAST_DUE` deny premium at read
time; no later stale event may reactivate a terminal subscription.

`REFUND_PARTIAL` adds to a cumulative refund total only when the total remains
within captured amount and causal order. Entitlement remains only where the
approved policy explicitly permits it and no ambiguity exists; otherwise the
subscription is reconciliation-required and premium is denied. Full refund,
reversal and confirmed chargeback are terminal financial evidence and revoke
or expire access without erasing history. Chargeback pending is fail-closed
for premium. No later capture can silently restore a revoked/charged-back
subscription; a separately valid new subscription is required.

Unknown provider payment, subscription or owner identities are retained as
verified evidence but cannot be associated to a tenant. Cross-tenant or
cross-owner composite-key mismatches become conflicts/reconciliation-required;
client-supplied owner IDs are never accepted. The mutable
`payment_event_processing` and `payment_reconciliation` rows hold operational
state only. Derived entitlement reads continue to use the subscription and
payment state; R12.3 must not add a mutable premium flag.

#### Migration-18 compatibility audit

Migration 18 already supplies immutable event identity and digest uniqueness,
partial checkout/payment/subscription identity indexes, restrictive event and
subscription foreign keys, processing states/attempt counters, cumulative INR
reconciliation totals, causal-parent and provider-revision fields, and
protected downgrade triggers. It therefore supports the evidence ledger and
basic replay boundary without rewriting R12.1/R12.2 rows. It does **not** by
itself prove a worker lease, a globally ordered local ingestion sequence, or a
composite owner-bound foreign key from `payment_reconciliation` to the
subscription owner; `last_causal_sequence` is only an aggregate field and
`payment_event_processing` has no lease/claim timestamp. R12.3 uses the
database-generated `payment_events.id` as the local monotonic ingestion order,
locks the durable processing row and owner/subscription before applying an
effect, and exposes explicit stale-processing recovery that never replays an
unknown effect. If a future worker lease or owner-bound reconciliation FK is
required beyond that boundary, implementation must stop and submit a
migration-19 proposal with exact DDL. No nullable-owner,
provider-identity, downgrade or immutable-evidence constraint may be weakened
to avoid that decision.

#### Atomic processing and recovery

Signature verification occurs before any database mutation. A worker locks the
event identity/processing row, then the subscription owner, subscription and
reconciliation identity in one documented order; it inserts immutable event
evidence, advances processing and reconciliation state, applies the legal
subscription transition and commits. No provider call occurs inside that
transaction. Duplicate delivery, stale event, malformed transition and
already-terminal state resolve to deterministic `APPLIED`, `NOOP_STALE`,
`REJECTED` or `RECONCILIATION_REQUIRED` outcomes.

Crash tests must cover before event insert, after event insert, after
`PROCESSING`, after reconciliation update and after commit. A stuck
`PROCESSING` row cannot be blindly replayed: bounded recovery marks it
reconciliation-required with an immutable reason, and an authorized offline
reconciliation command may resolve it once after rechecking current owner,
subscription and event identity. If migration 18 cannot represent a lease,
local sequence or owner-bound reconciliation FK without weakening existing
constraints, prepare migration 19 for approval rather than adding application
workarounds.

#### Required R12.3 behavioral acceptance

Before R12.3 closure, executable disposable-PostgreSQL tests must
prove signature vectors and rotation expiry; body/key limits; route allowlists;
exact duplicate and conflicting identity handling; causal gaps and out-of-
order events; capture-only entitlement; renewal idempotency; expiry,
partial/full refund, reversal and chargeback transitions; cross-tenant
association denial; concurrent delivery and reconciliation; crash recovery at
each durable boundary; no raw payment material in responses/logs/events; and
free applications, assessments, matching, recommendations, credentials and
recruitment remain unchanged. Transaction boundaries must be asserted by
behavior (adapter/worker probes and database state), never by brittle source
strings. Static gates include Python compilation, exact route/OpenAPI
contracts, migration hashes 18/18 and `git diff --check`. A required but
unexecuted gate is BLOCKED, and R12.3 cannot close without one clean aggregate
and owner confirmation.

The production boundary remains explicit: no live provider, webhook secret,
refund, chargeback, tax/invoice activation, affiliate link or monetization
release is authorized by this preflight. Legal, payment-network, consumer,
privacy, retention and account-deletion review remain separate release gates.

## Historical R12.1 ownership-boundary correction (superseded)

The expanded owner verification reached **112 passed, 1 failed and 6 warnings
in 192.29 seconds**. The remaining failure is test-only: the identity
migration suite stops at the
`20261211_01_catalog_lifecycle_evidence_integrity` historical boundary, while
its ownership set had not excluded migration-18's six subscription/payment
tables. The exact tables are `subscription_plans`, `subscriptions`,
`payment_events`, `payment_event_processing`, `payment_reconciliation` and
`subscription_commands`. Migration 18 creates and registers these tables
correctly; no immutable migration is changed.

`tests/test_identity_schema_migration.py` now derives and subtracts every
post-catalog declared migration table group (including migration 18) from its
historical ownership expectation. Current-schema ownership and
ordered/idempotent migration assertions remain strict. A repository-wide audit
found no equivalent stale-registry historical assertion; other suites use
explicit boundary helpers or per-migration ownership checks.
That checkpoint was **OPEN/BLOCKED** pending the guarded targeted PostgreSQL
rerun; the closure above supersedes it.

## Historical R12.1 focused regression correction (superseded)

The owner run reported **57 passed, 4 failed and 6 warnings**. Investigation
confirmed test-boundary and contract-label defects, not a need to change the
immutable migration: the plan assertion applied candidate `CORE_AUTH` to an
employer plan; the entitlement source test expected non-contract labels;
`upgrade_through` was not imported in the R11 migration test; and a migration-16
historical seed assertion used `upgrade_all()`, crossing both migration 17 and
18. The tests now use an audience-specific plan matrix, PostgreSQL behavioral
expiry/reconciliation checks (`EXPIRED` and `RECONCILIATION_REQUIRED`), the
explicit boundary helper and latest-schema teardown. Adjacent historical tests,
current guards/manifests, route allowlists, seed raw SQL, ORM ownership and
retained R11 boundaries were audited; no additional stale current-schema
assumptions were found.

Static evidence after correction was Python compilation PASS, migration hashes
**18/18 PASS (17 predecessors unchanged)** and `git diff --check` PASS. Local
pytest was BLOCKED because guarded `TEST_DATABASE_URL` was unavailable; no
database or retained fixture operation was performed at that checkpoint. The
later owner-confirmed run and closure above supersede its temporary pending
status.

## Historical R12.1 implementation checkpoint (superseded)

R12.1 was implemented under offline-development authorization only. Migration
`20261220_01_subscription_payment_foundation` is the single additive migration
18 and defines the six approved tables: `subscription_plans`, `subscriptions`,
`payment_events`, `payment_event_processing`, `payment_reconciliation` and
`subscription_commands`. The four server-owned INR plan rows and read-only
plans/candidate-entitlement/organization-entitlement routes are present.
Checkout, cancellation/refund commands, webhook processing, affiliate links,
provider calls and production monetization remain disabled and are explicitly
out of R12.1 scope.

Static evidence in this batch: Python compilation PASS; ORM import PASS;
immutable migration ledger/hash verification **18/18 PASS (17 predecessors
unchanged)**; and `git diff --check` PASS (existing line-ending warnings only).
Migration 18 SHA-256 is
`263acfdc3e34e6f4a5936506584bf678504c0ffa2e925aedddea6b17a2920d5f`.
Guarded PostgreSQL execution was **BLOCKED** in that process because the
required `TEST_DATABASE_URL`/DPAPI authority was unavailable. Owner runtime
was required to prove clean/repeat-safe 17-to-18 upgrade, six-table
constraints, entitlement expiry/reconciliation behavior, protected downgrade,
historical boundaries and free-workflow compatibility; the later accepted
runtime evidence closes that gate.

## Historical pre-R12.1 approval boundary (superseded)

Prepared 2026-12-20 after owner-confirmed R1–R11 closure. This is a
documentation and implementation record. R12.1 is owner-accepted CLOSED/PASS;
R12.2-R12.5 were not approved for implementation at that historical point. The
current status is recorded at the top of this document: R12.1 and R12.2 are
CLOSED/PASS, while R12.3 is PRESENT/OPEN pending guarded PostgreSQL runtime
evidence. No provider account, payment request or production monetization is
authorized. The seventeen predecessor migrations remain byte-for-byte
unchanged.

Production payment, recurring billing, affiliate links, tax/invoice issuance
and monetization stay disabled until the applicable owner, privacy, security,
operational, legal and provider gates pass. Development uses deterministic
offline adapters only; it must not contact a payment or learning provider.

## Evidence-backed repository audit

The audit used source inspection and the existing R1–R11 checkpoint evidence;
no R12 tests or database operations were run.

### Reusable foundations

- `app/models/user.py` (user identity/timestamps),
  `app/services/authentication_session_service.py` (CSRF, sessions and
  revocation) and the R1–R5 authentication/session services provide
  server-derived identity, CSRF, session revocation, security versions and
  recent-TOTP step-up controls.
- `app/models/organization.py:210` and
  `app/services/organization_authorization_service.py:99-226` provide
  legal-tenant
  identity, active membership/RBAC, tenant filtering and employer MFA
  assurance. A subscription may never infer authority from a catalog company,
  email domain or client organization ID.
- `app/models/job_application.py:20`, `app/api/content_api.py:51` and the
  R8–R10 job, application, assessment and recruitment services preserve
  candidate ownership, consent and tenant boundaries. Applications and
  employer-required assessments remain free regardless of plan.
- R11 migration
  `app/db/migrations/versions/v20261219_01_learning_catalog_credentials.py`
  and `app/services/learning_resource_policy.py` provide reviewed-resource
  identity, canonical URL quarantine and recommendation independence. The R11
  contract explicitly excludes payment state, affiliate links and commission
  events, so R12 must add only a compatible optional layer.
- `app/services/learning_recommendation_service.py:37-244`,
  `app/models/learning_progress.py:9`, `app/api/credential_api.py:25-161`,
  `app/api/admin_api.py`, and existing migration runners, immutable hash
  verification, idempotency,
  transaction locks, audit events, guarded disposable PostgreSQL, retained
  fixture procedures and sanitized browser diagnostics are the required test
  infrastructure. No new service or queue is justified.

### Missing or incomplete functionality

Repository inspection found no subscription, plan, entitlement, payment-event,
refund, provider-adapter, checkout, affiliate-link or affiliate-event model,
service or API. Existing occurrences of “premium” are policy text or tests,
not authorization state. There is no payment route to preserve. Consequently,
R12 needs one additive schema boundary and one service boundary; it must not
create a second identity, learning catalog, progress system or employer tenant
model.

### Compatibility assumptions to retain

- `LearningResource`, canonical targets, recommendation ranking, roadmap IDs,
  `learning_progress`, coding practice and mock interviews remain the only
  learning/progress systems.
- Candidate application creation and employer-required assessments cannot be
  placed behind a paid entitlement.
- Subscription state is never an input to skill matching, recommendation
  ranking, credential verification, recruitment visibility or hiring decisions.
- Existing exact route allowlists, historical migration boundaries, fixture
  password-hash contract, launcher migration ledgers and frontend accessible
  names/counts remain regression gates.

## Business and pricing hypotheses

The following are configurable hypotheses, not validated prices or promises:

| Audience | Tier | Monthly hypothesis | Annual hypothesis | Currency | Development status |
|---|---|---:|---:|---|---|
| Candidate | FREE | ₹0 | ₹0 | INR | Always available; applications and required assessments remain free |
| Candidate | PREMIUM | ₹199/month | ₹1,999/year | INR | Unvalidated, server-catalogued only |
| Employer | FREE | ₹0 | ₹0 | INR | Tenant baseline; no paid gate for legal access or safety controls |
| Employer | PREMIUM | ₹999/month | ₹9,999/year | INR | Unvalidated, server-catalogued only |

Amounts must be stored as integer minor units with an explicit ISO currency
(`INR`), interval and version. No code may infer a price from a UI label,
locale, provider response or subscription status. Taxes, discounts, trials,
proration, seat pricing, promotions and renewal terms are deferred, not part of
R12. They require a separate owner decision and external tax/provider review
before activation.

### Final free/premium feature matrix

This matrix is a product boundary, not an entitlement implementation. Every
row is server-enforced; a UI toggle never grants access. The free column keeps
the safety-critical and core product usable, while premium adds only bounded
personal or operational convenience and never a hiring advantage.

| Capability | Candidate Free | Candidate Premium | Employer Free | Employer Premium |
|---|---|---|---|---|
| Authentication, MFA, privacy, account controls | Included | Included | Included | Included |
| Resume upload/analysis, active target and skill-gap explanations | Included | Included | N/A | N/A |
| Job discovery, deterministic matching and safe source presentation | Included | Included | N/A | N/A |
| Applications and employer-required assessments | Included and never paywalled | Included and never paywalled | N/A | N/A |
| Learning roadmap, progress, coding practice and mock interviews | Included | Included, with only approved higher read limits/history | N/A | N/A |
| R11 recommendations and safe external resources | Included with a bounded page | Included with a configurable larger bounded page | N/A | N/A |
| Candidate-owned credential tracking and manual-review status | Included | Included | Not visible | Not visible |
| Legal organization onboarding, verification, membership/RBAC and MFA | N/A | N/A | Included | Included |
| Organization job drafts, verified publication and lifecycle controls | N/A | N/A | Included | Included |
| Consented applicants, human-review stages and validated interview links | N/A | N/A | Included; no automated hiring | Included; no automated hiring |
| Private operational limits/aggregate summaries | N/A | Personal convenience only; no ranking or hiring effect | Baseline bounded limits | Higher configurable limits only; no broader candidate authority |

At launch, a premium column may equal the free column. No feature may be
restricted solely to create artificial scarcity, and no paid status may alter
candidate suitability, employer eligibility, candidate visibility, credential
verification or final hiring decisions. The plan catalog stores feature keys
as server-owned configuration; it does not make unsupported capabilities appear
implemented.

## Minimal architecture

### Provider-neutral adapter

Define one interface, for example `PaymentProviderAdapter`, with offline fake
implementations for tests and a disabled production implementation boundary:

- `create_checkout_intent(subject, price_snapshot, idempotency_key)` returns an
  opaque provider reference and expiry; it never receives card, UPI or bank
  credentials.
- `cancel_subscription(provider_subscription_ref)` and
  `request_refund(provider_payment_ref, amount_minor, currency)` are explicit
  commands and are unavailable until provider approval.
- `verify_webhook(headers, raw_body)` returns a canonical, allowlisted event or
  rejects it; verification secrets stay in the deployment secret store.

The fake adapter is deterministic, records no raw payment data and can emit
duplicate, delayed, out-of-order, failed and refund events. No live SDK or
network dependency is part of R12 development.

### Migration 18 boundary (implemented for R12.1)

Migration 18 is additive and preserves all 17 predecessor hashes. The schema
implemented for R12.1 is:

1. `subscription_plans` — `id BIGSERIAL`, `public_id UUID UNIQUE`,
   `audience VARCHAR(12)`, `tier VARCHAR(12)`, `interval VARCHAR(10)`,
   `currency CHAR(3)`, `amount_minor BIGINT`, `version INTEGER`,
   `feature_keys JSONB`, `active BOOLEAN`, `effective_from TIMESTAMPTZ`,
   `effective_until TIMESTAMPTZ NULL`, created/updated timestamps. Checks
   restrict audience to `CANDIDATE|EMPLOYER`, tier to `FREE|PREMIUM`, interval
   to `MONTH|YEAR`, currency to `INR` initially, amount to non-negative
   integer, and effective ranges to ordered timestamps. A unique key covers
   `(audience, tier, interval, currency, version)`; prices are immutable once
   referenced.
2. `subscriptions` — `id BIGSERIAL`, `public_id UUID UNIQUE`, exactly one
   nullable `user_id` or `organization_id`, `plan_id`, immutable plan/price
   snapshot (`plan_version`, `currency`, `amount_minor`, `interval`),
   `status`, provider-neutral references (opaque IDs only), current period
   start/end, `cancel_at_period_end`, `state_version`, created/updated
   timestamps. Composite owner checks/FKs enforce candidate-vs-employer
   audience and one active subscription per owner/audience. No card, UPI,
   bank account, CVV, secret or raw provider payload is stored.
3. `payment_events` — append-only immutable provider/event evidence with
   `provider_key`, `provider_event_id`, optional provider checkout/payment/
   subscription IDs, canonical payload digest, event kind, causal predecessor
   or provider revision, allowlisted amount/currency, occurrence/received
   timestamps and a redacted acceptance/rejection code. Unique provider event,
   checkout, payment and subscription identities use composite keys and
   partial unique indexes for non-null values. Conflicting reuse of an event ID
   with a different digest is rejected and retained as a conflict; raw bodies,
   headers, signatures and secrets are never stored.
4. `payment_event_processing` — mutable operational state keyed one-to-one to
   `payment_events`: `UNSEEN`, `PROCESSING`, `APPLIED`, `NOOP_STALE`,
   `RECONCILIATION_REQUIRED`, `REJECTED`, bounded attempt/error code, last
   processed state version and timestamps. It is not financial evidence and may
   be retried or repaired without editing the immutable event.
5. `payment_reconciliation` — mutable per-provider-payment aggregate with
   captured, refunded and reversed integer minor totals, currency, payment
   state (`CAPTURED`, `PARTIALLY_REFUNDED`, `REFUNDED`, `REVERSED`,
   `CHARGEBACK_PENDING`, `CHARGEBACK_CONFIRMED`, `RECONCILIATION_REQUIRED`),
   last causal sequence and timestamps. Partial refunds append immutable events
   and update this row only; totals may never exceed captured amount.
6. `subscription_commands` — durable owner/actor-bound command state and
   idempotency identity with operation, normalized key, payload hash, command
   state (`CREATED`, `PROVIDER_REQUESTED`, `SUCCEEDED`, `FAILED`, `UNKNOWN`),
   result subscription/version, opaque provider reference and timestamps.
   Unique `(owner, actor, operation, idempotency_key)` plus payload hash makes
   exact retries safe; changed payloads or stale versions conflict. Commands
   are committed before an external call and reconciled afterward; no database
   transaction spans the provider call.

There is deliberately **no `subscription_entitlements` table** in migration
18. Entitlements are derived from the current subscription, immutable plan
feature keys, period, status and reconciliation state at read time. A future
review may add a materialized cache only if measured performance requires it;
that cache could never become authorization truth.

Promotions, coupons, trials, seat pricing, proration and affiliate links/events
are deferred and disabled. They are not hidden tables in migration 18. If an
affiliate program is later approved, it receives a separately reviewed
additive migration and release gate; R12 core billing must remain complete
without it. Existing R11 canonical resource URLs continue to be shown with no
affiliate attribution.

All six core tables require ORM ownership registration, exact route allowlists,
historical-boundary tests, clean 17-to-18 and repeat-safe upgrade tests,
protected downgrade, and migration hash verification. Downgrade is allowed
only for an empty/default-only R12 schema; any subscription, payment event,
processing/reconciliation state or command evidence blocks downgrade rather
than discarding history.

### Exact ownership and PostgreSQL constraints

- `subscription_plans`: `amount_minor BIGINT NOT NULL CHECK (amount_minor >=
  0)`, `version INTEGER NOT NULL CHECK (version >= 1)`, bounded enums for
  audience/tier/interval, `currency CHAR(3) NOT NULL CHECK (currency = 'INR')`,
  non-empty bounded `feature_keys`, and an immutable unique
  `(audience, tier, interval, currency, version)`. Referenced rows cannot be
  edited; a replacement price is a new version.
- `subscriptions`: `user_id BIGINT NULL REFERENCES users(id) ON DELETE
  RESTRICT`, `organization_id BIGINT NULL REFERENCES organizations(id) ON
  DELETE RESTRICT`, `plan_id BIGINT NOT NULL`, `audience VARCHAR(12) NOT NULL`,
  and a composite FK `(plan_id, audience)` to a unique plan key. A check
  requires exactly one owner and requires `audience = 'CANDIDATE'` iff
  `user_id IS NOT NULL` and `audience = 'EMPLOYER'` iff
  `organization_id IS NOT NULL`. The price/currency/interval snapshot is
  non-null and immutable after the first successful payment. Two partial unique
  indexes enforce one current subscription per owner:
  `(user_id) WHERE audience='CANDIDATE' AND status IN
  ('PENDING','ACTIVE','PAST_DUE','CANCEL_AT_PERIOD_END','RECONCILIATION_REQUIRED')`
  and the equivalent `(organization_id)` employer index. Historical terminal
  rows remain queryable. State-version and period checks require positive
  versions and `period_end > period_start`.
- `payment_events`: `provider_key`, `provider_event_id`, canonical digest,
  event kind, causal metadata, amount/currency and timestamps are NOT NULL
  where applicable; bounded body metadata has a 256 KiB pre-parse limit. Use
  unique `(provider_key, provider_event_id)` plus partial unique indexes for
  non-null `(provider_key, provider_checkout_id)`, `(provider_key,
  provider_payment_id)` and `(provider_key, provider_subscription_id)`. An
  immutable trigger rejects UPDATE/DELETE.
- `payment_event_processing` and `payment_reconciliation`: restrictive FK to
  their evidence/identity rows, one row per key, bounded attempt/error fields,
  non-negative totals, a check that refunded/reversed totals never exceed the
  captured total, and `updated_at >= created_at`. These are mutable repair
  state, not evidence.
- `subscription_commands`: restrictive composite owner FKs, actor FK to
  `users`, bounded operation/key/hash, positive result version where present,
  immutable command identity and unique `(owner, actor, operation,
  idempotency_key)`. A changed payload hash or actor/owner mismatch is a 409
  conflict; exact retries re-read current authorization before replay.

Nullable owner columns are never used with a single nullable unique constraint;
the two partial indexes above and the exactly-one-owner check close PostgreSQL
NULL uniqueness loopholes. Employer billing is organization-level: only an
active `OWNER` membership with a recent TOTP session may create, cancel or
refund an employer subscription. Other members may receive a read-only,
tenant-scoped summary according to their existing RBAC. Candidate billing is
user-level and derives identity from the authenticated session.

### Exact lifecycle, payment and terminal-state rules

The server owns two related but separate state machines. `FREE` is a derived
baseline when no current paid subscription exists; it is not a fake payment
row. A browser return, checkout creation, client callback or provider
`AUTHORIZED` event never grants premium; only the verified causal `CAPTURED`
event can do so.

**Subscription transitions**

| Current | Command/evidence | Next state | Rule |
|---|---|---|---|
| none/free | checkout command committed | `PENDING` | No entitlement; command may call the provider only after commit |
| `PENDING` | causally valid captured payment | `ACTIVE` | Exact immutable price/currency snapshot and period required |
| `PENDING` | failed/expired checkout | `EXPIRED` | No premium entitlement; retry needs a new command key |
| `ACTIVE` | valid renewal capture | `ACTIVE` | New period and state version; duplicate is a no-op |
| `ACTIVE` | payment failure | `PAST_DUE` | Premium entitlement fails closed while past due |
| `PAST_DUE` | later valid capture | `ACTIVE` | Only a newer causally related event may restore access |
| `ACTIVE`/`PAST_DUE` | authorized cancel | `CANCEL_AT_PERIOD_END` | No immediate loss; period end transitions to `EXPIRED` |
| `CANCEL_AT_PERIOD_END` | explicit approved resume before period end | `ACTIVE` | New command, current authorization and no terminal evidence |
| any non-terminal | expiry or full refund/reversal/confirmed chargeback | `EXPIRED` or `REVOKED` | No silent restoration; terminal evidence wins |
| any ambiguous/conflicting state | causal gap, identity conflict or reconciliation failure | `RECONCILIATION_REQUIRED` | Premium denied until a valid newer event/admin resolution |
| `EXPIRED`, `REVOKED` | any stale/replayed event | unchanged terminal | Terminal rows cannot be reactivated by webhook or retry |

**Payment and refund evidence**

`payment_events` records `CHECKOUT_CREATED`, `AUTHORIZED`, `CAPTURED`,
`FAILED`, `REVERSED`, `REFUND_PARTIAL`, `REFUND_FULL`,
`CHARGEBACK_PENDING` or `CHARGEBACK_CONFIRMED`. Authorization alone never
grants premium; only a causally valid `CAPTURED` event does. A partial refund
appends an immutable `REFUND_PARTIAL` event and updates the reconciliation
total. If the resulting financial state cannot be unambiguously mapped to the
current period, subscription state becomes `RECONCILIATION_REQUIRED` and
premium is denied. A full refund, reversal or confirmed chargeback is terminal
and revokes the paid entitlement. A pending chargeback does not delete history
but denies premium until resolved. Refund amounts are bounded integer minor
units and cumulative totals cannot exceed the captured amount. `REFUNDED`,
`REVERSED` and `CHARGEBACK_CONFIRMED` are terminal payment states; a later
capture or renewal with no new causal payment identity cannot overwrite them.
`CHARGEBACK_PENDING` may resolve only to confirmed or an explicitly verified
provider reversal, never directly to premium restoration.

**Causal ordering and conflicts**

Provider timestamps are metadata only. Each canonical event carries a provider
event identity, optional causal predecessor and provider revision/sequence;
the local ledger assigns a monotonic ingestion sequence under lock. An event is
applied only when its predecessor/current revision is compatible. A duplicate
identity with the same digest is an idempotent no-op; the same identity with a
different digest is a permanent conflict and cannot mutate state. Missing or
ambiguous causal information enters `RECONCILIATION_REQUIRED`, never a guessed
state. Timestamps break ties only after causal compatibility is proven.

Unknown event types, mismatched amount/currency/plan, invalid signatures,
expired periods and ambiguous ownership fail closed with bounded sanitized
rejection evidence.

Candidate mutations derive the user from the authenticated session. Employer
mutations derive the organization from an active membership, permitted role,
organization state and required recent MFA inside the transaction. Admin manual
adjustments/refunds require existing admin authorization and recent TOTP.
Entitlement reads re-check subject ownership, organization membership, current
organization state and expiry; frontend visibility is never authority.

### Authorization matrix and crash-safe commands

| Operation | Candidate | Employer member | Employer owner | Platform admin | Provider |
|---|---|---|---|---|---|
| Read public plans | Yes | Yes | Yes | Yes | No |
| Read own/tenant subscription | Own user only | Tenant summary if existing RBAC permits | Tenant summary | Audited support read | No |
| Create checkout/cancel/resume | Own session + CSRF | No | Organization owner + recent TOTP + CSRF | No ordinary user mutation | No |
| Refund/reverse/reconcile | No | No | No | Existing admin + recent TOTP | Signed event only |
| Receive webhook | No | No | No | No | Adapter signature and provider allowlist |

Session revocation, membership status, organization lifecycle and recent MFA
are rechecked while the owner row is locked. Client-supplied user IDs,
organization IDs, roles, plan prices and entitlement flags are never authority.

Checkout, cancel and refund are durable commands: validate and lock the owner,
plan/subscription and idempotency identity; commit `CREATED` before any
external call; release the transaction; call the adapter with the same opaque
idempotency key; then record `SUCCEEDED`, `FAILED` or `UNKNOWN` in a short
second transaction. A crash after the provider call leaves `UNKNOWN` and
blocks blind retry; reconciliation or an exact provider idempotent replay must
resolve it. No database transaction remains open across a provider call.
Cancellation and refund commands use the same pattern and never erase the
immutable payment evidence. Exact retries recheck current authorization and
return the prior result; changed payload, stale state or a different actor
conflicts without creating a second provider call.

### Webhook limits and secret rotation

The payment route rejects a body above **256 KiB** before parsing, requires a
bounded provider key and event ID, and accepts only the adapter's signed
content type. Signature verification occurs over the exact raw body using the
current deployment secret and one explicitly versioned previous secret during
rotation; the key ID must be allowlisted and rotation overlap is bounded to
24 hours. Secrets remain in the existing protected environment/vault and are
never persisted or logged. A 5-minute clock-skew window is used only as a
replay guard; causal metadata, not timestamps, orders events. Replayed IDs,
conflicting digests, malformed JSON, unknown providers and oversized bodies
return a generic sanitized rejection code and no body details. Processing is
bounded to one event per transaction with a short lock and a durable retry
state; no webhook request waits on an external provider call.

### Proposed API contract

All responses are explicit allowlists and omit provider secrets, raw payloads,
payment instruments and unrelated users/tenants:

- `GET /subscriptions/plans` — returns active server-owned plan snapshots,
  audience, tier, interval, currency, amount, feature labels and disclosure;
  no client price is accepted.
- `GET /subscriptions/me` — candidate-owned current subscription and
  entitlement summary; no user ID parameter.
- `GET /organizations/{organization_id}/subscription` — tenant-scoped read,
  requiring active membership; organization ID is checked against session
  membership, not trusted from the client.
- `POST /subscriptions/checkout` — candidate or authorized employer actor,
  plan public ID plus payload-bound idempotency key; provider is disabled in
  development and the fake adapter is the only test implementation.
- `POST /subscriptions/{public_id}/cancel` and optional approved resume route —
  owner/authorized member only, idempotent, rechecks authorization on replay.
- `POST /webhooks/payment/{provider_key}` — provider signature verification
  before parsing/transaction; returns only a safe acceptance/rejection code.
- `POST /admin/subscriptions/{public_id}/refund` — admin recent-TOTP,
  allowlisted reason and amount; no raw provider data in the response.

Request contracts are bounded and server-authoritative:

- Checkout body: `{plan_public_id, expected_version?, idempotency_key}`;
  response `202 {command_public_id, subscription_public_id?, state}`. The
  server looks up the current plan and amount; client amount/currency,
  provider IDs and owner IDs are rejected.
- Cancel/resume body: `{expected_state_version, idempotency_key}`;
  response `200 {subscription_public_id, state, state_version,
  period_end}`. A stale version is `409`; exact replay is the same allowlisted
  response after authorization recheck.
- Candidate subscription read: `200 {audience, tier, state, features,
  period_start, period_end, cancel_at_period_end}`. Employer reads add only the
  organization public ID already authorized by membership. No provider
  references, payment events or other tenants are returned.
- Webhook response: `202 {accepted: true, event_state}` only after signature,
  identity and schema checks; malformed, replayed or conflicting input returns
  a generic `400/409` code with no body details.
- Refund body: `{amount_minor, currency, expected_state_version,
  idempotency_key, reason_code}`; response contains command and resulting
  subscription state only. Amount/currency are checked against immutable
  captured totals and cannot be client-authoritative.

Affiliate links are disabled in R12; any future approved link must be a
separate allowlisted resource field or reviewed redirect route, never a
payment endpoint. Existing application, assessment, recommendation,
credential and recruitment routes remain backward compatible and must not
acquire hidden premium checks.

## Security, privacy and abuse controls

- Use integer money, immutable price snapshots, explicit currency and bounded
  feature keys; never use floating-point arithmetic or client totals.
- Verify webhook signatures with the provider adapter before trusting any
  field. Bind event IDs to provider, reject replayed IDs, compare canonical
  payload digests, and process state/event/audit atomically.
- Use a consistent lock order: authenticated owner subject (user or
  organization), subscription, command idempotency row, then payment evidence
  and mutable reconciliation rows. Derived entitlement evaluation reads the
  locked subscription/plan state; it is not a separately mutable authority.
  Membership/session revocation and MFA checks occur while the owner/
  organization lock is held. Unique constraints are the final concurrent-
  duplicate boundary.
- Exact command retries return the prior safe result after authorization and
  current-state checks. A changed payload, stale version, different actor or
  different owner gets a conflict; no event, entitlement or audit row changes.
- Stale/out-of-order provider events cannot reactivate an expired, canceled or
  refunded subscription. Unknown provider events are rejected or quarantined,
  never guessed.
- Never store raw card details, UPI credentials, CVV, bank data, provider
  secrets, webhook headers/signatures or unredacted provider bodies. Logs,
  diagnostics, browser artifacts and immutable events contain IDs, hashes,
  allowlisted state, amount/currency and timestamps only.
- Paid status never authorizes employer access, changes candidate matching,
  recommendation rank, credential review, assessment scores, job applications,
  recruitment stages or hiring outcomes. Premium controls only explicitly
  approved product conveniences and fail closed on ambiguity.
- Affiliate functionality is disabled in R12. If separately approved later,
  destinations must reuse R11's local HTTPS host/path allowlist and
  canonicalization, show an external/affiliate disclosure, preserve an eligible
  free alternative and use only aggregate non-identifying events. No PII may
  be sent to a learning provider, and syntactic validation cannot prove a
  remote destination benign.
- Rate-limit checkout and webhook processing through existing PostgreSQL
  controls; bound plan lists, event sizes, command keys and pagination. Unknown
  promotion/coupon/trial input is rejected because those features are deferred.
- Frontend clears subscription/checkout state on logout, account change,
  tenant switch, authorization loss and unmount; it never persists payment or
  evidence data in local/session storage. Accessible labels, focus/error
  states, keyboard controls, contrast and dialog isolation are regression
  requirements.

### Retention, deletion and R13 handoff

R12 retains only the minimum financial evidence needed for reconciliation,
disputes and approved accounting: opaque provider identities, plan/price
snapshot, integer amount/currency, state, causal/event digests, actor/owner
binding, reason codes and timestamps. It never retains raw instruments,
provider secrets, raw webhook bodies, personal click data or unnecessary
payment metadata. The exact statutory/provider retention period must be
approved externally before production activation.

Candidate account deletion must stop new commands, revoke current premium
access, remove direct PII from mutable subscription/command state where policy
allows, and retain a pseudonymized immutable financial reference when a legal
or dispute obligation requires it. Organization closure or membership removal
must stop employer financial mutations, end or reconcile the organization
subscription according to the approved policy, and preserve the immutable
evidence needed for accounting and disputes. Parent rows use restrictive FKs;
R13 must choose a documented anonymization-versus-retention procedure before
allowing physical deletion. R12 does not silently cascade away payment history,
does not implement account deletion, and does not claim a legal retention
period.

## Compliance and policy questions requiring external verification

Before production activation, owner-approved counsel and provider review must
verify (without assumptions about current law or provider policy): Indian
recurring-payment/e-mandate and payment-aggregator requirements; GST/tax
registration, tax collection and invoice/credit-note rules; consumer
disclosure, cancellation, refund and dispute obligations; privacy/DPDP
retention, cross-border transfer and deletion treatment; provider terms,
settlement, chargeback and webhook guarantees; employer invoicing/seat and
organization authorization; affiliate disclosure, advertising and tax rules;
currency/FX handling for non-INR users; data residency, incident response and
backup retention. No current legal or provider requirement is asserted here.

## Ordered implementation batches

### R12.1 — Policy, plan catalog and entitlement identity

Owner approves price hypotheses, audiences, feature matrix, currency, interval,
organization-level employer billing, refund/cancellation policy and migration
18 boundary. Implement only the server-owned plan catalog, subject-bound
subscription identity and derived entitlement read boundary under the owner's
offline R12.1 authorization.

Acceptance: exact DDL/ORM ownership, candidate/org composite constraints,
server price snapshots, free baseline, protected downgrade, clean/repeat-safe
17-to-18 upgrade, historical boundary, 17 predecessor hashes exact and no
application or assessment paywall.

The owner has approved (a) this six-table migration-18 boundary and
derived-entitlement decision; (b) the four configurable INR plan rows and
feature matrix; (c) organization-owner/recent-TOTP billing authority; (d)
terminal/refund/chargeback semantics; and (e) the offline-only provider
boundary. Its focused gate must pass schema/ORM ownership and route
contracts, plan/price normalization, nullable-owner and composite-FK
PostgreSQL constraints, concurrent subscription uniqueness, derived entitlement
reads, protected downgrade, historical-boundary restoration, exact 18/18 hash
verification (17 predecessor hashes unchanged), and explicit free
application/assessment compatibility. No
checkout, webhook, affiliate or production provider test may contact a network.

### R12.2 — Offline adapter and idempotent checkout commands

Add the provider-neutral interface and deterministic fake. Add checkout intent,
cancel and optional resume commands with CSRF, candidate/session or employer
owner/recent-TOTP authorization, payload-bound idempotency and crash-safe
durable command states. Promotions, coupons, trials and proration remain
rejected. Live provider code stays disabled.

Acceptance: exact retries replay safely, changed payloads/stale versions
conflict, concurrent commands produce one result, no payment material is
stored, and API route allowlists/OpenAPI contracts are exact.

### R12.3 — Signed webhook ledger and lifecycle reconciliation

Add canonical signature verification, immutable event ledger, monotonic
out-of-order handling, renewals, expiry, failure, refunds/reversals and
redacted reconciliation evidence using the fake adapter only.

Acceptance: duplicate/delayed/out-of-order/unknown/malformed/replayed events
fail closed or no-op deterministically; state and entitlement changes are
atomic; refund/failure cannot silently restore premium; no raw payload or
secret appears in logs/events.

### R12.4 — Entitlement enforcement and compatibility boundaries

Audit every candidate/employer read and mutation for explicit entitlement
checks while preserving free applications, required assessments, matching,
recommendations, credentials and hiring. Affiliate links, commission tracking
and provider redirects remain disabled; perform only a compatibility audit that
proves R11 safe-resource links cannot be repurposed as paid ranking signals.

Acceptance: cross-user/cross-tenant isolation, membership revocation and expiry
fail closed; free alternatives remain; premium/commission cannot affect ranking
or hiring; accessibility, stale-response and frontend route tests pass. No
affiliate schema or external link is enabled by this batch.

### R12.5 — Aggregate and release gate

Before the aggregate, audit the complete compatibility surface and resolve
confirmed defects in migration boundaries, exact route allowlists, launcher
ledgers, retained-fixture assumptions, OpenAPI schemas, frontend navigation/
accessibility/pagination and worker-scoped browser state. Then run
migration/hash, route, security, concurrency, privacy, frontend, browser,
backup/restore, launcher and full disposable PostgreSQL aggregates. Retained
browser migration/provisioning requires separate owner approval and must use a
new verified backup; no retained fixture is changed automatically.

Acceptance: one clean full aggregate, exact migration ledger, database
isolation, launcher lifecycle, accessibility, all R1–R11 browser workflows,
free-application/assessment proof, deterministic webhook/reconciliation proof
and explicit owner go/no-go. Production payment and affiliate activation remain
blocked until external policy gates pass.

## Regression and compatibility matrix

- Pure unit tests: money arithmetic, plan selection, status transitions,
  signature canonicalization, replay/conflict behavior, URL policy and
  affiliate disclosure.
- Disposable PostgreSQL: clean 17-to-18, repeat and concurrent migration;
  owner/tenant FKs; unique active plan/subscription; immutable event/command
  triggers; out-of-order events; protected downgrade; preservation of all R1–R11
  rows and progress; exact predecessor hashes.
- API/security: exact route allowlists, candidate/employer/admin authorization,
  recent TOTP, CSRF, cross-tenant IDs, membership revocation, expiry, refund,
  sensitive-field exclusion, no raw provider material and paid-status
  independence.
- Compatibility: applications, required assessments, matching, R11
  recommendations/credentials, employer publication/recruitment, learning
  progress/roadmap, OpenAPI and historical migration fixtures.
- Frontend/browser: free/premium plan presentation, checkout/cancel/failure and
  refund states, tenant isolation, logout/stale-response clearing, safe
  affiliate disclosure, keyboard/focus/ARIA/contrast/responsive behavior and
  no secrets in artifacts. Use synthetic offline adapter responses only;
  browser workers receive isolated account/tenant state and cannot reuse a
  terminal subscription, idempotency key or payment event from another test.
- Runner/tooling: migration ledger count/version, exact route registration,
  retained fixture backup/restore, PowerShell 5.1 parsing, launcher shutdown,
  readiness, exit-code propagation and sanitized diagnostics.

### Preventive compatibility audit required before each batch

- Historical migration tests must use the explicit boundary helper, assert only
  the intended pre-R12 schema, and restore the latest schema in teardown;
  current-service tests use migration 18 only after it is approved.
- Synthetic users must use the shared password-hash fixture contract, never a
  literal or an allowlisted offender. R11's corrected compatibility test remains
  a mandatory regression.
- Exact API route allowlists and OpenAPI snapshots must add only approved R12
  routes; candidate, employer and admin authorization tests must distinguish
  read access from recent-TOTP mutation access.
- `dev_database_guard.py`, `run-e2e.ps1`, `test-all.cmd`, retained backup/
  restore/provisioning scripts and launcher restart checks must agree on the
  exact migration-17/current boundary. A retained fixture upgrade to migration
  18 requires separate owner approval and a new independently verified backup.
- Frontend contracts must audit navigation counts, accessible names/roles,
  warning/error/success contrast, dialog isolation, pagination and stale
  sensitive-response clearing. No broad locator or vacuous negative assertion
  may be used to make a payment workflow pass.

Every batch requires focused runtime evidence before the next begins. A
required but unexecuted gate is BLOCKED, never PASS. R12 closes only after one
clean full aggregate and owner confirmation.

## Exclusions, risks and unresolved owner decisions

Excluded: promotions, coupons, trials, seat pricing, proration, multiple
currencies, multiple gateways, live provider calls, payment SDK installation,
raw payment instruments, marketplace/checkout beyond an approved adapter,
automatic credential or skill verification, affiliate links/events and
commission ranking,
personal click tracking, scraping, course hosting, employer paywalls on
applications/assessments, premium hiring signals, local AI, new queues or
microservices, R13/R14 work and any unapproved migration 19.

Open decisions for later R12 batches/production: select (or continue to defer)
one provider; finalize unvalidated prices; tax/invoice/consumer policy;
provider event guarantees; and retention/deletion/account-closure treatment.
The organization billing owner, lifecycle semantics and offline-only boundary
are approved for R12.1/R12.2. R12.3 signed offline webhook processing is
present/open pending runtime verification. Promotions, coupons, trials, seat pricing, proration,
multiple currencies, multiple gateways and affiliate activation are explicitly
deferred and are not R12.1 inputs.

Risks include provider semantic drift, delayed events, ambiguous refunds,
cross-tenant billing mistakes, unsafe external redirects, tax/compliance
changes and accidental premium influence on existing workflows. These require
explicit tests and owner review, not optimistic defaults.

## Historical current-result note (superseded)

**R12.1 implementation is present but OPEN/BLOCKED pending guarded owner
PostgreSQL acceptance.** R1–R11 remain CLOSED/PASS at 78.6% completion
(11/14 high-level active batches). R12.2 and all provider/production/payment
activation remain unimplemented and require separate approval.
