# Master Development Roadmap

## Current commercial completion checkpoint (2026-12-25)

Owner-confirmed local payment evidence is preserved: 24 provider-free
contracts and 33 disposable payment-runtime tests passed, with the disposable
database guard PASS and immutable migration hashes **22/22 PASS**. Dependency
inventory and offline npm audit passed. The isolated hash-pinned scanner venv,
`pip-licenses` and redacted Gitleaks v8.30.1 scan pass; the official OSV run
reported 51 advisories across six pinned packages, so E5 remains blocked pending
triage. `scripts/security_scanner_gate.ps1` and
`scripts/prepare_security_scanners.ps1` provide isolated scanner execution
without app dependency changes.

E3 is **OPEN/LOCAL FOUNDATION**. Razorpay Test Mode is disabled by default;
the adapter now includes bounded payment retrieval and server-bound Standard
Checkout signature verification, while signed captured-payment webhooks remain
the only entitlement grant. Twelve database-free Razorpay contracts plus the
existing R12 webhook/performance contracts pass locally. The guarded entrypoint
is `scripts/e3_local_acceptance.ps1`; scanner availability is reported
independently from disposable payment execution. Frontend and release
contracts pass, migration integrity is 22/22 and collection is 970. E4 staging,
E5 security review/scans, E6 performance and E7 final
acceptance are not closed. Run only the current guarded action at the top of
`docs/SESSION_HANDOFF.md`.

The available E5 database-independent security/release run is locally PASS
(111 tests; only known Starlette/HTTPX deprecation warnings); offline npm,
isolated license inventory and redacted Gitleaks pass while the confirmed
pip-audit advisories require triage.
Independent Antigravity review remains external. E6 has a bounded
provider-free harness and credential-free scenario generator are ready but E6
is BLOCKED/NOT EXECUTED without an approved isolated staging target and
authenticated scenario set; E7 is OPEN/NOT
STARTED. The audit prompt is
`docs/ANTIGRAVITY_SECURITY_AUDIT_PROMPT.md`.

## Historical R14 completion checkpoint (2026-12-24)

R14-A, R14-B, R14-C and aggregate R14 are **CLOSED/PASS** on owner-confirmed
evidence: **929 passed, 16 warnings in 2040.34 seconds**, full browser workflow
PASS, `r14b_c_disposable_acceptance=PASS`, and all preceding guarded phases
passed. The separately verified immutable migration ledger is **21/21** with
all 20 predecessors unchanged. This establishes **14/14 high-level roadmap
batches complete (100% local engineering/acceptance)**.

Production release is not implied: hosted CI, staging runtime and independent
security review, Python vulnerability/license scanning, and explicit production
authorization remain required. The 16 known Starlette/HTTPX compatibility
warnings remain maintenance debt, and the historical unguarded SessionLocal
incident remains UNCONFIRMED for identity and mutation absence. Affiliate
integration remains excluded and live payments remain disabled.

Next authorized sequence: expanded role/skill catalog; smart employer
job-creation enhancements; Razorpay sandbox integration. Each is a separate
approved implementation batch.

The E3 local foundation is now implemented but **OPEN**: Razorpay Test Mode is
explicitly disabled by default, uses the existing R12/R13 payment ledger and
has ten database-free adapter/webhook contracts. Owner-controlled sandbox
credentials, real transactions and webhook delivery are not present in this
workspace. E4 deployment, E5 independent security QA, E6 performance and E7
release acceptance remain separate gates; live activation is prohibited.

E1 India-first catalog import gate is **PASS** on owner-confirmed disposable
acceptance: fourteen database-independent and four PostgreSQL contracts,
initial and idempotent ESCO/O*NET imports, and actual count verification all
passed. ESCO counts are 3,039 occupations, 13,939 skills, 114,080 aliases and
126,051 relationships; O*NET counts are 1,016 occupations, 254 skills, 30,675
aliases and 121,884 relationships. Migration hashes are 22/22 with 21
predecessors unchanged. Indian NCO/NOS/NCVET-NQR/NCS sources remain
reference-only pending verified machine-readable redistribution permission.
Overall E1 remains open until the current 963-test backend (949 preserved
baseline plus three E2 contracts, one retained-profile regression and ten
database-free E3 contracts), the
isolated four-test E1 catalog browser gate, the two E2 employer/catalog browser
cases and retained R13 browser compatibility gate pass.
Historical migration profiles are identity-anchored rather than relative
slices, so migration 22 cannot move the R11/R12 boundaries.
The E1 owner wrapper performs a fresh-process, database-free provisioning
preflight before creating its unique disposable database and restores the
process-scoped MFA/session-security settings required by the approved R13
synthetic provisioning path. Secret values are never printed or regenerated.
The first browser attempt separately exposed a restore/override orchestration
failure and a hard-coded retained-database auth namespace. Both are corrected:
the E1 runner and launcher clear only dynamic database bindings during DPAPI
restore, check and propagate vault exit codes, rebind the exact unique
identity, set the explicit E1 profile, and accept a catalog identity only under
that profile. Automated startup suppresses browser auto-open. Local safety,
compile, hash and 949-item collection checks pass; fresh owner runtime remains
the E1 closure gate. The focused catalog workflow also corrected a confirmed
state handoff defect: the generated roadmap is persisted after server target
reconciliation, and all four E1 browser scenarios execute in the focused gate.

Role/skill catalog foundation is implemented locally in additive migration 22
(`20261225_01_role_skill_catalog`, SHA-256
`7ad9ea255249f5b6ab1bc6d2c9934a7db45c28d0e96989713be490ae2e509224`); all 21
predecessor migrations remain byte-for-byte unchanged. The owner-authorized
ESCO v1.2.1 and O*NET 31.1 archives have passed checksum, schema conversion,
guarded import, idempotent replay and actual disposable count verification.
E2 employer role-drafting foundations are now implemented locally without a
new migration: existing immutable draft JSON records source/version provenance,
reviewed required/preferred keys and bounded custom skills, and a recent-
TOTP/CSRF organization endpoint returns deterministic editable suggestions.
The 949-test baseline is preserved; three focused E2 contracts, one retained
profile transition regression and two employer/catalog browser cases are
additive. Employer PostgreSQL/browser runtime acceptance remains pending.
Razorpay
sandbox work remains a subsequent approved batch.
The first E2 browser attempt exposed and corrected the unique-database MFA
handoff and candidate bearer-propagation integration defects; owner E2 runtime
acceptance is still pending and no 401 is treated as authenticated tenant
isolation.

