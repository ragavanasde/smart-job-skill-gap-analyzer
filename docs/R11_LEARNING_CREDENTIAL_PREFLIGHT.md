# R11 Learning, Credentials and Deterministic Recommendations Preflight

## Status and approval boundary

Preflight prepared 2026-12-19 after owner-confirmed R1-R10 closure. R11.1
through R11.5 and aggregate R11 are now **CLOSED/PASS** on owner-confirmed
guarded evidence: 772 backend tests passed with 9 warnings in 1121.60 seconds,
the full browser workflow passed, the targeted PostgreSQL regression passed
59/59, migration integrity passed 17/17, and retained-fixture lifecycle plus
focused R11 browser acceptance passed. The nine warnings, including Starlette
TestClient deprecations, are non-blocking framework-maintenance debt. Providers,
monetization and automatic credential verification remain disabled; R12 is
planning-only until separately approved.

R1-R10 remain CLOSED/PASS. All sixteen predecessor migrations and their hashes
remain immutable. R11 must not activate external providers, course scraping,
course hosting, marketplace behavior, payment, affiliate tracking or automatic
credential verification.

## Evidence-backed implementation inventory

The audit below is based on source inspection. R11.1 static compilation,
contract collection and database-free policy checks have run; no PostgreSQL
operation or retained-fixture mutation was executed by Codex.

### Existing reusable learning and skill-gap foundation

- `app/models/content.py:57-70` defines migration-owned `LearningResource`
  rows with title, description, category, topic, skill, resource type, URL,
  source, `verified`, `active` and timestamps.
- `app/db/migrations/versions/v20261128_01_active_schema_baseline.py:113-126`
  creates `learning_resources`; the same migration creates
  `learning_progress` at approximately lines 269-278. Both are historical
  baseline tables and must not be rewritten in place outside a new migration.
- `app/api/content_api.py:50-57` exposes authenticated active/verified
  resource listing with optional skill/topic filters. The response is an
  explicit allowlist, but URL safety and structured course metadata are not
  enforced here.
- `app/models/learning_progress.py:9-32` owns candidate progress with a
  uniqueness boundary on `(user_id, roadmap_id, skill_key, item_type,
  item_key)`. `app/services/learning_progress_service.py:30-109` derives
  membership from the persisted target, ignores client-authored roadmap
  content, locks the user/target/item, preserves completed items and computes
  XP server-side.
- `app/services/learning_roadmap_integrity.py:42-80` regenerates canonical
  roadmaps from `UserTarget` and filters progress to current canonical
  membership. This is the compatibility boundary for existing progress.
- `app/models/user_target.py:29-92` stores one active candidate-owned target,
  its normalized match inputs, missing/matched skills and roadmap ID.
  `app/api/target_api.py:19-75` exposes active target, skill-gap, target
  selection, roadmap generation and target clearing under candidate RBAC.
- `app/services/skill_gap_service.py:13-87` provides normalization,
  deterministic exact/approved-alias matching, missing-skill explanations and
  market-count context. Semantic inference is explicitly disabled.
- `app/services/target_service.py:138-173` already combines missing-skill
  analysis with learning resources, coding questions, interview questions and
  a generated roadmap. The current learning list is a simple first-eight
  filter, not a scored, difficulty-aware recommendation contract.
- `app/roadmap/roadmap_generator.py:20-73` composes normalized skills with
  curated skill, resource, project and milestone libraries. `app/roadmap/
  resource_library.py` contains many static HTTPS links, but its unknown-skill
  fallback creates Google/YouTube search URLs and at least one curated entry
  uses HTTP. Those destinations require R11 validation/quarantine before being
  exposed as recommendations.
- `app/services/learning_service.py:21-99` still provides the legacy
  job-specific plan path from a visible job and the candidate's latest resume;
  it should remain compatible rather than become a second recommendation
  system.
