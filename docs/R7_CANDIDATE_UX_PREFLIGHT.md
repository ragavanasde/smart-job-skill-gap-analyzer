# R7 Candidate Experience Consolidation Preflight

**Date:** 2026-12-12

**Status:** Historical preflight PASS. R7.1-R7.4 subsequently closed their
automated/offline acceptance criteria; complete R7 acceptance remains BLOCKED
on the mandatory manual browser matrix and production readiness-sharing gate.

**Baseline:** R6 is closed for its approved offline/disposable scope on the
owner-confirmed **516 passed, 2 warnings in 583.73 seconds** result. The ten
immutable migrations and their hashes in `PROJECT_STATE.md` remain the schema
baseline.

**Final automated baseline:** Owner-confirmed **549 passed, 2 warnings in
585.73 seconds**. Frontend TypeScript/lint/build, static/collection and all ten
immutable migration-hash gates pass.

## Scope and method

This preflight audits the current candidate React/FastAPI surface against the
approved R7 row in `OPTIMIZED_ACTIVE_ROADMAP.md`: consolidate Modules 2, 4, 5
and 6 without service rewrites, while preserving resume/ATS, active target,
roadmap, owned learning progress, readiness and accessibility. Application
tracking and job discovery are mapped only where they are direct workflow
dependencies.

Evidence was gathered from the controlling roadmaps/checkpoints, candidate
routes, pages, shared contexts, API/service wrappers, FastAPI route guards,
ownership tests and current frontend build configuration. This was a static,
read-only source audit. No database, runtime service or provider was accessed.

R7 does **not** authorize page/feature deletion, schema work, API breakage,
backend service rewrites, new dependencies, production activation or any R8+
work.

## Current candidate workflow and dependencies

| Candidate step | Current frontend | Authoritative backend dependency | Preservation boundary |
| --- | --- | --- | --- |
| Sign in and session | `AuthContext`, `ProtectedRoute`, login/MFA pages | `/auth/*`, memory-only access token, refresh cookie/CSRF, role checks | Client routing is convenience only; server authentication and role checks remain authoritative. |
| Resume and ATS | `/upload`, `/history`, `UploadResume`, `ResumeHistory`, `ATSReportPanel` | `/resume/upload`, history, comparison and ATS report endpoints scoped to the current user | Preserve managed-file privacy, owner-scoped 404 behavior, history, comparison and deletion safety. |
| Job discovery and target | `/jobs`, `Jobs`, `JobCard`, `WorkflowContext` | Authenticated `/jobs/`; `/targets/*` owns the single active target and atomic replacement | Preserve personalized matching, one active target, scraped/custom distinction and R6 uniqueness. |
| Company preparation | `/companies`, `TargetCompany`, target intelligence panels | Owned `/targets/active/intelligence` and `/preparation`; public catalog endpoints contain catalog data only | Catalog company is not a legal employer tenant; R9 owns organization tenancy. |
| Roadmap and learning | `/roadmap`, `/learning`, `Roadmap`, `LearningDashboard` | Owned target roadmap generation and `/learning/progress/*` | Preserve roadmap identity, canonical membership, replay-safe progress and reviewed external links. |
| Career overview/readiness | `/`, `/dashboard`, `/analytics`, `/career-gps` | `/dashboard`, user-scoped analytics and `/career-gps` | Preserve deterministic explanations and owner-scoped aggregates; avoid advanced/business analytics expansion. |
| Applications | `/applications`, application controls in `JobCard` | `/applications*`, current-user ownership and R6 duplicate protection | These are candidate-owned tracking records, not employer-visible submissions. |
| Readiness practice | `/interviews`, `/coding-practice` | Owned mock interviews, deterministic assessment scoring and history | Preserve curated questions, safe rubric assessment, feedback and history; integrated execution is excluded. |

The dependency order is therefore:

1. authenticated candidate and latest owned resume;
2. selected active target and target skill gap;
3. generated roadmap and owned learning progress;
4. readiness, interview and application aggregates; and
5. dashboard/Career GPS presentation and next actions.

R7 must not manufacture missing historical associations. Resume history
correctly reports target, job and roadmap fields as unavailable when they were
not stored with that resume.

## Audit findings

### Navigation and dashboard

- The desktop sidebar is a flat list of 12 candidate destinations. The mobile
  menu is separately hard-coded and omits Target Company, Applications, Mock
  Interview and Coding Practice. Profile is available through the avatar, but
  MFA settings have no equivalent primary navigation entry.
- `/` and `/dashboard` render the same page, but sidebar selection recognizes
  only `/`. Both URLs should remain compatible while sharing one route
  definition/metadata entry.
- Labels do not express the workflow: `Target` is the combined job discovery
  and active-target page; resume upload/history and roadmap/learning appear as
  unrelated destinations.
- Dashboard, Analytics and Career GPS repeat readiness, skills, learning and
  application summaries. Dashboard also requests Career GPS after its own
  aggregate. The safe consolidation is a concise overview with clear next
  actions and retained drill-down routes, not a new aggregate service.
- Dashboard, Target Company and Career GPS repeat active-target and company
  preparation summaries. A shared target summary/presentation component can
  remove presentation drift without changing target services.

Recommended candidate information architecture:

- **Overview:** Dashboard.
- **Resume:** Upload, ATS and History.
- **Discover:** Jobs & Target, Company Preparation.
- **Plan & Learn:** Roadmap, Learning, Career GPS/Analytics drill-downs.
- **Practice:** Mock Interview, Coding Assessment.
- **Track:** Applications.
- **Account:** Profile, MFA Security, Sign out.

All current route URLs remain valid. Grouping changes navigation presentation,
not backend or deep-link contracts.

### Duplicate pages, components and request ownership

| Overlap | Safe R7 treatment | Do not do in R7 |
| --- | --- | --- |
| Dashboard / Analytics / Career GPS | Make Dashboard the concise overview; retain Analytics and Career GPS as focused drill-downs using their current endpoints. | Do not merge backend services or delete routes. |
| Roadmap / Learning | Present them as ordered views of one target plan and share target/progress headers and empty states. | Do not merge roadmap generation with progress persistence. |
| Jobs / upload recommendations | Reuse consistent job, match, target and external-link presentation where response shapes allow. | Do not alter R8-owned provenance, ranking or canonical job identity. |
| Dashboard / Target Company / Career GPS target panels | Extract shared read-only target summary and next-action components. | Do not treat a catalog company as an employer tenant. |
| Application status in Dashboard / Analytics / Career GPS / Tracker | Show a short overview once and link to the tracker for mutation/history. | Do not create employer-visible submission behavior. |
| Desktop and mobile menu arrays | Use one role-aware navigation definition rendered in both modes. | Do not leave two lists that can drift. |
| `api/` modules and thin `services/` wrappers | Standardize only files touched by R7, retaining exported compatibility shims if consumed. | Do not perform a repository-wide request-layer rewrite. |
| `SelectedJob`, `selected_job` and active target | Keep server-owned `activeTarget` authoritative; remove legacy client state only after import/use regression checks. | Do not infer or recreate a target from stale browser data. |

### Concrete workflow defects

1. `CareerGPS` and `ApplicationTracker` link to `/mock-interview`, while the
   registered route is `/interviews`. Those CTAs currently reach the protected
   wildcard/Not Found page.
2. Career GPS creates and copies `/readiness-card/{token}`, but no frontend
   route renders that public token. The API already exposes a 15-minute,
   random, single-active-token response containing a bounded readiness card.
   Its token store is explicitly single-process/best-effort, so this is not a
   production-readiness claim.
3. `FileUpload` advertises PDF, DOC and DOCX, while `/resume/upload` rejects
   everything except PDF. The UI should advertise the actual PDF contract.