### Expanded commercial sequence (planning only)

- **E1 India-first catalog** — preserve ESCO/O*NET global/US imports and add
  reviewed Indian NCO-2015, NOS, NCVET/NQR KaushalVerse and NCS references only
  after exact reuse permission and machine-readable release verification.
- **E2 smart employer enhancements** — organization-scoped roles, reviewed
  required/preferred skills and editable deterministic job drafts.
- **E3 Razorpay sandbox** — sandbox-only provider adapter and payment tests; no
  live keys, charges or production activation.
- **E4 cloud/domain deployment** — staging, DNS/TLS and operations after
  eligibility and cost review.
- **E5 independent security QA** — external review of identity, tenancy,
  payments, privacy, catalog provenance and deployment.
- **E6 performance/load testing** — bounded catalog, matching, worker and
  payment-path load tests on disposable/staging resources.
- **E7 final release acceptance** — aggregate, browser, staging, recovery,
  security and explicit production-authorization gates.

Oracle Always Free is the preferred staging candidate, Cloudflare the preferred
edge-protection candidate and AWS an alternative pending verified eligibility
and cost analysis. No cloud resource is provisioned during E1.

## Historical R13 closure and R14 planning checkpoint (superseded, 2026-12-24)

R13.1 through R13.5 and aggregate R13 are **CLOSED/PASS** on final
owner-confirmed evidence: **879 passed, zero reported failures/errors, 16
warnings in 1236.20 seconds**, full browser workflow PASS and safe launcher
shutdown PASS. Disposable database guard and immutable migration hashes
**21/21** (20 predecessors unchanged) were verified separately in the guarded
acceptance; the final summary did not repeat those markers. Retained-fixture
backup, independent verification, upgrade, provisioning and verification
evidence is preserved, as are all historical failure records and corrections.

The active roadmap has **13/14 high-level batches complete (92.9%, rounded to
93%)**. R14 is the only remaining batch and R14-A is **IMPLEMENTED LOCALLY;
owner runtime acceptance pending**. The three-batch implementation plan is
`docs/R14_PRODUCTION_READINESS_PREFLIGHT.md`. Live payment/provider activation,
affiliate integration, irreversible deletion and external notification
delivery remain disabled. The prior unguarded `SessionLocal` incident remains
UNCONFIRMED for database identity and mutation absence.

## Historical R13.5 retained-fixture preparation checkpoint (superseded, 2026-12-24)

R13.1 is **CLOSED/PASS** on owner-confirmed **72 passed, zero
failures/errors/warnings in 221.08 seconds**. Separately verified integrity
evidence remains `pytest_database_guard=PASS` and immutable migration hashes
**19/19** with 18 predecessors unchanged; migration 19 SHA-256 is
`d238e229380657930063c40439fcb847eadeaa357c1d44e233700b2eb9de442b`.
R13.2 migration 20 is **CLOSED/PASS** on owner-confirmed **81 passed, zero
failures/errors/skips/warnings in 318.69 seconds**. The latest summary did not
repeat guard/hash markers; separately verified `pytest_database_guard=PASS` and
immutable migration hashes **20/20** with 19 predecessors unchanged remain the
authoritative evidence. The additive schema, owner-scoped privacy API,
fenced export/deletion workers and privacy/data page are accepted. Migration
20 SHA-256 is
`40627db715a695d32bb265b09860596462bee6bffc78e365252ab985b0027ca3` and all
19 predecessors remain unchanged. The unguarded `SessionLocal` incident
remains database-identity **UNCONFIRMED**. R13.3 organization closure is
**CLOSED/PASS** on owner-confirmed **88 passed, zero reported
failures/errors/skips/warnings in 400.83 seconds**. The latest summary did not
repeat guard/hash markers, so none are inferred from the count. R13.4 is
**CLOSED/PASS** on split owner evidence: 114 previously passing tests and a
corrected 52-test run passed in 62.88 seconds with no reported failures,
errors, skips or warnings. The latest summary omitted guard/hash markers;
separately verified migration hashes remain **21/21** with 20 predecessors
unchanged. The
approved additive migration 21 provides actor-bound idempotency, immutable
reconciliation evidence and processing-version fencing; its SHA-256 is
`78cfcd31f1f7c0b460d4477aede61472464afcd6ec7b7acf560a6cd0063ab6c8`.
No database or retained fixture operation has run in this session and no
production provider or entitlement activation is enabled.
R13.5 is **OPEN/PREPARED** with an R13-aware migration-18-to-21 retained
fixture wrapper, independent backup verification and four tagged browser
acceptance tests; owner backup approval is still required.

## Historical R12 closure and R13.1 implementation checkpoint (superseded, 2026-12-21)

R12.4, R12.5 and aggregate R12 are **CLOSED/PASS** for the approved
offline/disposable scope. Owner final evidence is **834 backend tests passed,
zero failures and 16 warnings in 1099.16 seconds**, full browser workflow PASS,
candidate browser **5/5**, subscription browser **3/3**, and prior targeted
regression **147/147 PASS**. Previously verified guarded evidence records
database guard PASS and immutable migration hashes **18/18** with 17
predecessors unchanged; the latest aggregate summary is not treated as a new
guard marker. The warnings are R14 maintenance debt, including Starlette
HTTP 422/413 and HTTPX TestClient compatibility deprecations.

The unguarded `SessionLocal` incident remains recorded with database identity
**UNCONFIRMED** and no independent no-mutation claim. R13.1 is implemented
offline at `docs/R13_DURABLE_TASKS_PRIVACY_PREFLIGHT.md`; migration 19 is not
applied here, and production deletion, external delivery and live
payment/provider activation require fresh approval.
All subsequent R12 entries are historical evidence superseded by this gate.

## Historical R12.4 acceptance-audit checkpoint (superseded, 2026-12-22)

