# R10.4 Tenant Recruitment Workspace Migration Proposal

## Approval status

Prepared 2026-12-18 after owner-confirmed R10.3 closure and explicitly approved
by the owner on 2026-12-18. The additive sixteenth migration is
`20261218_01_employer_recruitment_workspace`. Implementation remains limited to
R10.4; frontend recruitment screens and R10.5 are not authorized.

## Inspection result and reason migration 16 is required

R10.3 provides a tenant-bound candidate submission, a revocable current
disclosure, immutable consent/withdrawal events and candidate command
idempotency. It deliberately has no employer applicant route, recruitment stage
or interview state.

The existing `job_applications`, `application_timeline` and
`application_stage_history` tables are candidate-private tracking structures.
They have no legal-organization or consented-submission identity, may contain
private notes, use candidate-controlled legacy status values and can disappear
through candidate application deletion. Their history is not protected as
immutable employer evidence. They therefore cannot authorize employer access or
store R10.4 decisions without violating the R10 privacy and evidence boundary.

The R9 organization audit table is suitable for redacted tenant-level success
and denial events, but it cannot represent a versioned recruitment aggregate or
prove which allowlisted candidate disclosure an authorized member accessed.
Migration 16 is consequently required. It must be additive and must not alter
the fifteen accepted migration files.

## Proposed four-table boundary

### `employer_recruitment_cases`

One current, mutable recruitment aggregate for each preserved R10.3 submission:

- immutable public ID, organization, submission, publication, job and candidate
  identity, tied by a restrictive composite foreign key to
  `employer_job_submissions`;
- exactly one case per submission and tenant-consistent composite keys for all
  child evidence;
- `current_stage` limited to `SUBMITTED`, `UNDER_REVIEW`, `SHORTLISTED`,
  `INTERVIEW`, `OFFER`, `HIRED` or `REJECTED`;
- a monotonic `state_version`, server timestamps and optional current interview
  timestamp and external meeting URL; and
- no ranking score, private note, assessment result, premium/subscription field,
  copied resume, contact field or other candidate application data.

Identity and deletion are trigger-protected. Updates require an exact one-step
version increase and an approved transition. `HIRED` and `REJECTED` are
terminal in R10.4. Interview fields may be present only while the current stage
is `INTERVIEW`; an external URL requires an interview timestamp. Leaving that
stage clears current interview fields while the immutable event retains the
prior bounded values.

The approved stage graph is deliberately small:

- `SUBMITTED` to `UNDER_REVIEW`, `SHORTLISTED` or `REJECTED`;
- `UNDER_REVIEW` to `SHORTLISTED`, `INTERVIEW` or `REJECTED`;
- `SHORTLISTED` to `INTERVIEW`, `OFFER` or `REJECTED`;
- `INTERVIEW` to `SHORTLISTED`, `OFFER` or `REJECTED`;
- `OFFER` to `HIRED` or `REJECTED`; and
- an `INTERVIEW` to `INTERVIEW` update is allowed only to reschedule or clear
  the interview and still advances the version.

No automated service may choose a post-submission stage. `SUBMITTED` is the
system representation of the candidate's completed consent action; every later
stage is an explicit authenticated human employer action.

### `employer_recruitment_events`

Append-only evidence for every resulting case version:

- full tenant/case/submission/publication/job/candidate identity;
- event type `SUBMITTED`, `STAGE_CHANGED`, `INTERVIEW_UPDATED` or candidate-
  attributed `DISCLOSURE_REVOKED` when withdrawal freezes the case;
- exact previous/new stages, previous/new versions and bounded previous/new
  interview timestamps; actual interview URLs exist only in revocable current
  case state, while immutable events retain SHA-256 URL digests only;
- actor kind and attribution: the initial and disclosure-revocation events
  identify the candidate whose submission/final withdrawal caused them, while
  every employer transition requires the same-tenant active membership and
  user composite identity;
- a canonical payload digest and server timestamp; and
- no contact data, resume content, profile snapshot, employer notes,
  authentication material, subscription state or automated score.

A unique `(case_id, to_version)` constraint and an immutable update/delete
trigger preserve one event per resulting version. Events use restrictive
foreign keys so membership, candidate, submission and tenant evidence cannot be
silently removed.

### `employer_recruitment_idempotency`

An append-only payload-bound result ledger for `TRANSITION`, `SET_INTERVIEW`
and `CLEAR_INTERVIEW`:

