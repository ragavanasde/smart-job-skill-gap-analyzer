# R10 Employer Job Publishing and Tenant-Scoped Recruitment Preflight

## Status and boundary

Documentation-only preflight prepared 2026-12-17 after owner-confirmed R9
closure. The refined preflight and R10.1 are owner-approved and R10.1 is
closed. R10.2, R10.3, R10.4, R10.5 and aggregate R10 are
**CLOSED/PASS** on owner-confirmed guarded acceptance. R10.5 is documented in
`R10_5_FRONTEND_AGGREGATE_PREFLIGHT.md` and its clean aggregate gate is closed. It
covers the minimum
organization-owned job publishing and consented candidate-to-employer workflow
from active Modules 7 and 8 and historical Phases 06 and 07.

Refined and owner-approved 2026-12-17 to make consent withdrawal, disclosure allowlists,
eligibility loss, transaction locking/stale-state handling and the complete R10
additive-migration policy explicit.

Production publishing, applicant access, recruitment actions, notifications,
calendar/provider connections and other live integrations remain disabled until
the applicable implementation, aggregate security, privacy and release gates
pass. Applying for jobs and employer-required assessments remain free, and all
hiring decisions require human review.

## Reusable foundation

- R8 provides stable job IDs, source-scoped identities, safe URLs, provenance,
  freshness/lifecycle evidence, deterministic duplicates and legacy Greenhouse
  compatibility.
- R9 provides legal employer organizations separate from catalog companies,
  active membership/RBAC, mandatory employer MFA/session assurance, manual
  verification lifecycle, immutable tenant audit evidence and a minimal portal.
- Candidate-owned applications, status history, interview dates and concurrent
  duplicate prevention exist for personal tracking. They are not authorization
  for employer access and must remain usable for legacy records.
- Existing PostgreSQL migration locks, disposable database guards, current
  fifteen-file hash ledger, synthetic fixtures, REST/polling and modular-monolith services
  are the required infrastructure. No new service or dependency is justified.

## Security and privacy invariants

1. The backend derives tenant authority only from the authenticated session, an
   active organization membership and server-side role checks. A client-supplied
   organization ID, role, email domain or catalog-company relationship never
   proves authority.
2. Publication requires an `ACTIVE` legal organization with current `VERIFIED`
   verification and an authorized active member. Draft visibility does not
   imply publication eligibility. Suspension, closure, expiry or revocation
   fails closed without destroying historical evidence.
3. Employer-owned jobs retain organization, creator, provenance and immutable
   version/audit history. They are distinct from imported/admin/catalog jobs;
   weak cross-source similarity never merges records automatically.
4. An employer may see a candidate only after an explicit application to that
   organization's job and only within the consented purpose and data scope.
   Searchable global candidate profiles are out of scope.
5. Submission records the candidate's affirmative consent, selected resume or
   bounded profile snapshot, policy/version context and timestamp. Absence,
   ambiguity or malformed consent fails closed. Withdrawal/revocation stops
   future optional disclosure while preserving the minimum immutable application
   and audit evidence required for integrity and disputes.
6. Resume files, contact data, assessment answers, MFA/session material,
   academic/government identifiers, other applications and private candidate
   notes are never disclosed merely because an employer has one application.
   API schemas must be explicit allowlists and logs/exports must be redacted.
7. Application uniqueness is tenant/job/candidate scoped and concurrency-safe.
   Candidate tracker history remains intact; no legacy record is silently
   converted into an employer-visible submission.
8. Recruitment stages are simplified, server-controlled and append historical
   evidence. Employers cannot forge candidate consent, ownership or final
   outcomes; candidates cannot set employer decisions. Rejection or hiring is a
   human action, never an automated ranking result.
9. Candidate premium status never affects publishing, eligibility, ranking,
   visibility or hiring suitability. External meeting links require validated
   HTTPS destinations; built-in video/chat and automatic scheduling are out of
   scope.

## Consent withdrawal, disclosure and retained evidence

Consent is a versioned, affirmative candidate action for one submission to one
organization-owned job. It records the consent-policy version, explicit scopes,
candidate, organization, job, selected owned-resume version or bounded snapshot,
and server timestamp. The initial scopes are limited to `identity_contact` and
`selected_resume`; no blanket profile, future resume, other application or
cross-job consent is permitted. A changed policy or expanded scope requires new
affirmative consent and cannot be inferred from continued use.

Employer applicant responses use endpoint-specific server allowlists. Before
withdrawal, the maximum allowed fields are:

- submission public ID, job public ID/title and organization display name;
- candidate display name and the consented contact email;
- the exact selected resume snapshot through an authorized, audited endpoint;
- submission/withdrawal status and timestamps, current human-review stage and
  its candidate-visible history; and
- validated interview time and external meeting URL when that later R10 batch
  is approved.

Internal user IDs, other resumes/applications, global profile fields, private
candidate notes, assessment answers, authentication/MFA/session data,
government/academic identifiers, subscription status and administrative audit
payloads are never employer response fields. New response fields require a
reviewed allowlist change plus positive and negative privacy tests; ORM objects
must never be serialized directly.

Withdrawal is candidate-controlled, idempotent and effective when its database
transaction commits. From that commit, every employer list/detail/download and
export path must deny contact and resume access and return at most a minimal
withdrawal receipt. Previously issued application URLs must reauthorize on each
request; no durable public URL or cached authorization may survive withdrawal.
Withdrawal does not erase integrity evidence or pretend a prior disclosure did
not occur. The minimum retained evidence is limited to:

- internal stable candidate, organization, job and submission identifiers;
- consent policy/version and scope codes, consent/withdrawal timestamps and
  actor identifiers;
- selected resume version identifier plus content digest, but not an additional
  retained document body or extracted resume content;
- idempotency/payload digest needed to prove exact retry behavior; and
- immutable stage, disclosure-access and audit event identifiers/timestamps.

That retained record is available only to the candidate and narrowly authorized
platform integrity/audit paths, not normal employer applicant APIs. Existing
legally required retention/deletion decisions remain a later privacy release
gate; R10 must not invent indefinite retention or silently delete evidence.

## Employer eligibility loss

Employer eligibility means the legal organization is `ACTIVE` and currently
`VERIFIED`, the acting membership is active and authorized, and required
session/MFA assurance is current. Every public job read, candidate submission
and employer recruitment request evaluates current server-side eligibility; a
previous publication decision or browser state is never sufficient.

When organization verification expires/is revoked or its lifecycle becomes
non-active, the loss is effective immediately upon that state transaction's
commit:

- all organization-owned published jobs disappear from public/candidate search
  and detail responses through eligibility predicates, even before a background
  reconciliation writes derived lifecycle evidence;
- new submissions and retries that did not commit before the loss are denied;
- employer applicant/recruitment reads and mutations are denied, while
  candidates retain access to their own submission and withdrawal controls;
- existing job, application, consent and audit evidence is preserved; and
- restored employer eligibility never republishes a job or resumes recruitment
  automatically. An authorized explicit reactivation/publication action must
  revalidate the current draft/version and append new evidence.

The later reconciliation process may materialize the effective unpublication
state idempotently, but correctness must not depend on that process running.

## Transaction locking and stale-state protection

All R10 state-changing services use one database transaction and the same lock
order to avoid authorization races and deadlocks:

1. lock the legal organization row;
2. lock the acting membership row and recheck role, status, session-security
   version and required MFA assurance;
3. lock the organization-owned job row;
4. when applicable, lock the candidate application/submission row; and
5. append immutable revision, consent, stage and audit evidence before commit.

Resources not involved in an operation are skipped without changing the order.
Candidate-only withdrawal locks the referenced job before the submission/
application, then rechecks candidate ownership; it never locks an employer
membership.
Public/list reads do not take row locks, but must include current eligibility and
visibility predicates in the database query rather than filter after loading.

Every mutable aggregate has a monotonic version (or equivalently strong
conditional state token). Mutations require the caller's expected version and
expected prior state; stale or out-of-order operations fail with a conflict and
make no data or audit change. Idempotency is scoped to actor, tenant, operation
and key, stores a canonical payload digest, returns the original result only for
an exact retry, and rejects key reuse with different content. Unique constraints
are the final concurrency boundary; savepoint handling must preserve subsequent
transaction work. Authorization, state mutation and immutable evidence commit
atomically, and external I/O never occurs while locks are held.

## Proposed additive data and migration boundary

Implementation must first inventory the current `jobs`, `job_applications`,
history, organization and audit constraints. Never modify the fifteen current
immutable migrations or place speculative later-batch schema into an earlier
batch. Each
approved R10 batch adds at most the smallest sequential migration required by
that batch; after acceptance, that migration and hash become immutable.

The expected sequence is:

- R10.1: a thirteenth migration for organization-owned draft identity,
  monotonic state/versioning, immutable job revisions and required ownership/
  idempotency constraints;
