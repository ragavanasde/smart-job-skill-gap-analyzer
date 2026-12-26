# R12.4 Subscription, Entitlement and Billing Frontend Preflight

## R12.4 comprehensive browser stabilization (2026-12-22)

The populated candidate billing run exposed a third confirmed DOM contract
defect: the Free plan title and its Free price were both represented as
heading/text content with the same accessible text. The price now retains the
visual h5 styling but renders as paragraph metadata. The browser acceptance
maps each assertion to a direct plan card, verifies unique Free/Premium titles,
INR 199/month and MONTH metadata, non-empty server feature lists, employer
organization selection and an enabled offline checkout action.

`run-e2e.ps1` retains fail-fast behavior for normal acceptance. When the
explicit `SJSG_E2E_DIAGNOSTIC=1` flag is set for the R12 spec, it removes only
the early `--max-failures=1` stop so all three independent scenarios are
attempted in the existing one-worker isolated context. The Playwright result
still controls the exit code, and diagnostics remain sanitized.

Local lint, build, E2E TypeScript, Python compilation, PowerShell parsing,
frontend contracts, Playwright collection, migration hashes 18/18 and diff
validation pass. R12.4 remains OPEN pending owner browser evidence.

## R12.4 browser contract audit (2026-12-22)

The latest owner run passed the page-region assertion and then reported 25
`listitem` descendants. This is the expected DOM composition of two direct
server-owned candidate plan cards plus 23 nested feature bullets (11 on Free,
12 on Premium), not a 25-plan catalog. The browser contract now counts only
direct children of the accessible candidate plan collection and checks the
Free/Premium identities and INR 199/month price separately. Employer context
selection is asserted through the Billing context combobox value rather than
a page-wide text match.

The previous diagnostic flags were also reconciled. The Subscription surface
uses an implicitly named `<section aria-labelledby="subscription-heading">`,
so a literal `[role="region"]` DOM query was false even though the accessible
region was valid. The diagnostic now recognizes both forms. Its error state is
scoped to alerts inside that section; global alerts such as the email
verification disclosure are reported only as a sanitized count and do not
masquerade as billing failures. Plan response item counts and direct rendered
plan counts are likewise emitted without response bodies or sensitive data.

Local lint, build, E2E TypeScript, Python compilation, direct R12 frontend
contracts, 3-test Playwright collection, migration hashes 18/18 and
`git diff --check` pass. No database or browser runtime was executed locally;
R12.4 remains OPEN pending owner focused browser and aggregate evidence.

## Focused browser correction (2026-12-22)

The first owner R12 browser run reached all infrastructure, migration, fixture
and launcher guards but could not find the Subscription page region. Source
tracing confirmed that the initial candidate page-load requests were aborted by
the organization-entitlement effect's unconditional shared-scope clear. The
effect now uses request-local cancellation for employer context/organization
changes, and shared clearing runs only on an actual audience change or session
scope change. This preserves fail-closed logout and tenant isolation while
allowing the initial candidate catalog and free entitlement to render.

The opt-in diagnostics now expose only allowlisted HTTP status/schema results
and route/auth/render booleans (`subscription_ui`); no response body, header,
credential, identifier or signing material is emitted. Local lint, build,
E2E TypeScript, Python compilation, PowerShell parsing, migration hashes
18/18, direct contract checks and 3-test Playwright collection pass. R12.4
remains OPEN until the owner reruns the 3-test real-backend browser spec and
then the clean aggregate.

## R12.4 audit and retained-fixture tooling update (2026-12-22)

Owner runtime compatibility is recorded as **170 passed, zero
failures/errors/skips in 341.13 seconds**, with `pytest_database_guard=PASS`
and immutable migration hashes **18/18**; the 11 Starlette HTTP 422/413
deprecations remain R14 maintenance debt. The audit corrected the plan-catalog
read contract to require an authenticated candidate/employer session and added
executable central-gate tests. No UI flag is authority, no premium feature is
exposed by an ungated route, and free discovery/applications/assessments,
learning, credentials and recruitment remain independent of entitlement.