- tenant, employer actor user and membership, case, normalized key, canonical
  payload digest, resulting stage/version and server timestamp;
- uniqueness on
  `(organization_id, actor_user_id, operation, idempotency_key)`; and
- immutable update/delete protection.

An exact retry rechecks current membership, role, MFA/session assurance,
organization eligibility, publication visibility, active submission and current
disclosure before returning the recorded result. Reusing a key with a different
payload fails closed. A historical result never bypasses current authorization
or resurrects withdrawn disclosure.

### `employer_recruitment_access_events`

Append-only, PII-free evidence for each candidate disclosure authorized for
release to an employer member:

- tenant, case, submission and actor membership/user identity;
- access kind `LIST_SUMMARY`, `DETAIL` or `RESUME`;
- a server-generated request identifier, response-allowlist version,
  canonical field-set/disclosure digest and timestamp; and
- no candidate name, email, resume URL/body, meeting URL, query parameters,
  authentication data or guessed resource identifier.

List access records one event for each returned case on a bounded page. Detail
and resume access record the exact disclosed case. The response is materialized
only after the access evidence commits; failure to append evidence fails closed.
This ledger proves an authorized server release, not that the recipient viewed,
read or downloaded the content.
Denied guessed/cross-tenant requests use the existing redacted organization
audit boundary and never disclose or persist the guessed identity as candidate
data.

## Tenant authorization and role matrix

The backend derives the tenant only from the authenticated user and active
membership. Organization IDs, roles, company ownership, email domains and
catalog-company relationships supplied by a client are never authority.

| Capability | OWNER | ADMIN | RECRUITER | VIEWER | Candidate |
| --- | --- | --- | --- | --- | --- |
| Applicant list/detail | Allow | Allow | Allow | Deny | Own status only |
| Consented resume access | Allow and audit | Allow and audit | Allow and audit | Deny | Own resume unchanged |
| Stage/interview mutation | Allow | Allow | Allow | Deny | Deny |
| Candidate-visible receipt/history | No tenant bypass | No tenant bypass | No tenant bypass | Deny | Allow for own submission |

Employer reads require a current TOTP-authenticated session. Mutations require
the established recent-TOTP and browser-CSRF controls. New server-side
permissions should separate `READ_RECRUITMENT`, `READ_RECRUITMENT_RESUME` and
`MANAGE_RECRUITMENT`; they are granted only to OWNER, ADMIN and RECRUITER.
Frontend visibility is never an authorization control.

## Disclosure and eligibility predicates

Every employer list, detail and resume query must be tenant-scoped in SQL and
must require all of the following at access time:

- the legal organization is `ACTIVE`, currently `VERIFIED` and unexpired;
- the actor's same-tenant membership remains `ACTIVE` with the required role;
- the publication remains `PUBLISHED`, its verification epoch matches the
  organization and its compatibility job/source remains visible;
- the submission remains `ACTIVE` and its current disclosure row exists; and
- a selected resume remains owned, digest-matched and in an available storage
  state for resume access.

Committed withdrawal, disclosure deletion, resume deletion/pending deletion,
publication closure, verification expiry/revocation or organization suspension/
closure immediately denies employer list, detail, resume and mutation paths.
There is no cached or persistent resume URL and every download reauthorizes.
Eligibility restoration alone does not restore publication or disclosure;
publication requires its existing explicit R10.2 reactivation, and R10.3
terminal withdrawal never auto-restores disclosure.

Candidate-owned status reads do not grant employer authority. The candidate may
read the safe stage history for their own submission even after withdrawal or
employer eligibility loss, but receives no employer member IDs, audit metadata
or private tenant data. A withdrawn case is frozen and cannot receive further
employer transitions.

## Response allowlists and candidate presentation

Employer list responses are limited to submission/job public identity, job
title, candidate display name, submission time and current stage. Detail adds
only the R10.3 consented contact/profile allowlist, safe stage history and
current interview time/link. Resume content is available only through a
separate audited authorization path. ORM objects are never serialized directly.

Candidate status responses contain the submission public identity, job title,
submission/withdrawal state, safe current stage and stage timestamps, plus a
current interview time/link when applicable. They omit employer user/membership
IDs, access logs, internal tenant audit data, other applicants and all ranking or
subscription information.