4. `WorkflowContext` stores the complete learning plan under the global
   `learning_plan` local-storage key before authentication is resolved. It is
   not reliably cleared on logout or account change. A second user of the same
   browser can see the prior user's target/roadmap presentation even though
   backend ownership prevents successful progress access. This is a
   candidate-data privacy defect.
5. `WorkflowContext.refreshTarget()` collapses every target-load failure into
   “no target” and exposes no retryable error. Several pages can therefore
   misrepresent a transient/session failure as an empty workflow.
6. `RecommendedJobCard` opens an external URL through `window.open` without an
   explicit `noopener` boundary; `JobCard` already uses an anchor with
   `noopener noreferrer`. R7 may unify the safe presentation, while URL
   provenance/allowlisting remains R8.

### Authentication, authorization and privacy boundaries

Verified strengths:

- Candidate routes are inside `ProtectedRoute`; the admin route has an
  explicit role guard.
- Resume reads, comparison, ATS export and deletion filter by current owner and
  return indistinguishable 404 responses for manipulated IDs.
- Target, roadmap, learning, interview, coding history, applications,
  dashboard, analytics and Career GPS APIs require a current user or candidate
  role. Service/repository operations use the authenticated user ID.
- Job matching reads only the latest available resume owned by the current
  user. Candidate application mutations carry the authenticated owner into the
  service boundary.
- Existing cross-user isolation, session, assessment and learning-integrity
  regressions are relevant R7 non-regression gates.

Required R7 boundaries:

- Never treat React route protection as authorization; no candidate ID or
  owner may be supplied from UI state to authorize a backend read/mutation.
- Scope or clear all candidate browser state on authenticated identity change
  and logout. Do not persist raw resume content, tokens, recovery material or
  application notes in browser storage.
- A public readiness-card page, if retained, must disclose exactly what will be
  shared before token creation, render only the API's sanitized fields, handle
  expiry without revealing whether a user exists, and never place tokens in
  logs/analytics. It must remain outside authenticated candidate navigation.
- Public company/startup catalog reads remain public catalog data. Owned target
  preparation and all candidate aggregates remain authenticated.
- Preserve memory-only access tokens, cookie/CSRF refresh, session revocation,
  TOTP and email-verification behavior.

### Responsive design, accessibility and error handling

| Area | Evidence/gap | R7 acceptance direction |
| --- | --- | --- |
| Mobile navigation | Permanent sidebar is hidden below `md`; mobile menu has fewer destinations and duplicated configuration. | One menu definition, full destination parity, current-page state and keyboard-close behavior at 320 px and above. |
| Layout density | Career GPS/Analytics are long metric walls; alert action rows and application steppers can become crowded. | Prioritize next action, stack controls at narrow widths, preserve horizontal overflow only for inherently sequential content. |
| Route focus | There is no skip link, route-change focus target or route announcement. | Add a keyboard-visible skip link, main landmark target and page-heading focus/announcement behavior without trapping focus. |
| Loading states | Global/protected-route spinners have no accessible status text; patterns vary among pages. | Shared labelled loading, empty, retry and unavailable states with `aria-live` where appropriate. |
| Charts | Recharts views have headings/tooltips but no consistent textual/table equivalent. | Keep concise metric/text equivalents for every chart; information must not depend on hover or color. |
| Forms | Most MUI fields are labelled, but Mock Interview selects lack visible labels; errors are often generic. | Visible labels/instructions, field-level validation, preserved input after retry and actionable safe error text. |
| Error recovery | Target load errors are swallowed; Target Company and Application Tracker lack consistent retry/loading states. The application tracker can momentarily show an empty state while loading. | Distinguish loading, empty, unauthorized/session-expired and retryable failure states. Never expose backend internals. |
| Readiness trend | Mock Interview trend uses green/red semantics in addition to scores, but improvement/decline is not labelled per item. | Add text/icon semantics and accessible summaries; do not rely on color alone. |
| Coding editor | Monaco and runner controls are a dense, execution-oriented surface and integrated execution is excluded. | Replace in a separately tested sub-batch with the existing safe-rubric assessment/question workflow and reviewable guidance. |
| Frontend tests | The original preflight found no browser runner. The owner later approved the guarded Playwright/axe framework recorded in `R7_BROWSER_AUTOMATION.md`. | Keep Python contracts and lint/build; use installed Edge/Chrome, one worker, protected browser fixtures and a separate `sjsg_pytest_*` regression database. |

