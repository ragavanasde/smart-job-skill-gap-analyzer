# System Architecture

## Overview

Smart Job Skill Gap Analyzer is a layered full-stack application. The frontend is a React SPA. The backend is a FastAPI service with SQLAlchemy models over PostgreSQL. Business logic lives in services; routers stay thin.

```text
┌─────────────────────────────────────────────────────────────┐
│  React 19 + MUI (Vite)                                      │
│  AuthContext · WorkflowContext (active target + roadmap)    │
└───────────────────────────┬─────────────────────────────────┘
                            │ REST + JWT
┌───────────────────────────▼─────────────────────────────────┐
│  FastAPI routers                                            │
│  auth · resume · jobs · targets · roadmap · learning · GPS  │
└───────────────────────────┬─────────────────────────────────┘
                            │
┌───────────────────────────▼─────────────────────────────────┐
│  Services                                                   │
│  Match · Target · RoadmapEngine · Progress · Gamification   │
│  Career GPS · Analytics · Job Sync                          │
└───────────────────────────┬─────────────────────────────────┘
                            │
┌───────────────────────────▼─────────────────────────────────┐
│  PostgreSQL                                                 │
│  users · jobs · user_targets · learning_progress · …        │
└─────────────────────────────────────────────────────────────┘
```

## Core design principle: Universal Target

Every learning experience starts from one **active target** per user:

| Mode | Input | Pipeline |
| --- | --- | --- |
| Scraped | Existing `jobs` row | Match resume vs job description |
| Custom | Company + role + pasted JD | Extract skills from text, then same match |

Both modes produce the same snapshot (company, role, match %, matched/missing skills) and feed the same roadmap → learning → Career GPS path.

## Backend layers

| Folder | Responsibility |
| --- | --- |
| `app/api/` | HTTP routers and auth dependencies |
| `app/services/` | Business logic orchestration |
| `app/roadmap/` | Roadmap libraries and engine |
| `app/models/` | SQLAlchemy ORM |
| `app/schemas/` | Pydantic request/response models |
| `app/repositories/` | Data-access helpers where used |
| `app/resume/` | Resume parse + skill extract |
| `app/jobs/` | Job skill extraction |
| `app/core/` | Config and security |
| `app/db/` | Engine, sessions, schema bootstrap |
| `app/storage/` | Provider-neutral private resume-object contract and local/S3 adapters |
| `app/scheduler/` | Request-time Greenhouse sync worker |

## Frontend layers

| Folder | Responsibility |
| --- | --- |
| `src/pages/` | Route-level screens |
| `src/components/` | Reusable UI pieces |
| `src/contexts/` | Auth + workflow state |
| `src/api/` | Axios client with refresh, feature APIs |
| `src/services/` | Thin wrappers (dashboard, applications, roadmap) |
| `src/types/` | Shared TypeScript types |
| `src/theme/` | MUI theme (light/dark) |
| `src/routes/` | React Router map |

## Authentication flow

1. Registration atomically creates an unverified candidate identity and
   returns a generic `202`; it does not create a session. Login returns a short
   access token and user view while setting the opaque refresh credential only
   in an HttpOnly cookie.
2. The access token exists only in JavaScript memory and is sent as an
   `Authorization` bearer header. Startup removes the obsolete known auth keys
   from local and session storage; no credential fallback is retained.
3. On reload, the SPA obtains the session-bound CSRF value and refreshes using
   credential-enabled cookie requests. Protected-request `401` responses share
   one in-tab refresh operation and retry once. Web Locks serialize refresh
   across supporting tabs; a secret-free BroadcastChannel propagates session
   availability, logout and expiration.
4. A predecessor `409` is retried once after a bounded delay and never causes
   automatic logout. A monotonic client epoch prevents a refresh response that
   completes after logout from restoring authentication. Logout and logout-all
   use CSRF-bound cookie calls.
5. Password recovery uses SMTP plus digest-only, 15-minute, single-use tokens.
   Redemption and refresh rotation serialize on the user row, and successful
   recovery revokes all refresh sessions.
6. Email verification uses a digest-only, purpose/user/email-bound challenge
   and an AES-256-GCM protected durable intent. Issuance and consumption
   serialize on the user row; consumption then locks the challenge and exact
   identity before atomically marking both used and verified.
7. Generic public request and authenticated resend endpoints enqueue only when
   the offline gate and independent keyring are valid. React consumes URL token
   material in memory and removes it from browser history without storage.
8. Public issuance/enforcement default off and production configuration rejects
   activation. Historical accounts retain login/recovery and existing product
   access. A verified-email dependency is available for a future approved
   feature-gate matrix; B4 does not silently attach it to current routes.

The B3 delivery worker remains an explicitly invoked bounded component with an
injected provider. No scheduler or live provider is registered. Public HTTP
issuance runs after the response to reduce enumeration timing differences; a
crash before its atomic commit can lose that request, while committed intents
are recovered by the durable B3 worker. This limitation must be addressed in a
separately approved production ingress design.

## Roadmap generation flow

```text
Active target missing skills
        │
        ▼
RoadmapEngine.hash(company, role, skill keys)
        │
        ▼
Skill / project / resource / milestone libraries
        │
        ▼
RoadmapResponse (same shape for scraped and custom)
        │
        ▼
learning_progress rows keyed by roadmap_id
```

Unknown skills use safe defaults from `roadmap_defaults.py` (never crash).

## Durable resume storage

Resume content is handled by a provider-neutral `ResumeStorage` contract. The
local adapter is development-only; production configuration requires the
S3-compatible adapter and fails closed rather than falling back to local disk.
Both adapters use server-generated UUIDv4 PDF keys, bounded binary I/O,
SHA-256 and byte-size verification, and private objects. S3 additionally
requires HTTPS certificate verification, AES256 encryption and explicit
versioning expectations. ETag is retained only as opaque provider metadata and
is never treated as a content digest.

The database is the lifecycle authority:

```text
upload:    PENDING -> AVAILABLE
failure:   PENDING -> FAILED -> reviewed reconciliation
deletion:  AVAILABLE/FAILED/PENDING(stale) -> DELETE_PENDING -> row removed
migration: LEGACY -> PENDING -> AVAILABLE (original file/path retained)
```

Normal candidate reads include only `LEGACY` and `AVAILABLE`. Ownership is
checked in PostgreSQL before storage I/O. Raw adapter retrieval is integrity
verified, but no public raw-resume download endpoint is exposed. Reconciliation
operates only on database-known keys and never scans or purges unknown objects.
See `RESUME_STORAGE_OPERATIONS.md` for deployment and live-readiness gates.

## Folder structure (summary)

```text
app/
  api/ services/ models/ schemas/ roadmap/ resume/ jobs/ core/ db/
frontend/
  src/pages/ components/ contexts/ api/ services/ types/ theme/ routes/
docs/
tests/
```
# Canonical role and skill catalog

The role/skill catalog is a migration-22 additive boundary with an offline
deterministic importer. Existing resume/job extraction and skill-gap services
reuse active imported skill labels and aliases when the catalog tables exist;
pre-migration schemas continue using the reviewed skill queue and static
technical taxonomy. No imported relationship changes historical job snapshots,
candidate progress or matching policy, and no subscription signal enters
matching or recommendations.
Candidates can search the authenticated catalog through the React `RoleCatalog`
page and select an occupation. The target endpoint derives the description and
skill gap only from active imported relationships and the server-owned resume;
the browser cannot submit role requirements or modify global catalog rows.