External interview links are server-normalized, bounded and HTTPS-only. They
must use a public DNS hostname and default TLS port, with no IP literal,
localhost/internal suffix, userinfo, fragment or control character. The server
never fetches the URL. Query data may be retained only when needed for the join
destination; the entire URL is treated as sensitive, excluded from logs and
audit/idempotency evidence, and returned only to the authorized case parties.
No calendar, email, chat, video or provider integration is enabled.

## Transaction locking and stale-state protection

Employer reads and mutations follow the approved order:

1. lock the legal organization;
2. lock the acting membership and authentication/session context, then recheck
   role, status, security version and MFA assurance;
3. lock the publication and compatibility job;
4. lock the submission and current disclosure (and selected resume when used);
5. lock the recruitment case; and
6. append case event, command result, disclosure-access and redacted tenant
   audit evidence before commit.

Resources not involved are skipped without changing the order. Candidate
withdrawal retains its R10.3 order of publication/job before submission and
never acquires employer membership authority. Employer access taking the same
publication/submission locks and membership revocation taking organization then
membership make races deterministic: the transaction that obtains the shared
boundary first may complete; after a withdrawal, eligibility-loss or membership
change commits, every later access fails closed.

Mutations require the expected case version and expected current stage. Stale,
out-of-order and invalid graph transitions return conflict without changing the
case or appending success evidence. Unique constraints are the final concurrent
boundary, and savepoint handling must preserve later transaction work.

## Existing-submission upgrade and compatibility

Upgrade creates one version-1 `SUBMITTED` case and immutable initial event for
every valid existing R10.3 submission, including withdrawn submissions. The
event uses the candidate and original consent timestamp already preserved by
R10.3; it does not invent employer activity. Withdrawn cases are immediately
frozen and remain unavailable to employers. New post-migration submissions
create the case and initial event atomically with consent.

No `job_applications`, application timeline/history, imported job, source
provenance, organization, membership, publication, submission, disclosure or
resume row is rewritten. A private tracker link remains informational evidence,
not employer authorization. Candidate applications stay free, and premium
status is absent from access, ordering, stages and decisions. Applicant list
ordering is deterministic by submission time/public identity, never by a score.

## Migration and regression obligations

If approved, implementation must:

- preserve and re-verify all fifteen predecessor SHA-256 hashes;
- update the ordered runner/manifest, latest-version assertion, disposable and
  browser guards, schema ownership inventory and explicit historical boundaries
  to sixteen versions without upgrading the retained browser fixture;
- preflight malformed/orphaned R10.3 submission evidence before deterministic
  backfill and fail without partial schema/data changes;
- cover clean and fifteen-version upgrade, populated R10.3 backfill, repeat
  upgrade, transactional rollback, advisory-lock concurrent start, ORM/schema
  ownership, trigger/constraint enforcement and exact predecessor hashes;
- cover tenant guessing, viewer denial, role downgrade/removal and organization/
  membership/withdrawal/closure/verification races;
- cover valid/invalid/stale/concurrent stage and interview changes, exact and
  changed idempotency replay and terminal-state protection;
- prove immediate disclosure denial, selected-resume reauthorization and
  absence of private notes, other applications, authentication material,
  subscription fields and URLs from logs/audit evidence; and
- prove all post-submission decisions have an authorized human employer actor
  and that no score, AI output or premium state can drive a transition.

Access-ledger rows are retained with the recruitment case and immutable tenant
evidence. Their restrictive candidate, membership, submission and organization
relationships mean R13 account/privacy deletion must define an approved legal
retention, de-identification or separately migrated evidence strategy; it must
not cascade-delete these rows or claim erasure while evidence remains.

Downgrade is allowed only when the four R10.4 tables contain no rows. Because a
populated R10.3 database receives deterministic initial cases/events, such an
upgrade becomes protected immediately. Downgrade must refuse rather than erase
recruitment or disclosure-access evidence. An empty downgrade drops only the
four R10.4 tables, triggers/functions and indexes.

## Explicit exclusions and decision required

R10.4 does not include frontend recruitment screens, exports, employer notes,
candidate search/sourcing, automated ranking or decisions, assessments,
notifications/reminders, email/calendar providers, built-in chat/video, live
integrations, production activation, browser-fixture upgrade or R10.5 work.
Interview timestamps provide only a durable future notification hook for R13.

The owner approved the migration name, four-table boundary, stage graph, role
matrix, deterministic existing-submission backfill, disclosure-access ledger
and protected downgrade on 2026-12-18.