- `frontend/src/pages/LearningDashboard.tsx:54-230`, `frontend/src/pages/
  Roadmap.tsx:35-154`, `frontend/src/api/learningApi.ts` and
  `frontend/src/contexts/WorkflowContext.tsx:95-242` already present roadmap
  navigation, progress synchronization, milestone controls and accessible
  learning-resource links. These clients must consume an additive contract,
  not duplicate roadmap state.

### Existing assessment and readiness foundation

- `app/models/content.py:9-54`, `app/api/coding_practice_api.py` and
  `app/services/coding_practice_service.py` provide curated coding questions,
  target-aware recommendations, server-side scoring and candidate-owned
  attempts. They are suitable as practical-exercise recommendation targets;
  R11 must not add a second exercise catalog.
- `app/api/mock_interview_api.py:38-57`, `app/services/mock_interview_service.py`
  and `app/models/mock_interview.py` provide candidate-owned assessment
  sessions, answers, scores and history. Scores are assessment evidence, not
  automatic credentials.
- `app/services/career_gps_service.py:81-233` aggregates learning progress,
  coding, interviews, roadmap and readiness. R11 must preserve its current
  inputs and avoid turning completion, XP or subscription state into hiring or
  credential authority.
- No candidate credential model, credential API, credential event ledger or
  manual verification workflow was found. `rg` inspection found no existing
  `credential` aggregate to reuse.

## Gap analysis

### Reuse

1. Keep `LearningResource` as the single curated catalog identity.
2. Keep `UserTarget`, `SkillGapService`, `RoadmapGenerator` and
   `LearningProgressService` as the target, recommendation-input and progress
   boundaries.
3. Reuse `CodingQuestion` and mock-interview services for practical exercises.
4. Reuse candidate RBAC, session/MFA controls, admin recent-TOTP controls,
   migration runner, immutable-hash ledger, guarded disposable PostgreSQL and
   existing frontend navigation/state patterns.

### Incomplete or unsafe

- Resource rows have no normalized provider/external identity, difficulty,
  cost class, estimated effort, credential outcome or review timestamp.
- Existing recommendations do not guarantee a free alternative, do not score
  relevance/difficulty deterministically and can depend on catalog row order.
- URL safety is not a catalog invariant. Unknown-skill fallbacks are search
  pages, not reviewed resources, and unsafe or HTTP destinations must not be
  emitted as trusted recommendations.
- The existing `verified` flag is content moderation state, not a credential
  verification proof. It must not be presented as candidate achievement.
- There is no durable candidate-owned credential identity, duplicate boundary,
  explicit self-reported/manual-verified status, expiry/revocation state or
  immutable status evidence.
- `learning_progress` is intentionally roadmap-item based and must not be
  overloaded with provider/course enrollment or credential claims.

### Redundancy to avoid

- Do not create a second learning resource table, a second roadmap generator,
  a second progress table or a new assessment catalog.
- Retire no legacy rows or endpoints in R11; compatibility and historical
  progress are release requirements.

## Minimal proposed architecture

### Curated catalog extension

Extend the existing `learning_resources` identity in additive migration 17;
do not create a second catalog. The proposed DDL-level additions are:

| Column | Exact type/nullability/default | Constraint or meaning |
|---|---|---|
| `resource_kind` | `VARCHAR(24) NOT NULL DEFAULT 'UNKNOWN'` | `COURSE`, `DOCUMENTATION`, `CREDENTIAL_PREP`, `PRACTICE`, `PROJECT`, `UNKNOWN`; legacy rows remain `UNKNOWN` unless a curator provides exact evidence. |
| `difficulty` | `VARCHAR(16) NOT NULL DEFAULT 'UNKNOWN'` | `BEGINNER`, `INTERMEDIATE`, `ADVANCED`, `UNKNOWN`; unknown is never ranked as known difficulty. |
| `learning_cost` | `VARCHAR(12) NOT NULL DEFAULT 'UNKNOWN'` | `FREE`, `PAID`, `UNKNOWN`; this class describes access to learning material, not a price or payment entitlement. |
| `certificate_cost` | `VARCHAR(12) NOT NULL DEFAULT 'UNKNOWN'` | `FREE`, `PAID`, `UNKNOWN`; separate from learning access and never used to imply that a credential exists. |
| `provider_key` | `VARCHAR(80) NULL` | Lower-case normalized reviewed provider slug; never inferred from a URL hostname. |
| `provider_external_key` | `VARCHAR(180) NULL` | NFKC-trimmed provider identifier; never a secret or URL token. |
| `canonical_url` | `VARCHAR(500) NULL` | Populated only after the approved host/path policy accepts the destination. Existing `url` remains historical input. |
| `estimated_hours` | `NUMERIC(6,2) NULL` | Must be greater than zero when present; no estimate is invented. |
| `credential_outcome` | `VARCHAR(120) NULL` | Curator-provided description only; null means no credential outcome is evidenced. |
| `review_status` | `VARCHAR(16) NOT NULL DEFAULT 'UNREVIEWED'` | `UNREVIEWED`, `APPROVED`, `QUARANTINED`, `RETIRED`; only `APPROVED` rows can be recommended. |
| `last_reviewed_at` | `TIMESTAMPTZ NULL` | Required for `APPROVED`, null otherwise. |

Add named checks for every vocabulary, `estimated_hours > 0`, and
`(review_status = 'APPROVED') = (canonical_url IS NOT NULL AND
last_reviewed_at IS NOT NULL)`. Add
`ix_learning_resources_r11_skill_kind (skill, resource_kind, review_status)`,
`ix_learning_resources_r11_review (review_status, difficulty, id)` and the
partial unique index
`uq_learning_resources_r11_provider_identity(provider_key,
provider_external_key) WHERE provider_key IS NOT NULL AND
provider_external_key IS NOT NULL`. Provider keys are ASCII-lower-case slugs
matching `[a-z0-9][a-z0-9._-]{0,79}`; external keys are Unicode-NFKC,
case-folded only where the provider's documented identity is case-insensitive,
trimmed and bounded to 180 characters. No inferred provider/cost/difficulty or
credential availability is permitted. `UNKNOWN` is the required conservative
classification for unreviewed legacy rows; `FREE` learning access does not mean
that a certificate is free, available or recognized.

The migration preserves every existing resource ID, `url`, active/verified
state, target, roadmap ID and progress row. It emits a deterministic
quarantine report for unsafe or unreviewed destinations; it never deletes a
resource or invalidates completed progress. `verified` remains content review,
not issuer or credential verification.

### Safe external destination policy

Canonicalization is a pure local operation: trim and Unicode-normalize, parse
an absolute URL, require `https`, reject controls/whitespace, credentials,
fragments, non-default ports, IP literals, localhost, loopback/link-local/
private/reserved DNS targets and malformed percent encodings, lower-case and
IDNA-normalize the hostname, normalize dot-segments in the path, and reject
sensitive query names (`token`, `key`, `auth`, `code`, `secret`, `password`,
`redirect`, `next`, `url`, `return`, and equivalents). Known redirect/search
wrappers (shorteners, search-result URLs and provider redirect endpoints) are
rejected. Percent-encoded path delimiters, dot segments, backslashes and
double-encoded paths are rejected rather than decoded. The approved registry is
an exact host plus reviewed path-prefix allowlist with an explicit per-rule
query-parameter allowlist (currently empty); broad suffixes and
hostname-derived provider identity are forbidden.
No server-side fetch, DNS verification or live provider call is performed.

Every consumer must use the same predicate: `content_api`, target responses,
legacy `learning_service` job plans, static roadmap/resource libraries,
unknown-skill search fallbacks, frontend `LearningDashboard` and `Roadmap`,
and any search fallback. Unsafe rows are quarantined and omitted (or rendered
as an internal unavailable state) without deleting historical resources or
progress. This syntactic policy reduces risk but cannot prove the remote
destination is benign; release policy must retain that limitation.

### Candidate-owned credentials