- R10.2: the post-R10.1 schema review confirmed that publication/moderation
  state cannot be enforced safely with draft state and `jobs.status` alone. The
  smallest proposed fourteenth migration is specified in
  `R10_2_PUBLICATION_MIGRATION_PROPOSAL.md` and requires explicit owner approval
  before implementation;
- R10.3: the next sequential migration for consented employer submissions,
  consent/withdrawal evidence, selected-resume digest reference and canonical
  uniqueness;
- R10.4: schema inspection confirms that candidate-private application history
  and the consent-only R10.3 aggregate cannot safely store tenant recruitment,
  stage/interview or disclosure-access evidence. The proposed sixteenth
  migration is specified in
  `R10_4_RECRUITMENT_WORKSPACE_MIGRATION_PROPOSAL.md` and requires explicit
  owner approval before implementation; and
- R10.5: no feature schema; only a corrective additive migration may be proposed
  after separate review if aggregate compatibility proves one necessary.

The complete expected additive model across R10 is:

- organization ownership and author identity for employer job drafts, with
  source type and canonical organization-scoped publication identity;
- immutable job revision/publication and moderation/lifecycle evidence;
- a distinct consented employer-submission identity linked to the preserved
  candidate application where compatibility permits, with selected resume
  snapshot reference, consent metadata and withdrawal state;
- immutable recruitment stage history and optional validated interview time and
  external meeting link.

Constraints must enforce tenant-consistent foreign keys, non-empty normalized
identifiers, one active canonical submission per candidate/job, valid state and
timestamp relationships, immutable evidence, and safe deletion behavior.
Upgrade must preserve every job ID, application, candidate owner, source
identity and history. Preflight, rollback, idempotent upgrade, concurrent-start,
historical-boundary and ORM/schema ownership tests are mandatory. Downgrade may
refuse when new evidence cannot be represented safely.

Every migration batch must update the ordered runner/manifest, immutable hash
ledger, initialization latest-version assertion, disposable/browser guards,
schema ownership inventory and migration documentation. Historical tests must
upgrade/downgrade to explicit named boundaries rather than assume the current
latest version or include future tables in historical table sets. Migration
tests must cover clean and R9-state upgrades, repeated upgrade, transactional
failure rollback, advisory-lock concurrency, constraint behavior, protected
downgrade, retained evidence and exact predecessor hashes. Browser fixture
upgrade remains a separately approved additive operation and is never performed
silently.

## Ordered implementation batches

### R10.1 — Organization-owned drafts and immutable versions

Add only the approved schema/ORM/repository boundary for organization-owned
drafts and revisions. Draft creation and mutation require active tenant
membership and appropriate least-privilege roles. Imported/admin jobs remain
unchanged and no draft is publicly visible.

Acceptance:

- exact tenant ownership, creator attribution and immutable revision history;
- cross-tenant reads/writes, client role claims and catalog-company authority
  fail without disclosure;
- deterministic organization-scoped idempotency rejects concurrent duplicates;
- draft mutations follow the common lock order, require expected state/version,
  and atomically append revisions/audit evidence; stale requests change nothing;
- all twelve predecessor hashes remain exact and any thirteenth migration passes
  clean/R9-state upgrade, idempotent re-upgrade, transactional rollback,
  concurrent-start, protected downgrade and historical-boundary regression;
- all migration runners, guards, manifests and latest-schema ownership checks
  recognize the thirteenth migration while historical tests remain bounded.

### R10.2 — Verified publication and lifecycle control

Add publish, update, close and safe reactivation services with transactional
authorization and audit writes. Recheck membership, MFA/session assurance,
organization state and verification state inside the mutation transaction.
Validate public URLs and bounded listing content. Moderation remains explicit
and provider-neutral; no live source or verification call is enabled.

Acceptance:

- unverified, expired, revoked, suspended or closed organizations cannot
  publish or reactivate listings;
- eligibility loss immediately removes public visibility, denies new
  submissions and recruitment access, and never auto-republishes on restoration;
- concurrent publish/close/reactivate and stale requests are deterministic and
  cannot overwrite newer state;
- publication cannot create cross-source merges or alter imported provenance;
- public/candidate APIs remain backward compatible and closed/removed jobs are
  handled safely with complete lifecycle evidence.

### R10.3 — Consented candidate submission

Introduce the candidate-controlled submit/withdraw path for an eligible
published employer job. Require an explicit consent action and an owned resume
or minimal bounded profile snapshot. Keep personal tracker entries distinct
unless an explicit, atomic link is created by the candidate submission.

