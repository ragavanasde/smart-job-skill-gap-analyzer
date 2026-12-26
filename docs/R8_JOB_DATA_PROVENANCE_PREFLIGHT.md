# R8 Job Data Provenance Preflight

## Status and scope

Documentation-only preflight completed 2026-12-13. Implementation is not
approved or started. R8 is limited to trustworthy job-source identity,
provenance, deterministic duplicate control, immutable version evidence,
freshness and evidence-preserving lifecycle handling. It does not authorize an
employer portal, live-provider activation, scraping, paid feeds, ranking
changes, new infrastructure or production rollout.

The ten existing migrations are immutable. Any approved R8 schema work must be
a new transactional migration with a fail-closed preflight and guarded
downgrade.

## Existing implementation audit

### Reusable foundation

- `Job` has a database-unique `greenhouse_job_id`, ACTIVE/INACTIVE lifecycle,
  `inactive_at`, canonical skill links and preserved application relationships.
- Greenhouse synchronization uses one transaction per company, rolls back a
  failed company, does not close jobs when a board is unavailable, and handles
  concurrent provider-ID insertion through a savepoint and database uniqueness.
- Provider IDs are preferred; missing IDs use a deterministic company +
  normalized URL + title hash. Tracking parameters are removed from URLs.
- A successful complete company response marks absent jobs inactive; failed
  responses preserve the prior feed. Schema verification is read-only.
- Candidate job discovery requires authentication. Applications are
  user-owned, concurrency-safe for scraped jobs, and retain display snapshots
  if a job is deliberately deleted. Historical applications must remain intact
  when source records close or disappear.
- Existing offline tests cover repeated IDs, fallback separation, URL tracking
  normalization, savepoint recovery, failed-company rollback, unavailable-board
  preservation and skill-link idempotency.

### Confirmed gaps

- `greenhouse_job_id` combines provider identity and fallback identity and is
  globally unique without an explicit source namespace. IDs from two providers
  can collide, and one canonical job cannot retain multiple source observations.
- Company ingestion configuration is Greenhouse-specific. There is no approved
  source registry, adapter contract or authorization/provenance record.
- Updates overwrite the current `jobs` row. There is no immutable version or
  observation history, content hash, first/last-seen evidence or synchronization
  run record.
- Cross-source duplicates are neither deterministically linked nor recorded for
  review. Similar titles must not be treated as sufficient merge evidence.
- ACTIVE/INACTIVE cannot distinguish closed, expired and source-removed jobs.
  `created_at` is exposed as `posted_date`, although it is an ingestion time.
- Source attribution, source-posted/updated time, last-seen time and freshness
  are absent from the candidate response.
- URL normalization removes common tracking parameters but does not itself
  enforce an approved HTTPS provider/host or redirect policy.
- Absence closure is safe for a failed board but has no durable run-completeness
  proof suitable for pagination, multiple adapters or process interruption.

## Approved design constraints

- Keep the modular monolith, SQLAlchemy, PostgreSQL transactions and existing
  worker/admin boundary. Introduce a small provider adapter protocol; retain the
  Greenhouse adapter behind it and use offline fakes for all tests.
- Keep `jobs.id` stable as the canonical record referenced by targets,
  applications and skills. Never rewrite those associations merely because a
  source changes or disappears.
- Namespace every external identity by source. Strong deterministic evidence
  (same source/external ID, or an approved canonical source URL rule) may resolve
  to an existing canonical job atomically. Weak fingerprints may flag a
  duplicate candidate but must never auto-merge, delete or repair records.
- Preserve every materially changed source snapshot as immutable history.
  Unchanged observations update freshness only and must not create noisy
  versions.
- Close, expire or remove a listing only from explicit provider evidence or
  absence in a fully completed authoritative snapshot. Partial pages, timeouts,
  invalid payloads and failed runs preserve the last known state.
- Treat source configuration, attribution and authorization as non-secret
  metadata. Provider credentials remain outside rows, URLs, responses and logs.

## Minimal ordered implementation plan

### R8.1 — Source identity and transactional schema

Add an eleventh migration and aligned ORM models for:

1. an approved `job_sources` registry with stable source key, display/attribution
   metadata, adapter kind, allowed HTTPS host and enabled/authorization state;
2. namespaced `job_source_records` mapping `(source_id, external_job_id)` to a
   stable `job_id`, with canonical source URL, payload hash, first/last seen,
   source timestamps and source lifecycle evidence;
3. immutable `job_versions` containing the material candidate-visible snapshot,
   content hash, source record and observation time; and
4. durable `job_ingestion_runs` recording scope, start/completion, completeness
   and counts so absence closure can prove a successful authoritative run.

Add only essential composite indexes for source identity, canonical-job lookup,
run/freshness queries and version chronology. Add lifecycle timestamps/statuses
needed to distinguish active, closed, expired and removed while preserving
legacy INACTIVE compatibility. Preflight must reject blank/duplicate external
identities, unsafe/unassignable provenance, lifecycle contradictions and any
ambiguous legacy mapping; it must not repair data. Downgrade must refuse if R8
provenance/version/run evidence exists unless a separately reviewed loss policy
is supplied.

