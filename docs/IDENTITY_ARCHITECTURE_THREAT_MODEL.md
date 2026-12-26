# Phase 03-A1 — Identity Architecture and Threat Model

## Status, scope and evidence boundary

This document completes the architecture-only Phase 03-A1 deliverable. It is
based on read-only inspection of the current backend authentication and
authorization paths, SQLAlchemy models, refresh and password-recovery flows,
SMTP integration, React token handling, deployment configuration and existing
security tests.

Phase 03-A1 changes no runtime source, database schema, dependency, API
contract, account or provider state. It does not establish Google, SMTP, MFA or
production readiness. Phase 03-A1 is now closed as PASS. The separately approved
Phase 03-A2 repository/schema assessment is recorded in
`IDENTITY_SCHEMA_INVENTORY.md`; it also changes no runtime or external state.

R4.1 is CLOSED/PASS by owner verification with a confirmed 378-test backend
baseline. R4.2 is CLOSED/PASS by owner confirmation with a 390-test backend
baseline. R4.3 and aggregate R4 are CLOSED/PASS offline by owner confirmation
with a 397-test backend baseline. The approved browser design keeps access
tokens in memory, uses credentialed refresh/CSRF cookies, coordinates refresh
within/across tabs and rejects stale post-logout completions. Production
activation remains rejected. R5.1 is CLOSED/PASS offline by owner confirmation.
R5.2 is CLOSED/PASS offline by owner confirmation at 3 focused, 57 targeted
and 426 full-backend tests. R5.3 adds the gated MFA login-challenge boundary.
On 2026-12-03 the owner approved the exact R5.4 lost-factor recovery,
administrator bootstrap and ten-minute step-up policy recorded below. The R5.4
schema/architecture preflight is complete. R5.4b is CLOSED/PASS offline by
owner confirmation: 8 focused, 64 targeted and 444 full-backend tests, all six
migrations, final checks and cleanup passed. R5.4c is CLOSED/PASS offline by
owner confirmation: 8 focused, 87 targeted and 452 full-backend tests plus
final checks and cleanup. R5.4d is CLOSED/PASS offline by owner confirmation:
9 focused, 96 targeted and 461 full-backend passes. R5.4e trusted-offline
administrator bootstrap is CLOSED/PASS offline by owner confirmation: 9 focused,
105 targeted and 470 full-backend tests passed. R5.4f aggregate security closure
is CLOSED/PASS for the approved offline scope with no confirmed defect. R5.5
frontend integration is implemented with frontend/static and 9/121/479
collection gates passing; disposable runtime and production activation remain
blocked.

Preserved evidence:

- Phase 01: PASS.
- Phase 02-A: PASS for offline implementation and runtime verification.
- Preserved Phase 02-A baseline: 266 passed, 2 warnings in 83.90s.
- Latest confirmed Phase 03-A3 baseline: 283 passed, 2 warnings in 111.55s.

## Repository findings

### Current identity behavior

- `users.id` is the integer primary key referenced throughout candidate-owned
  data. `users.email` is unique but PostgreSQL uniqueness is case-sensitive;
  the public registration and login APIs currently trim and lowercase input.
- Global roles are `user` and `admin`. Public registration always creates
  `user`; an authenticated administrator can currently change a user's global
  role.
- Passwords use bcrypt with 12 rounds. New passwords are bounded to 72 UTF-8
  bytes and must meet the existing composition rules.
- R4.2 access JWTs carry issuer, audience, user, session and security-version
  claims and last at most 15 minutes. Every authenticated request checks the
  live PostgreSQL session and current user version.
- Refresh credentials are opaque 256-bit-or-greater secrets sent only in an
  HttpOnly cookie. PostgreSQL stores current/immediate-predecessor digests;
  user-first/session-second locking performs atomic rotation and reuse handling.
- Password-reset tokens use at least 256 random bits, are stored only as
  SHA-256 digests, expire in at most 15 minutes and are single-use. Reset,
  refresh and login share a user-first lock order to prevent concurrent recovery
  from leaving a usable refresh session.
- Public password recovery returns a generic response and sends SMTP after the
  response with a fresh database session. SMTP failure rolls back issuance, but
  the FastAPI background task is not durable across process termination.
- Identity migrations provide email identities, authentication sessions,
  verification challenges, dormant OAuth/MFA compatibility tables and security
  events. OAuth, MFA and organization membership runtimes remain unimplemented.
- R4.3 removes the old persisted token object and known legacy credential keys
  from both browser storage mechanisms. Access tokens remain in module memory;
  opaque refresh credentials remain HttpOnly and never enter frontend data,
  URLs, logs, storage or cross-tab messages.
- The frontend and backend deploy as separate services and origins. Production
  CORS is configured from an explicit allowlist with credentials enabled. The
  backend's CSP header protects backend responses, not the separately hosted
  React application.

### Security properties to preserve

- Existing user IDs and all foreign-key ownership relationships.
- Public registration's least-privileged role.
- Bounded access-token lifetime, refresh digest storage and rotation.
- Password-reset entropy, digest-only storage, one-time use, generic responses,
  trusted reset URL and user-first transaction locking.
- Explicit backend role checks; frontend route guards remain usability controls,
  never authorization controls.
- Current redaction and no-secret-in-environment-example requirements.

## Architecture decisions and alternatives

| Area | Alternatives considered | Selected decision and trade-off |
| --- | --- | --- |
| Canonical account | Replace `users`; introduce a separate principal and remap all FKs; retain `users` | Retain each existing `users` row and `users.id` as the canonical principal. Add normalized identity structures around it. This minimizes migration and orphaning risk. |
| Employer authorization | Global `employer` role; organization-scoped membership | Employer permissions are organization-membership scoped. Global roles remain limited to platform authority/candidate compatibility. This prevents one recruiter role from granting access to every organization. |
| Browser tokens | Pre-R4.3 `localStorage`; all-cookie access/refresh; BFF; access in memory plus refresh cookie | Keep the access token only in memory and place an opaque rotating refresh secret in a host-only HttpOnly cookie. This removes persistent bearer tokens from JavaScript storage while retaining the current API shape internally. XSS can still act as the current user while the page is compromised, so frontend CSP and injection controls remain mandatory. |
| Access authorization | Fully stateless JWT; opaque token per request; short JWT plus database session/security-version check | Use a short signed access JWT containing principal ID, session ID and account security version. Every authenticated request already loads the user; it must also verify the active session and version. This adds a database lookup but provides immediate revocation. |
| Refresh concurrency | Rotate and treat every replay as compromise; long overlap window; stable refresh token; bounded concurrency classification | Rotate on every use under user/session locks. A second use of the immediate predecessor inside a very small concurrency window receives a retryable conflict without a new token or family revocation; reuse outside that window revokes the family. Frontend single-flight plus cross-tab coordination reduces benign races. |
| OAuth linking | Automatic email match; manual administrator merge; proof-based self-service link | Never link by email alone. New issuer/subject identities create a new account only when no conflicting account exists. Linking to an existing account requires a current authenticated session and recent reauthentication/step-up. Uncertain cases stop for user recovery or reviewed support. |
| MFA | SMS; email OTP; TOTP; WebAuthn/passkeys | TOTP is the initial zero-cost factor, with one-time hashed recovery codes. WebAuthn is a future stronger option. SMS and email are not accepted as the primary privileged factor. |
| Rate controls | Process memory; Redis; PostgreSQL | Use bounded PostgreSQL-backed counters/windows initially so multiple web processes agree without paid infrastructure. Keep writes bounded and partition/expire old data. |
| Verification email | Current in-process send; external broker; PostgreSQL durable intent | Phase 03-B uses a minimal PostgreSQL durable intent and lease/retry worker for verification mail. Phase 13 generalizes it. This avoids Redis/broker cost but adds careful database leasing. |
| OAuth transaction state | Browser-only state; raw verifier in database; server-side transaction plus protected browser material | Persist a one-time transaction/state digest and nonce digest in PostgreSQL. Keep the PKCE verifier in a short-lived authenticated/encrypted HttpOnly transaction cookie or equivalently protected envelope. Callback consumes the database transaction once. |
| Migration order | Wait for Phase 04; perform a broad modernization now; identity-only migration | Phase 03-A3 may add only the identity structures needed by Phase 03 through the current versioned ledger. Phase 04 later modernizes other legacy schema areas. |
| External identity platform | Hosted paid identity service; self-hosted new service; existing modular monolith | Keep identity in the existing FastAPI/PostgreSQL modular monolith. No paid identity platform or additional service is required. |

## Deliverable 1 — Current-state identity data-flow map

### Trust boundaries

```text
Untrusted browser / user input
        |
        | HTTPS: JSON, Authorization header, future cookies + CSRF header
        v
React static origin --------------------+
        |                                |
        | cross-origin HTTPS             | OAuth top-level redirects
        v                                v
FastAPI API origin <---------------- Google OIDC authorization endpoint
        |
        +---- TLS/SQL ----> PostgreSQL
        |
        +---- STARTTLS ---> SMTP provider
```

The React static service is not trusted to enforce authorization and must never
hold provider client secrets, JWT signing keys, SMTP secrets, MFA encryption
keys or database credentials. FastAPI is the policy-enforcement point.

### Retired pre-R4.2 frontend flow

1. The browser sends email/password to `/auth/login`.
2. The old frontend expects FastAPI to return access/refresh JWTs.
3. Both bearer tokens and the returned user object are stored in
   `localStorage`.
4. Axios sends the access token in `Authorization`. On a 401 it sends the
   refresh token from `localStorage`, stores the rotated pair and retries once.
5. R4.2 no longer accepts this legacy refresh request or returns a refresh
   credential in JSON.

