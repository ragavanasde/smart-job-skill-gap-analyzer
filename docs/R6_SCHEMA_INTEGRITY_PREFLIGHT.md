# R6 Schema-Integrity Preflight

## Decision and scope

This document preserves the source-only preflight evidence. On 2026-12-04 the
owner approved the proposed R6 split and fail-closed safety policy. R6.1 adds
the pre-identity active-schema baseline, R6.2 adds active ownership and
job-deletion safety, R6.3 adds application/target/company-role integrity, and
R6.4 adds catalog/lifecycle/evidence integrity plus essential query indexes.
R6.2 is CLOSED/PASS on the owner-confirmed 497 full-backend regression. R6.3
and R6.4 runtime closure, R6.5 and aggregate R6 are **CLOSED/PASS for the
approved offline/disposable scope** on the owner-confirmed **516 passed, 2
warnings in 583.73 seconds**. Fresh aggregate source/static/collection checks
pass and all ten migration files match their immutable SHA-256 baselines. No
main database was accessed and no production-data condition is claimed.

R5.5 and aggregate R5 are CLOSED/PASS for the approved offline scope on the
owner-confirmed **9 focused, 121 targeted and 479 full-backend passes**.
Production activation, supported-browser staging and live-provider gates remain
separate and blocked.

The audit covered all registered ORM tables, the ten-file migration runner,
development schema bootstrap and compatibility helpers, repositories, services
and API delete/write/read paths. The most relevant consumers were candidate
applications, resume history, active targets, learning progress, company/role
intelligence, mock interviews, assessments, password recovery and admin
catalog operations.

## Existing schema boundary at preflight

The following bullets preserve the conditions that motivated R6.1. The active
state after R6 closure is summarized in the aggregate audit below.

- The migration ledger owns the identity/session/verification/MFA structures.
  Their ORM definitions and the six immutable migrations contain explicit
  ownership foreign keys, lifecycle checks, uniqueness and operational indexes.
- Resume object metadata is partly migration-owned, but the base
  `resume_history` table and its older ownership/hash columns still depend on
  bootstrap/runtime compatibility code.
- Most other active tables are created with `Base.metadata.create_all()` and
  then changed by `_ensure_*` functions in `app/db/init_db.py`. These helpers
  compile only column types for several legacy upgrades, so they do not reliably
  reproduce ORM nullability, defaults, checks, uniqueness or indexes.
- Application startup does not run migrations. Tests currently create the
  legacy/base schema first and run the six migrations afterward. Any R6
  modernization must preserve this ordering dependency until a new versioned
  baseline replaces it.

## Prioritized findings