Acceptance criteria:

- upgrade is atomic, idempotent through the migration runner and preserves all
  ten predecessor hashes, job IDs, applications, targets and skills;
- database constraints reject duplicate namespaced identities, orphan source
  records, mutable/duplicate versions and invalid lifecycle ranges;
- legacy Greenhouse jobs receive only deterministic, auditable provenance; an
  ambiguity aborts the migration without partial changes; and
- failed upgrade and guarded downgrade leave the predecessor schema/data intact.

### R8.2 — Adapter boundary, canonicalization and duplicate control

Define a bounded adapter result contract with source identity, pagination/run
completion, external ID, safe URL, source timestamps and validated job fields.
Move Greenhouse through it without enabling another live source. Normalize only
documented fields and HTTPS URLs on registered hosts. Resolve same-source
records atomically; use strong canonical URL evidence only under source-specific
rules. Record weak cross-source collision candidates for review or exclude them
from publication, but never auto-merge.

Acceptance criteria:

- repeated and concurrent observations produce one source record and one
  canonical job without losing associations;
- two providers may reuse the same external ID without collision;
- exact strong identity is idempotent, while similar company/title/location
  data alone never merges records;
- unsafe schemes, unapproved hosts, redirects, oversized/malformed payloads and
  secret-bearing attribution are rejected and redacted; and
- provider failure rolls back its bounded unit and does not poison other
  sources/companies.

### R8.3 — Versions, freshness and lifecycle

Hash a normalized candidate-visible snapshot. Create a version only when that
snapshot changes; otherwise update the observation's last-seen/run evidence.
Apply explicit CLOSED/EXPIRED/REMOVED evidence or completed-snapshot absence in
the same transaction as run completion. Reactivation creates new evidence and
does not erase prior lifecycle/version history. Exclude non-active jobs from the
default feed while retaining explicit historical lookup needed by owned
applications and targets.

Acceptance criteria:

- material updates append immutable versions in deterministic order; retries
  and reordered duplicate observations do not;
- failed, interrupted or incomplete pagination never closes listings;
- explicit close, expiry, removal and later reactivation preserve versions,
  applications and target associations;
- candidate responses expose non-secret source attribution and accurate
  posted/updated/freshness semantics instead of labeling ingestion time as the
  provider posting date; and
- stale-state transitions are deterministic under concurrent runs and cannot
  regress newer source evidence.

### R8.4 — Aggregate compatibility and closure

Reconcile repository/service/API serialization and admin sync reporting without
breaking existing job, target or application routes. Verify deterministic
matching/ranking still ignores subscription status and provenance metadata does
not leak provider credentials or internal payloads. Document the source-review
and production activation gate.

Acceptance criteria:

- existing API fields remain compatible; additive provenance/freshness fields
  are documented and historical applications remain readable;
- candidate ownership and cross-account application isolation remain enforced;
- no automatic deletion, uncertain merge or evidence-destroying cascade exists;
- all focused, targeted and full regressions pass on the guarded disposable
  PostgreSQL database; and
- no source is enabled for production without separate legal/terms, security,
  credential, rate-limit and live-provider approval.

## Targeted regression requirements

- Migration: populated legacy upgrade, ambiguity preflight, transactional
  rollback, repeated upgrade, schema/ORM alignment, predecessor hash checks and
  guarded downgrade with preserved versions/applications.
- Identity/concurrency: duplicate same-source IDs, same ID across two sources,
  fallback identities, concurrent insert/update, reordered observations and
  weak-fingerprint non-merge.
- Adapter/security: offline pagination, bounded retry classification, partial
  failure, unsafe URL/redirect/host rejection, payload bounds, redacted errors
  and disabled/unapproved source denial.
- Version/lifecycle: unchanged retry, material update, complete-run absence,
  incomplete-run preservation, explicit closed/expired/removed, reactivation,
  freshness and clock/order conflicts.
- Compatibility/privacy: active feed filtering, attribution response, owned
  application/target preservation, cross-user denial, job deletion guard and
  proof that paid status does not affect ranking.

## Risks and release gates

- Highest data risk: falsely merging distinct vacancies or falsely closing a
  listing after an incomplete feed. Both paths must fail closed and preserve
  evidence.
- Security risks: SSRF/open redirects, provider-token leakage, malicious HTML,
  oversized payloads, log injection and unauthorized admin synchronization.
- Legal/IP risk: source terms, attribution, retention and redistribution rights
  require explicit review before any new provider or production ingestion.
- Production activation, live-provider calls and scheduling remain BLOCKED
  until separately approved. R8 implementation must use offline mocks and the
  existing guarded disposable test infrastructure.

## Preflight decision

**PASS (documentation/read-only):** the existing foundation and gaps are
bounded, and the ordered plan is implementable without new dependencies or
infrastructure. **Implementation is pending owner review and approval.**
