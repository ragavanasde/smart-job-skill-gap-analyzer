# Phase 03-A2 — Existing Schema Inventory and Duplicate Assessment

## Status and evidence boundary

Phase 03-A1 is closed as **PASS for architecture and documentation
verification**. This document completes the Phase 03-A2 repository/schema
assessment without changing runtime source, schema, dependencies, accounts or
provider state.

Evidence came from read-only inspection of the SQLAlchemy models and metadata,
authentication/administration routes, password-recovery service, explicit
migration ledger, schema bootstrap, deployment order and existing tests. No
database or provider was accessed and no pytest suite was run. Therefore:

- the implemented model and code behavior below is verified;
- the privacy-safe queries are ready for a disposable PostgreSQL rehearsal;
- actual historical account counts and collision results are **NOT VERIFIED**;
- no statement in this assessment claims that a main or production database is
  collision-free.

The confirmed backend baseline remains **266 passed, 2 warnings in 83.90s**.

## 1. Current identity table and column inventory

### `users` — canonical account

| Column | Model definition | Identity significance |
| --- | --- | --- |
| `id` | `INTEGER`, primary key, non-null | Canonical principal ID. Every value and referring FK must be preserved. |
| `full_name` | `VARCHAR(120)`, non-null | User profile data; not an identity key. |
| `email` | `VARCHAR(254)`, non-null, unique indexed | Current login/recovery identifier. Uniqueness is exact/case-sensitive at the database layer. |
| `password_hash` | `VARCHAR(255)`, non-null | Current bcrypt credential. Never select into reports or rewrite during migration. |
| `role` | native SQLAlchemy enum `role`, non-null | PostgreSQL values are enum names `ADMIN` and `USER`; API values are `admin` and `user`. |
| `is_active` | `BOOLEAN`, non-null | Account availability flag. |
| `last_login` | timezone-aware timestamp, nullable | Activity metadata, not authentication state. |
| `created_at` | timezone-aware timestamp, non-null | Account provenance timestamp. |
| `updated_at` | timezone-aware timestamp, non-null | General update timestamp. |

The defaults for role, active state and timestamps are ORM-side defaults, not
documented server defaults. A3 must not assume raw SQL inserts can omit them.

### `refresh_tokens` — current refresh-session persistence

| Column | Model definition | Assessment |
| --- | --- | --- |
| `id` | `INTEGER`, primary key | Row identity only; not a browser-visible session ID. |
| `user_id` | non-null FK to `users.id`, indexed, `ON DELETE CASCADE` | Account ownership. |
| `token_hash` | `VARCHAR(64)`, non-null, unique | SHA-256 digest; raw refresh JWT is not stored. |
| `expires_at` | timezone-aware timestamp, non-null | Server-side expiry check. |
| `revoked_at` | timezone-aware timestamp, nullable | Rotation/logout/reset revocation marker. |
| `created_at` | timezone-aware timestamp, non-null | Issuance timestamp. |

The table does not represent a session family, predecessor/successor, reuse
event, device, last use, assurance level, security version or account-wide
revocation generation. A stored digest cannot prove that the JWT `sub` agrees
with `user_id` without the unavailable raw token; runtime refresh checks both.

### `password_reset_tokens` — recovery challenge persistence

| Column | Model definition | Assessment |
| --- | --- | --- |
| `id` | `INTEGER`, primary key | Challenge row ID. |
| `user_id` | non-null FK to `users.id`, indexed, `ON DELETE CASCADE` | Account ownership. |
| `token_hash` | `VARCHAR(64)`, non-null, unique | SHA-256 digest; raw token is not stored. |
| `expires_at` | timezone-aware timestamp, non-null | Capped to 15 minutes by current service code. |
| `used_at` | timezone-aware timestamp, nullable | Used/replaced marker. |
| `created_at` | timezone-aware timestamp, non-null | Issuance timestamp. |

There is no database constraint limiting an account to one live challenge.
Service code obtains the user lock, marks prior unused rows used and inserts one
replacement in the same transaction.

### Identity-adjacent administration tables