## Excluded and deferred features

R7 must not add or expand:

- resume, cover-letter or job-application authoring; the existing deterministic
  cold-email draft in `RecommendedJobCard` is adjacent legacy behavior and
  must not be expanded or used as a consolidation target;
- a general chatbot, local AI, multiple AI providers or unreviewed AI coaching;
- integrated untrusted code execution; runner endpoints remain fail-closed and
  the trusted local runner remains development-only and disabled by default;
- learning/certification marketplace, checkout, affiliate ranking or automatic
  verified-skill awards;
- virtual currency, competitive leaderboards or more prominent gamification;
  existing XP/badge/streak records may remain but the UX should emphasize
  completion and progress;
- social login/OAuth, SMS OTP, built-in meetings/chat, WebSockets, Redis/Celery,
  microservices, Kubernetes, vector search, complex feature flags or advanced
  business analytics;
- employer tenancy, recruiter access, employer-visible applications or hiring
  decisions (R9/R10);
- job-source identity, ingestion provenance or ranking changes (R8); and
- credential tracking or certification provenance expansion (R11).

Recommended-certification text already shown in Career GPS must remain clearly
advisory and must not imply verification, accreditation or partnership.

## Ordered minimal implementation proposal

No sub-batch below is authorized by this preflight. Each should be reviewable
and must stop on a failed gate.

### R7.1 — Privacy and route-contract correction (about 2 hours)

**Purpose:** Close the concrete privacy and broken-navigation defects before
visual consolidation.

**Likely files:**

- `frontend/src/contexts/WorkflowContext.tsx`
- `frontend/src/routes/AppRoutes.tsx`
- `frontend/src/pages/CareerGPS.tsx`
- `frontend/src/pages/ApplicationTracker.tsx`
- new focused public readiness-card page/component if sharing is retained
- `frontend/src/components/FileUpload.tsx`
- `frontend/src/components/RecommendedJobCard.tsx`
- new `tests/test_frontend_candidate_ux_contract.py`; extend existing
  cross-user/session tests only where backend behavior is touched

**Changes:** Scope or clear learning-plan storage by authenticated user; make
server active target authoritative; fix `/interviews` CTAs; either implement
the bounded public readiness-card route with disclosure/expiry states or, with
explicit owner approval, defer sharing without exposing a broken CTA; align the
file picker to PDF; use the safe external-link pattern.

**Acceptance:** No cross-account roadmap presentation on a shared browser;
logout/account change clears candidate workflow state; every CTA resolves to a
registered route; expired/unknown share tokens are indistinguishable; no raw
resume/application/session data enters storage; resume picker and backend
media contract agree.

### R7.2 — One responsive, accessible candidate shell (about 2 hours)

**Purpose:** Make navigation consistent without changing route URLs.

**Likely files:**

- `frontend/src/components/Sidebar.tsx`
- `frontend/src/components/Navbar.tsx`
- `frontend/src/layouts/MainLayout.tsx`
- `frontend/src/routes/AppRoutes.tsx`
- one new shared candidate navigation/route metadata module
- small shared route heading/loading/error components as justified
- focused frontend contract test file

**Changes:** Render desktop and mobile menus from one role-aware definition;
group destinations by the approved journey; preserve `/` and `/dashboard`;
provide mobile parity, current-page semantics, skip-to-content, main landmark,
route focus/announcement and labelled loading states.

