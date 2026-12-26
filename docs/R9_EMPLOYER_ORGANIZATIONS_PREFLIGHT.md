# R9 Employer Organizations Preflight

## Status and scope

Documentation-only preflight completed 2026-12-14 after owner-confirmed R8
closure. R9.1 and R9.2 are closed on owner-confirmed guarded runtime. R9.3 was
subsequently approved and implemented at the onboarding, manual verification
and lifecycle boundary; its guarded focused runtime is pending. R9.4 remains
unapproved. This preflight defines the minimum employer-tenant foundation
required by active Module 8 and the historical Phase 05 security constraints.

R9 covers legal employer organization identity, organization-scoped
membership and authorization, onboarding, provider-neutral manual verification,
lifecycle/audit evidence and a minimal employer portal shell. It does not
authorize employer job publishing, applicant access, hiring workflows,
interview scheduling, payments, government-provider calls, document collection
or production activation. Those remain R10 or separately approved work.

The eleven predecessor migrations remain immutable. R9.1 adds a new twelfth
migration with fail-closed preflight, transactional upgrade and guarded
downgrade.

## Existing foundation and confirmed gaps

### Reusable foundation

- Central `users.id`, verified email identities, live session/security-version
  checks, revocation, CSRF protection, TOTP MFA, recent TOTP step-up and
  redacted `security_events` already exist. Platform roles are only `user` and
  `admin`; public registration cannot grant privileged authority.
- PostgreSQL migration locking, disposable-database guards, immutable migration
  manifests, concurrency tests and isolated browser fixtures are reusable.
- `companies` and associated roles/intelligence are public catalog records.
  Their normalized name uniqueness and verification labels concern catalog
  quality, not legal employer identity or recruiter authority.
- Existing jobs, source provenance, applications, targets and candidate
  ownership must remain unchanged. R9 creates no employer-owned job or applicant
  access; those are R10 concerns.

### Confirmed gaps

- No legal organization, legal identifier, organization membership, invitation,
  tenant role, employer verification case or organization audit model exists.
- A global employer/recruiter user role would grant cross-tenant authority and
  is therefore prohibited. JWT claims and client-selected organization IDs are
  not authoritative membership evidence.
- Catalog `Company.verification_status`, company names, domains and Greenhouse
  tokens cannot prove legal identity, recruiter authorization or ownership.
- Existing administrator activity logs are not a sufficient immutable,
  organization-scoped lifecycle history.
- There is no onboarding state machine, last-owner protection, recruiter MFA
  gate, cross-tenant dependency or reviewed catalog-to-organization link.

## Design constraints proposed for review

### Legal tenant identity

- Introduce a distinct `organizations` aggregate with a non-enumerable stable
  public identifier, legal/display names, jurisdiction, entity type, lifecycle,
  verification summary, creator and timestamps. Organization identity never
  reuses a catalog company primary key.
- Organization lifecycle and verification are independent. Proposed lifecycle
  values are `DRAFT`, `ACTIVE`, `SUSPENDED` and `CLOSED`; proposed verification
  values are `UNVERIFIED`, `PENDING`, `VERIFIED`, `REJECTED`, `EXPIRED` and
  `REVOKED`. Only an active and verified organization may later qualify for R10
  recruitment capabilities.
- Store only legal identifiers necessary for duplicate prevention and review,
  scoped by jurisdiction and identifier type. Normalize deterministically and
  enforce exact uniqueness in PostgreSQL. Never infer or merge organizations
  from name, website, email domain, logo or fuzzy similarity. A legal-identifier
  collision blocks creation for reviewed resolution; it never silently links
  accounts or deletes evidence.
- Do not collect incorporation documents, Aadhaar data, government credentials
  or OTPs in R9. Manual verification records bounded, redacted review metadata;
  any future document flow requires separate storage, privacy and retention
  approval.

### Membership and role-based access

