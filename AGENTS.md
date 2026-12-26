# Project

## Current commercial checkpoint (2026-12-25)

Latest owner evidence: `e3_provider_free_contracts=PASS` (24 passed),
`e3_payment_runtime=PASS` (33 passed), `pytest_database_guard=PASS`, immutable
migration hashes `22/22 PASS`, dependency inventory PASS and offline npm audit
PASS. The isolated E5 gate verifies the official Gitleaks v8.30.1 Windows x64
release and reports `gitleaks=PASS`, `pip-licenses=PASS`, but
`pip_audit=FAIL findings=51` across six packages through the official OSV
endpoint. `e5_scanner_gate` therefore remains nonzero and blocked pending
security triage; no vulnerability is ignored or converted to PASS. Use
`scripts/e5_scanner_acceptance.ps1 -PrepareGitleaks -PipAuditOsvUrl
https://api.osv.dev/v1/query`; it never changes application dependencies.

E3 is **OPEN/LOCAL FOUNDATION**. The repository contains a disabled-by-default
Razorpay Test Mode adapter, bounded allowlisted payment retrieval, server-bound
Standard Checkout signature verification and raw-body webhook translation over
the existing R12/R13 payment ledger. Checkout authorization never grants
premium; a signed captured-payment webhook remains authoritative. Twelve
database-free Razorpay contracts plus the existing R12 webhook/performance
contracts pass locally. Frontend lint/build/E2E TypeScript,
R14-C release contracts, Python compilation, migration hashes 22/22 and the
current 970-test collection pass. The local gate has 12 database-free Razorpay
contracts plus the existing R12 webhook/performance contracts. No provider call,
PostgreSQL runtime, public webhook delivery or hosted staging is claimed. E4
hosted staging, E5
independent security/scanning, E6 staging performance and E7 final acceptance
remain owner/external gates. The database-independent E5 security/release
suite is locally PASS at 111 tests (known framework deprecations only).
E6 remains BLOCKED/NOT EXECUTED without an approved isolated staging target or
authenticated token, and E7 is OPEN/NOT STARTED. The bounded provider-free
performance harness is `scripts/performance_acceptance.py`; its
credential-free scenario generator is
`scripts/performance_synthetic_scenarios.py`. Offline npm auditing, isolated
license inventory and the redacted Gitleaks scan pass; pip-audit has confirmed
advisories requiring triage. The historical
unguarded `SessionLocal` incident
remains UNCONFIRMED. The independent audit prompt is
`docs/ANTIGRAVITY_SECURITY_AUDIT_PROMPT.md`.

## Current R14 completion checkpoint (2026-12-24)

R14-A, R14-B, R14-C and the local R14 aggregate are **CLOSED/PASS** on
owner-confirmed evidence: **929 tests passed, 16 warnings in 2040.34 seconds**,
the full browser workflow passed, `r14b_c_disposable_acceptance=PASS`, and all
preceding guarded acceptance phases succeeded. The separately verified
the pre-catalog immutable migration ledger remains **21/21** with all 20
predecessors unchanged; the additive catalog boundary is migration **22** and
current verification is **22/22**.
This closes the planned local engineering and disposable acceptance scope
without enabling live payments, external delivery or production deployment.

The guarded local E3 entrypoint is `scripts/e3_local_acceptance.ps1`. It
restores DPAPI before validating the disposable database, creates an ephemeral
offline webhook key, runs provider-free contracts, captures scanner status
independently, and then runs the disposable R12 payment lifecycle. A deferred
scanner is reported as `e5_scanner_gate=BLOCKED` and keeps the final exit
nonzero without preventing payment execution. The roadmap is **14/14 high-level batches complete (100% local scope)**. The
remaining release gates are external: hosted GitHub Actions execution,
staging runtime and independent security review, Python dependency
vulnerability/license scanning, and explicit production authorization for
secrets, TLS, storage, payments and operations. The 16 known Starlette
HTTP-422/413 and HTTPX TestClient compatibility warnings remain R14 maintenance
debt. The historical unguarded `SessionLocal` incident remains **UNCONFIRMED**
for database identity and mutation absence. Affiliate integration remains
excluded; learning recommendations and credential functionality remain in
scope.

The preserved E1 compatibility baseline is 949 backend tests and the preserved
pre-E3 compatibility baseline is 953; the current collection is 970 after the
Razorpay, release and bounded performance-contract additions. The browser manifest contains four tagged
E1 catalog cases, two tagged E2 employer/catalog cases and exactly 30 retained
R13 cases after the `@e1|@e2` exclusion. Owner evidence records E1 4/4 and E2
2/2 focused browser PASS, catalog contracts 17 passed, draft HTTP 201/private
persistence/reload, authenticated candidate HTTP 403, exact cleanup PASS,
retained migration-21 verification PASS and launcher restart/shutdown PASS.
Formal aggregate closure remains pending; the next owner action is exactly the
guarded command at the top of `docs/SESSION_HANDOFF.md`.

E3 now has a disabled-by-default Razorpay Test Mode foundation layered on the
existing R12/R13 payment ledger: server-owned plan mapping, bounded HTTP
adapter, raw-body HMAC webhook verification and fail-closed causal
reconciliation. Twelve database-free contracts pass locally. No sandbox provider
call, live payment, production activation or PostgreSQL runtime is claimed;
E4-E7 remain open owner/external gates. The unresolved historical unguarded
`SessionLocal` incident remains UNCONFIRMED.

The latest aggregate's two remaining recruitment failures were confirmed as a
trusted-clock propagation defect. Recruitment computed an internal operation
instant but the non-recent TOTP path discarded it, so synthetic sessions could
expire against wall time during a long run and incorrectly return 401 before
the intended non-disclosing 404. `_current_totp_context` now receives the
operation instant, and the withdrawal regression supplies its delayed instant
explicitly. No expiry, revocation, MFA, CSRF or tenant guard was weakened.
The owner must run the 43-test recruitment/session gate before the full
aggregate; local compilation, collection, migration hashes 22/22 and diff
checks pass, but PostgreSQL runtime is not claimed here.

The retained aggregate's latest blocker was an orchestration defect: DPAPI
restoration intentionally owns secrets and identities, while
`AUTH_SESSION_SECURITY_ENABLED` and `MFA_AUTHENTICATION_ENABLED` are
non-secret policy flags set only inside the launcher child. Standalone
`test-all.cmd` therefore reached the parent browser preflight without those
flags. `scripts/run-e2e.ps1` now establishes them in its isolated process
after restore, rejects conflicting inherited values, reports missing setting
names without values and restores the caller environment. Its Playwright
exclusion uses direct Node CLI transport and database-free `--list` reports
exactly 30 retained scenarios. The focused orchestration contract, PowerShell
parse, compilation, migration hashes 22/22 and 963-test collection pass;
owner runtime aggregate evidence is still required.
The retained safety contract also had one obsolete `candidateAccessToken`
expectation after E2 moved to the role-bound worker-memory session helper; it
now checks `candidateSession` with `authenticatedRequestHeaders`. All twelve
independent retained-safety contracts pass locally.

