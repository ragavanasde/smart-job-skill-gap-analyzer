# Optimized Active Roadmap and Repository Feature Inventory

## Current commercial completion checkpoint (2026-12-25)

Owner-confirmed evidence: provider-free contracts **24 passed**, disposable
payment runtime **33 passed**, `pytest_database_guard=PASS`, migration hashes
**22/22 PASS**, dependency inventory PASS and offline npm audit PASS. The
isolated scanner venv, `pip-licenses` and redacted Gitleaks v8.30.1 scan pass;
the official OSV run reports 51 advisories across six pinned packages, so
`e5_scanner_gate` remains blocked pending triage. The manifest and staging helper are
`scripts/security_scanner_requirements.txt` and
`scripts/prepare_security_scanners.ps1`; neither changes app dependencies.

E3 is **OPEN/LOCAL FOUNDATION** with 12 database-free Razorpay contracts plus
the existing R12 webhook/performance contracts. The guarded local entrypoint
`scripts/e3_local_acceptance.ps1` separates scanner availability from
provider-free disposable payment execution. It retains server-bound checkout
signature verification, bounded payment retrieval and
raw-body webhook translation. Premium remains capture-webhook-only and live
activation is disabled. E4 Compose/Render preparation carries explicit offline
payment defaults; hosted HTTPS/webhook delivery, E5 scans/review, E6 staging
performance and E7 final acceptance remain owner/external gates. Current local
collection is 970; migration hashes remain 22/22. The next action is the one
guarded command at the top of `docs/SESSION_HANDOFF.md`.

E5 database-independent security/release validation is locally PASS at 111
tests (known framework deprecations only); offline npm auditing, isolated
license inventory and redacted Gitleaks pass, while the confirmed pip-audit
advisories and independent Antigravity review remain outstanding. E6 has a bounded provider-free harness ready in
`scripts/performance_acceptance.py` and the credential-free scenario generator
`scripts/performance_synthetic_scenarios.py` are ready, but E6 is
BLOCKED/NOT EXECUTED until an approved isolated staging target and
authenticated scenario set exist; E7 is
OPEN/NOT STARTED. The read-only audit prompt is
`docs/ANTIGRAVITY_SECURITY_AUDIT_PROMPT.md`.

## Historical R14 completion checkpoint (2026-12-24)

R14-A, R14-B, R14-C and aggregate R14 are **CLOSED/PASS** on owner-confirmed
evidence: **929 passed, 16 warnings in 2040.34 seconds**, full browser workflow
PASS, `r14b_c_disposable_acceptance=PASS`, and all preceding guarded phases
passed. Immutable migration verification remains separately recorded at
21/21 with 20 predecessors unchanged. The active roadmap is therefore
**14/14 high-level batches complete (100% local engineering/acceptance)**.

External release gates remain open: hosted CI, staging runtime and independent
security review, Python vulnerability/license scanning, and explicit production
authorization. The 16 known framework compatibility warnings remain R14
maintenance debt; the unguarded SessionLocal incident remains UNCONFIRMED.
Affiliate integration is excluded while learning recommendations and
credentials remain supported.

Next sequence: expanded role/skill catalog, smart employer job-creation
enhancements, then Razorpay sandbox integration, each behind a separate
approved preflight and with live payment activation disabled.

E1 India-first catalog import gate is **PASS** on owner-confirmed disposable
acceptance: fourteen database-independent and four PostgreSQL contracts,
initial and idempotent ESCO/O*NET imports, and actual count verification all
passed. Counts were ESCO 3,039 occupations/13,939 skills/114,080 aliases/
126,051 relationships and O*NET 1,016 occupations/254 skills/30,675 aliases/
121,884 relationships. Migration hashes are 22/22 with 21 predecessors
unchanged. Indian NCO/NOS/NCVET-NQR/NCS sources remain reference-only pending
verified machine-readable redistribution permission. E1/E2 focused acceptance
is now PASS on owner evidence (E1 4/4 and E2 2/2 browser cases, catalog
contracts 17 passed, HTTP-201 draft persistence and authenticated candidate
403). Formal aggregate closure remains open until the current 963-test backend
and
retained R13 browser compatibility gate pass. Historical guard profiles
are identity-anchored and cannot shift when a future migration is appended.
E3 is **OPEN/LOCAL FOUNDATION**: a disabled-by-default Razorpay Test Mode
adapter and raw-body webhook translator now reuse the R12/R13 command,
immutable evidence and reconciliation services. Ten database-free contracts
pass locally. Provider credentials, sandbox transactions and webhook delivery
remain owner-only; live payments are prohibited. E4 staging/deployment, E5
independent security QA, E6 bounded performance and E7 release acceptance are
not claimed until their external/runtime gates produce evidence.
The last aggregate's two recruitment failures were traced to a dropped trusted
operation clock in the non-recent TOTP authorization branch, not to a tenant or
MFA policy defect. `_current_totp_context` now receives the same internal
instant used by recruitment authorization, and the withdrawal regression uses
an explicit delayed-operation instant. Session expiry, revocation, MFA, CSRF
and tenant checks remain fail-closed. A guarded 43-test recruitment/session
gate now precedes the retained aggregate; local runtime is unavailable without
the disposable PostgreSQL authority.
The retained aggregate's latest preflight failure was process-boundary
configuration: DPAPI restores secrets and identities, but the non-secret
session-security and MFA policy flags had only been assigned in the launcher
child. `run-e2e.ps1` now establishes those flags in the isolated parent after
restore, rejects conflicting inherited values, reports missing setting names
without values and restores the caller environment. Local orchestration
contract, PowerShell parse, compilation, 963-test collection, migration
hashes 22/22 and diff checks pass; owner aggregate runtime evidence remains
pending.
An adjacent retained-safety contract was also stale after E2 moved to a
worker-memory role-bound session helper; its assertion now checks
`candidateSession` plus `authenticatedRequestHeaders` rather than a removed
token variable. All twelve independent retained-safety contracts pass locally.
The latest aggregate attempt also identified a shared execution-profile leak:
browser-only session-security and MFA values crossed into backend pytest. The
runner now clears only those two non-secret flags in an explicit backend
profile before pytest, while pytest's bootstrap retains its intentional
session-security policy and MFA remains opt-in. A fresh-process runner probe
and the three corrected runner contracts pass locally; the 963-test disposable
aggregate and retained browser runtime remain unverified.
`test-all.cmd` runs the fresh-process backend-profile probe first and stops on
its nonzero exit code.
The E1 wrapper now runs a fresh-process, database-free provisioning preflight
after process-scoped DPAPI restoration and before disposable database creation;
it requires the same MFA/session-security boundary as retained R13 provisioning
and reports missing setting names without exposing values.
The first owner browser attempt then exposed a distinct orchestration defect:
DPAPI restoration saw the unique E1 database override as a conflict and its
nonzero exit was not propagated, while the isolated auth namespace rejected
the catalog database with HTTP 403 because it was hard-coded to retained R7.
The runner/launcher now clear only the three dynamic E1 database bindings
during restore, fail closed on vault errors, rebind the exact identity, set an
explicit E1 profile, and admit only a nonce-qualified catalog identity under
that profile. Automated startup suppresses browser auto-open. Local safety,
compile, hash and 949-item collection checks pass; owner runtime remains
required for E1 closure. A later focused browser failure was traced to
`RoleCatalog` discarding the newly generated roadmap after `refreshTarget()`
invalidated the prior stored plan; the response is now persisted after
reconciliation, and the E1 runner executes all four scenarios before failing.

The remaining E1 browser assertions were corrected against the rendered
contracts. Career GPS now exposes its existing selected role through an
accessible `Active target` section, so the test proves the exact catalog
occupation survives persistence and roadmap generation instead of expecting
obsolete `Target:` text. Catalog error recovery is scoped to the `Role catalog`
region so the global email-verification disclosure remains intact; the test
drives the visible Retry action through empty and populated responses. Local
frontend and catalog/profile gates pass, while owner browser runtime remains
required for E1 closure.

The latest E1 browser correction names all Career GPS determinate indicators
with their specific metric and percentage, covering readiness, learning and
career-path progress. Catalog errors now use centralized bounded status-aware
messages instead of exposing Axios transport text for both loading and target
selection; the focused case verifies 503 sanitization, progress names and Retry
recovery through empty and populated states. Local frontend gates and E1
collection pass; owner browser runtime remains required.

The latest E1 owner failure occurred before password submission in the shared
login helper. An explicit AuthContext bootstrap marker and accessible form
actionability gate now distinguish route/bootstrap/resource failures from
credential errors, with sanitized diagnostics only. Local validation passes;
owner browser runtime remains required before E1 closure.