This flow is retained only as historical threat context. R4.3 removes it and
does not provide a compatibility fallback.

### Implemented R4.2 backend password session flow

1. Login or completed MFA creates an `auth_session` and returns only a
   short-lived access token to JavaScript memory.
2. FastAPI sets a production `__Host-sjsg_refresh` cookie: `Secure`, `HttpOnly`,
   host-only, `Path=/`, and the approved `SameSite` value. The raw refresh secret
   is never returned in JSON and only its digest is persisted.
3. The access token contains `sub`, `sid`, `sv`, `iat`, `exp`, `jti`, issuer and
   audience. It does not contain authoritative organization membership.
4. Every authenticated request verifies signature, issuer, audience, expiry,
   session activity, user activity and matching security version.
5. The backend exposes an exact-origin CORS-protected CSRF bootstrap and accepts
   the refresh cookie plus bound header to return a new access token.
6. Logout revokes the session and clears cookies.

### Implemented R4.3 browser session flow

1. Login accepts the access token into module memory and routes using the
   returned user; it never writes authentication state to browser storage.
2. Startup removes the exact obsolete auth keys, calls `/auth/csrf`, then calls
   `/auth/refresh` with cookies and the bound header to restore the session.
3. Axios attaches only the current memory token. Concurrent `401` responses
   share one refresh promise and retry each request at most once.
4. Web Locks serialize refresh between supporting tabs. BroadcastChannel
   messages contain only availability/logout/expiration state and a random tab
   identifier—never a bearer, refresh value or CSRF value.
5. A predecessor `409` waits for a bounded server-directed interval and retries
   once with fresh CSRF/cookie state. A repeated conflict does not clear the
   session or loop indefinitely.
6. Login/logout increments a local session epoch. Every refresh checks that
   epoch before accepting its response, so completion after local or remote
   logout cannot restore the memory token or user state.
7. Refresh `401` covers expiry, revocation, disablement, privilege change and
   password-reset invalidation by clearing UI session state across tabs.

### Password recovery flow

The current reset-token protections remain. Phase 03-C adds account security
version increment and session revocation in the same user-locked transaction as
password replacement. Phase 13 may later move recovery email onto the generalized
outbox, but Phase 03-B's required durable path is limited to verification mail.

### Google flow

The browser begins at FastAPI. FastAPI creates a one-time OAuth transaction,
nonce and PKCE verifier, stores only required digests/state, and redirects to
Google. Google returns the authorization code to a fixed API callback. FastAPI
exchanges the code server-side, validates the ID token, consumes the transaction
once, applies the linking state machine, creates a local session, sets the
refresh cookie and redirects only to a fixed/allowlisted frontend route.
Provider access or refresh tokens are not retained for login-only scope.

### Data classification

| Data | Classification | Persistence rule |
| --- | --- | --- |
| Password | Secret | Never persist or log plaintext; bcrypt hash only. |
| Access token | Bearer secret | Browser memory only; short expiry; never log. |
| Refresh secret | Bearer secret | HttpOnly cookie; SHA-256 digest in PostgreSQL. |
| Verification/reset token | Bearer secret | Digest in challenge table; short-lived protected delivery material only where durable sending requires it. |
| OAuth code/ID token/PKCE verifier | Secret | Process/short transaction lifetime only; no logs; no long-term provider-token storage. |
| MFA TOTP seed | Secret | AEAD-encrypted with key version; never returned after confirmed enrollment. |
| Recovery code | Secret | Display once; individual slow/cryptographic hashes only. |
| Email/name/provider subject | Personal data | Purpose-limited identity storage; export/deletion rules apply. |
| IP/user agent | Security metadata/personal data | Minimize, truncate/hash where sufficient, short configurable retention. |
| Role/membership | Security-critical | Server-authoritative and audited; never accepted from client/provider claims. |

## Deliverable 2 — Actor and tenant model

| Actor | Global authority | Tenant authority | Prohibited behavior |
| --- | --- | --- | --- |
| Unauthenticated user | Registration, login, recovery, OAuth initiation | None | Selecting roles, tenant or membership. |
| Candidate | Own profile and candidate resources | None by default | Reading another candidate or gaining employer/admin rights from client claims. |
| Recruiter/member | Candidate rights if applicable | Only explicit memberships in named organizations | Cross-organization access or publication without organization verification. |
| Organization administrator | No platform administration | Membership and approved administration within one organization | Creating platform administrators or accessing other organizations. |
| Platform administrator | Explicit global administrative actions | No implicit recruiter membership | Bypassing MFA/step-up, unaudited impersonation or silent account linking. |
| External provider | Supplies verified protocol claims | None | Granting application role, membership or hiring authority. |
| Background worker | Narrow delivery/reconciliation capability | None | Interactive login, broad table access or disclosure of secrets. |

Selected boundary rules:

- `users.id` identifies a human/application principal. Existing IDs never
  change.
- Platform role and organization membership are separate. The current `admin`
  value remains a platform role during transition; `user` remains the compatible
  candidate/default role.
- Phase 05 owns organization and membership persistence. Phase 03 defines the
  authentication context so later organization authorization can be added
  without a second identity system.
- Organization ID in a URL, request body or access-token hint is never proof of
  membership. The backend resolves the resource's organization and checks an
  active membership and permission from PostgreSQL.
- OAuth claims can establish issuer/subject identity and an email claim's
  provider verification status, but never platform role or organization
  membership.
- Role, MFA, factor, primary email, password or membership changes revoke or
  re-evaluate affected sessions and create security events.

## Deliverable 3 — Identity model decision record

The following entities are conceptual architecture for A3, not final DDL:

| Entity | Responsibility and key invariants |
| --- | --- |
| `users` | Existing canonical principal; preserve every ID and FK. Add an account security version and identity lifecycle fields only through migration. Existing password hashes remain valid. |
| Email identity | One user may have controlled email identities; normalized email is unique only after A2 proves collisions absent. Primary and verified states are explicit. Existing emails backfill as primary but unverified unless evidence exists. |
| Authentication identity | Provider type plus stable issuer and subject; unique `(issuer, subject)`; belongs to exactly one user. Email is metadata, not identity key. |
| Authentication session | Opaque session ID, user ID, refresh-family/digest state, assurance level, expiry, revocation/reuse timestamps and minimal device/security metadata. |
| Verification challenge | Purpose, user/email identity, token digest, expiry, used/replaced/cancelled state and bounded attempts. One-time and purpose-bound. |
| Delivery intent | Verification-specific durable state: deduplication key, challenge reference, status, lease, attempt count, next attempt, sanitized failure class and short-lived protected payload. |
| MFA factor | User, type, encrypted secret/credential material, key version, confirmed/disabled timestamps and display label. No raw secret after enrollment confirmation. |
| MFA recovery code | User/factor relation, per-code hash, used timestamp. Display once and single-use. |
| Security event | Actor/principal, event type, outcome, target and minimal redacted metadata. Separate from generic admin activity. |
| Organization membership | Phase 05 entity linked to `users.id`; organization-scoped roles and lifecycle. Never encoded as a global user role. |

Email normalization must preserve the application's existing lowercasing behavior
but must not introduce provider-specific Gmail dot/plus rewriting. A2 must
assess trim/case/Unicode/domain normalization collisions before A3 creates a
unique normalized identity. Collision groups block migration; they are never
automatically merged or deleted.

OAuth-only accounts may eventually have no usable password credential, but A3
must preserve every existing non-null password hash. Any nullability change must
be staged behind tests proving password accounts remain usable.

## Deliverable 4 — Account-linking state machine

### New Google identity with no conflicts

1. Validate the complete OIDC transaction and ID token.
2. Confirm `(issuer, subject)` is not linked.
3. If no normalized local email exists, create the least-privileged candidate
   account and identity. A provider `email_verified` claim can mark that specific
   email evidence as provider-verified; it grants no role.
4. Create a session only after required MFA policy is satisfied.

### Returning Google identity

Resolve only by `(issuer, subject)`, then verify active account, factor policy
and session policy. A changed provider email does not move or merge the account.

### Google email matches an existing password account but subject is unlinked

Do not link or log in automatically. Return a generic instruction to sign in by
the existing method and link Google from authenticated security settings.
Account existence must not be disclosed beyond behavior already available to
the legitimate email owner.

### Authenticated user links Google

Require an active session, recent password/OAuth reauthentication, current MFA
if enrolled, a new state/nonce/PKCE transaction and confirmation that the
issuer/subject is not linked elsewhere. Link transactionally and create a
security event. The provider email need not become the primary email.

### Conflict or uncertainty

If issuer/subject is linked to a different account, normalized-email collisions
exist, provider claims are incomplete, or the user cannot prove the existing
account, stop. Do not merge. Recovery or reviewed support requires separate
evidence and audit.

### Unlinking

Require step-up authentication and prove at least one other usable login method
remains. Unlinking the last method is rejected. Revoke other sessions when the
change materially affects account recovery.

## Deliverable 5 — Session architecture

### Selected token/session form

- Access: established-library signed JWT, maximum 15 minutes, kept only in
  memory. Required claims include algorithm allowlist, issuer, audience, `sub`,
  session `sid`, security version `sv`, `iat`, `exp` and random `jti`.
- Refresh: at least 256 random bits in the HttpOnly cookie; only a digest is
  stored. It is an opaque secret, not an authority-bearing client JWT.
- Authority: PostgreSQL user/session/membership state. Token role hints are not
  authoritative.

### Immediate revocation

Every authenticated request verifies that the session is active and its `sv`
matches the user's current security version. Password reset, account
deactivation, privilege change, MFA reset, suspicious refresh reuse and
account-wide logout revoke sessions and/or increment the version in the same
locked transaction. Existing access tokens then fail on their next request.