Owner-confirmed offline compatibility passed **170/170** with zero
failures/errors/skips in 341.13 seconds; `pytest_database_guard=PASS` and
immutable migration hashes **18/18** (17 predecessors unchanged). The 11
Starlette 422/413 warnings remain R14 maintenance debt. R12.4 remains OPEN
pending browser runtime. Its authenticated plan read and server entitlement
gate have executable coverage; migration-17-to-18 retained-fixture tooling is
prepared but no database operation has run.
The post-audit targeted compatibility collection is **176 tests** and awaits
owner PostgreSQL execution for the six new gate/route/fixture regressions.

## R12.3 compatibility closure gate (2026-12-22)

Owner reported **161 passed, 0 failed, 0 errors, 0 skipped and 11 warnings in
340.12 seconds**, with `pytest_database_guard=PASS` and immutable migration
hashes **18/18**. R12.3 is **CLOSED/PASS**; the nine HTTP 422 and two HTTP 413
Starlette deprecations are R14 maintenance debt. R12.4 offline implementation
is authorized; live providers and migration 19 remain prohibited.

Older R12.3 OPEN/BLOCKED entries below are historical context and are
superseded by this current gate.

## R12.3 focused acceptance checkpoint (2026-12-21)

Owner-confirmed guarded runtime passed **39/39 focused PostgreSQL tests in
35.86 seconds**, with 7 non-blocking Starlette HTTP 422/413 deprecation
warnings. The accepted coverage includes causal revision and parent handling,
replay/conflict, refunds/reversals/chargebacks, concurrency, crash-safe
transaction boundaries, expiry and fail-closed entitlements. A new parent-state
regression raises the current focused collection to 40 and remains pending
owner execution. The compatibility manifest currently collects 161 tests;
R12.3 remains OPEN pending both gates, and R12.4 remains unimplemented.

## Historical R12.3/R12.4 status (superseded, 2026-12-21)

Owner-confirmed R12.3 focused runtime passed **39/39 PostgreSQL tests in 35.86
seconds**, with 7 non-blocking Starlette deprecation warnings and migration
integrity 18/18. A new causal-parent-state regression is collected locally
(40 focused tests) and remains pending owner execution; the compatibility
manifest currently collects 161 tests. R12.3 remains OPEN until those gates
pass. R12.4 documentation-only preflight is
`docs/R12_4_ENTITLEMENT_FRONTEND_PREFLIGHT.md`; implementation and production
payment/provider activation remain unauthorized.

> **Historical roadmap:** The owner-approved scope optimization preserves this
> reconstructed 20-phase roadmap for provenance, threat models and completed
> evidence. It is no longer the active delivery sequence. Current scope,
> exclusions, ten-module organization, estimates and ordered batches are in
> `OPTIMIZED_ACTIVE_ROADMAP.md`. In particular, historical Google OAuth, secure
> code execution, broad cloud-AI, Learning Marketplace and Certification
> Marketplace phases are excluded from the active plan unless separately
> re-approved.

## Status and provenance

This is the owner-approved **reconstructed 20-phase roadmap** derived from the
current repository, implemented functionality, security findings and production
readiness requirements. It is not represented as the recovered original
roadmap.

Current active-roadmap closure supersedes the older phase notes: R1-R13 are
closed for their approved offline/disposable scopes, with R12 accepted on the
owner-confirmed 834-test backend aggregate and full browser workflow. The
active roadmap therefore records **13 of 14 high-level batches closed (92.9%,
rounded to 93%)**; R13.1 through R13.5 are closed and R14 remains planned.
R13.4's 114-pass run and
corrected 52-test run are separate owner evidence; no single 166-test run is
claimed.
Production activation,
live providers, payment and credential-verification release gates remain open.
`docs/R12_SUBSCRIPTION_PAYMENT_PREFLIGHT.md` records the owner-accepted offline
R12.1 implementation. Migration 18 and read-only plan/entitlement boundaries
are accepted on 58/58 targeted tests, database guard PASS and migration ledger
18/18; all 17 predecessors remain unchanged. R12.2 offline command
implementation is **CLOSED/PASS** on owner-confirmed **81/81** guarded tests in
223.35 seconds with one non-blocking warning and migration ledger 18/18. It
remains limited to deterministic adapter and durable checkout/cancel/reconcile
commands. R12.3 signed offline webhook processing is **OPEN/BLOCKED for
acceptance reconciliation** under separate offline-only authorization. The
owner reports 90 passed, zero failures, seven warnings and migration 18/18;
required lifecycle-category evidence is not named. Its
bounded signature intake, immutable event ledger, reconciliation transitions
and fail-closed entitlement checks are implemented without migration 19.
R12.4 frontend/entitlement preflight is at
`docs/R12_4_ENTITLEMENT_FRONTEND_PREFLIGHT.md`. Providers, affiliate activation
and production monetization remain blocked.

- Phase 01: **PASS** under its completed security and integrity batches.
- Phase 02-A — Durable Resume Storage: **PASS** for offline implementation and
  runtime verification.
- Preserved Phase 02-A baseline: **266 passed, 2 warnings in 83.90s**.
- Latest confirmed backend baseline after Phase 03-A3: **283 passed, 2 warnings
  in 111.55s**.
- Phase 03-A1 through B4 and R4 are closed for their approved offline scopes.
  R5.1-R5.3 are CLOSED/PASS offline; the confirmed R5.3 backend baseline is 436
  passed. On 2026-12-03 the owner approved the exact R5.4 security policy and
  the documentation/schema preflight passed. R5.4b is CLOSED/PASS offline by
  owner confirmation: 8 focused, 64 targeted and 444 full-backend tests, all
  six migrations, final checks and cleanup passed. R5.4c is CLOSED/PASS offline
  by owner confirmation: 8 focused, 87 targeted and 452 full-backend tests plus
  final checks and cleanup. R5.4d is CLOSED/PASS offline by owner confirmation:
  9 focused, 96 targeted and 461 full-backend tests passed. R5.4e administrator
  bootstrap is CLOSED/PASS offline by owner confirmation: 9 focused, 105
  targeted and 470 full-backend tests passed. R5.4f aggregate security closure
  is CLOSED/PASS for its approved offline scope; no confirmed defect required a
  source change. R5.5 and aggregate R5 are CLOSED/PASS for the approved offline
  scope by owner confirmation: 9 focused, 121 targeted and 479 full-backend
  tests passed. Production work remains separately gated. The owner approved
  the R6 split and safety policy on 2026-12-04. R6.1's migration-managed active
  baseline is retained and R6.2 is CLOSED/PASS on the owner-confirmed 497-test
  backend regression. R6.3 application/target/company-role integrity, R6.4
  catalog/lifecycle/evidence integrity, R6.5 and aggregate R6 are CLOSED/PASS
  for the approved offline/disposable scope on the owner-confirmed **516
  passed, 2 warnings in 583.73 seconds**. Fresh aggregate static/collection and
  all ten immutable migration-hash gates pass. Production work remains
  separately gated.