The role/skill catalog foundation is implemented locally as migration 22
(`20261225_01_role_skill_catalog`, SHA-256
`7ad9ea255249f5b6ab1bc6d2c9934a7db45c28d0e96989713be490ae2e509224`). All 21
predecessor hashes are preserved. The importer is offline-only and requires a
recorded source version, URI, SHA-256, licence and attribution. Owner-
authorized read-only validation of the supplied ESCO v1.2.1 and O*NET 31.1
archives and guarded PostgreSQL import passed. E2 now reuses authenticated
catalog reads, organization authorization and existing immutable job-draft /
publication services: draft JSON stores source/version provenance, reviewed
required/preferred keys and bounded custom skills, while a recent-TOTP/CSRF
suggestion endpoint returns deterministic editable content. Seventeen local
catalog/E2 contracts pass; employer/catalog disposable PostgreSQL and browser
acceptance remain pending. Live payments remain disabled.

The retained-profile transition is identity-safe: R13 verification binds to its
immutable migration-21 tuple rather than the shared current migration-22
default. The E1 wrapper can reuse the owner-confirmed four E1 catalog cases and
runs the two E2 employer/catalog cases against the unique migration-22
disposable database;
the R13 aggregate excludes both `@e1` and `@e2`, preserving its migration-21
boundary. Local profile and catalog contracts pass; owner runtime remains the
next gate.
The first E2 browser attempt exposed and corrected two integration defects:
the unique E1 MFA/identity handoff was discarded before child DPAPI restore,
and the candidate tenant probe omitted the in-memory bearer token. Each E1
browser child now imports a database-bound process handoff after restore, while
the candidate probe supplies its bearer only in worker memory and requires a
real 403. Sanitized MFA/request diagnostics are opt-in; no browser runtime
PASS is inferred locally.

The focused E2 employer scenario also had a confirmed Playwright race: its
catalog response waiter was created after the dialog-opening click, although
`openCreateEditor()` sends the request immediately. The waiter now precedes
the action and records only sanitized request/status diagnostics; the
application contract and authenticated candidate 403 remain unchanged.

The subsequent audit confirmed a production state-ordering defect rather than
a stale assertion: `EmployerJobs.saveDraft` wrote the success notice before
`loadWorkspace()` cleared notices during its server-backed refresh. The loader
now accepts a success notice and applies it only after the current-tenant
reload completes. The browser contract verifies the created response schema,
persisted ID/content/skills, private status after reload and absence from the
candidate public listing, with sanitized bounded diagnostics. Owner E2 runtime
acceptance was still required at that pre-runtime checkpoint; the focused PASS
is recorded below.

The final source audit of the E2 HTTP 401 found no production auth regression:
the employer `Page.request` persistence probe bypassed the page's in-memory
Axios bearer. Worker fixtures now expose a role-bound session only in test
memory, and all authenticated direct probes use a verified loopback origin plus
identity-checked bearer headers; the candidate denial still requires an
authenticated 403. Local frontend gates, Python compilation, catalog contracts,
963-test collection, E2 Playwright collection (2 tests), migration hashes and
diff checks pass. Owner browser runtime remains the next gate.

Focused E1/E2 owner evidence is now preserved as PASS (E1 4/4, E2 2/2,
HTTP-201 draft schema, persisted private draft, authenticated candidate 403,
22/22 migration hashes, retained R13 verification, cleanup and launcher
restart). The retained R13 aggregate initially failed before tests because the
PowerShell runner invoked `playwright.cmd` with `@e1|@e2`; CMD reparsed the
pipe and emitted the EPIPE/`e2` command error. The runner now calls
`@playwright/test/cli.js` with `node.exe`, preserving the exact exclusion. A
database-free direct-CLI list regression reports the required 30 retained
scenarios; aggregate execution remains the next gate.

### Expanded commercial sequence (planning only)

- **E1 India-first catalog** — retain ESCO/O*NET as importable global/US
  profiles; add reviewed NCO-2015, NOS, NCVET/NQR KaushalVerse and NCS
  references only after source-specific reuse permission and machine-readable
  releases are verified. No cloud provisioning or production activation.
- **E2 smart employer enhancements** — organization-scoped role selection,
  reviewed required/preferred skills and deterministic editable job drafts;
  employers cannot write the global catalog.
- **E3 Razorpay sandbox** — provider-neutral sandbox adapter and offline/
  sandbox-only payment verification; no live keys or production charges.
- **E4 cloud/domain deployment** — staging deployment, DNS/TLS and operational
  controls after eligibility and cost review.
- **E5 independent security QA** — external review of identity, tenancy,
  payments, privacy, catalog provenance and deployment boundaries.
- **E6 performance/load testing** — bounded catalog search, matching, worker and
  payment-path load tests against disposable/staging resources.
- **E7 final release acceptance** — clean aggregate, browser, staging,
  recovery, security and explicit production-authorization gates.

Oracle Always Free is the preferred staging candidate, Cloudflare the preferred
edge-protection candidate and AWS an alternative subject to verified
eligibility and cost analysis. These are planning preferences only; no cloud
resource is provisioned in E1.

## Historical R13 closure and R14 planning checkpoint (superseded, 2026-12-24)

R13.1 through R13.5 and aggregate R13 are **CLOSED/PASS**. Final owner
evidence is **879 passed, zero reported failures/errors, 16 warnings in
1236.20 seconds**, full browser workflow PASS and safe launcher shutdown PASS.
Disposable database guard and immutable migration hashes **21/21** (20
predecessors unchanged) were verified in the preceding guarded acceptance;
the final summary did not repeat those markers. Retained R13 backup,
independent verification, upgrade, provisioning and fixture-verification
evidence is preserved. Historical failures and corrections remain below.

The roadmap has **13/14 high-level batches completed (92.9%, rounded to
93%)**. R14 is the remaining production-readiness and release-closure batch
and R14-A is now **CLOSED/PASS**; the pre-acceptance record below is
historical. Its
three-batch plan is `docs/R14_PRODUCTION_READINESS_PREFLIGHT.md`. The 16 known warnings
(Starlette HTTP 422/413 and HTTPX TestClient compatibility) are R14 maintenance
debt. Affiliate integration remains excluded; learning recommendations and
credential tracking remain preserved.
The latest R14-A owner rehearsal passed all startup, hardening and bootstrap
gates but recorded a 91.123-second `status=0; kind=timeout` during PostgreSQL
outage recovery rather than a genuine HTTP 503. The confirmed cause was
readiness borrowing a stale pooled SQLAlchemy connection; readiness now uses a
dedicated bounded `NullPool` engine. The existing Compose acceptance script
contains the sequential outage/recovery instrumentation and remains the sole
next owner action; no runtime PASS is claimed locally.

## Historical R13.5 retained-fixture preparation checkpoint (superseded, 2026-12-24)

R13.1 is **CLOSED/PASS** on owner-confirmed **72 passed, zero
failures/errors/warnings in 221.08 seconds**. Separately verified evidence is
`pytest_database_guard=PASS` and immutable migration hashes **19/19** with 18
predecessors unchanged; migration 19 SHA-256 is
`d238e229380657930063c40439fcb847eadeaa357c1d44e233700b2eb9de442b`.
R13.2 migration 20 is **CLOSED/PASS** on owner-confirmed **81 passed, zero
failures/errors/skips/warnings in 318.69 seconds**. The latest summary did not
repeat guard/hash markers; separately verified `pytest_database_guard=PASS` and
immutable migration hashes **20/20** with 19 predecessors unchanged remain the
authoritative evidence. Its additive artifact, subject-fence and disposition
schema, privacy API/workers and candidate privacy page are accepted. Migration
20 SHA-256 is
`40627db715a695d32bb265b09860596462bee6bffc78e365252ab985b0027ca3` and all
19 predecessors remain unchanged. The unguarded `SessionLocal` incident
remains database identity **UNCONFIRMED**. R13.3 organization closure is
**CLOSED/PASS** on owner-confirmed **88 passed, zero reported
failures/errors/skips/warnings in 400.83 seconds**. The latest summary did not
repeat guard/hash markers, so none are inferred from the count. R13.4 is
**CLOSED/PASS** on split owner evidence: 114 previously passing tests and a
corrected 52-test run passed in 62.88 seconds with no reported failures,
errors, skips or warnings. These are separate runs, not a fabricated 166-test
aggregate. The latest summary omitted guard/hash markers; separately verified
integrity remains migration hashes **21/21** with 20 predecessors unchanged.
Migration
21 adds the approved actor-bound reconciliation command/event boundary and
processing-version fencing; SHA-256 is
`78cfcd31f1f7c0b460d4477aede61472464afcd6ec7b7acf560a6cd0063ab6c8`.
Typed admin reconciliation and recipient-scoped notification controls are
present. R13.5 is **OPEN/PREPARED**: migration-18-to-21 retained-fixture
wrappers and four tagged browser acceptance tests are ready for owner backup
approval. No database or retained fixture operation has run in this session.

## Historical R12 closure and R13.1 implementation checkpoint (superseded, 2026-12-21)

