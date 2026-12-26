# API Documentation

Interactive OpenAPI UI: `GET /docs` (Swagger) and `GET /redoc`.

All user routes require a JWT access token unless noted. Admin routes require `role=admin`.

## System

| Method | Path | Description |
| --- | --- | --- |
| GET | `/` | API metadata |
| GET | `/health` | Health check |

## Authentication

| Method | Path | Description |
| --- | --- | --- |
| POST | `/auth/register` | Atomically create a candidate and primary unverified email identity; eligible and duplicate submissions return the same generic `202` without tokens |
| POST | `/auth/login` | Historical candidate without active MFA: memory-only access response plus HttpOnly refresh cookie. Active MFA factor: generic `202` challenge response and HttpOnly pre-authentication cookie only |
| POST | `/auth/mfa/verify` | Verify one CSRF-bound login challenge with a newer TOTP timestep or single-use recovery code, then atomically issue an MFA-assured session |
| POST | `/auth/refresh` | Rotate tokens |
| POST | `/auth/logout` | Invalidate refresh token |
| GET | `/auth/me` | Current user, including primary `email_verified` state |
| POST | `/auth/forgot-password` | Email reset link |
| POST | `/auth/reset-password` | Set new password |
| POST | `/auth/verify-email` | Consume one opaque email-verification challenge; invalid states return one generic 400 |
| POST | `/auth/request-email-verification` | Generic public `202`; gated best-effort atomic challenge/delivery-intent request |
| POST | `/auth/resend-email-verification` | Generic authenticated `202`; always targets the current user's primary identity |
| GET | `/auth/email-verification-status` | Owner-scoped verification and enforcement status |
| GET | `/auth/mfa` | Owner-scoped active/pending state and remaining recovery-code count; never returns secrets or codes |
| POST | `/auth/mfa/enrollment` | Start a five-minute TOTP enrollment with current-password proof; replacement also requires current TOTP or one recovery code |
| POST | `/auth/mfa/enrollment/confirm` | Atomically confirm a pending factor, persist replay state, revoke sessions and return ten recovery codes once |
| POST | `/auth/mfa/recovery-codes/replace` | Atomically replace all recovery codes after password plus current-factor proof and revoke sessions |
| DELETE | `/auth/mfa` | Erase a non-privileged user's factor and codes after password plus current-factor proof; privileged last-factor removal is denied |

Password-recovery requests always return a generic `202` response and never
return reset credentials. Reset links are built from the configured
`FRONTEND_URL`; successful redemption is single-use and revokes all refresh
sessions. Existing access tokens can remain usable only until their configured
expiry, which is constrained to at most 15 minutes.
Public recovery processing is best-effort and begins only after response
transmission; process restarts can interrupt pending in-process email delivery.
Registration does not sign the caller in. The frontend directs the caller to
request verification, while password login remains available for historical
and unverified accounts. Registration success/duplicate and public verification
requests use equivalent statuses and generic bodies. Issuance work begins only
after response transmission and can create work only when the test-only public
gate and independent delivery-key configuration are valid.

Public issuance and enforcement default off and are rejected in production.
The public consumption route never returns a token, key, recipient or provider
detail. Invalid, expired, superseded and replayed tokens share the same generic
`400`. The authenticated status/resend routes derive identity from the bearer
principal; they do not accept a target account or email. A reusable verified
email guard exists, but no product endpoint is attached until an explicit
feature-gate matrix and historical rollout are approved.

R5 MFA remains disabled by default and rejected in production. Enrollment
mutations require an exact trusted origin and live access session. The seed is
returned only by enrollment start; recovery codes are returned only by
successful confirmation or replacement. Factor changes increment
`security_version`, revoke all sessions and clear caller cookies.

For an active factor, correct password verification creates only a five-minute,
five-attempt, digest-only login challenge. The opaque challenge is carried in a
dedicated HttpOnly cookie and paired with a challenge-bound CSRF cookie/header.
No access token, refresh credential or session row is created until
`/auth/mfa/verify` atomically consumes the challenge and a newer TOTP timestep
or one recovery-code digest. The issued session has `MFA` assurance and
`mfa_verified_at`. Historical candidates without factors retain password login;
administrator bootstrap, reusable step-up and frontend MFA remain deferred.
Until R5.5, the React login page does not render this challenge flow; enrolled
accounts must use the offline API/test contract, with no insecure fallback.

## Subscriptions and Razorpay Test Mode

| Method | Path | Description |
| --- | --- | --- |
| GET | `/subscriptions/plans` | Server-owned INR candidate/employer plan catalog |
| GET | `/subscriptions/me` | Candidate-derived entitlement (free baseline when unconfirmed) |
| GET | `/organizations/{organization_id}/subscription` | Owner-scoped organization entitlement |
| POST | `/subscriptions/checkout` | Candidate checkout command; CSRF/session bound |
| POST | `/organizations/{organization_id}/subscription/checkout` | OWNER + recent-TOTP employer checkout command |
| POST | `/subscriptions/{subscription_id}/razorpay/verify` | Verify Standard Checkout signature; waits for capture webhook |
| POST | `/organizations/{organization_id}/subscription/{subscription_id}/razorpay/verify` | Organization-scoped equivalent with OWNER + recent TOTP |
| POST | `/webhooks/razorpay` | Bounded raw-body signed Test Mode webhook endpoint |

Razorpay routes are disabled unless `PAYMENT_PROVIDER=razorpay_test`,
`RAZORPAY_TEST_MODE_ENABLED=true` and all process-scoped credentials and the
four-key `RAZORPAY_PLAN_MAP` are present in a non-production environment.
Checkout authorization and provider lookups never grant premium. A signed
captured-payment webhook is required for local financial effects; refunds,
reversals, disputes, duplicate events and causal conflicts remain subject to
the existing immutable reconciliation ledger. Raw provider payloads,
credentials and payment instruments are never returned or persisted.

