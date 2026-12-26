# R10.5 Frontend and Aggregate Acceptance Preflight

## Approval status and boundary

Prepared 2026-12-18 after owner-confirmed R10.4 closure. R10.5 is now
**CLOSED/PASS** on owner-confirmed aggregate evidence. No migration 17 was
created, and production activation remains separately gated.

R10.5 completes only the accessible browser presentation and aggregate
acceptance of the R10.1-R10.4 backend. It adds no feature schema and proposes
no seventeenth migration. All sixteen migration files and hashes remain
immutable. Production publishing and recruitment, live verification, job-feed,
email/calendar and other provider integrations remain disabled.

## Confirmed foundation and current gaps

### Formal closure checkpoint (2026-12-19)

Owner’s clean `test-all.cmd` aggregate passed with **713 Python tests and 9
non-blocking warnings in 891.53 seconds** and `[sjsg-e2e] Full browser workflow
PASS`. Previously verified 18/18 browser tests, retained-fixture
backup/restore/upgrade/provisioning, launcher lifecycle, database isolation and
16/16 migration hashes complete the acceptance record. R10.5 is closed; no
further runtime work is required in this batch.

### Conditional implementation checkpoint (2026-12-18)

The approved frontend and compatibility work is present. Non-database checks
are PASS: frontend lint, production build, E2E TypeScript, Python compilation,
guarded OpenAPI import, six PowerShell script parses, immutable migration
hashes 16/16, nine frontend contract checks, and Playwright collection of 18
tests with one worker. Runtime acceptance is not claimed: no DPAPI restoration,
database upgrade, fixture provisioning, browser execution or full pytest run
was performed by Codex.

- R10.1-R10.4 are closed. R10.4 owner acceptance is database guard PASS and
  52/52 focused tests with five non-blocking deprecation warnings in 168.89
  seconds; migration integrity is 16/16.
- The backend already owns tenant job drafts/revisions, verified publication
  lifecycle, candidate consent/withdrawal/receipts, revocable disclosure,
  paginated applicant access, human-controlled recruitment transitions,
  candidate-safe status and audited resume release.
- The working tree now presents typed employer job/publication and recruitment
  clients, employer draft/publication and applicant workspaces, candidate
  consent/submission/status/withdrawal controls, navigation, and generation-
  bound sensitive-response cancellation. These surfaces remain backend-
  authorized and are not runtime-accepted until the guarded browser run.
- The candidate job feed and private application tracker must remain compatible.
  A private tracker is not an employer submission, and imported/Greenhouse jobs
  must not acquire employer controls.
- The retained `sjsg_e2e_r7_isolated` browser fixture is owner-confirmed at the
  exact twelve-migration R9 ledger. Source guards understand sixteen migrations,
  but the retained database has deliberately not been upgraded.

## Proposed implementation surfaces

The exact split may be adjusted during implementation if it reduces duplication
without broad refactoring. The expected files are:

- add typed clients such as `frontend/src/api/employerJobsApi.ts`,
  `frontend/src/api/jobSubmissionsApi.ts` and
  `frontend/src/api/employerRecruitmentApi.ts`; reuse the existing session,
  CSRF, MFA and error handling in `api.ts`, `mfaApi.ts` and
  `organizationApi.ts`;
- add focused pages/components for employer jobs and applicants, and candidate
  consent/receipt/status/withdrawal; likely
  `frontend/src/pages/EmployerJobs.tsx`,
  `frontend/src/pages/EmployerRecruitment.tsx` and small submission/status
  components rather than expanding one page indefinitely;
- update `frontend/src/pages/EmployerOrganizations.tsx`, `Jobs.tsx` and
  `ApplicationTracker.tsx` only where navigation, eligible-job submission or
  candidate-visible status must be connected;
- update `frontend/src/routes/AppRoutes.tsx` and
  `frontend/src/navigation/navigation.ts` for named, protected, keyboard-
  reachable routes. Frontend route visibility is never authorization;
- add a synthetic `frontend/e2e/specs/employer-recruitment.spec.ts` (or an
  equivalently bounded split) and update existing navigation/accessibility
  specs only for the new routes;
- extend `scripts/provision_isolated_e2e.py` and its read-only verification for
  deterministic R10 organization, membership, verification, publication,
  candidate consent and recruitment fixtures while preserving every existing
  fixture identity and history;
- add or amend narrowly scoped frontend/API-contract tests where browser-facing
  compatibility is otherwise unproved; backend production files may change
  only for a confirmed compatibility defect, not to duplicate authorization in
  the UI; and
- update `AGENTS.md`, `docs/PROJECT_STATE.md`, `docs/SESSION_HANDOFF.md`, this
  preflight and `docs/OPTIMIZED_ACTIVE_ROADMAP.md` with actual evidence.

No dependency is proposed. Existing React 19, TypeScript, Material UI,
Playwright, axe, FastAPI, session/MFA and PostgreSQL infrastructure is required.