- Active-roadmap R7.1-R7.4 are CLOSED/PASS for their prior automated/offline
  acceptance on the owner-confirmed **549 passed, 2 warnings in 585.73
  seconds** result, with
  frontend and immutable-hash gates preserved. Complete R7 acceptance is not
  claimed: the new authenticated Playwright/axe matrix and essential human
  screen-reader/visual-usability checks remain pending. Public installed-Edge
  axe execution passes; production readiness-sharing approval remains blocked.
  R8 is not started.
- Offline implementation completion never establishes production or live-provider
  readiness.

## Governance and cross-cutting requirements

- No phase or batch begins automatically. Approval of either roadmap does not
  approve a further implementation batch or any external integration.
- Privacy, consent, ownership and tenant isolation are mandatory from the first
  phase in which the affected data or tenant boundary is introduced; they are
  not deferred to the later privacy-consolidation phase.
- New schema work uses controlled, versioned migrations. Phase 03 may introduce
  identity-specific migrations before Phase 04 modernizes the remaining schema.
- Before installing a new dependency, record the need, alternatives,
  compatibility, transitive dependencies, commercial-license obligations and a
  current vulnerability review. Flag copyleft, source-available, custom,
  commercial or unknown licenses for explicit owner review.
- External providers require separate feature-specific sandbox, production and
  live-provider approval. Approval in one feature does not authorize another.
- Reuse the FastAPI modular monolith, PostgreSQL, React frontend and existing
  infrastructure. Add no paid service, unnecessary microservice or local AI
  inference.
- Use disposable PostgreSQL only for automated database tests. Use synthetic
  files and offline provider mocks unless a separately approved live gate says
  otherwise.
- Core features must work without optional providers or AI. Provider outages
  must not make unrelated core workflows unavailable.
- Applying for jobs and employer-required assessments remain free. Paid status,
  affiliate commission and subscription level must never influence hiring
  suitability.
- Candidate Pro INR 199/month, the proposed 50% first-month registration-day
  offer and employer pricing remain subject to explicit business approval
  before enablement or public representation.
- Hiring decisions require human review.
- Every implementation phase requires relevant unit, API, integration,
  authorization, ownership, concurrency, duplicate-prevention, failure-recovery,
  privacy and regression coverage; backend compilation; full backend regression
  from the preserved baseline; and `git diff --check`. Frontend changes also
  require typecheck, lint, build and relevant UI tests.

Reasoning-effort labels: **M** is focused bounded work, **H** is multi-module or
security-sensitive work, and **VH** is identity, tenancy, financial, external
verification or hostile-code work requiring several independently reviewed
decisions.

## Phase 01 — Completed Security and Integrity Foundation

### Objective

Preserve the completed authentication, recovery, authorization, ownership,
assessment, learning-integrity, AI-disablement and additional security-hardening
batches as the verified foundation.

### Status and acceptance

**PASS.** Existing evidence and limitations remain recorded in
`PROJECT_STATE.md` and `SESSION_HANDOFF.md`. Phase 01 is not reopened or
redefined by this reconstruction.

## Phase 02-A — Durable Resume Storage

### Objective

Provide provider-neutral, private, integrity-verified and recoverable resume
storage, safe deletion and synthetic historical-migration tooling.

### Status and acceptance

**PASS for offline implementation and runtime verification.** The confirmed
baseline is 266 backend tests passing with 2 warnings. Live S3 compatibility,
provider permissions, reconciliation scheduling, backup/restore, monitoring,
vulnerability scanning, licensing audit and actual historical migration remain
separately blocked production gates.

## Phase 03 — Central Identity, Email Verification, OAuth, MFA and Session Security

### Objective

Establish one centralized identity system for candidate, employer and
administrator portals before introducing employer tenancy, verification or
payments.

### Historical implementation status at reconstruction

This subsection preserves the baseline from which the historical phase was
reconstructed. Current R4/R5 status is recorded above and in the active roadmap.

Email/password registration and login, short-lived access tokens, refresh-token
rotation, logout, password recovery, role checks and refresh-session persistence
exist. Email verification, OAuth identities, employer identities, MFA, recovery
codes, centralized security events, callback replay prevention and immediate
access-token revocation do not. Browser bearer tokens are currently persisted in
`localStorage`. Authentication primitives are locally implemented rather than a
complete established OAuth/OIDC library stack.

### Ordered implementation batches

1. **03-A1 — Identity architecture and threat model — VH.** Define the trust
   model, identity/session boundaries, secure browser session design, account
   linking, recovery, privacy, consent, tenant context, abuse controls and
   migration invariants. Architecture only.
2. **03-A2 — Existing schema inventory and duplicate assessment — H.** Read-only
   inventory of accounts, normalized email collisions, refresh/reset records,
   roles, legacy identity remnants and migration preconditions. No merging or
   destructive cleanup.
3. **03-A3 — Versioned identity schema migration — VH.** Add normalized identity,
   verified-email, session/security-version, OAuth identity, verification
   challenge, MFA/recovery and security-event structures through an
   identity-specific versioned migration with preflight and recovery.
4. **03-B1 — Registration integrity and email identity synchronization — H.**
   Normalize every registration path, atomically create the least-privileged
   account and its unverified canonical email identity, rely on database
   uniqueness for concurrent duplicate safety, and keep public failures generic.
5. **03-B2 — Email verification challenges and consumption — H.** Add
   purpose-bound digest-only expiring challenges, replacement, one-time
   consumption and cross-account/replay protection without delivery coupling.
6. **03-B3 — Durable verification email delivery and recovery — H.** Persist
   verification intent before SMTP, implement bounded lease/retry/recovery and
   redaction, and remain offline/mock-only until separate SMTP approval. Phase
   13 later generalizes this into the shared job and notification framework.
   Ordered sub-batches are: **B3.1**, architecture and cryptography dependency
   review; **B3.2**, versioned schema migration plus lease ownership/fencing;
   **B3.3**, AEAD-protected payloads plus atomic challenge/intent creation; and
   **B3.4**, provider-independent worker, bounded retries, lease recovery and
   offline closure. Completing one sub-batch does not authorize the next.