| ID | Severity / relevance | Finding and evidence | Required disposition |
| --- | --- | --- | --- |
| R6-01 | HIGH / cross-module | Active non-identity schema evolution is not ledger-controlled. `create_schema()` uses `create_all`, followed by runtime `ALTER TABLE` and index helpers. The dynamic coding/interview helpers add a compiled type but omit model nullability, defaults, checks and index declarations. Installations can therefore have different valid-looking schemas. | Replace the active runtime DDL with versioned baseline and integrity migrations. Keep compatibility code until clean legacy and fresh-install upgrades pass, then make it verification-only before separately removing it. |
| R6-02 | HIGH / applications | `job_applications.job_id` is nullable but has `ON DELETE CASCADE`, and the `Job.applications` relationship uses delete-orphan. The active administrator job-delete API therefore deletes candidate tracking rows, timelines and stage history instead of retaining the candidate record and job snapshot/custom fields. | Change job deletion behavior to `SET NULL`, remove ORM delete-orphan propagation for applications, retain child timeline/history, and test administrator deletion and transaction rollback. |
| R6-03 | HIGH / ownership | `job_applications.user_id` and `resume_history.user_id` are nullable. Current public writes supply an authenticated owner and reads filter by owner, but legacy null-owner rows are not attributable and cannot safely participate in user lifecycle, export or deletion guarantees. Static inspection cannot determine whether any exist. | Preflight null owners and FK orphans. Never guess an owner, merge or delete. Block migration and require an owner-approved quarantine/archival decision if rows exist; otherwise add `NOT NULL` for active ownership. |
| R6-04 | HIGH / duplicate and concurrency | Scraped application creation checks before insert but has no database uniqueness, so concurrent requests can create duplicates. Active-target replacement deactivates then inserts without a user row lock or a partial unique index, so concurrent requests can leave multiple active targets. | Add a partial unique application identity for owned scraped jobs and a partial unique active-target index; update services to lock in a consistent order and translate integrity races to deterministic conflict responses. Preserve custom tracker entries. |
| R6-05 | HIGH / cross-entity integrity | `company_id` and `company_role_id` are independent foreign keys in applications, targets, mock interviews and assessment attempts. The database cannot prove the role belongs to the stored company. Most paths derive a matching pair, but mock-interview start accepts an independently supplied pair and looks the role up by ID alone. | Add a unique parent key for `(company_role.id, company_role.company_id)`, owner-safe composite references or an equivalent database-enforced design, plus `role IS NULL OR company IS NOT NULL`. Correct service validation first and regression-test role/company deletion behavior. |
| R6-06 | MEDIUM / catalog integrity | Company and startup names are case-sensitive unique, while application/import code performs normalized comparisons before insert. Company roles, selection rounds, skills, locations, startup roles and funding rows lack the exact uniqueness used by their consumers. Check-then-insert imports/admin writes remain race-prone. | Preflight normalized collisions. Add only deterministic, active identities: normalized company/startup name, normalized role within company, round number within role, normalized skill/location within company and normalized role within startup. Stop for review rather than auto-merging uncertain entities. Broader job provenance remains R8. |
| R6-07 | MEDIUM / historical evidence | `application_stage_history.changed_by_user_id` cascades on user deletion. `coding_attempts.question_id` and `assessment_attempts.assessment_id` also cascade if curated definitions are deleted. These choices can erase audit/evidence records, although content deletion is not currently exposed. | Preserve actor/content snapshots and use `SET NULL` or `RESTRICT` as appropriate before future deletion APIs. Keep candidate-owned root deletion behavior subject to the approved privacy policy. |
| R6-08 | MEDIUM / row validity | Several service-enforced invariants have no database check: application/target source shape, status values, score/progress ranges, nonnegative counters/durations, assessment terminal-state consistency, mock-interview question sequence uniqueness and company preparation ownership. Runtime compatibility helpers also leave some legacy columns nullable where the ORM expects non-null. | Add checks only after per-category preflight. Prioritize source-shape, lifecycle and 0-100/nonnegative constraints used by active APIs; retain legacy rows unchanged until their state is unambiguous. |
| R6-09 | MEDIUM / essential query indexes | Repeated user-scoped ordered queries rely on separate single-column indexes. Missing composite access paths include resume `(user_id, storage_state, uploaded_at)`, applications `(user_id, applied_at)` and `(user_id, status)`, mock interviews `(user_id, started_at)`, assessment attempts `(user_id, started_at)` and coding attempts `(user_id, submitted_at)`. The unique active-target index also serves its dominant lookup. Four FKs lack a leading index: assessment company/role, mock-question source and system-setting updater; no current high-volume lookup uses them, but parent delete/validation cost must be assessed. The MFA challenge factor FK is covered by composite ownership but lacks a factor-leading general index. | Add the smallest query-backed and referential-operation index set and assert definitions in migration tests. Do not add speculative indexes; validate plans during the separately approved disposable/production rehearsal. |
| R6-10 | MEDIUM / compatibility | `refresh_tokens` remains as a legacy revocation surface while `authentication_sessions` is authoritative; OAuth schema is deliberately dormant; resume `storage_path` remains for controlled migration; Greenhouse-specific job identity remains active pending R8. `_remove_obsolete_auth_schema()` contains destructive legacy DDL but is not called. | Preserve these remnants for compatibility. Do not invoke the destructive helper. Remove or reshape them only in separate batches after consumer/data proof; do not fold job provenance or OAuth cleanup into R6. |

