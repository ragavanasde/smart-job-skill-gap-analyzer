# R10.3 Consented Candidate Submission Migration Proposal

## Approval status

Prepared 2026-12-17 after owner-confirmed R10.2 closure and explicitly approved
by the owner for R10.3-only implementation. R10.3 is **CLOSED/PASS** on owner-
confirmed database isolation, 19/19 focused tests and explicitly split-run
674/674 aggregate acceptance (673 aggregate passes followed by the corrected
10/10 historical-boundary module in 45.27 seconds). This does not authorize
R10.4 implementation or production recruitment activation.

The accepted additive migration is
`20261217_03_employer_candidate_submissions`.

## Why migration 15 is required

The current `job_applications` aggregate is a candidate-private tracker. It can
represent imported or custom jobs, contains private notes and broad personal
status history, may be deleted by its owner, and has no legal-organization,
publication, consent, disclosure, resume-selection, version or command-
idempotency identity. It must not become employer-visible merely because its
job was published by an organization.

`resume_history` proves candidate ownership and records a content digest, but
its metadata row is removed after a successful legacy or managed-file deletion.
The R10.2 publication aggregate proves organization/job identity and current
eligibility, but contains no candidate relationship. Consequently, the current
schema cannot atomically record affirmative consent, revoke disclosure while
retaining minimal evidence, or enforce one tenant/job/candidate submission.

R10.3 therefore needs a distinct submission aggregate. Existing applications,
resume deletion semantics, job IDs, publication identity and imported
provenance remain unchanged.

## Proposed additive schema

The smallest safe boundary is four R10.3-owned tables plus one supporting
composite key on `resume_history`. No existing row is rewritten or backfilled.
Legacy/personal applications never become submissions automatically.

### `employer_job_submissions`

One canonical candidate submission for one organization-owned publication:

- immutable `public_id`, `organization_id`, `publication_id`, `draft_id`,
  `job_id` and `candidate_user_id`;
- a composite restrictive foreign key to the existing R10.2 publication
  identity `(organization_id, publication_id, draft_id, job_id)`;
- state limited to `ACTIVE` or `WITHDRAWN`, a monotonic `state_version`, and
  consent/withdrawal/created/updated timestamps;
- immutable normalized consent-policy version and canonical scope document;
  the initial scope set must contain `identity_contact` and exactly one of
  `selected_resume` or `bounded_profile`;
- material kind, the selected resume-history ID at consent when applicable,
  and a SHA-256 digest of the selected resume or bounded snapshot, but no
  retained resume body, extracted resume text or withdrawn profile body;
- optional `candidate_application_id_at_consent` as a historical integer only.
  It is never an authorization source or foreign key because the private
  tracker remains candidate-deletable; the service must lock and validate the
  owned same-job tracker before recording this value; and
- uniqueness on public identity,
  `(organization_id, publication_id, candidate_user_id)` and
  `(organization_id, job_id, candidate_user_id)`.

Candidate, organization, publication and job references use `RESTRICT` so
identity/evidence cannot disappear through parent deletion. A preservation
trigger rejects deletion and identity/consent mutation. It permits only an
`ACTIVE` to `WITHDRAWN` one-version transition with a newly populated
withdrawal timestamp. Withdrawal is terminal for R10.3; any future re-consent
workflow requires separate review rather than silently reactivating evidence.

### `employer_job_submission_disclosures`

One revocable current-disclosure row per active submission:

- tenant, submission and candidate identity tied to the same submission by a
  composite foreign key;
- a bounded JSON object restricted to the reviewed keys `display_name`,
  `contact_email`, `headline` and `skills`, with strict per-field/count/size
  validation in both schema and service code;
- material kind `SELECTED_RESUME` or `BOUNDED_PROFILE`;
- for a selected resume, its current `resume_history_id`, candidate ID and
  content digest tied by a composite foreign key to
  `resume_history(id, user_id, content_hash)`; and
- creation timestamp and canonical disclosure-payload digest.

Migration 15 adds only the supporting unique key
`resume_history(id, user_id, content_hash)`. Resume-based disclosure requires a
non-null valid SHA-256 content hash and an `AVAILABLE`/`LEGACY` owned resume at
submission time. The composite foreign key uses `ON DELETE CASCADE` only for
this revocable disclosure row: deleting resume metadata immediately removes
future employer disclosure while the submission and immutable consent digest
remain. It does not delete or alter the candidate's submission evidence.

The disclosure row is not historical evidence. It contains the only R10.3
copy of bounded contact/profile material and is deleted in the same transaction
that commits withdrawal. Employer reads must inner-join an `ACTIVE` submission,
its disclosure row, the eligible publication and the currently eligible
organization. Resume disclosure additionally requires the selected resume row
to remain owned, digest-matched and in an available storage state. A committed
`DELETE_PENDING` transition therefore denies access before external object
deletion, and final metadata deletion cascades only the revocable disclosure
row. Absence at any boundary denies disclosure.