7. **03-B4 — Verification enforcement and integration closure — H.** Apply the
   approved feature gates, preserve a safe historical-account rollout, and
   close verification integration, privacy and regression requirements.
8. **03-C — Session security and abuse controls — VH.** Immediate account/session
   revocation, refresh reuse detection, security-version checks, bounded
   PostgreSQL-backed abuse controls and secure session management.
9. **03-D — Google OAuth 2.0/OpenID Connect — VH.** Authorization Code with PKCE,
   state, nonce, issuer/audience/signature validation, stable issuer/subject
   identity, one-time callbacks and takeover-resistant linking.
10. **03-E — MFA and privileged-account recovery — VH.** Approved MFA method,
   protected recovery codes, step-up checks and mandatory MFA for administrators
   and recruiters. R5.4 policy uses current password plus one unused recovery
   code under account-owner authority, no quorum/bypass, a trusted offline-CLI
   enrollment-only administrator bootstrap credential, and ten-minute
   session/security-version-bound TOTP step-up. The exact additive sixth-schema
   proposal and sub-batch acceptance are in the active roadmap and identity
   threat model. Backend sub-batches through R5.4f are closed for their approved
   offline scopes; frontend and production activation remain unapproved.
11. **03-F — Frontend and closure — H.** Verification, OAuth, session and MFA UI;
   secure browser session integration; accessibility; integration and security
   closure.

### Dependencies, security and privacy

- Phase 03 may use controlled identity-specific migrations before Phase 04.
- Select established authentication/OIDC/MFA libraries only after dependency,
  security and license approval; do not install them during architecture review.
- Public registration can create only the least-privileged candidate identity.
- Never link accounts solely on an email claim or accept roles from OAuth
  profile data.
- Minimize OAuth scopes and store only required identity claims.
- Protect tokens, MFA secrets and recovery codes; never expose them in logs,
  URLs, analytics or API responses.
- Browser architecture must address XSS exposure, CSRF, token rotation, cookie
  attributes, logout, multi-tab behavior and frontend/backend origin boundaries.
- Minimal verification-email delivery must persist intent before SMTP I/O,
  support idempotency and bounded retry, and avoid account enumeration.
- Google sandbox and live enablement require separate feature-specific approval.

### Mandatory Phase 03 acceptance summary

Require duplicate/concurrent registration, verification expiry/replay,
session-revocation, refresh-reuse, OAuth state/nonce/token/callback/linking,
MFA/recovery, role-escalation, privacy, redaction and browser-session tests.
Use offline provider and SMTP mocks. Production email, Google and MFA readiness
remain separately gated.

### Cost and infrastructure

Use PostgreSQL for identity state, verification intents and initial abuse
controls. Do not add Redis, SMS MFA or a paid identity provider. Core
email/password authentication must remain available if Google is unavailable.

## Detailed acceptance criteria — Phase 03-A1 only

Phase 03-A1 is an architecture and threat-model batch. It introduces no schema,
runtime behavior, dependency or provider connection.

### Required deliverables

1. **Current-state identity data-flow map:** browser, FastAPI, PostgreSQL, SMTP
   and future Google boundaries; credentials/tokens crossing each boundary;
   persistence locations; trust assumptions; and data classification.
2. **Actor and tenant model:** candidate, recruiter, employer member,
   organization administrator, platform administrator, unauthenticated user and
   external provider. Define least privilege, prohibited role transitions and
   tenant-context selection.
3. **Identity model decision record:** account, email identity, OAuth identity,
   authentication session, verification challenge, MFA factor, recovery code,
   security event and organization membership responsibilities. Define canonical
   identifiers and uniqueness without finalizing DDL.
4. **Account-linking state machine:** explicit flows for password-to-Google,
   Google-to-existing-account and new-Google-account cases. Require an already
   authenticated session or separately verified proof; prohibit email-only
   linking and uncertain automatic merges.
5. **Session architecture decision:** access/refresh representation, rotation,
   immediate revocation, reuse detection, concurrent requests, account-wide
   logout and security-version behavior.
6. **Secure browser session decision:** compare the current `localStorage`
   bearer-token design with secure alternatives. Specify the chosen design,
   HttpOnly/Secure/SameSite behavior where cookies are used, CSRF controls,
   CORS/origin rules, token exposure, page refresh, multi-tab synchronization,
   logout and failure behavior.
7. **Verification and recovery architecture:** challenge entropy, digest-only
   persistence, expiry, one-time use, resend replacement, enumeration resistance,
   rate controls and minimal durable email-intent lifecycle.
8. **OAuth/OIDC threat model:** authorization-code interception, state/nonce
   mismatch, callback replay, mix-up, issuer/audience confusion, ID-token
   substitution, redirect manipulation and linking takeover.
9. **MFA and privileged-recovery architecture:** enrollment proof, step-up
   triggers, secret protection, recovery-code handling, factor replacement and
   mandatory administrator/recruiter policy.
10. **Privacy and consent assessment:** identity fields and purposes, retention,
    OAuth scopes, provider disclosure, user consent, account unlinking, export
    and deletion implications. Do not defer these decisions to Phase 14.
11. **Abuse and availability model:** credential stuffing, enumeration, reset and
    verification flooding, replay, denial-of-service lockouts and provider/email
    outages. Prefer PostgreSQL-backed multi-process controls without making the
    database an unbounded abuse sink.
12. **Migration invariants for A2/A3:** no account loss, no role elevation, no
    unreviewed merge, no plaintext secret migration, deterministic normalized
    identity, fail-closed collision handling and rollback/recovery expectations.
13. **Dependency decision record:** required capabilities, existing-library
    suitability, proposed minimal established libraries, version-pinning plan,
    transitive footprint, license obligations and vulnerability-review method.
    No installation occurs in A1.
14. **Test and traceability matrix:** map every threat and invariant to planned
    A2–F tests, including all mandatory identity tests in `AGENTS.md`.
15. **Operational and approval matrix:** separate offline tests, provider sandbox,
    SMTP production, Google production and full identity production gates.