R12.4 remains **OPEN** pending browser runtime. R12 retained-fixture tooling is
prepared only: the R12 profile reuses R11 backup/restore infrastructure,
requires stopped writers, exact `sjsg_e2e_r7_isolated` identity, migration-17
source ledger, independent manifest verification and exact 17-to-18/restore
approval tokens. Provisioning is read-only and idempotent: migration-18 plan
seed plus existing R11 identities/credential/catalog are verified without
creating subscription or payment evidence. The offline signing key is
process-scoped and production-disabled. No retained operation has executed.
The post-audit targeted compatibility collection is **176 tests**; the prior
170-test owner result remains valid historical evidence, while the six new
gate/route/fixture regressions require a fresh guarded owner run.

## Status and evidence boundary

Prepared 2026-12-21 after the owner-reported R12.3 offline run (**90 passed,
0 failed, 7 warnings in 127.93 seconds**), ephemeral webhook-key provisioning
success and migration ledger **18/18 PASS**. The seven warnings are retained as
non-blocking framework-maintenance debt; their individual text was not supplied
with the owner result. R12.3 is **CLOSED/PASS** on the final guarded
compatibility run; the owner supplied the complete lifecycle evidence for
identifies the executed lifecycle tests (or supplies equivalent evidence) for
concurrency, causal ordering, replay/conflict handling, refunds, reversals,
chargebacks, crash recovery and entitlement denial. Source inspection shows the
current local webhook contract tests cover bounded parsing/signatures and
fail-closed configuration, but do not by themselves prove that full matrix.

R12.4 is **AUTHORIZED FOR OFFLINE IMPLEMENTATION**. It adds no migration,
provider, affiliate link or production payment activation. Migration 18 and all
seventeen predecessor hashes remain immutable;
the retained browser fixture remains at migration 17 and the disposable current
schema is migration 18.

## Existing reusable surface

## R12.4 implementation checkpoint (2026-12-22)

The approved offline implementation is present without migration 19. The
existing entitlement service now exposes a central server-side
`entitlement_allows_feature`/`require_entitled_feature` gate that accepts only
session-derived ownership and ACTIVE/CANCEL_AT_PERIOD_END entitlement states.
The entitlement response also carries server-derived subscription public ID and
state version for explicit cancel/reconcile commands; the free baseline never
grants premium. A typed `subscriptionApi.ts` preserves CSRF, abort signals,
payload-bound idempotency keys and command receipts. `Subscription.tsx` is the
single responsive billing surface with candidate and employer context, offline
disclosure, all fail-closed lifecycle states, no persistent payment data,
tenant/logout stale-response cleanup and accessible plan controls. No card,
UPI, provider redirect, webhook or external request is added.

The browser runner now registers `r12-subscription.spec.ts`; it contains three
real-backend acceptance tests for the server catalog/free baseline, employer
OWNER/TOTP gating and axe/accessibility/external-request boundaries. The
current retained browser fixture remains at migration 17, so those tests are
**BLOCKED for runtime execution** until a separately approved migration-18
fixture is available; no fixture operation was performed here.

Database-independent evidence: frontend lint PASS, production build PASS, E2E
TypeScript PASS, Playwright collection PASS (**26 tests, one worker**), Python
compilation PASS, migration hashes **18/18 PASS**, `git diff --check` PASS, and
the eleven new API/UI contract checks pass when invoked directly. Guarded
PostgreSQL execution is not claimed here because `TEST_DATABASE_URL` is absent
in this environment.

- `app/api/subscription_api.py` already exposes plan reads, candidate and
  organization entitlement reads, offline checkout/cancel/reconcile commands,
  and the signed webhook route. No duplicate billing API should be created.
- `app/services/subscription_service.py` derives free baselines and fails closed
  for expiry, financial reconciliation, invalid plan snapshots and inactive or
  unverified organizations.
- `app/services/subscription_command_service.py` and
  `app/services/payment_webhook_service.py` provide durable command/event
  boundaries, actor-bound idempotency, explicit ambiguous states and sanitized
  receipts. R12.4 consumes these contracts; it does not move provider calls into
  the browser.