### Refresh rotation and concurrency

1. Lock the user first, then the session/refresh row, preserving the current
   deadlock-safe order.
2. Validate digest, expiry, revocation and security version.
3. Mark the predecessor rotated and set a new digest atomically.
4. Set the successor cookie only after a successful commit.
5. A predecessor reused outside the narrow recorded concurrency window revokes
   the session family and records a security event.
6. An immediate concurrent predecessor request receives a retryable conflict and
   no cookie, not a second successor. It does not automatically revoke the
   family. The client retries after the first response updates the shared cookie.

Within one tab Axios keeps a single refresh promise. Across tabs, use Web Locks
where available plus BroadcastChannel messages containing only session-state
events, never tokens. A bounded server-side concurrency classification remains
required because browser coordination is advisory.

### Session operations

- Logout current session: revoke it and clear auth/CSRF cookies.
- Logout all: user-locked revocation plus security-version increment.
- Session list: return sanitized device label, creation/last-use and coarse
  location only if approved; no token digests, IP detail or user-agent dump.
- Role/factor/email security changes: step-up, audit and defined revocation.
- Inactive/deleted accounts: all sessions rejected.

## Deliverable 6 — Secure browser session decision

### Production cookies

- Refresh cookie: `__Host-sjsg_refresh`, `Secure`, `HttpOnly`, host-only,
  `Path=/`, bounded `Max-Age` aligned with the server session.
- CSRF binding cookie: host-only, `Secure`, no authentication authority. The
  frontend obtains the paired token from an exact-origin CORS-protected
  `/auth/csrf` response and sends it in `X-CSRF-Token`.
- Do not set a broad `Domain` attribute. Do not store access/refresh/OAuth/MFA
  secrets in `localStorage`, `sessionStorage`, IndexedDB, service-worker caches
  or URLs.

### Cross-origin topology and SameSite

The current static frontend and API are separate origins. The preferred
production topology is HTTPS origins that are same-site, allowing
`SameSite=Lax` while retaining origin separation. If current hosting leaves them
cross-site, a temporary `SameSite=None; Secure` profile may be evaluated only
with exact CORS, CSRF binding and live browser compatibility tests. Modern
third-party-cookie blocking can make that profile unreliable; production
identity remains blocked until either compatibility is proven for supported
browsers or an approved same-site/reverse-proxy topology is available.

Local development uses a separate non-production cookie name, is allowed only
on literal loopback HTTP origins and must never relax production validation.

### CSRF controls

- Require exact trusted `Origin` for all credentialed state-changing requests;
  use validated `Referer` only as a controlled fallback.
- Require the CSRF cookie/token/header binding on refresh, logout, session,
  email, password, OAuth-link and MFA mutations.
- Login and registration also enforce trusted origin and JSON content type to
  prevent login CSRF; OAuth callback instead relies on one-time state, nonce and
  PKCE.
- CORS lists exact HTTPS frontend origins, allows credentials, and explicitly
  allows only required methods/headers including `X-CSRF-Token`. Never reflect an
  arbitrary origin or use `*`.
- The backend must stop accepting access cookies as generic bearer authority
  once the selected design is active; normal APIs use the in-memory
  `Authorization` token.

### XSS controls

Removing persistent tokens reduces theft but does not prevent an active XSS
from issuing requests. Phase 03-F must apply a frontend-origin CSP with at least
`script-src 'self'` and no `unsafe-eval`, explicit API `connect-src`,
`object-src 'none'`, `base-uri 'self'`, `frame-ancestors 'none'` and reviewed
style handling compatible with MUI. Avoid raw HTML sinks, audit dependencies,
keep external links protected and ensure error/analytics paths do not contain
tokens. Backend CSP headers do not substitute for frontend hosting headers.

### Redirect controls

Post-login and OAuth redirects use fixed configured frontend origins and an
allowlisted relative route captured in the server-side transaction. Never
accept an arbitrary absolute return URL.

## Deliverable 7 — Verification and recovery architecture

### Email verification challenge

- Generate at least 256 random bits, purpose-bind to `verify_email`, and store
  only a digest in the challenge row.
- Short expiry, single use, replacement on resend and cancellation when the
  email/account changes.
- Public request/resend responses are generic and timing-normalized within
  practical bounds.
- Redemption locks the user/challenge, rechecks active status and email
  ownership, marks one challenge used, marks the email verified and creates a
  security event atomically.
- Existing accounts retain their IDs and password login. Their backfilled email
  is unverified unless trustworthy evidence already exists; migration must not
  invent verification. Feature rollout can prompt verification without silently
  deleting or merging accounts.

### Minimal durable verification-email delivery

The challenge and a verification-specific delivery intent commit in one
transaction before SMTP I/O. The intent state machine is:

```text
PENDING -> LEASED -> SENT
    |         |
    +------> RETRY_WAIT -> LEASED
                    |
                    +-> FAILED_REVIEW
PENDING/RETRY_WAIT -> CANCELLED when challenge is replaced or invalidated
```

The intent contains a unique deduplication key, challenge/email-identity
references, attempt count, next attempt, lease owner/expiry and sanitized error
class. It does not store the recipient repeatedly. Because a delivery worker
must possess the bearer link, any short-lived delivery payload is
AEAD-encrypted with a versioned application key and erased after terminal state;
the challenge itself remains digest-only. SMTP credentials remain environment
secrets.

Workers use PostgreSQL row locking/`SKIP LOCKED`, bounded exponential backoff
with jitter and a maximum attempt count. An ambiguous SMTP result may send the
same one-time link more than once; it must never create a second valid challenge.
Logs contain intent/challenge IDs and controlled reason codes, never email,
token, URL, SMTP credentials or provider text. A CLI or approved scheduler can
drain/recover intents; Phase 13 generalizes this mechanism after Phase 03.

### B3.1 delivery refinement

The owner approved a follow-on versioned migration, lease ownership/fencing,
an established AEAD dependency review and versioned environment-injected keys.
`IDENTITY_EMAIL_DELIVERY.md` is the controlling B3.1 design. It selects PyCA
`cryptography` AES-256-GCM as a candidate only, defines a versioned ciphertext
envelope and authenticated row/purpose context, and prohibits JWT-secret reuse
or custom cryptography. It also fixes the complete state names as `PENDING`,
`LEASED`, `RETRY_WAIT`, `SENT`, `FAILED_REVIEW` and `CANCELLED`.

Every claim records an opaque owner and increments a per-intent fencing
generation. A result is accepted only from the matching unexpired lease and
generation; stale workers update zero rows. Ciphertext exists only in
nonterminal states and is erased on terminal transition. Ambiguous provider
outcomes may retry the same challenge/link and are never represented as
exactly-once delivery. Dependency installation, schema/runtime work, public
issuance and providers remain disabled after B3.1.

### B4 verification integration closure

Registration success and normalized duplicate attempts now return the same
generic `202` without session tokens. Public request and authenticated resend
also return one generic `202`; account/identity resolution and atomic issuance
run only after response transmission when the test-only activation gate and
independent delivery keyring are valid. This removes the previously deferred
registration `409` enumeration signal. Remaining CPU/database timing is reduced
by doing the existence-dependent work after the response, not represented as a
perfect side-channel guarantee.

Historical accounts retain their stable IDs, password login, recovery and
existing feature access. No historical identity is automatically verified. A
reusable verified-email dependency fails closed when configuration is not
ready and rejects an unverified identity when enabled, but no current product
route uses it because the required feature-gate matrix is unresolved. Public
issuance and enforcement default off and production startup rejects activation.

The browser verification link is bearer material. React reads it in memory,
immediately removes the query from browser history and never persists it. This
does not alter the pre-existing authentication token/session storage model,
which remains reserved for the separate R4 session/browser closure.

### R4.1 session-integrity and abuse-control foundation

The fourth immutable migration adds nullable
`previous_refresh_token_hash`/`previous_rotated_at` fields as an all-or-none
pair. Current and predecessor values must be distinct lowercase SHA-256
digests. Current-current and predecessor-predecessor uniqueness are enforced by
unique indexes; a PostgreSQL trigger plus transaction advisory lock enforces
current-predecessor uniqueness across concurrent sessions. This supplies the
durable immediate-predecessor state required by the approved later refresh
classification flow without changing the existing refresh endpoint in R4.1.

The same migration adds `authentication_abuse_buckets`. It stores only a
domain-separated HMAC-SHA-256 identifier, scope/action, bounded counter/window,
optional block expiry, and timestamps. It never stores raw email, network,
session, token, credential, or recipient data. A dedicated independently
generated key of at least 32 bytes and sufficient diversity is required; no
example key is committed and JWT/delivery-key reuse is rejected.

Approved offline policies are account/network login 5/50 attempts per 15
minutes, account/network recovery 3/20 per 15 minutes, and session/network
refresh 10/60 per 5 minutes. First creation and capacity checks are serialized
transactionally. Active cardinality is capped at 50,000 globally and 10,000 per
scope/action namespace; exhaustion fails closed without inserting a new row.
Expired cleanup is ordered, `SKIP LOCKED`, and bounded to at most 1,000 rows per
call (250 by default). Counter and cleanup writes participate in the caller's
transaction and therefore roll back with the authentication operation.

R4.1 downgrade is allowed only while no abuse bucket or predecessor history
exists. Legacy `create_all` remains unable to create migration-owned identity
tables. R4.2 integrates the approved counters and predecessor classification
with login/recovery/refresh; production cookie topology and browser closure are
still separately gated.

### Password recovery

Preserve current generic responses, digest-only tokens, 15-minute cap,
single-use redemption and trusted URLs. Phase 03-C adds immediate access-session
revocation. Privileged recovery remains unavailable until MFA/recovery policy is
implemented. Durable general recovery delivery is a Phase 13 gate unless
separately approved into Phase 03 after architecture review.