### PASS criteria

- Every required deliverable is present, internally consistent and references
  actual repository behavior rather than assumed features.
- Candidate, employer/recruiter and administrator identity paths share one
  central system with explicit tenant and role boundaries.
- The selected browser session architecture materially addresses the current
  `localStorage` exposure and documents CSRF/XSS tradeoffs.
- Privacy, consent and tenant isolation are specified at identity creation and
  linking time.
- Minimal durable verification-email delivery has defined states, idempotency,
  retry bounds and redaction, with Phase 13 generalization clearly separated.
- A2/A3 preflight and migration invariants block ambiguous duplicates rather
  than merging or deleting them.
- New dependencies remain proposals until compatibility, license and current
  vulnerability evidence are reviewed and owner-approved.
- Live SMTP, Google and production identity enablement remain separately
  blocked.
- No source, schema, dependency, account or provider state is changed.

### FAIL or BLOCKED conditions

- **FAIL:** email-only linking, public privileged-role assignment, plaintext
  token/secret persistence, unresolved tenant ambiguity, provider tokens exposed
  to logs/URLs, or a design that requires local AI or a paid service.
- **BLOCKED:** an essential architecture decision depends on missing repository
  evidence or an owner business/security choice that would materially change
  A2/A3. Record the exact decision; do not guess.

### Required verification for A1

- Read-only repository and schema inspection.
- Documentation consistency and traceability review.
- `git diff --check` for documentation changes.
- No pytest runtime is required unless A1 reveals and corrects a documentation
  assertion tied to executable behavior. No application implementation is
  authorized.

## Phase 04 — Controlled Database Migrations and Data-Integrity Baseline

### Objective

Move legacy schema evolution from `create_all` and ad hoc `ALTER TABLE` checks
into controlled, versioned migrations before adding further domains.

### Status, batches and requirements

Complete for the approved offline/disposable R6 scope: the R6.1 active
baseline, resume/identity chain and R6.2-R6.4 integrity migrations have a
migration ledger; runtime ingestion performs
verification instead of DDL. The R6 inventory and remediation design are in
`R6_SCHEMA_INTEGRITY_PREFLIGHT.md`. R6.2 is owner-confirmed on 497 backend
tests; R6.3-R6.5 and aggregate R6 are owner-confirmed on 516 full-backend
passes. Batches are **04-A** complete inventory and
duplicate preflight (H), **04-B** migration-ledger modernization (H), **04-C**
safe backfills (VH), **04-D** reviewed constraints/indexes (VH), and **04-E**
upgrade/downgrade/backup recovery rehearsal (H). Preserve data, stop on
ambiguous duplicates and remove runtime DDL only after verified migration.

### Acceptance, testing and cost

Disposable PostgreSQL must pass legacy-state upgrades, idempotent re-upgrade,
failure rollback, concurrent-start protection, duplicate preflight and
schema/model consistency. PostgreSQL only; no new service is required.

## Phase 05 — Employer Organizations, Memberships and Verification

### Objective

Create tenant-safe employer organizations, recruiter memberships,
authorization and provider-neutral verification before recruitment access or
job publishing.

### Status, batches and requirements

Not implemented; existing companies are public catalog records, not legal
employer tenants. Batches: **05-A** legal identity/canonical organization model
(VH), **05-B** memberships/invitations/RBAC with mandatory recruiter MFA (VH),
**05-C** manual verification (H), **05-D** replaceable EntityLocker/MCA/GSTIN/
LLPIN/CIN/Udyam interfaces (VH), **05-E** employer portal and isolation closure
(H). Separate legal organization identity from catalog companies; verify
recruiter authority independently; never merge on name/domain alone.

### Acceptance, testing and cost

Test duplicate/concurrent organizations, memberships, invitations,
cross-organization access, verification expiry/revocation and unverified
recruitment denial. Manual verification can remain zero-cost; government-backed
claims require separate authorized live verification.

## Phase 06 — Employer Job Publishing and Recruitment Workspace

### Objective

Allow verified employers to create and manage trustworthy job listings without
weakening the existing candidate feed.

### Status, batches and requirements

Partial foundation: admin/Greenhouse jobs and lifecycle states exist; employer
ownership and publishing do not. Batches: **06-A** employer job drafts/version
history (H), **06-B** verified-organization publication authorization (VH),
**06-C** idempotent duplicate control (H), **06-D** employer management and
moderation UI (H), **06-E** feed compatibility closure (H). Preserve source
provenance, historical versions, safe URLs, moderation and tenant ownership.

### Acceptance, testing and cost

Test unverified publication denial, cross-organization mutation, concurrent
publication, closed-job behavior and audit history. Reuse PostgreSQL and the
modular monolith.

## Phase 07 — Applications, Hiring Workflow and Interview Scheduling

### Objective

Turn the candidate tracker into a tenant-safe candidate-to-employer workflow
while keeping applications free.

### Status, batches and requirements

Partial: owned tracking, stages, dates and concurrency-safe uniqueness for the
current scraped candidate tracker exist; employer submission, tenant-scoped
submission identity and booking inventory do not. Batches: **07-A** canonical application
identity (VH), **07-B** consented candidate submission/resume selection (H),
**07-C** employer workflow and human-review states (VH), **07-D** concurrency-safe
interview slots/bookings (VH), **07-E** UI and notification hooks (H). Enforce
privacy and tenant isolation on every applicant read. Never automate final
hiring decisions.

### Acceptance, testing and cost

Test duplicate/concurrent applications, cross-candidate/organization isolation,
concurrent bookings, withdrawal, closed jobs and resume-consent revocation.
PostgreSQL transactions are sufficient; calendar providers are optional and
separately gated.

## Phase 08 — Assessments and Verified Skill Evidence

### Objective

Separate practice, employer-required assessment, self-reported learning and
genuinely verified skill evidence.

### Status, batches and requirements

Partial: practice interviews/assessments, snapshots, deterministic scoring and
client-score rejection exist. Batches: **08-A** normalized/versioned definitions
(VH), **08-B** free employer assignments (H), **08-C** attempt timing/replay/
finality (VH), **08-D** evidence taxonomy and human-reviewed skill verification
(VH), **08-E** reporting/accessibility closure (H). Never equate learning,
purchase or uploaded certificates with verified skills. No untrusted execution
before Phase 16.