The latest aggregate attempt exposed a shared profile-isolation defect rather
than an application authorization regression: browser-only
`AUTH_SESSION_SECURITY_ENABLED` and `MFA_AUTHENTICATION_ENABLED` values were
inherited by backend pytest. `scripts/run-e2e.ps1` now clears only those two
non-secret flags in `Enter-BackendRegressionProfile` immediately before the
pytest subprocess; `tests/conftest.py` remains the owner of the intentional
test session-security policy and MFA stays opt-in. The fresh-process runner
probe, all twelve retained safety contracts and three corrected runner
contracts pass locally. PostgreSQL and aggregate runtime evidence is still
required; do not infer closure from these checks.

The role/skill catalog foundation is now implemented locally as an additive
migration-22 boundary (`20261225_01_role_skill_catalog`, SHA-256
`7ad9ea255249f5b6ab1bc6d2c9934a7db45c28d0e96989713be490ae2e509224`). The 21
predecessor files and hashes remain unchanged. It provides stable occupation
and skill identities, aliases, source-backed relationships, import evidence,
offline validation and authenticated bounded reads. ESCO v1.2.1 and O*NET 31.1
are the only importable profiles; Indian NCO-2015, NOS, NCVET/NQR KaushalVerse
and NCS resources are explicit reference-only profiles pending verified
redistribution permission and machine-readable releases. The bounded offline
archive converter preserves archive and package SHA-256 provenance. E1 owner
import acceptance is **PASS**: fourteen database-independent and four
PostgreSQL contracts passed, both archives were imported and replayed
idempotently, and disposable-database counts were verified. ESCO is at
`D:\project\ESCO dataset - v1.2.1 - classification - en - csv.zip` with
SHA-256 `f9761b0b52be1828b38a3e5e0ae59a93a7b0ce358bc800f52f57a8b002adeb3e`;
O*NET is at `D:\project\db_31_1_csv.zip` with SHA-256
`34cc83255d3b112094f404470b2b122dee955261c56fed4a5fc7271ec3edb9cf`.
The owner-confirmed counts are ESCO 3,039 occupations, 13,939 skills, 114,080
aliases and 126,051 relationships, and O*NET 1,016 occupations, 254 skills,
30,675 aliases and 121,884 relationships. Migration hashes are 22/22 with 21
predecessors unchanged. No retained fixture or main database was accessed;
live production activation remains disabled.

The E1 catalog browser correction is source- and contract-validated: role
selection persists the newly generated roadmap after server target
reconciliation, preventing `/roadmap` from falling through to the empty state;
the focused E1 runner executes all four independent scenarios before returning
failure. Owner runtime evidence is still required before E1 closure.
The current E1 wrapper also runs a fresh-process, database-free provisioning
preflight before creating its unique database. It restores the approved
process-scoped development/MFA boundary required by synthetic enrollment,
reports missing setting names without values, and restores the caller's
environment during cleanup. The latest browser attempt additionally exposed
two orchestration defects: DPAPI restore saw the unique E1 database as a
conflict and its nonzero exit was not checked, while the isolated auth
namespace still hard-coded the retained R7 database and rejected the valid E1
catalog database with HTTP 403. `run-e2e.ps1` and `dev-launcher.ps1` now clear
only the three dynamic E1 database bindings during restore, fail closed on
vault errors, rebind and validate the exact unique identity, and set the
explicit E1 profile. The auth namespace admits only the nonce-qualified E1
catalog identity under that profile, preserving all loopback, role,
passwordless, development and namespace checks. Automated startup suppresses
browser auto-open. Local safety/compile/hash/collection checks pass; E1
remains open pending fresh owner runtime evidence.

The latest focused E1 browser run exposed two contract-only failures. Career
GPS intentionally renders the selected occupation in an accessible `Active
target` section, not a literal `Target:` label; the component and test now use
that server-owned contract. The catalog error test now scopes its alert to the
`Role catalog` region, preserving the global email-verification disclosure,
and exercises Retry through empty and populated responses. Local frontend
lint/build/E2E TypeScript, catalog/profile contracts, four-test collection,
compilation, PowerShell parsing, migration hashes 22/22 and diff checks pass.
E1 remains OPEN until the guarded owner runtime command succeeds.

The latest E1 browser correction names all twelve Career GPS determinate
progress indicators with their actual metric and percentage. Catalog failures
now pass through bounded status-aware normalization instead of exposing Axios
transport text for both loading and target selection, and the focused scenario
verifies sanitized 503 Retry recovery plus progressbar names.
Frontend lint/build/E2E TypeScript, catalog/profile contracts, four-test
collection, compilation, PowerShell parsing, migration hashes 22/22 and diff
checks pass. E1 remains OPEN pending owner browser runtime.

The latest owner run failed before credential submission in the shared browser
login helper while filling the email field. The helper now waits for the
React-auth bootstrap marker and checks accessible email/password fields for
visible, enabled and editable state. On failure it reports only route,
document/bootstrap state, allowlisted request statuses, sanitized frontend
errors and elapsed time. Local gates and four-test collection pass; E1 still
requires owner browser runtime evidence.

## Historical R13 closure and R14-A preflight checkpoint (superseded, 2026-12-24)

R13.5 and aggregate R13 are **CLOSED/PASS** on owner-confirmed final
evidence: **879 backend tests passed, zero reported failures/errors, 16
warnings in 1236.20 seconds**, full browser workflow PASS and safe launcher
shutdown PASS. Disposable database isolation and immutable migration hashes
**21/21** (20 predecessors unchanged) were verified separately in the guarded
acceptance; the final summary did not repeat those markers. R13 retained
backup, independent verification, upgrade, provisioning and fixture
verification evidence is preserved. Historical failures remain below.

The active roadmap records **13/14 high-level batches completed (92.9%,
rounded to 93%)**. R14-A is **IMPLEMENTED LOCALLY; owner runtime acceptance
pending**; see `docs/R14_PRODUCTION_READINESS_PREFLIGHT.md`. The 16 warnings are
R14 maintenance debt (Starlette HTTP 422/413 and HTTPX TestClient compatibility).
The unguarded `SessionLocal` incident remains UNCONFIRMED for database identity
and mutation absence. Affiliate integration is excluded; learning
recommendations and credential functionality remain in scope.

R14 execution follows the efficiency-first/no-quality-loss policy: reuse
existing guards and services, batch related root-cause fixes, run static and
focused gates before owner runtime, preserve exact collections and security
negative tests, and request one consolidated owner action only after local
validation. Time savings never authorize skipped coverage, timeout inflation,
fixture resets or weakened migration/authorization controls.