- Add organization memberships keyed by `(organization_id, user_id)`. Proposed
  tenant roles are `OWNER`, `ADMIN`, `RECRUITER` and `VIEWER`; proposed states
  are `ACTIVE`, `SUSPENDED` and `REMOVED`. Tenant roles never modify `users.role`
  and never grant platform administration.
- The creator receives the initial owner membership atomically with organization
  creation. A transaction must prevent removal/demotion of the last active owner.
  Ownership transfer, role changes, suspension and removal preserve history and
  require recent TOTP step-up.
- Invitations store a random token digest only, normalized intended email,
  bounded tenant role, issuer, expiry and terminal timestamps. Enforce one live
  invitation per organization/email and one membership per organization/user.
  Acceptance requires the authenticated account's verified primary email to
  match and is concurrency-safe and single-use.
- Every employer member, including an owner, must have a confirmed TOTP factor
  and an MFA-authenticated live session before employer portal authority is
  usable. Sensitive membership, verification and lifecycle actions additionally
  require the existing recent-TOTP step-up. Recovery-code assurance alone is
  insufficient for those actions.

Proposed R9 permission matrix:

| Tenant role | R9 authority |
| --- | --- |
| `OWNER` | Read/update the organization profile, invite members, manage all non-owner roles, transfer ownership, and request suspension/closure. |
| `ADMIN` | Read/update the profile and invite/manage `RECRUITER` or `VIEWER` members; cannot create, remove or replace an owner. |
| `RECRUITER` | Read the tenant profile and verification status only in R9; job and applicant permissions do not exist until R10. |
| `VIEWER` | Read the tenant profile and non-sensitive status only. |

Platform verification approval/revocation remains a separate platform-admin
permission. Users may belong to multiple organizations; there is no implicit
default tenant and switching UI context never changes server-side authority.

### Tenant authorization

- Resolve the organization from the addressed resource on the server, then
  query the current active membership from PostgreSQL. Ignore token tenant
  hints, request-body membership claims and client-selected role values.
- Centralize permission mapping and organization authorization dependencies.
  Every list/read/write query must include its organization predicate; loading a
  row globally and checking later is not an acceptable default.
- Platform administrators have no implicit organization membership. Explicit
  platform review endpoints are separate, MFA-step-up protected and audited.
  Administrative review does not create recruiter authority.
- Use consistent non-disclosing denial behavior for foreign-tenant resources.
  Prevent cross-tenant reads, mutations, counts, exports, invitations and audit
  access, including guessed identifiers and stale membership/session races.
- Membership or privileged-role changes increment/revoke the affected user's
  authorization state using the existing security-version/session mechanisms
  where required, so already-issued sessions cannot retain removed authority.

### Onboarding, verification and lifecycle

- Onboarding creates a `DRAFT`/`UNVERIFIED` organization plus its owner in one
  transaction after verified-email, TOTP and recent-step-up checks. Repeated or
  concurrent submissions with the same exact legal identifier yield one
  reviewed outcome, never duplicate tenants.
- R9 implements manual platform-administrator verification only. A small
  provider-independent interface may represent future EntityLocker, MCA,
  GSTIN, LLPIN, CIN or Udyam results, but every live adapter and credential is
  separately blocked pending authorization, terms, privacy and sandbox review.
- Confirm organization existence and recruiter authority separately. Verified
  legal identity does not validate every member; an invitation or membership
  does not verify the organization.
- Verification submission, approval, rejection, expiry and revocation append
  immutable events with actor, outcome, timestamps and redacted reason codes.
  Re-verification creates new evidence rather than rewriting old decisions.
- Suspension, closure and reactivation are explicit, audited transitions.
  Suspension immediately denies tenant capabilities without deleting identity,
  memberships or history. Closure is non-destructive and cannot erase evidence;
  reactivation never silently restores expired/revoked verification or removed
  members.

### Catalog-company separation