The FK/index inventory found the non-leading cases named in R6-09. None is a
confirmed high-volume API access path, so index approval should be based on
referential delete/validation behavior plus the composite query paths, not a
blanket one-index-per-FK rule.

## Minimal remediation plan for approval

### 1. Versioned baseline and preflight

Add new migration files; do not edit the six existing files. Use one
pre-identity active-schema baseline migration registered before the immutable
identity chain for fresh installations, followed by one post-R5 integrity
migration. The baseline must create missing active/base tables explicitly and
validate compatible existing tables. The integrity migration must contain only
the approved constraints, FK actions and indexes above.

Both migrations must use the existing advisory migration lock, deterministic
table-lock order and bounded lock timeout. Preflight must report counts for:

- missing/incompatible tables, columns, types, nullability and enum values;
- null owners and FK orphans;
- duplicate scraped applications and multiple active targets;
- normalized catalog/role/round collisions;
- mismatched company/role pairs;
- source-shape, status, score, timestamp and counter violations; and
- rows whose deletion semantics cannot be changed safely.

Any nonzero ambiguous category blocks upgrade. The migration must not silently
deduplicate, reassign ownership, normalize stored identity, delete or fabricate
data.

### 2. Small active-integrity closure

Subject to a clean preflight, implement in this order:

1. Align ORM and explicit migration definitions for active tables.
2. Preserve applications when jobs are deleted.
3. Enforce owned applications/resumes and cross-company role consistency.
4. Add concurrent scraped-application and one-active-target uniqueness.
5. Add the approved lifecycle/range/source checks and deterministic catalog
   uniqueness.
6. Add only the query-backed composite indexes.
7. Convert runtime `_ensure_*` mutations to schema verification. Remove them
   only after legacy and fresh-install coverage proves the migration path.

Job-source canonicalization, employer tenant schemas, recruitment submissions,
payment ledgers and other future-domain tables are outside this R6 batch.

### 3. Data-preservation safeguards

- Run only against an approved disposable copy first; back up and verify restore
  before any real historical rehearsal.
- Generate a redacted preflight report containing counts and record IDs only
  where operationally necessary; never copy resume text, credentials or tokens.
- Use no inferred ownership and no fuzzy entity merge. Exact collisions stop
  for owner review.
- Prefer snapshots plus `SET NULL` for historical evidence; use `RESTRICT` where
  losing the parent would make retained data misleading.
- Keep all DDL in the migration transaction supported by the current runner.
  If production-sized index creation later requires a nontransactional
  operation, stop for a separately approved runner design rather than bypassing
  atomicity.

### 4. Rollback strategy

- Downgrade may drop only newly added checks, indexes and FKs and restore the
  prior FK action where doing so is lossless.
- A baseline-created table may be dropped only when empty and without dependent
  data; otherwise downgrade must raise `MigrationSafetyError`.
- Downgrade must block after data begins relying on new nullable snapshots,
  normalized identities or ownership constraints when the old shape cannot
  represent it safely.
- Rehearse failed-upgrade rollback and restore from backup. Never use rollback
  as a substitute for a verified backup.

### 5. Required deterministic regression coverage

- Fresh PostgreSQL install, every supported clean legacy shape, idempotent
  re-upgrade, concurrent migration runners and failed-upgrade rollback.
- ORM/migration parity for columns, types, nullability, defaults, checks, FKs,
  delete actions, uniqueness and indexes.
- Dirty preflight fixtures for every blocking category with proof that no rows
  changed.
- Concurrent duplicate application and target replacement: exactly one active
  identity and deterministic loser behavior.
- Cross-user and cross-company/role denial at both service and database layers.
- Administrator job deletion preserves the owned application, timeline and
  stage history while nulling only the job reference.