## Deliverable 8 — OAuth/OIDC threat model

| Threat | Required control |
| --- | --- |
| Authorization-code interception | Authorization Code flow, PKCE S256, HTTPS callback, exact registered redirect URI and one-time code exchange. |
| CSRF/login substitution | At least 256-bit state tied to a one-time server transaction and protected browser cookie; constant-time comparison; consume once. |
| ID-token replay | Nonce bound to transaction, expiry/issued-at checks, transaction single use and local session creation only after validation. |
| Mix-up/issuer confusion | Provider-specific transaction, exact issuer allowlist and discovery/JWKS source; never accept issuer from client input. |
| Audience/authorized-party confusion | Validate audience/client ID and `azp` where required. |
| Algorithm/key confusion | Established library, algorithm allowlist, reject `none`, validate key ID against bounded cached JWKS and fail closed on unknown keys. |
| Malicious claims | Treat names/images as untrusted display data; use stable issuer/subject for identity; email claims do not grant link, role or membership. |
| Callback replay | Unique transaction record with consumed timestamp and database uniqueness; second callback fails generically. |
| Open redirect | Fixed API callback and allowlisted relative frontend destination only. |
| Linking takeover | Require authenticated recent proof and MFA where applicable; never link unauthenticated email matches. |
| Provider outage/JWKS failure | Bounded timeout/cache, generic failure, no fallback that skips validation; password login remains available. |
| Token leakage | Callback code only in API URL; strict referrer policy; no logs/query analytics; discard provider tokens after login validation. |

Requested scopes are `openid email profile` only if profile data is actually
used; otherwise minimize further. Provider consent and privacy disclosure are
shown before first link. Google client registration and live validation require
separate approval.

## Deliverable 9 — MFA and privileged-recovery architecture

### Initial factor

Use standards-based TOTP through an approved established library. Generate a
high-entropy seed, display it only during an authenticated enrollment ceremony,
store it AEAD-encrypted with key version and require a valid code before marking
the factor active. Avoid logging QR/otpauth URIs. Allow a small documented clock
window and prevent replay of the same accepted timestep for sensitive actions.

### Enrollment and replacement

- Require recent primary reauthentication before enrollment.
- If a factor already exists, require current MFA or a recovery code before
  replacement.
- After confirmation, generate independent high-entropy recovery codes, display
  once and store only per-code hashes.
- Factor replacement/removal increments security version, revokes other
  sessions and sends a security notification when durable delivery is ready.

R5.2 uses an inline dual-proof boundary until reusable R5.4 step-up exists:
initial enrollment requires the current password; replacement, recovery-code
replacement and removal require the password plus a current TOTP or one
row-locked recovery code. This is not a general step-up credential. Existing
administrators without a factor cannot bootstrap through these endpoints, and
an administrator's active factor cannot be removed. Successful confirmation or
factor/recovery mutation revokes every session and increments the account
security version in the same transaction. Failed proofs create only categorical
redacted events; seeds, codes, passwords and otpauth URIs are never audit data.

### Authentication and step-up

Password/OAuth verification creates a short-lived pre-authentication transaction,
not a full session, when MFA is required. MFA success creates the session with
an assurance level and `mfa_verified_at`. Administrators and, once Phase 05
exists, recruiters require MFA. Sensitive operations require recent step-up,
including role changes, organization administration, OAuth link/unlink, MFA
changes, session-wide logout and privileged exports.

R5.3 implements the password-login portion. Correct password verification for
an account with an active factor creates a 256-bit-random opaque challenge
credential whose database representation is a domain-separated SHA-256 digest.
Its HttpOnly cookie is paired with a separate challenge-bound CSRF cookie and
exact-Origin/JSON enforcement. The opaque credential also authenticates the
issuing security-version snapshot; the server re-locks and revalidates the
account, challenge and active factor before any session is created.

Each challenge expires after five minutes, is replaced by a newer password
login and permits at most five proofs. Account/network/challenge attempts use
the approved durable PostgreSQL buckets and commit before rejected factor
verification. TOTP acceptance updates the shared factor timestep; recovery
acceptance updates one row-locked digest. Challenge consumption, proof replay
state, `MFA` session creation and `mfa_verified_at` commit atomically. Unknown,
expired, stale, replayed and concurrent duplicate credentials receive no
session. Historical candidates without a factor retain password login, while
administrators without a factor fail closed pending R5.4 bootstrap.

### Recovery

The owner approved the following R5.4 policy on 2026-12-03:

- Lost-factor recovery authority is the account owner. The two required proofs
  are the current password and one unused recovery code belonging to the active
  factor. Both are verified under the account lock; the recovery-code row is
  locked and consumed atomically.
- Successful recovery is a restricted re-enrollment transition, not a login or
  administrative session. In one transaction it consumes the selected code,
  revokes every other recovery code, revokes sessions, invalidates outstanding
  MFA challenges, increments `users.security_version`, disables the replaced
  factor, erases its protected secret/key version, creates the pending successor
  factor and issues only a digest-backed restricted recovery challenge. The
  successor TOTP must be confirmed before ordinary login can resume.
- During recovery, password reset, email proof, an administrator, a platform
  operator or password alone cannot complete or cancel recovery, create a full
  session or restore the old factor. If the restricted challenge expires or is
  lost after the revocation transaction commits, recovery fails closed. If all
  recovery codes are lost, recovery fails closed. There is no administrative
  override and no quorum workflow.
- A recovery code never establishes or refreshes recent step-up assurance.
  Existing R5.3 recovery-code login compatibility must therefore be classified
  separately from TOTP assurance and cannot authorize a sensitive operation.

The availability trade-off is deliberate and material: a committed recovery
whose restricted capability is lost can permanently lock the account. Runtime
work must make the transition explicit, short-lived and secret-safe, but must
not add an email, password-only, operator or bootstrap escape hatch.

### Administrator bootstrap

The trusted offline operator CLI is the bootstrap trust root. It creates an
account-bound credential containing 256 random bits, stores only a
domain-separated SHA-256 digest, and delivers the raw value once through a
private offline channel directly to the account owner. It must never accept or
print the credential in command arguments, environment values, application
logs, audit metadata, shell history or ordinary email. Production CLI/database
use remains separately gated.

CLI authorization is local trusted-operator access on an offline maintenance
host plus an explicitly approved least-privilege database maintenance identity;
there is no HTTP wrapper or application-admin invocation path. The database
identity is limited to the account/bootstrap/session/challenge mutations needed
by issuance, replacement and revocation. The CLI writes the raw value once to
an attached private TTY and refuses redirected standard output. Delivery is
direct in-person transcription or a sealed/offline encrypted medium after the
operator verifies the intended owner; chat, SMS, ticketing systems, clipboard
automation and ordinary email are prohibited. The operator's custody record
contains the bootstrap row/operation ID, target account, time and delivery
acknowledgement, never the raw value or digest.

Bootstrap is available only for an active administrator who has never had a
confirmed MFA factor. The credential expires after ten minutes, is single-use,
and permits only creation and confirmation of that account's initial pending
TOTP factor. It never creates a session or authorizes an administrative API.
After confirmation the owner must perform a normal password-plus-TOTP login.
Any historical confirmed factor makes the account permanently ineligible for
bootstrap, even after password reset, factor disablement, demotion or later
promotion; such accounts use lost-factor recovery and fail closed if its codes
are unavailable.

Issuance, revocation and replacement lock the account first. Revocation and
replacement increment the security version, revoke sessions and MFA challenges,
and terminate the prior credential; a replacement is issued against the new
version. Any other security-version change makes an outstanding credential
invalid and requires explicit offline replacement. The CLI must require an
explicit numeric user ID plus exact normalized-email confirmation, reject
inactive/non-admin/previously-enrolled accounts, refuse multiple live
credentials, and show the raw credential only once. Operator identity and
delivery confirmation belong in a separate offline custody record; only a
redacted operation/row identifier belongs in `security_events`.

### Ten-minute step-up

Step-up uses a five-minute, digest-only `STEP_UP` challenge bound by composite
foreign key to the current user and authentication session. TOTP is the only
R5.4 proof that refreshes `authentication_sessions.mfa_verified_at`; recovery
codes and bootstrap credentials cannot do so. Verification re-locks the user,
session, challenge and active factor, checks the common security version,
updates the factor replay timestep, consumes the challenge and updates the same
session atomically.

Sensitive authorization accepts the session only when it is active, bound to
the current security version, has `MFA` assurance, records `TOTP` as the latest
proof type, and `mfa_verified_at` is no more than ten minutes old. Refresh-token
rotation preserves the original timestamp/proof type and can never extend
assurance. A sensitive operation that crosses the ten-minute boundary fails and
requires a new challenge.

Step-up is required for MFA enrollment/replacement/removal and recovery-code
replacement outside the dedicated lost-factor flow; logout-all and revocation
of other sessions; password, primary-email or OAuth link/unlink security
changes when those paths exist; administrator role, activation and deletion
changes; administrator-initiated password recovery; system-setting mutation;
privileged exports; and future organization membership/role, employer
verification and recruiter-authority changes. Current-session logout and
read-only account/security status do not require recent step-up. Ordinary
content/catalog moderation retains mandatory MFA but does not automatically
require a fresh challenge unless a later risk review adds it.

R5.4c implements this boundary without additional schema. The authenticated
issuer creates a five-minute digest-only `STEP_UP` challenge after binding the
access token, current refresh credential and CSRF value to the same live
session. Verification accepts TOTP only and locks affected users in ascending
ID order, then the current session, challenge and active factor. Challenge
consumption, shared factor-timestep advancement, proof classification and the
same session's freshness update commit atomically. Durable MFA
account/network/challenge buckets are recorded before proof verification.