| Table | Columns relevant to identity | Assessment |
| --- | --- | --- |
| `admin_activity_logs` | integer PK; nullable indexed `admin_user_id` FK with `ON DELETE SET NULL`; action/resource/detail/JSON/timestamp indexes | Generic admin audit, not the structured security-event model selected by A1. Null actors are legitimate after user deletion. Detail fields require continued redaction. |
| `system_settings` | string PK `key`; nullable `value`; nullable `updated_by` FK with `ON DELETE SET NULL`; timestamp | Records updater provenance but may contain secret-like values; existing response/export redaction must remain. |
| `schema_migrations` | version PK, description, applied timestamp | Explicit ledger currently contains only the resume-storage migration. No identity migration exists. |

No implemented table currently represents email identities, verified-email
state, OAuth issuer/subject identities, authentication sessions, security
versions, verification challenges/delivery intents, MFA factors, recovery
codes, organization memberships or dedicated security events.

## 2. Keys, indexes and uniqueness constraints

Metadata inspection establishes the following intended schema:

| Object | Primary/foreign keys | Indexes and uniqueness |
| --- | --- | --- |
| `users` | PK `id` | `ix_users_email`, unique on `email`. There is no normalized/case-insensitive index. |
| `refresh_tokens` | PK `id`; `user_id -> users.id` cascade | non-unique `ix_refresh_tokens_user_id`; unique constraint on `token_hash`. |
| `password_reset_tokens` | PK `id`; `user_id -> users.id` cascade | non-unique `ix_password_reset_tokens_user_id`; unique constraint on `token_hash`. |
| `admin_activity_logs` | PK `id`; nullable `admin_user_id -> users.id` set-null | indexes on `id`, actor, action, resource and creation time. |
| `system_settings` | PK `key`; nullable `updated_by -> users.id` set-null | no separate updater index in model metadata. |

The model-level unique email index prevents exact duplicates only if the
historical database actually has the intended index. PostgreSQL uniqueness on
`VARCHAR` is case-sensitive, so it permits `Person@example.test` and
`person@example.test`, as well as values differing by edge whitespace.

The `role` column is configured as native enum name `role` with allowed stored
labels `ADMIN` and `USER`. Historical drift to a string column or differently
named enum values must block A3 until reviewed.

## 3. Email normalization and registration behavior

The same `normalize_email()` Pydantic validator is used for registration,
login and forgot-password input. It:

1. applies Python `str.strip()`;
2. applies Python `str.lower()`;
3. requires a simplified `^[^\s@]+@[^\s@]+\.[^\s@]+$` shape; and
4. rejects strings longer than 254 characters.

Registration then checks `User.email == normalized_email`, creates only
`Role.USER`, flushes the insert, creates refresh-token persistence and commits
the account and tokens together. The database unique index is the final exact
duplicate boundary, but the route does not translate a concurrent unique-index
failure into the documented 409 response. Existing tests cover a sequential
exact duplicate, not concurrent registration or case/whitespace variants.

Risks and compatibility conclusions:

- New accounts created through these APIs are trimmed and lowercase.
- Direct ORM/SQL writes, old code or imports can bypass the validator.
- Python `lower()` is not Unicode `casefold()` and does not normalize Unicode
  composition. PostgreSQL `lower()` behavior depends on database locale and is
  only a screening approximation for the Python behavior.
- Provider-specific Gmail dot/plus rewriting is prohibited; it would merge
  distinct user-controlled identifiers without evidence.
- A3 must choose and freeze one application normalizer, compute it without
  changing `users.email`, and block on every ambiguous collision.

For compatibility, the minimum A3 backfill key should preserve current
`strip().lower()` semantics. A2 also requires a stricter comparison report for
Unicode normalization/casefold differences before any unique normalized index
is created. A difference is a review item, not authority to merge accounts.

## 4. Role and privilege assignment inventory

- Only global `ADMIN` and `USER` roles exist. Employer/recruiter and
  organization membership roles do not exist.
- Public registration hard-codes `Role.USER`; request data cannot select a
  role.
- Backend `require_roles()` evaluates the current database user row on every
  request. Frontend role routing is convenience only and is not authoritative.