R12.4, R12.5 and aggregate R12 are **CLOSED/PASS** for the approved
offline/disposable scope. Owner final evidence: **834 backend tests passed,
zero failures and 16 warnings in 1099.16 seconds**, full browser workflow PASS,
candidate browser **5/5**, subscription browser **3/3**, and prior targeted
regression **147/147 PASS**. Earlier guarded evidence records database guard
PASS and immutable migration hashes **18/18** with 17 predecessors unchanged;
the latest aggregate summary does not add a new guard marker. Warnings are
non-blocking R14 debt, including Starlette HTTP 422/413 and HTTPX TestClient
compatibility deprecations.

The unguarded `SessionLocal` incident remains documented with database identity
**UNCONFIRMED** and no independent no-mutation conclusion. Live payments,
external providers, affiliate activation and production monetization remain
disabled.

R13.1 and R13.2 are **CLOSED/PASS** on owner-confirmed offline/disposable
evidence. R13.3 is the active offline batch; external delivery and irreversible
production deletion remain out of scope.
All subsequent R12 entries are historical evidence superseded by this gate.

## Historical R12.4 acceptance-audit checkpoint (superseded, 2026-12-22)

Owner-confirmed offline compatibility passed **170/170** with zero
failures/errors/skips in 341.13 seconds; database guard PASS and migration
hashes 18/18 (17 predecessors unchanged). The 11 Starlette 422/413 warnings
remain R14 maintenance debt. R12.4 stays OPEN for browser runtime. Its plan
catalog now requires an authenticated read, central server entitlement tests
are executable, and an explicit migration-17-to-18 retained-fixture profile
is prepared but not executed.
The post-audit targeted compatibility collection is **176 tests** and awaits
owner PostgreSQL execution for the six new gate/route/fixture regressions.

## R12.3 compatibility closure gate (2026-12-22)

Owner final compatibility evidence is **161 passed, 0 failed, 0 errors, 0
skipped and 11 warnings in 340.12 seconds**, with explicit
`pytest_database_guard=PASS` and immutable migration hashes **18/18**; all
predecessors remain unchanged. R12.3 is **CLOSED/PASS**. The warnings are nine
HTTP 422 and two HTTP 413 Starlette deprecations recorded as R14 maintenance
debt. R12.4 offline implementation is the active batch.

Older R12.3 OPEN/BLOCKED and R12.4 preflight-only entries below are historical
context and are superseded by this current gate.

## R12.3 focused acceptance checkpoint (2026-12-21)

Owner-confirmed disposable PostgreSQL runtime: **39 passed, 0 failed and 7
Starlette deprecation warnings in 35.86 seconds**. The focused lifecycle gate
covers causal revision, replay/conflict, adverse financial events,
concurrency, expiry, entitlement denial and transaction isolation. A new
causal-parent `APPLIED`-state regression is collected locally (40 focused
tests) and awaits owner execution; the compatibility manifest currently
collects 161 tests. R12.3 remains OPEN and R12.4 is still preflight-only.

## Purpose and authority

This document is the active implementation plan after the owner-approved scope
optimization. `MASTER_ROADMAP.md` preserves the reconstructed 20-phase roadmap
as historical context; historical phases do not authorize or require excluded
features.

This document began as the documentation-only scope audit and now also records
approved batch progress. Each completed batch retains its own runtime and
database evidence; roadmap approval alone never establishes implementation.

## Preserved progress and baseline

### R11 current checkpoint (2026-12-20)

R11.1-R11.5 and aggregate R11 are **CLOSED/PASS** on owner-confirmed guarded
evidence: 772 backend tests passed with 9 warnings in 1121.60 seconds, the full
browser workflow passed, targeted PostgreSQL regression passed 59/59, migration
integrity passed 17/17, and retained-fixture backup/verification/upgrade/
provisioning plus focused R11 browser acceptance passed. The nine warnings are
non-blocking framework-maintenance debt. R12.1 is CLOSED/PASS on owner-
confirmed guarded evidence; R12.2 offline command implementation is
**CLOSED/PASS** on owner-confirmed guarded evidence (**81/81 passed in
223.35 seconds**, one non-blocking warning, migration ledger 18/18). The implementation is
limited to the deterministic adapter and durable checkout/cancel/reconcile
boundary documented in `docs/R12_SUBSCRIPTION_PAYMENT_PREFLIGHT.md`.
R12.3 owner-confirmed focused verification is **39 passed, 0 failed and 7
warnings in 35.86 seconds**, with lifecycle categories covered by executable
tests. A new causal-parent-state regression is now collected (40 focused tests)
and awaits owner execution; the compatibility manifest currently collects 161
tests. R12.4 preflight is ready for review at
`docs/R12_4_ENTITLEMENT_FRONTEND_PREFLIGHT.md`. No migration 19 was added;
production providers, monetization and credential verification remain disabled.

- Phase 01: PASS.
- Phase 02-A: PASS for offline implementation.
- Phase 03-A1 through A3: PASS.
- Phase 03-B1 and B2: PASS by current owner declaration.
- Phase 03-B3.1: PASS for documentation/design.
- Phase 03-B3.2 / R1: CLOSED/PASS by owner confirmation of all verification
  gates. Codex runtime evidence remains separately recorded as 42 targeted and
  309 full-backend tests.
- Phase 03-B3.3 / R2: CLOSED/PASS by owner confirmation. Its preserved Codex
  evidence remains 62 targeted tests and 333 full-backend tests.
- Phase 03-B3.4 / R3: CLOSED/PASS by owner confirmation. Its preserved Codex
  evidence remains 76 targeted tests with one warning and 347 full-backend
  tests with two warnings.
- Phase 03-B4 integration closure: CLOSED/PASS for the approved offline scope
  by owner confirmation. Codex evidence remains separately recorded as 135
  targeted tests and 361 full-backend tests, each with two non-blocking
  warnings; migration, dependency, compilation, frontend and Git gates passed.
- R4.1 session-integrity/abuse-control foundation is CLOSED/PASS by owner
  verification. The confirmed backend baseline is 378 passed.
- R4.2 backend session security is CLOSED/PASS by owner confirmation. The
  confirmed backend baseline is 390 passed.
- R4.3 and aggregate R4 are CLOSED/PASS for the approved offline scope by owner
  confirmation. The confirmed backend baseline is 397 passed. Production
  activation and supported-browser staging remain separate blocked gates.
- R5.1 MFA database/cryptographic foundation is CLOSED/PASS offline by owner
  confirmation: 62 targeted and 409 full-backend tests passed, all five
  migrations and repeated upgrades passed, and static/cleanup gates passed.
- R5.2 enrollment and recovery-code integration is CLOSED/PASS offline by
  owner confirmation: 3 focused, 57 targeted and 426 full-backend tests passed;
  final checks and cleanup succeeded.
- R5.3 password-to-MFA login challenges are CLOSED/PASS offline by owner
  confirmation: 10 focused, 67 targeted and 436 full-backend tests passed;
  final checks and cleanup succeeded.
- R5.4 security policy and schema/architecture preflight are PASS. R5.4b is
  CLOSED/PASS offline by owner confirmation: 8 focused, 64 targeted and 444
  full-backend tests passed; all six migrations, final checks and cleanup
  succeeded. R5.4c is CLOSED/PASS offline by owner confirmation: 8 focused, 87
  targeted and 452 full-backend tests passed; final checks and cleanup
  succeeded. R5.4d is CLOSED/PASS offline by owner confirmation: 9 focused, 96
  targeted and 461 full-backend tests passed. R5.4e administrator bootstrap is
  CLOSED/PASS offline by owner confirmation: 9 focused, 105 targeted and 470
  full-backend tests passed. R5.4f aggregate security closure is CLOSED/PASS for
  the approved offline scope; no confirmed source defect required remediation.
- R5.5 React MFA integration and aggregate R5 are CLOSED/PASS for the approved
  offline scope by owner confirmation: 9 focused, 121 targeted and 479
  full-backend tests passed. Production activation, supported-browser staging
  and live-provider gates remain separate and blocked.
- The owner approved the R6 split and safety policy on 2026-12-04. R6.1 has a
  migration-managed 40-table active baseline. R6.2 is CLOSED/PASS on the
  owner-confirmed 497 full-backend regression, including the final isolated
  historical null-owner fixture correction. R6.3 implements scraped-application
  uniqueness, serialized active-target replacement and composite company-role
  integrity. R6.4 implements the approved
  catalog identities, lifecycle/range checks, query-path indexes and
  evidence-preserving foreign keys. R6.3, R6.4, R6.5 and aggregate R6 are
  **CLOSED/PASS for the approved offline/disposable scope** on the
  owner-confirmed **516 passed, 2 warnings in 583.73 seconds**. Fresh R6.5
  source/static/collection audit and all ten immutable migration hashes also
  pass. Main-database application and production readiness remain separate.
- R7.1-R7.4 and aggregate R7 are **CLOSED/PASS**. The
  current owner-confirmed runtime is **552 passed, 2 warnings in 322.61
  seconds**, plus **13/13 installed-browser tests in one aggregate run**;
  frontend TypeScript, lint and production-build gates, aggregate source/static
  checks and all ten immutable migration hashes pass. The owner also confirmed
  all mandatory human accessibility checks across both roles, actual browser
  zoom, screen-reader announcements and visual usability. The in-memory
  readiness-card design remains disabled and separately unapproved for
  production.