The reusable sensitive dependency re-locks and revalidates account activity,
role, session expiry/revocation, security version, active confirmed factor,
`MFA` assurance, exact `TOTP` proof and the inclusive ten-minute bound. It is
attached to existing administrator role/activation/deletion, administrator
recovery initiation, settings, privileged exports and logout-all paths.
Existing-factor enrollment/replacement/removal and recovery-code replacement
perform the same check; initial candidate enrollment remains password-bound for
historical compatibility. Refresh rotation does not write either MFA assurance
field. The offline MFA gate remains default-off and production-rejected.

### R5.4 schema preflight and sixth immutable migration

The repository has exactly five ordered immutable migrations. The fifth owns
factor lifecycle, recovery codes, `mfa_verified_at` and digest-only MFA
challenges with `LOGIN`, `STEP_UP`, `BOOTSTRAP` and `RECOVERY` purposes. It is
not sufficient for the approved policy: bootstrap has no durable issuance or
replacement state; recovery codes cannot be revoked separately from use;
recovery challenges cannot identify the consumed proof; challenge security
version is only encoded in a runtime bearer; and sessions cannot distinguish
TOTP freshness from recovery-code assurance. Therefore a sixth additive
migration, proposed as `20261203_02_mfa_privileged_recovery`, is necessary.
Prior migrations must not be edited.

Exact proposed changes:

1. Add `authentication_sessions.mfa_proof_type VARCHAR(24) NULL`. Replace the
   existing MFA-assurance check with an all-or-none check requiring
   `mfa_verified_at` and `mfa_proof_type` for `MFA` sessions and neither for
   non-MFA sessions. Allow `TOTP`, `RECOVERY_CODE` and `LEGACY_UNKNOWN`;
   step-up accepts only `TOTP`. Backfill existing MFA sessions as
   `LEGACY_UNKNOWN`, never guess that they used TOTP.
2. Add `mfa_recovery_codes.revoked_at TIMESTAMPTZ NULL`, unique
   `(id, user_id)`, a check that `used_at` and `revoked_at` are mutually
   exclusive and not before `created_at`, and partial index
   `ix_mfa_recovery_codes_usable_factor (factor_id, id) WHERE used_at IS NULL
   AND revoked_at IS NULL`. A usable code has both terminal timestamps null.
3. Add `mfa_authentication_challenges.security_version INTEGER NOT NULL` with
   a nonnegative check. Migration preflight must reject any live challenge;
   only terminal historical rows may be backfilled from the owning user's
   current version. Add nullable `recovery_code_id BIGINT`, composite foreign
   key `(recovery_code_id, user_id)` to `mfa_recovery_codes(id, user_id)` with
   delete restricted, and a purpose-shape check requiring both `factor_id` and
   `recovery_code_id` for `RECOVERY` and forbidding `recovery_code_id` for every
   other purpose. Add partial unique indexes for one unterminated recovery
   challenge per user and one unterminated reservation per recovery code.
4. Create `administrator_mfa_bootstrap_credentials` with: `id BIGSERIAL`
   primary key; `user_id INTEGER NOT NULL` referencing `users(id)` on delete
   cascade; nullable `factor_id BIGINT`; unique
   `credential_hash VARCHAR(64) NOT NULL`;
   `issued_security_version INTEGER NOT NULL`;
   `attempt_count INTEGER NOT NULL DEFAULT 0`;
   `expires_at TIMESTAMPTZ NOT NULL`;
   `consumed_at TIMESTAMPTZ NULL`; `revoked_at TIMESTAMPTZ NULL`;
   `revocation_reason VARCHAR(32) NULL`; `replaced_by_id BIGINT NULL`; and
   `created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP`. Add unique
   `(id, user_id)`, composite factor ownership FK `(factor_id, user_id)` to
   `mfa_factors(id, user_id)` with delete restricted, and a self-FK for
   `replaced_by_id` with delete restricted.
5. Bootstrap checks require a lowercase 64-hex digest, nonnegative security
   version, attempts from zero through five, expiry after creation and no later
   than ten minutes, mutually exclusive consumed/revoked terminal states,
   terminal timestamps not before creation, consumption no later than expiry,
   a paired `revoked_at`/allowed reason (`OPERATOR_REVOKED`, `REPLACED`,
   `SECURITY_VERSION_CHANGED`, `ACCOUNT_INELIGIBLE`, `ATTEMPTS_EXHAUSTED`), and
   `replaced_by_id` only with reason `REPLACED`. Add unique partial indexes for
   one unterminated credential per user and one linked factor per credential,
   plus `(user_id, expires_at, id)` and `replaced_by_id` lookup indexes.

An unterminated expired bootstrap row remains authoritative history and blocks
silent reissuance; the CLI must explicitly replace or revoke it. Eligibility is
not inferred from role, password-reset state or absence of an active factor.
The authoritative bootstrap state is the bootstrap table; the authoritative
restricted-recovery state is the `RECOVERY` challenge plus its bound pending
factor and consumed/revoked recovery-code rows. `security_events` records
redacted outcomes only and is never queried to authorize either workflow.

Migration preflight must verify all five earlier versions, exact table/column/
constraint ownership, no conflicting sixth-version objects, no live MFA
challenge, valid existing MFA session/timestamp pairs and valid recovery-code
ownership. It takes the existing migration advisory lock and short table locks,
performs only staged additive/backfill/constraint DDL, and never deletes or
rewrites factors, codes, sessions or events. Downgrade is permitted only while
the new bootstrap table is empty, no recovery code is revoked, no challenge has
a recovery-code binding, no MFA challenge row exists and no session has a
non-legacy proof type; otherwise it fails closed.

R5.4 reuses SQLAlchemy, PostgreSQL locking/constraints, bcrypt, PyOTP and the
existing PyCA AES-GCM MFA envelope. It needs no new dependency, service, paid
provider, queue or cache.

### R5.4 locking, rollback and privilege-transition safeguards

Every flow locks `users` first; that lock serializes same-account security
transitions. It then locks the current session when applicable, the challenge
or bootstrap row, factors in ID order and recovery-code rows in ID order.
Multi-user privilege changes lock user rows in ascending ID order. Unique
partial indexes are the final concurrency boundary; application prechecks are
not relied upon.

Lost-factor recovery commits consumption, revocation, secret erasure, version
increment, pending-factor creation and restricted-challenge issuance in one
transaction. Any database/cryptographic failure rolls the whole transition
back. No raw secret is returned before commit. After commit, response loss is a
fail-closed lockout, not grounds for a bypass. Confirmation is a second atomic
transaction that validates the restricted challenge and new TOTP, activates
the successor factor, generates fresh recovery codes, consumes the challenge
and increments the security version again. Bootstrap confirmation similarly
activates the initial factor and consumes its credential but creates no session.

R5.4d implements the two recovery transactions without schema expansion.
`POST /auth/mfa/recovery` accepts only normalized account email, current
password and one unused active-factor recovery code. Under the user-first lock
it locks challenges, factors and codes in the approved order, consumes and
revokes codes, invalidates challenges, revokes sessions, increments the
security version, erases/disables the old factor and creates only an encrypted
pending successor plus digest-only restricted challenge. The HttpOnly
capability is CSRF-bound and no access/refresh credential is returned.
`POST /auth/mfa/recovery/confirm` revalidates the complete version, ownership
and lifecycle state, confirms TOTP once, issues fresh digest-only recovery
codes, consumes the capability and increments the security version again
without a session. Any recovery history with no active factor blocks password
fallback; expiry, response loss, replay or later version change therefore
remains permanently fail closed. Durable account/network/challenge throttles
and categorical redacted events apply.

R5.4e implements bootstrap without schema expansion or a public issuance API.
Only `python -m app.scripts.admin_mfa_bootstrap` can issue, revoke or replace a
credential, and only when the offline CLI gate is enabled outside production,
stdin and stdout are private TTYs, the operator supplies the numeric account ID
and exact normalized email, and the private-handover acknowledgement is present.
The service locks the user first and checks active-administrator status,
permanent confirmed-factor history, pending factors, existing bootstrap rows,
sessions and challenges. It generates 32 random bytes, stores only a
domain-separated digest bound to user and security version, commits before the
CLI displays the value once, and records only categorical row/target metadata.
The operator must transfer the value directly to the verified account owner and
must never place it in arguments, environment variables, redirects, pipes,
logs, tickets, chat, email, screenshots, clipboard automation or durable files.

`POST /auth/mfa/bootstrap` only redeems that enrollment capability and returns
pending TOTP enrollment material plus CSRF state; it never creates a session or
general credential. `POST /auth/mfa/bootstrap/confirm` requires the restricted
HttpOnly capability, exact origin and CSRF, re-locks and revalidates the complete
lifecycle/version/ownership state, consumes TOTP once, activates the first
factor, creates digest-only recovery codes, consumes the bootstrap credential,
revokes any session/challenge race and increments security version atomically.
Normal password-plus-TOTP authentication is still required before privileged
access. Expiry, replay, stale versions, clock regression, confirmed-factor
history and partial failures fail closed. Explicit replacement/revocation is
required for terminated or unusable custody events; production activation and
operator-host trust remain separate high-risk approval boundaries.

Role promotion to administrator is rejected unless the target already has an
active confirmed factor; it never creates bootstrap eligibility. Role or active
status changes, password reset, factor change and bootstrap CLI revocation or
replacement increment the security version and invalidate affected sessions,
challenges and outstanding bootstrap credentials. A confirmed factor is never
deleted merely to regain bootstrap eligibility, and administrator factor
removal remains prohibited.