Current R14-A local evidence is twenty-two independent Python contract passes plus
passing native/recovery/exited-service/readiness-outage contracts, Python and
PowerShell compilation/parsing, frontend lint/build/E2E TypeScript,
Docker-Compose configuration validation, diff validation and migration hashes
22/22. The owner baseline collection was 929 tests; the fourteen
archive/catalog contracts, four PostgreSQL regressions and one historical
profile regression and the E1 disposable-profile regression make the current
collection 949, subject to owner
collection verification. Full collection was not rerun locally. The
disposable runtime rehearsal
is `scripts/r14a_compose_acceptance.ps1` and has not run locally because the
default sandbox cannot access the Docker Desktop daemon. Command-scoped
read-only Docker probes succeed under explicit escalation. Its frontend Nginx
temp paths are mounted on
bounded tmpfs paths, and its failure path uses `compose ps --all` plus exact
project-labelled service exit/health state and sanitized logs.
The owner then confirmed an API startup import failure from direct script
execution; deployment now uses `python -m scripts.deploy_bootstrap` and the
same module contract is checked by a database-free preflight inside the built
image before Compose startup.
The latest owner preflight failure was a validation defect: `app` is an
intentional PEP 420 namespace package (no `app/__init__.py`). The preflight now
requires the namespace directory and validates module origins under `/srv/app`
instead of inventing a regular-package marker.
`scripts/r14a_native.ps1` returns exit codes and sanitized
stderr diagnostics without throwing before callers can inspect them;
`scripts/r14a_project_recovery.ps1` removes only exact project-labeled
containers, networks and volumes and never images. Its independent contracts
cover missing executables, native failures, missing ephemeral configuration,
partial initialization, ownership mismatch and idempotent repeated cleanup.
R14-A ownership and health inspection no longer use PowerShell-sensitive Docker
Go templates: `docker inspect` JSON is parsed from stdout, while the
`System.Diagnostics.Process` wrapper preserves Windows argument quoting and
stderr remains diagnostic-only. The rehearsal emits phase markers and sanitized project,
readiness and bounded startup-log diagnostics before label-bound cleanup. The
native/recovery contracts pass this path; Docker runtime remains owner-only.
The latest owner failure was a frontend health state observed as `starting`
after four seconds, before its configured 30-second first probe, not an
unhealthy or exited process. The centralized
`r14a_container_health.ps1` helper now uses a monotonic bounded poll derived
from each Docker healthcheck, includes sanitized probe history, and is covered
by deterministic startup, malformed-state, outage-recovery and stop-transition
contracts. Local PowerShell contract/parsing checks pass; no Docker runtime
result is claimed here.
Compose shell probes also propagate native exit codes before later readiness or
restore assertions, preserving fail-closed behavior for SQL, dump and restore
failures.
The latest owner outage run passed startup and hardening but recorded
`status=0; kind=timeout` for `/ready` during a clean PostgreSQL stop instead of
an observed 503. Source and timeout-budget analysis confirmed stale pooled
connection pre-ping as the readiness defect. `/ready` now uses a dedicated
bounded `NullPool` engine while normal application traffic keeps its existing
pool. The outage instrumentation is consolidated in
`scripts/r14a_compose_acceptance.ps1`; it requires genuine 503, independent
liveness 200 and recovery 200 before later acceptance phases. Docker execution
remains owner-only; no runtime PASS is claimed locally.

## Historical R13.5 retained-fixture preparation checkpoint (superseded, 2026-12-24)

R13.1 is **CLOSED/PASS** on owner-confirmed **72 passed, zero
failures/errors/warnings in 221.08 seconds**. The latest summary did not repeat
guard/hash markers; separately verified evidence remains
`pytest_database_guard=PASS` and immutable migration hashes **19/19** at the
R13.1 boundary, with 18 predecessors unchanged. Migration 19 SHA-256 is
`d238e229380657930063c40439fcb847eadeaa357c1d44e233700b2eb9de442b`.

R13.2 migration 20 is **CLOSED/PASS** on owner-confirmed **81 passed, zero
failures/errors/skips/warnings in 318.69 seconds**. The latest summary did not
repeat guard/hash markers; separately verified `pytest_database_guard=PASS` and
immutable migration hashes **20/20** (19 predecessors unchanged) remain the
authoritative evidence. The unguarded SessionLocal incident remains
**UNCONFIRMED** for database identity and mutation absence.
The local correction fences delayed candidate payment webhooks after privacy
revocation, records all twelve deletion disposition components, revokes
operational auth secrets and permits only default-only migration-20 downgrade.
R13.3 organization closure is **CLOSED/PASS** on owner-confirmed **88 passed,
zero reported failures, errors, skips or warnings in 400.83 seconds**. The
latest summary did not repeat guard/hash markers; none are inferred from that
count. Migration 20 remains the current schema and no migration 21 or
irreversible production closure is enabled.
Migration 20 SHA-256 is
`40627db715a695d32bb265b09860596462bee6bffc78e365252ab985b0027ca3`.

R13.4 is **CLOSED/PASS** on split owner evidence: 114 previously passing tests
and a corrected 52-test run passed in 62.88 seconds with no reported
failures, errors, skips or warnings. The latest 52-test summary did not repeat
guard/hash markers; separately verified migration hashes remain **21/21** with
all 20 predecessors unchanged. Migration 21 SHA-256 is
`78cfcd31f1f7c0b460d4477aede61472464afcd6ec7b7acf560a6cd0063ab6c8`.