- The reusable R7 Playwright/axe framework is implemented with one-worker
  system-Edge/Chrome execution, real MFA/role/workflow assertions, secret-safe
  reporting and fail-closed separation of browser fixtures from destructive
  pytest initialization. The authenticated 13/13 aggregate and mandatory human
  screen-reader/visual review pass.
- R8.1-R8.3 are **CLOSED/PASS** on owner-confirmed guarded regressions (17, 30
  and 34 tests respectively). R8.4 compatibility closure is implemented with
  nullable provider-date handling, source/freshness/lifecycle presentation,
  complete sync reporting and eleven-migration isolated-browser guards. R8
  remains **OPEN** until the 582-test guarded full regression and required
  browser-fixture migration/smoke evidence pass. Production source activation
  remains separately blocked.

The B2 PASS status and later migration-closure evidence are owner-provided:
disposable identity verified, both prior migrations applied, check exit 0,
repeat upgrade applied zero and temporary variables cleared.

## Classification method

| Status | Meaning in this audit |
| --- | --- |
| COMPLETE | Implemented and covered by preserved evidence for its stated offline/current scope; production provider readiness may still be separate. |
| PARTIAL | Reusable implementation exists, but required workflow, integrity, tenancy, operations or UI closure is incomplete. |
| BROKEN | Confirmed failing behavior. None was established in this documentation-only audit. |
| MISSING | No meaningful implementation was found. |
| EXCLUDED | Outside the optimized active scope; keep disabled and do not expand. |
| DEFERRED | Potentially useful later, but not part of the active delivery target and requires fresh approval. |
| SIMPLIFIED | Retained through a smaller approved alternative. |

Static source inspection cannot convert an unexecuted runtime gate into PASS.
The R2 owner closure and R3 status below distinguish owner confirmation from
recorded disposable PostgreSQL runtime evidence; production/provider gates
remain separate.

## Ten-module product organization

### 1. Central Identity & Security

| Feature | Status | Repository evidence and active decision |
| --- | --- | --- |
| Candidate email/password registration | COMPLETE | Atomic candidate-only registration and normalized primary email identity exist. Success and duplicate attempts now return the same generic `202`; registration no longer creates a browser session. |
| Login, short access tokens, refresh rotation and logout | COMPLETE offline / BLOCKED production | R4 validates live sessions/security versions, rotates digest-only refresh credentials and provides immediate revocation, logout and logout-all. Production activation remains blocked. |
| Forgot/reset password | COMPLETE for current scope | Generic request response, digest-only expiring token, row locking and refresh revocation exist; delivery is still in-process. |
| Canonical email identities | COMPLETE | A3 schema and B1 synchronization preserve stable users and unique normalized identities. |
| Verification challenge issuance/consumption | COMPLETE for offline scope | B2 digest-only, expiring, replacement and one-time consumption behavior is preserved. Generic request/resend integration uses the B3 atomic encrypted intent while activation remains disabled by default and rejected in production. |
| Durable verification delivery | COMPLETE for offline scope | B3.1 design, B3.2 schema/fencing, B3.3 encrypted atomic intents and B3.4 bounded fake-provider worker/recovery are complete. Automatic scheduling and live-provider integration remain disabled. |
| Verification rollout/enforcement | COMPLETE offline / BLOCKED production | Status, request, resend, consumption UI and a fail-closed backend guard exist. Historical accounts retain login/recovery. No product feature was silently gated because the approved feature-gate list is still absent; production activation/live delivery remains blocked. |
| Immediate session/account revocation and reuse detection | COMPLETE offline / BLOCKED production | R4.2 validates live session/security versions, rotates opaque digest-only refresh secrets, classifies the five-second predecessor window, revokes on known late reuse, and invalidates sessions for logout-all, reset, disablement and privilege changes. Production activation remains rejected. |
| PostgreSQL authentication abuse controls | COMPLETE offline / BLOCKED production | Login, recovery and refresh endpoints use the approved HMAC-keyed account/network/session policies and ignore forwarding headers. R4.1 capacity, cleanup and rollback guarantees remain authoritative. |
| Secure browser token handling | COMPLETE offline / STAGING BLOCKED | R4.3 keeps access tokens in memory, removes obsolete credential storage, restores with HttpOnly refresh plus CSRF cookies, coordinates refresh within/across tabs, bounds predecessor conflicts and propagates logout without broadcasting secrets. Owner confirmation closes R4 offline at 397 backend tests; supported-browser staging remains separately blocked. |
| Candidate/admin RBAC | COMPLETE for current roles | Backend dependencies protect user/admin operations; employer tenant roles do not exist. |
| TOTP MFA and recovery codes | R5 / R5.5 CLOSED/PASS offline; production BLOCKED | R5.5 adds memory-only React enrollment, login challenge/recovery-code authentication, one-time recovery-code handling, TOTP-only step-up, lost-factor recovery and bootstrap redemption without a public issuance UI. Owner confirmation closes R5.5 and aggregate R5 on 9 focused, 121 targeted and 479 full-backend passes. Production custody, supported-browser staging and activation remain blocked. |
| Google and other social OAuth | EXCLUDED | Schema remains for compatibility, but no OAuth runtime or provider activation belongs in the active plan. |
| SMS OTP | EXCLUDED | Email/password plus TOTP is the selected authentication scope. |

### 2. Resume & Skill Intelligence

| Feature | Status | Repository evidence and active decision |
| --- | --- | --- |
| Bounded PDF upload and parsing | COMPLETE | PyMuPDF parsing, validation and synthetic regressions exist. |
| Resume skill extraction and taxonomy matching | COMPLETE | Deterministic extraction/normalization and unknown-skill review paths exist. |
| ATS analysis and improvement recommendations | COMPLETE | ATS service, reports, export and frontend report panel are implemented. |
| Skill-gap analysis | COMPLETE | Resume/job/target gaps, matched/missing skills and explanations feed several modules. |
| Durable private resume storage | COMPLETE offline | Provider-neutral local/S3 design, lifecycle, integrity, deletion and synthetic migration are preserved. Live S3 remains separately gated. |
| Resume history, comparison and owned deletion | COMPLETE | Backend ownership/lifecycle filtering and candidate UI are implemented. |
| Historical resume migration | COMPLETE synthetic / DEFERRED live | Dry-run/apply/recovery tooling exists; actual historical data work is not authorized. |
| Resume maker/generator/templates/editor | EXCLUDED | ATS recommendations improve an uploaded resume; the product does not author resumes. |
| Cover-letter generator | EXCLUDED | No implementation should be added. |

### 3. Smart Job Discovery

| Feature | Status | Repository evidence and active decision |
| --- | --- | --- |
| Job browsing/search/filtering | COMPLETE for current catalog | Authenticated job list and candidate UI exist. |
| Explainable job matching and ranking | COMPLETE foundation | Deterministic match percentage and matched/missing skills exist; payment status is not an input. |
| Job recommendations from latest resume/ATS tier | COMPLETE foundation | Reuses match service and active job rows. |
| Greenhouse ingestion and lifecycle | COMPLETE offline / PRODUCTION BLOCKED | Provider-adapter validation, durable complete/incomplete/failed runs, freshness, closed/expired/removed states and safe reactivation exist. Production scheduling/live-provider approval remains separate. |
| Job provenance/version history | COMPLETE offline | Source-scoped records, immutable material/lifecycle versions, accurate source timestamps and non-secret attribution are implemented; historical applications and targets retain stable job IDs. |
| Duplicate ingestion prevention | COMPLETE offline | Namespaced source identities, database constraints, savepoints and deterministic fallback identities prevent same-source duplicates; weak cross-source matches are reported but never merged. |
| Company/startup information and interview preparation | PARTIAL | Substantial catalog, roles, insights and candidate preparation exist; source freshness and employer/legal identity separation remain. |
| Multiple job-source integrations | DEFERRED | Add only approved, commercially compatible sources after the core source registry is stable. |

### 4. Career Planning

| Feature | Status | Repository evidence and active decision |
| --- | --- | --- |
| Scraped and custom career targets | COMPLETE | Both feed one active-target pipeline with matching snapshots. |
| Personalized deterministic roadmaps | COMPLETE foundation | Roadmap engine combines skills, projects, resources and milestones with safe fallbacks. |
| Roadmap progress | COMPLETE foundation | Canonical membership and owned progress are enforced; normalized durable roadmap versions remain partial. |
| Career GPS/readiness score and goals | COMPLETE foundation | Candidate score, coaching, goals and short-lived readiness sharing exist. |
| Multi-target history/comparison | PARTIAL | One active target is supported; robust history/version comparison is not. |
| Advanced business analytics | EXCLUDED | Preserve essential candidate progress and employer operational summaries only. |

### 5. Learning & Development

R11.1 through R11.5 and aggregate R11 are **CLOSED/PASS** on the owner evidence
recorded above. Historical migration-boundary corrections and shared synthetic
identity hashing are retained as compatibility lessons for R12-R14.

