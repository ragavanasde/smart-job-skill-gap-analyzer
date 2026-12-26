# R10.2 Publication and Lifecycle Migration Proposal

## Approved implementation decision

Owner-approved on 2026-12-17. Migration
`20261217_02_employer_job_publication_lifecycle` and the bounded R10.2
application changes are implemented in the working tree. Owner-confirmed
guarded acceptance is **PASS 74/74 across two runs** (73 in the corrected
aggregate and the final corrected test in 1.57 seconds), and R10.2 is
**CLOSED/PASS**. Non-blocking deprecation warnings remain recorded for future
framework maintenance.

R10.2 cannot meet its approved invariants using migration 13 alone. The current
schema records draft identity, immutable draft revisions and draft-command
idempotency, but it has no canonical link to a public `jobs` identity, no
publication state/version, no eligibility-withheld state, no publication-
command result ledger and no immutable publication lifecycle history.

Using only `jobs.status` would collapse explicit closure and eligibility loss
into one legacy `INACTIVE` value. Restoring organization eligibility could then
either republish automatically or require inference from mutable state, neither
of which satisfies the approved fail-closed contract. The proposed migration
is therefore required before R10.2 application implementation.

The approved decision was one additive fourteenth migration named
`20261217_02_employer_job_publication_lifecycle`.

## Additive schema

The migration adds three R10.2-owned tables and one supporting unique key to
the R10.1 revision table. It does not alter or rewrite any existing job,
application, source record, draft revision or organization evidence.

### `employer_job_publications`

One canonical publication per organization-owned draft, linked to exactly one
preserved `jobs.id`:

- immutable `public_id`, `organization_id`, `draft_id` and `job_id` identity;
- `current_revision_id` tied by a tenant-and-draft-consistent composite foreign
  key to the immutable R10.1 revision;
- lifecycle state limited to `PUBLISHED`, `CLOSED` or
  `ELIGIBILITY_WITHHELD`;
- monotonic `state_version`, creator/updater attribution, and published,
  closed/withheld, created and updated timestamps;
- unique constraints on public identity, job identity and
  `(organization_id, draft_id)`; restrictive foreign keys preserve jobs,
  applications, drafts, actors and historical evidence; and
- a trigger that permits only a valid one-version lifecycle/content advance
  and rejects identity mutation or deletion.

Migration 14 adds the supporting unique key
`(organization_id, draft_id, id)` to `employer_job_draft_revisions` so the
current-revision foreign key proves that the selected revision belongs to the
same tenant and draft. Validated public/application URL content remains inside
the immutable revision snapshot and is copied to the compatibility `jobs` row;
it is not duplicated as mutable publication metadata.

### `employer_job_publication_events`

An append-only event per publication state version:

- event type limited to `PUBLISHED`, `CONTENT_UPDATED`, `CLOSED`,
  `ELIGIBILITY_WITHHELD` or `REACTIVATED`;
- tenant, publication, draft, job, revision and actor attribution;
- exact previous/new lifecycle states and state versions, bounded reason code,
  payload hash and timestamp; and
- tenant-consistent foreign keys, one event per resulting publication version,
  valid version-transition checks, and an immutable update/delete trigger.

Eligibility loss appends `ELIGIBILITY_WITHHELD`; restoration appends nothing
and cannot change visibility. Only an explicit authorized `REACTIVATED` command
can return the publication to `PUBLISHED`.

### `employer_job_publication_idempotency`

An immutable, payload-bound command result ledger:

- operation limited to `PUBLISH`, `CONTENT_UPDATE`, `CLOSE` or `REACTIVATE`;
- tenant, actor, normalized idempotency key, payload hash, publication identity,
  resulting state version and timestamp; and
- uniqueness on `(organization_id, actor_user_id, operation, idempotency_key)`.

An exact retry returns the recorded publication/version. Reuse with a different
payload fails closed. Automatic eligibility withholding is derived from a
locked organization transition and is not a client-idempotency operation.

## Existing job and provenance compatibility

The first successful publish transaction creates one new `jobs` row and links
it to the publication. It also creates a source-scoped R8 record under one
deterministic first-party `employer_portal` source identity; the source is an
internal provenance label, not a live provider. Its external identity is
derived from the immutable publication public ID, never from title/company
similarity. No existing job or source record is matched, merged or rewritten.

The migration will seed that single deterministic source definition if absent;
an existing conflicting definition fails preflight rather than being rewritten.
Downgrade removes it only when unused and otherwise refuses safely. Existing job
IDs, imported Greenhouse identities/provenance, candidate applications and
historical evidence remain unchanged. Employer lifecycle changes update only
the linked compatibility job/source status and append versions/events.

## Transaction and visibility contract

R10.2 commands use the approved order:

1. organization row;
2. active membership row;
3. draft row;
4. publication row, then linked job/source record;
5. idempotency and immutable audit/event writes.

All mutable rows are locked in deterministic ID order. Every command rechecks
active organization state, current `VERIFIED` status, authorized membership,
required MFA/session assurance, expected draft version and expected publication
state version inside the same transaction. Stale or conflicting commands make
no change.

Organization suspension/closure or verification expiry/revocation locks the
organization first, then all its published records in ID order and atomically
transitions them to `ELIGIBILITY_WITHHELD`. Public reads independently require
both `PUBLISHED` and current organization eligibility, so visibility and new
submission/recruitment eligibility fail closed immediately even if a caller
observed stale state. Eligibility restoration does not mutate publications.

## Migration and regression obligations

If approved, implementation must:

- preserve and re-verify all 13 existing SHA-256 hashes;
- update the ordered manifest/runner, initialization latest-version check,
  disposable/browser guards, schema ownership inventory and explicit
  historical boundaries without upgrading the retained browser fixture;
- cover clean and 13-version upgrades, repeat upgrade, transactional rollback,
  advisory-lock concurrent start, constraints/triggers, preserved imported
  jobs/applications/provenance, protected downgrade and exact predecessor
  hashes; and
- cover tenant denial, role/MFA/eligibility denial, unsafe URL and bounded-
  content rejection, payload-bound retries, stale/concurrent publish/update/
  close/reactivate, immediate withholding, no automatic republication,
  immutable evidence and legacy API compatibility.

No R10.3 submission schema, browser-fixture upgrade, live provider, recruitment
activation or production migration is included.