### Acceptance, testing and cost

Test concurrent start/submission, immutable assignments, cross-tenant access,
expiry/revocation, free entitlement and rubric/answer privacy. Deterministic
scoring remains zero-cost.

## Phase 09 — Academic Credentials and Enrollment Verification

### Objective

Add provider-independent, consent-based academic verification without
unsupported verification claims.

### Status, batches and requirements

Not implemented. Batches: **09-A** credential/institution/consent model (VH),
**09-B** self-report/manual review (H), **09-C** university-confirmed interface
(VH), **09-D** DigiLocker/NAD design and offline mocks (VH), **09-E** expiry,
revocation, disputes and UI closure (H). Distinguish credential, completed
degree, current enrollment and self-report. Do not collect government passwords,
OTPs or unnecessary Aadhaar data, and never send documents to AI.

### Acceptance, testing and cost

Test duplicate claims, expiry/revocation, consent withdrawal, provider outage,
reviewer authorization and cross-user isolation. Manual/offline work can remain
zero-cost; live government integration needs separate approval.

## Phase 10 — Plans, Subscriptions, Payments and Promotions

### Objective

Implement plan entitlements and payment integrity without allowing payment
status to influence hiring suitability.

### Status, batches and requirements

Not implemented. Batches: **10-A** provider-independent entitlements (VH),
**10-B** Candidate Free/Pro rules subject to business approval (H), **10-C**
promotion ledger subject to business approval (VH), **10-D** provider-neutral
payment/webhook interface (VH), **10-E** refunds/reconciliation/UI closure (VH).
Applications and employer-required assessments remain free. Payment events are
immutable and idempotent; pricing is configurable and never a suitability
signal.

### Acceptance, testing and cost

Test repeated/concurrent/out-of-order webhooks, repeated promotion redemption,
refunds, expiry and paid-status independence. No gateway selection, sandbox or
live payment is authorized without separate approval.

## Phase 11 — Authorized Job and Company Data Ingestion and Provenance

### Objective

Make job/company ingestion reliable, source-authorized,
provenance-preserving and schedulable.

### Status, batches and requirements

Partial: Greenhouse ingestion, catalogs, normalized identities, safe URLs and
idempotency tests exist. Batches: **11-A** source identity/provenance (H),
**11-B** job versioning and duplicate reconciliation (VH), **11-C** authorized
source registry (H), **11-D** bounded incremental synchronization (H), **11-E**
provider health and closure (H). Use only approved APIs/feeds and never bypass
access restrictions.

### Acceptance, testing and cost

Test duplicate/concurrent ingestion, pagination, retries, partial failure,
stale-job closure, provenance and unsafe URLs with bandwidth-bounded offline
mocks. Use approved free feeds only.

## Phase 12 — Candidate Matching, Career Roadmaps and Learning Integrity

### Objective

Normalize and version the target, matching, roadmap, learning and recommendation
pipeline while keeping it deterministic and explainable.

### Status, batches and requirements

Substantial foundation exists, but roadmap definitions are derived, active
target integrity is partly service-enforced and multi-target history is
incomplete. Batches: **12-A** versioned target/roadmap snapshots (VH), **12-B**
database membership integrity (H), **12-C** taxonomy/alias versioning (H),
**12-D** multi-target comparison (H), **12-E** explainability/bias/frontend
closure (H). Keep matching backend-controlled, deterministic and independent of
payment or commission.

### Acceptance, testing and cost

Test deterministic repeatability, concurrent target changes, cross-user
progress, duplicate aliases, reward replay/rollback and client-control
resistance. No AI or new infrastructure is required.

## Phase 13 — Durable Notifications, Scheduling and Reconciliation

### Objective

Generalize Phase 03's minimal verification-email durability and replace other
best-effort background work with restart-safe, idempotent operations.

### Status, batches and requirements

Partial: password email is in-process, job sync lacks a durable schedule and
resume reconciliation is implemented but unscheduled. Batches: **13-A** shared
PostgreSQL outbox/job ledger (VH), **13-B** generalized durable email delivery
(H), **13-C** job-sync leases/scheduling (H), **13-D** resume reconciliation
scheduling/recovery (VH), **13-E** dead-letter review, metrics and runbooks (H).
Persist intent before I/O; use bounded retries, leases, idempotency and
redaction.

### Acceptance, testing and cost

Test interruption, lease expiry, duplicate workers, retry classification,
email/sync idempotency and active-upload/migration exclusion. Prefer PostgreSQL
and an approved free scheduler; do not require Redis or a paid worker.

## Phase 14 — Privacy, Consent, Audit and Data Lifecycle

### Objective

Consolidate enforceable privacy, consent, retention, export, deletion and audit
behavior across all portals and verification domains.

### Status, batches and requirements

Partial controls exist, but there is no unified consent ledger, retention policy
or account-erasure workflow. Batches: **14-A** inventory/classification/retention
(H), **14-B** consent and purpose ledger (VH), **14-C** export/deletion/retention
exceptions (VH), **14-D** structured security/audit events (H), **14-E** admin
privacy closure (H). This phase consolidates controls; it does not excuse any
earlier phase from implementing privacy and tenant isolation when data is first
introduced.

### Acceptance, testing and cost

Test tenant-safe export/deletion, consent withdrawal, legal retention,
resume/account deletion recovery, audit authorization and sensitive-data scans.
No new infrastructure is required; legal review remains a commercial gate.

## Phase 15 — Production Reliability, Frontend Quality and Release Engineering

### Objective

Turn the verified implementation into an operable deployment with end-to-end,
accessibility, security, backup, recovery and monitoring evidence.

### Status, batches and requirements

Partial deployment/configuration exists; automated frontend/E2E, observability,
backup/restore, incident rehearsal and vulnerability evidence are incomplete.
Batches: **15-A** frontend test/accessibility/security baseline (H), **15-B**
end-to-end portal workflows (VH), **15-C** structured health/log/metrics (H),
**15-D** backup/restore/incident rehearsal (VH), **15-E** feature-specific live
infrastructure gates and release closure (VH).

### Acceptance, testing and cost

Require frontend quality gates, full backend/migration/E2E regression, bounded
load tests, backup restore, rollback and provider-failure injection. Live S3,
SMTP and every other feature provider retain independent approvals. Use free
platform capabilities where adequate.