| Feature | Status | Repository evidence and active decision |
| --- | --- | --- |
| Skill-based learning recommendations | COMPLETE foundation | Deterministic libraries and target-gap recommendations exist. |
| External course/resource links | SIMPLIFIED | Retain reviewed external recommendations; do not create a marketplace, checkout or commission system. |
| Learning progress and milestones | COMPLETE foundation | Owned canonical progress, replay safety and analytics integration exist. |
| XP, badges, achievements and streaks | SIMPLIFIED | Existing integrity-protected records may remain, but active UX should emphasize progress/milestones and avoid competitive or currency mechanics. |
| Learning marketplace | EXCLUDED | Historical Phase 19 only; no catalog commerce, affiliate event ledger or marketplace UI. |
| Certification recommendations | SIMPLIFIED / PARTIAL | Career services already suggest certifications; require reviewed provenance and clear non-verification labels. |
| Credential tracking | MISSING | Add minimal user-owned credential records without marketplace or automatic skill verification. |
| Education profile and optional academic verification | MISSING / SIMPLIFIED | Add user-owned education records first; any verification must distinguish self-reported, pending, verified, expired, revoked and failed evidence and use a separately approved provider-independent adapter or manual review. |
| Certification marketplace | EXCLUDED | Historical Phase 20 only. |

### 6. Career Readiness

| Feature | Status | Repository evidence and active decision |
| --- | --- | --- |
| Mock technical/HR interviews | COMPLETE foundation | Persistent sessions, questions, answers, deterministic feedback and history exist. |
| Employer-independent coding assessments | COMPLETE foundation | Assignment snapshots, server scoring, replay/concurrency protection and history exist. |
| Coding question catalog and recommendations | COMPLETE foundation | Verified active questions and target-aware recommendations exist. |
| Integrated online code execution | EXCLUDED | Trusted-development runner and execution endpoints remain disabled; active product uses exercises, expected solutions/tests and external practice links. |
| General-purpose AI interview/chat assistant | EXCLUDED | Deterministic feedback is retained. |
| Focused optional AI assistance | DEFERRED / SIMPLIFIED | May later use one approved cloud provider behind a disabled-by-default interface and deterministic fallback. |
| Verified skill evidence | PARTIAL | Assessment integrity exists; evidence taxonomy, employer assignment and reviewed verification remain incomplete. |

### 7. Application & Recruitment

| Feature | Status | Repository evidence and active decision |
| --- | --- | --- |
| Candidate application tracker | COMPLETE foundation | Owned scraped/custom applications, statuses, notes, timeline and stage history exist. |
| Duplicate application prevention | COMPLETE for current candidate tracker | A partial database unique identity plus deterministic race handling prevents concurrent duplicate scraped applications. Custom tracking entries remain intentionally distinct; future employer submissions need their own canonical identity in R10. |
| Simplified recruitment statuses | PARTIAL | Current status set is broad; preserve data while converging UI/workflow to a smaller canonical set. |
| Interview date tracking | COMPLETE foundation | Applications store interview dates and upcoming counts. |
| Reminders and external meeting links | MISSING | Add through durable tasks and validated external URLs; no built-in conferencing. |
| Candidate-to-employer submission workflow | MISSING | Current applications are candidate-owned tracking records, not employer-visible submissions. |
| Employer review/human decision workflow | MISSING | Must preserve human review and tenant isolation. |
| Built-in video conferencing and real-time chat | EXCLUDED | Use external meeting links and ordinary notifications. |

### 8. Employer Portal

| Feature | Status | Repository evidence and active decision |
| --- | --- | --- |
| Public company/startup catalog | COMPLETE foundation | Catalog and preparation data exist, but these are not employer tenants. |
| Legal employer organization | COMPLETE foundation (R9) | Canonical legal tenants are separate from catalog companies. |
| Recruiter memberships and tenant RBAC | COMPLETE foundation (R9) | Active server-side memberships and least-privilege tenant RBAC are authoritative. |
| Recruiter MFA | COMPLETE foundation (R9) | Employer access and privileged changes enforce existing TOTP/session assurance. |
| Manual employer verification | COMPLETE offline foundation (R9) | Manual/provider-neutral lifecycle is implemented; government/live adapters remain disabled. |
| Employer job drafts/publishing | MISSING | Existing jobs are imported/admin-managed, not organization-owned. |
| Candidate matching/ranking for employers | PARTIAL foundation | Candidate-side deterministic matching is reusable; consent, tenant access and human-review presentation are missing. |
| Employer application workspace | MISSING | Depends on organizations and candidate submission. |
| Essential employer analytics | MISSING / SIMPLIFIED | Limit to jobs, applications, funnel counts and operational summaries. |

### 9. Subscription & Payments

| Feature | Status | Repository evidence and active decision |
| --- | --- | --- |
| Free/Premium entitlement model | MISSING | No subscription or entitlement persistence was found. |
| Candidate price/promotion rules | MISSING | Existing business rules remain proposals until explicit approval. |
| Single payment gateway adapter | MISSING | Provider-neutral contract and one later approved gateway only. |
| Webhook idempotency/refunds/reconciliation | MISSING | Must precede live payment activation. |
| Paid-status independence from ranking | COMPLETE as policy / future test gate | No current matching input uses subscription state; future implementation must prove this remains true. |
| Multiple payment gateways | EXCLUDED | One replaceable adapter is sufficient. |

### 10. Administration

| Feature | Status | Repository evidence and active decision |
| --- | --- | --- |
| Admin RBAC and dashboard | COMPLETE foundation | User/company/startup/job/content/settings/export operations exist behind admin checks. |
| User management and controlled recovery | COMPLETE foundation | Activation/role management, deletion guards, activity and recovery operations exist. |
| Content/taxonomy review | COMPLETE foundation | Coding/interview/learning content and unknown-skill approval paths exist. |
| Company/startup/job moderation | COMPLETE foundation | Admin CRUD/import/verification and diagnostics exist. |
| Redacted settings and export safety | COMPLETE | Secret-like values and spreadsheet/formula risks are covered by regressions. |
| Unified audit/security events | PARTIAL | Admin activity and identity security events exist separately; retention/access consolidation remains. |
| Privacy export/deletion/retention | PARTIAL | Owned deletion controls exist, but unified consent, export and retention policy do not. |
| Essential in-app notifications | PARTIAL | Analytics exposes derived notifications; there is no durable notification inbox. |
| Durable PostgreSQL background tasks | PARTIAL | Resume recovery and B3 design provide patterns; shared bounded task scheduling is incomplete. |
| Docker Compose deployment | MISSING | Current repository has Render configuration but no Compose file. Keep the modular monolith and PostgreSQL. |
| WebSockets, Redis, Celery, Kubernetes, microservices | EXCLUDED | PostgreSQL leases/outbox, REST and polling are the selected defaults. |
| Complex feature-flag platform | EXCLUDED | Use environment configuration and the existing system-settings boundary; security-critical production gates must fail closed. |

## Confirmed exclusions and approved alternatives

| Excluded capability | Approved alternative |
| --- | --- |
| Resume/cover-letter authoring | Uploaded-resume parsing, ATS findings and actionable improvement recommendations. |
| General-purpose AI chatbot | Focused deterministic assistance; optional single cloud provider only after later approval. |
| Integrated code execution | Curated coding exercises, assessments, reviewable submissions and allowlisted external practice links. |
| Learning/certification marketplaces | Organic external recommendations, recognized certifications and user-owned credential tracking. |
| Virtual currency/competitive leaderboards | Progress, completion milestones and restrained personal achievements. |
| Social login/Google OAuth | Email/password plus email verification and TOTP MFA. |
| SMS OTP | TOTP and recovery codes. |
| Built-in meetings/chat | Interview dates, reminders, validated external meeting links and email/in-app notices. |
| Local AI/multiple AI providers | Deterministic core; at most one approved cloud provider, disabled by default. |
| Redis/Celery/WebSockets | PostgreSQL durable tasks, REST and periodic polling. |
| Microservices/Kubernetes/vector database | FastAPI modular monolith, PostgreSQL and Docker Compose. |
| Advanced analytics | Candidate progress/readiness and essential employer/admin operational metrics. |
| Multiple payment gateways | One provider-neutral contract with one approved gateway. |
| Complex feature-flag infrastructure | Environment configuration plus existing controlled system settings. |

The technical skill taxonomy may still teach Redis, Kubernetes, OAuth or other
industry skills. Those learning topics do not mean the application adopts those
technologies as infrastructure.

## Reusable implementation map

- Identity: `auth_api`, security primitives, refresh/reset persistence, frozen
  email normalization, identity registration, B2 verification service and A3
  schema/migration runner.
- Delivery: B3.1 state/envelope/key design and the resume lifecycle's proven
  transaction, recovery, bounded retry and redaction patterns.
- Resume intelligence: parser, extractor, ATS, skill gap, history, managed
  storage, migration and provider-neutral object adapter.