- Many candidate routers require exactly `Role.USER`; administrators are not
  implicitly candidates on those routes. Other authenticated routers accept
  either current role through `get_current_user()`.
- Administrative endpoints require `Role.ADMIN` and can change another
  account's role between `USER` and `ADMIN`. The current update endpoint also
  permits an administrator to demote itself; it blocks only self-deactivation.
- A role change currently has no MFA/step-up requirement, dedicated security
  event or explicit refresh-session revocation. Because authorization reloads
  the user row, its privilege effect is immediate for subsequent requests.
- Public recovery excludes administrators. Administrative recovery rejects any
  account whose role is not `USER`.
- `app/seed/admin_seed.py` is empty. Documentation describes database promotion
  or setup seeding, but the repository contains no reviewed admin-provisioning
  implementation. Historical administrator provenance is therefore unknown.
- OAuth claims cannot currently assign roles because OAuth does not exist; A3
  must preserve that boundary in its schema.

Unexpected `role::text` values, a non-native enum, or enum labels other than
`ADMIN`/`USER` are migration blockers. A3 must not convert, default or elevate
an unknown value.

## 5. Refresh-session and password-recovery assessment

### Refresh behavior

Access and refresh JWTs share the configured signing secret. A refresh JWT is
returned in the response body, while only its SHA-256 digest is stored. Refresh
locks the user first and token row second, validates account activity, digest,
expiry and JWT subject, marks the row revoked, inserts the successor and commits.
Logout marks the presented digest revoked. Multiple independent live refresh
rows per account are permitted.

This preserves basic rotation but cannot represent A1's session-family reuse
detection or immediate access-token revocation. A3 must add structures without
rewriting or deleting current rows. Later Phase 03-C—not A3—must define the
controlled cutover/revocation of legacy refresh tokens.

### Password recovery

Recovery uses 256-bit random opaque tokens, stores only SHA-256 digests, caps
expiry at 15 minutes, serializes issuance/redemption with a user lock, replaces
older unused challenges, enforces one-time redemption, and revokes current
refresh rows after successful password replacement. Public responses are
generic and privileged public recovery is disabled.

Remaining schema limitations are no verified-email identity, no durable
delivery intent, no attempt/rate counters, no purpose field, and no database
constraint for one live token. Existing recovery tests provide strong replay,
rollback, authorization and concurrency coverage, but they do not prove the
historical tables contain no malformed/orphaned rows.

## 6. Identity ownership relationships

The following model-defined relationships point to the canonical `users.id`:

| Child relationship | Nullability / deletion | Migration rule |
| --- | --- | --- |
| `refresh_tokens.user_id`, `password_reset_tokens.user_id` | non-null / cascade | Preserve ownership and rows byte-for-byte in A3. |
| `admin_activity_logs.admin_user_id`, `system_settings.updated_by` | nullable / set null | Preserve actor/updater where present; a null can be intentional history. |
| `career_progress.user_id`, `user_gamification.user_id` | non-null / cascade; unique | Preserve one-to-one identity. |
| `career_goals.user_id`, `user_badges.user_id`, `achievements.user_id`, `gamification_events.user_id` | non-null / cascade | Preserve every association. |
| `job_applications.user_id` | nullable / cascade | Non-null orphans are invalid; null rows are legacy/unowned and must not be auto-assigned. |
| `application_stage_history.changed_by_user_id` | non-null / cascade | Preserve historical actor. |
| `learning_progress.user_id` | non-null / cascade | Preserve learning ownership. |
| `mock_interviews.user_id`, `assessment_attempts.user_id`, `coding_attempts.user_id` | non-null / cascade | Preserve assessment/interview/code ownership. |
| `resume_history.user_id` | nullable / cascade | Non-null orphans are invalid; null legacy rows remain unassigned and are not an identity merge input. |
| `user_targets.user_id` | non-null / cascade | Preserve target ownership. |

These 18 foreign-key edges mean replacing `users.id`, copying accounts into new
IDs or deleting collision participants is prohibited. A3 adds identity records
around `users`; it does not replace the principal table.

## 7. Duplicate, collision and invalid-data assessment