Add three owner-scoped tables in migration 17: `candidate_credentials`,
`candidate_credential_events` and `candidate_credential_idempotency`.
`candidate_credentials` has exact columns: `id BIGSERIAL PRIMARY KEY`,
`public_id UUID NOT NULL UNIQUE`, `user_id INTEGER NOT NULL REFERENCES users(id)
ON DELETE RESTRICT`, `learning_resource_id INTEGER NULL REFERENCES
learning_resources(id) ON DELETE RESTRICT`, `credential_kind VARCHAR(28) NOT
NULL`, `title VARCHAR(200) NOT NULL`, `issuer VARCHAR(200) NOT NULL`,
`title_normalized VARCHAR(200) NOT NULL`, `issuer_normalized VARCHAR(200) NOT
NULL`, `skill_keys JSONB NOT NULL DEFAULT '[]'`, `evidence_url VARCHAR(500)
NULL`, `evidence_url_digest CHAR(64) NULL`, `earned_at DATE NULL`, `expires_at
DATE NULL`, `status VARCHAR(20) NOT NULL DEFAULT 'SELF_REPORTED'`,
`verification_mode VARCHAR(24) NOT NULL DEFAULT 'SELF_REPORTED'`,
`review_code VARCHAR(40) NULL`, `state_version INTEGER NOT NULL DEFAULT 1`,
`supersedes_id BIGINT NULL` with the owner-bound composite foreign key
`(supersedes_id, user_id) -> candidate_credentials(id, user_id)` and
`ON DELETE RESTRICT`, `created_at/updated_at TIMESTAMPTZ NOT NULL`, and
`withdrawn_at TIMESTAMPTZ NULL`. Allowed statuses are `SELF_REPORTED`, `PENDING_REVIEW`,
`VERIFIED_MANUAL`, `REJECTED`, `EXPIRED`, `REVOKED` and `WITHDRAWN`; allowed
verification modes are `SELF_REPORTED` and `MANUAL_EVIDENCE_REVIEW`.
Issuer-confirmed status/mode is deliberately absent and disabled in R11. Checks bound
credential kind, status and verification mode,
limit skill keys to an allowlisted array of normalized keys, require
`expires_at >= earned_at`, require a digest for an evidence URL, and require
`verification_mode = 'SELF_REPORTED'` for candidate-created rows. A partial
unique index on `(user_id, issuer_normalized, title_normalized,
credential_kind)` excludes terminal `WITHDRAWN`, `REJECTED`, `REVOKED` and
`EXPIRED` rows; a terminal resubmission must reference `supersedes_id`.

`candidate_credential_events` has `id BIGSERIAL PRIMARY KEY`,
`credential_id BIGINT NOT NULL`, `user_id INTEGER NOT NULL`,
`actor_user_id INTEGER NOT NULL` (all restrictive foreign keys),
`event_type VARCHAR(28) NOT NULL`, `from_status VARCHAR(20) NULL`,
`to_status VARCHAR(20) NOT NULL`, `from_version INTEGER NULL`,
`to_version INTEGER NOT NULL`, `reason_code VARCHAR(40) NULL`,
`evidence_digest CHAR(64) NULL`, and `occurred_at TIMESTAMPTZ NOT NULL`. Its unique key is
`(credential_id, to_version)` and a database trigger rejects UPDATE/DELETE.
`candidate_credential_idempotency` has owner/actor restrictive foreign keys,
`operation VARCHAR(20)`, normalized `idempotency_key VARCHAR(120)`,
`payload_hash CHAR(64)`, credential ID, resulting version and timestamp, with
a unique `(user_id, actor_user_id, operation, idempotency_key)` and an immutable
trigger. Exact retries return the original result; changed payloads conflict.
No table stores raw documents, government IDs, provider secrets, resume data or
raw sensitive URL tokens.

The credential transition matrix is:

| Transition | Actor and prerequisites | Version/terminal rule |
|---|---|---|
| create -> `SELF_REPORTED` | Candidate session; valid owner fields; no duplicate active identity | Version 1; append `CREATED`; never automatic. |
| `SELF_REPORTED` -> `PENDING_REVIEW` | Candidate owner requests review with explicit evidence scope | Current version and idempotency key; append event. |
| `SELF_REPORTED` -> `SELF_REPORTED` correction | Candidate owner, same record, optimistic version | Increment version; no verification change. |
| `PENDING_REVIEW` -> `VERIFIED_MANUAL` | Admin with recent TOTP and allowlisted decision/reason after manual evidence review | Increment once; event says manual, never issuer-confirmed. |
| `PENDING_REVIEW` -> `REJECTED` | Admin recent TOTP, allowlisted reason | Terminal; candidate resubmits a new row linked by `supersedes_id`. |
| Any non-terminal -> `WITHDRAWN` | Candidate owner; no employer authority required | Terminal; delete current evidence URL in the same transaction, retain digest/event. |
| reviewed -> `EXPIRED` or `REVOKED` | Authorized admin/reconciliation with recent TOTP for explicit expiry/revocation | Terminal event; date expiry also fails closed at read time. |

`VERIFIED_MANUAL` never implies issuer authenticity. There is no transition from
learning completion, assessment score, payment or premium status. All mutations
lock user, credential, idempotency key and then append the event in that order;
replays recheck current actor authorization, exact payload hash and current
state version: an identical committed key returns the original public ID and
version; a changed payload with the same actor/key is a conflict; a stale
version is rejected even when the key is new. Unique
constraints convert concurrent duplicates to one canonical result, while an
immutable event trigger protects history.

The request-for-review contract is candidate-only:
`POST /credentials/{public_id}/request-review` accepts an expected version,
bounded evidence metadata and an idempotency key; it can only move
`SELF_REPORTED` to `PENDING_REVIEW`. Withdrawal is
`POST /credentials/{public_id}/withdraw`, terminal and idempotent; it clears the
current evidence URL in the same transaction but retains only its digest in the
event. Rejection or withdrawal cannot be reopened: a same-owner resubmission
must create a new row with `supersedes_id`, and the active normalized owner,
issuer, title and kind unique boundary prevents duplicates.

If the owner declines migration 17, R11 can provide read-only curated
recommendations using existing rows, but it cannot safely deliver durable
candidate credential tracking. No application-only workaround should store
credentials in `learning_progress`, JSON blobs on `UserTarget`, analytics or
client storage.

### Deterministic recommendation contract

Add a candidate-authenticated read service and response contract backed by the
active target and canonical gap analysis:

`GET /learning/recommendations?limit=...`

The server derives the candidate and active target from the session. Each item
contains only catalog data: public resource ID, title, kind, provider label,
skill key, relevance reason, difficulty, cost type, estimated effort, safe URL,
credential outcome and a deterministic rank explanation. It never accepts
client skill gaps, subscription state, commission state or candidate identity.

`limit` is a bounded per-skill page size from 1 through 10, and `skill_limit`
is a bounded number of groups from 1 through 20. Groups are ordered by gap
priority (`HIGH`, `MEDIUM`, `LOW`) and then normalized skill key. Within a
group the exact precedence is: exact canonical skill, target-role relevance,
approved review status, learning access (`FREE`, then `PAID`, then `UNKNOWN`),
difficulty suitability (requested level, adjacent level, then `UNKNOWN`),
normalized provider key, normalized external key, and immutable resource ID.
All ties use those fields in that order; insertion order is never observable.
Each group reserves its first eligible `FREE` learning item (by the same stable
rank tuple) before filling remaining slots, when one exists;
`FREE` learning access does not promise a free certificate. Pagination uses a
stable `(skill_key, resource_id)` cursor, preserving the free-alternative
guarantee within bounded responses.