## Required user workflows

### Employer jobs and recruitment

- An active organization member can view only server-returned tenant resources.
  Draft creation/revision, revision history, publication update, close and
  explicit reactivation reflect the backend role matrix and state versions.
- Publication controls explain active/verified organization and MFA
  requirements without exposing legal identifiers or verification evidence.
  Eligibility loss removes public visibility and denies recruitment immediately;
  restoration never silently republishes a job or restores an interview link.
- Authorized OWNER, ADMIN and RECRUITER users receive only the actions allowed
  by the backend. Applicant pages are bounded and paginated. Detail and resume
  release occur only after successful server authorization and access-ledger
  commit; the UI must not claim that a recipient viewed the content.
- Stage changes are explicitly human actions, carry the current state version,
  use payload-bound idempotency and present conflict/stale-state recovery.
  Interview destinations are rendered only from current authorized state as
  validated HTTPS links, never copied into analytics, storage or error output.

### Candidate consent, status and withdrawal

- Only an eligible, currently published first-party employer job presents a
  submit action. Imported/catalog jobs retain their existing target/tracker
  behavior and never display synthetic employer authority.
- Submission requires an affirmative, unbundled consent action, a supported
  policy version, the exact disclosure scope and either an owned available
  resume or the bounded server-derived profile option. No checkbox is
  preselected. The client never supplies candidate identity, tenant authority,
  resume digest, snapshot fields, timestamps or premium status.
- The confirmation identifies the employer, job, selected material and
  disclosed field categories, while excluding resume bodies, private notes,
  authentication material and other applications. Retries use a stable
  per-command idempotency key and the same canonical payload.
- The candidate can view an own receipt and safe recruitment status separately
  from the private application tracker. Employer stages cannot be edited by the
  candidate and tracker stages cannot be presented as employer decisions.
- Withdrawal requires explicit confirmation, is available even after employer
  eligibility loss, and immediately removes disclosure/interview access after
  commit. A terminal withdrawal is not silently restored; a retry shows the
  recorded result without recreating disclosure.

## Authorization, privacy and accessibility contract

1. The backend remains authoritative for tenant, role, active membership,
   organization/verification state, session, current/recent TOTP and resource
   ownership. Client organization IDs, roles, hidden buttons and route guards
   never prove authority.
2. Reads fail closed after session revocation, membership removal/downgrade,
   organization or publication ineligibility, withdrawal, resume unavailability
   or verification-epoch change. Mutations surface 401/403/404/409 responses
   without disclosing whether another tenant's resource exists.
3. Recent-MFA mutations reuse `MfaStepUpDialog` and the existing CSRF-bound
   challenge. The original operation is retried only once with its original
   payload/idempotency identity after successful step-up; stale authorization
   is rechecked by the backend.
4. UI models are explicit response allowlists. They exclude private tracker
   notes/history, other applications, non-consented profile/resume data,
   verification documents, access-ledger internals, session/MFA material and
   premium/subscription data. Browser logs, local/session storage, traces,
   screenshots and reports must not contain resume contents, contact data,
   interview URLs, tokens, TOTP values or secrets.
5. New pages require semantic headings/landmarks, associated labels and errors,
   logical focus after dialogs and mutations, full keyboard operation, visible
   focus, status announcements, non-color-only state, responsive layout and
   WCAG AA contrast in light/dark themes. Axe rules may not be disabled or
   elements excluded to obtain acceptance.

## Retained browser fixture upgrade gate: migration 12 to 16

The upgrade is a separate, explicit owner-authorized operation during R10.5;
preflight approval alone does not execute it. It must be additive and must not
reset or recreate `sjsg_e2e_r7_isolated`.

1. Restore only the existing current-user DPAPI E2E material. Keep destructive
   pytest reset authority and `TEST_DATABASE_URL` unset for the browser fixture.
2. Verify the exact database identity (`sjsg_e2e_r7_isolated` on the approved
   loopback test PostgreSQL instance), current twelve-version ordered ledger,
   twelve immutable hashes and retained fixture identities/counts. Any mismatch
   stops the operation.
3. Create an owner-controlled backup/restore point for the isolated browser
   database and its synthetic resume storage. Record its location outside
   source control without exposing secrets.
4. Run only the ordered migration runner under its advisory lock against that
   exact browser database. Apply migrations 13-16; never downgrade, reset or
   invoke destructive pytest initialization.
5. Verify the exact sixteen-version ledger and hashes, schema/ORM ownership,
   retained user/job/application/resume/organization identities and historical
   evidence before adding new fixtures.
6. Provision only deterministic, idempotent synthetic R10 entities. Keep a
   separate candidate and employer actor, confirmed TOTP for privileged actor,
   active owner membership, current verification epoch, first-party published
   job, candidate-owned resume, consented submission and bounded recruitment
   state. Do not use live providers or real personal data.