## Phase 16 — Secure Isolated Code Execution

### Objective

Provide genuine isolation for untrusted candidate code. This is the only phase
authorized to replace the trusted-development-only runner boundary.

### Status, batches and requirements

Not implemented; the current host-subprocess runner is not a sandbox and remains
disabled in production. Batches: **16-A** threat model/isolation architecture
(VH), **16-B** ephemeral execution boundary/images (VH), **16-C** CPU/memory/
process/filesystem/time/network limits (VH), **16-D** queue/quotas/cleanup (VH),
**16-E** adversarial testing and production decision (VH). No application
credentials, database or metadata-service access is permitted.

### Acceptance, testing and cost

Test escapes, fork bombs, exhaustion, network/filesystem access, secret access,
cleanup and tenant isolation. Production may remain BLOCKED because safe hostile
execution may require approved non-free infrastructure.

## Phase 17 — Provider-Independent Cloud AI Assistance

### Objective

Optionally add privacy-reviewed cloud AI enhancements while preserving the
deterministic non-AI core.

### Status, batches and requirements

Disabled scaffold only. Batches: **17-A** use cases/data threat model (VH),
**17-B** provider-neutral interface/fallback (H), **17-C** consent/redaction/
quotas/timeouts (VH), **17-D** offline quality evaluation (H), **17-E** separate
provider sandbox/live gate (VH). Cloud-hosted inference only; no resume or
verification document transmission without separately approved purpose and
consent; no automated final hiring decision.

### Acceptance, testing and cost

Test disabled defaults, redaction, quotas, timeout/failure, deterministic
fallback, bias and hallucination. No local models. Live use remains blocked
without an approved no-cost provider and privacy terms.

## Phase 18 — Controlled Beta and Commercial Readiness

### Objective

Run a controlled release gate after core security, tenancy, integrity and
operations are complete.

### Status, batches and requirements

Not ready. Batches: **18-A** release-gate matrix (H), **18-B** synthetic staging
and beta rehearsal (VH), **18-C** security/privacy/dependency/licensing audits
(VH), **18-D** operational sign-off (VH), **18-E** go/no-go review (VH). Clearly
separate offline, staging and production evidence; close or explicitly block
every mandatory gate.

### Acceptance, testing and cost

Require all backend/frontend/migration/E2E/concurrency/authorization/privacy/
backup/incident gates, feature-specific provider approvals and no unresolved
critical/high security issue. Complete copyright, dependency-license,
attribution and content-rights audit is mandatory. A limited beta may use free
infrastructure only after capacity and availability risks are accepted.

## Phase 19 — Learning Marketplace

### Objective

Add a provider-independent learning marketplace that reuses the existing
skill-gap, target-job, learning-resource and roadmap capabilities.

### Status, batches and requirements

Adjacent learning foundations exist; marketplace catalogs and affiliate events
do not. Batches: **19-A** provider/catalog/provenance model (H), **19-B**
authorized feed/deduplication (VH), **19-C** commission-independent ranking
(VH), **19-D** safe redirects/clicks/conversions/refunds/commissions (VH),
**19-E** disclosures/free alternatives/closure (H). Use only approved programs,
APIs, feeds and links; preserve provider identity and legitimate versions;
never imply a partnership.

### Acceptance, testing and cost

Test duplicate courses/events, redirect allowlists, repeated/out-of-order
conversion/refund events, provider outage and proof that commission cannot
affect organic ranking. Affiliate enablement requires separate approval; no
paid catalog is authorized.

## Phase 20 — Certification Marketplace

### Objective

Add a separately governed professional-certification catalog and verification
workflow without conflating certifications with course completion, academic
credentials or demonstrated skills.

### Status, batches and requirements

Not implemented. Batches: **20-A** issuer/certification/provenance model (VH),
**20-B** authorized catalog/deduplication (H), **20-C** consented verification
adapters (VH), **20-D** revocation/expiry/disputes (VH), **20-E** marketplace
links/disclosures/closure (H). Never award verified skill from purchase,
attendance, completion or upload alone. Never automatically merge uncertain
credentials. Apply Phase 19 affiliate and ranking rules where relevant.

### Acceptance, testing and cost

Test duplicate claims, expiry/revocation/failure, provider outage, consent,
cross-user isolation and false-claim prevention. Live issuer verification and
affiliate activation require separate approval; offline catalog work can remain
zero-cost.

## Outstanding production blockers preserved

- Live S3-compatible provider selection and compatibility.
- Private bucket policy, least-privilege credentials and provider permissions.
- Scheduled resume reconciliation, backup/restore, monitoring and incident
  response evidence.
- Current dependency vulnerability scanning.
- Complete copyright, dependency-license, attribution and third-party
  content-rights audit.
- Approval for actual historical resume inventory or migration.
- Durable general notification delivery and verified live SMTP behavior.
- Centralized verified identity production activation, privileged-MFA staging,
  key and bootstrap-credential custody, operator procedure and administrator-
  bootstrap production approval. OAuth remains an excluded historical option
  unless re-approved.
- Separate sandbox/live approval for government verification, payment, any
  future focused AI, certification and any other approved provider.
- Production deployment, controlled beta and commercial launch approval.

Historical OAuth, affiliate-marketplace and isolated-code-execution gates are
not active production blockers because those capabilities are excluded from
the optimized scope. They become relevant only after a future explicit scope
change.

## Next approval gate

R5-R7 are CLOSED/PASS for their approved automated/offline scopes. Aggregate
R7 is supported by the owner-confirmed 549 passed, 2 warnings in 585.73
seconds, preserved frontend/static evidence and all ten immutable migration
hashes. Complete R7 acceptance remains BLOCKED on the mandatory manual browser
accessibility/responsive matrix; production readiness sharing remains
offline-only and unapproved. Stop before R8. Main-database access, production
CLI use, production keys and provider activation remain unauthorized until
separately approved.
# Current delivery gate (2026-12-22)

R12.3 is CLOSED/PASS: 161/161 guarded compatibility tests, database guard PASS
and migration hashes 18/18. The 11 Starlette HTTP 422/413 warnings are recorded
as R14 maintenance debt. R12.4 offline entitlement/frontend implementation is
now authorized; R12.5 remains out of scope.