- Existing authenticated session, CSRF, recent-TOTP, organization-membership,
  sensitive-request and MUI accessibility infrastructure is mandatory.
- No billing frontend currently exists. R12.4 must extend existing navigation
  and typed API-client patterns rather than introduce a second entitlement store.

## Server-owned feature matrix

The migration-18 catalog is authoritative. Amounts are INR minor units and are
configuration, not validated market pricing: candidate premium is ₹199/month
(19,900) or ₹1,999/year (199,900); employer premium is ₹999/month (99,900) or
₹9,999/year (999,900). Free plans are ₹0. The UI must display the server
response and never calculate or accept client prices.

| Audience | Free baseline | Premium additions | Always free / never paywalled |
|---|---|---|---|
| Candidate | `CORE_AUTH`, `RESUME_STORAGE`, `TARGET_GAP_ANALYSIS`, `JOB_DISCOVERY`, `JOB_APPLICATIONS`, `REQUIRED_ASSESSMENTS`, `ROADMAP_PROGRESS`, `CODING_PRACTICE`, `MOCK_INTERVIEW`, `LEARNING_RECOMMENDATIONS`, `CREDENTIAL_TRACKING` | `PREMIUM_HISTORY_VIEW` | Job discovery, applying, employer-required assessments, safety controls, target/gap analysis, learning alternatives, credentials and hiring suitability |
| Employer organization | `ORG_ONBOARDING`, `ORG_RBAC`, `JOB_DRAFTS`, `JOB_PUBLICATION`, `CONSENTED_RECRUITMENT`, `HUMAN_REVIEW` | `PREMIUM_OPERATIONAL_SUMMARIES` | Legal-tenant authorization, candidate consent/privacy boundaries, human review, publication safety and existing audit evidence |

Premium never changes ranking, matching, candidate visibility, hiring,
credential verification, consent, MFA, tenant isolation or safety enforcement.
Unknown/missing entitlement data fails closed to the free baseline or a
reconciliation-required state; it is not treated as premium.

## R12.4 contracts and authorization

The frontend may call existing plan, candidate-entitlement and organization-
entitlement reads plus the approved checkout, cancellation and reconciliation
commands. A typed client must preserve server payloads, command IDs, versions
and idempotency keys. It must not send user IDs, organization authority, roles,
prices, feature lists or payment instruments as proof.

| Operation | Required authority | Step-up and replay rule |
|---|---|---|
| Read plans / candidate entitlement | Authenticated session | Clear on logout; no premium assumption during loading |
| Read organization entitlement | Active member of that organization | Backend derives tenant; inactive/closed/unverified organization is free/fail-closed |
| Candidate checkout/cancel/reconcile | Candidate session owner | CSRF; exact command key/payload replay; recheck session on replay |
| Employer checkout/cancel/reconcile | Active organization OWNER | CSRF and recent TOTP for each financial mutation; recheck membership, organization state and session on replay |
| Webhook status shown to UI | Server receipt only | Never accept browser-supplied provider status; ambiguous/unknown blocks premium |

Every affected backend endpoint that gates premium must call the authoritative
entitlement service at the service/repository boundary, not trust a React flag.
This includes any future premium-history read, operational-summary read,
subscription status, checkout/cancel/reconcile command, and existing employer
organization routes. Free discovery, applications, assessments, learning,
credential and recruitment endpoints must remain usable without premium and
must not receive subscription state as ranking or authorization input.

## Frontend workflows and state model

Add one accessible billing area with candidate and organization context chosen
from authenticated server state. It presents plans, current entitlement,
checkout intent, cancellation and reconciliation status; it does not collect
card/UPI details or claim that a redirect/authorization grants premium.

Each workflow has explicit states: loading (no privileged controls), empty
(free baseline/no subscription), active, pending/provider-requested,
cancel-at-period-end, expired, revoked, past-due, reconciliation-required,
failed/definitive rejection, unknown/ambiguous, unauthorized, and network/API
error. Unknown and reconciliation-required states show a safe explanation and
no premium controls that could imply access. Cancellation never extends the
period or erases evidence. A successful checkout command is shown as pending
until a confirmed entitlement read says active.