Acceptance:

- no employer applicant access exists before successful consented submission;
- disclosure is limited to the explicit employer allowlist, and committed
  withdrawal immediately removes contact/resume access while retaining only the
  specified minimal integrity evidence;
- duplicate and concurrent submissions produce one canonical identity and safe
  idempotent retries;
- cross-candidate, cross-job and cross-tenant access fails closed;
- withdrawal, consent revocation, closed jobs and deleted/changed resumes obey
  documented disclosure/retention rules without erasing historical evidence;
- applications remain free and premium status is absent from authorization and
  matching decisions.

### R10.4 — Tenant recruitment workspace and human-review stages

Expose only consented applicants to authorized members of the owning tenant.
Add simplified human-review transitions, candidate-visible status where safe,
interview dates, reminders as durable future hooks, and validated external
meeting links. No automatic final decision, built-in chat/video, calendar
provider or employer assessment expansion is included.

Acceptance:

- role matrix enforces least privilege for applicant lists, detail, stage
  changes and interview fields, including concurrent membership revocation;
- every applicant query is tenant-scoped at the repository/service boundary;
- stage transitions are valid, idempotent, concurrency-safe and append immutable
  actor/time history; withdrawn or closed records fail safely;
- response/export/log tests prove non-consented fields, other applications,
  resume secrets and authentication material are absent.

### R10.5 — Compatibility, frontend and aggregate acceptance

Add the smallest accessible employer/candidate UI for drafts, publication,
consent, applications and human-reviewed stages. Frontend visibility is only a
usability aid; backend authorization remains authoritative. Preserve legacy
candidate tracking and imported Greenhouse presentation.

Acceptance:

- frontend lint, application/E2E TypeScript and production build pass;
- synthetic browser tests cover verified publication, unverified denial,
  candidate consent/withdrawal, cross-tenant denial, lifecycle states, keyboard
  operation, screen-reader labels, contrast and secret-safe artifacts;
- focused migration, authorization, duplicate/concurrency, privacy, provenance,
  application and lifecycle suites pass on guarded isolated PostgreSQL;
- additive browser-fixture upgrade is separately owner-approved, preserves all
  retained evidence and verifies the exact migration ledger before E2E;
- full Python/browser aggregates, database isolation, migration hashes and
  launcher lifecycle pass before R10 can close.

## Required negative and security regression matrix

- guessed organization/job/application IDs and membership from another tenant;
- inactive/removed member, stale session, missing recent MFA and role downgrade
  racing a privileged mutation;
- draft publication by unverified or non-active organizations;
- duplicate/concurrent draft creation, publication and candidate submission;
- malformed consent, unowned resume, consent replay and client-forged snapshot;
- failed/partial requests causing publication, closure, disclosure or stage
  transitions;
- stale/out-of-order lifecycle and recruitment updates;
- withdrawn applications, closed/removed/reactivated jobs and verification
  expiry/revocation;
- unsafe meeting/job URLs, sensitive response fields and secret-bearing logs;
- deletion attempts preserving candidate, application, lifecycle and audit
  evidence.

## Release gates and exclusions

R10 implementation acceptance is offline/disposable-environment evidence, not
production activation. Production recruitment stays disabled until migration,
backup/restore, privacy/retention, supported-browser, security, operational and
explicit owner go/no-go gates pass. Live verification, job feeds, email/calendar
providers and any government service require separate authorization, approved
credentials/terms and sandbox/live verification.

R10 does not include candidate sourcing, global resume search, automated hiring,
paid ranking, employer assessments, integrated messaging/video, payment plans,
advanced analytics, WebSockets, Redis/Celery, microservices or R11 work.

## Current approval boundary

R10.1-R10.4 are **CLOSED/PASS** on owner-confirmed guarded evidence. R10.3 is
accepted as **674/674 across two runs**, not as one clean aggregate: 673 tests
passed in the aggregate before one historical fixture correction, and the
corrected module then passed 10/10 in 45.27 seconds with database isolation
PASS. R10.4 closed on **52/52 guarded tests with 5 non-blocking deprecation
warnings in 168.89 seconds**. All sixteen migration hashes remain preserved.

R10.1-R10.5 and aggregate R10 are **CLOSED/PASS** for the approved
offline/disposable scope. Owner evidence includes a clean 713-test Python
aggregate, full browser workflow PASS, retained fixture procedures and the
16/16 migration ledger. Production recruitment and live integrations remain
disabled until separate release gates pass.