### Statically established risks

| Category | Static conclusion | Required disposition |
| --- | --- | --- |
| Exact email duplicates | Intended unique index prevents them, but actual historical constraint/data was not inspected. | Count groups and verify the index; any group blocks A3. |
| Case-insensitive collisions | Permitted by the current database index if data bypassed API normalization. | Count `lower(email)` groups; never choose a winner automatically. |
| Whitespace collisions | Permitted if data bypassed API normalization. | Count edge-whitespace and trim/lower groups. |
| Unicode-equivalent identifiers | Neither current validator nor database index handles normalization/casefold equivalence. | Compare using the approved A3 normalizer outside raw SQL; review every group. |
| Invalid email identifiers | Database only enforces type/length/nullability, not the API regex. | Count blank, oversized, whitespace and shape failures. |
| Duplicate token digests | Per-table unique constraints should prevent them if present. | Verify constraints and group counts; cross-table collisions are also reported. |
| Orphan relationships | Intended FKs should prevent non-null orphans if present/enforced. | Count every FK edge; do not reassign or delete. |
| Unexpected privilege values | Native enum should prevent them if intact. | Verify type and values; unknown values block migration. |
| Legacy identity remnants | Known old tables/columns are named in `_remove_obsolete_auth_schema()`. | Inventory and preserve for review; never invoke destructive cleanup. |

### Important legacy-cleanup finding

`app/db/init_db.py` contains `_remove_obsolete_auth_schema()`, which would drop
`email_verification_tokens` and `audit_logs` and remove provider, verification,
avatar and lockout columns from `users`. It is not called by `create_schema()`.
Its existence is evidence that installations may contain identity history not
represented by current models. A3 must not call or copy this function. Any such
object found by preflight blocks migration pending provenance and retention
review.

### Historical-data result

No main or historical database was accessed. Consequently all historical
finding counts are **UNKNOWN**, not zero. This is an explicit production A3
blocker until separately authorized read-only evidence exists.

## 8. Read-only duplicate preflight

[`PHASE_03_A2_IDENTITY_PREFLIGHT.sql`](PHASE_03_A2_IDENTITY_PREFLIGHT.sql)
contains the complete privacy-safe query set. It:

- starts a read-only transaction with bounded statement/lock timeouts;
- fails unless the database/user are exactly `sjsg_test_db`/`sjsg_test`;
- inventories identity columns, constraints and indexes;
- returns counts—not values—for invalid accounts, duplicate/collision groups,
  malformed token records and ownership anomalies;
- checks all 18 `users.id` foreign-key edges;
- reports nullable legacy ownership separately from true non-null orphans;
- names known and pattern-matched candidate legacy identity objects without
  reading their contents; and
- rolls back unconditionally.

It never selects an email, full name, password hash, token hash, credential or
provider value. PostgreSQL `lower()`/whitespace checks are screening checks;
they do not settle Unicode identity equivalence.

## 9. Existing-account compatibility and migration prerequisites

Before A3 can run against any database, all of the following are mandatory:

1. Verify the exact database identity under separate authorization.
2. Verify actual identity columns, native enum, constraints, indexes and all
   foreign keys rather than assuming model metadata equals deployed schema.
3. Preserve every `users.id`, account status, role, timestamp, email string and
   password hash byte-for-byte.
4. Require zero unreviewed exact, normalized, Unicode-equivalent or provider
   identity collisions. A reviewed exception still cannot auto-merge accounts.
5. Require zero invalid/unusable login identifiers, incompatible password
   hashes, unexpected roles, duplicate/malformed digests and non-null orphans,
   or stop with a separately approved remediation plan.
6. Inventory known and unknown legacy identity tables/columns. Do not drop,
   rename, reinterpret or copy them without a provenance/retention decision.
7. Backfill one primary email identity only for a collision-free account and
   mark it unverified unless trustworthy verification evidence is explicitly
   approved.
8. Keep current `users.email`, `users.password_hash`, role, refresh and reset
   structures intact through A3 and the later compatibility window.
9. Use the existing explicit migration ledger with a new ordered identity
   version, deterministic preflight, idempotent rerun and bounded locks.