R13.5 is **OPEN/STABILIZATION; consolidated owner acceptance pending**.
Affiliate integration is cancelled and excluded from future commercial scope;
existing learning recommendations and candidate credential functionality remain
in scope and unchanged.
The owner confirmed backup hashes and the archived resume manifest PASS, plus
independent `[sjsg-r13-retained] Verify PASS`, for
`%LOCALAPPDATA%\SmartJobSkillGapAnalyzer\backups\r13-m18-preupgrade-20261224-01`.
No database-guard or migration-hash markers were reported in that output, so
none are inferred. The
R13-aware migration-18-to-21 wrapper, independent backup verification,
read-only fixture verification and four tagged browser checks are implemented.
The owner has since confirmed the migration-18-to-21 upgrade, deterministic
R13 fixture provisioning/verification and focused R13 browser acceptance 4/4.
Targeted acceptance reached 10/11 before the shared notification IconButton
diagnostics and subsequent focused 4/4 PASS; the bounded Badge count is now
represented in its accessible name and the browser contract covers 0 through
99+ boundaries. Navigation also verifies the visible Avatar/profile initial.
The focused owner run subsequently passed 4/4, confirming across bounded
notification counts that the open MUI Popover intentionally hides its trigger
from the accessibility tree and Escape restores focus. The next full backend
aggregate reached 635 passed, 61 failed and 219 errors in 579.71s; browser
execution did not start. The initiating backend cluster is under correction:
failed historical teardown can leave the disposable ledger below migration 21,
after which the existing privacy dependency correctly fails closed with 503
and current-schema tests can see missing R11 tables. A guarded
`ensure_latest_disposable_schema` repair now runs around pytest tests and
requires exact disposable identity plus reset authority before rebuilding.
Synthetic-user teardowns use a guarded disposable-only helper that removes
only untouched default R13 subject rows; non-default privacy evidence refuses
cleanup and requires schema restoration instead of bypassing retention
constraints.
Two frontend contracts were stale and are now scoped to the diagnostic function
and parameterized bounded label table. R13.5 remains open pending owner
targeted verification.
The earlier focused owner run had reached 3/4: privacy, closure and reconciliation
passed, while notification acceptance failed after an HTTP 200 because the
test asserted the trigger's accessible name while the MUI Popover overlay was
open. The trigger may be intentionally aria-hidden by the modal overlay; this
mechanism was subsequently confirmed by the 4/4 owner run. The test now
validates the open overlay, closes it with Escape, checks focus restoration
and only then asserts the exact bounded trigger label. Opt-in sanitized
diagnostics record trigger visibility, aria-hidden ancestry, accessibility-tree
presence, overlay role and focus owner without DOM or response content. The
prior 27/30 aggregate and its infrastructure markers remain evidence only.
The latest owner backend attempt reached 226 passed, 14 warnings and 8 errors;
all eight errors were in the retained-fixture safety contract module before
its intended assertions ran. The confirmed cause was global schema-recovery
teardown wrapping tests that temporarily monkeypatch disposable URL/reset
authority. Those eight tests now have explicit `database_guard_contract`
ownership and a narrowly scoped `--r13-safety-contracts` mode that skips
database setup/recovery, rejects mixed selections and preserves normal
fail-closed recovery for every other test. Local execution of all eight passed
in both clean and synthetic-inherited environments (8 passed, 32 deselected),
with no database connection. The next owner action is the full aggregate
command at the top of `docs/SESSION_HANDOFF.md`; its normal `pytest -q` path
executes the eight contracts exactly once. R13.5 remains open.
For subsequent work, investigate confirmed defect families together, validate
database-independent behavior autonomously, consolidate related corrections,
and request one guarded owner acceptance only after the local gates pass.
The read-only guard profiles are explicit: R11=17, R12=18, R13.1=19,
R13.2=20 and current R13=21.

The approved additive migration 21 adds actor-bound reconciliation commands,
immutable decision events, composite owner/payment FKs and monotonic payment
processing versions. Its SHA-256 is
`78cfcd31f1f7c0b460d4477aede61472464afcd6ec7b7acf560a6cd0063ab6c8`; all 20
predecessors remain unchanged. Admin reads/actions are recent-TOTP protected,
mutations also require CSRF and exact version/idempotency checks. Typed
reconciliation and recipient-scoped notification controls are implemented.
No database, retained fixture or vault operation has run in this session.

The first owner R13.4 run reached **114 passed, 1 failed and 6 warnings**. The
failure was a historical R13.2 contract that incorrectly treated the current
registry tail as migration 20; it now targets migration 20 explicitly and
checks migration 21's ordered successor. The six warnings remain known
Starlette HTTP 422/413 deprecations and are deferred to R14 maintenance.

The earlier owner R13.3 attempt reached **86 passed and 2 failed**. Those
regression-fixture defects were corrected: replay now uses the authenticated
owner identity, and membership lookup is explicitly owner/user/role scoped
after the test inserts both OWNER and ADMIN memberships. The test also asserts
actor attribution and same-owner cross-organization token isolation. The
corrected owner run subsequently passed **88/88**; R13.3 is CLOSED/PASS.

## Historical R12 closure and R13.1 implementation checkpoint (superseded, 2026-12-21)

R12.4, R12.5 and aggregate R12 are **CLOSED/PASS** for the approved
offline/disposable scope. Owner evidence is **834 backend tests passed, zero
failures, 16 warnings in 1099.16 seconds**, plus a full browser workflow PASS.
The focused candidate browser suite passed **5/5** and the focused subscription
suite passed **3/3**. Earlier targeted evidence is **147/147**, with database
guard and immutable migration verification **18/18** (17 predecessors
unchanged). The latest aggregate summary does not repeat those guard markers;
they are recorded from the previously verified guarded runs and are not
inferred from the aggregate count.

The 16 warnings are non-blocking R14 maintenance debt, including the existing
Starlette HTTP 422/413 deprecations and HTTPX TestClient compatibility
deprecation. Dependencies are not being replaced solely to remove warnings.
The prior unguarded `SessionLocal` incident remains recorded with database
identity **UNCONFIRMED**; no independent absence-of-mutation claim is made.

Live payment activation, external providers, affiliate activation and
production monetization remain disabled. R13.1 is authorized only for offline
implementation: migration 19, durable task primitives and the in-app
notification read contract. PostgreSQL execution, retained-fixture mutation,
privacy deletion/export APIs and external delivery remain blocked pending owner
runtime approval.
The owner action in this historical section is superseded by the guarded R13.3
organization-closure command at the top of `docs/SESSION_HANDOFF.md`.

## Historical R12.4 audit checkpoint (superseded)

## R12.4 audit and retained-fixture tooling checkpoint (2026-12-22)

Owner-confirmed R12.4 compatibility evidence is **170 passed, zero
failures/errors/skips in 341.13 seconds**, with `pytest_database_guard=PASS`
and immutable migration hashes **18/18** (17 predecessors unchanged). The 11
warnings are the previously classified Starlette HTTP 422/413 deprecations and
remain R14 maintenance debt. R12.4 is still OPEN pending browser runtime.

The plan-catalog read route now uses the existing authenticated candidate/
employer session guard. Executable gate tests cover active/cancel-at-period-end
authorization, ambiguous-state denial, employer tenant context and malformed
feature keys. R12 retained-fixture tooling is prepared, not executed: it adds
an explicit migration-17-to-18 profile, independent manifest binding,
read-only deterministic subscription prerequisites, process-scoped offline
configuration and profile-bound restore. R11 remains the default profile;
production payment and retained-fixture mutation remain disabled without
separate owner approval.
The post-audit targeted compatibility collection is **176 tests**; the prior
170-test owner result remains pre-correction evidence until the new route,
gate and fixture regressions receive guarded PostgreSQL runtime verification.
Local validation after the audit passes Python compilation, PowerShell parsing,
OpenAPI import, frontend lint/build/E2E TypeScript, 26-test Playwright
collection, migration hashes and diff validation. PostgreSQL/browser runtime
has not been executed in this process.

## R12.3 compatibility result (2026-12-22)

Owner supplied final compatibility evidence of **161 passed, zero failures,
errors or skips, and 11 warnings in 340.12 seconds**, with
`pytest_database_guard=PASS` and immutable migration verification **18/18
PASS** (all 17 predecessors unchanged). The warnings are nine Starlette HTTP
422 and two HTTP 413 deprecations, recorded as R14 maintenance debt. R12.3 is
formally **CLOSED/PASS**. R12.4 offline entitlement/frontend implementation
is authorized; live providers, affiliate links, migration 19 and retained
fixture mutation remain prohibited.