**Acceptance:** All existing candidate deep links remain valid; candidate and
admin destinations never cross roles; desktop/mobile lists cannot drift;
keyboard-only users can open/close navigation, skip it and identify the active
page; 320/768/1280 px layouts do not hide actions or create page-level
horizontal overflow.

### R7.3 — Overview and workflow presentation consolidation (about 3 hours)

**Purpose:** Remove repeated presentation while preserving services and data.

**Likely files:**

- `frontend/src/pages/Dashboard.tsx`
- `frontend/src/pages/Analytics.tsx`
- `frontend/src/pages/CareerGPS.tsx`
- `frontend/src/pages/UploadResume.tsx`
- `frontend/src/pages/ResumeHistory.tsx`
- `frontend/src/pages/Jobs.tsx`
- `frontend/src/pages/TargetCompany.tsx`
- `frontend/src/pages/Roadmap.tsx`
- `frontend/src/pages/LearningDashboard.tsx`
- `frontend/src/pages/ApplicationTracker.tsx`
- `frontend/src/components/TargetIntelligencePanel.tsx`, job/metric/chart
  components, plus narrowly scoped shared target/page-state components
- touched `frontend/src/api/*` or `services/*` wrappers only for typed request
  ownership; retain compatibility exports

**Changes:** Make Dashboard a concise overview/next-action page; keep Analytics
and Career GPS as drill-downs; share target summary and page states; present
Resume → Target → Roadmap → Learning as explicit handoffs; keep Applications
as the mutation/history destination; add non-visual chart summaries and
consistent retry/empty states. Preserve Upload, History, Roadmap and Learning
as distinct routes because their persistence and historical semantics differ.

**Acceptance:** No new aggregate endpoint or service rewrite; one active target
drives all downstream views; no false historical fields; owned learning
progress survives navigation/refresh; mutations retain current duplicate,
atomicity and ownership behavior; charts have equivalent text; errors cannot
masquerade as empty data.

### R7.4 — Readiness/exclusion and accessibility regression closure (about 3 hours)

**Purpose:** Complete the approved R7 exclusion and quality gates as an
isolated, reviewable change.

**Likely files:**

- `frontend/src/pages/CodingPractice.tsx`
- `frontend/src/pages/MockInterview.tsx`
- `frontend/src/api/mockInterviewApi.ts`
- `frontend/src/pages/LearningDashboard.tsx`
- `frontend/src/pages/CareerGPS.tsx`
- chart/readiness components touched by R7.3
- `tests/test_frontend_execution_contract.py`
- relevant assessment, coding API, cross-user and route contract tests

**Changes:** Replace runner health/run/hidden-test controls with the existing
owned safe-rubric assessment submission, curated examples/hints and history;
retain fail-closed backend execution endpoints and historical attempt evidence;
do not remove Monaco/dependencies in this batch unless a separate dependency
review authorizes it. De-emphasize XP/badges/streaks in favor of progress,
label form controls, add accessible trend/chart semantics, and complete the
responsive/error-state pass.

**Acceptance:** No candidate UI calls execution health/run/custom-test/
submit-code; curated questions, deterministic assessment submission, target
recommendations, feedback and history remain usable; execution remains
disabled/fail-closed; existing records are not deleted; no marketplace,
currency or competitive mechanic appears; keyboard and responsive checks pass.

Estimated R7 total: approximately **10 hours**, within the roadmap's 8–12 hour
range if no backend contract defect or new test infrastructure is required.

## Risks and controls