Unknown difficulty, unknown cost and missing credential outcome are displayed
as `UNKNOWN`, never treated as free or verified. A missing active target returns
`200 {target: null, groups: [], reason: "NO_ACTIVE_TARGET"}`. A stale target or
canonical-gap mismatch returns `409 TARGET_STALE` without using client-supplied
gaps. Quarantined, retired, inactive, unsafe or unavailable resources are
excluded; an empty group returns `NO_APPROVED_RESOURCE`. The cursor carries the
target roadmap ID and canonical gap digest; a target change invalidates it with
`409 TARGET_CHANGED` rather than mixing recommendation generations. Existing
`/targets/active/skill-gap`, `/learning/resources`, `/roadmap/generate` and
legacy job-plan responses remain backward compatible and use the same URL
predicate when composed.

### Credential API contract

Candidate-only endpoints are proposed:

- `GET /credentials` and `GET /credentials/{public_id}` — owner-scoped,
  bounded, explicit allowlists;
- `POST /credentials` — authenticated owner creates a self-reported record;
- `PATCH /credentials/{public_id}` — owner may correct self-reported fields,
  never set a verified status or overwrite immutable evidence;
- `POST /credentials/{public_id}/withdraw` or delete — documented retention
  behavior, idempotent and audited;
- `POST /credentials/{public_id}/resubmit` — same-owner terminal resubmission
  linked by `supersedes_id`, never an automatic reopen;
- `POST /admin/credentials/{public_id}/review` is the bounded manual-review
  transition proposed for R11. It requires existing admin authorization and
  recent TOTP, accepts only an allowlisted decision/reason, and appends an
  immutable event. No automatic provider verification is in R11.
- `POST /admin/credentials/{public_id}/lifecycle` — recent-TOTP admin expiry
  or revocation only for manually reviewed claims; date expiry fails closed at
  reads and never silently restores evidence.

## Migration necessity and compatibility

Migration 17 (`20261219_01_learning_catalog_credentials`) is **required** for the approved full R11 scope because the
current schema has no candidate credential identity and `learning_resources`
cannot represent the required provider, cost, difficulty and safe-link
metadata. It must be additive, ordered after migration 16, and preserve every
predecessor byte and hash. The proposal must include clean upgrade from the
16-version boundary, repeat-safe upgrade, rollback on an empty R11 schema,
protected downgrade after credential evidence, historical boundaries, ORM
ownership registration and exact hash verification.

No row rewrite may alter existing user targets, roadmap IDs, learning progress,
assessment attempts, resume ownership or historical evidence. Existing catalog
backfill is deterministic: legacy `resource_kind`, provider, cost, certificate
availability, difficulty, canonical URL and review status remain
`UNKNOWN`/`UNREVIEWED` unless explicitly evidenced; no `resource_type` guess is
promoted. Every row receives a stable deterministic classification; clearly
unsafe legacy URLs are `QUARANTINED`, all other legacy rows remain
`UNREVIEWED`, and no unsafe URL is silently enabled. Downgrade refuses
when any credential/event/idempotency row exists or when non-default R11 catalog
metadata would be lost; an empty/default-only R11 schema may be removed without
touching baseline rows. Migration 17 registers all three tables in the ORM
ownership inventory, but no credential table is reachable from an API until its
approved service and route allowlist exist. Historical tests stop explicitly at
migration 16, current-service tests use 17, and exact route-contract fixtures
enumerate the new routes. Browser fixture migration 12-to-16 remains a
separately retained owner procedure; migration 17 must not be applied to it
without later approval.

## Security, privacy, accessibility and abuse review

- Backend derives user identity from the authenticated session and enforces
  owner filters in every credential query. Client user IDs, statuses, verified
  flags, issuer identity and target/gap payloads are never authority.
- Candidate credential responses exclude private resume material, contact data,
  authentication/MFA fields, internal review notes, other users' credentials,
  provider secrets and arbitrary audit internals.
- Evidence URLs, when retained for the candidate's current record, are never
  copied into immutable events, server logs, diagnostics, screenshots or other
  browser artifacts; query-bearing/sensitive URLs are rejected rather than
  stored. Employer responses never include credential evidence URLs.
