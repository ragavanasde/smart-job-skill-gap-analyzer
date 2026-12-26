# Database Design

PostgreSQL via SQLAlchemy. Development creates missing tables with
`create_schema()` / `create_tables.py`. Phase 02 resume-storage metadata and
Phase 03 identity foundations use the explicit `app.db.migrations.runner`
ledger and must be upgraded after bootstrap. Migration-owned identity tables
are excluded from legacy `create_all()`.

## Tables

| Table | Purpose |
| --- | --- |
| `users` | Accounts (stable ID, original email, password hash, role, active state and migrated security version) |
| `email_identities` | Unique normalized email identities; primary and verified state |
| `oauth_identities` | Provider-neutral stable issuer/subject identities |
| `authentication_sessions` | Future opaque session, refresh-family digest, assurance and revocation state |
| `verification_challenges` | Digest-only verification challenge lifecycle |
| `verification_delivery_intents` | Durable verification-mail intent and protected short-lived payload |
| `mfa_factors` | Future protected TOTP factor state with key version |
| `mfa_recovery_codes` | Digest-only, single-use recovery codes |
| `security_events` | Minimal redacted identity security events |
| `refresh_tokens` | Refresh token persistence |
| `password_reset_tokens` | Password reset flow |
| `companies` | Greenhouse company sync config |
| `jobs` | Scraped job postings |
| `employer_job_drafts` | Tenant-owned, non-public employer job draft identity and current version |
| `employer_job_draft_revisions` | Immutable versioned draft snapshots with creator attribution |
| `employer_job_draft_idempotency` | Immutable payload-bound create/update retry receipts |
| `employer_job_submissions` | Immutable candidate consent identity and terminal withdrawal state for one employer publication |
| `employer_job_submission_disclosures` | Revocable allowlisted current contact/material disclosure; resume deletion cascades only this row |
| `employer_job_submission_events` | Append-only minimal consent and withdrawal evidence |
| `employer_job_submission_idempotency` | Immutable candidate/tenant/operation-scoped command receipts |
| `job_applications` | User applications for scraped jobs |
| `resume_history` | Owned resume analysis plus legacy/managed storage lifecycle, digest, size and opaque provider version metadata |
| `schema_migrations` | Applied explicit migration versions |
| `user_targets` | Active career target (scraped or custom JD) |
| `learning_progress` | Topic/project/mission status per roadmap |
| `user_gamification` | XP, streaks, daily/weekly goals |
| `user_badges` | Unlocked badges |
| `achievements` | Achievement records |
| `gamification_events` | XP/event audit trail |
| `career_progress` | Cached Career GPS scores |
| `career_goals` | Key/value career goals |
| `unknown_skills` | Admin taxonomy review queue |

## Key relationships

```text
users 1──* resume_history
users 1──* user_targets          (one is_active at a time, enforced in service)
users 1──* learning_progress     (keyed by roadmap_id hash)
users 1──1 user_gamification
users 1──* job_applications ──* jobs
jobs *──1 companies (by company name / sync config)
```

## `user_targets` (universal target)

| Column | Notes |
| --- | --- |
| `source_type` | `scraped` \| `custom` |
| `job_id` | Nullable FK for scraped jobs |
| `company`, `role_title` | Display + GPS + roadmap inputs |
| `job_description` | Custom JD text (and snapshot for scraped) |
| `match_percentage`, `matched_skills`, `missing_skills` | Skill-gap snapshot |
| `roadmap_id` | Hash from RoadmapEngine |
| `is_active` | Current target flag |

## Design notes

- Learning progress is keyed by **roadmap_id**, not job_id, so custom targets work identically.
- Applications remain tied to scraped `jobs` only.
- Unknown skills never block roadmap generation; defaults are generated and may be queued for admin approval when discovered through extraction.
- Phase 03-B1 writes each new public-registration account and its primary
  unverified `email_identities` row atomically. Existing A3-backfilled identities
  remain unverified and unchanged. Later separately approved batches add runtime
  email verification, secure sessions, OAuth and
  MFA behavior.
- A3 retains every existing `users` field and foreign key. Its frozen email
  normalizer is `strip().lower()`, and existing accounts backfill as primary
  but unverified.
- See `IDENTITY_SCHEMA_MIGRATION.md` for preflight, lock, rollback, rehearsal
  and production gates.
- R10.3 submission, event and idempotency rows use restrictive candidate foreign
  keys so consent evidence cannot disappear through account deletion. R13 must
  define an explicit privacy/account-deletion disposition (including legal
  retention and de-identification review) before deleting a candidate with this
  evidence; no cascade or ad hoc bypass is authorized. Private tracker deletion
  remains independent, and resume deletion revokes only the current disclosure.
- R10.4 recruitment cases, immutable transition events, command ledgers and
  disclosure-access release evidence use restrictive tenant, membership,
  candidate and submission relationships. Access rows prove that the server
  authorized a bounded release; they do not prove recipient viewing. R13 must
  define legal retention/de-identification treatment before candidate, member
  or organization deletion and must never silently cascade away this evidence.
# Migration 22 — canonical role and skill catalog

Migration `20261225_01_role_skill_catalog` additively owns six catalog tables:
occupations, skills, aliases, occupation-skill relationships and import-run
evidence. Stable source/version/external identities, bounded values, lifecycle
checks, restrictive foreign keys and an immutable import digest prevent
destructive replacement. Downgrade is allowed only when every catalog table is
empty; populated metadata or import evidence blocks it. The migration is
`7ad9ea255249f5b6ab1bc6d2c9934a7db45c28d0e96989713be490ae2e509224` and all
21 predecessor files remain byte-for-byte unchanged.