- Owner deletion, catalog/role deletion, resume lifecycle, assessment evidence
  and rollback paths preserve the approved data-retention behavior.
- Full backend regression after focused migration/integrity tests. Frontend
  verification is not required unless an API contract is changed, which is not
  proposed.

## Approval gate

The source preflight and remediation design are PASS. The owner approved the
migration split, legacy-row stop policy and rollback conditions for R6.1 on
2026-12-04. R6.2 is CLOSED/PASS on 497 owner-confirmed backend tests and closes
R6-02 and R6-03 for current active ownership and job
deletion: owner columns become non-null, job deletion retains applications and
their timelines/history, the administrator path snapshots display evidence in
one transaction, and downgrade blocks after deleted-job history relies on the
new behavior. R6.3 closes R6-04 and R6-05 for the approved scope: it blocks
dirty duplicates and mismatched references, adds partial unique identities,
locks the user during active-target replacement, and enforces composite
company-role references without repairing history. Deleting a role clears only
the role reference, preserving the company reference and display snapshots.
R6.3 PostgreSQL runtime regression is **CLOSED/PASS** as part of the
owner-confirmed 516-test full-backend run.
R6.4 closes R6-06 through R6-09 for the approved implementation scope: it
blocks ambiguous catalog/lifecycle/range/evidence rows, adds deterministic
normalized identities and six query-backed composite indexes, enforces active
row invariants and preserves three historical evidence types with `SET NULL`.
Upgrade is transactional with a locked preflight recheck; downgrade blocks
after retained evidence relies on a deleted parent. R6.4 PostgreSQL runtime is
**CLOSED/PASS** as part of the owner-confirmed 516-test full-backend run.

## R6.5 aggregate closure audit

- **PASS — migration-managed active schema:** ten ordered migrations own the
  40-table active baseline and subsequent resume, identity and integrity
  changes. Runtime ingestion verifies required tables and performs no DDL.
- **PASS — ownership and historical evidence:** application and resume owners
  are required; job, actor, question and assessment parent deletion retains
  approved application/audit/evidence rows and display snapshots.
- **PASS — uniqueness and concurrency:** PostgreSQL partial/expression unique
  indexes plus user/job row locking provide deterministic scraped-application,
  active-target and catalog identities without merging historical rows.
- **PASS — company-role integrity:** four composite references and service
  validation prevent cross-company role pairs while role deletion preserves
  company linkage and snapshots.
- **PASS — catalog, lifecycle and indexes:** normalized catalog identities,
  active lifecycle/range/source checks and six query-backed composite indexes
  match ORM definitions and approved query paths.
- **PASS — legacy compatibility:** compatible legacy schemas are adopted
  without rewriting data; ambiguous duplicates, ownership, references or row
  states stop in read-only preflight. Dormant OAuth, legacy token and resume
  migration surfaces remain preserved for separately reviewed cleanup.
- **PASS — transactional safety and downgrade:** the runner uses a PostgreSQL
  transaction plus advisory lock; R6 upgrades repeat preflight after bounded,
  deterministic table locks. Downgrades verify exact objects and block any
  lossy predecessor shape.
- **PASS — ORM/migration alignment:** focused schema tests and fresh PostgreSQL
  DDL compilation cover the affected mappings; all ten immutable migration
  hashes match their recorded baselines.
- **PASS — approved offline acceptance:** owner-confirmed full runtime is 516
  passed, 2 warnings in 583.73 seconds. Fresh R6.5 compilation, guarded import,
  dependency check, diff check and 516-test collection pass without source
  changes.
- **BLOCKED — production readiness, outside R6 closure:** main-database/live
  data preflight, verified backup/restore, production-scale query-plan review
  and production rollout approval were not performed. R8 job provenance, R9
  legal employer tenancy and later release/provider/privacy gates remain
  separate roadmap work.

R6 is **CLOSED/PASS for the approved offline/disposable scope**. Stop before
R7; no later batch is authorized by this closure.