- Status transitions fail closed. Completing a resource, coding exercise,
  interview or paid course never creates a verified skill or credential. Only
  a separately authorized manual review may set verified status.
- URLs accept only reviewed HTTPS destinations with canonical host/path rules;
  reject localhost, IP literals, non-HTTPS, control characters, embedded
  credentials, unsafe query parameters and open redirect wrappers. External
  links use `noopener noreferrer` and disclose that the destination is
  external. No candidate PII is sent to providers.
- Validate bounded titles, issuer names, skill lists, dates, URLs and list
  limits. Normalize before uniqueness checks. Use transaction locks and unique
  constraints for duplicate credentials and idempotent mutations.
- Recommendations are independent of subscription, premium, commission,
  employer interest and hiring outcome. Paid resources never displace all free
  alternatives.
- Frontend must expose status, cost, difficulty and verification labels in
  text, support keyboard/screen-reader operation, avoid color-only status and
  keep focus/error semantics consistent with existing R7-R10 checks.
- Abuse tests must cover cross-user IDs, forged verified status, duplicate and
  concurrent credential creation, unsafe URLs, XSS payloads, stale target
  changes, expired/revoked credentials, mass enumeration and replayed updates.
- The minimum retained evidence allowlist is public credential ID, owner binding,
  normalized title/issuer/kind, bounded skill keys, status, verification mode,
  dates, evidence digest, reason code, actor ID and timestamp. Withdrawal
  removes the current evidence URL in the same transaction; events and logs
  never contain raw documents, government IDs, resume material, provider
  secrets or URL query tokens. Candidate responses expose only owner-scoped
  allowlisted fields, and employers have no R11 credential route.
- Account deletion and R13 must explicitly choose anonymization versus retained
  minimal evidence under restrictive foreign keys. R11 cannot enable production
  credential verification until retention, operational review and incident
  procedures are approved. Syntax checks reduce URL risk but cannot prove a
  remote destination is benign.

## R12 compatibility boundary

R11 may store provider/external identity, canonical URL, `FREE`/`PAID` cost
class and curator review metadata so a future R12 affiliate layer can map an
approved resource without changing candidate ownership or recommendation
identity. R11 does **not** store affiliate links, commission rates, click or
conversion events, payment state, subscription entitlements, checkout data or
provider API credentials. Any R12 monetization must be a separately approved
batch and must not alter deterministic relevance or free-alternative policy.

## Ordered implementation batches and acceptance criteria

### R11.1 — Catalog contract, migration 17 and safe curation

Owner approves migration 17, metadata vocabulary, HTTPS validator, existing-row
review report and downgrade policy. Before database work, run metadata/URL
contract tests and exact route/ORM ownership checks. Acceptance: clean,
fourteen/sixteen-version historical-boundary and repeat-safe upgrade, protected
downgrade, all 16 predecessor hashes exact, deterministic catalog identity,
unsafe links quarantined, no duplicate catalog, and no change to legacy
progress/targets.

### R11.2 — Deterministic gap-to-resource recommendations

Implement one repository/service boundary using canonical target gaps and the
catalog. Start with pure ranking/limit tests, then API contract tests.
Acceptance: stable ordering independent of insertion order, exact
skill/relevance/difficulty explanations, one free-learning alternative per
eligible skill, bounded cursor pagination, explicit unknown/stale/unavailable
behavior, premium/commission independence, candidate isolation and
backward-compatible legacy endpoints.

### R11.3 — Candidate credential ownership and evidence

Add candidate-only CRUD/receipt behavior plus the narrowly scoped admin/manual
review transition and immutable events. Begin with the transition matrix and
serialization/privacy tests before integration. Acceptance: owner isolation,
self-reported-only candidate creation, recent-TOTP admin review, server-
controlled status, correction/rejection/resubmission/expiry/revocation rules,
duplicate/concurrency safety, safe URL/date validation, explicit status labels,
minimal retained evidence, exact idempotent retries, immutable event triggers
and protected downgrade.

### R11.4 — Progress, roadmap, assessment and frontend compatibility

