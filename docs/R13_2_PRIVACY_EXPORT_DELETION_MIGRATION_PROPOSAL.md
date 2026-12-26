# R13.2 Privacy Export and Candidate Deletion — Migration 20 Proposal

## Status and acceptance boundary

Prepared 2026-12-21 after the owner-confirmed R13.1 runtime acceptance
(72/72). Migration 20 is **CLOSED/PASS** on owner-confirmed guarded
disposable-PostgreSQL evidence: **81 passed, zero failures/errors/skips/warnings
in 318.69 seconds**. The latest summary did not repeat guard/hash markers;
previously verified `pytest_database_guard=PASS` and immutable hashes **20/20**
(19 predecessors unchanged) remain separate authoritative evidence. Migration
19 and all predecessor hashes remain unchanged. No live payment, external
delivery, retained-fixture mutation or irreversible production deletion is
enabled.
The implementation tightens the proposal's artifact task binding to `NOT NULL`,
adds composite request/subject foreign keys to disposition and request-event
evidence, upgrades privacy idempotency keys to the bounded identity pattern
used by durable commands, and protects explicit subject-state transitions.
Existing non-conforming legacy keys block migration rather than being rewritten.
The current migration-20 SHA-256 is
`40627db715a695d32bb265b09860596462bee6bffc78e365252ab985b0027ca3`. The
prior owner attempt reached 75 passed, 6 failed and 1 warning; local corrections established task linkage
before the immutable request insert, exercise deletion through its legitimate
subject-state service transitions, and use realistic active-user entitlement
fixtures. The subsequent owner rerun passed 81/81 with no reported warnings and
is the accepted R13.2 runtime result.

## Confirmed migration-19 gap

Migration 19 provides request identity/idempotency, immutable state events and a
`PRIVACY_EXPORT` task kind, but it cannot safely represent a downloadable
private artifact. `r13_task_intents.payload_ciphertext` is caller-encrypted
work input and is erased on every terminal transition; `result_digest` has no
storage handle, byte size, expiry or cleanup state. `r13_privacy_requests` has
no artifact identity, receipt digest, access-generation fence or per-table
disposition evidence. The existing `users.is_active` and
`authentication_sessions` fields can revoke ordinary sessions, but there is no
durable deletion generation for stale workers, recovery and delayed webhook
checks to compare. Encoding these values in `reason_code`, task payloads or
logs would be lossy and would violate the approved privacy and crash-recovery
requirements.

Therefore an application-only R13.2 implementation would either lose the
private export after task completion or permit a stale operation to restore
access. The safe next action is approval of the additive boundary below.

## Proposed migration 20 (`20261222_01_r13_privacy_export_deletion`)

All 19 predecessor migrations remain byte-for-byte immutable. The migration is
additive, PostgreSQL-only, repeat-safe and protected against downgrade when any
meaningful artifact, state or disposition evidence exists.

### `r13_privacy_subject_states`

One row per user, deterministically backfilled as `ACTIVE`:

| Column | Definition |
| --- | --- |
| `subject_user_id` | `INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE RESTRICT` |
| `state` | `VARCHAR(28) NOT NULL DEFAULT 'ACTIVE'`; `ACTIVE`, `DELETION_REQUESTED`, `DELETION_PROCESSING`, `DELETED_RESTRICTED`, `DELETION_FAILED_REVIEW` |
| `state_version` | `INTEGER NOT NULL DEFAULT 1`, check `>= 1` |
| `access_generation` | `BIGINT NOT NULL DEFAULT 0`, check `>= 0`; increments on deletion acceptance and every terminal recovery decision |
| `current_request_id` | `BIGINT NULL REFERENCES r13_privacy_requests(id) ON DELETE RESTRICT` |
| `requested_at`, `updated_at`, `completed_at` | `TIMESTAMPTZ`; `updated_at` is monotonic and completion is required for terminal states |

The unique subject row is locked before request/task rows. Authentication,
refresh, recovery, sensitive API dependencies and every privacy worker must
require `ACTIVE` and capture the current `access_generation`. A stale worker,
delayed webhook or recovery flow with an older generation fails closed.