Any older R12.3 OPEN/BLOCKED wording below is retained only as historical
diagnostic context and is superseded by this closure record.

R12.4 offline implementation is present but remains OPEN pending owner runtime
verification. It adds a server-derived entitlement feature gate, typed
subscription client, accessible Subscription & Billing route, stale-request
cleanup, sanitized R12 diagnostics and three real-backend browser tests. Local
lint, build, E2E TypeScript, 26-test Playwright collection, Python compilation,
migration hashes 18/18 and diff validation pass. The retained browser fixture
is intentionally migration 17, so browser execution is blocked until a
separately approved migration-18 fixture operation; no such operation was run.

## Latest R12.3 compatibility checkpoint (2026-12-21)

Owner-confirmed focused PostgreSQL verification is **39 passed, 0 failed and 7
Starlette deprecation warnings in 35.86 seconds**. This records the executable
R12.3 lifecycle gate, including replay/conflict handling, subscription-level
causal revision checks, expiry and stale-capture denial, refunds, reversals,
chargebacks, concurrency, transaction boundaries, entitlement denial and
disposable-schema isolation. The warnings are non-blocking R14 maintenance
debt (HTTP 422/413 constant renames). A further local regression adds the
causal-parent-state boundary and currently collects 40 focused tests; its
PostgreSQL runtime still requires owner verification.

The service now requires every causal parent to belong to the same aggregate,
have the immediately preceding revision and have `PaymentEventProcessing.state`
`APPLIED`. Rejected, stale or reconciliation-required evidence therefore
cannot advance the subscription revision. Legitimate refunds, reversals and
chargebacks may reference an earlier payment identity when they carry the next
applied subscription revision. Migration integrity remains **18/18 PASS** and
all 17 predecessors are byte-for-byte unchanged. R12.3 remains OPEN pending
the expanded focused run and compatibility command below; R12.4 is not
authorized.

## Historical R12.3 causal-expiry correction (superseded, 2026-12-21)

Owner focused runtime remains **38 passed, 1 failed and 7 warnings in 24.61
seconds**; the failure is a confirmed webhook defect, not a fixture assertion
issue. A delayed `CAPTURED` event with a new provider payment ID created a new
per-payment reconciliation at causal sequence zero, so revision 1 bypassed the
subscription's already-applied revision 3 and `_apply_event()` extended the
period. `app/services/payment_webhook_service.py` now compares the incoming
revision with the maximum prior immutable revision for the locked subscription
as well as the payment reconciliation sequence. Effective expiry is evaluated
through the controlled entitlement clock, and persisted `EXPIRED` state still
fails closed in `_apply_event()`. The lifecycle regression now asserts no period
extension for the delayed event and covers persisted terminal expiry. Local
runtime is blocked because `TEST_DATABASE_URL` is absent; migration hashes,
compilation and 39-test collection pass. R12.3 remains OPEN/BLOCKED pending the
guarded owner rerun.

## Historical R12.3 webhook lifecycle correction (superseded, 2026-12-21)

The latest owner disposable-PostgreSQL run reached **130 passed, 3 failed and
11 warnings in 278.44 seconds**. Migration isolation failures are resolved;
the remaining failures are now isolated to webhook behavior and one invalid
time fixture. The exact-event conflict branch was mutating an already-applied
processing row to `RECONCILIATION_REQUIRED`; that is corrected to reject the
conflicting digest without changing valid evidence. Concurrent exact deliveries
now repeat the event-id lookup after the owner/subscription lock, so the second
worker replays the committed winner while a different event reusing a payment
identity still fails with `DUPLICATE_PAYMENT_IDENTITY`. Expiry coverage now uses
an injected evaluation instant and never writes an impossible period. Local
PostgreSQL execution is unavailable here (`TEST_DATABASE_URL` absent); the
targeted owner command in the handoff is required before closure. The prior
161-test owner run did not retain a module manifest; the current four-module
R12 target is explicitly 39 tests, and collection is not runtime evidence.

## Historical R12.3/R12.4 checkpoint (superseded, 2026-12-21)

Owner reports the R12.3 offline run at **90 passed, 0 failed and 7 warnings in
127.93 seconds**, with ephemeral webhook-key configuration and migration
integrity **18/18 PASS**. The key is process-local and does not alter the DPAPI
vault. Formal R12.3 closure remains **OPEN/BLOCKED for acceptance
reconciliation** until owner evidence names the required concurrency, causal
ordering, replay/conflict, refund, reversal, chargeback, crash-recovery and
fail-closed entitlement tests. R12.4 preflight is at
`docs/R12_4_ENTITLEMENT_FRONTEND_PREFLIGHT.md`; no R12.4 implementation,
provider activation or migration 19 is authorized.

The acceptance-gap correction added
`tests/test_r12_webhook_lifecycle.py` with twelve guarded PostgreSQL behavioral
tests; the combined focused R12.1-R12.3 compatibility collection is now 39
tests. It covers capture/authorization, renewal/expiry, replay/conflicts,
mismatch and cross-tenant rejection, causal ordering, concurrency, payment failure, refunds,
reversals, chargebacks, stale recovery, immutable evidence and free-access
denial. The expanded owner manifest was previously collected at **161 tests**
and includes the
R11/R10 historical, free-workflow and fixture contracts. `app/services/subscription_service.py` was corrected so
`RECONCILIATION_REQUIRED` always returns the free entitlement even when no
reconciliation evidence row exists. PostgreSQL execution remains BLOCKED in
this process because `TEST_DATABASE_URL` is absent; do not treat collection as
runtime PASS.

The latest expanded owner attempt reported **111 passed, 13 failed, 37 errors
and 12 warnings**. The correction is test/infrastructure scoped: lifecycle
fixtures now honor monthly plan periods and the intentional 409 plan-version
contract, advance optimistic subscription versions/timestamps, use the shared
synthetic bcrypt hash, surface all worker exceptions, and rebuild only the
guarded disposable schema before and after immutable lifecycle tests. This
prevents committed payment evidence from contaminating historical downgrade
boundaries without weakening production triggers. The next owner run must use
the updated manifest/command in `docs/SESSION_HANDOFF.md`; R12.3 remains
OPEN/BLOCKED pending that runtime evidence.

## Historical R12.3 checkpoint (superseded, 2026-12-20)

R12.1 is **CLOSED/PASS** on owner-confirmed guarded disposable-PostgreSQL
evidence. The expanded run reached **112 passed, 1 failed and 6 warnings in
192.29 seconds**; the sole historical schema-ownership failure was corrected
test-only, and the final targeted regression passed **58/58 in 215.82
seconds** with `pytest_database_guard=PASS`. Immutable migration verification
passed **18/18**; all seventeen predecessors remain byte-for-byte unchanged.
Migration 18 SHA-256 is
`263acfdc3e34e6f4a5936506584bf678504c0ffa2e925aedddea6b17a2920d5f`.