Compose recommendations into existing roadmap/learning views without creating
another progress system. Run legacy API/roadmap/progress compatibility
contracts before browser tests. Acceptance: existing progress and roadmap IDs
remain unchanged; coding/interview exercises remain candidate-owned; resource
links are accessible and safe; no credential is inferred from progress; unknown
and quarantined states are explicit; frontend lint, build, TypeScript and
focused browser workflows pass.

### R11.5 — Aggregate and release-gate verification

Run migration, security/privacy, deterministic ranking, ownership, concurrency,
historical-boundary, frontend, browser and full guarded PostgreSQL aggregates.
Acceptance: exact migration ledger including approved migration 17, clean
upgrade/rollback evidence, retained fixture remains separately controlled,
database isolation, launcher lifecycle and full aggregate pass. The retained
browser fixture stays at its approved boundary unless the owner separately
approves additive upgrade and provisioning. Production and live-provider
activation remain outside R11.

## Regression strategy

- Gate each batch with static contract checks before expensive integration:
  schema/ORM ownership and exact route allowlists for R11.1, pure ranking and
  URL corpus tests for R11.2, transition/serialization/privacy tests for R11.3,
  legacy API and frontend type/lint/build checks for R11.4, then the guarded
  aggregate for R11.5. A required but unexecuted gate is BLOCKED, never PASS.
- Unit/service: normalization, URL policy, stable rank, free fallback,
  difficulty, unknown skill, malformed metadata and no-result behavior.
- Database: migration 16-to-17 clean/legacy/repeat/concurrent start,
  ownership FKs, unique identities, immutable events, protected downgrade,
  existing progress/target preservation and historical migration boundaries.
- API/security: candidate isolation, forged status/user IDs, admin/manual
  review authorization, idempotency, stale updates, pagination limits,
  redacted errors/logs and no external PII.
- Compatibility: existing learning-resource listing, legacy job-plan,
  roadmap generation, progress sync/update, coding/interview APIs and Career
  GPS outputs retain their current contracts and scores.
- Frontend/browser: target gaps to recommendations, free/paid labels,
  credential self-reported versus verified presentation, safe external links,
  keyboard/accessibility states, logout/stale response clearing and no secret
  artifacts. Use synthetic catalog/provider-neutral fixtures only.
- Aggregate: run guarded disposable PostgreSQL tests, frontend static gates,
  Playwright collection/browser workflow, migration hashes and launcher
  lifecycle. Retained browser migration/provisioning requires a separate owner
  approval and must use sanitized diagnostics. Do not reset or upgrade the
  retained browser database without that approval.

## Explicit exclusions, risks and owner gates

Excluded: course marketplace, checkout, affiliate/commission tracking, live
provider APIs, scraping, hosted course content, automatic credential
verification, employer credential visibility, paid ranking, premium gating,
local/paid AI, social features, R12/R13/R14 implementation and migration 18.

Risks: unsafe legacy URLs require curator decisions; migration 17 adds a new
protected downgrade boundary; credential retention/deletion must align with
R13 privacy policy; external providers may change content without live checks;
manual verification capacity and credential taxonomy need owner policy.

Owner approval gates before R11.1 were satisfied: migration 17, the exact
catalog/table boundary, URL quarantine policy and credential evidence
constraints were approved. R11.1 through R11.5 and aggregate R11 are now
owner-confirmed CLOSED/PASS on the evidence above. All external integrations
remain disabled.

## Current result

**R11.1 CLOSED/PASS; R11.2 CLOSED/PASS; R11.3 CLOSED/PASS; R11.4
CLOSED/PASS; R11.5 CLOSED/PASS; aggregate R11 CLOSED/PASS.** The approved
catalog, deterministic recommendation, owner-scoped credential lifecycle,
frontend, retained-fixture and aggregate boundaries are accepted on the owner
evidence above. Historical migration-boundary and synthetic-password
corrections are retained as preventive lessons for R12-R14 compatibility work.