7. Run the enhanced read-only fixture verification before every browser run.
   Failure leaves E2E blocked and uses the owner-approved restore procedure;
   the tooling must never silently reset the retained fixture.

The implementation must present the exact upgrade and restore commands for
owner review before execution. Codex must not execute the upgrade without a
second explicit authorization naming the retained fixture.

## Verification and acceptance criteria

### Static and contract gates

- `npm run lint`, `npm run build` (including application TypeScript) and
  `npm run typecheck:e2e` pass without suppressions.
- Python compilation/import and OpenAPI contracts pass if fixture or contract
  tests are changed. All sixteen migration SHA-256 values and the ordered
  manifest pass; no migration 17 exists.
- Focused backend migration, authorization, consent/privacy, idempotency,
  concurrency, provenance, lifecycle and compatibility tests pass on the
  guarded disposable pytest database. Exact collected counts are recorded
  after implementation.

### Browser gates

Synthetic one-worker browser regression must cover:

- verified employer draft/revise/publish/close/reactivate and denial for
  unverified, expired, suspended, unauthorized or stale sessions;
- candidate consent with each approved material kind, exact disclosure summary,
  safe receipt/status, terminal withdrawal and immediate disclosure denial;
- applicant list/detail/resume and allowed human stages, plus cross-tenant,
  inactive-member, role, recent-MFA, stale-version and eligibility-loss denial;
- no silent visibility/link restoration, no imported-job employer actions and
  no coupling of private tracker status to employer status;
- keyboard/dialog/focus/status behavior, responsive light/dark presentation,
  screen-reader names, WCAG AA contrast and zero serious axe violations; and
- secret-safe Playwright artifacts and no unexpected live/provider traffic.

### Aggregate closure gate

R10 may close only after one clean `test-all.cmd` acceptance run reports:

- read-only browser database identity and exact 16-version ledger PASS;
- database isolation guard PASS and the full applicable Python suite passing in
  one invocation against the dedicated disposable `sjsg_pytest_*` database;
- the full browser suite passing at one worker against the retained browser
  fixture, with exact Python/browser counts recorded;
- frontend lint, application build, E2E TypeScript and required contract/static
  checks PASS;
- migration hashes 16/16 and retained fixture evidence PASS; and
- launcher stop/start/restart lifecycle PASS.

Split-run aggregate acceptance is not sufficient for R10.5. A failure must be
fixed and the clean aggregate rerun; already isolated diagnostic runs may be
reported separately. Non-blocking framework deprecations must be recorded,
while security, privacy, accessibility, migration, fixture, isolation or
launcher failures block closure.

## Principal risks and controls

- **Authority confusion:** employer navigation or cached organization state may
  look authoritative. Every request remains server-authorized and denial clears
  sensitive current state.
- **Consent/privacy leakage:** reusing the private tracker or broad resume types
  could expose unconsented data. Separate typed allowlists and negative response,
  storage and artifact tests are mandatory.
- **Stale-state races:** membership, verification, withdrawal, resume deletion
  or publication changes may race a visible action. State versions,
  idempotency keys, backend rechecks and explicit conflict refresh are required.
- **Fixture damage:** migrations 13-16 contain immutable evidence and protected
  downgrade rules. Identity/ledger prechecks, backup, additive-only upgrade and
  read-only post-verification are mandatory; silent reset is forbidden.
- **MFA/session leakage:** step-up retries or browser artifacts may retain proof
  material. Reuse memory-only session controls, redact artifacts and never log
  TOTP/CSRF/access tokens.
- **Accessibility regressions:** dense tables, chips and dialogs can introduce
  focus, naming and contrast defects. Prefer bounded responsive lists and test
  both themes, keyboard and axe without exceptions.
- **Scope expansion:** calendar integrations, notifications, applicant search,
  automated decisions, ranking, assessments and analytics are excluded.

## Production restrictions

R10.5 acceptance is offline evidence only. It does not authorize production
publishing, applicant disclosure, recruitment mutations or fixture/database
migration. Production remains fail-closed until separate privacy/retention and
account-deletion review (including R13 restrictive foreign keys), backup/restore,
supported-browser, operational monitoring, security review, provider/legal
approval and explicit owner go/no-go gates pass.

No automated hiring decision, premium-influenced eligibility/ranking, global
candidate search, live verification/job/calendar/email integration, built-in
chat/video, dependency addition or R11 work belongs to R10.5.

## Owner approvals required

The owner has explicitly approved this file's UI/API scope, proposed files,
accessibility/privacy contract, no-migration decision and aggregate criteria.
Before E2E, a distinct approval must still authorize the exact backup and
additive upgrade commands for `sjsg_e2e_r7_isolated` from migration 12 to 16.
Production activation requires a separate future go/no-go decision.

Implementation edits are authorized, but stop before the retained fixture
upgrade/provisioning and database-backed aggregate until the owner approves the
exact commands in `docs/R10_5_RETAINED_FIXTURE_UPGRADE.md`.
