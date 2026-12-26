# R7 Browser Automation and Acceptance Matrix

## Safety contract

The R7 suite is TypeScript Playwright plus `@axe-core/playwright`. It runs one
worker against installed Edge/Chrome and permits network traffic only to
`127.0.0.1:5174` and `127.0.0.1:8000`. Screenshots, video and traces are off;
the reporter prints only test names and redacted errors. Synthetic account IDs
are asserted from real login responses, administrator login must require TOTP,
and credentials are removed from FastAPI, Vite and Edge environments.

Browser fixtures live in `sjsg_e2e_r7_isolated`; recovery tooling rejects and
never queries the preserved `sjsg_test_db`. `test-all.cmd` requires the distinct
`sjsg_pytest_r7_isolated` database, validates it read-only, and only then supplies
the explicit reset confirmation to pytest. Pytest itself rejects `sjsg_test_db`
and rejects a database matching `SJSG_BROWSER_FIXTURE_DATABASE_URL` before its
schema reset hook can run. Only explicit one-time `setup-e2e-environment.cmd`
creates the two named isolated databases and applies the ten immutable
migrations. Daily commands never create, migrate or fall back to `.env`.

## R7 acceptance mapping

All human-only items named in the third column are owner-confirmed PASS. They
are retained to show which judgments required a person rather than automation;
they are no longer outstanding.

| Acceptance requirement | Automated evidence | Human-only evidence |
| --- | --- | --- |
| Real candidate/admin authentication, administrator MFA and role isolation | `auth-role-security.spec.ts`: password login, generated current TOTP, approved account-ID match, role-specific navigation and administrator candidate-API 403 | None after an authenticated owner run passes |
| Logout, expiry and cross-account privacy | Same spec: logout storage clearing, candidate-to-admin same-browser switch and cookie-expiry redirect | None after an authenticated owner run passes |
| Server-owned target and Resume → Target → Roadmap → Learning workflow | `candidate-workflows.spec.ts`: real `/targets/active` response, overview handoffs, direct drill-downs and PDF-only upload contract | Visual clarity/usability judgment |
| Dashboard, Analytics, Career GPS and chart alternatives | Workflow and navigation specs: drill-downs, every route, chart-data tables and landmarks | Screen-reader usefulness of the table presentation |
| Learning persistence | Real progress PATCH, refresh verification and restoration to the original value | None after an authenticated owner run passes |
| Applications mutation/history | Real status PATCH, success announcement and restoration to the original state | None after an authenticated owner run passes |
| Safe-rubric assessment, examples, hints, recommendations and deterministic feedback | Real start/submit, one non-writing failed-submit injection with every answer retained, exact API-to-UI score comparison, history entry and preserved legacy evidence; request monitor rejects runner-health/run/custom-test/submit-code traffic | Visual form usability |
| Historical execution evidence | History fixture must contain at least one read-only card and no run/edit/delete action | None after an authenticated owner run passes |
| Responsive 320/768/1280 layouts and no horizontal overflow | Candidate and administrator page dimensions, mobile/desktop navigation, focusable destinations, reachable Audit Log and tab bounds | Visual clipping, density and usability judgment |
| Keyboard, skip link, focus restoration, active page and announcements | Enter/Escape/arrow navigation, `aria-current`, main focus and live-status text | Actual screen-reader announcement timing/quality and visible-focus quality |
| Landmarks, labels and WCAG rules | Real axe execution on login and authenticated candidate/admin surfaces; semantic header/nav/main and labelled loading assertions | NVDA/VoiceOver (or equivalent) reading order and interaction quality |
| Light/dark themes and 200% layout | Theme state change, axe in both themes, CSS 200% layout/overflow assertions | Color/contrast perception and browser-native 200% visual usability |
| Loading, error and empty states | Delayed/failed/synthetic-empty dashboard responses with distinct status, alert/retry and empty content | Visual quality only |
| Readiness disclosure and token privacy | Real token issue/public redemption; exact disclosure; fragment removal; token only in POST body; no URL/referrer/storage; no-store/no-referrer; indistinguishable unknown-token UI | Natural expiry is backend-tested because waiting the 15-minute TTL in every browser run is not deterministic; production durability/revocation remains a separate blocked release gate |
| Safe external links and external-network exclusion | Every loaded `_blank` link requires `noopener noreferrer`; context aborts and reports every non-loopback request | Destination content/trust review remains a release process |
| Launcher shutdown/restart | Full suite invokes guarded launcher stop/start, then verifies both HTTP endpoints; launcher mock validation proves PID/tree/restart behavior without database access | Complete application lifecycle passes only when the owner-held security environment is present |

## Commands and expected scope

One-time recovery and daily verification commands are:

```cmd
setup-e2e-environment.cmd
test-e2e.cmd
```

Current collection is 13 Playwright tests with one worker; three are tagged
smoke. `test-all.cmd` additionally requires `SJSG_PYTEST_DATABASE_NAME` and
`SJSG_PYTEST_DATABASE_URL` for a separately provisioned `sjsg_pytest_*`
database. It runs frontend static gates, all 13 browser tests and the preserved
pytest regression.

Never store credential values in the repository, command files, reports or
screenshots. Clear the private CMD environment when testing is complete and use
`stop-dev.cmd` to stop only launcher-owned application processes.

## Current evidence

- PASS: TypeScript E2E compilation, frontend lint/build, PowerShell parsing,
  native CMD failure/usage handling, database URL/isolation rejection and the
  launcher mock stop/restart lifecycle.
- PASS: both isolated databases have 10/10 migrations; supported identity
  creation, normal TOTP enrollment, fixtures and independent-session DPAPI
  restoration passed without accessing the preserved legacy database.
- PASS: owner-confirmed installed-browser aggregate completed **13/13 tests in
  one run** with one worker. This includes authenticated candidate/admin and
  MFA isolation, session security, workflows, responsive/keyboard/axe checks,
  administrator tab accessibility and readiness-card privacy. Authentication
  limits remain enforced; isolated per-run namespaces prevent cross-run budget
  leakage only under the explicit guarded E2E contract.
- PASS: owner-confirmed full Python regression is **552 passed, 2 warnings in
  322.61 seconds**, including fail-closed E2E authentication namespace
  validation, HTTP 429 enforcement and deterministic cooldown expiry/recovery
  coverage.
- PASS: owner-confirmed mandatory human accessibility checks for candidate and
  administrator roles, actual browser zoom, screen-reader announcements and
  visual usability.
- BLOCKED outside R7: production readiness-card persistence, revocation and
  release approval.

Complete R7 automated and mandatory human acceptance is **CLOSED/PASS**.
Production readiness sharing remains disabled and is a separate blocked release
gate requiring durable persistence/revocation, security review and explicit
release approval. R7 closure does not authorize production activation.