The correction derives post-catalog ownership from the ordered migration
runner, so historical migration tests stop at their intended boundary while
current-schema ownership remains strict. The prior plan-audience,
entitlement-label, missing-helper-import and migration-boundary seed defects
were also corrected and covered by the accepted focused run. The retained
browser fixture remains at migration 17; migration 18 is the current disposable
schema only. R12.2 offline command implementation is now formally
**CLOSED/PASS** on owner-confirmed guarded evidence: the final corrected
regression passed **81/81 in 223.35 seconds**, with one non-blocking warning,
and migration integrity passed **18/18**. It is
provider-neutral only: candidate checkout/cancel and active verified
employer-owner checkout/cancel/reconciliation use durable
`subscription_commands`, CSRF, recent TOTP, payload-bound idempotency and
no-premium-before-confirmation semantics. No migration 19, live provider,
webhook, refund, affiliate or production activation is authorized.

The first owner R12.2 runtime reached **75 passed, 1 failed and 1 warning in
223.35 seconds** with migration hashes 18/18 PASS. The failure was a stale
format-sensitive source assertion for the pre-commit snapshot reference, not
a failed durability guarantee. The corrected contract suite now has 19
collected tests and verifies checkout/cancel adapter boundaries plus
reconciliation with SQLAlchemy-expiration protection. Reconciliation now
snapshots command ID, state and provider reference before committing UNKNOWN,
so adapter lookup cannot implicitly reopen a transaction. The final owner
rerun is accepted. R12.3 offline payment lifecycle implementation has
owner-reported zero-failure runtime evidence but remains **OPEN/BLOCKED for
acceptance reconciliation**. The signed bounded
webhook route, byte-level HMAC verification with bounded key rotation,
immutable event identity, processing/reconciliation transitions and
capture/refund/reversal/chargeback handling are implemented in
`app/services/payment_webhook_service.py` and the subscription API. Production
environments and disabled offline settings fail closed; no live provider,
migration 19, frontend billing or affiliate activation was added.
The DPAPI vault intentionally contains no persistent webhook signing key. The
guarded pytest runner now generates a cryptographically secure process-local
key and restores the environment afterward; missing database variables are
reported by name only. This preserves all existing vault credentials and keeps
R12.3 open pending disposable PostgreSQL runtime evidence.

## Historical R11 checkpoint (superseded, 2026-12-20)

R11.1 through R11.5 and aggregate R11 are **CLOSED/PASS** on owner-confirmed
guarded evidence. The full backend aggregate passed **772 tests with 9 warnings
in 1121.60 seconds**; the full browser workflow passed; the targeted PostgreSQL
regression passed **59/59**; migration integrity passed **17/17**; and retained
fixture backup, verification, upgrade, provisioning and focused R11 browser
acceptance all passed. The nine warnings are recorded as non-blocking
framework-maintenance debt. R12.2 is now CLOSED/PASS on its guarded offline
runtime; no payment/live-provider activation is authorized by this closure.
Preserve all sixteen predecessor migrations and migration 17 byte-for-byte.
Migration 17 SHA-256 is
`c4b2db4e0133ee11e040383d58aba8e329ab6b0be21cd7d286b9e17f1c5afba2`.
R12.1 is closed on the owner-confirmed evidence above. Migration 18 is
additive and all 17 predecessor hashes remain immutable. Checkout, refunds,
affiliate links, live providers and production monetization are not activated.
R12.2 offline implementation is CLOSED/PASS on the owner 81/81 guarded
regression. R12.3 signed offline webhook/evidence processing is PRESENT/OPEN
pending owner runtime verification; it adds no migration 19 and does not enable
live providers or production monetization.

Smart Job Skill Gap Analyzer is evolving into a
two-sided career development and recruitment SaaS.

Current stack:
- Python 3.12
- FastAPI
- PostgreSQL
- SQLAlchemy
- React 19
- TypeScript
- Vite
- Material UI

## Active Optimized Product Scope

The reconstructed 20-phase roadmap is retained as historical architecture and
security context. Active implementation follows
`docs/OPTIMIZED_ACTIVE_ROADMAP.md` and is organized into ten modules:

1. Central Identity & Security.
2. Resume & Skill Intelligence.
3. Smart Job Discovery.
4. Career Planning.
5. Learning & Development.
6. Career Readiness.
7. Application & Recruitment.
8. Employer Portal.
9. Subscription & Payments.
10. Administration.

Do not implement resume/cover-letter authoring, a general chatbot, integrated
untrusted code execution, learning/certification marketplaces, virtual
currency, competitive leaderboards, social login/Google OAuth, SMS OTP,
built-in video/chat, local AI, multiple AI or payment providers, microservices,
Kubernetes, Redis/Celery, a vector database, complex feature flags, WebSockets
or advanced business analytics without a future explicit scope change.

Use external learning/certification recommendations, deterministic career
intelligence, email/password plus TOTP, PostgreSQL-backed durable tasks, REST
and polling, one payment gateway, Docker Compose and the modular monolith.
Preserve dormant schema/history and existing working behavior until a separate
reviewed removal batch proves that cleanup is safe.

## Historical Delivery Checkpoint (superseded by the R13.3 checkpoint above)

- R8 is CLOSED/PASS on owner-confirmed guarded evidence: 582 Python tests, all
  13 browser tests, isolated browser upgrade/fixture verification, eleven
  immutable migrations and launcher lifecycle all pass.
- R9.1 is CLOSED/PASS on owner-confirmed guarded evidence: its 116-test focused
  set and corrected historical-boundary regression pass with database isolation.
- R9.2 is CLOSED/PASS on owner-confirmed guarded evidence: 13 tests passed with
  one non-blocking Starlette deprecation warning recorded for maintenance.
- R9.3 is CLOSED/PASS on owner-confirmed guarded evidence: 21 tests passed with
  database isolation.
- R9.4 and aggregate R9 are CLOSED/PASS on owner-confirmed evidence: 634 Python
  tests, the full browser workflow including 2/2 focused employer tests,
  retained fixture upgrade/verification, migration ledger 12/12, database
  isolation and launcher lifecycle all pass. Three non-blocking deprecation
  warnings are recorded for later maintenance.
- R10.1 organization-owned drafts and immutable versions are **CLOSED/PASS** on
  owner-confirmed guarded evidence: `pytest_database_guard=PASS`, **45 tests
  passed in 156.32 seconds**. Its thirteenth additive migration is immutable.
- R10.2 verified publication/lifecycle control is **CLOSED/PASS** on owner-
  confirmed guarded evidence: **74/74 across two runs** (73 in the corrected
  aggregate plus the final corrected test in 1.57 seconds), database isolation
  PASS and exact migration ledger 14/14. Non-blocking deprecation warnings are
  recorded for future framework maintenance.
- R10.3 consented candidate submission is **CLOSED/PASS** on owner-confirmed
  guarded evidence: database isolation PASS, 19/19 focused tests and **674/674
  aggregate tests across two runs** (673 aggregate passes plus the corrected
  10/10 historical-boundary module in 45.27 seconds). This is explicitly
  split-run acceptance, not a claim of one clean aggregate run.