### `r13_privacy_artifacts`

One private, versioned result per export request:

`id BIGSERIAL PRIMARY KEY`, `public_id UUID NOT NULL UNIQUE`,
`request_id BIGINT NOT NULL REFERENCES r13_privacy_requests(id) ON DELETE RESTRICT`,
`subject_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT`,
`task_id BIGINT NULL REFERENCES r13_task_intents(id) ON DELETE RESTRICT`,
`artifact_version INTEGER NOT NULL`, `format VARCHAR(12) NOT NULL`,
`storage_backend VARCHAR(24) NOT NULL`, `storage_key VARCHAR(255) NOT NULL`,
`content_digest CHAR(64) NOT NULL`, `byte_size INTEGER NOT NULL`,
`state VARCHAR(16) NOT NULL DEFAULT 'READY'`, `created_at`, `updated_at`,
`expires_at TIMESTAMPTZ NOT NULL`, `cleaned_at TIMESTAMPTZ NULL`.

Checks allow only `JSON`, `PRIVATE_LOCAL` or `PRIVATE_S3`, `READY|EXPIRED|CLEANED|FAILED`,
`1 <= byte_size <= 10485760`, lowercase SHA-256, non-empty opaque storage
keys, `expires_at > created_at`, and state/timestamp consistency. Unique
`(request_id, artifact_version)` and unique `(storage_backend, storage_key)`
prevent duplicate artifacts. An immutable trigger protects request, owner,
version, format, storage identity, digest and size; lifecycle transitions
require a newer `updated_at` and cannot restore `CLEANED` or overwrite a digest.
No URL, token, export body or personal identifier is stored in this table.

Migration 20 also adds `receipt_digest CHAR(64) NULL` and
`receipt_version INTEGER NULL` to `r13_privacy_requests`, with a digest and
version required only for a completed request. The receipt is a bounded
server-generated summary, never the artifact body.

### `r13_privacy_disposition_events`

Append-only evidence for the account-data inventory:

`id BIGSERIAL PRIMARY KEY`, `request_id BIGINT NOT NULL REFERENCES
r13_privacy_requests(id) ON DELETE RESTRICT`, `subject_user_id INTEGER NOT NULL
REFERENCES users(id) ON DELETE RESTRICT`, `event_version INTEGER NOT NULL`,
`component_code VARCHAR(48) NOT NULL`, `disposition VARCHAR(24) NOT NULL`,
`evidence_digest CHAR(64) NULL`, `row_count INTEGER NULL`,
`occurred_at TIMESTAMPTZ NOT NULL`.

`component_code` is a closed registry covering users, email identities,
sessions/recovery, resumes and objects, learning/progress, applications,
credentials, submissions/disclosures, subscriptions/commands, payment events,
security evidence, notifications, privacy requests and tasks. `disposition` is
`DELETED`, `REVOKED`, `ANONYMIZED`, `RETAINED_MINIMAL` or `BLOCKED_REVIEW`.
Unique `(request_id, event_version, component_code)` and an immutable trigger
prevent rewriting or deletion. Events contain no raw documents, URLs, secrets,
resume text, payment instruments or email content.

### Task-generation fence

Migration 20 adds nullable `subject_access_generation BIGINT` to
`r13_task_intents`, immutable after insertion, with a check requiring it for
user-scoped `PRIVACY_EXPORT`, `RESUME_PURGE` and deletion tasks. Handlers lock
the subject-state row and compare the captured generation before side effects.
This avoids relying on a string-encoded generation in `aggregate_id`.

## Disposition inventory that must be implemented after approval

The service must enumerate this registry under the subject lock before marking
deletion complete; an omitted component is a failed request, never a silent
success:

| Data class | Current tables / objects | Disposition |
| --- | --- | --- |
| Authentication and recovery | `refresh_tokens`, `password_reset_tokens`, `authentication_sessions`, `mfa_factors`, `mfa_recovery_codes`, active challenges and verification delivery intents | Revoke/delete operational secrets and sessions; retain only minimal security-event evidence. Recovery, refresh and login remain denied after the subject generation changes. |
| Personal profile and planning | `users`, `email_identities`, `user_targets`, `learning_progress`, `career_progress`, `career_goals`, gamification rows, coding/assessment/interview attempts | Deactivate the account and anonymize only fields approved by policy; delete progress/attempt material where no retention is required; never claim anonymization while an email or raw user identifier remains linkable. |
| Resume and derived artifacts | `resume_history`, legacy upload files, private managed-storage objects and ATS/skill-gap material | Revoke URLs first, quarantine/delete objects through `ResumeStorage`, then remove or anonymize metadata according to the approved retention policy. No resume body or extracted text enters an event or export outside its owner. |
| Applications and recruitment | `job_applications`, timeline/stage history, `employer_job_submissions`, disclosures, recruitment cases/events/access ledger | Withdraw current disclosure and candidate access immediately; retain minimal consent, withdrawal and recruitment-access evidence under restrictive FKs. Candidate-private notes and raw contact/resume material are not retained in the export artifact. |
| Credentials | `candidate_credentials`, idempotency rows and immutable credential events | Remove current evidence URLs; retain the minimum status, digest, actor and timestamp evidence required by the approved policy. Never rewrite reviewed events or imply issuer verification. |
| Financial and entitlement evidence | `subscriptions`, commands, payment events, processing/reconciliation rows and immutable financial events | Preserve immutable payment/subscription evidence and revoke derived entitlement. No deletion cascade may erase financial history; any anonymization must retain non-linkable accounting evidence only after owner/legal approval. |
| Security and privacy evidence | `security_events`, `r13_privacy_requests`, request events, disposition events and task evidence | Retain minimum pseudonymized evidence needed to prove authorization, consent, payment and deletion decisions. Raw secrets, payloads, URLs and documents are excluded. |

Restrictive foreign keys in the existing models include both deliberate
`RESTRICT` evidence boundaries (credentials, submissions, subscriptions and
R13 rows) and operational `CASCADE` rows (sessions, recovery tokens, progress
and resume metadata). The implementation must not rely on the FK action alone:
it must record the disposition event, revoke access, quarantine storage and
verify the absence of stale queued work before the request becomes terminal.

### Downgrade and ownership

The migration registers all three tables and the task column in the ownership
inventory. Downgrade first takes a table lock and refuses if any artifact,
subject-state row with a non-default state/generation, disposition event,
receipt or non-null task generation exists. Only a pristine, default-only
schema may be removed; predecessor rows are never rewritten or cascaded.

## Required service behavior after approval

The owner-scoped request/receipt/download routes will use the existing session,
CSRF, recent-authentication and durable-task services. Exact replay requires
the same owner, operation, idempotency key and canonical payload digest;
conflicts and stale versions fail closed. Export workers write an allowlisted,
versioned JSON artifact through the existing private storage adapter, verify
size and digest, commit metadata, and perform cleanup in a separate fenced
transaction. Download rechecks owner, `ACTIVE` state, expiry, digest and
`no-store` headers; it never returns a durable public URL.

Deletion acceptance locks subject state, request, sessions, disclosures,
resume metadata, credentials, submissions and subscription evidence in the
documented order; it revokes access and sensitive tasks before any allowed
disposition. Financial, consent, recruitment-access and security evidence is
retained minimally or pseudonymized only after an owner/legal retention policy
approves the exact treatment. Irreversible production deletion remains
disabled.

## Acceptance gate before implementation

Owner must approve migration 20 and the retention/disposition registry. Then
R13.2 can add the API/worker code and execute guarded disposable PostgreSQL
tests for artifact bounds/integrity/expiry, exact replay, crash recovery,
concurrency, generation fencing, session/disclosure revocation, restrictive
FKs, evidence preservation and cross-user isolation. Until that approval,
there is no safe R13.2 runtime command.