Mutations use a stable payload-bound idempotency key for an exact retry. A
changed payload, stale version, authorization loss or tenant switch creates no
automatic retry; the UI clears sensitive state and requires a fresh explicit
command. Logout, account change, membership revocation and organization switch
abort or ignore stale requests, clear entitlement/receipt/command state and
revoke any temporary object URLs. No payment or provider secrets are persisted
in local/session storage, URLs, diagnostics or browser artifacts.

The offline demonstration banner must state that the adapter and webhook flow
are deterministic local tests only, no real charge is made, no payment
instrument is accepted, and production providers/monetization are disabled.

## Accessibility and privacy acceptance

Reuse MUI tokens with WCAG AA contrast, semantic headings, named regions,
keyboard-operable plan selection and dialogs, visible focus, live status/error
announcements, responsive layouts at 320/768/1280px and screen-reader labels.
Do not rely on color alone for entitlement or payment state. Error text must be
sanitized and must not expose signatures, event bodies, provider IDs, prices
other than the server catalog, evidence URLs or personal data.

## Ordered implementation batches

### R12.4.1 — Typed read clients and entitlement shell

Add typed plan/entitlement clients and a read-only billing shell using existing
session/tenant state. Acceptance: exact OpenAPI schemas, free baseline and all
state renderings, logout/tenant-switch clearing, no persistent secrets, frontend
lint/typecheck/build and focused API contracts.

### R12.4.2 — Offline checkout and cancellation UX

Wire approved command endpoints with CSRF, recent-TOTP prompts for employer
owners, stable idempotency and stale-version conflict handling. Acceptance:
no premature premium, exact retry/conflict behavior, authorization loss,
loading/error/ambiguous states, and backend behavioral tests against disposable
PostgreSQL.

### R12.4.3 — Reconciliation and lifecycle presentation

Present webhook receipts/status without exposing evidence and provide an
explicit authorized reconciliation action for UNKNOWN states. Acceptance:
duplicate/out-of-order/refund/reversal/chargeback outcomes remain fail-closed;
expiry and cancellation are reflected immediately; no silent reactivation.

### R12.4.4 — Compatibility, accessibility and aggregate gate

Audit every route allowlist, free workflow, historical migration boundary,
retained-fixture assumption and browser runner. Add deterministic browser
coverage for candidate/employer flows, tenant switching, logout, stale
responses, accessibility and responsive states. Acceptance requires backend
focused tests, frontend lint/typecheck/build, E2E TypeScript, Playwright
collection, migration hashes 18/18 and one clean guarded aggregate. Retained
fixture changes require separate owner approval; no upgrade is implied here.

## Regression matrix and release restrictions

Required tests include ownership/tenant denial, CSRF and recent-TOTP loss,
exact and conflicting idempotency, concurrent checkout/cancel, stale versions,
provider-requested and UNKNOWN states, expiry/cancellation/revocation,
duplicate/out-of-order webhook effects, partial/full refund, reversal,
chargeback, crash recovery and entitlement denial. Tests must exercise real
serialized API responses and transaction boundaries, not source-string claims.

Affiliate links remain disabled; no click tracking, commission, live provider,
payment instrument, production webhook or retained-fixture migration is
authorized. Production activation additionally requires legal/tax/privacy,
backup/restore, incident-response and provider approval gates outside R12.4.

## Owner approval gates and unresolved risks

Before R12.4.1 approve this matrix, the exact UI route/surface, offline
disclosure wording and the existing API compatibility contract. Before any
retained-fixture operation approve a separate backup/verification/upgrade plan.
Open risks are incomplete owner evidence for the R12.3 lifecycle submatrix,
framework deprecation warnings, and the need to validate billing UX against
real authenticated disposable PostgreSQL responses without exposing secrets.

**Result: R12.4 preflight approved; implementation OPEN pending focused owner
runtime verification.**