- R10.4 tenant recruitment and human-review stages are **CLOSED/PASS** on
  owner-confirmed guarded evidence: **52/52 tests passed with 5 non-blocking
  deprecation warnings in 168.89 seconds**. Static/import checks, exact
  52-test collection, database isolation, the 16-version guard contracts and
  migration ledger **16/16** pass.
- R10.5 and aggregate R10 are **CLOSED/PASS** on owner-confirmed clean
  `test-all.cmd` evidence: **713 Python tests passed, 9 non-blocking warnings
  in 891.53 seconds**, with the full 18-test browser workflow PASS. Previously
  verified retained-fixture backup/restore/upgrade/provisioning, launcher
  lifecycle, database isolation, focused authorization/recruitment checks and
  migration ledger **16/16** remain part of the acceptance record. No
  production recruitment or live provider integration is enabled.
- R11.1-R11.5 and aggregate R11 are **CLOSED/PASS** on owner-confirmed
  evidence: 772 full-backend passes with 9 warnings, 59/59 targeted PostgreSQL
  regressions, full browser workflow PASS, migration ledger 17/17, retained
  fixture lifecycle PASS and focused R11 browser acceptance PASS. Historical
  boundary corrections use explicit migration helpers and synthetic identities
  use the shared bcrypt fixture hash. R12 subscription/payment planning is the
  next authorized task.
- Preserve all sixteen migration files and hashes. Migration 16 hashes to
  `9cadd3b527c467c2daebe1d535e0f6d50cb0dd094680458b116f0a1c170e1805`.

## Source of Truth

Read relevant documentation under docs/ before
implementing a task.

Inspect the actual source code before assuming
that documented features are implemented.

## Continuity Checkpoints

- Update `docs/PROJECT_STATE.md` and `docs/SESSION_HANDOFF.md` after each
  batch, before ending a session, and before major context compaction when
  possible.
- Keep both checkpoint files concise.
- On resuming, read both files instead of repeating previous audits,
  implementations or successful tests.

## Efficiency-first, no-quality-loss workflow

- Read the current checkpoint and affected source once, then batch related
  audits and corrections before requesting owner runtime work.
- Prefer the smallest evidence-backed change and reuse existing services,
  fixtures, migration helpers and guarded commands; do not repeat successful
  gates without a relevant change.
- Record exact collection counts, executed versus inspected checks and every
  blocker in the checkpoints after each batch. A collection result is not a
  runtime result.
- Use executable behavioral tests for authorization, transactions,
  concurrency, persistence and accessibility. Replace brittle source-string
  contracts when a safe behavioral assertion is available.
- Keep expensive owner operations sequential: static/collection gates first,
  focused disposable-PostgreSQL verification next, focused browser execution
  next, and one clean aggregate only after its prerequisites pass.
- Preserve security and quality while saving work: no skipped tests, timeout
  inflation, arbitrary sleeps, speculative refactors, fixture resets or
  repeated database/browser operations without explicit evidence.

## Development Rules

- Implement only the approved task.
- Prioritize comprehensive root-cause analysis.
- Anticipate related failures before returning a correction.
- Batch related fixes to minimize owner interactions and Codex usage.
- Prefer actual runtime evidence over static validation.
- Provide concise results and minimal executable owner commands.
- Never fabricate verification results.
- Preserve existing working functionality.
- Preserve existing uncommitted user changes.
- Avoid unrelated refactoring.
- Reuse existing modules and services.
- Maintain strict TypeScript compatibility.
- Preserve API compatibility where security permits.
- Keep the modular monolith architecture unless
  a separate service is explicitly approved.
- Do not introduce unnecessary dependencies.
- Do not introduce paid services without approval.

## Security Rules

- Never expose or log secret values.
- Never commit environment files or credentials.
- Windows development and E2E secrets must use the repository's current-user
  DPAPI bootstrap outside the repository. Launchers restore only their scoped
  child-process environment; never add plaintext cross-session secret files.
- Never silently generate or replace a missing MFA encryption key. Treat loss
  of the original keyring as BLOCKED and preserve encrypted factors and audit
  history for an owner-approved recovery decision.
- Enforce authentication and authorization
  on the backend.
- Enforce user ownership and tenant isolation.
- Validate all untrusted inputs.
- Never execute untrusted code in the main backend.
- Keep unsafe execution features disabled.
- The host-subprocess development runner is trusted-code-only, loopback-only,
  disabled by default and prohibited in production. Genuine isolation is
  deferred to its approved future phase.
- Do not trust client-supplied assessment scores,
  subscription status, XP or progress.
- Never automatically promote unknown skill terms
  into the global taxonomy without validation.

## Database Rules

- Preserve existing user data.
- Use controlled, versioned schema migrations.
- Do not execute destructive database operations.
- Never test against production databases.
- Use disposable databases for integration tests.
- Enforce database constraints where appropriate.
- Consider concurrency and transaction safety.

## AI Rules

- Cloud-hosted inference only.
- No local language or embedding models.
- No model downloads.
- No Ollama or local GPU inference.
- No paid AI providers without explicit approval.
- Use provider-independent AI interfaces.
- Respect provider quotas and privacy policies.
- Core application features must work without AI.

## Business Rules

- Candidate Free plan: INR 0.
- Candidate Pro plan: INR 199/month.
- Proposed registration-day offer:
  50% off the first month.
- Applying for jobs must remain free.
- Employer-required assessments must remain free
  for candidates.
- Paid status must never influence hiring suitability.
- Employer pricing is configurable.
- Hiring decisions require human review.

## Intellectual Property and Licensing Rules

- Treat the application, source code, architecture, algorithms and business
  rules as confidential, privately owned proprietary material intended for
  future commercial use.
- Do not publish, distribute, disclose or copy proprietary source code without
  explicit owner authorization. Never change repository visibility or publish
  the repository automatically.
- Do not add an open-source or other application license, or modify existing
  licensing terms, without explicit owner authorization.
- Respect existing third-party licenses and granted rights. Preserve required
  copyright notices, license texts and attributions.
- Before adding a dependency, dataset, image, font, API, job-listing source or
  other third-party material, verify that its use is authorized and its license
  is commercially compatible. Prefer minimal licensing obligations.
- Flag GPL, AGPL, SSPL, custom, unknown and commercial licenses for explicit
  owner review before use. Do not copy code from external repositories or
  commercial products unless its use is explicitly authorized and compliant.
- Keep proprietary matching logic, algorithms and business rules on the backend
  where practical. Never expose credentials, confidential architecture or
  sensitive business information.
- Maintain dependency inventories and third-party notices, and record material
  intellectual-property or licensing risks during implementation reviews.
- A complete copyright and licensing audit is a mandatory pre-commercial-launch
  gate. Never claim this gate has passed without documented evidence.

## Learning and Certification Marketplace Rules