- Career intelligence: active target, job match/recommendation, roadmap engine,
  learning integrity, Career GPS, analytics and company preparation.
- Readiness: coding/interview content, deterministic scoring, assessment
  snapshots and replay-safe submission.
- Recruitment foundation: candidate application model/service, timelines,
  stages and interview dates.
- Administration: existing moderation, settings, exports, diagnostics and audit
  surfaces.
- Frontend: React/MUI layout, auth context, candidate pages, common API client,
  charts, forms and error/loading patterns. Consolidate navigation/pages rather
  than rewrite them.

## Duplicate functionality and simplification opportunities

1. Dashboard, Analytics and Career GPS aggregate overlapping candidate data.
   Keep their services but converge the UI into one career overview with
   drill-downs.
2. Roadmap and Learning pages represent one workflow. Share target/roadmap
   state, progress components and route hierarchy.
3. Coding content is exposed through both preparation-content and
   coding-practice surfaces. Keep one catalog/service boundary; remove the
   execution controls only in a separately tested removal batch.
4. Company intelligence, public company/startup routes and target-company
   preparation overlap. Preserve the catalog but separate it clearly from the
   future legal employer tenant.
5. Admin startup import/ingest endpoints overlap and should later converge on
   one validated import service without changing current behavior prematurely.
6. Frontend `api/` modules and thin `services/` wrappers duplicate request
   ownership. Standardize gradually on one typed API layer.
7. `JobMatchService`, `SkillGapService`, ATS matching and target creation share
   normalization/matching concepts. Preserve outputs while establishing one
   canonical matching contract and version.
8. Root `package-lock.json` contains no packages while the real frontend lock is
   under `frontend/`; review the root artifact before future removal.
9. Misspelled `_init_.py` files coexist with real package files. They are
   removal candidates only after import/package checks.

## Dependency and infrastructure findings

- The Python requirements contain a large group with no direct repository
  import found during static inspection, including the former NLP ecosystem
  (`blis`, `catalogue`, `confection`, `cymem`, `murmurhash`, `preshed`, `srsly`,
  `thinc`, `wasabi`, `weasel`, `smart_open`, `cloudpathlib`) and utilities such
  as `rdflib`, `pydot`, `httplib2`, `simplejson`, `rich` and `typer`.
- This does **not** prove they are removable: some may be transitive or used by
  scripts/build tooling. A later removal batch must build a dependency graph,
  run import/compile/full tests and retain required licenses before changing
  `requirements.txt`.
- `@monaco-editor/react` is used only by the excluded integrated coding UI and
  is a future removal candidate after that UI is replaced.
- React/MUI, Axios, React Router and Recharts are active dependencies.
- Boto3 is actively used by the approved S3-compatible resume adapter.
- No Redis, Celery, Kubernetes, WebSocket service, vector database, payment SDK
  or OAuth SDK implementation was found.
- Render deployment exists; Docker Compose is missing. The active target is one
  backend, one frontend and PostgreSQL, with an optional separately approved
  S3-compatible object provider.

## Integration and security risks retained

- Browser authentication credentials are no longer persisted in local or
  session storage. Active XSS can still act as the current in-memory session,
  so frontend-hosting CSP and injection controls remain release gates.
- Delivery and shared background work must not hold transactions across network
  I/O; fencing and bounded leases are mandatory.
- Existing migration-owned identity tables coexist with legacy startup-time
  additive DDL for other domains. Further schemas require controlled migrations.
- `companies` are catalog records, not employer tenants. Reusing them as legal
  organizations would create authorization and duplicate-identity risk.
- `job_applications` now enforce the current scraped candidate-tracker identity,
  but they still represent candidate tracking rather than employer submissions;
  future consented submissions require a separate tenant-scoped identity.
- Candidate matching is reusable for employers only after consent, tenant
  scoping and explanation boundaries are added. Premium status must never enter
  ranking.
- Company/job sources require authorization, provenance and safe-link review.
- Existing gamification records are integrity-protected but should not evolve
  into currency, competitive ranking or hiring evidence.
- Certification recommendations must never be shown as verified credentials;
  purchases/completions never establish verified skills.
- Live S3, SMTP, payment and any future AI provider each retain independent
  sandbox/production approval gates.
- The backend CSP does not substitute for frontend-hosting CSP and supported
  browser testing.

## Optimized active implementation roadmap

Estimates are engineering planning ranges, not promises. They assume one
experienced contributor, current repository familiarity, roughly five focused
hours per working day, no live-provider delays and no unexpected historical
data conflicts. Re-estimate after every high-risk migration/tenancy/payment
gate.

| Batch | Scope and module | Dependency | Estimate | Mandatory acceptance |
| --- | --- | --- | ---: | --- |
| R1 / 03-B3.2 — CLOSED/PASS | Delivery schema migration and fencing (Module 1) | B2 and B3.1 PASS | 8–12 h | Owner confirmed all gates. Separately recorded Codex evidence: 42 targeted and 309 full-backend tests plus migration status/check/idempotency. |
| R2 / 03-B3.3 — CLOSED/PASS | AEAD payloads and atomic challenge/intents (Module 1) | R1; approved exact dependency install/offline keys | 10–14 h | Owner confirmed all gates. Separately preserved Codex evidence: pinned AEAD set, no plaintext token, AAD/tamper/key tests, atomic create/replace/rollback, concurrency, terminal erasure and redaction; 62 targeted and 333 full-backend tests. |
| R3 / 03-B3.4 — CLOSED/PASS | Provider-independent delivery worker (Modules 1/10) | R2 | 12–18 h | Owner confirmed closure. Preserved Codex evidence: fake providers, concurrent `SKIP LOCKED` claims, fencing, bounded retry/backoff, lease recovery, ambiguity, cancellation, payload deletion, I/O transaction separation and redaction; 76 targeted and 347 full-backend tests. |
| R4.1 — CLOSED/PASS | Immutable predecessor fencing and bounded PostgreSQL abuse-control foundation (Module 1) | B4 and approved policy | Complete | Owner verification closed all gates; confirmed backend baseline 378 passed. |
| R4.2 — CLOSED/PASS | Backend session endpoint integration and immediate revocation (Module 1) | R4.1 PASS | Complete | Owner confirmed closure with a 390-test backend baseline. Production activation remains disabled. |
| R4.3 / R4 — CLOSED/PASS offline | Frontend session integration and aggregate session closure (Module 1) | R4.2 PASS | Complete | Owner confirmed closure with a 397-test backend baseline. Memory-only access, cookie/CSRF restore, bounded refresh coordination and logout propagation are preserved; production/staging gates remain blocked. |
| R5 — CLOSED/PASS offline | TOTP MFA, privileged recovery and React integration (Modules 1/10) | R4 PASS | Complete for approved offline scope | Owner confirmed R5.5 and aggregate R5 closure with 9 focused, 121 targeted and 479 full-backend passes; all six migration hashes remain intact. Production custody, supported-browser staging and activation remain blocked. |
| R6 — CLOSED/PASS offline | Targeted migration/data-integrity closure (cross-module) | Stable identity models | Complete for approved offline/disposable scope | R6.1-R6.4 provide the 40-table managed baseline, ownership/evidence preservation, concurrent uniqueness, company-role consistency, catalog/lifecycle/range checks, essential indexes, fail-closed preflight and guarded downgrade. R6.5 aggregate audit found no implementation gap. Owner-confirmed runtime: 516 passed, 2 warnings in 583.73 seconds; all ten migration hashes and fresh static/collection gates pass. Main-database application and production readiness are separate. |
| R7 — CLOSED/PASS | Candidate experience consolidation (Modules 2/4/5/6) | R6 | Complete | Privacy/route contracts, unified navigation, overview/workflow consolidation and safe-rubric replacement pass on 552 Python tests, the 13/13 installed-browser aggregate and owner-confirmed mandatory human accessibility checks. Production readiness sharing remains disabled behind a separate release gate. |
| R8 — CLOSED/PASS | Job provenance and matching closure (Module 3) | R6 | Complete for approved offline scope | Owner-confirmed aggregate closure: 582 Python tests passed with 2 warnings, 13/13 browser tests passed, isolated browser upgrade/fixture verification passed, all eleven migrations verified and launcher lifecycle passed. Stable job IDs, source provenance, lifecycle evidence and compatibility are preserved. Production source activation remains separately blocked. |
| R9 — CLOSED/PASS | Employer organization and portal foundation (Module 8) | R5/R6 | Complete | Owner-confirmed closure: 634 Python tests, full browser workflow including 2/2 focused employer tests, retained fixture upgrade/verification, exact 12/12 migration ledger, database isolation and launcher lifecycle PASS. Three non-blocking deprecation warnings are deferred maintenance. |
| R10 — CLOSED/PASS | Employer jobs and simplified recruitment workflow (Modules 7/8) | R9/R8 | 16–22 h | R10.1 closed on 45/45 focused tests; R10.2 closed on 74/74 across two runs; R10.3 closed on database isolation, 19/19 focused and explicitly split-run 674/674 aggregate evidence; R10.4 closed on 52/52 guarded tests. R10.5 and aggregate R10 close on owner-confirmed 713 Python passes, 9 non-blocking warnings, full 18-test browser PASS, retained-fixture and launcher evidence, and all sixteen migration hashes. Production recruitment and live integrations remain separately gated. |
| R11.1 — CLOSED/PASS | Learning catalog metadata, safe URL quarantine and protected credential evidence boundary | R7 | 8–12 h | Owner-confirmed DPAPI/database guard, eight focused tests and migration ledger 17/17 passed. No marketplace, monetization, live provider or automatic verification. |
| R11.2 — CLOSED/PASS | Deterministic gap-to-resource recommendations with safe URLs and cursor pagination | R11.1 | 6–10 h | Owner-confirmed guarded runtime: 37 passed, 17/17 hashes and one non-blocking warning. |
| R11.3 — CLOSED/PASS | Candidate-owned credentials, lifecycle, manual evidence review and immutable audit | R11.2 | 8–14 h | Owner-confirmed 46-test guarded runtime in 28.30 seconds, one non-blocking Starlette warning and migration ledger 17/17. |
| R11.4 — CLOSED/PASS | Learning recommendations, credential workflows and admin review frontend integration | R11.3 | 8–14 h | Owner-confirmed frontend/backend compatibility, full browser workflow, accessibility, stale-state protection and retained-fixture acceptance passed. |
| R11.5 — CLOSED/PASS | Aggregate acceptance and retained-fixture safety | R11.4 | Gate | Owner-confirmed 772-test backend aggregate, 59/59 targeted PostgreSQL regression, full browser workflow, retained fixture lifecycle, launcher lifecycle and migration ledger 17/17 passed; 9 warnings are non-blocking maintenance debt. |
| R12 — CLOSED/PASS | Free/Premium and one payment gateway (Module 9) | R6/R4 | 16–22 h | Owner final evidence: 834 backend passes, full browser workflow PASS, focused candidate 5/5, subscription 3/3, prior targeted 147/147, and migration hashes 18/18 from guarded evidence. Sixteen non-blocking deprecation warnings are R14 debt. Live payments, providers and affiliate activation remain disabled. |
| R13 — CLOSED/PASS | PostgreSQL durable tasks, notifications, privacy/admin closure (Module 10) | R3/R10/R12 | 16–22 h | Owner-confirmed final aggregate: 879 passed, full browser workflow PASS and safe launcher shutdown PASS; previously verified disposable guard, retained-fixture lifecycle and migration hashes 21/21. Historical failures remain recorded; production deletion and external delivery remain disabled. |
| R14 — R14-A IMPLEMENTED LOCALLY; R14-B/C PLANNED | Docker deployment, production configuration, frontend/E2E and release closure (all modules) | R1–R13 | 24–36 h engineering + 8–14 h runtime/review | R14-A/B/C preserve all container/config/security, migration/recovery, worker/health/monitoring, CI/CD, dependency, browser, legal/provider and explicit go/no-go gates. R14-A owner runtime remains pending. |