## Resume

| Method | Path | Description |
| --- | --- | --- |
| POST | `/resume/upload` | Parse resume, extract skills, recommend jobs |
| GET | `/resume/history` | Upload history |
| DELETE | `/resume/history/{history_id}` | Delete the owned history row and its contained stored file |

## Jobs

| Method | Path | Description |
| --- | --- | --- |
| GET | `/jobs/` | List scraped jobs with per-user match |
| POST | `/jobs/sync` | Admin Greenhouse sync |

`GET /jobs/` preserves the existing job and match fields and adds
`ingested_at`, `source_updated_at`, `last_seen_at`, `source_status` and a
non-secret `source` attribution object. `posted_date` is the provider-reported
posting time and is nullable for legacy rows where the provider did not supply
one; it is never replaced with ingestion time. The default query returns only
active jobs. Historical applications and targets retain their stored job IDs
and snapshots when a source listing closes, expires or is removed.

The synchronization response reports company, create/update/unchanged,
removal, failure, unavailable-board, possible-duplicate and stale-observation
counts plus completion time and duration. It contains no provider credentials
or raw payloads.

## Universal Target

| Method | Path | Description |
| --- | --- | --- |
| GET | `/targets/active` | Active target or `null` |
| POST | `/targets/from-job/{job_id}` | Set scraped target |
| POST | `/targets/custom` | Set custom company + JD |
| POST | `/targets/active/generate-roadmap` | Generate roadmap for active target |
| DELETE | `/targets/active` | Clear active target |

**Custom target body**

```json
{
  "company": "Zoho",
  "role": "Software Developer",
  "job_description": "Paste full JD…",
  "location": "Chennai"
}
```

## Roadmap & Learning

| Method | Path | Description |
| --- | --- | --- |
| POST | `/roadmap/generate` | Generate roadmap from company/role/skills |
| POST | `/learning/job/{job_id}` | Alternate job-plan endpoint (API preserved) |
| POST | `/learning/progress/sync` | Sync server-generated active-target roadmap items; client roadmap content is non-authoritative |
| GET | `/learning/progress/{roadmap_id}` | Get progress |
| PATCH | `/learning/progress/{roadmap_id}` | Update topic/project/mission status |
| GET | `/learning/gamification` | XP, streaks, badges, goals |

## Career GPS & Analytics

| Method | Path | Description |
| --- | --- | --- |
| GET | `/career-gps` | Readiness dashboard (prefers active target) |
| PATCH | `/career-gps/goals` | Update career path / role / company goals |
| GET | `/analytics/dashboard` | Combined analytics |
| GET | `/analytics/overview` | Overview metrics |
| GET | `/analytics/top-skills` | Top skills |

## Applications & Dashboard

| Method | Path | Description |
| --- | --- | --- |
| GET | `/dashboard` | User dashboard aggregates |
| POST | `/applications` | Track application for scraped job |
| GET | `/applications` | List applications |
| PATCH | `/applications/{id}` | Update status/notes |
| DELETE | `/applications/{id}` | Delete application |
| GET | `/applications/dashboard` | Application stats |

## Candidate employer submissions (R10.3)

| Method | Path | Description |
| --- | --- | --- |
| POST | `/job-submissions` | Submit explicit consent for an eligible employer publication using an owned resume or bounded server snapshot |
| GET | `/job-submissions/{submission_id}` | Read the authenticated candidate's minimal receipt |
| POST | `/job-submissions/{submission_id}/withdraw` | Atomically and permanently withdraw current disclosure |

Candidate identity, timestamps, disclosure snapshots and digests are derived by
the server. These routes never expose private tracker notes, resume bodies or a
persistent resume URL. There is no R10.3 employer applicant API.

## Users & Admin

| Method | Path | Description |
| --- | --- | --- |
| GET/PATCH | `/users/me`, `/users/me/profile` | Profile |
| GET | `/users/` | Admin list users |
| POST | `/users/{id}/deactivate` | Admin deactivate |
| GET | `/admin/stats` | Admin overview |
| GET | `/admin/users`, `/admin/resumes`, `/admin/jobs` | Admin tables |
| GET | `/admin/export/{resource}?format=json|csv` | Allowlisted admin export for users, companies, startups, or jobs |
| GET | `/admin/skills/pending` | Unknown skill queue |
| POST | `/admin/skills/{id}/approve` | Approve skill |
| POST | `/admin/skills/{id}/reject` | Reject skill |
| POST | `/admin/users/{id}/reset-password` | Send user-controlled recovery instructions for an active non-admin account |

Administrative exports use resource-specific field allowlists for both JSON
and CSV. They are limited to 5,000 rows per request; larger exports return
`413` rather than silently returning incomplete data. CSV cells that could be
interpreted as spreadsheet formulas are neutralized.

## Error conventions

- `400` — validation / missing resume before target selection  
- `401` — missing/invalid token  
- `403` — insufficient role  
- `404` — resource not found  
- `500` — unexpected server error (generic message to client)
# Role and skill catalog (migration 22)

Authenticated users may read the bounded, server-owned catalog through
`GET /catalog/occupations`, `GET /catalog/occupations/{occupation_key}`,
`GET /catalog/skills` and `GET /catalog/skills/{skill_key}`. Search responses
are paged (`page_size` is capped at 100), active records are returned in stable
label/identity order, and details expose only allowlisted aliases and
source-backed relationships. Population is an offline, owner-supplied import;
these routes never fetch an external dataset.
`POST /targets/catalog-occupation` accepts only an occupation key and derives
the candidate target and skill gap from the authenticated user's resume plus
active source-backed relationships; it never accepts client-authored skill
requirements.