- Learning Marketplace and Certification Marketplace are excluded from the
  active optimized scope. Historical roadmap phases 19 and 20 are reference
  only and must not be implemented without a future explicit scope change.
- Use only approved provider APIs, feeds and affiliate links; affiliate
  approval is required before enabling commission-generating links.
- Rank organic learning recommendations by candidate relevance, never by
  affiliate commission, and include relevant free alternatives.
- Clearly disclose affiliate relationships and never claim unconfirmed
  partnerships, accreditation or guaranteed employment.
- Preserve provider identity and provenance. Deduplicate courses,
  credentials and affiliate events using canonical identifiers,
  constraints, transactions and idempotency.
- Track clicks, confirmed conversions, refunds and approved commissions
  without collecting unnecessary personal information.
- Allow only reviewed external destinations and prevent malicious or
  unauthorized redirects.
- Distinguish course-completion certificates, professional certifications,
  academic credentials and practical skill verification.
- Course purchase or completion alone must never award a verified skill.
- Keep recommendations deterministic where practical, reuse existing
  learning and roadmap modules, and add no paid infrastructure,
  unnecessary microservices or local AI inference.
- Active scope provides reviewed external course/certification recommendations
  and minimal user-owned credential tracking, not catalog commerce, checkout,
  commission ranking or marketplace event ledgers.

## Testing Rules

- Add regression tests for bug fixes.
- Test new business logic.
- Verify security-sensitive ownership boundaries.
- Run relevant existing tests.
- Run frontend typecheck, lint and build
  when frontend changes are made.
- Report tests that were not executed.
- Never claim untested behavior is verified.
- Classify mandatory gates as PASS, FAIL, BLOCKED or NOT APPLICABLE; an
  unexecuted required check is not PASS.
- For browser-visible roadmap changes, run the reusable Playwright smoke or
  full suite as appropriate. Keep it at one worker, reuse an installed Edge or
  Chrome executable, and do not download browsers unless separately approved.
- Keep E2E fixture data in the guarded `sjsg_e2e_r7_isolated` browser database and run
  destructive pytest initialization only against a separately verified
  `sjsg_pytest_*` database. Never use either database as a fallback for the
  other.
- Browser reports, traces and screenshots must not contain credentials, MFA
  material or readiness tokens. Retain human checks only for screen-reader and
  visual-usability judgments that automation cannot establish.

## Git Rules

- Inspect Git status before modifying files.
- Never reset, clean or discard user changes.
- Do not commit or push without approval.
- Keep each task small and independently reviewable.

## Completion Report

After implementation, report:

1. What changed.
2. Files changed.
3. Architecture decisions.
4. Database changes.
5. API changes.
6. Security considerations.
7. Tests executed and actual results.
8. Remaining limitations.
9. Manual actions required.
10. Recommended next task.

Do not begin another phase automatically.

# Mandatory Identity Verification and Duplicate Prevention Requirements

## 1. Central Authentication

Implement one centralized identity system supporting candidate, employer and administrator portals.

The active scope supports secure email/password authentication, email
verification, forgot/reset password, session revocation, TOTP MFA and
role-based authorization. Google OAuth 2.0/OpenID Connect is excluded for now;
preserve compatible historical schema but do not implement or activate OAuth
without a future explicit scope change.

Use established authentication libraries.

If OAuth is ever re-approved, require Authorization Code flow with PKCE, state
validation, nonce validation and server-side ID-token verification.

Use stable provider issuer and subject identifiers.

Prevent duplicate accounts through secure identity linking. Never link accounts solely on an untrusted email claim.

Never grant privileged roles through public registration or OAuth profile data.

## 2. Academic Verification

Design a provider-independent academic verification interface.

Plan official DigiLocker and National Academic Depository integration, subject to requester approval, applicable terms and user consent.

Distinguish:

- Verified academic credential.
- Verified current enrollment.
- Verified completed degree.
- Self-reported educational information.
- Pending, expired, revoked or failed verification.

Never treat an old marksheet as proof of current enrollment.

Provide legitimate manual and university-confirmed verification alternatives.

Never generate false verified badges.

Do not collect unnecessary Aadhaar numbers, government login credentials or OTPs.

Do not transmit verification documents to AI services.

## 3. Employer Verification

Require organization verification before enabling employer job publishing or recruitment access.

Design support for EntityLocker, MCA, GSTIN, LLPIN, CIN and Udyam verification where applicable.

Confirm recruiter authorization independently of company existence.

Require individual recruiter accounts, organization memberships, appropriate RBAC and mandatory MFA.

Prevent duplicate organization creation using verified legal identity and reviewed entity resolution.

Do not treat shared domains or similar company names as conclusive proof of identical legal entities.

Do not scrape protected government services or bypass access restrictions.

## 4. Duplicate Prevention

Implement duplicate prevention across:

- User accounts.
- OAuth identities.
- Academic credentials.
- Organizations.
- Organization memberships.
- Job listings.
- Job applications.
- Resume uploads.
- Skills and aliases.
- Assessment questions.
- Interview bookings.
- Payment events.
- Subscription promotions.

Use database constraints, atomic transactions, idempotency, normalized identifiers and canonical records.

Preserve source provenance and legitimate historical versions.

Never automatically merge uncertain identities or delete historical data.

Ensure duplicate records do not appear in user-facing lists, analytics, recommendations or employer dashboards.

## 5. Mandatory Verification Tests

Add relevant regression tests for:

- Duplicate and concurrent registrations.
- OAuth state/nonce, invalid-provider-token, linking-takeover and callback-replay
  tests only if OAuth is re-approved and implemented.
- Duplicate academic credential claims.
- Expired or revoked verification.
- Unverified employers attempting job publication.
- Duplicate organizations.
- Cross-organization access.
- Duplicate job applications.
- Duplicate job ingestion.
- Concurrent interview bookings.
- Repeated payment webhooks.
- Repeated registration discount redemption.
- Sensitive information exposure.

Use mock verification providers and disposable PostgreSQL databases for automated testing.

Require separately approved sandbox and live-provider verification before enabling external integrations in production.

## 6. Budget and Architecture

- Initial infrastructure budget: INR 0.
- No paid verification provider without approval.
- No local AI inference.
- No unnecessary microservices.
- Reuse existing FastAPI, PostgreSQL and React services.
- Keep verification providers replaceable.
- Do not make the core application unavailable when optional verification providers are temporarily unavailable.

## 7. Release Gate

All applicable security, functional, integration, concurrency and duplicate-prevention tests must pass before the corresponding feature is released.

External integration approval, credentials and production verification are mandatory prerequisites for claiming real government-backed verification.

Mark unavailable mandatory verification as BLOCKED, not PASS.

Do not implement future-phase features prematurely.

Preserve the expanded 20-phase roadmap as historical reference and preserve all
applicable approved quality gates. Use `docs/OPTIMIZED_ACTIVE_ROADMAP.md` for
active implementation. Historical phases 19 and 20 remain excluded Learning and
Certification Marketplace concepts unless the owner explicitly changes scope.