### R12.2 implementation status override (2026-12-20)

The R12 table's earlier `READY FOR APPROVAL` wording is superseded by the
current status: offline R12.2 command code is **CLOSED/PASS** on owner-confirmed
81/81 guarded PostgreSQL tests, one non-blocking warning and migration ledger
18/18. No provider, webhook, refund, affiliate or production payment
activation is enabled. R12.3 implementation is present for owner runtime
verification only.

### R11 current batch status

R11.1-R11.5 and aggregate R11 are **CLOSED/PASS**. Acceptance is based on the
owner-confirmed 772-test backend aggregate, 59/59 targeted PostgreSQL
regression, full browser workflow, retained-fixture lifecycle, launcher
lifecycle and migration ledger 17/17. Historical-boundary and synthetic
password-fixture corrections are recorded for future compatibility audits.

### R12.1/R12.2 closure and R12.3 runtime gate

`docs/R12_SUBSCRIPTION_PAYMENT_PREFLIGHT.md` records the owner-accepted offline
R12.1 implementation: additive migration 18, ORM ownership, server-owned INR
plans and read-only derived entitlements. The final targeted regression passed
58/58 in 215.82 seconds with `pytest_database_guard=PASS`; immutable hashes are
18/18 and all 17 predecessors are unchanged. The retained browser fixture
remains at migration 17 while migration 18 is the current disposable boundary.
R12.2 offline command implementation is **CLOSED/PASS** on owner-confirmed
81/81 guarded tests with one non-blocking warning and migration ledger 18/18.
It uses a deterministic adapter and durable actor-bound checkout/cancel/
reconcile commands with crash recovery. R12.3 adds only the signed offline
webhook/evidence and reconciliation boundary; providers, affiliate activation
and production monetization remain disabled pending its owner runtime gate.

### R5 preflight - TOTP MFA and privileged recovery

#### Existing foundation and required additive schema

- The immutable identity migration already owns `mfa_factors` and
  `mfa_recovery_codes`. It provides encrypted-secret/key-version columns,
  confirmation/disable timestamps, globally unique SHA-256 recovery-code
  digests and owner-safe foreign keys. No ORM models or runtime exist.
- `authentication_sessions` already records `PASSWORD`/`OAUTH`/`MFA`
  assurance, live security version and revocation, while `security_events` can
  hold redacted MFA events. These structures are reusable.
- A new fifth migration must not edit prior migrations. It must add ORM-backed
  lifecycle constraints to `mfa_factors`: nullable protected material/key
  version after disablement, `enrollment_expires_at`,
  `last_accepted_timestep`, `recovery_required_at`, timestamp checks and one
  active confirmed TOTP factor per user.
- The same migration must add `mfa_verified_at` to authentication sessions and
  constrain it to `MFA` assurance. A digest-only, expiring, one-use
  `mfa_authentication_challenges` table needs user/factor, optional current
  session, purpose, token digest, attempt count, expiry and consumed/invalidated
  timestamps. Password success must not create an authentication session or
  access/refresh credentials while an MFA challenge is pending.
- `authentication_abuse_buckets` needs additive `MFA` action support for
  account/network/challenge scopes without changing existing login, recovery
  or refresh policies. Recovery codes need factor lookup and timestamp
  constraints. Existing populated MFA rows must make migration preflight fail
  closed unless their lifecycle is proven compatible; no guessed conversion.
- Downgrade must be blocked once new MFA challenge/replay state or incompatible
  factor data exists. Upgrade order, migration check, rollback, idempotency and
  legacy `create_all` ownership tests must cover all five migrations.

#### Cryptography, configuration and proposed policy

- Reuse installed `cryptography==50.0.2` AES-256-GCM code patterns, but create
  an MFA-specific envelope/AAD and independent versioned
  `MFA_TOTP_ACTIVE_KEY_VERSION`/`MFA_TOTP_KEYS` configuration. MFA keys must not
  equal or contain JWT, abuse-HMAC or email-payload keys; examples contain no
  secret. Missing/revoked/wrong keys fail closed and never enter logs.
- Approved dependency: exact `PyOTP==2.12.2`, owner hash-verified and installed.
  Official PyPI metadata records MIT, Python 3.10+, no runtime dependency,
  17.2 kB universal wheel, 28.0 kB sdist, SHA-256 wheel
  `1ab818c7b7c2d736af87e617fde7b83851b8e895d242c869db80ee96e98d5b81`
  and Trusted Publishing provenance. The project currently lists no published
  GitHub security advisory. A machine-readable vulnerability scan remains a
  release gate, and metadata must be rechecked immediately before installation.
- Proposed interoperable TOTP profile for owner approval: 160-bit random
  secret, six digits, SHA-1, 30-second period and a `-1/0/+1` timestep window.
  Verification locks the factor and accepts only a matching timestep strictly
  newer than `last_accepted_timestep`; injected time makes tests deterministic.
- Proposed bounded policy for owner approval: login/step-up challenge expires
  after five minutes and after five failed codes; MFA account buckets allow 10
  attempts per 15 minutes and network buckets 50 per 15 minutes. No permanent
  account lock is introduced. Existing password-login buckets still apply.
- Generate ten independent recovery codes with at least 128 random bits each,
  show them once, persist SHA-256 digests only, consume under a row lock and
  record a redacted event. A recovery code authorizes factor recovery only, not
  unrestricted privileged step-up. Proposed recent-step-up lifetime is ten
  minutes.
- Recent MFA step-up is required for factor/recovery-code changes, logout-all,
  administrator role/activation changes and privileged exports; Phase 05 later
  applies the same policy to recruiter/organization administration.
- Add `MFA_ENABLED=false` and separate privileged-enforcement configuration.
  Both depend on R4 session security, fail closed when keys/policy are invalid
  and remain rejected in production until staging and custody approval.

#### Owner-approved R5.4 policy and schema decision

- Lost-factor recovery requires the account owner's current password plus one
  unused recovery code. Successful recovery atomically consumes that code,
  revokes all other recovery codes, sessions and challenges, increments the
  security version, erases/disables the old factor secret and enters restricted
  TOTP re-enrollment. Lost/expired recovery capability or loss of every code
  fails closed. There is no administrator, email-only, password-only or quorum
  bypass.