10. Rehearse only on disposable PostgreSQL with synthetic collision, orphan,
    legacy-object and interrupted-migration fixtures before any other approval.

## 10. A3 migration and rollback invariants

### Additive migration requirements

- Add the A1 identity structures without replacing `users` or changing any
  existing primary/foreign key.
- Add a deterministic normalized-email value only after the preflight proves
  uniqueness under the exact same normalizer.
- Add unique issuer/subject identity constraints, explicit primary-email rules,
  session/security-version state, challenge/delivery state, MFA/recovery state
  and redacted security events as defined by A1.
- Create all new indexes/constraints through the migration, not ad hoc startup
  SQL, and validate source/target counts and one-to-one mappings.
- Persist no plaintext OAuth token, refresh token, verification token, reset
  token, TOTP seed or recovery code.
- Do not promote roles, infer verified email, infer organization membership or
  reinterpret null legacy ownership.

### Bootstrap-order prerequisite

Production currently runs `python create_tables.py` before the versioned
migration runner, and `create_schema()` calls unrestricted
`Base.metadata.create_all()`. If A3 model classes are registered before that
order is corrected, new identity tables could be created outside the ledger and
before collision preflight. A3 must therefore establish one controlled rule:

- migration-owned identity tables are excluded from legacy `create_all`, then
  created only by the A3 migration after legacy bootstrap; or
- an equivalently safe, reviewed bootstrap sequence handles both fresh and
  existing databases without pre-creating migration-owned objects.

The test bootstrap must follow the same rule. Silent adoption of unledgered
identity tables is prohibited.

### Rollback and recovery

- A failed A3 upgrade rolls back transactionally where PostgreSQL permits and
  leaves the ledger unapplied. Non-transactional index work, if approved, needs
  explicit resumable state and cleanup checks.
- Re-running after interruption must either finish the identical version or
  fail with a controlled schema-state report; it must not duplicate identities.
- Downgrade may remove new empty structures only before any new identity,
  session, challenge, factor, recovery or security-event data is used.
- Once new security data exists or application behavior depends on it,
  downgrade fails closed. It never deletes new data to restore the old schema.
- Existing user/refresh/reset rows and all 18 ownership edges must compare
  exactly before and after upgrade and after any permitted downgrade.

## 11. Existing test evidence and A3 test requirements

Existing tests verify basic registration/login, sequential duplicate rejection,
password hashing, refresh rotation/logout, recovery entropy/expiry/replay,
recovery rollback and several concurrent recovery/session interactions. They do
not cover concurrent registration, case/whitespace/Unicode collisions, deployed
constraint drift, orphan inventory, unexpected roles, legacy identity remnants
or an identity migration.

A3 therefore requires disposable-PostgreSQL regressions for:

- clean upgrade, idempotent re-upgrade and ledger ordering;
- exact, case, trim and approved-Unicode-normalizer collisions;
- invalid identifiers, incompatible hashes and unexpected privilege values;
- every orphan category and nullable legacy ownership distinction;
- legacy identity tables/columns blocking rather than being dropped;
- source/target count, ID, hash, role, active-state and FK preservation;
- fresh bootstrap versus historical upgrade equivalence;
- interrupted/partial schema-state recovery;
- downgrade when unused and fail-closed downgrade once data is in use; and
- concurrent registration/login coordination during the migration window.

## 12. Phase 03-A2 acceptance result