R5.4f re-audits the combined R5.1-R5.4e boundary. Protected TOTP material and
row-locked replay state, digest-only recovery codes, proof-classified MFA
sessions, TOTP-only step-up, owner-dual-proof lost-factor recovery, permanent
factor history and offline bootstrap authority remain coherent across flows.
User-first locking, ownership/lifecycle constraints and security-version checks
reject stale, replayed or concurrent transitions; failure injection preserves
transaction rollback. Exact-Origin/CSRF enforcement, durable throttling,
credential expiry/revocation and categorical security events remain covered.
No confirmed source defect required remediation. MFA/bootstrap configuration
defaults off and production configuration rejects activation.

WebAuthn/passkeys are the preferred future phishing-resistant factor but are not
required for the first Phase 03 implementation. SMS is rejected due to cost,
SIM-swap risk and extra personal data.

## Deliverable 10 — Privacy and consent assessment

| Data/purpose | Minimum collection | Consent/control | Retention direction |
| --- | --- | --- | --- |
| Core account | Name, primary email, credential state | Required to create account; clear terms | Account lifetime plus reviewed security/legal exceptions. |
| Google identity | Issuer, subject, minimum email/profile claims | Explicit link/login disclosure; unlink control | Until unlinked/account deleted, subject to fraud/audit retention. |
| Sessions | Session ID, timestamps, assurance and minimal device/security metadata | Session list/revoke control | Active lifetime plus short security-event period. |
| MFA | Encrypted factor material and hashed recovery codes | Explicit enrollment/removal | Delete protected material when disabled; retain redacted event. |
| Verification delivery | Email identity reference, challenge/intent status | Resend control | Remove encrypted payload promptly after terminal state; purge expired challenges on schedule. |
| Abuse controls | Normalized identifier/IP-derived key and counters | Legitimate security purpose; disclosure | Short bounded windows; avoid raw long-term IP retention. |
| Security events | Event type, actor, outcome, minimal context | Account visibility where safe | Configurable security retention; no secret/provider payload. |

OAuth provider disclosure must explain what is received, why, how to unlink and
that Google does not grant recruiter/admin authority. Identity data is excluded
from AI inputs. Email or identity changes use verified proof and do not silently
rewrite historical ownership. Export and deletion must preserve necessary
security/audit evidence without exposing token material. Phase 14 will
consolidate retention policy, but Phase 03 must implement purpose limitation and
tenant isolation immediately.

## Deliverable 11 — Abuse and availability model

| Risk | Architecture response |
| --- | --- |
| Credential stuffing | Generic failures, PostgreSQL-backed per-account and privacy-preserving network buckets, bounded delay, security events and optional user notice. Do not create permanent attacker-triggered lockout. |
| Registration flooding | Rate controls, normalized uniqueness, transactional insert and bounded verification intents. |
| Enumeration | Generic recovery/verification/linking responses; comparable status/body; avoid disclosing OAuth-email matches. Registration may retain an actionable duplicate response only after explicit product review of enumeration trade-off. |
| Reset/verification email flooding | Cooldown, outstanding-challenge replacement, per-account/network budgets, deduplicated intent and terminal attempt bound. |
| Refresh theft/replay | Digest storage, rotation, immediate predecessor classification, family revocation outside concurrency window and security event. |
| Deliberate account lockout | Progressive bounded throttling rather than indefinite lock; privileged recovery controls; do not let unauthenticated requests disable accounts. |
| Database pressure | Bounded bucket cardinality/TTL, indexed cleanup and fail-safe throttling that does not write unbounded attacker-controlled values. |
| SMTP outage | Durable intent, bounded retry, dead-letter review; unrelated login remains available. Verification-required features remain restricted rather than falsely verified. |
| Google outage | Password login and existing sessions continue; OAuth fails generically and does not bypass validation. |
| JWKS/key rotation | Bounded cache with refresh on unknown key; validate TLS/issuer; fail closed if no valid key. |
| Clock skew | UTC database/application time, small documented OIDC/TOTP tolerance and expiry tests. |
| Logging/telemetry leak | Structured controlled fields and reason codes; no credentials, tokens, full URLs, email or provider response bodies. |

PostgreSQL abuse counters are the zero-cost initial choice. If measured load
shows unacceptable contention, a future infrastructure proposal must be
separately approved rather than silently adding Redis or a paid service.

## Deliverable 12 — Migration invariants for Phase 03-A2/A3

1. Preserve every existing `users.id`; never copy users into replacement IDs.
2. Preserve all current foreign-key ownership and all password hashes byte for
   byte unless the user later changes the password.
3. Existing accounts remain active/inactive as recorded and retain current
   global roles. Migration never elevates a role.
4. Backfill one primary email identity per collision-free user; default existing
   email verification to unverified absent evidence.
5. Normalize using one documented deterministic function consistent with current
   lowercasing. Do not use provider-specific alias rewriting.
6. A2 reports exact-email duplicates, normalized-email collisions, invalid/
   blank/oversized emails, duplicate refresh digests, orphan refresh/reset rows,
   unexpected roles, nullable password anomalies and any legacy identity tables
   or columns.
7. Any ambiguous normalized-email or identity collision blocks A3. No automatic
   merge, reassignment, deletion or canonical winner.
8. A3 is additive first: create identity/session/challenge structures, backfill,
   validate counts and constraints, then enable new paths in later batches.
9. Do not drop `users.email`, `users.password_hash`, current role fields or old
   refresh/reset structures in A3. Compatibility removal requires later verified
   migration and owner approval.
10. The migration uses the versioned ledger, transactional operations where
    PostgreSQL permits, bounded lock time, preflight and idempotent rerun.
11. Downgrade is allowed only while new identity structures are unused; once
    identities/sessions/factors exist, rollback must fail closed rather than lose
    security data.
12. Verify source/target row counts and per-user mapping. Store no plaintext
    secret in migration logs or reports.
13. Concurrent registration/login is disabled or safely coordinated during the
    narrow production migration window; staging rehearsal determines the exact
    procedure.
14. A2/A3 use only verified disposable PostgreSQL for tests. Main-database
    inventory or migration requires a separate read-only/production approval.

## Deliverable 13 — Dependency decision record

No dependency is approved or installed by A1.

| Capability | Current option | Candidate direction | Decision status |
| --- | --- | --- | --- |
| Password hashing | Existing `bcrypt` | Retain for compatibility; rehash policy may be reviewed separately | Selected existing primitive. |
| JWT/OIDC/JWKS/PKCE | Local HS256 helpers; `httpx` available | Prefer one established OAuth/OIDC library such as Authlib rather than hand-building provider validation; assess whether its JWT support covers all needs before adding another JWT package | Candidate only; exact version/license/security review required. |
| Signed short-lived envelopes | Existing `itsdangerous` | Reuse only for non-OIDC application envelopes if its reviewed API fits; never substitute it for OIDC validation | Candidate existing dependency. |
| TOTP | `PyOTP==2.12.2` installed | Exact pin: MIT, Python 3.10+, 17.2 kB universal wheel, no runtime dependency and Trusted Publishing provenance | Owner download/hash/install and `pip check` PASS; installed metadata independently confirmed. |
| Secret encryption | `cryptography==50.0.2` installed for email payloads | Reuse reviewed AES-256-GCM patterns with a separate MFA envelope, AAD and independently managed versioned keyring | Primitive available; MFA key custody/rotation approval required. |
| CSRF | None | Small application-specific signed token using reviewed existing primitives; avoid a broad framework solely for CSRF | Architecture selected; implementation review pending. |
| Rate limiting | None | PostgreSQL model and service using SQLAlchemy; no Redis client | No new dependency planned. |
| Frontend identity | Axios/React context | Reuse Axios and browser Web APIs; no provider SDK unless a later requirement proves necessary | No new dependency planned. |

Before A3/D/E installation or pin changes, record:

- Python 3.12, FastAPI, Starlette, Pydantic and existing cryptographic-stack
  compatibility.
- Exact direct/transitive packages and size/bandwidth impact.
- Current vulnerability-database results and maintainer/release posture.
- Exact SPDX/license texts, NOTICE/attribution requirements and commercial-use
  compatibility. GPL, AGPL, SSPL, custom, commercial or unknown terms require
  owner review.
- Why existing dependencies cannot safely satisfy the capability.
- Offline install/reproducibility and `pip check` results after approval.

Do not select `python-jose`, PyJWT or another overlapping package merely because
it is popular; choose the smallest established set after capability and security
comparison. A hosted identity platform is rejected for this phase due to cost,
lock-in and an unnecessary new trust boundary.

## Deliverable 14 — Threat-to-test traceability matrix

All tests are planned for later Phase 03 batches and must use disposable
PostgreSQL plus offline SMTP/Google mocks unless a separate gate is approved.