- Administrator bootstrap uses a trusted offline operator CLI and an
  account-bound, digest-only 256-bit credential with ten-minute expiry. It is
  single-use, explicitly revocable/replaceable, security-version bound and can
  only enroll/confirm an initial factor. It never creates a session, authorizes
  administration or applies to an account with any confirmed-factor history.
- Step-up freshness is ten minutes and is bound to the live session and current
  security version. Only TOTP refreshes freshness; refresh-token rotation keeps
  the existing timestamp and proof type.
- Static inspection of the five immutable migrations, ORM and R5.2/R5.3
  services proves a sixth immutable migration is required. The exact proposal
  adds session MFA proof classification; recovery-code revocation state;
  challenge security-version and recovery-code binding; one-live-recovery
  indexes; and an `administrator_mfa_bootstrap_credentials` lifecycle table.
  `security_events` remains redacted audit output, never authority. Full DDL,
  constraints, lock order, rollback and eligibility rules are controlling in
  `IDENTITY_ARCHITECTURE_THREAT_MODEL.md`.

#### Manageable implementation sub-batches and exact acceptance

| Sub-batch | Scope | Acceptance before closure |
| --- | --- | --- |
| R5.1 — CLOSED/PASS offline | Exact dependency approval, fifth migration, ORM models, MFA AEAD/keyring and configuration | Owner confirmed 62 targeted and 409 full-backend tests, five migrations, repeated upgrades, static checks and cleanup. |
| R5.2 — CLOSED/PASS offline | Enrollment, confirmation, recovery-code issuance, replacement/removal and status APIs | Owner confirmed 3 focused, 57 targeted and 426 full-backend tests plus final checks and cleanup. Current password and factor proofs, replay prevention, code replacement/removal, session invalidation and rollback guarantees are preserved. |
| R5.3 — CLOSED/PASS offline | Password-to-MFA login challenge and bounded verification | Correct password creates only a short-lived HttpOnly/CSRF-bound opaque challenge. No access token, refresh cookie or `authentication_sessions` row exists before TOTP/recovery completion. Challenge, security-version and factor state are revalidated under locks; success consumes TOTP/recovery state and creates one `MFA` session atomically. Owner confirmed 10 focused, 67 targeted and 436 full-backend tests plus final checks and cleanup. |
| R5.4a — PASS documentation only | Owner policy record plus schema/runtime preflight | The approved recovery authority/proofs, fail-closed behavior, offline bootstrap trust/custody, ten-minute step-up, sensitive-operation list, exact sixth-migration DDL, locks, rollback and privilege transitions are documented against actual source. No runtime, migration, dependency, frontend, database or provider state changes. |
| R5.4b — CLOSED/PASS offline | Sixth migration and ORM shape only | Owner confirmed 8 focused, 64 targeted and 444 full-backend tests, all six migrations, final checks and cleanup. Proof classification, recovery/bootstrap lifecycle constraints, ownership, historical compatibility and guarded downgrade are closed for this offline scope. |
| R5.4c — CLOSED/PASS offline | TOTP-only reusable step-up and sensitive-operation enforcement | Owner confirmed 8 focused, 87 targeted and 452 full-backend tests plus final checks and cleanup. Five-minute session-bound challenges, ten-minute TOTP-only freshness, proof classification, sensitive-operation enforcement, CSRF, replay, race, throttle and rollback protections are closed for this offline scope. |
| R5.4d — CLOSED/PASS offline | Account-owner lost-factor recovery | Owner confirmed 9 focused, 96 targeted and 461 full-backend passes. Current password plus one row-locked usable recovery code enters restricted re-enrollment atomically; no general session or admin authority is issued. |
| R5.4e — CLOSED/PASS offline | Trusted offline administrator-bootstrap CLI | CLI-only issuance/revoke/replace enforces active-admin/no-confirmed-factor eligibility, exact account confirmation, 256-bit generation, digest-only persistence, ten-minute/single-use lifecycle, one-time secret-safe offline display, version invalidation and enrollment-only confirmation. Web APIs cannot issue credentials and bootstrap cannot enter recovery or create a session. Owner confirmed disposable identity plus 9 focused, 105 targeted and 470 full-backend passes. |
| R5.4f — CLOSED/PASS offline | Aggregate offline security closure | Aggregate source and regression audit covered TOTP protection/replay, recovery-code lifecycle, login/session assurance, step-up, lost-factor and bootstrap boundaries, cross-flow privilege denial, races, rollback, stale state, expiry, revocation, CSRF, durable throttling, redaction and production-disabled defaults. No confirmed defect required a source change. Fresh compilation/import/dependency/diff, 9/105/470 collection and six immutable migration-hash gates pass. Owner-confirmed runtime evidence remains 9/105/470 at the unchanged source baseline; production/main database/CLI activation remain blocked. |
| R5.5 / aggregate R5 — CLOSED/PASS offline | React enrollment, confirmation, challenge, recovery and closure | UI preserves R4 memory/cookie/CSRF rules and implements enrollment, one-time codes, MFA login, step-up, lost-factor and bootstrap redemption/fresh-login flows. Secrets/codes are never logged, placed in URLs or persisted/broadcast; no bootstrap issuance UI exists. Owner confirmed 9 focused, 121 targeted and 479 full-backend passes. Production custody, supported-browser staging and activation remain pending. |

Owner approvals recorded for R5.1 are: exact PyOTP pin; fifth-migration shape;
TOTP/challenge/recovery/step-up policy values; separate MFA key
custody/rotation/revocation procedure; and the offline-only activation boundary.
Owner approval recorded for R5.4 on 2026-12-03 covers the exact password plus
unused-code recovery policy, sole account-owner authority/no quorum, trusted
offline-operator bootstrap trust root and credential lifecycle, and ten-minute
session/version-bound step-up. The owner separately approved R5.4b on
2026-12-03; owner confirmation closes that migration scope. Owner confirmation
  also closes R5.4c offline. The owner separately approved R5.4d recovery and
  confirmed its 9/96/461 offline closure, then approved R5.4e bootstrap and
  confirmed its 9/105/470 offline closure. The owner separately approved R5.4f;
  its aggregate offline audit is now closed. Owner confirmation closes R5.5
  and aggregate R5 offline on the 9/121/479 runtime baseline. Production keys,
  supported-browser staging, CLI use against production and rollout remain
  unapproved.

### Estimate summary

- Original R1–R14 engineering range: **174–248 productive hours**.
- The prior post-R3 remaining estimate was **144–204 productive hours**. It is
  now historical because only B4's verification-integration subset of R4 was
  approved; re-estimate the remaining session/browser work before approval.
- Live-provider onboarding, legal review, owner waiting time, real historical
  migration, security audit remediation and app-store/marketing work are not
  included.

Security, data preservation and mandatory regression gates take priority over
the calendar range.

## Future feature-removal requirements

No removal is authorized by this planning batch. Later, separately approved
cleanup may remove or hide excluded scaffolds only after all of the following:

1. Map routes, imports, settings, tests, docs and stored data for the feature.
2. Confirm no active consumer or migration depends on it.
3. Provide backward-compatible API/UI behavior where users may still have data.
4. Add regression tests proving core workflows remain available.
5. Remove dependencies only after resolver, license, build, compile and full
   test evidence.
6. Preserve historical records and migrations; do not rewrite applied schema
   history merely because a feature is excluded.

Candidates for later reviewed removal/simplification are the trusted local
runner and execution endpoints/UI, Monaco, dormant AI compatibility classes,
OAuth-only runtime plans, competitive gamification presentation, duplicate
frontend request wrappers, overlapping import endpoints, empty root lockfile,
misspelled `_init_.py` files and packages proven unused by a dependency graph.

## Stop point

R1-R13 are CLOSED/PASS for their approved offline/disposable scopes. R13.5
closed on the owner-confirmed 879-test backend aggregate, full browser
workflow, retained-fixture procedures and safe launcher shutdown. Using the
established high-level active-roadmap count, **13 of 14 batches are CLOSED/PASS
(92.9%, rounded to 93%)**; R14 is the sole prepared/planned batch. This is
offline/disposable delivery completion, not production readiness. R14 owner
approval is the next gate.
Production recruitment, learning providers and credential verification remain
separately gated.
Readiness-card and job-source production
activation remain separately blocked. Do not activate production
session security, automatic scheduling, live providers or production issuance;
introduce production keys; use the bootstrap CLI against production; access the
main database; or remove features or dependencies without separate approval.
# R12.3 closure and R12.4 implementation gate (2026-12-22)

R12.3 is CLOSED/PASS on 161/161 guarded compatibility tests, migration ledger
18/18 and explicit database isolation. Its 11 Starlette HTTP 422/413 warnings
are R14 maintenance debt. R12.4 is the active offline entitlement/frontend
batch; no live payment activation, affiliate behavior, migration 19 or retained
fixture mutation is authorized.