| Criterion | Result | Evidence |
| --- | --- | --- |
| A1 formally closed | PASS | A1 architecture and documentation verification remains recorded with 15 deliverables and the 266-test baseline. |
| Current identity schema inventoried | PASS | Core and identity-adjacent tables, columns, types and missing target entities are documented. |
| Keys, indexes and constraints inventoried | PASS | Metadata-defined PK/FK/index/unique/enum behavior is explicit. |
| Normalization/registration behavior assessed | PASS | Exact Python behavior, database mismatch and concurrency gap are documented. |
| Role/privilege paths assessed | PASS | Public, administrator, backend and frontend boundaries are traced. |
| Refresh and recovery schemas assessed | PASS | Current guarantees, missing session state and compatibility requirements are documented. |
| Ownership graph assessed | PASS | All 18 `users.id` foreign-key edges and nullability semantics are listed. |
| Duplicate/orphan/legacy risks assessed | PASS | Exact, normalized, invalid, privilege, digest, orphan and legacy classes are defined without remediation. |
| Read-only privacy-safe preflight prepared | PASS | Guarded SQL returns only schema metadata/counts and always rolls back. |
| A3 and rollback prerequisites defined | PASS | Additive migration, bootstrap ordering, recovery and fail-closed rollback are mandatory. |
| Actual historical collision clearance | NOT VERIFIED | Main/historical data access was prohibited; no zero-count claim is made. Production A3 remains blocked. |
| Runtime/schema/dependency/provider change | PASS | None performed. |

Phase 03-A2 is **PASS for repository schema inventory, risk assessment and
preflight design**. Confirmed owner disposable preflight evidence records five
core tables, 33 columns, 35 constraints, 15 indexes, zero email-collision and
token-integrity counts, zero orphans across all 18 ownership relationships,
four preserved nullable administrative audit actors, no known legacy remnants,
zero users and a successful `ROLLBACK`/exit 0. This PASS does not clear actual
historical data or authorize production identity work; historical account
clearance remains **NOT VERIFIED**.

The separately approved Phase 03-A3 implementation is documented in
[`IDENTITY_SCHEMA_MIGRATION.md`](IDENTITY_SCHEMA_MIGRATION.md). Its runtime and
production use remain separately gated.

## 13. Exact Windows CMD owner verification commands

Run from a Windows CMD prompt. The optional SQL rehearsal uses only an already
running `postgres:15.5-alpine` container published on port 55432 and the SQL
file's internal disposable identity guard. It does not create or reset schema.

```cmd
cd /d C:\Users\rsrag\PycharmProjects\smart-job-skill-gap-analyzer
git status --short
.venv\Scripts\python.exe -c "from app.models.user import User; from app.models.auth import RefreshToken,PasswordResetToken; from app.models.admin import AdminActivityLog,SystemSetting; tables=(User.__table__,RefreshToken.__table__,PasswordResetToken.__table__,AdminActivityLog.__table__,SystemSetting.__table__); print('identity_tables='+','.join(t.name for t in tables)); print('role_values='+','.join(User.__table__.c.role.type.enums)); print('email_unique='+str(next(i.unique for i in User.__table__.indexes if i.name=='ix_users_email')))"
set "A2_PG_CONTAINER="
for /f "delims=" %I in ('docker ps --filter "ancestor=postgres:15.5-alpine" --filter "publish=55432" --format "{{.Names}}"') do @if not defined A2_PG_CONTAINER set "A2_PG_CONTAINER=%I"
if not defined A2_PG_CONTAINER exit /b 1
type docs\PHASE_03_A2_IDENTITY_PREFLIGHT.sql | docker exec -i %A2_PG_CONTAINER% psql -X -U sjsg_test -d sjsg_test_db -v ON_ERROR_STOP=1
set "A2_PG_CONTAINER="
powershell -NoProfile -Command "$files=@('docs\IDENTITY_ARCHITECTURE_THREAT_MODEL.md','docs\IDENTITY_SCHEMA_INVENTORY.md','docs\PHASE_03_A2_IDENTITY_PREFLIGHT.sql','docs\PROJECT_STATE.md','docs\SESSION_HANDOFF.md'); foreach($file in $files){$null=Get-Content -LiteralPath $file -Encoding UTF8 -Raw}; $matches=Select-String -Path $files -Pattern '[ \t]+$'; if($matches){$matches; exit 1}; 'UTF8_AND_TRAILING_WHITESPACE_CHECK=PASS'"
git diff --check
```

The SQL rehearsal proves only that the queries execute against the disposable
schema and reports its synthetic/current disposable counts. It cannot prove
anything about historical or production accounts.

## Stop point

Phase 03-A2 ends here. Do not run these queries against the main database,
remediate any account, implement the A3 migration, register models, install
dependencies or access providers without separate owner approval.