| Threat/invariant | Planned batch | Mandatory regression evidence |
| --- | --- | --- |
| Existing IDs/ownership change | A2/A3 | Before/after ID and FK mapping; counts; hashes unchanged. |
| Exact/normalized duplicate registration | A2/A3/B | Concurrent inserts yield one account; collisions block migration. |
| Public privileged-role creation | B/D/E | Registration/OAuth claims cannot create admin/recruiter authority. |
| Email enumeration | B | Eligible/missing/ineligible responses have generic status/body and bounded timing. |
| Verification expiry/replay/replacement | B | Expired, used and replaced tokens fail; newest valid token succeeds once. |
| Cross-account verification | B | Token cannot verify a different account/email. |
| Verification delivery crash/retry | B | Intent precedes SMTP; lease recovery; bounded retry; same challenge; redacted logs. |
| CSRF on login/refresh/logout/security mutations | C/F | Hostile/missing Origin and CSRF binding rejected; trusted origin accepted. |
| CORS misconfiguration | C/F | Wildcard/reflected origins and unapproved credentialed origins rejected. |
| XSS token persistence | F | No auth bearer token in local/session storage, IndexedDB, URL or service-worker cache. |
| Cookie restrictions | C/F | Secure/HttpOnly/host-only/Path/SameSite environment matrix and clearing behavior. |
| Immediate access revocation | C | Password/MFA/role/deactivation/logout-all invalidates existing access token next request. |
| Refresh replay/theft | C | Reuse outside concurrency window revokes family and creates redacted event. |
| Concurrent refresh | C/F | One rotation; immediate predecessor receives safe retry conflict; no false family compromise. |
| Concurrent password reset/login/refresh | C | User-first locking leaves no session that bypasses completed reset. |
| Account-wide/current-session logout | C/F | Correct sessions revoked; cross-tab UI clears without broadcasting secrets. |
| OAuth state mismatch | D | Callback fails before exchange/session creation. |
| OAuth nonce mismatch | D | ID token rejected; transaction consumed or safely invalidated. |
| Invalid provider token | D | Signature, issuer, audience, `azp`, expiry and algorithm failures rejected. |
| OAuth callback replay | D | Second use fails; no duplicate account/identity/session. |
| PKCE/code interception | D | Wrong/missing verifier fails; exact callback only. |
| Account-linking takeover | D | Matching email alone never links; authenticated step-up link succeeds once. |
| Duplicate issuer/subject | A3/D | Database uniqueness and concurrent callback produce one identity. |
| Unsafe return URL | D/F | External/scheme-relative return destinations rejected. |
| MFA enrollment without proof | E | Recent reauthentication and confirmation code required. |
| MFA challenge bypass/replay | E | No full session before factor; timestep/challenge replay rejected. |
| Recovery-code replay | E | One row-locked use only; second use fails and event recorded. |
| Factor replacement takeover | E | Current factor/recovery plus step-up; sessions revoked after change. |
| Privileged MFA omission | E/F | Admin/recruiter-sensitive routes reject insufficient assurance. |
| Lost-factor recovery bypass | R5.4d | Current password plus one usable row-locked code required; email/password/admin/bootstrap-only attempts fail; no general session is issued. |
| Recovery partial commit/response loss | R5.4d | Revocation/version/secret-erasure/pending-factor transition is all-or-none; committed response loss and expired restricted state remain fail closed. |
| Bootstrap eligibility restoration | R5.4b/e | Password reset, role cycling, factor disablement/removal and stale security versions cannot create or restore eligibility; any confirmed-factor history denies issuance. |
| Bootstrap credential theft/replay | R5.4e | Account binding, 256-bit digest-only credential, ten-minute expiry, attempt bound, single consumption, explicit replacement chain and no session/admin authority. |
| Step-up freshness extension | R5.4c | Only TOTP on the same live session updates freshness; recovery/legacy proof fails and repeated refresh rotations preserve the original timestamp. |
| R5.4 concurrency | R5.4b-f | Concurrent recovery, confirmation, bootstrap issue/replace/use, role change, password reset and refresh produce one valid transition under user-first locks and database uniqueness. |
| Cross-organization authorization | F/Phase 05 | Token tenant hints ignored; membership/resource organization enforced when Phase 05 exists. |
| Abuse-limit bypass/multi-process race | C | PostgreSQL atomic counters agree across sessions and expire safely. |
| Database/SMTP/Google outage | B/C/D | Fail closed for identity action; unrelated authenticated/core paths remain available. |
| Sensitive response/log exposure | All | No password, tokens, MFA seed, recovery code, email, provider body or secret URL. |
| Migration failure/rollback | A3 | Transaction rollback/idempotent rerun; used identity data blocks unsafe downgrade. |

Existing auth, recovery, authorization and 266-test regression coverage must
remain green alongside new tests.

## Deliverable 15 — Operational and approval matrix

| Gate | Scope | Required evidence | Status after A1 |
| --- | --- | --- | --- |
| A1 architecture | Documentation only | All 15 deliverables, repository traceability, doc verification | PASS; owner closed. |
| A2 inventory and duplicate assessment | Repository metadata plus guarded read-only disposable SQL | Identity/schema inventory, duplicate classifications, ownership graph and A3 prerequisites | PASS for repository assessment/preflight design; historical data clearance NOT VERIFIED. |
| A3 identity migration | Disposable PostgreSQL only | Preflight, upgrade/downgrade, data preservation, concurrency and rollback | PASS for offline implementation/runtime; historical production clearance remains blocked. |
| B1 registration integrity | Disposable PostgreSQL only | Atomic account/identity creation, normalized/concurrent duplicates, rollback, privilege and redaction | PASS; all prescribed gates owner-confirmed, expected 288-test baseline owner-reported. |
| B2 verification challenges | Disposable PostgreSQL only | Digest, expiry, replacement, replay and ownership tests | PASS; owner supplied runtime and migration closure evidence. |
| B3.1 delivery architecture | Documentation only | Schema/state/migration/fencing/AEAD/key/recovery review | PASS for design review; no install, schema, runtime, database or provider action. |
| B3.2 verification delivery migration | Disposable PostgreSQL only | Migration, lifecycle constraints, lease ownership/generation, rollback and downgrade | CLOSED/PASS by owner confirmation; Codex evidence separately recorded as 42 targeted and 309 full-backend tests. |
| B3.3 verification encrypted intents | Disposable PostgreSQL and synthetic keys only | AEAD, key lifecycle, atomicity, cancellation, rollback and redaction | PASS; 62 targeted and 333 full-backend tests passed. No provider/worker. |
| B3.4 verification delivery worker | Disposable PostgreSQL and fake provider only | Retries, recovery, ambiguity, fencing and redaction | CLOSED/PASS by owner confirmation; Codex evidence separately preserved as 76 targeted and 347 full-backend tests. |
| B4 verification enforcement | Backend/frontend integration | Generic request/resend/status/registration, fail-closed rollout gates and historical-account compatibility | CLOSED/PASS offline by owner confirmation; Codex evidence 135 targeted and 361 full-backend tests. Production activation and product feature gates remain blocked. |
| SMTP sandbox/production | Owner-controlled provider | Sender/domain/configuration, delivery, privacy, throttling and incident evidence | BLOCKED pending feature-specific approval. |
| R4.1 session/abuse foundation | Disposable PostgreSQL only | Fourth migration, cross-column digest collision protection, atomic counters, concurrent capacity, bounded cleanup, rollback and guarded downgrade | CLOSED/PASS by owner verification; backend baseline 378 passed. |
| C / R4.2 backend session offline | Disposable PostgreSQL and test client | Endpoint integration, revocation, refresh classification, CSRF/CORS/cookie matrix | CLOSED/PASS by owner confirmation; backend baseline 390 passed. |
| F / R4.3 frontend session integration | React build plus disposable PostgreSQL backend | Memory-only bearer, cookie/CSRF restore, single-flight/cross-tab refresh, bounded `409`, logout races and storage restrictions | CLOSED/PASS offline by owner confirmation; aggregate R4 backend baseline 397 passed. Production/staging remain blocked. |
| Cross-origin staging | Synthetic accounts on approved non-production origins | Supported-browser cookie, CSP, redirect and logout evidence | BLOCKED pending approved staging topology. |
| D Google offline | Mock discovery/JWKS/token endpoint | State/nonce/PKCE/token/link/replay tests | NOT STARTED. |
| Google sandbox | Owner OAuth project and synthetic accounts | Consent, redirect, key rotation, outage and privacy evidence | BLOCKED pending feature-specific approval. |
| Google production | Approved client/configuration | Production-domain and operational verification | BLOCKED; sandbox PASS is prerequisite. |
| R5 / E MFA preflight | Documentation and static repository/dependency inspection | Schema gaps, separate keyring, dependency, abuse policy, privileged bootstrap/recovery and sub-batch acceptance | CLOSED/PASS; owner approvals recorded. |
| R5.1 MFA foundation | Synthetic TOTP clock plus disposable PostgreSQL | Fifth migration, lifecycle/replay constraints, AEAD/key separation, TOTP/recovery primitives and redaction | CLOSED/PASS offline; owner confirmed 62 targeted, 409 full backend and all five migration/repeated-upgrade gates. |
| R5.2 MFA enrollment/recovery | Synthetic TOTP clock, recovery codes and disposable PostgreSQL | Proof-bound enrollment, atomic confirmation/replay, recovery replacement/removal, session invalidation, concurrency, rollback and redaction | CLOSED/PASS offline by owner confirmation: 3 focused, 57 targeted, 426 full backend, final checks and cleanup. |
| R5.3 MFA login challenges | Synthetic TOTP clock, recovery codes and disposable PostgreSQL | No premature session, opaque digest-only challenge, CSRF, expiry/attempt bounds, atomic proof/challenge consumption, stale/concurrent rejection and redaction | CLOSED/PASS offline by owner confirmation: 10 focused, 67 targeted and 436 full-backend tests plus final checks and cleanup. |
| R5.4 MFA step-up and privileged recovery preflight | Documentation/static schema and runtime inspection | Owner-approved password plus unused-code recovery, offline-CLI bootstrap, ten-minute TOTP step-up, exact sixth-migration proposal and bypass prevention | CLOSED/PASS for policy/architecture preflight; later sub-batches retain their separate evidence and gates below. |
| R5.4b MFA migration/ORM | Disposable PostgreSQL | Sixth migration, proof classification, legacy/terminal backfill, ownership/lifecycle constraints, repeat upgrade, rollback and guarded downgrade | CLOSED/PASS offline by owner confirmation: 8 focused, 64 targeted, 444 full backend, six migrations, final checks and cleanup. |
| R5.4c MFA step-up | Disposable PostgreSQL | TOTP-only same-session freshness, proof rejection, replay, throttle, refresh preservation, sensitive enforcement, concurrency and rollback | CLOSED/PASS offline by owner confirmation: 8 focused, 87 targeted and 452 full-backend tests plus final checks and cleanup. |
| R5.4d MFA lost-factor recovery | Disposable PostgreSQL | Owner dual proof, restricted re-enrollment, atomic revocation/version transition, expiry/replay/stale-state denial, concurrency, rollback and redaction | CLOSED/PASS offline by owner confirmation: 9 focused, 96 targeted and 461 full-backend tests passed. |
| R5.4e MFA administrator bootstrap | Disposable PostgreSQL plus offline CLI tests | Offline authority/custody, eligibility, restricted enrollment, CSRF, expiry, replay, concurrency, revocation, replacement, version invalidation, rollback and redaction | CLOSED/PASS offline by owner confirmation: disposable identity verified; 9 focused, 105 targeted and 470 full-backend tests passed. |
| R5.4f aggregate MFA closure | Disposable PostgreSQL | Aggregate lifecycle, concurrency, redaction and regression closure | CLOSED/PASS for approved offline scope: aggregate source audit found no confirmed defect; fresh compilation/import/dependency/diff, 9/105/470 collection and six immutable migration hashes pass. Runtime evidence is the owner-confirmed unchanged 9/105/470 baseline. |
| R5.5 MFA frontend integration | React plus disposable PostgreSQL backend | Enrollment, login challenge/recovery-code auth, one-time codes, TOTP-only step-up, restricted recovery/bootstrap redemption, expiry/cancellation, fresh login and session-safe secret handling | IMPLEMENTED; TypeScript/lint/build, backend static checks, 9/121/479 collection and six migration hashes pass. Disposable-PostgreSQL runtime and supported-browser staging remain BLOCKED. |
| Privileged MFA production | Owner-controlled admin/recruiter rollout | Bootstrap/recovery custody and enforcement evidence | BLOCKED pending approved procedure. |
| F identity closure | Full backend/frontend | Full regression, frontend quality, E2E, security and docs | NOT STARTED. |
| Full identity production | All above plus production readiness | Explicit go/no-go; no inherited provider approval | BLOCKED. |