### `employer_job_submission_events`

Append-only minimal evidence for each resulting submission version:

- event type `CONSENTED` or `WITHDRAWN`;
- tenant, publication, job, submission, candidate and actor attribution;
- exact previous/new state and monotonic versions;
- consent-policy version, canonical scope codes, material kind, selected resume
  ID at consent if applicable, material digest, optional validated private-
  tracker ID at consent, canonical payload hash and server timestamp; and
- no contact email, profile snapshot, resume body, extracted text, private
  notes, subscription data, authentication material or other applications.

Composite foreign keys enforce tenant/submission consistency, one event exists
per resulting version, and an immutable trigger rejects update or deletion.

### `employer_job_submission_idempotency`

An append-only payload-bound result ledger:

- operation limited to `SUBMIT` or `WITHDRAW`;
- tenant, candidate actor, normalized key, canonical payload hash, submission
  identity, resulting state version and server timestamp; and
- uniqueness on
  `(organization_id, candidate_user_id, operation, idempotency_key)`.

An exact retry returns only the recorded public submission/version. Changed
payload reuse fails closed. A `SUBMIT` replay rechecks current publication and
organization eligibility before returning its historical result. A `WITHDRAW`
replay rechecks candidate ownership but remains available when employer
eligibility has been lost, so a candidate can always preserve revocation.

## Transaction, consent and compatibility contract

Submission derives the candidate only from the authenticated session. It never
accepts a client role, tenant identity, candidate identity, subscription state
or premium status as authority. The transaction uses the approved order:

1. lock the organization row and recheck active/current verified eligibility;
2. lock the referenced publication and compatibility job, requiring current
   `PUBLISHED` visibility and the matching verification epoch;
3. lock any existing canonical submission and explicitly requested owned
   same-job private tracker row;
4. lock the selected owned resume row when `SELECTED_RESUME` is requested; and
5. create the submission, current disclosure, consent event and idempotency
   result atomically.

The unique constraints are the final concurrent-duplicate boundary. Savepoint
handling must convert an exact concurrent winner to an exact retry without
poisoning later transaction work; a changed payload remains a conflict.

Candidate withdrawal locks the publication/job before the owned submission,
does not require employer membership or continuing employer eligibility,
deletes current disclosure, advances the submission version, and appends the
withdrawal event/idempotency result in one transaction. Disclosure ceases when
that transaction commits. No cached or durable public resume URL is permitted;
every later download must reauthorize the active disclosure row.

An explicitly requested tracker link may reuse the candidate's existing
same-job application or atomically create one through existing duplicate
controls. The tracker stays candidate-private: its notes, timeline and stage
history are never employer response fields, its deletion does not delete the
submission, and no legacy tracker is converted without the candidate's
affirmative submission action.

R10.3 may add candidate submit, withdraw and own-receipt endpoints plus the
internal allowlisted disclosure predicate. It does not add the R10.4 employer
applicant workspace, recruitment stages, interview fields, exports or live
notifications.

## Migration and regression obligations

Implementation must:

- preserve and re-verify all fourteen predecessor SHA-256 hashes;
- update the ordered runner/manifest, initialization latest-version assertion,
  disposable/browser guards, schema ownership inventory and explicit R9,
  R10.1 and R10.2 historical boundaries without upgrading the retained browser
  fixture;
- cover clean and fourteen-version upgrade, repeat upgrade, transactional
  rollback, advisory-lock concurrent start, constraint/trigger enforcement,
  protected downgrade and exact predecessor hashes;
- prove no automatic conversion or disclosure of legacy applications and no
  change to imported jobs, provenance, resume ownership or deletion behavior;
- cover missing/malformed consent, unsupported/expanded scopes, unowned or
  unavailable resumes, forged snapshots, closed/withheld/expired publication,
  cross-candidate/job/tenant access and sensitive-field exclusion;
- cover exact and changed idempotency replay, concurrent submission, concurrent
  withdrawal, submission racing eligibility loss, withdrawal racing employer
  state changes, resume deletion and stale versions; and
- prove withdrawal removes the current disclosure atomically while immutable
  events retain only IDs, policy/scopes, timestamps and digests.

Downgrade is allowed only when all four R10.3 tables contain no evidence. Once
a submission, event or command result exists, downgrade refuses rather than
discarding consent or withdrawal history. Empty downgrade removes the four
tables and the supporting resume composite key without touching resume rows.

## Explicit exclusions and decision required

No employer applicant list/detail route, recruitment-stage mutation,
assessment, ranking, payment/premium gate, email/calendar provider, browser-
fixture upgrade, live integration or production activation belongs to R10.3.

Owner approval was granted for the migration name, four-table boundary,
revocable disclosure-row design, terminal withdrawal rule, composite resume
ownership key and protected downgrade. Acceptance still requires the recorded
guarded migration, privacy, authorization and concurrency regressions; R10.4
remains outside this approval.