| Risk | Control / stop condition |
| --- | --- |
| UI consolidation changes business semantics | Reuse current endpoints and types; compare payload-to-presentation fields before/after; no service rewrite. |
| Stale browser state leaks between users | R7.1 first; identity-scoped storage/clear tests are mandatory before visual work. |
| Route cleanup breaks bookmarks | Keep every registered URL and `/dashboard` alias; test all links and direct loads. |
| Overview hides detail or mutations | Dashboard is summary only; retain drill-down and mutation pages. |
| Execution UI removal erases assessment/history behavior | Use safe-rubric assessment APIs, preserve history and backend fail-closed tests; do not delete records/endpoints/migrations. |
| Accessibility is claimed from static checks alone | Require keyboard, focus, 200% zoom and 320/768/1280 manual evidence in addition to lint/build/contracts. |
| Browser automation leaks secrets or destroys fixtures | Redacting reporter, no traces/screenshots/video, exact synthetic account IDs, loopback-only network guard, browser-process environment allowlist and separate browser/pytest databases. |
| Public sharing discloses candidate data unexpectedly | Explicit field disclosure before issuance, sanitized response only, short expiry and indistinguishable invalid-token state; otherwise defer CTA with approval. |
| Readiness sharing is in-memory and single-process | Treat it as an offline foundation only; durable sharing/revocation or production activation requires a separately approved persistence/release review. |
| R8/R9/R10 work leaks into R7 | No provenance/ranking, organization/tenant or employer workflow changes. Stop and re-scope if required. |

## Regression and verification requirements

An approved implementation must provide exact commands and actual results for:

1. frontend TypeScript/Vite build and ESLint;
2. focused candidate route/navigation/storage/execution contract tests;
3. existing frontend session, MFA and email-verification contract tests;
4. cross-user data isolation, resume privacy, target/learning integrity,
   application uniqueness, mock interview and assessment integrity tests;
5. Python compilation, guarded application import, `pip check` and
   `git diff --check` if Python/backend files are touched;
6. full backend collection and runtime with no loss from the confirmed
   516-test baseline (new R7 tests increase the expected count);
7. all ten immutable migration hashes matching `PROJECT_STATE.md`;
8. automated authenticated candidate smoke flow:
   Resume → ATS/History → Jobs/Target → Roadmap → Learning → Career GPS →
   Interview/Assessment → Application Tracker;
9. direct-load/back/forward/refresh checks for every preserved candidate URL,
   session expiry and two-account shared-browser workflow-state isolation; and
10. Playwright/axe keyboard, skip-link, focus, announcement, chart alternative,
    dark/light, 200% layout and 320/768/1280 checks, followed only by essential
    human screen-reader and visual-usability review.

No check is PASS unless executed. The 516-test result remains the R6 baseline;
the owner-confirmed 549-test result closes R7 automated/offline runtime. This
final documentation audit reuses that evidence and does not rerun tests.

## Preflight decision

- **PASS:** Approved R7 scope is sufficiently mapped to existing source and a
  minimal, ordered implementation is feasible without schema or service
  rewrites.
- **PASS:** Ten migrations and the 516-test R6 baseline are untouched by this
  documentation-only audit.
- **PASS:** R7.1-R7.4 automated/offline acceptance is closed. The four batches
  satisfy the approved privacy/route, navigation, overview/workflow,
  safe-rubric, preservation and excluded-feature boundaries on the confirmed
  549-test runtime.
- **BLOCKED:** Complete R7 acceptance requires an owner-authenticated run of
  the new smoke/full Edge suite plus the essential human screen-reader and
  visual-usability checks mapped in `R7_BROWSER_AUTOMATION.md`.
- **BLOCKED:** The readiness-card implementation remains an in-memory,
  single-process offline foundation. Durable sharing/revocation and production
  activation require separate approval and verification.
- **BLOCKED outside R7:** Production readiness, main-database rehearsal,
  employer tenancy, job provenance and later roadmap modules.

## Stop point

Stop after the aggregate R7 audit. Do not claim complete R7 acceptance until
the manual browser gate passes. Do not activate readiness sharing in
production, remove features, access a database, change dependencies or begin
R8 without explicit owner approval.