## Consolidated threat register

| Asset/boundary | Primary threats | Selected controls | Residual risk |
| --- | --- | --- | --- |
| Browser session | Persistent XSS theft, CSRF, cross-tab races | Memory access token, HttpOnly refresh, exact Origin, CSRF binding, CSP, single-flight | Active XSS can act within session; CSP/MUI compatibility needs testing. |
| PostgreSQL identity | Duplicate/merge, privilege corruption, secret leakage | Additive migration, preflight, unique identities, encryption/digests, row locks | A2 may find ambiguous historical data that blocks migration. |
| JWT/session | Theft, replay, stale privilege | Short JWT, live session/version check, rotation/reuse detection | Database dependency on every authenticated request; availability/capacity must be measured. |
| OAuth | Login CSRF, mix-up, invalid token, linking takeover | State/nonce/PKCE, established validation, issuer/subject, proof-based linking | Provider outage/key behavior needs sandbox evidence. |
| MFA | Seed theft, recovery bypass, phishing | AEAD seed, hashed codes, step-up, TOTP replay control | TOTP is phishable; WebAuthn remains future hardening. |
| Lost-factor recovery | Code/password theft, partial transition, permanent lockout | Owner-only dual proof, row locks, atomic revocation/version transition, restricted challenge, no general session | Post-commit response loss or challenge expiry permanently fails closed; owner must accept the availability cost. |
| Administrator bootstrap | Credential theft, replay, eligibility restoration, operator misuse | Offline trust root, least-privilege CLI, 256-bit digest-only account binding, ten-minute single use, historical-factor denial | Trusted operator/host and direct delivery remain high-value custody boundaries requiring separate production approval. |
| Email | Enumeration, token leakage, lost delivery, flooding | Generic responses, digest challenge, encrypted intent payload, durable bounded retry | SMTP acceptance does not prove inbox delivery; duplicates possible after ambiguity. |
| Tenant boundary | Client-selected organization, global employer role | Membership-scoped authority and database resource check | Phase 05 persistence does not yet exist. |
| Logs/admin | Token/PII disclosure, role abuse | Structured events, redaction, MFA/step-up, no impersonation | Existing generic admin logs need later security-event migration. |

## Unresolved decisions and blockers

These are recorded without guessing and do not authorize A2:

1. Confirm whether production frontend/API can use a same-site HTTPS topology.
   If not, cross-site `SameSite=None` cookie compatibility must pass supported
   browser staging or deployment remains blocked.
2. The owner approved the R5.4 security policy on 2026-12-03: current password
   plus one unused recovery code under sole account-owner authority; no quorum
   or bypass; trusted offline-operator CLI bootstrap; account-bound digest-only
   256-bit, ten-minute, single-use enrollment credential; and session/version-
   bound ten-minute TOTP step-up that refresh rotation cannot extend. Static
   preflight determines that the exact additive sixth migration above is
    necessary. R5.4b through R5.4e are CLOSED/PASS offline by owner confirmation.
    R5.4f aggregate offline security closure is also CLOSED/PASS. Production CLI
    custody, staging and activation remain separately blocked.
3. B3.1 defines versioned environment-injected delivery keys, rotation,
   revocation and fail-closed recovery. Production still requires owner approval
   of the actual secret store/custodians, backup access and emergency rehearsal;
   TOTP key custody remains a separate Phase 03-E decision. Repository/env
   examples must never contain a value.
4. B4 preserves login/recovery/current features for existing unverified
   accounts and provides request/resend/status UI. Business approval is still
   needed for the exact features that become verification-gated and when; no
   product route is silently gated before that decision.
5. A2 repository assessment and privacy-safe preflight design are complete, but
   no main/historical database was inspected. Actual collision counts remain
   unknown and block production A3 until separately authorized evidence exists.
6. B3.3 installed and resolved `cryptography==50.0.2`, `cffi==2.1.1` and
   `pycparser==3.12` from binary wheels after current primary-project metadata,
   license and advisory review; `pip check` passed. No approved machine-readable
   vulnerability scanner was installed, so direct/transitive and image scanning
   remain release blockers. R5.1 rechecked exact `PyOTP==2.12.2` from official
   PyPI/GitHub metadata; owner download, wheel-hash verification, installation
   and `pip check` passed. Authlib
   remains future work and outside active scope.
7. Registering a Google OAuth client, accepting provider terms and testing live
   endpoints require separate approval.
8. SMTP/live provider delivery, sender reputation, quotas, automatic worker
   scheduling and trusted-client network throttling remain separately blocked.
9. Phase 05 must implement organization/membership persistence before any
   recruiter authorization claim can pass production gates.
10. All Phase 02 production blockers remain unchanged, including live S3,
    provider permissions, scheduled reconciliation, vulnerability scanning,
    licensing audit and actual historical migration approval.
11. R4.1, R4.2, R4.3 and aggregate R4 are CLOSED/PASS offline by owner
    confirmation; the current backend baseline is 397 passed. Production cookie
    topology and supported-browser staging remain blocked; the backend gate
    defaults off and production configuration rejects activation.
12. R5.1, R5.2 and R5.3 are CLOSED/PASS offline. Owner confirmation for R5.3
    records 10 focused, 67 targeted and 436 full-backend tests plus final checks
    and cleanup. Production remains blocked. R5.4 policy/architecture preflight
    is PASS. R5.4b through R5.4e are CLOSED/PASS offline by owner confirmation.
    R5.4f aggregate offline audit is CLOSED/PASS with no confirmed defect.
    R5.5 frontend integration is implemented and statically verified; runtime
    and production remain blocked. No dependency, backend contract or migration
    change was made.

## Phase 03-A1 acceptance result

| Criterion | Result | Evidence |
| --- | --- | --- |
| Fifteen required deliverables | PASS | Sections 1–15 above. |
| Actual repository behavior referenced | PASS | Findings trace current models, endpoints, frontend storage, SMTP and deployment. |
| One central identity with portal/tenant boundaries | PASS | Canonical `users.id`; platform role separated from organization membership. |
| Secure browser design addresses `localStorage` | PASS | In-memory access plus HttpOnly refresh; CSRF/CORS/XSS/cookie topology decision. |
| Privacy/consent/tenant isolation from first use | PASS | Actor model, privacy table, OAuth consent and membership boundary. |
| Minimal durable verification delivery | PASS | Transactional intent, lifecycle, leases, retry, encryption and Phase 13 boundary. |
| Duplicate/migration fail-closed behavior | PASS | A2/A3 invariants preserve IDs and block uncertain collisions. |
| Dependency review before installation | PASS | Candidate-only dependency decision record and mandatory review gates. |
| Separate live-provider approvals | PASS | Operational matrix keeps SMTP, Google, staging and production blocked. |
| No implementation/state change | PASS | Documentation-only batch; no runtime/schema/dependency/provider/database action. |

No Phase 03-A1 FAIL condition was selected. The unresolved items above are
explicit prerequisites for their applicable later batches, not permission to
start them.

## Stop point

Phase 03-A1 through A3, B1, B2, B3.1 through B3.4, B4, R4 and R5.1-R5.3 are
closed for their approved offline scopes. R5.4 policy/preflight and R5.4b through
R5.4f are CLOSED/PASS for their approved offline scopes. R5.5 is implemented
with runtime closure pending. Stop before R6. Do not
access the main database/providers, generate production keys, attach
verification gates to product routes, or enable production session security,
issuance, enforcement, scheduling or live delivery without separate approval.