- Keep `companies` as candidate-facing catalog/provenance records. Do not use
  `Company.verification_status`, normalized company names or domains for tenant
  authorization.
- If product behavior later needs a relationship, add an explicit reviewed
  `organization_catalog_links` record with actor, status, reason and timestamps.
  The relationship may support brands or multiple catalog entries and must not
  merge either aggregate. R9 must not automatically create this link.
- Existing company APIs, jobs, applications, targets, Greenhouse compatibility
  and R8 provenance remain unchanged. Employer job ownership begins only in R10
  through an explicit organization foreign key and compatibility plan.

## Proposed twelfth migration

One additive migration is required before runtime work. It should create:

1. `organizations` with stable public identity, lifecycle/verification checks,
   creator ownership and essential tenant/lifecycle indexes;
2. `organization_legal_identifiers` with normalized jurisdiction/type/value,
   masked display, exact composite uniqueness and no automatic merge behavior;
3. `organization_memberships` with organization/user uniqueness, bounded roles
   and lifecycle timestamps, plus indexes for authorization lookup;
4. `organization_invitations` with digest-only tokens, normalized email,
   expiry/terminal checks and a partial unique live-invitation index;
5. `organization_verification_events` containing immutable state transitions,
   reviewer/source classification and redacted evidence metadata;
6. `organization_audit_events` containing immutable membership, lifecycle and
   authorization-relevant history; and
7. optional `organization_catalog_links` only if the first implementation
   review confirms an immediate consumer; otherwise defer it without weakening
   the separation rule.

Preflight must reject colliding migration-owned objects, unsupported legacy
organization artifacts, invalid user references and any ambiguous attempted
backfill. There is no name-based or domain-based backfill from `companies`.
Upgrade must be atomic and idempotent through the runner. Downgrade is allowed
only while every R9 table is empty and no organization audit/verification
evidence exists. `create_all` must remain unable to create migration-owned
tables before the ledgered migration.

Implementation must update the exact migration manifests in database guards,
provisioning and migration regression expectations from eleven to twelve. The
browser fixture must never be upgraded or reset silently; an owner-approved
explicit upgrade and read-only retained-fixture verification precede R9 E2E.

## Minimal ordered implementation batches

### R9.1 - Additive tenant schema and immutable evidence

Add the twelfth migration, ORM mappings and schema/runner ownership updates for
the approved tables and constraints. Do not add employer routes or UI.

Acceptance criteria:

- all eleven predecessor hashes are unchanged and upgrade order is exact;
- populated predecessor data, job IDs, applications, targets, catalog companies
  and identity/session rows are logically preserved;
- exact legal-identifier, membership and live-invitation duplicates are rejected
  under repeated and concurrent writes;
- failed upgrade rolls back completely, repeat upgrade is idempotent, ORM and
  database constraints align, and downgrade blocks once any evidence exists;
- no catalog-name/domain inference, privileged role grant or destructive
  backfill occurs.

### R9.2 - Membership, invitation and tenant authorization boundary

Implement organization creation with atomic owner membership, digest-only
invitations, acceptance, membership lifecycle and centralized permission
dependencies. Reuse verified email, sessions, CSRF, MFA and step-up services.

Acceptance criteria:

- creation requires verified email, confirmed TOTP and recent step-up and is
  idempotent for an exact retried request;
- invitations are single-use, expiring, email-bound and concurrency-safe, with
  no raw token persistence or logging;
- last-owner demotion/removal is impossible, role changes are atomic and stale
  sessions lose authority;
- every tenant route denies inactive members and cross-tenant resource access,
  including list/count/export and guessed-ID paths;
- platform admin status alone grants no tenant access and client/JWT tenant
  claims grant no authority.

### R9.3 - Onboarding, manual verification and lifecycle

Implement bounded onboarding state, manual platform review, verification event
history, suspension/closure/reactivation and provider-neutral interfaces with
offline fakes only. No government or commercial provider call is enabled.

Acceptance criteria:

- legal identity review and recruiter authority remain independent;
- unverified, rejected, expired, revoked, suspended and closed organizations
  cannot acquire future recruitment capability flags;
- approval/rejection/expiry/revocation and lifecycle transitions require the
  correct actor, recent TOTP where privileged, row locks and immutable events;
- provider failure, malformed fake responses or partial review never verifies,
  closes, merges or deletes an organization;
- reactivation preserves identifiers, memberships and all prior evidence and
  does not restore verification implicitly.

### R9.4 - Minimal employer portal and aggregate compatibility closure

Add only the organization selector/profile, membership administration,
invitation and verification-status surfaces required for R9. Preserve candidate
and administrator navigation/API behavior. Do not add job publishing,
applicants, hiring stages or payments.

Acceptance criteria:

- UI and API expose only the current user's authorized organizations and
  non-sensitive verification/audit fields;
- candidate-only users retain all existing workflows; catalog company pages and
  R8 job provenance remain unchanged;
- loading, empty, denied, suspended, expired and revoked states are accessible
  and do not leak tenant existence or legal identifiers;
- focused migration/security tests, frontend typecheck/lint/build, guarded full
  Python regression and the one-worker browser aggregate pass;
- the explicitly upgraded browser fixture verifies the complete migration
  ledger and retained R7/R8 fixtures before E2E; launcher lifecycle remains
  passing.

## Required security and regression coverage

- Migration: predecessor hashes, clean/populated upgrade, conflicting-object
  preflight, rollback, idempotency, ORM alignment, guarded downgrade and browser
  fixture ledger requirements.
- Identity/MFA: unverified email, absent factor, password-only session,
  recovery-code-only proof, stale step-up, revoked session and security-version
  change all deny privileged employer actions.
- Duplicate/concurrency: exact legal identifier, simultaneous organization
  creation, duplicate membership, repeated invitation, concurrent acceptance,
  owner transfer and last-owner removal.
- Tenant isolation: every role against own and foreign organizations; guessed
  IDs; list/count/export; invitation; membership; verification; audit; inactive
  member; suspended/closed tenant; and platform-admin-without-membership cases.
- Verification/lifecycle: submit, approve, reject, expire, revoke, suspend,
  close and reactivate with immutable event order, out-of-order/stale update
  denial and provider-failure preservation.
- Privacy/redaction: raw invitation tokens, full legal identifiers, review
  notes, credentials and provider errors absent from URLs, responses, logs,
  browser artifacts and security-event metadata.
- Compatibility: candidate ownership, applications, targets, catalog company
  APIs, R8 provenance/lifecycle, administrator routes and subscription-neutral
  ranking remain unchanged.

## Risks and release gates

- Highest security risk: an authorization query missing its organization
  predicate. Central dependencies help but do not replace resource-scoped query
  tests and database ownership relationships.
- Highest identity risk: treating a shared name/domain or catalog record as
  legal identity. Only exact reviewed legal identifiers can block duplicates;
  uncertain matches remain separate and require human resolution.
- Verification risks include forged evidence, stale approval, reviewer abuse,
  excessive collection and false government-backed claims. R9 supports manual
  offline review only and must label it accurately.
- Organization creation does not authorize job publishing or applicant access.
  R10 must add those permissions and tests explicitly after R9 closes.
- Production verification, government APIs, document storage, email delivery of
  invitations and external organization data remain **BLOCKED** until separately
  approved legal, privacy, provider, credential and release gates pass.

## Preflight decision

**PASS:** the preflight bounded R9 without a new dependency or service. R9.1,
R9.2 and R9.3 are closed on owner-confirmed guarded evidence. R9.4 is implemented
without a schema change and remains open pending the mandatory guarded Python,
explicit browser-fixture upgrade/verification, browser aggregate and launcher
acceptance recorded in `R9_AGGREGATE_ACCEPTANCE.md`.
