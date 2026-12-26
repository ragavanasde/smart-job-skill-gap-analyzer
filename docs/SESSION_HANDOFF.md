# Session Handoff

## Current state — all local gates closed (2026-12-26)

**All local engineering is complete and verified.**

Full backend aggregate: **970 passed, 0 failed, 16 known warnings** (confirmed
by owner run; 968+2 targeted fix pattern documented in PROJECT_STATE.md).
Migration hashes: **22/22 PASS**. E5 scanner gate: **PASS** (pip-audit,
npm-audit, pip-licenses, gitleaks). SessionLocal defects: **REMEDIATED**
(analytics_api, learning_service, job_recommendation_service).

### Every remaining gate is external

**Next action — commit and push (owner authorization required):**

```powershell
Set-Location "C:\Users\rsrag\PycharmProjects\smart-job-skill-gap-analyzer"
git add -A
git commit -m "feat: complete R1-R14 E1-E5 with SessionLocal remediation and CI scanners"
git push
```

After push, GitHub Actions runs the new `security-scanners` CI job automatically.
Check the Actions tab at https://github.com — both `quality` and
`security-scanners` jobs must show green.

**After CI is green — staged deployment (E4):**

1. Create account on Render (render.yaml already configured) or chosen host
2. Add a PostgreSQL instance
3. Set all environment variables from `.env.example` (never commit values)
4. Deploy — `GET /ready` must return `{"status":"ready"}`
5. Verify HTTPS, security headers, and backup/restore

**After staging is live — Razorpay sandbox (E3):**

1. Log into dashboard.razorpay.com in Test Mode
2. Create 4 subscription plans for the four INR price points
3. Register webhook: `POST https://api.your-domain.com/webhooks/razorpay`
4. Set `PAYMENT_PROVIDER=razorpay_test`, `RAZORPAY_TEST_MODE_ENABLED=true`,
   plus key ID, key secret, webhook secret, and plan map on staging
5. Complete one test checkout → verify webhook delivery → verify subscription
   state becomes ACTIVE

**After E3 and E4 — performance (E6):**

```powershell
# In process only — never log
$env:SJSG_PERF_AUTHORIZATION = "<short-lived bearer token>"
$f = Join-Path $env:TEMP ("sjsg-e6-" + [guid]::NewGuid().ToString("N") + ".json")
.\.venv\Scripts\python.exe scripts\performance_synthetic_scenarios.py --output $f --candidate-only
.\.venv\Scripts\python.exe scripts\performance_acceptance.py --scenarios $f --base-url https://api.your-domain.com --target staging --requests 100 --concurrency 4 --timeout 5
Remove-Item $f
```

**After all E3–E6 gates — final production authorization (E7).**



Owner-approved Option A dependency remediation cleared the E5 pip-audit
blocker. Exactly six pins changed in `requirements.txt`:
`anyio 4.14.1 -> 4.14.2`, `certifi 2026.6.17 -> 2026.10.19`,
`filelock 3.29.7 -> 4.3.0`, `setuptools 83.0.0 -> 84.1.0`,
`soupsieve 2.8.4 -> 4.0.0`, `urllib3 2.7.0 -> 2.8.0`. These versions clear
all 50 unique OSV advisories (51 report rows; PYSEC-2026-4320 appeared
twice) that the 2026-12-25 gate reported across anyio, certifi, filelock,
setuptools, soupsieve and urllib3. A dry-run resolver report diff verified
no other package was added, removed or changed. No advisory was suppressed
and no acceptance criterion changed.

Verified local evidence after installation into the project `.venv`:
`pip check` clean; Python compilation PASS; the 74-test database-free
subset (Razorpay adapter, R12 webhooks, performance-harness safety,
R14-A/B/C release contracts) passed with only the known Starlette/HTTPX
deprecation warnings; a soupsieve 4.x selector smoke check passed through
beautifulsoup4; filelock 4.x acquire/release, certifi bundle load, anyio
import and urllib3 pool construction passed; pytest collection remained
**970 tests**. The guarded gate then returned
`pip_audit=PASS`, `npm_audit=PASS`, `pip_licenses=PASS`, `gitleaks=PASS`,
`license_inventory=PASS` and **`e5_scanner_gate=PASS` (exit 0)**:

```cmd
cd /d C:\Users\rsrag\PycharmProjects\smart-job-skill-gap-analyzer && powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\e5_scanner_acceptance.ps1 -PrepareGitleaks -PipAuditOsvUrl https://api.osv.dev/v1/query
```

The full pre-remediation pip-audit report was regenerated 2026-12-26 in a
disposable temp venv outside the repository and is preserved at
`%LOCALAPPDATA%\Temp\opencode\sjsg-e5-evidence\` (raw JSON plus parsed
findings); it is evidence only and must not be committed. The historical
unguarded `SessionLocal` incident remains UNCONFIRMED.

**Not rerun for this change (owner runtime gates, unchanged):** the full
backend aggregate, PostgreSQL lifecycle, and browser workflow. The next
consolidated owner action remains the guarded aggregate command from the
2026-12-25 checkpoint below when a PostgreSQL-capable session is available;
it will now also exercise the upgraded dependencies. Hosted CI, the
independent Antigravity security review (`docs/ANTIGRAVITY_SECURITY_AUDIT_PROMPT.md`),
Razorpay Test Mode sandbox credentials/webhook delivery, hosted staging,
E6 performance runtime (still requires an approved isolated target and
process-scoped `SJSG_PERF_AUTHORIZATION`) and E7 final acceptance remain
external. Do not enable live payments or production services.

## Historical owner action — triage confirmed E5 advisories (completed 2026-12-26; superseded above)

The official Gitleaks v8.30.1 Windows x64 archive was downloaded from the
official GitHub release and verified against its published checksum manifest
before extraction. The isolated scanner gate then ran with the official OSV
HTTPS endpoint and produced: `scanner_wheelhouse=PASS`,
`scanner_installation=PASS`, `dependency_manifest=PASS`, `npm_audit=PASS`,
`pip_licenses=PASS`, `gitleaks=PASS`, and `pip_audit=FAIL findings=51` across
anyio, certifi, filelock, setuptools, soupsieve and urllib3. The gate correctly
returned nonzero; E5 remains blocked pending owner/security triage. No
dependency was upgraded speculatively because the OSV payload supplied no
fix-version list. This is a confirmed vulnerability result, not an advisory
transport deferment. The historical unguarded `SessionLocal` incident remains
UNCONFIRMED for database identity and mutation absence.

After triage/remediation, rerun the exact scanner gate (no payment tests are
needed):

```cmd
cd /d C:\Users\rsrag\PycharmProjects\smart-job-skill-gap-analyzer && powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\e5_scanner_acceptance.ps1 -PrepareGitleaks -PipAuditOsvUrl https://api.osv.dev/v1/query
```

The existing E6 generator and harness are ready but have no runtime claim. Once
the guarded disposable launcher is healthy and the owner supplies a short-lived
process-scoped `SJSG_PERF_AUTHORIZATION`, the next local candidate-only gate is:

```cmd
cd /d C:\Users\rsrag\PycharmProjects\smart-job-skill-gap-analyzer && powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; if ([string]::IsNullOrWhiteSpace($env:SJSG_PERF_AUTHORIZATION)) { throw 'SJSG_PERF_AUTHORIZATION is required in this process only' }; $f=Join-Path $env:TEMP ('sjsg-e6-scenarios-'+[Guid]::NewGuid().ToString('N')+'.json'); try { & .venv\Scripts\python.exe scripts\performance_synthetic_scenarios.py --output $f --candidate-only; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; & .venv\Scripts\python.exe scripts\performance_acceptance.py --scenarios $f --base-url http://127.0.0.1:8000 --target local --requests 100 --concurrency 4 --timeout 5; exit $LASTEXITCODE } finally { Remove-Item -LiteralPath $f -Force -ErrorAction SilentlyContinue }"
```

The E6 command requires no database or provider call itself, refuses missing
authorization, uses only loopback, bounds requests/concurrency/timeout, redacts
responses and deletes its temporary scenario. It must not be run against
production or Razorpay. The generator has already passed database-free
validation for full (21 scenarios, 19 authenticated) and candidate-only (17,
15 authenticated) profiles; no latency, throughput or capacity result is
inferred until the owner runs the guarded local target. The scanner matrix and
provenance are in `docs/SECURITY_SCANNING.md`; hosted CI, Antigravity review,
hosted staging, Razorpay sandbox delivery and production authorization remain
external gates.

E3 now includes a disabled-by-default Razorpay Test Mode adapter, bounded
payment retrieval, server-bound Standard Checkout signature verification and
raw-body webhook translation. The checkout callback returns only
`awaiting_capture`; premium still requires a signed captured-payment webhook.
The provider subscription horizon is bounded to ten years (`120` monthly or
`10` annual cycles). Local evidence is 12 adapter/webhook contracts plus the
existing R12 payment contracts, frontend lint/build/E2E TypeScript, release
contracts, Python compilation, migration hashes 22/22 and 970-test
collection. The database-independent security/release suite is 111 passed
with only the known Starlette/HTTPX deprecation warnings. `npm audit --offline`,
isolated `pip-licenses` and the redacted Gitleaks v8.30.1 scan pass;
pip-audit reached the official OSV service and found 51 advisories across six
packages, so E5 remains blocked pending triage.
No PostgreSQL runtime, sandbox call, public webhook delivery or hosted staging
is claimed.

The latest database-independent focused rerun is **24 passed, 6 known
Starlette 422/413 warnings**: Razorpay adapter/translation, R12 webhook
contracts and performance-harness safety contracts. This does not substitute
for the guarded PostgreSQL lifecycle run.

The Razorpay adapter/translator is currently validated only with injected,
provider-free transports. The disposable PostgreSQL portion exercises the
existing R12 persistence, reconciliation and entitlement lifecycle; it does
not claim a live-provider translation-to-persistence transaction until the
owner supplies sandbox credentials and a guarded staging/provider fixture.

The earlier `scripts/e3_local_acceptance.ps1` command remains historical and
superseded for this checkpoint. Its owner-confirmed payment markers are
preserved above; the current action is scanner-only and must not rerun those
tests.

Owner-only requirements that remain explicit: in an isolated non-production
process set `PAYMENT_PROVIDER=razorpay_test` and
`RAZORPAY_TEST_MODE_ENABLED=true`; provide four dashboard-created Razorpay
Test Mode plan IDs mapped in `RAZORPAY_PLAN_MAP`, rotated test API key ID and
secret, a separate webhook secret, HTTPS public staging endpoint
`POST /webhooks/razorpay`, subscribed subscription/payment/refund/dispute events,
and disposable PostgreSQL authority. Do not paste credentials into chat or
enable these values in production. Hosted TLS/DNS, provider account eligibility,
backup/rollback rehearsal, vulnerability/license scans and independent
security review remain external E4-E7 gates.

### Commercial phase status and final release checklist

- **E3 Razorpay:** LOCAL ACCEPTANCE PASS / sandbox external. Owner evidence
  records 24 provider-free contracts and 33 disposable payment-runtime tests
  passed, with the database guard and migration ledger PASS. The adapter,
  checkout verification, bounded retrieval and raw-body webhook translator are
  implemented; subscription persistence, entitlement,
  refund/cancellation/reconciliation behavior is inherited from the R12/R13
  ledger. No Razorpay sandbox transaction or public webhook has been run.
- **E4 deployment:** OPEN/external. R14 Compose/Render, HTTPS/proxy, private
  PostgreSQL, worker, secrets, backup/restore and rollback foundations are
  locally validated; hosted domain/TLS, staging and restore rehearsal remain
  unverified.
- **E5 security:** OPEN. The local DB-independent security/release run passed
  111 tests; offline npm auditing and isolated Python license inventory pass.
  Python vulnerability scanning is deferred because the advisory transport is
  unavailable here, and Gitleaks plus independent Antigravity review remain
  external. The review is prepared in
  `docs/ANTIGRAVITY_SECURITY_AUDIT_PROMPT.md`; provider vulnerability/license
scans and hosted security review are not claimed.
- A read-only repository inventory still finds direct `SessionLocal` callers in
  historical/database-backed tests and worker probes, while guarded helpers
  enforce disposable identity for approved paths. No connection log, database
  identity or mutation evidence is available for the historical incident, so
  it remains **UNCONFIRMED** and must not be described as cleared.
- **E6 performance:** HARNESS READY/BLOCKED FOR EXECUTION. The bounded
  standard-library harness is `scripts/performance_acceptance.py`; the
  credential-free scenario generator is
  `scripts/performance_synthetic_scenarios.py`, with its contract in
  `docs/PERFORMANCE_ACCEPTANCE.md`. No approved isolated target or
  authenticated token has been supplied, so no latency, throughput, capacity
  or worker limit is claimed. Never load-test Razorpay.
- **E7 final acceptance:** NOT STARTED. It requires E3 sandbox evidence, E4
  staging/backup evidence, E5 independent review/scans, E6 measured results,
  the complete backend/browser aggregate and explicit production authorization.

Final production checklist: hosted CI PASS; HTTPS/DNS and trusted proxy
review; private database and storage; backup restore/rollback rehearsal;
worker/readiness monitoring; dependency vulnerability and license reports;
Antigravity security sign-off; Razorpay Test Mode sandbox and webhook evidence;
privacy/export/deletion review; performance report; secret rotation and
incident contacts; explicit owner authorization for any production payment,
external delivery, irreversible deletion and deployment activation. Live
payments and affiliate integration remain disabled.

## Historical owner action - run E3 contracts, recruitment gate, then retained aggregate (superseded 2026-12-25)

The final two backend failures had one confirmed cause, not an authorization
regression: recruitment operations supplied their trusted internal `now`, but
the non-recent TOTP branch called `lock_authentication_context` with
`now=None`. Synthetic sessions issued at `2026-12-17T12:02Z` therefore expired
at `2026-12-24T12:02Z` under the wall clock during a long aggregate, while the
same operation was still valid at its injected test instant. The service now
propagates that operation instant through `_current_totp_context`; JWT/session
expiry, revocation, account status, MFA proof, CSRF and tenant checks remain
unchanged. The withdrawal regression also passes its explicit operation clock,
so delayed execution cannot change the expected non-disclosing 404 into an
authentication failure. Local evidence is source inspection, a sanitized clock
calculation, Python compilation, 43-test focused collection, migration hashes
22/22 and diff validation; PostgreSQL and aggregate runtime remain owner-only.

The E3 Razorpay Test Mode adapter and raw-body webhook translator are disabled
by default and have ten database-free injected-transport contracts. The full
local collection is now 963 tests (953 preserved pre-E3 tests plus these ten).
They must
run first with `--noconftest`; this proves configuration, redaction, timeout
classification and signature translation without a provider call. Actual
Razorpay sandbox credentials and dashboard webhook delivery remain owner-only.

Then run the guarded 43-test recruitment/session gate. It restores the approved
DPAPI scope, binds only the disposable pytest database, checks identity and
migration hashes, and removes temporary bindings before invoking `test-all.cmd`.
The aggregate is attempted only after the focused gate passes; its own runner
still owns browser provisioning, launcher restart/readiness, exact retained R13
filtering and cleanup. No retained database is upgraded or reprovisioned.

The historical profile correction is source-verified: retained R13 verification
is explicitly bound to migration 21 instead of inheriting the current
migration-22 default. The E1 catalog UI has four tagged browser cases and E2
has two employer/catalog browser cases; both are now owner-confirmed PASS and
must not be rerun. The retained aggregate portion below uses its migration-21
fixture with the normal disposable pytest database guard, migration
verification, launcher restart/readiness, exact browser filtering and cleanup;
it never upgrades, reprovisions or writes the retained R13 database.
The E2 employer browser case now registers its catalog response waiter before
the dialog-opening click because the production handler dispatches the request
immediately; an opt-in diagnostic records only whether that request was issued
and its HTTP status. This corrects the confirmed timeout race without changing
the employer authorization or candidate-isolation contracts.
The latest HTTP 401 source audit found the remaining defect in the test probe:
`Page.request` does not inherit the employer page's in-memory Axios bearer.
`employerAuth` now exposes a role-bound session only in worker memory and the
draft persistence, candidate listing and candidate-denial probes use the
loopback-only `authenticatedRequestHeaders` helper. The helper validates the
approved synthetic role/id pairing and never logs or persists tokens; anonymous
requests remain anonymous. Local typecheck/lint/build, compilation, catalog
contracts, 963-test collection, E2 two-test collection, migration hashes 22/22
and diff checks pass. Guarded E2 browser runtime was owner-only at that
pre-runtime checkpoint; the focused PASS is recorded below.
Owner focused evidence is now recorded: E1 4/4 and E2 2/2 browser cases pass,
catalog contracts 17 passed, draft HTTP 201/schema and persistence/reload
checks pass, candidate denial is authenticated HTTP 403 without sensitive
disclosure, migration hashes are 22/22, retained R13 verification and exact
cleanup pass, and launcher restart/shutdown pass. The retained aggregate then
failed before execution because `playwright.cmd` reparsed the `@e1|@e2`
exclusion through CMD, causing `'e2' is not recognized` and EPIPE. The runner
now invokes `node.exe` with the installed `@playwright/test/cli.js`; the
database-free retained `--list` regression reports exactly 30 tests. Full
aggregate closure remains pending.
The next retained attempt exposed a second orchestration defect before browser
execution: DPAPI restoration intentionally provides secrets and identities, but
the non-secret `AUTH_SESSION_SECURITY_ENABLED` and
`MFA_AUTHENTICATION_ENABLED` flags were previously assigned only inside the
launcher child. Standalone `test-all.cmd` therefore failed its parent
authentication preflight with a missing-setting error. `run-e2e.ps1` now
establishes those flags after restore in the isolated parent, rejects inherited
conflicting values, reports all missing required setting names without values,
and restores the caller environment. The focused safety contract passes;
PowerShell parsing, Python compilation, 963-test collection, migration hashes
22/22, direct-Node retained `--list` (30 tests) and diff checks pass locally.
The same safety module also contained an obsolete `candidateAccessToken`
source expectation after the E2 worker-memory session helper was introduced;
it now asserts `authenticatedRequestHeaders(candidateSession)`, preserving the
authenticated 403 isolation contract without requiring token persistence.
No browser, PostgreSQL or aggregate runtime result is inferred from these
checks.
The latest aggregate attempt (37 failures) was traced to a shared execution
profile leak: browser MFA/session flags were inherited by backend pytest,
causing authorized fixtures to receive 401/403 and default-MFA assertions to
observe `true`. The runner now clears only those two non-secret flags in an
explicit backend profile before pytest; a fresh-process
`-ValidateBackendProfile` probe passes. Three stale runner contracts were
aligned with the current diagnostic allowlist, diagnostic-mode expression and
E1-inclusive profile. These are local database-independent corrections only;
the owner must retain the next aggregate's actual 963-test, guard, hash,
browser and cleanup markers.
The latest source audit also corrected `EmployerJobs` success-state ordering:
the private-draft notice is now applied after the authoritative workspace
reload instead of being cleared by that reload. The browser case validates the
201 response schema, persisted draft ID/content/skills, private status after
reload and candidate listing absence; diagnostics remain sanitized and
opt-in. Browser runtime is still owner-only.
The E1 runner preserves and rebinds this unique database identity after the
DPAPI E2E restore, so the guard and launcher cannot diverge onto the retained
R13 database. Before database creation, the wrapper now sets the same
process-scoped development/MFA boundary as retained R13 provisioning and runs
the fresh-process `scripts/e1_provisioning_preflight.py`; the preflight reports
all missing setting names together and proves application settings initialize
with MFA enabled without opening a connection. This corrects the owner failure
where direct E1 provisioning reached `start_totp_enrollment` with
`MFA_AUTHENTICATION_ENABLED` unset. No DPAPI value is regenerated or printed.
The latest runtime diagnosis found two additional integration defects. The
runner and launcher now clear only the three dynamic E1 database bindings while
restoring the retained DPAPI scope, fail closed on a nonzero vault exit, and
rebind the exact unique database before imports. The isolated authentication
namespace now admits that identity only for the explicit E1 profile while
retaining the fixed R7/R13 identity contract. Automated E1 startup sets
`SJSG_DEV_NO_BROWSER=1`, so no interactive browser is opened. The subsequent
E1 browser failure was a frontend state handoff defect: catalog selection
generated a new roadmap, then `refreshTarget()` correctly invalidated the old
stored plan, but `RoleCatalog` discarded the new response before navigating to
`/roadmap`. It now persists the generated roadmap after server reconciliation.
The E1 runner also executes all four catalog scenarios in one focused run so a
single assertion cannot hide later independent failures. Local frontend,
contract, collection, compilation and migration checks pass; owner runtime
confirmation remains required and no authentication, vault or browser PASS is
inferred from local checks.

```cmd
cd /d C:\Users\rsrag\PycharmProjects\smart-job-skill-gap-analyzer && powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $code=0; foreach($name in 'TEST_DATABASE_URL','ALLOW_DISPOSABLE_DATABASE_RESET','SJSG_BROWSER_FIXTURE_DATABASE_URL','PAYMENT_WEBHOOK_SIGNING_KEY','PAYMENT_WEBHOOK_OFFLINE_ENABLED','PAYMENT_WEBHOOK_SIGNING_KEY_ID','PAYMENT_PROVIDER','RAZORPAY_TEST_MODE_ENABLED','RAZORPAY_KEY_ID','RAZORPAY_KEY_SECRET','RAZORPAY_WEBHOOK_SECRET','RAZORPAY_PLAN_MAP'){Remove-Item ('Env:'+$name) -ErrorAction SilentlyContinue}; try { & '.\stop-dev.cmd'; if($LASTEXITCODE -ne 0){throw 'launcher shutdown failed before focused gate'}; & '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if($LASTEXITCODE -ne 0){throw 'DPAPI restore failed'}; & '.\.venv\Scripts\python.exe' -m pytest --noconftest -q 'tests\test_r13_razorpay_adapter.py'; if($LASTEXITCODE -ne 0){throw 'E3 Razorpay contract gate failed'}; Write-Output 'e3_razorpay_contracts=PASS'; if([string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_URL) -or [string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_NAME)){throw 'Missing guarded disposable pytest database environment'}; $env:SJSG_E2E_FIXTURE_PROFILE='R13'; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME+'@127.0.0.1:55432'; Write-Output 'r14_recruitment_clock_expected_tests=43'; & '.\.venv\Scripts\python.exe' '.\scripts\pytest_database_guard.py'; if($LASTEXITCODE -ne 0){throw 'pytest database guard failed'}; & '.\.venv\Scripts\python.exe' '.\scripts\verify_migration_hashes.py'; if($LASTEXITCODE -ne 0){throw 'migration hash verification failed'}; & '.\.venv\Scripts\python.exe' -m pytest -q 'tests\test_employer_recruitment_workspace.py' 'tests\test_mfa_step_up.py' 'tests\test_backend_session_security.py' 'tests\test_organization_authorization.py'; $code=$LASTEXITCODE; if($code -ne 0){throw 'recruitment/session focused regression failed'}; Remove-Item Env:TEST_DATABASE_URL,Env:ALLOW_DISPOSABLE_DATABASE_RESET -ErrorAction SilentlyContinue; & '.\test-all.cmd'; $code=$LASTEXITCODE; if($code -ne 0){throw 'full guarded aggregate failed'} } catch { if($code -eq 0){$code=1}; Write-Error ('r14_backend_or_aggregate=FAIL; reason='+$_.Exception.Message) } finally { Remove-Item Env:TEST_DATABASE_URL,Env:ALLOW_DISPOSABLE_DATABASE_RESET,Env:SJSG_BROWSER_FIXTURE_DATABASE_URL,Env:PAYMENT_WEBHOOK_SIGNING_KEY,Env:PAYMENT_WEBHOOK_OFFLINE_ENABLED,Env:PAYMENT_WEBHOOK_SIGNING_KEY_ID,Env:PAYMENT_PROVIDER,Env:RAZORPAY_TEST_MODE_ENABLED,Env:RAZORPAY_KEY_ID,Env:RAZORPAY_KEY_SECRET,Env:RAZORPAY_WEBHOOK_SECRET,Env:RAZORPAY_PLAN_MAP -ErrorAction SilentlyContinue; & '.\stop-dev.cmd' | Out-Null; if($LASTEXITCODE -ne 0){$code=1; Write-Error 'launcher shutdown failed during cleanup'} }; exit $code"
```

`test-all.cmd` now runs a database-free fresh-process backend-profile probe
before the expensive guarded aggregate and stops on a nonzero result.
Recorded focused markers are E1 browser 4/4, E2 browser 2/2, catalog contracts
17 passed, authenticated candidate HTTP 403, exact cleanup PASS, retained R13
migration-21 verification PASS and launcher restart/shutdown PASS. This command
must now emit the retained `test-all.cmd` markers: disposable pytest database
guard PASS, `immutable_migration_hashes` 22/22, the complete backend aggregate,
exactly 30 retained-browser passes and final launcher shutdown PASS. The owner
must retain emitted guard/hash markers and the final exit code; none are
inferred here. E1/E2 focused evidence remains PASS, while formal aggregate
closure is pending.

The current E2 runtime failures have confirmed source-level causes. Unique E1
provisioning enrolls fresh employer/admin factors and IDs, but the wrapper was
discarding its private handoff before each browser child restored retained
DPAPI values. The handoff is now database-bound, retained only for this
process-scoped run, imported after DPAPI restoration and removed by wrapper
cleanup; generated MFA material is never printed or persisted to the vault.
The candidate cross-tenant probe also lacked the frontend's in-memory bearer
token because `Page.request` does not inherit the Axios access token. The
worker fixture now exposes that token only in test memory, the request sends an
explicit bearer header, and the test proves an authenticated HTTP 403 without
logging a response body. MFA failures include only bounded role/status/route
diagnostics. Local parsing, compilation, lint/build, catalog contracts and
migration hashes remain passing; E2 browser runtime is still owner-only.

E1 implementation is complete: source-specific catalog provenance, bounded
imports and the four browser scenarios are in place. E2 employer role drafting
is implemented without a migration 23: the existing immutable revision JSON
stores source/version keys, reviewed required/preferred catalog relations and
bounded custom skills. `POST /organizations/{organization_id}/job-draft-suggestions`
is organization-authorized, recent-TOTP/CSRF protected and returns a
deterministic editable description; ordinary drafts and publication workflows
remain backward compatible. Local E2 contracts are included in the catalog
contract module. Runtime E2 browser acceptance still requires a separately
provisioned employer-plus-catalog disposable fixture and is not claimed here.

Latest browser diagnosis and correction: Career GPS intentionally renders the
selected occupation in an accessible `Active target` summary rather than a
literal `Target:` label. That summary is now a labelled section, and the E1
selection case captures the catalog card's exact occupation and verifies it
after target persistence and roadmap generation. The catalog error case now
scopes its alert to the `Role catalog` region (preserving the global email
verification disclosure), clicks the real Retry action, and verifies empty then
populated recovery responses. Local lint, build, E2E TypeScript, 14 catalog
contracts, the E1 profile contract, four-test collection, compilation,
PowerShell parsing, migration hashes 22/22 and diff checks pass. Browser runtime
remains owner-only; E1 is still OPEN.

The latest E1 runtime reached the final accessibility and error assertions.
Career GPS had twelve unnamed determinate MUI indicators (readiness score,
readiness components, learning completion and career-path scores); each now
has a metric-specific accessible name including its percentage. Catalog HTTP
503 handling was also leaking Axios's raw `Request failed with status code`
text. `catalogErrorMessage` now maps cancellation, authentication, not-found,
conflict, validation, server and network failures to bounded safe copy while
preserving Retry for both catalog loading and target selection. The E1 scenario
asserts the sanitized 503 message, metric-specific Career GPS progress names,
and the complete empty-to-populated recovery. Local frontend gates and
collection pass; owner browser runtime is still required.

The latest owner run reached all infrastructure gates but three authenticated
E1 scenarios failed in the shared login helper before password submission.
`Login` now exposes a process-safe bootstrap marker, and `loginThroughUi`
waits for that marker plus accessible email/password visibility, enabled state
and editability. Failures emit sanitized route, document/bootstrap, allowlisted
request, frontend-error and elapsed-time diagnostics only. Local frontend
gates, contracts, compilation, PowerShell parsing, migration hashes 22/22 and
four-test collection pass. E1 remains OPEN pending actual owner browser
runtime.

## Historical inline owner command (superseded by `scripts/e1_final_acceptance.ps1`)

```cmd
cd /d C:\Users\rsrag\PycharmProjects\smart-job-skill-gap-analyzer && powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $code=1; $dbName='sjsg_e2e_catalog_'+[guid]::NewGuid().ToString('N'); $dbUrl='postgresql+psycopg2://sjsg_test@127.0.0.1:55432/'+$dbName; $handoff=Join-Path $env:TEMP ('sjsg-e1-handoff-'+[guid]::NewGuid().ToString('N')+'.json'); try { foreach($n in 'TEST_DATABASE_URL','ALLOW_DISPOSABLE_DATABASE_RESET','SJSG_E2E_CATALOG_APPROVAL'){Remove-Item ('Env:'+ $n) -ErrorAction SilentlyContinue}; & '.\stop-dev.cmd'; if($LASTEXITCODE -ne 0){throw 'stop-dev failed'}; & '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if($LASTEXITCODE -ne 0){throw 'DPAPI restore failed'}; $env:SJSG_E2E_DATABASE_NAME=$dbName; $env:SJSG_E2E_DATABASE_URL=$dbUrl; $env:DATABASE_URL=$dbUrl; & '.\.venv\Scripts\python.exe' '.\scripts\provision_isolated_e2e.py' databases; if($LASTEXITCODE -ne 0){throw 'current-schema disposable setup failed'}; & '.\.venv\Scripts\python.exe' '.\scripts\provision_isolated_e2e.py' provision --handoff $handoff; if($LASTEXITCODE -ne 0){throw 'synthetic account provisioning failed'}; Remove-Item -LiteralPath $handoff -Force -ErrorAction SilentlyContinue; $env:SJSG_E2E_CATALOG_APPROVAL='IMPORT-sjsg_e2e_catalog-role-skill'; & '.\.venv\Scripts\python.exe' '.\scripts\provision_catalog_browser_fixture.py'; if($LASTEXITCODE -ne 0){throw 'E1 catalog fixture import failed'}; & '.\.venv\Scripts\python.exe' '.\scripts\provision_catalog_browser_fixture.py' --verify; if($LASTEXITCODE -ne 0){throw 'E1 catalog fixture verification failed'}; & '.\scripts\run-e2e.ps1' -Fixture E1 -Suite Full -TestFile e1-role-skill-catalog.spec.ts; if($LASTEXITCODE -ne 0){throw 'E1 catalog browser acceptance failed'}; & '.\stop-dev.cmd'; if($LASTEXITCODE -ne 0){throw 'launcher shutdown before cleanup failed'}; $env:SJSG_E2E_CATALOG_APPROVAL='CLEANUP-sjsg_e2e_catalog'; & '.\.venv\Scripts\python.exe' '.\scripts\provision_catalog_browser_fixture.py' --cleanup; if($LASTEXITCODE -ne 0){throw 'E1 disposable cleanup failed'}; Remove-Item Env:SJSG_E2E_DATABASE_NAME,Env:SJSG_E2E_DATABASE_URL,Env:DATABASE_URL,Env:SJSG_E2E_CATALOG_APPROVAL -ErrorAction SilentlyContinue; $env:SJSG_E2E_FIXTURE_PROFILE='R13'; & '.\test-all.cmd'; if($LASTEXITCODE -ne 0){throw 'R13 retained compatibility aggregate failed'}; $code=0 } catch { [Console]::Error.WriteLine('E1 compatibility acceptance blocked: '+$_.Exception.Message) } finally { Remove-Item -LiteralPath $handoff -Force -ErrorAction SilentlyContinue; & '.\stop-dev.cmd' | Out-Null; if($env:SJSG_E2E_DATABASE_NAME -match '^sjsg_e2e_catalog_[a-z0-9]+$'){ $env:SJSG_E2E_CATALOG_APPROVAL='CLEANUP-sjsg_e2e_catalog'; & '.\.venv\Scripts\python.exe' '.\scripts\provision_catalog_browser_fixture.py' --cleanup | Out-Null }; Remove-Item Env:SJSG_E2E_DATABASE_NAME,Env:SJSG_E2E_DATABASE_URL,Env:DATABASE_URL,Env:SJSG_E2E_CATALOG_APPROVAL -ErrorAction SilentlyContinue }; exit $code"
```

Expected markers are `database_guard=PASS` with current migration 22 for the
unique catalog database, `e1_catalog_fixture=PASS ... replay_idempotent=true`,
`e1_catalog_fixture_verify=PASS`, four E1 browser passes, exact cleanup PASS,
then the existing R13 `test-all.cmd` database guard, `immutable_migration_hashes`
22/22, 949 backend passes, 30 retained-fixture browser passes and launcher
shutdown PASS. The owner must retain actual emitted guard/hash markers; none
are inferred here. E1 remains **OPEN** until this command passes.

## Historical owner action - guarded ESCO/O*NET archive import (completed; superseded 2026-12-24)

R14-A, R14-B, R14-C and aggregate R14 remain CLOSED/PASS on owner-confirmed
evidence: 929 passed, 16 warnings in 2040.34 seconds; full browser workflow
PASS; `r14b_c_disposable_acceptance=PASS`; and all preceding guarded phases
succeeded. The role/skill catalog foundation is now locally implemented as
migration 22 (`20261225_01_role_skill_catalog`, SHA-256
`7ad9ea255249f5b6ab1bc6d2c9934a7db45c28d0e96989713be490ae2e509224`), with
all 21 predecessors unchanged. ESCO v1.2.1 and O*NET 31.1 are importable after
checksum/licence verification. Indian NCO-2015, NOS, NCVET/NQR KaushalVerse
and NCS are reference-only profiles until redistribution permission is
verified; their official links and source-specific identities are documented.
The owner-authorized archives in `D:\project` passed read-only checksum and
schema conversion; no PostgreSQL record has been imported in this checkout.
ESCO v1.2.1 is
`D:\project\ESCO dataset - v1.2.1 - classification - en - csv.zip` with
SHA-256 `f9761b0b52be1828b38a3e5e0ae59a93a7b0ce358bc800f52f57a8b002adeb3e`;
O*NET 31.1 is `D:\project\db_31_1_csv.zip` with SHA-256
`34cc83255d3b112094f404470b2b122dee955261c56fed4a5fc7271ec3edb9cf`.
Read-only conversion counts are ESCO 3,039 occupations, 13,939 skills and
126,051 relationships (package SHA-256
`bd7ae2939ae7c94d2bb3f24bf2a5243d8787c77336e50b41f364b946df4b6f79`) and
O*NET 1,016 occupations, 254 skills and 121,884 relationships (package
SHA-256 `f93e215cf0a3301341d91cefecd46d6e20149ea4797b30b8941841382ce63b4d`).

The command below fails closed if any metadata is missing, restores only the
approved disposable environment, verifies migration 22/22, converts and
checksums the archive without network or database access, runs the pure
catalog contracts, performs the guarded transactional import, and cleans the
temporary package and process-scoped values. It never targets the retained
browser fixture or the main database. Hosted CI, staging/security review,
vulnerability/license scans and production authorization remain external
release gates; the unguarded SessionLocal incident remains UNCONFIRMED.

The current action imports both approved archives one at a time into the
guarded disposable database. It binds exact source metadata, verifies each
archive checksum, retains archive/package provenance, and cleans every package
and process-scoped variable even on failure. The ESCO ZIP has no embedded
licence member; the command therefore supplies the reviewed official licence
and attribution strings explicitly.

```cmd
cd /d C:\Users\rsrag\PycharmProjects\smart-job-skill-gap-analyzer && powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $code=0; $packages=@(); try { foreach($name in 'TEST_DATABASE_URL','ALLOW_DISPOSABLE_DATABASE_RESET','SJSG_ROLE_CATALOG_ARCHIVE','SJSG_ROLE_CATALOG_ARCHIVE_SHA256','SJSG_ROLE_CATALOG_SOURCE_URI','SJSG_ROLE_CATALOG_LICENSE','SJSG_ROLE_CATALOG_ATTRIBUTION','SJSG_ROLE_CATALOG_SOURCE_KEY','SJSG_ROLE_CATALOG_SOURCE_VERSION'){Remove-Item ('Env:'+ $name) -ErrorAction SilentlyContinue}; & '.\stop-dev.cmd'; if($LASTEXITCODE -ne 0){throw 'stop-dev failed'}; & '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if($LASTEXITCODE -ne 0){throw 'DPAPI restore failed'}; $required=@('SJSG_PYTEST_DATABASE_URL','SJSG_PYTEST_DATABASE_NAME'); $missing=@($required | Where-Object { [string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($_,'Process')) }); if($missing.Count -gt 0){throw ('missing guarded disposable database environment: '+($missing -join ','))}; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME+'@127.0.0.1:55432'; & '.\.venv\Scripts\python.exe' scripts\pytest_database_guard.py; if($LASTEXITCODE -ne 0){throw 'pytest database guard failed'}; & '.\.venv\Scripts\python.exe' scripts\verify_migration_hashes.py; if($LASTEXITCODE -ne 0){throw 'migration hash verification failed'}; & '.\.venv\Scripts\python.exe' -m pytest -q --r14-catalog-contracts -m r14_catalog_contract tests\test_r14_role_skill_catalog.py; if($LASTEXITCODE -ne 0){throw 'catalog contracts failed'}; $sources=@(@{Path='D:\project\ESCO dataset - v1.2.1 - classification - en - csv.zip';Key='esco';Version='1.2.1';Sha='f9761b0b52be1828b38a3e5e0ae59a93a7b0ce358bc800f52f57a8b002adeb3e';Uri='https://esco.ec.europa.eu/en/use-esco/download';License='European Commission ESCO reuse policy';Attribution='European Commission ESCO v1.2.1'},@{Path='D:\project\db_31_1_csv.zip';Key='onet';Version='31.1';Sha='34cc83255d3b112094f404470b2b122dee955261c56fed4a5fc7271ec3edb9cf';Uri='https://www.onetcenter.org/db_releases.html';License='O*NET Database 31.1 stated Creative Commons terms';Attribution='U.S. Department of Labor O*NET 31.1'}); foreach($source in $sources){if(-not (Test-Path -LiteralPath $source.Path -PathType Leaf)){throw ('catalog archive path is unavailable: '+$source.Key)}; $env:SJSG_ROLE_CATALOG_ARCHIVE=$source.Path; $env:SJSG_ROLE_CATALOG_ARCHIVE_SHA256=$source.Sha; $env:SJSG_ROLE_CATALOG_SOURCE_URI=$source.Uri; $env:SJSG_ROLE_CATALOG_LICENSE=$source.License; $env:SJSG_ROLE_CATALOG_ATTRIBUTION=$source.Attribution; $env:SJSG_ROLE_CATALOG_SOURCE_KEY=$source.Key; $env:SJSG_ROLE_CATALOG_SOURCE_VERSION=$source.Version; $package=Join-Path $env:TEMP ('sjsg-catalog-'+$source.Key+'-'+[guid]::NewGuid().ToString('N')+'.json'); $packages+=$package; & '.\.venv\Scripts\python.exe' -m scripts.prepare_role_skill_catalog $source.Path --source-key $source.Key --expected-archive-sha256 $source.Sha --output $package; if($LASTEXITCODE -ne 0){throw ('catalog archive preparation failed: '+$source.Key)}; $packageSha=(Get-FileHash -Algorithm SHA256 -LiteralPath $package).Hash.ToLowerInvariant(); & '.\.venv\Scripts\python.exe' -m scripts.import_role_skill_catalog $package --source-key $source.Key --source-version $source.Version --source-uri $source.Uri --license-name $source.License --attribution $source.Attribution --source-sha256 $packageSha --archive-sha256 $source.Sha; if($LASTEXITCODE -ne 0){throw ('guarded catalog import failed: '+$source.Key)}}; & '.\.venv\Scripts\python.exe' -m pytest -q tests\test_r14_role_skill_catalog_postgres.py; if($LASTEXITCODE -ne 0){throw 'catalog PostgreSQL regression failed'}; Write-Output 'r14_catalog_acceptance=PASS sources=esco,onet' } catch { $code=1; [Console]::Error.WriteLine('r14_catalog_acceptance=FAIL; reason='+$_.Exception.Message) } finally { foreach($package in $packages){Remove-Item -LiteralPath $package -Force -ErrorAction SilentlyContinue}; Remove-Item Env:TEST_DATABASE_URL,Env:ALLOW_DISPOSABLE_DATABASE_RESET,Env:SJSG_ROLE_CATALOG_ARCHIVE,Env:SJSG_ROLE_CATALOG_ARCHIVE_SHA256,Env:SJSG_ROLE_CATALOG_SOURCE_URI,Env:SJSG_ROLE_CATALOG_LICENSE,Env:SJSG_ROLE_CATALOG_ATTRIBUTION,Env:SJSG_ROLE_CATALOG_SOURCE_KEY,Env:SJSG_ROLE_CATALOG_SOURCE_VERSION -ErrorAction SilentlyContinue; & '.\stop-dev.cmd' | Out-Null; if($LASTEXITCODE -ne 0){$code=1; [Console]::Error.WriteLine('r14_catalog_launcher_shutdown=FAIL')} }; exit $code"
```

Expected markers for the current archive-bound command are
`immutable_migration_hashes=PASS 22/22`, twelve catalog contracts, two
`catalog_archive_prepare=PASS` lines with the checksums above, two
`catalog_import=PASS` lines, one guarded PostgreSQL catalog regression and
`r14_catalog_acceptance=PASS sources=esco,onet`. The owner manifest should
collect 944 tests after the twelve archive/catalog contracts and three
PostgreSQL regressions; collection is a manifest check, not runtime evidence.

The previous one-archive command is retained below as historical evidence and
is superseded by the two-archive command above.

```cmd
cd /d C:\Users\rsrag\PycharmProjects\smart-job-skill-gap-analyzer && powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $code=0; $package=$null; try { foreach($name in 'TEST_DATABASE_URL','ALLOW_DISPOSABLE_DATABASE_RESET'){Remove-Item ('Env:'+ $name) -ErrorAction SilentlyContinue}; & '.\stop-dev.cmd'; if($LASTEXITCODE -ne 0){throw 'stop-dev failed'}; & '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if($LASTEXITCODE -ne 0){throw 'DPAPI restore failed'}; $required=@('SJSG_PYTEST_DATABASE_URL','SJSG_PYTEST_DATABASE_NAME','SJSG_ROLE_CATALOG_ARCHIVE','SJSG_ROLE_CATALOG_ARCHIVE_SHA256','SJSG_ROLE_CATALOG_SOURCE_URI','SJSG_ROLE_CATALOG_LICENSE','SJSG_ROLE_CATALOG_ATTRIBUTION','SJSG_ROLE_CATALOG_SOURCE_KEY','SJSG_ROLE_CATALOG_SOURCE_VERSION'); $missing=@($required | Where-Object { [string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($_,'Process')) }); if($missing.Count -gt 0){throw ('missing catalog environment: '+($missing -join ','))}; if($env:SJSG_ROLE_CATALOG_SOURCE_KEY -notin @('esco','onet')){throw 'only ESCO or O*NET archives may be imported'}; if(-not (Test-Path -LiteralPath $env:SJSG_ROLE_CATALOG_ARCHIVE -PathType Leaf)){throw 'catalog archive path is unavailable'}; $package=Join-Path $env:TEMP ('sjsg-catalog-'+[guid]::NewGuid().ToString('N')+'.json'); & '.\.venv\Scripts\python.exe' -m scripts.prepare_role_skill_catalog $env:SJSG_ROLE_CATALOG_ARCHIVE --source-key $env:SJSG_ROLE_CATALOG_SOURCE_KEY --expected-archive-sha256 $env:SJSG_ROLE_CATALOG_ARCHIVE_SHA256 --output $package; if($LASTEXITCODE -ne 0){throw 'catalog archive preparation failed'}; $packageSha=(Get-FileHash -Algorithm SHA256 -LiteralPath $package).Hash.ToLowerInvariant(); & '.\.venv\Scripts\python.exe' scripts\pytest_database_guard.py; if($LASTEXITCODE -ne 0){throw 'pytest database guard failed'}; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME+'@127.0.0.1:55432'; & '.\.venv\Scripts\python.exe' scripts\verify_migration_hashes.py; if($LASTEXITCODE -ne 0){throw 'migration hash verification failed'}; & '.\.venv\Scripts\python.exe' -m pytest -q --r14-catalog-contracts -m r14_catalog_contract tests\test_r14_role_skill_catalog.py; if($LASTEXITCODE -ne 0){throw 'catalog contracts failed'}; & '.\.venv\Scripts\python.exe' -m scripts.import_role_skill_catalog $package --source-key $env:SJSG_ROLE_CATALOG_SOURCE_KEY --source-version $env:SJSG_ROLE_CATALOG_SOURCE_VERSION --source-uri $env:SJSG_ROLE_CATALOG_SOURCE_URI --license-name $env:SJSG_ROLE_CATALOG_LICENSE --attribution $env:SJSG_ROLE_CATALOG_ATTRIBUTION --source-sha256 $packageSha --archive-sha256 $env:SJSG_ROLE_CATALOG_ARCHIVE_SHA256; if($LASTEXITCODE -ne 0){throw 'guarded catalog import failed'}; & '.\.venv\Scripts\python.exe' -m pytest -q tests\test_r14_role_skill_catalog_postgres.py; if($LASTEXITCODE -ne 0){throw 'catalog PostgreSQL regression failed'}; Write-Output 'r14_catalog_acceptance=PASS' } catch { $code=1; [Console]::Error.WriteLine('r14_catalog_acceptance=FAIL; reason='+$_.Exception.Message) } finally { if($package){Remove-Item -LiteralPath $package -Force -ErrorAction SilentlyContinue}; Remove-Item Env:TEST_DATABASE_URL,Env:ALLOW_DISPOSABLE_DATABASE_RESET,Env:SJSG_ROLE_CATALOG_ARCHIVE,Env:SJSG_ROLE_CATALOG_ARCHIVE_SHA256,Env:SJSG_ROLE_CATALOG_SOURCE_URI,Env:SJSG_ROLE_CATALOG_LICENSE,Env:SJSG_ROLE_CATALOG_ATTRIBUTION,Env:SJSG_ROLE_CATALOG_SOURCE_KEY,Env:SJSG_ROLE_CATALOG_SOURCE_VERSION -ErrorAction SilentlyContinue; & '.\stop-dev.cmd' | Out-Null; if($LASTEXITCODE -ne 0){$code=1; [Console]::Error.WriteLine('r14_catalog_launcher_shutdown=FAIL')} }; exit $code"
```

Historical expected markers for the superseded one-archive command were
`immutable_migration_hashes=PASS 22/22`, `10 passed` and a 940-test manifest;
they are retained only for audit history and are not the current acceptance
criteria.

The previous package-path command is retained below as historical evidence and
is superseded by the archive-bound command above.

```cmd
cd /d C:\Users\rsrag\PycharmProjects\smart-job-skill-gap-analyzer && powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $code=0; try { & '.\stop-dev.cmd'; if($LASTEXITCODE -ne 0){throw 'stop-dev failed'}; & '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if($LASTEXITCODE -ne 0){throw 'DPAPI restore failed'}; $required=@('SJSG_PYTEST_DATABASE_URL','SJSG_PYTEST_DATABASE_NAME','SJSG_ROLE_CATALOG_PACKAGE','SJSG_ROLE_CATALOG_SHA256','SJSG_ROLE_CATALOG_SOURCE_URI','SJSG_ROLE_CATALOG_LICENSE','SJSG_ROLE_CATALOG_ATTRIBUTION','SJSG_ROLE_CATALOG_SOURCE_KEY','SJSG_ROLE_CATALOG_SOURCE_VERSION'); $missing=@($required | Where-Object { [string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($_,'Process')) }); if($missing.Count -gt 0){throw ('missing catalog environment: '+($missing -join ','))}; if(-not (Test-Path -LiteralPath $env:SJSG_ROLE_CATALOG_PACKAGE -PathType Leaf)){throw 'catalog package path is unavailable'}; & '.\.venv\Scripts\python.exe' scripts\pytest_database_guard.py; if($LASTEXITCODE -ne 0){throw 'pytest database guard failed'}; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME+'@127.0.0.1:55432'; & '.\.venv\Scripts\python.exe' scripts\verify_migration_hashes.py; if($LASTEXITCODE -ne 0){throw 'migration hash verification failed'}; & '.\.venv\Scripts\python.exe' -m pytest -q --r14-catalog-contracts -m r14_catalog_contract tests\test_r14_role_skill_catalog.py; if($LASTEXITCODE -ne 0){throw 'catalog pure contracts failed'}; & '.\.venv\Scripts\python.exe' scripts\import_role_skill_catalog.py $env:SJSG_ROLE_CATALOG_PACKAGE --source-key $env:SJSG_ROLE_CATALOG_SOURCE_KEY --source-version $env:SJSG_ROLE_CATALOG_SOURCE_VERSION --source-uri $env:SJSG_ROLE_CATALOG_SOURCE_URI --license-name $env:SJSG_ROLE_CATALOG_LICENSE --attribution $env:SJSG_ROLE_CATALOG_ATTRIBUTION --source-sha256 $env:SJSG_ROLE_CATALOG_SHA256; if($LASTEXITCODE -ne 0){throw 'guarded catalog import failed'}; & '.\.venv\Scripts\python.exe' -m pytest -q tests\test_r14_role_skill_catalog_postgres.py; if($LASTEXITCODE -ne 0){throw 'catalog PostgreSQL regression failed'}; Write-Output 'r14_catalog_acceptance=PASS' } catch { $code=1; [Console]::Error.WriteLine('r14_catalog_acceptance=FAIL; reason='+$_.Exception.Message) } finally { Remove-Item Env:TEST_DATABASE_URL,Env:ALLOW_DISPOSABLE_DATABASE_RESET,Env:SJSG_ROLE_CATALOG_PACKAGE,Env:SJSG_ROLE_CATALOG_SHA256,Env:SJSG_ROLE_CATALOG_SOURCE_URI,Env:SJSG_ROLE_CATALOG_LICENSE,Env:SJSG_ROLE_CATALOG_ATTRIBUTION,Env:SJSG_ROLE_CATALOG_SOURCE_KEY,Env:SJSG_ROLE_CATALOG_SOURCE_VERSION -ErrorAction SilentlyContinue; & '.\stop-dev.cmd' | Out-Null; if($LASTEXITCODE -ne 0){$code=1; [Console]::Error.WriteLine('r14_catalog_launcher_shutdown=FAIL')} }; exit $code"
```

## Historical owner action — R14 acceptance command (superseded by PASS)

The command below is retained for audit history only and must not be rerun as
the current action.

```cmd
cd /d C:\Users\rsrag\PycharmProjects\smart-job-skill-gap-analyzer && powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $code=0; try { foreach($name in 'TEST_DATABASE_URL','ALLOW_DISPOSABLE_DATABASE_RESET','SJSG_BROWSER_FIXTURE_DATABASE_URL','PAYMENT_WEBHOOK_SIGNING_KEY','PAYMENT_WEBHOOK_OFFLINE_ENABLED','PAYMENT_WEBHOOK_SIGNING_KEY_ID'){Remove-Item ('Env:'+ $name) -ErrorAction SilentlyContinue}; & '.\stop-dev.cmd'; if($LASTEXITCODE -ne 0){throw 'stop-dev failed'}; & '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if($LASTEXITCODE -ne 0){throw 'DPAPI restore failed'}; if([string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_URL) -or [string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_NAME)){throw 'missing guarded disposable database environment'}; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME+'@127.0.0.1:55432'; & '.\.venv\Scripts\python.exe' scripts\verify_migration_hashes.py; if($LASTEXITCODE -ne 0){throw 'migration hashes failed'}; & '.\.venv\Scripts\python.exe' -m pytest -q --r14a-contracts -m r14a_contract tests\test_r14a_production_readiness.py; if($LASTEXITCODE -ne 0){throw 'R14-A contracts failed'}; & '.\.venv\Scripts\python.exe' -m pytest -q --r14b-contracts -m r14b_contract tests\test_r14b_production_readiness.py; if($LASTEXITCODE -ne 0){throw 'R14-B contracts failed'}; & '.\scripts\r14b_worker_acceptance.ps1'; if($LASTEXITCODE -ne 0){throw 'worker process acceptance failed'}; Remove-Item Env:TEST_DATABASE_URL,Env:ALLOW_DISPOSABLE_DATABASE_RESET,Env:SJSG_BROWSER_FIXTURE_DATABASE_URL -ErrorAction SilentlyContinue; $env:SJSG_E2E_FIXTURE_PROFILE='R13'; & '.\test-all.cmd'; if($LASTEXITCODE -ne 0){throw 'R14 disposable browser/backend aggregate failed'}; Write-Output 'r14b_c_disposable_acceptance=PASS' } catch { $code=1; [Console]::Error.WriteLine('r14b_c_disposable_acceptance=FAIL; reason='+$_.Exception.Message) } finally { Remove-Item Env:TEST_DATABASE_URL,Env:ALLOW_DISPOSABLE_DATABASE_RESET,Env:SJSG_BROWSER_FIXTURE_DATABASE_URL -ErrorAction SilentlyContinue; & '.\stop-dev.cmd' | Out-Null; if($LASTEXITCODE -ne 0){$code=1; [Console]::Error.WriteLine('r14b_c_launcher_shutdown=FAIL')} }; exit $code"
```

Historical expected markers for the superseded package-path command were
`immutable_migration_hashes=PASS 22/22`, `10 passed` and a 940-test manifest;
the historical R14-A/R14-B markers remain below,
`r14b_worker_process_task=PASS`,
`r14b_worker_process=PASS`, the established
R13 browser and full-backend summaries, and `r14b_c_disposable_acceptance=PASS`.
The pre-catalog owner baseline was **929 tests**; collection is a manifest
check only, and the post-catalog aggregate remains the required runtime
evidence.
The owner must report the disposable database guard marker from `test-all.cmd`;
it is not inferred here. The probe retains immutable terminal evidence in the
dedicated pytest database; `test-all.cmd` subsequently resets only that exact
guarded disposable schema before its backend aggregate. A failed probe never
performs broad cleanup, and a repeated probe retires only prior active rows
with aggregate type `r14_probe`.

## Historical owner action — run consolidated R14-B/C disposable acceptance (superseded, 2026-12-24)

R14-A is CLOSED/PASS. Owner-confirmed R14-B evidence already includes 11
focused contracts, 22 PostgreSQL durable-task compatibility tests, disposable
guard PASS, migration integrity 21/21 PASS, dependency inventory PASS and
frontend lint/build/E2E TypeScript PASS. The command below adds the typed
worker-process registry, R14-C release gate, database-independent contracts and
one disposable full backend aggregate. It never targets the main database or
retained browser fixture. Set `SJSG_R14C_APPROVAL_TOKEN` to the separately
approved process token; it is never printed.

The worker acceptance wrapper invokes the probe as
`python -m scripts.r14b_worker_probe` from the repository root. This fixes the
direct-script `No module named 'app'` failure without a global `PYTHONPATH`.
The prior owner identity failure was caused by validating the disposable URL
in a separate process without binding the application `DATABASE_URL`; an
inherited development/browser URL could therefore be used by `SessionLocal`.
The wrapper now requires the exact stored pytest URL, binds it only after the
read-only guard passes, restores the prior URL, and the probe rejects any
conflicting stored/application URL before application import. It also checks
the live PostgreSQL server port. Local database-independent R14-B contracts
now pass **20/20**; the owner command remains required for actual PostgreSQL
worker execution, the full backend aggregate and final browser/staging gates.
The owner did not provide the unexpected identity or mutation evidence, so
that incident remains **UNCONFIRMED** rather than being treated as harmless.

```cmd
cd /d C:\Users\rsrag\PycharmProjects\smart-job-skill-gap-analyzer && powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $code=0; foreach($name in 'TEST_DATABASE_URL','ALLOW_DISPOSABLE_DATABASE_RESET','SJSG_BROWSER_FIXTURE_DATABASE_URL'){Remove-Item ('Env:'+ $name) -ErrorAction SilentlyContinue}; try { & '.\stop-dev.cmd'; if($LASTEXITCODE -ne 0){throw 'stop-dev failed'}; & '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if($LASTEXITCODE -ne 0){throw 'DPAPI restore failed'}; if([string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_URL) -or [string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_NAME)){throw 'missing guarded disposable database environment'}; if([string]::IsNullOrWhiteSpace($env:SJSG_R14C_APPROVAL_TOKEN)){throw 'missing R14-C approval token'}; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME+'@127.0.0.1:55432'; & '.\.venv\Scripts\python.exe' scripts\verify_migration_hashes.py; if($LASTEXITCODE -ne 0){throw 'migration hashes failed'}; & '.\.venv\Scripts\python.exe' scripts\pytest_database_guard.py; if($LASTEXITCODE -ne 0){throw 'disposable database guard failed'}; & '.\.venv\Scripts\python.exe' -m pytest -q --r14b-contracts -m r14b_contract tests\test_r14b_production_readiness.py; if($LASTEXITCODE -ne 0){throw 'R14-B contracts failed'}; & '.\.venv\Scripts\python.exe' -m pytest -q --r14c-contracts -m r14c_contract tests\test_r14c_release_readiness.py; if($LASTEXITCODE -ne 0){throw 'R14-C contracts failed'}; & '.\.venv\Scripts\python.exe' -m compileall -q app scripts tests; if($LASTEXITCODE -ne 0){throw 'Python compilation failed'}; & '.\.venv\Scripts\python.exe' scripts\dependency_audit.py; if($LASTEXITCODE -ne 0){throw 'dependency inventory failed'}; & '.\.venv\Scripts\python.exe' scripts\r14c_release_gate.py; if($LASTEXITCODE -ne 0){throw 'release gate failed'}; & '.\scripts\r14b_worker_acceptance.ps1'; if($LASTEXITCODE -ne 0){throw 'worker process acceptance failed'}; & '.\.venv\Scripts\python.exe' -m pytest -q; if($LASTEXITCODE -ne 0){throw 'full disposable backend aggregate failed'}; git diff --check; if($LASTEXITCODE -ne 0){throw 'diff validation failed'}; Write-Output 'r14b_c_disposable_acceptance=PASS' } catch { $code=1; [Console]::Error.WriteLine('r14b_c_disposable_acceptance=FAIL; reason='+$_.Exception.Message) } finally { Remove-Item Env:TEST_DATABASE_URL,Env:ALLOW_DISPOSABLE_DATABASE_RESET,Env:SJSG_BROWSER_FIXTURE_DATABASE_URL,Env:SJSG_R14C_APPROVAL_TOKEN -ErrorAction SilentlyContinue; & '.\stop-dev.cmd' | Out-Null; if($LASTEXITCODE -ne 0){$code=1; [Console]::Error.WriteLine('r14b_c_launcher_shutdown=FAIL')} }; exit $code"
```

Expected markers are `immutable_migration_hashes=PASS 21/21`, `20 passed` for
the R14-B module, `4 passed` for R14-C, `dependency_manifest=PASS`,
`release_gate_provider_activation=BLOCKED`, `r14b_worker_process_task=PASS`,
`r14b_worker_process=PASS`, the
full disposable backend summary and `r14b_c_disposable_acceptance=PASS`.
The R14-C staging/security review, hosted CI and final browser aggregate remain
separate owner gates; no result is inferred from local contracts.
Collection currently reports **925 tests**; collection is
not runtime evidence and the full disposable aggregate is intentionally left to
the owner command above.

## Historical owner action - run consolidated R14-A Compose acceptance (superseded, 2026-12-24)

The source-level readiness correction remains locally validated, but the
owner's Docker outage still reports status `0`/timeout rather than an observed
HTTP 503. This command stops the development launcher, removes only the nine
known R14-A projects by exact Compose project label, verifies migration hashes,
checks the database-independent contracts, and runs the existing consolidated
Compose rehearsal. That rehearsal builds from existing cache, performs the
bounded sequential outage probes (including DNS, DB acquisition, pool/thread,
internal/host HTTP and recovery evidence), then continues through incompatible
ledger rejection, backup/restore, tamper rejection, graceful shutdown and
label-bound cleanup. It never accesses the main database or retained fixtures.

```cmd
cd /d C:\Users\rsrag\PycharmProjects\smart-job-skill-gap-analyzer && powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $code=0; try { & '.\stop-dev.cmd'; if($LASTEXITCODE -ne 0){throw 'stop-dev failed'}; . '.\scripts\r14a_project_recovery.ps1'; $projects=@('sjsg-r14a-7c90d8356fdf','sjsg-r14a-be17e821c342','sjsg-r14a-c069a27c86f0','sjsg-r14a-32d5d535d3c5','sjsg-r14a-1dcf8c1322c6','sjsg-r14a-7da8c4aecbcc','sjsg-r14a-230aa6cd12c9','sjsg-r14a-f927be9fabbd','sjsg-r14a-diag-95c567bf932a'); foreach($project in $projects){$result=Invoke-R14AProjectRecovery -ProjectName $project; if(-not $result.Succeeded){throw ($project+': '+$result.Diagnostic)}; Write-Output ('r14a_previous_project_cleanup=PASS project='+$project+' resources='+$result.Resources)}; & '.\.venv\Scripts\python.exe' scripts\verify_migration_hashes.py; if($LASTEXITCODE -ne 0){throw 'migration hash verification failed'}; & '.\.venv\Scripts\python.exe' -m pytest -q --r14a-contracts -m r14a_contract tests\test_r14a_production_readiness.py; if($LASTEXITCODE -ne 0){throw 'R14-A contracts failed'}; & '.\scripts\r14a_compose_acceptance.ps1'; if($LASTEXITCODE -ne 0){throw 'complete R14-A Compose acceptance failed'} } catch { $code=1; [Console]::Error.WriteLine('r14a_owner=FAIL; reason='+$_.Exception.Message) } finally { & '.\stop-dev.cmd' | Out-Null; if($LASTEXITCODE -ne 0){$code=1; [Console]::Error.WriteLine('r14a_launcher_shutdown=FAIL')} }; exit $code"
```

Expected markers include nine `r14a_previous_project_cleanup=PASS` lines,
`immutable_migration_hashes=PASS 21/21`,
`r14a_native_contracts=PASS`, `r14a_recovery_contracts=PASS`,
`r14a_compose_diagnostics_contracts=PASS`,
`r14a_container_health_contracts=PASS`,
`r14a_readiness_outage_diagnostics=PASS`, followed by
`r14a_incompatible_ledger=PASS`, `r14a_backup_restore_tamper=PASS`,
`r14a_graceful_shutdown=PASS`, `r14a_compose_cleanup=PASS` and
`r14a_compose_acceptance=PASS` and
`r14a_compose_cleanup=PASS; ... remaining_project_resources=0`.

## Historical owner action - recover the failed rehearsal and rerun Docker acceptance (superseded, 2026-12-24)

The prior owner rehearsal failed while Nginx attempted to create
`/tmp/proxy_temp` on the read-only image layer. A later image validation then
showed that the server include redeclared `/tmp/client_temp` (and peers)
already owned by the base image's http-level configuration. The frontend now
reuses those inherited defaults; Compose provides bounded tmpfs-backed `/tmp`,
cache and run mounts that are UID/GID 101-owned. The root filesystem remains read-only and
the process remains non-root. Failure diagnostics now use `compose ps --all`,
exact project-labelled container inspection, exit/health states and bounded
sanitized service logs, so an exited API cannot disappear from evidence. The
native wrapper returns separate stdout/stderr plus an inspectable exit code;
recovery never re-evaluates Compose interpolation variables, never removes
images and only removes resources whose exact Compose project label matches.
Stop on any nonzero result or missing marker.

The owner then found the API exiting with code 1 because direct execution of
`scripts/deploy_bootstrap.py` hid the sibling `app` package. The entrypoint and
all repeat/incompatible bootstrap checks now use module execution, and the
rehearsal performs a database-free image preflight before starting Compose.
The next owner image-preflight failure was an invalid regular-package
assumption: `app` is an intentional PEP 420 namespace package with no
`app/__init__.py`. The preflight now validates namespace discovery, module
origins, entrypoint commands and the unique 21-module registry.

The latest runtime failure was a synchronization defect: the frontend had been
running for four seconds with Docker health still `starting`, and the rehearsal
treated that intermediate state as failure. `r14a_container_health.ps1` now
polls structured inspect JSON with a monotonic clock, derives its deadline from
the image healthcheck, distinguishes starting/healthy/unhealthy/exited/dead,
and reports bounded sanitized health history. The contract covers startup,
malformed/missing state, derived nanosecond durations, outage recovery and
graceful stop transitions. Docker runtime remains owner-only; no local runtime
result is inferred.

The latest outage-recovery failure is corrected at both boundaries. The
PostgreSQL engine now bounds connection establishment to three seconds and
pooled acquisition to five seconds; `/ready` applies a three-second local
statement and lock timeout inside its probe transaction and remains fail-closed
for an unavailable, incomplete or incompatible ledger. The PowerShell probe
preserves a real HTTP response status (including 503) from the PowerShell 5.1
`WebException.Response` object and classifies transport/timeout failures as
status 0 instead of conflating them with HTTP. Local readiness endpoint,
timeout, HTTP 503/200 extraction and probe-classification contracts pass;
Docker outage/recovery still requires owner runtime evidence.

```cmd
cd /d C:\Users\rsrag\PycharmProjects\smart-job-skill-gap-analyzer && powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $code=0; $log=Join-Path ([IO.Path]::GetTempPath()) ('sjsg-r14a-owner-' + [Guid]::NewGuid().ToString('N') + '.log'); foreach($name in 'POSTGRES_DB','POSTGRES_USER','POSTGRES_PASSWORD','DATABASE_URL','ENVIRONMENT','JWT_SECRET_KEY','FRONTEND_URL','BACKEND_URL','CORS_ORIGINS','TRUSTED_PROXY_IPS','R14_AUTO_MIGRATE','TEST_DATABASE_URL','ALLOW_DISPOSABLE_DATABASE_RESET','SJSG_BROWSER_FIXTURE_DATABASE_URL','PAYMENT_WEBHOOK_SIGNING_KEY','PAYMENT_WEBHOOK_OFFLINE_ENABLED','PAYMENT_WEBHOOK_SIGNING_KEY_ID') { Remove-Item ('Env:' + $name) -ErrorAction SilentlyContinue }; try { & '.\stop-dev.cmd'; if($LASTEXITCODE -ne 0){ throw 'stop-dev failed' }; . '.\scripts\r14a_project_recovery.ps1'; $projects=@('sjsg-r14a-7c90d8356fdf','sjsg-r14a-be17e821c342','sjsg-r14a-c069a27c86f0','sjsg-r14a-32d5d535d3c5','sjsg-r14a-1dcf8c1322c6','sjsg-r14a-7da8c4aecbcc'); foreach($project in $projects){ $recovery=Invoke-R14AProjectRecovery -ProjectName $project; if(-not $recovery.Succeeded){ throw ($project + ': ' + $recovery.Diagnostic) }; Write-Output ('r14a_previous_project_cleanup=PASS project=' + $project + ' resources=' + $recovery.Resources) }; & '.\.venv\Scripts\python.exe' scripts\verify_migration_hashes.py; if($LASTEXITCODE -ne 0){ throw 'migration hash verification failed' }; & '.\.venv\Scripts\python.exe' -m pytest -q --r14a-contracts -m r14a_contract tests\test_r14a_production_readiness.py; if($LASTEXITCODE -ne 0){ throw 'R14-A Python contracts failed' }; Push-Location frontend; try { npm run lint; if($LASTEXITCODE -ne 0){ throw 'frontend lint failed' }; npm run build; if($LASTEXITCODE -ne 0){ throw 'frontend build failed' }; npm run typecheck:e2e; if($LASTEXITCODE -ne 0){ throw 'E2E TypeScript failed' } } finally { Pop-Location }; & powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\r14a_native_contract.ps1; if($LASTEXITCODE -ne 0){ throw 'native contracts failed' }; & powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\r14a_recovery_contract.ps1; if($LASTEXITCODE -ne 0){ throw 'recovery contracts failed' }; & powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\r14a_compose_diagnostics_contract.ps1; if($LASTEXITCODE -ne 0){ throw 'Compose diagnostics contracts failed' }; & powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\r14a_container_health_contract.ps1; if($LASTEXITCODE -ne 0){ throw 'container health contracts failed' }; & '.\scripts\r14a_compose_acceptance.ps1' 2>&1 | Tee-Object -FilePath $log; $rehearsalCode=$LASTEXITCODE; if($rehearsalCode -ne 0){ throw ('R14-A Compose rehearsal failed with exit code ' + $rehearsalCode) }; if(-not (Select-String -LiteralPath $log -Pattern 'r14a_compose_acceptance=PASS' -Quiet)){ throw 'R14-A Compose success marker missing' } } catch { $code=1; [Console]::Error.WriteLine('r14a_recovery_or_rehearsal=FAIL; reason=' + $_.Exception.Message) } finally { Remove-Item -LiteralPath $log -Force -ErrorAction SilentlyContinue; & '.\stop-dev.cmd' | Out-Null; if($LASTEXITCODE -ne 0){ $code=1; [Console]::Error.WriteLine('r14a_launcher_shutdown=FAIL; stop-dev failed') } }; exit $code"
```

Expected markers are seven `r14a_previous_project_cleanup=PASS` lines (one per
known failed project), `r14a_native_contracts=PASS`,
`r14a_recovery_contracts=PASS`, `r14a_compose_diagnostics_contracts=PASS`,
`r14a_container_health_contracts=PASS`, `r14a_backend_health=PASS`,
`r14a_frontend_health=PASS`,
`r14a_image_preflight=PASS`,
`r14a_container_build_runtime=PASS`,
`r14a_backend_tmpfs=PASS`, `r14a_frontend_tmpfs=PASS`,
`r14a_runtime_hardening=PASS`,
`r14a_ledger_repeat=PASS`,
`r14a_readiness_outage_recovery=PASS`, `r14a_incompatible_ledger=PASS`,
`r14a_backup_restore_tamper=PASS`, `r14a_graceful_shutdown=PASS` and
`r14a_compose_acceptance=PASS`. Images are intentionally preserved for cache;
containers, network, volume and temporary artifacts are project-scoped and
cleaned by the rehearsal. This action does not rerun the already-passed 26
contract tests.

## Historical owner action - run the guarded R14-A runtime acceptance (superseded, 2026-12-24)

R14-A is implemented locally and remains OPEN/BLOCKED pending owner runtime
verification. The command below runs the seven database-independent contracts,
the guarded configuration/storage contracts, frontend checks and migration
integrity, then executes an isolated Docker Compose rehearsal. The rehearsal
builds both images, verifies non-root/read-only runtime and health checks,
repeats ledger-first bootstrap, rejects an injected incompatible ledger,
checks readiness recovery, restores a disposable `pg_dump`, and rejects a
tampered manifest. It uses only a uniquely named disposable Compose volume;
it never accesses the main database or retained fixture. The historical
SessionLocal incident remains UNCONFIRMED for database identity and mutation
absence.

```cmd
cd /d C:\Users\rsrag\PycharmProjects\smart-job-skill-gap-analyzer && powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $code=0; foreach ($name in 'TEST_DATABASE_URL','ALLOW_DISPOSABLE_DATABASE_RESET','SJSG_BROWSER_FIXTURE_DATABASE_URL','PAYMENT_WEBHOOK_SIGNING_KEY','PAYMENT_WEBHOOK_OFFLINE_ENABLED','PAYMENT_WEBHOOK_SIGNING_KEY_ID') { Remove-Item ('Env:' + $name) -ErrorAction SilentlyContinue }; try { & '.\stop-dev.cmd'; if ($LASTEXITCODE -ne 0) { throw 'stop-dev failed' }; & '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if ($LASTEXITCODE -ne 0) { throw 'DPAPI restore failed' }; if ([string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_URL) -or [string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_NAME)) { throw 'Missing guarded disposable database environment' }; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME + '@127.0.0.1:55432'; Write-Output 'r14a_expected_contract_tests=26'; & '.\.venv\Scripts\python.exe' scripts\verify_migration_hashes.py; if ($LASTEXITCODE -ne 0) { throw 'migration hash verification failed' }; & '.\.venv\Scripts\python.exe' -m pytest -q --r14a-contracts -m r14a_contract tests\test_r14a_production_readiness.py; if ($LASTEXITCODE -ne 0) { throw 'R14-A independent contracts failed' }; & '.\.venv\Scripts\python.exe' scripts\pytest_database_guard.py; if ($LASTEXITCODE -ne 0) { throw 'database guard failed' }; & '.\.venv\Scripts\python.exe' -m pytest -q tests\test_secret_management.py tests\test_resume_storage_integration_closure.py; if ($LASTEXITCODE -ne 0) { throw 'guarded configuration/storage contracts failed' }; Push-Location frontend; npm run lint; if ($LASTEXITCODE -ne 0) { throw 'frontend lint failed' }; npm run build; if ($LASTEXITCODE -ne 0) { throw 'frontend build failed' }; npm run typecheck:e2e; if ($LASTEXITCODE -ne 0) { throw 'E2E TypeScript failed' }; Pop-Location; git diff --check; if ($LASTEXITCODE -ne 0) { throw 'diff validation failed' }; Write-Output 'r14a_contracts=PASS'; Remove-Item Env:TEST_DATABASE_URL,Env:ALLOW_DISPOSABLE_DATABASE_RESET -ErrorAction SilentlyContinue; & '.\scripts\r14a_compose_acceptance.ps1'; if ($LASTEXITCODE -ne 0) { throw 'R14-A Compose runtime rehearsal failed' }; Write-Output 'r14a_focused=PASS' } catch { $code=1; Write-Error ('r14a_focused=FAIL; reason=' + $_.Exception.Message) } finally { Remove-Item Env:TEST_DATABASE_URL,Env:ALLOW_DISPOSABLE_DATABASE_RESET,Env:SJSG_BROWSER_FIXTURE_DATABASE_URL,Env:PAYMENT_WEBHOOK_SIGNING_KEY,Env:PAYMENT_WEBHOOK_OFFLINE_ENABLED,Env:PAYMENT_WEBHOOK_SIGNING_KEY_ID -ErrorAction SilentlyContinue; & '.\stop-dev.cmd' | Out-Null }; exit $code"
```

Expected markers: `immutable_migration_hashes=PASS 21/21`,
`pytest_database_guard=PASS`, `7 passed`, `19 passed`,
`r14a_native_contracts=PASS`, `r14a_container_build_runtime=PASS`,
`r14a_ledger_repeat=PASS`,
`r14a_readiness_outage_recovery=PASS`,
`r14a_incompatible_ledger=PASS`, `r14a_backup_restore_tamper=PASS`,
`r14a_graceful_shutdown=PASS`, and `r14a_focused=PASS`. The compose script
also emits `r14a_runtime_hardening=PASS` and cleans its disposable volume in
`finally`; its unencrypted dump is intentionally not presented as an
encrypted production backup. Encryption attestation and tamper rejection are
covered by the independent manifest contract. Stop on any guard, identity,
migration, test, frontend, Docker, readiness, restore or cleanup failure. All
lower owner commands are historical and superseded.

## Historical owner action - review and approve R14-A implementation (superseded, 2026-12-24)

R13.5 and aggregate R13 are **CLOSED/PASS** on the final owner evidence:
879 backend tests passed with 16 warnings in 1236.20 seconds, the full browser
workflow passed, and safe launcher shutdown passed. Previously verified
database isolation and immutable migration hashes **21/21** remain the
authoritative integrity evidence; the final summary did not repeat those
markers. R13 retained-fixture backup, independent verification, upgrade,
provisioning and verification evidence is preserved. The 16 warnings are
classified R14 maintenance debt (Starlette HTTP 422/413 and HTTPX TestClient
compatibility deprecations). The unguarded SessionLocal incident remains
UNCONFIRMED for database identity and mutation absence.

R14 architecture is approved and R14-A is implementation-ready, but no code,
deployment, provider activation, database operation or fixture mutation is
authorized until the owner approves R14-A. Review
`docs/R14_PRODUCTION_READINESS_PREFLIGHT.md`. All owner commands below this
section are historical and superseded.

## Historical owner action - run focused fixture-regression gate, then full R13 aggregate (superseded, 2026-12-24)

R13 focused browser acceptance remains owner-confirmed 4/4. The latest full
owner aggregate reached **876 passed, 2 failed and 17 errors with 16 warnings
in 1137.64s**; full acceptance was correctly blocked. The two explicit
failures were the company-quality SQLAlchemy `Query.scalars()` mismatch and
the identity historical-downgrade protection. The 17 teardown/setup errors
were users foreign-key violations and schema-boundary contamination: the
session fixture omitted R13 subject cleanup, several synthetic-user teardowns
did not remove only their untouched default subject rows, and historical R8/R11
rehearsals reused a populated schema. The protected foreign keys and
downgrade checks are correct; test isolation was not.

The earlier eight safety-contract setup failure was separately corrected by
marking those tests `database_guard_contract` and excluding global schema
recovery only in the explicit `--r13-safety-contracts` mode. That mode remains
database-independent; normal aggregate tests retain exact disposable identity,
reset-authority and schema-restoration checks.

The correction is narrowly scoped. The eight guard-contract tests now carry the
`database_guard_contract` marker. `--r13-safety-contracts` is an explicit
database-independent mode that accepts only that marker, skips session/schema
recovery and rejects mixed selections; normal tests retain the exact disposable
identity/reset-authority checks and schema restoration. The combined local
regression passes **8 passed, 32 deselected** both with a clean environment and
with a synthetic inherited owner environment. No database was connected.
The current full collection remains 879 tests and the prior 915/183 figures
have no retained manifest and remain superseded. No backup, upgrade,
provisioning, restore or migration operation is repeated.

The complete caller audit found 46 synthetic-user cleanup call sites across
the test tree; all direct user deletion paths now invoke the guarded
`remove_default_r13_subject_states` helper before deleting a user, while
meaningful privacy evidence fails closed. Restrictive R13 foreign keys cover
privacy subjects, credentials, subscriptions, durable tasks, notifications,
reconciliation and actor references. The affected historical suites now
rebuild the authorized disposable schema before and after their boundary
rehearsals, so protected evidence cannot contaminate later modules. A direct
SessionLocal inventory found 42 test files (581 calls) under the normal
pytest guard; only two application inspection scripts use SessionLocal and
are not aggregate entry points. The company-quality contract now uses
SQLAlchemy `Query.all()` rather than `Result.scalars()`.

The focused gate below is the only next owner action. It runs the eight
affected/adjacent modules (96 collected tests) once under the disposable guard and
starts `test-all.cmd` only when that gate passes. The aggregate's normal
`pytest -q` path still includes each of the eight marked safety contracts
exactly once. `test-all.cmd` owns the R13 migration-21 fixture verification,
launcher lifecycle, browser workflow, and full aggregate. Stop on any guard,
hash, fixture, readiness, focused-test or aggregate failure.

```cmd
cd /d C:\Users\rsrag\PycharmProjects\smart-job-skill-gap-analyzer && powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; foreach ($name in 'TEST_DATABASE_URL','ALLOW_DISPOSABLE_DATABASE_RESET','SJSG_BROWSER_FIXTURE_DATABASE_URL','PAYMENT_WEBHOOK_SIGNING_KEY','PAYMENT_WEBHOOK_OFFLINE_ENABLED','PAYMENT_WEBHOOK_SIGNING_KEY_ID') { Remove-Item ('Env:' + $name) -ErrorAction SilentlyContinue }; $env:SJSG_E2E_FIXTURE_PROFILE='R13'; $code=0; & '.\stop-dev.cmd'; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; try { & '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if ($LASTEXITCODE -ne 0) { throw 'DPAPI restore failed' }; if ([string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_URL) -or [string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_NAME)) { throw 'Missing guarded pytest database environment' }; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME + '@127.0.0.1:55432'; Write-Output 'r135_focused_expected_tests=96'; & '.\.venv\Scripts\python.exe' '.\scripts\pytest_database_guard.py'; if ($LASTEXITCODE -ne 0) { throw 'pytest database guard failed' }; & '.\.venv\Scripts\python.exe' '.\scripts\verify_migration_hashes.py'; if ($LASTEXITCODE -ne 0) { throw 'migration hash verification failed' }; & '.\.venv\Scripts\python.exe' -m pytest -q tests\test_mfa_step_up.py tests\test_backend_session_security.py tests\test_cross_user_data_isolation.py tests\test_company_quality.py tests\test_r11_learning_catalog_migration.py tests\test_identity_schema_migration.py tests\test_retained_fixture_safety_contract.py tests\test_mock_interview_upgrade.py; $code=$LASTEXITCODE; if ($code -eq 0) { Remove-Item Env:TEST_DATABASE_URL,Env:ALLOW_DISPOSABLE_DATABASE_RESET -ErrorAction SilentlyContinue; & '.\test-all.cmd'; $code=$LASTEXITCODE } } catch { if ($code -eq 0) { $code=1 }; Write-Error ('r135_focused_or_aggregate=FAIL; reason=' + $_.Exception.Message) } finally { Remove-Item Env:TEST_DATABASE_URL,Env:ALLOW_DISPOSABLE_DATABASE_RESET,Env:SJSG_BROWSER_FIXTURE_DATABASE_URL,Env:PAYMENT_WEBHOOK_SIGNING_KEY,Env:PAYMENT_WEBHOOK_OFFLINE_ENABLED,Env:PAYMENT_WEBHOOK_SIGNING_KEY_ID -ErrorAction SilentlyContinue; & '.\stop-dev.cmd' | Out-Null }; exit $code"
```

The owner run must report `pytest_database_guard=PASS`,
`immutable_migration_hashes=PASS 21/21`, R13 fixture/readiness markers, browser
PASS and backend aggregate PASS. The full pytest collection must show each of
the eight `database_guard_contract` nodeids once. `run-e2e.ps1` owns browser
run roots and its process-local webhook key; do not invoke Playwright directly.
Stop on any guard, readiness, authorization, accessibility or test failure.

Local checks already passed: the eight guard contracts in both clean and
synthetic-inherited environments, E2E TypeScript, frontend lint, production
build, 30-test guarded Playwright collection, Python compilation, pytest
collection 879, migration hashes 21/21 and `git diff --check`. No
database-backed pytest or browser runtime was executed by Codex.

## Historical owner action - create and independently verify the R13 migration-18 backup (superseded, 2026-12-24)

R13.4 is **CLOSED/PASS** on split owner evidence: 114 previously passing
tests and a corrected 52-test run passed in 62.88 seconds. Separately verified
integrity remains **21/21 migration hashes**, with all 20 predecessors
unchanged. R13.5 is **OPEN/PREPARED**. This action performs only stopped-writer
setup, backup creation and independent verification; do not upgrade, provision,
restore or run browsers until the owner approves those later operations.

Run from a new Windows CMD session. The destination must be outside the
repository and must not already exist. Stop on any nonzero exit code or missing
PASS marker, preserve an incomplete directory, and wait for separate approval.

```bat
cd /d C:\Users\rsrag\PycharmProjects\smart-job-skill-gap-analyzer
call stop-dev.cmd || exit /b 1
set "TEST_DATABASE_URL="
set "ALLOW_DISPOSABLE_DATABASE_RESET="
set "SJSG_R13_BACKUP_ROOT=%LOCALAPPDATA%\SmartJobSkillGapAnalyzer\backups\r13-m18-preupgrade-20261224-01"
if exist "%SJSG_R13_BACKUP_ROOT%" (echo Backup destination already exists; choose a new suffix.& exit /b 1)
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "& '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope Provisioning; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; & '.\.venv\Scripts\python.exe' '.\scripts\verify_migration_hashes.py'; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; & '.\scripts\provision-retained-e2e-r13.ps1' -Action Backup -BackupDirectory $env:SJSG_R13_BACKUP_ROOT; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; & '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope Provisioning; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; & '.\scripts\provision-retained-e2e-r13.ps1' -Action Verify -BackupDirectory $env:SJSG_R13_BACKUP_ROOT -ManifestPath (Join-Path $env:SJSG_R13_BACKUP_ROOT 'manifest.json'); exit $LASTEXITCODE"
```

Required markers are `immutable_migration_hashes=PASS 21/21`, migration-18
preflight PASS, backup/catalog/resume validation PASS, `[sjsg-r13-retained]
Backup PASS`, and `[sjsg-r13-retained] Verify PASS` with a manifest-bound
`verification.json`. Hash/catalog verification does not prove semantic restore
integrity. All commands below this section are historical and superseded.

## Historical owner action - run guarded R13.4 PostgreSQL acceptance (superseded, 2026-12-24)

R13.4 is **OPEN / IMPLEMENTED LOCALLY; owner runtime verification pending**.
The corrected boundary-focused manifest collects **52 tests** across the
migration-20 historical contract, migration-21 reconciliation contracts,
current guard/fixture contracts and provenance compatibility. Run from a new
CMD after
vault restoration; stop on any guard, hash or test failure. No retained fixture
or main database operation is part of this command.
The prior 114-pass/one-failure result was a historical-boundary test defect;
the corrected test now targets migration 20 explicitly and verifies migration
21 as its ordered successor. The prior 114 passing tests remain accepted
evidence and are not repeated by this focused retest.

```bat
cd /d C:\Users\rsrag\PycharmProjects\smart-job-skill-gap-analyzer
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "if ($env:TEST_DATABASE_URL -or $env:ALLOW_DISPOSABLE_DATABASE_RESET) { throw 'TEST_DATABASE_URL and ALLOW_DISPOSABLE_DATABASE_RESET must be unset before guarded setup' }; & '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; if ([string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_URL) -or [string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_NAME)) { throw 'Missing guarded pytest database environment' }; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME + '@127.0.0.1:55432'; $code=0; try { Write-Output 'r134_expected_tests=52'; Write-Output 'r134_manifest=migration-20-boundary,migration-21-reconciliation,fixture-guards,provenance-compatibility'; & .\.venv\Scripts\python.exe .\scripts\pytest_database_guard.py; if ($LASTEXITCODE -ne 0) { $code=$LASTEXITCODE; throw 'pytest_database_guard failed' }; & .\.venv\Scripts\python.exe .\scripts\verify_migration_hashes.py; if ($LASTEXITCODE -ne 0) { $code=$LASTEXITCODE; throw 'migration hash verification failed' }; & .\.venv\Scripts\python.exe -m pytest -vv tests\test_r13_privacy_export.py tests\test_r13_reconciliation.py tests\test_retained_fixture_safety_contract.py tests\test_job_provenance_compatibility.py; $code=$LASTEXITCODE } catch { if ($code -eq 0) { $code=1 }; Write-Output ('r134_acceptance=FAIL; reason=' + $_.Exception.Message) } finally { Remove-Item Env:TEST_DATABASE_URL,Env:ALLOW_DISPOSABLE_DATABASE_RESET -ErrorAction SilentlyContinue; [Environment]::SetEnvironmentVariable('TEST_DATABASE_URL',$null,'Process'); [Environment]::SetEnvironmentVariable('ALLOW_DISPOSABLE_DATABASE_RESET',$null,'Process') }; exit $code"
```

All owner commands below this section are historical and superseded.

## Historical owner action - run guarded R13.4 PostgreSQL acceptance (superseded, 2026-12-24)

R13.2 is **CLOSED/PASS** on owner-confirmed **81 passed, zero
failures/errors/skips/warnings in 318.69 seconds**. The latest summary did not
repeat guard/hash markers; separately verified `pytest_database_guard=PASS` and
immutable migration hashes **20/20** with 19 predecessors unchanged remain the
authoritative integrity evidence. Migration 20 SHA-256 is
`40627db715a695d32bb265b09860596462bee6bffc78e365252ab985b0027ca3`.

R13.3 is **CLOSED/PASS** on owner-confirmed **88 passed, zero reported
failures/errors/skips/warnings in 400.83 seconds**. The latest owner summary did
not repeat guard/hash markers; none are inferred from that count. Migration 20
remains unchanged and the prior R13.3 command is historical/superseded.

R13.4 is **OPEN / IMPLEMENTED LOCALLY; owner runtime verification pending**.
Migration 21 is additive and hashes to
`78cfcd31f1f7c0b460d4477aede61472464afcd6ec7b7acf560a6cd0063ab6c8`; all 20
predecessors remain unchanged. The implementation includes bounded
reconciliation commands/events, processing-version fencing, admin recent-TOTP
authorization, CSRF/idempotency/version checks, notification deduplication and
typed accessible reconciliation/notification controls. No database, retained
fixture or vault operation has been run here.

The superseded owner action was the guarded command below. It was required to report
`pytest_database_guard=PASS`, `immutable_migration_hashes=PASS 21/21 (20
predecessors unchanged)` and zero failed required tests. Stop on any guard,
hash, migration or test failure.

```bat
cd /d C:\Users\rsrag\PycharmProjects\smart-job-skill-gap-analyzer
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "if ($env:TEST_DATABASE_URL -or $env:ALLOW_DISPOSABLE_DATABASE_RESET) { throw 'TEST_DATABASE_URL and ALLOW_DISPOSABLE_DATABASE_RESET must be unset before guarded setup' }; & '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; if ([string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_URL) -or [string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_NAME)) { throw 'Missing guarded pytest database environment' }; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME + '@127.0.0.1:55432'; $code=0; try { Write-Output 'r134_expected_tests=87'; Write-Output 'r134_manifest=reconciliation-migration,webhook-processing,notifications,privacy,organization-closure,R12-lifecycle,historical-boundaries,guard-contracts'; & .\.venv\Scripts\python.exe .\scripts\pytest_database_guard.py; if ($LASTEXITCODE -ne 0) { $code=$LASTEXITCODE; throw 'pytest_database_guard failed' }; & .\.venv\Scripts\python.exe .\scripts\verify_migration_hashes.py; if ($LASTEXITCODE -ne 0) { $code=$LASTEXITCODE; throw 'migration hash verification failed' }; & .\.venv\Scripts\python.exe -m pytest -vv tests\test_r13_reconciliation.py tests\test_r13_durable_tasks.py tests\test_r13_privacy_export.py tests\test_r13_organization_closure.py tests\test_r12_payment_webhooks.py tests\test_r12_subscription_commands.py tests\test_retained_fixture_safety_contract.py tests\test_job_provenance_compatibility.py; $code=$LASTEXITCODE } catch { if ($code -eq 0) { $code=1 }; Write-Output ('r134_acceptance=FAIL; reason=' + $_.Exception.Message) } finally { Remove-Item Env:TEST_DATABASE_URL,Env:ALLOW_DISPOSABLE_DATABASE_RESET -ErrorAction SilentlyContinue; [Environment]::SetEnvironmentVariable('TEST_DATABASE_URL',$null,'Process'); [Environment]::SetEnvironmentVariable('ALLOW_DISPOSABLE_DATABASE_RESET',$null,'Process') }; exit $code"
```

This was the only owner action for that historical checkpoint. All commands
below this heading are historical and superseded.

## Historical owner action - run guarded R13.2 acceptance after lifecycle corrections (superseded, 2026-12-21)

R13.1 is **CLOSED/PASS** on owner-confirmed **72 passed, zero
failures/errors/warnings in 221.08 seconds**. The latest owner summary did not
include guard/hash markers; separately verified evidence remains
`pytest_database_guard=PASS` and immutable migration hashes **19/19** with 18
predecessors unchanged. Migration 19 SHA-256 is
`d238e229380657930063c40439fcb847eadeaa357c1d44e233700b2eb9de442b`.
Migration 20 SHA-256 is
`40627db715a695d32bb265b09860596462bee6bffc78e365252ab985b0027ca3`; local
verification reports `immutable_migration_hashes=PASS 20/20` with 19
predecessors unchanged.

R13.2 migration 20 is implemented locally under explicit offline/disposable
authorization. The additive schema, candidate privacy routes, fenced export and
deletion workers, and privacy/data page are present. The latest owner run was
**75 passed, 6 failed and 1 warning in 202.70 seconds**. Its failures were
corrected locally: request task linkage now exists on the initial immutable
row, the deleted-subject webhook test uses the real deletion lifecycle, and
entitlement doubles include `is_active`. Changed files are
`app/services/privacy_service.py`, `tests/test_r13_privacy_export.py` and
`tests/test_r12_subscription_foundation.py`. No main database, retained fixture
or vault was accessed. Run the command below from a new Windows CMD; stop on any
guard, hash, migration or pytest failure. All commands below this section are
historical and superseded.

The unguarded `SessionLocal` incident remains recorded with database identity
**UNCONFIRMED** and no independent no-mutation claim. R12 remains closed for
its approved scope; live payments, external providers and production deletion
remain disabled. All owner commands below this section are historical and
superseded.

```bat
cd /d C:\Users\rsrag\PycharmProjects\smart-job-skill-gap-analyzer
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "if ($env:TEST_DATABASE_URL -or $env:ALLOW_DISPOSABLE_DATABASE_RESET) { throw 'TEST_DATABASE_URL and ALLOW_DISPOSABLE_DATABASE_RESET must be unset before guarded setup' }; & '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; if ([string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_URL) -or [string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_NAME)) { throw 'Missing guarded pytest database environment' }; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME + '@127.0.0.1:55432'; $code=0; try { Write-Output 'r132_expected_tests=81'; Write-Output 'r132_manifest=privacy-export-deletion,r131-tasks,historical-boundaries,ownership,guard-contracts,task-linkage,lifecycle-fence,entitlement-fixtures'; & .\.venv\Scripts\python.exe .\scripts\pytest_database_guard.py; if ($LASTEXITCODE -ne 0) { $code=$LASTEXITCODE; throw 'pytest_database_guard failed' }; & .\.venv\Scripts\python.exe .\scripts\verify_migration_hashes.py; if ($LASTEXITCODE -ne 0) { $code=$LASTEXITCODE; throw 'migration hash verification failed' }; & .\.venv\Scripts\python.exe -m pytest -vv tests\test_r13_privacy_export.py tests\test_r13_durable_tasks.py tests\test_identity_schema_migration.py tests\test_r11_learning_catalog_migration.py tests\test_r12_subscription_foundation.py tests\test_retained_fixture_safety_contract.py tests\test_job_provenance_compatibility.py; $code=$LASTEXITCODE } catch { if ($code -eq 0) { $code=1 }; Write-Output ('r132_acceptance=FAIL; reason=' + $_.Exception.Message) } finally { Remove-Item Env:TEST_DATABASE_URL,Env:ALLOW_DISPOSABLE_DATABASE_RESET -ErrorAction SilentlyContinue; [Environment]::SetEnvironmentVariable('TEST_DATABASE_URL',$null,'Process'); [Environment]::SetEnvironmentVariable('ALLOW_DISPOSABLE_DATABASE_RESET',$null,'Process') }; exit $code"
```

Required markers are `pytest_database_guard=PASS`,
`immutable_migration_hashes=PASS 20/20 (19 predecessors unchanged)`, a zero
failure pytest result and no skipped required tests. A failed export/deletion
test blocks any browser or later roadmap work.

The current focused manifest collects **81 tests** (including 9 R13.2 tests);
the owner output is authoritative for the final collected count. Local
database-independent contracts are PASS (R13.2 5/5, R13.1 4/4, R12 5/5),
Python compilation, migration hashes 20/20 and diff validation pass; guarded
PostgreSQL execution remains pending after these corrections.

## Historical owner action - R13.1 guarded PostgreSQL acceptance (superseded, 2026-12-21)

R12.4, R12.5 and aggregate R12 are formally **CLOSED/PASS** for the approved
offline/disposable scope. Owner evidence is **834 backend tests passed, zero
failures and 16 warnings in 1099.16 seconds**, full browser workflow PASS,
candidate browser **5/5**, subscription browser **3/3**, and prior targeted
regression **147/147 PASS**. Previously verified guard evidence is
`pytest_database_guard=PASS` and immutable migration hashes **18/18** with 17
predecessors unchanged; the latest aggregate summary is not treated as a new
guard marker. The 16 warnings are R14 maintenance debt, including Starlette
HTTP 422/413 and HTTPX TestClient compatibility deprecations.

The unguarded `SessionLocal` incident remains preserved with database identity
**UNCONFIRMED**; there is no independent claim that mutation was absent. Live
payment activation and external providers remain disabled.

R13.1 offline implementation is complete: migration 19
`20261221_01_r13_durable_tasks_notifications`, ORM ownership, fenced durable
task transitions and the `/notifications` read contract. Do not run against
the main database or mutate the retained browser fixture. R13.2+ APIs and
external delivery remain out of scope.

The first owner run failed with **45 passed, 4 failed, 17 errors and 1
warning**. Root causes and corrections are recorded in `PROJECT_STATE.md`:
strictly increasing task timestamps now use a shared monotonic transition
clock, tests no longer mix Session and external Connection transaction
ownership, and every database-backed R13 test restores the guarded disposable
schema so committed evidence cannot block historical migration tests.

Run the single guarded owner command below. It must report
`pytest_database_guard=PASS`, `immutable_migration_hashes=PASS 19/19` and a
zero-failure focused result before R13.1 can close.

```bat
cd /d C:\Users\rsrag\PycharmProjects\smart-job-skill-gap-analyzer
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "if ($env:TEST_DATABASE_URL -or $env:ALLOW_DISPOSABLE_DATABASE_RESET) { throw 'TEST_DATABASE_URL and ALLOW_DISPOSABLE_DATABASE_RESET must be unset before guarded setup' }; & '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; if ([string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_URL) -or [string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_NAME)) { throw 'Missing guarded pytest database environment' }; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME + '@127.0.0.1:55432'; $code=0; try { Write-Output 'r131_expected_tests=72'; Write-Output 'r131_manifest=durable-tasks,notifications,historical-boundaries,ownership,guard-contracts'; & .\.venv\Scripts\python.exe .\scripts\pytest_database_guard.py; if ($LASTEXITCODE -ne 0) { $code=$LASTEXITCODE; throw 'pytest_database_guard failed' }; & .\.venv\Scripts\python.exe .\scripts\verify_migration_hashes.py; if ($LASTEXITCODE -ne 0) { $code=$LASTEXITCODE; throw 'migration hash verification failed' }; & .\.venv\Scripts\python.exe -m pytest -vv tests\test_r13_durable_tasks.py tests\test_identity_schema_migration.py tests\test_r11_learning_catalog_migration.py tests\test_r12_subscription_foundation.py tests\test_retained_fixture_safety_contract.py tests\test_job_provenance_compatibility.py; $code=$LASTEXITCODE } catch { if ($code -eq 0) { $code=1 }; Write-Output ('r131_acceptance=FAIL; reason=' + $_.Exception.Message) } finally { Remove-Item Env:TEST_DATABASE_URL,Env:ALLOW_DISPOSABLE_DATABASE_RESET -ErrorAction SilentlyContinue; [Environment]::SetEnvironmentVariable('TEST_DATABASE_URL',$null,'Process'); [Environment]::SetEnvironmentVariable('ALLOW_DISPOSABLE_DATABASE_RESET',$null,'Process') }; exit $code"
```

Stop on any guard, ledger or pytest failure. Do not apply the retained browser
fixture, access the main database, or proceed to R13.2.

Implementation evidence before owner execution: migration 19 SHA-256
`d238e229380657930063c40439fcb847eadeaa357c1d44e233700b2eb9de442b`,
`immutable_migration_hashes=PASS 19/19`, Python compilation PASS, 843-test
collection PASS, 8 R13.1 tests collected, 5/5 database-independent R13
contracts PASS (including the corrected lease-recovery import), migration-profile transport guards PASS for current 19/R12
18/R11 17, and `git diff --check` PASS. PostgreSQL persistence, claim races,
lease recovery, trigger enforcement and protected downgrade remain unverified
until the guarded command runs; do not report R13.1 CLOSED before that result.
Running a profile guard without the owner-supplied disposable database name
failed closed at identity validation and is not runtime acceptance evidence.

## Historical owner action - R12 learning-progress browser correction (superseded,
2026-12-22)

Details remain in the subsequent historical R12 records; no action is current.

## Historical owner action - R12 affected regression correction (superseded,
2026-12-22)

The R12 aggregate stopped before browsers at **826 passed, 6 failed and 16
warnings**. The six failures are corrected in the runner/client/restore and
secret-management contracts. The browser suite has **26** collected cases;
R12's process-scoped webhook key must not alter production Settings tests; and
the R10/R11/R12 restore profiles remain approval-bound. Local evidence is
limited to eight corrected database-independent contracts, compilation and
diff validation. Do not request another aggregate until this guarded targeted
set passes.

The direct source sweep exposed one unsafe manual invocation path: the R11
catalog test opened `SessionLocal` outside pytest and stopped on a missing
`resource_kind` column during its first read. Database identity is
**UNCONFIRMED** because no sanitized identity marker was emitted and no
reconnection is authorized. Source order proves the curation/flush/commit path
was not reached; no write, DDL or filesystem mutation is evidenced. The new
test-only `tests.disposable_db_guard` validates URL, isolated identity, reset
authority and bound engine before any session open, and its
database-independent negative regression passes. Production `SessionLocal` is
intentionally unchanged. The shared session helper and retained catalog test
now use the guard; other database-backed tests remain behind the pytest
session-start guard.

Run this exact command from a new Windows CMD at repository root. It restores
the existing DPAPI environment without displaying values, binds pytest to the
dedicated disposable database, generates an ephemeral signing key only in the
child PowerShell process, verifies the database guard and migration ledger,
then runs the affected contracts plus adjacent R12/R10/R11 security suites.
The current local collect-only count for this exact manifest is **147 tests**;
the prior 176-test manifest is historical and superseded. All temporary
variables are removed in `finally`; stop on any nonzero result.

The previous owner run reached **146 passed, 1 failed and 8 warnings**. Its
sole failure was corrected test setup, not a guard defect: the missing-reset
case inherited a different database-name variable and therefore failed at URL
identity validation before reset authority. The negative regression now sets
all identity/reset variables per scenario and uses synthetic bound-engine
metadata plus a spy factory; missing URL, missing reset, wrong database and
mismatched binding each reject with zero factory calls. Local checks passed in
clean and synthetic inherited environments (`negative_guard_scenarios=PASS`,
`negative_guard_scenarios_inherited_env=PASS`), with no database connection.
This 147-test command is historical and superseded by the R13.2 command above.

```bat
cd /d C:\Users\rsrag\PycharmProjects\smart-job-skill-gap-analyzer
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "if ($env:TEST_DATABASE_URL -or $env:ALLOW_DISPOSABLE_DATABASE_RESET) { throw 'TEST_DATABASE_URL and ALLOW_DISPOSABLE_DATABASE_RESET must be unset before guarded setup' }; & '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; if ([string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_URL) -or [string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_NAME)) { throw 'Missing guarded pytest database environment' }; $keyBytes=New-Object byte[] 32; $rng=[Security.Cryptography.RandomNumberGenerator]::Create(); try { $rng.GetBytes($keyBytes); $env:PAYMENT_WEBHOOK_SIGNING_KEY=[Convert]::ToBase64String($keyBytes) } finally { $rng.Dispose(); [Array]::Clear($keyBytes,0,$keyBytes.Length) }; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME + '@127.0.0.1:55432'; $env:PAYMENT_WEBHOOK_OFFLINE_ENABLED='1'; $env:PAYMENT_WEBHOOK_SIGNING_KEY_ID='r12-offline-v1'; $code=0; try { Write-Output 'r12_affected_regression_manifest=frontend-aggregate,r9-organization,retained-fixture,secret-management,r12-frontend,r12-entitlement,r12-foundation,r12-webhooks,r12-commands,security,r12-organization-auth'; & .\.venv\Scripts\python.exe .\scripts\pytest_database_guard.py; if ($LASTEXITCODE -ne 0) { $code=$LASTEXITCODE; throw 'pytest_database_guard failed' }; & .\.venv\Scripts\python.exe .\scripts\verify_migration_hashes.py; if ($LASTEXITCODE -ne 0) { $code=$LASTEXITCODE; throw 'migration hash verification failed' }; & .\.venv\Scripts\python.exe -m pytest -vv tests\test_r10_frontend_aggregate_contract.py tests\test_r9_employer_portal_compatibility.py tests\test_retained_fixture_safety_contract.py tests\test_secret_management.py tests\test_r12_frontend_contract.py tests\test_r12_entitlement_gate.py tests\test_r12_subscription_foundation.py tests\test_r12_payment_webhooks.py tests\test_r12_webhook_lifecycle.py tests\test_r12_subscription_commands.py tests\test_security_and_routes.py tests\test_organization_authorization.py; $code=$LASTEXITCODE } catch { if ($code -eq 0) { $code=1 }; Write-Output ('r12_affected_regressions=FAIL; reason=' + $_.Exception.Message) } finally { Remove-Item Env:TEST_DATABASE_URL,Env:ALLOW_DISPOSABLE_DATABASE_RESET,Env:PAYMENT_WEBHOOK_OFFLINE_ENABLED,Env:PAYMENT_WEBHOOK_SIGNING_KEY,Env:PAYMENT_WEBHOOK_SIGNING_KEY_ID -ErrorAction SilentlyContinue; [Environment]::SetEnvironmentVariable('TEST_DATABASE_URL',$null,'Process'); [Environment]::SetEnvironmentVariable('ALLOW_DISPOSABLE_DATABASE_RESET',$null,'Process') }; exit $code"
```

Required markers: `pytest_database_guard=PASS`,
`immutable_migration_hashes=PASS 18/18`, the printed affected-module manifest,
and a zero-failure pytest summary. Do not run the full aggregate or browser
stage until this command passes. The previous focused-browser command below
is historical and superseded for the current action.

## Historical R12.4 focused browser verification (superseded)

Owner infrastructure, migration-18 fixture verification and launcher readiness
passed before the focused browser failure. Source audit confirmed the prior
25-item count was two direct plan cards plus 23 nested feature bullets. The
remaining Free-card failure was a real semantic ambiguity: both the plan title
and its price were exposed as `Free`; the price now uses a visual h5 style on a
paragraph element. The browser contract checks direct plan cards, title, price,
interval, feature-list presence, selected organization and enabled checkout.
Diagnostics recognize the implicit section region and distinguish page-local
errors from unrelated global alerts. Diagnostic mode now attempts all three
independent R12 scenarios in one worker while preserving a genuine nonzero
Playwright exit code. Initial candidate loads remain protected from the
employer-context effect, while request-local cancellation protects
organization changes and shared scope clearing handles logout/session loss.
Local static and collection checks pass; browser runtime remains owner-only
evidence.

Run exactly this command from a new Windows CMD at repository root after the
owner confirms the existing verified R12 fixture and launcher prerequisites:

```bat
cd /d C:\Users\rsrag\PycharmProjects\smart-job-skill-gap-analyzer
call stop-dev.cmd
if errorlevel 1 exit /b %errorlevel%
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "$env:SJSG_E2E_DIAGNOSTIC='1'; try { & '.\\scripts\\provision-retained-e2e-r12.ps1' -Action VerifyFixture; if ($LASTEXITCODE) { exit $LASTEXITCODE }; & '.\\scripts\\run-e2e.ps1' -Fixture R12 -Suite Full -TestFile r12-subscription.spec.ts; if ($LASTEXITCODE) { exit $LASTEXITCODE } } finally { Remove-Item Env:SJSG_E2E_DIAGNOSTIC -ErrorAction SilentlyContinue }"
```

Expected markers: `isolated_e2e_r12_fixture_verify=PASS`, backend/frontend
readiness PASS, valid `plans` and `candidate_entitlement` diagnostics with
`candidate_item_count=2`, `subscription_ui` with `region=true`,
`region_name=true`, `error=false` and `plan_count=2` when
`SJSG_E2E_DIAGNOSTIC=1` is explicitly set, and all **3** R12 browser tests
attempted and PASS. Diagnostic mode reports every independent scenario before
returning the genuine suite status. Stop on any guard, authentication,
response-schema, accessibility or browser failure. Do not reset, reprovision,
restore, mutate the vault or run the full aggregate until this focused run
passes. The previous retained-fixture backup/upgrade sequence below is
historical and superseded for this action; it remains recovery documentation.

## Historical R12.4 retained-fixture sequence (superseded)

R12.3 is formally **CLOSED/PASS** on owner-confirmed guarded evidence:
`r123_compat_expected_tests=161`, `pytest_database_guard=PASS`, immutable
migration hashes **18/18** (all 17 predecessors unchanged), 161 collected and
161 passed with zero failures/errors/skips in 340.12 seconds. The 11 warnings
are classified as nine Starlette HTTP 422 and two HTTP 413 deprecations and are
R14 maintenance debt. R12.4 compatibility is also owner-confirmed: 170 passed
with zero failures, errors or skips in 341.13 seconds,
`pytest_database_guard=PASS` and immutable migration hashes 18/18. R12.4
remains OPEN because browser runtime requires a separately approved migration-
18 retained fixture; no backup, upgrade, provisioning or restore command has
been executed.

These retained-fixture commands are historical recovery documentation and are
superseded by the focused browser action at the top of this handoff. Stop on
any failed marker; do not mutate the DPAPI vault or run R12 browser tests until
migration-18 fixture verification passes. The R11 profile remains the default
for historical browser workflows.
After these audit corrections, the targeted compatibility manifest collects
**176 tests**; the prior 170-test result remains the accepted pre-correction
owner evidence, not runtime evidence for the new route and gate tests.

### Current owner command sequence (separate approvals; not executed here)

Prerequisite for every step: run from a new Windows CMD at repository root;
the development launcher must be stopped, `TEST_DATABASE_URL` and
`ALLOW_DISPOSABLE_DATABASE_RESET` must be unset, and the DPAPI CurrentUser
vault must be available. Each command stops on a nonzero exit code. Use a new
backup directory outside the repository that does not already exist.

1. Stop writers and select an owner-controlled backup path:

```bat
call stop-dev.cmd
if errorlevel 1 exit /b %errorlevel%
set "TEST_DATABASE_URL="
set "ALLOW_DISPOSABLE_DATABASE_RESET="
set "SJSG_R12_BACKUP_ROOT=%LOCALAPPDATA%\SmartJobSkillGapAnalyzer\backups\r12-m17-preupgrade-20261222"
```

Expected marker: `stop-dev.cmd` succeeds and no launcher-owned writers remain.
Stop if shutdown fails or the destination already exists.

2. Create and verify the additive migration-17 backup (owner approval required;
this writes only the named backup directory):

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "& '.\scripts\provision-retained-e2e-r12.ps1' -Action Backup -BackupDirectory $env:SJSG_R12_BACKUP_ROOT; if ($LASTEXITCODE) { exit $LASTEXITCODE }"
```

Expected markers: `isolated_e2e_preupgrade-r12=PASS`, `Backup hashes and
archived resume file manifest PASS`, and `Retained R12 fixture backup created
and verified`. Stop on missing vault material, writer/listener conflict, identity,
ledger or hash failure.

3. Independently verify that manifest and archive (owner approval required):

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "& '.\scripts\provision-retained-e2e-r12.ps1' -Action Verify -BackupDirectory $env:SJSG_R12_BACKUP_ROOT -ManifestPath (Join-Path $env:SJSG_R12_BACKUP_ROOT 'manifest.json'); if ($LASTEXITCODE) { exit $LASTEXITCODE }"
```

Expected markers: `[sjsg-r12-retained] Verify PASS`, backup hash/catalog
validation PASS and independent `verification.json` creation. Do not continue
without this evidence.

4. Apply migration 18 only after a separate explicit upgrade approval. The
exact token binds the manifest, database identity and migration-17 source
ledger:

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "& '.\scripts\provision-retained-e2e-r12.ps1' -Action Upgrade -ManifestPath (Join-Path $env:SJSG_R12_BACKUP_ROOT 'manifest.json') -ApprovalToken 'UPGRADE-sjsg_e2e_r7_isolated-17-to-18'; if ($LASTEXITCODE) { exit $LASTEXITCODE }"
```

Expected marker: `isolated_e2e_upgrade-retained-r12=PASS`. Stop on any
migration, manifest, identity or approval failure; never downgrade to recover.

5. Verify hashes and provision the deterministic offline prerequisites (a
separate owner approval is required for the provisioning command). This action
is deliberately read-only: it verifies the migration-18 server-owned plan
catalog plus the preserved R11 identity, resume, target, catalog and
credential evidence; it creates no subscription or payment evidence.

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command ".\.venv\Scripts\python.exe .\scripts\verify_migration_hashes.py; if ($LASTEXITCODE) { exit $LASTEXITCODE }; & '.\scripts\provision-retained-e2e-r12.ps1' -Action Provision -ApprovalToken 'PROVISION-sjsg_e2e_r7_isolated-r12-offline-subscription'; if ($LASTEXITCODE) { exit $LASTEXITCODE }"
```

Expected markers: `immutable_migration_hashes=PASS 18/18`,
`isolated_e2e_r12_fixture_verify=PASS` and
`isolated_e2e_r12_offline_fixture_provision=PASS (read-only)`.

Before browser operations, the corrected focused compatibility gate should be
run against the guarded disposable pytest database. It is **176 collected
tests** (the owner-confirmed 170 plus six new route, entitlement-gate and
retained-fixture contracts), with an ephemeral signing key and automatic
environment cleanup:

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "$required=@('SJSG_PYTEST_DATABASE_URL','SJSG_PYTEST_DATABASE_NAME'); & '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if ($LASTEXITCODE) { exit $LASTEXITCODE }; $missing=@($required | Where-Object { [string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($_,'Process')) }); if ($missing.Count -gt 0) { Write-Output ('r124_missing_environment=' + ($missing -join ',')); exit 2 }; $keyBytes=New-Object byte[] 32; $rng=[Security.Cryptography.RandomNumberGenerator]::Create(); try { $rng.GetBytes($keyBytes); $env:PAYMENT_WEBHOOK_SIGNING_KEY=[Convert]::ToBase64String($keyBytes) } finally { $rng.Dispose(); [Array]::Clear($keyBytes,0,$keyBytes.Length) }; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME + '@127.0.0.1:55432'; $env:PAYMENT_WEBHOOK_OFFLINE_ENABLED='1'; $env:PAYMENT_WEBHOOK_SIGNING_KEY_ID='r12-offline-v1'; $code=0; try { Write-Output 'r124_expected_tests=176'; & .\.venv\Scripts\python.exe .\scripts\pytest_database_guard.py; if ($LASTEXITCODE) { $code=$LASTEXITCODE; throw 'pytest_database_guard failed' }; & .\.venv\Scripts\python.exe .\scripts\verify_migration_hashes.py; if ($LASTEXITCODE) { $code=$LASTEXITCODE; throw 'migration hash verification failed' }; & .\.venv\Scripts\python.exe -m pytest -vv tests\test_r12_webhook_lifecycle.py tests\test_r12_payment_webhooks.py tests\test_r12_subscription_commands.py tests\test_r12_subscription_foundation.py tests\test_identity_schema_migration.py tests\test_r11_learning_catalog_migration.py tests\test_application_target_role_integrity_migration.py tests\test_employer_recruitment_workspace.py tests\test_employer_job_publication_lifecycle.py tests\test_security_and_routes.py tests\test_organization_authorization.py tests\test_retained_fixture_safety_contract.py tests\test_r11_catalog_contract.py tests\test_r11_recommendations.py tests\test_r11_frontend_contract.py tests\test_r12_frontend_contract.py tests\test_r12_entitlement_gate.py; $code=$LASTEXITCODE } catch { if ($code -eq 0) { $code=1 }; Write-Output ('r124_compat_run=FAIL; reason=' + $_.Exception.Message) } finally { Remove-Item Env:TEST_DATABASE_URL,Env:ALLOW_DISPOSABLE_DATABASE_RESET,Env:PAYMENT_WEBHOOK_OFFLINE_ENABLED,Env:PAYMENT_WEBHOOK_SIGNING_KEY,Env:PAYMENT_WEBHOOK_SIGNING_KEY_ID -ErrorAction SilentlyContinue }; exit $code"
```

Expected markers: `r124_expected_tests=176`, `pytest_database_guard=PASS`,
`immutable_migration_hashes=PASS 18/18`, then **176 passed**. Stop on any
missing environment, identity, ledger or test failure.

6. Verify the fixture once more, then run the focused real-backend R12 browser
spec. The runner restores only scoped E2E values, starts the launcher after
read-only verification, generates a process-local offline key, and clears it
on exit:

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "& '.\scripts\provision-retained-e2e-r12.ps1' -Action VerifyFixture; if ($LASTEXITCODE) { exit $LASTEXITCODE }; & '.\scripts\run-e2e.ps1' -Fixture R12 -Suite Full -TestFile r12-subscription.spec.ts; if ($LASTEXITCODE) { exit $LASTEXITCODE }"
```

Expected markers: `isolated_e2e_r12_fixture_verify=PASS`, backend/frontend
readiness PASS, and all **3** R12 browser tests PASS. Stop on any guard,
readiness, authentication, accessibility or browser failure.

7. After focused success, the clean R12 aggregate uses the same runner and
passes `R12` through the guarded CMD entrypoint. This is a separate owner
approval and must be one clean run before R12.4 closure:

```bat
set "SJSG_E2E_FIXTURE_PROFILE=R12"
call test-all.cmd
if errorlevel 1 exit /b %errorlevel%
```

Expected markers: database guard PASS, migration hashes 18/18, R12 fixture
verification PASS, static gates PASS, full backend regression PASS, **26**
collected browser tests with the full browser workflow PASS, and launcher
shutdown/restart PASS. This command is not a claim of execution here.

8. Emergency restoration is destructive and requires a fresh explicit owner
approval after a failed upgrade/provisioning decision. It restores only the
named isolated database and manifest-bound resume root, quarantining existing
resume files:

```bat
call stop-dev.cmd
if errorlevel 1 exit /b %errorlevel%
set "TEST_DATABASE_URL="
set "ALLOW_DISPOSABLE_DATABASE_RESET="
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "& '.\scripts\provision-retained-e2e-r12.ps1' -Action Restore -ManifestPath (Join-Path $env:SJSG_R12_BACKUP_ROOT 'manifest.json') -ApprovalToken 'RESTORE-sjsg_e2e_r7_isolated-to-verified-migration17-backup'; if ($LASTEXITCODE) { exit $LASTEXITCODE }"
```

Expected markers: backup verification PASS, `restored migration-17 ledger`
PASS and quarantine notice. Stop if the vault, manifest, archive, exact
database identity or restore verification fails. Incomplete provisioning is
safe to retry only when the read-only R12 provision marker failed before any
database mutation; after an upgrade/restore interruption, use the independently
verified restore procedure rather than retrying or downgrading.

Older R12.3 OPEN/BLOCKED entries below are historical context and are
superseded by this current action.

All owner commands below this section are historical/superseded and are not
the current action.

## Historical R12.3 focused runtime and compatibility gate (superseded,
2026-12-21)

Owner evidence: **39 passed, 0 failed, 7 Starlette deprecation warnings in
35.86 seconds** with disposable database isolation and migration integrity
18/18. This is the accepted focused lifecycle result. The service requires a
causal parent to be same-subscription, immediately preceding and `APPLIED`;
the newly added regression for a reconciliation-required parent raises the
current focused collection to **40 tests** and still needs owner execution.
Legitimate refunds/reversals/chargebacks on earlier payment IDs remain valid
when they carry the next applied subscription revision; rejected or unapplied
events cannot move the cursor. R12.3 remains OPEN pending the owner rerun and
the compatibility manifest below. The seven warnings are R14 maintenance
debt only.

Current compatibility collection (source-verified, not runtime evidence) is
**161 tests**: the twelve-module compatibility list now collects 134 tests
(the earlier owner report called it 133), plus 27 tests from the previously
excluded R11 catalog/recommendation/frontend modules. Use the guarded command
below; do not run the full project aggregate.

Changed implementation/test files for this gate are
`app/services/payment_webhook_service.py` and
`tests/test_r12_webhook_lifecycle.py`. No migration or retained fixture was
modified.

### Historical owner action (superseded) — guarded 161-test compatibility run

Run in a new Windows CMD session with the approved disposable PostgreSQL
database. The command restores only scoped environment values, creates an
ephemeral process-local webhook key, verifies the guard and immutable ledger,
then runs the exact 15-module manifest. It clears all temporary variables and
returns the pytest exit code; stop on any missing environment, identity,
ledger, guard or test failure.

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "$required=@('SJSG_PYTEST_DATABASE_URL','SJSG_PYTEST_DATABASE_NAME'); & '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; $missing=@($required | Where-Object { [string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($_,'Process')) }); if ($missing.Count -gt 0) { Write-Output ('r123_missing_environment=' + ($missing -join ',')); exit 2 }; $keyBytes=New-Object byte[] 32; $rng=[Security.Cryptography.RandomNumberGenerator]::Create(); try { $rng.GetBytes($keyBytes); $env:PAYMENT_WEBHOOK_SIGNING_KEY=[Convert]::ToBase64String($keyBytes) } finally { $rng.Dispose(); [Array]::Clear($keyBytes,0,$keyBytes.Length) }; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME + '@127.0.0.1:55432'; $env:PAYMENT_WEBHOOK_OFFLINE_ENABLED='1'; $env:PAYMENT_WEBHOOK_SIGNING_KEY_ID='r12-offline-v1'; $code=0; try { Write-Output 'r123_compat_expected_tests=161'; & .\.venv\Scripts\python.exe .\scripts\pytest_database_guard.py; if ($LASTEXITCODE -ne 0) { $code=$LASTEXITCODE; throw 'pytest_database_guard failed' }; & .\.venv\Scripts\python.exe .\scripts\verify_migration_hashes.py; if ($LASTEXITCODE -ne 0) { $code=$LASTEXITCODE; throw 'migration hash verification failed' }; & .\.venv\Scripts\python.exe -m pytest -vv tests\test_r12_webhook_lifecycle.py tests\test_r12_payment_webhooks.py tests\test_r12_subscription_commands.py tests\test_r12_subscription_foundation.py tests\test_identity_schema_migration.py tests\test_r11_learning_catalog_migration.py tests\test_application_target_role_integrity_migration.py tests\test_employer_recruitment_workspace.py tests\test_employer_job_publication_lifecycle.py tests\test_security_and_routes.py tests\test_organization_authorization.py tests\test_retained_fixture_safety_contract.py tests\test_r11_catalog_contract.py tests\test_r11_recommendations.py tests\test_r11_frontend_contract.py; $code=$LASTEXITCODE } catch { if ($code -eq 0) { $code=1 }; Write-Output ('r123_compat_run=FAIL; reason=' + $_.Exception.Message) } finally { Remove-Item Env:TEST_DATABASE_URL,Env:ALLOW_DISPOSABLE_DATABASE_RESET,Env:PAYMENT_WEBHOOK_OFFLINE_ENABLED,Env:PAYMENT_WEBHOOK_SIGNING_KEY,Env:PAYMENT_WEBHOOK_SIGNING_KEY_ID -ErrorAction SilentlyContinue; [Environment]::SetEnvironmentVariable('TEST_DATABASE_URL',$null,'Process'); [Environment]::SetEnvironmentVariable('ALLOW_DISPOSABLE_DATABASE_RESET',$null,'Process') }; exit $code"
```

## Historical R12.3 causal-expiry correction (superseded, 2026-12-21)

Owner focused runtime reported **38 passed, 1 failed and 7 warnings in 24.61
seconds**. Source tracing confirmed the failure is in the webhook service:
causal ordering was scoped only to `PaymentReconciliation` for the incoming
payment ID. A delayed capture could use a new payment ID, receive a fresh
sequence-zero reconciliation and renew an effectively expired subscription
despite the aggregate's prior revision 3. The service now computes the maximum
prior `PaymentEvent.provider_revision` for the locked subscription and takes
the stricter value with the payment-local sequence before any lifecycle effect.
The controlled clock is passed through candidate and employer entitlement
resolution; persisted `EXPIRED` status remains terminal. The lifecycle test
proves the delayed event leaves `period_end` unchanged and separately checks a
persisted terminal expiry.

Local evidence is compilation PASS, 39-test collection PASS, 20
database-independent parser/command tests PASS, migration integrity **18/18
PASS**, and `git diff --check` PASS. The guarded PostgreSQL runtime is
BLOCKED here because `TEST_DATABASE_URL` is absent. Run the existing guarded
39-test command below; do not close R12.3 until it passes and broader
compatibility verification is completed.

## R12.3 webhook lifecycle correction (2026-12-21)

Owner disposable-PostgreSQL evidence reached **130 passed, 3 failed and 11
warnings in 278.44 seconds**. Historical migration-boundary/isolation errors
are resolved. Three remaining failures were audited against the real service:

1. A conflicting payload for an existing provider event was incorrectly
   persisted as `RECONCILIATION_REQUIRED`; the conflict path now rolls back and
   preserves the valid event's `APPLIED` processing/evidence.
2. The expiry test wrote `period_end` before `period_start`; it now evaluates a
   valid period at a controlled future instant and verifies the real expired
   entitlement plus stale-revision denial.
3. Concurrent exact deliveries could both miss the initial event-id lookup;
   after aggregate locking, the service now rechecks the event identity and
   replays an exact winner. A distinct event reusing the payment identity still
   fails closed. Worker results, exceptions and thread completion are asserted.

Changed implementation/tests are `app/services/payment_webhook_service.py`,
`app/services/subscription_service.py` and
`tests/test_r12_webhook_lifecycle.py`. Local compilation, 18/18 migration
hashes and diff checks pass; disposable PostgreSQL is unavailable here, so the
focused runtime gate remains BLOCKED. Run the four-module 39-test owner command
below before any broader aggregate. The prior 161-to-133 manifest reduction
excludes the separately accepted R11 catalog/recommendation/frontend contract
modules; their current collection is 27 tests (the historical count included
one additional frontend contract before its final inventory). The prior 161
run did not retain a complete module manifest, so the final one-test historical
difference is not independently reconstructable and must not be treated as an
unverified exclusion.
The prior correction missed the first defect because it checked conflict
rejection but not preservation of the applied processing row; it missed the
third because exception capture did not close the pre-lock event-id race.

### Historical owner action (superseded)

Execute the guarded 39-test command below. Stop on any database identity,
isolation, ledger, webhook, concurrency or entitlement failure.

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "$required=@('SJSG_PYTEST_DATABASE_URL','SJSG_PYTEST_DATABASE_NAME'); & '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; $missing=@($required | Where-Object { [string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($_,'Process')) }); if ($missing.Count -gt 0) { Write-Output ('r123_missing_environment=' + ($missing -join ',')); exit 2 }; $keyBytes=New-Object byte[] 32; $rng=[Security.Cryptography.RandomNumberGenerator]::Create(); try { $rng.GetBytes($keyBytes); $env:PAYMENT_WEBHOOK_SIGNING_KEY=[Convert]::ToBase64String($keyBytes) } finally { $rng.Dispose(); [Array]::Clear($keyBytes,0,$keyBytes.Length) }; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME + '@127.0.0.1:55432'; $env:PAYMENT_WEBHOOK_OFFLINE_ENABLED='1'; $env:PAYMENT_WEBHOOK_SIGNING_KEY_ID='r12-offline-v1'; $code=0; try { Write-Output 'r123_expected_tests=39'; & .\.venv\Scripts\python.exe .\scripts\pytest_database_guard.py; if ($LASTEXITCODE -ne 0) { $code=$LASTEXITCODE; throw 'pytest_database_guard failed' }; & .\.venv\Scripts\python.exe .\scripts\verify_migration_hashes.py; if ($LASTEXITCODE -ne 0) { $code=$LASTEXITCODE; throw 'migration hash verification failed' }; & .\.venv\Scripts\python.exe -m pytest -vv tests\test_r12_webhook_lifecycle.py tests\test_r12_payment_webhooks.py tests\test_r12_subscription_commands.py tests\test_r12_subscription_foundation.py; $code=$LASTEXITCODE } catch { if ($code -eq 0) { $code=1 }; Write-Output ('r123_owner_run=FAIL; reason=' + $_.Exception.Message) } finally { Remove-Item Env:TEST_DATABASE_URL,Env:ALLOW_DISPOSABLE_DATABASE_RESET,Env:PAYMENT_WEBHOOK_OFFLINE_ENABLED,Env:PAYMENT_WEBHOOK_SIGNING_KEY,Env:PAYMENT_WEBHOOK_SIGNING_KEY_ID -ErrorAction SilentlyContinue; [Environment]::SetEnvironmentVariable('TEST_DATABASE_URL',$null,'Process'); [Environment]::SetEnvironmentVariable('ALLOW_DISPOSABLE_DATABASE_RESET',$null,'Process') }; exit $code"
```

## R12.3 expanded lifecycle regression correction (2026-12-21)

The owner expanded disposable-PostgreSQL run reported **111 passed, 13 failed,
37 errors and 12 warnings in 20.55 seconds**. Source and fixture review
confirmed two shared causes: monthly premium seed data was tested as annual,
the intentional `PLAN_VERSION_MISMATCH` rejection was treated as a returned
result, and several direct test fixture mutations omitted the required
`state_version`/`updated_at` increment. Those tests now follow the authoritative
migration-18 trigger and period interval without weakening production logic.

The lifecycle module commits immutable financial evidence, so ordinary row
cleanup would violate the production evidence guard. Its module fixture now
rebuilds the public schema before and after the tests only when the pytest
session has already proven the isolated `sjsg_pytest_*` database identity, then
reapplies the current migration-18 schema before historical-boundary modules
continue. This prevents
legitimate lifecycle evidence from contaminating later downgrade tests without
deleting evidence or bypassing triggers. Concurrent worker exceptions are
captured and asserted explicitly; the stale-refund case uses a lower causal
revision with no unnecessary parent lookup.
The lifecycle fixture uses the shared `SYNTHETIC_PASSWORD_HASH`, avoiding the
inline bcrypt literal that would fail the identity migration compatibility
scanner in the aggregate.

Earlier audits missed these conditions because they collected or ran the
focused contracts separately; only the combined runtime exposed immutable
evidence contaminating historical downgrades and direct fixture updates being
rejected by the PostgreSQL optimistic-version trigger.

Local checks: lifecycle collection **12 tests**, combined focused collection
**39 tests**, and the expanded manifest was previously collected at **161
tests**; the current full-import retry is blocked locally by a missing
`pyotp` dependency. Python compilation, migration hashes **18/18 PASS**, and
`git diff --check` PASS. Guarded PostgreSQL execution is BLOCKED in
this environment because `TEST_DATABASE_URL` is absent; no database, retained
fixture or DPAPI vault was accessed. R12.3 remains OPEN/BLOCKED pending the
owner run below.

Historical owner command (superseded; run only in a new Windows session with the approved disposable
database; the pytest bootstrap resets residual disposable evidence; expected
collection is **133 tests**):

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "$required=@('SJSG_PYTEST_DATABASE_URL','SJSG_PYTEST_DATABASE_NAME'); & '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; $missing=@($required | Where-Object { [string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($_,'Process')) }); if ($missing.Count -gt 0) { Write-Output ('r123_missing_environment=' + ($missing -join ',')); exit 2 }; $keyBytes=New-Object byte[] 32; $rng=[Security.Cryptography.RandomNumberGenerator]::Create(); try { $rng.GetBytes($keyBytes); $env:PAYMENT_WEBHOOK_SIGNING_KEY=[Convert]::ToBase64String($keyBytes) } finally { $rng.Dispose(); [Array]::Clear($keyBytes,0,$keyBytes.Length) }; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME + '@127.0.0.1:55432'; $env:PAYMENT_WEBHOOK_OFFLINE_ENABLED='1'; $env:PAYMENT_WEBHOOK_SIGNING_KEY_ID='r12-offline-v1'; $code=0; try { Write-Output 'r123_expected_tests=133'; & .\.venv\Scripts\python.exe .\scripts\pytest_database_guard.py; if ($LASTEXITCODE -ne 0) { $code=$LASTEXITCODE; throw 'pytest_database_guard failed' }; & .\.venv\Scripts\python.exe .\scripts\verify_migration_hashes.py; if ($LASTEXITCODE -ne 0) { $code=$LASTEXITCODE; throw 'migration hash verification failed' }; & .\.venv\Scripts\python.exe -m pytest -vv tests\test_r12_webhook_lifecycle.py tests\test_r12_payment_webhooks.py tests\test_r12_subscription_commands.py tests\test_r12_subscription_foundation.py tests\test_identity_schema_migration.py tests\test_r11_learning_catalog_migration.py tests\test_application_target_role_integrity_migration.py tests\test_employer_recruitment_workspace.py tests\test_employer_job_publication_lifecycle.py tests\test_security_and_routes.py tests\test_organization_authorization.py tests\test_retained_fixture_safety_contract.py; $code=$LASTEXITCODE } catch { if ($code -eq 0) { $code=1 }; Write-Output ('r123_owner_run=FAIL; reason=' + $_.Exception.Message) } finally { Remove-Item Env:TEST_DATABASE_URL,Env:ALLOW_DISPOSABLE_DATABASE_RESET,Env:PAYMENT_WEBHOOK_OFFLINE_ENABLED,Env:PAYMENT_WEBHOOK_SIGNING_KEY,Env:PAYMENT_WEBHOOK_SIGNING_KEY_ID -ErrorAction SilentlyContinue; [Environment]::SetEnvironmentVariable('TEST_DATABASE_URL',$null,'Process'); [Environment]::SetEnvironmentVariable('ALLOW_DISPOSABLE_DATABASE_RESET',$null,'Process') }; exit $code"
```

Stop on any database guard, migration ledger, authorization, concurrency,
causal-order, downgrade or privacy failure. Do not run this against the main or
retained browser database; R12.4 remains unimplemented.

## R12.3 owner evidence and R12.4 preflight (2026-12-21)

Owner reports the R12.3 offline run at **90 passed, 0 failed and 7 warnings in
127.93 seconds**, with ephemeral signing-key configuration successful and
migration integrity **18/18 PASS**. The key is process-local and generated only
for the guarded offline run; no DPAPI credential, database, retained fixture or
production setting was mutated. The seven warnings are non-blocking maintenance
debt, with exact warning text not supplied.

Do not claim R12.3 CLOSED until the owner identifies evidence for each required
acceptance category: concurrency, causal ordering, replay/conflicting event
identity, refunds, reversals, chargebacks, crash recovery and fail-closed
entitlement behavior. Current source-level tests visibly cover bounded parsing,
signature/key rotation, offline configuration and route contracts, but that
inspection alone cannot certify the lifecycle matrix. R12.3 is therefore
OPEN/BLOCKED for this reconciliation.

R12.4 preflight is at
`docs/R12_4_ENTITLEMENT_FRONTEND_PREFLIGHT.md`; it is ready for owner review
only. The next action is either (a) provide the named R12.3 lifecycle test
evidence and close R12.3, or (b) authorize the R12.3 focused behavioral gap
work. Do not implement R12.4, alter migration 18, upgrade the retained
fixture, activate providers or run a full aggregate from this checkpoint.

### Acceptance-gap correction and owner gate

The original visible R12.3/R12.2 focused collection was 27 tests; the owner’s
90-test result had no function-level manifest, so lifecycle coverage could not
be reconciled. Added `tests/test_r12_webhook_lifecycle.py` with 12 real
PostgreSQL behavioral tests. The combined focused set now collects **39 tests**
and explicitly names the capture/authorization boundary, renewal/expiry,
replay/conflict identity, amount/currency/plan mismatch, cross-tenant
association, causal gaps/out-of-order delivery, concurrent duplicate delivery,
concurrent cancellation versus capture, payment failure, partial/full refund,
over-refund, reversal, chargeback, stale-processing recovery, immutable evidence and free
candidate/employer entitlement denial. The expanded compatibility manifest
collects **161 tests** without the database session guard and includes the
R11/R10 historical, free-workflow and fixture contracts.

The audit corrected one production defect in
`app/services/subscription_service.py`: `RECONCILIATION_REQUIRED` could expose
premium features when no reconciliation evidence row existed. Both candidate
and organization entitlement reads now return the free plan for that state.

Local gates: compilation, 39-test collection, migration hashes 18/18 and diff
check PASS; database-independent parser/command tests 20 passed with six
non-blocking Starlette warnings. Guarded PostgreSQL execution is BLOCKED by
missing `TEST_DATABASE_URL`; no database or retained fixture was touched.
The next owner run must execute the explicit 39-test command below and report
`pytest_database_guard=PASS`, `immutable_migration_hashes=PASS 18/18` and all
39 tests before formal R12.3 closure.

Historical owner command (superseded; new Windows CMD, disposable PostgreSQL only; do not point it at
the retained fixture or main database):

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "$required=@('SJSG_PYTEST_DATABASE_URL','SJSG_PYTEST_DATABASE_NAME'); & '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; $missing=@($required | Where-Object { [string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($_,'Process')) }); if ($missing.Count -gt 0) { Write-Output ('r123_missing_environment=' + ($missing -join ',')); exit 2 }; $keyBytes=New-Object byte[] 32; $rng=[Security.Cryptography.RandomNumberGenerator]::Create(); try { $rng.GetBytes($keyBytes); $env:PAYMENT_WEBHOOK_SIGNING_KEY=[Convert]::ToBase64String($keyBytes) } finally { $rng.Dispose(); [Array]::Clear($keyBytes,0,$keyBytes.Length) }; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME + '@127.0.0.1:55432'; $env:PAYMENT_WEBHOOK_OFFLINE_ENABLED='1'; $env:PAYMENT_WEBHOOK_SIGNING_KEY_ID='r12-offline-v1'; $code=0; try { Write-Output 'r123_test_manifest=tests/test_r12_webhook_lifecycle.py tests/test_r12_payment_webhooks.py tests/test_r12_subscription_commands.py tests/test_r12_subscription_foundation.py tests/test_identity_schema_migration.py tests/test_r11_learning_catalog_migration.py tests/test_security_and_routes.py tests/test_organization_authorization.py tests/test_retained_fixture_safety_contract.py'; & .\.venv\Scripts\python.exe .\scripts\pytest_database_guard.py; if ($LASTEXITCODE -ne 0) { $code=$LASTEXITCODE; throw 'pytest_database_guard failed' }; & .\.venv\Scripts\python.exe .\scripts\verify_migration_hashes.py; if ($LASTEXITCODE -ne 0) { $code=$LASTEXITCODE; throw 'migration hash verification failed' }; & .\.venv\Scripts\python.exe -m pytest -vv tests\test_r12_webhook_lifecycle.py tests\test_r12_payment_webhooks.py tests\test_r12_subscription_commands.py tests\test_r12_subscription_foundation.py tests\test_identity_schema_migration.py tests\test_r11_learning_catalog_migration.py tests\test_security_and_routes.py tests\test_organization_authorization.py tests\test_retained_fixture_safety_contract.py; $code=$LASTEXITCODE } catch { if ($code -eq 0) { $code=1 }; Write-Output ('r123_owner_run=FAIL; reason=' + $_.Exception.Message) } finally { Remove-Item Env:TEST_DATABASE_URL,Env:ALLOW_DISPOSABLE_DATABASE_RESET,Env:PAYMENT_WEBHOOK_OFFLINE_ENABLED,Env:PAYMENT_WEBHOOK_SIGNING_KEY,Env:PAYMENT_WEBHOOK_SIGNING_KEY_ID -ErrorAction SilentlyContinue; [Environment]::SetEnvironmentVariable('TEST_DATABASE_URL',$null,'Process'); [Environment]::SetEnvironmentVariable('ALLOW_DISPOSABLE_DATABASE_RESET',$null,'Process') }; exit $code"
```

Stop on any guard, ledger, database identity, migration, fixture, privacy or
test failure. `-vv` prints function identifiers but no payloads or secrets;
the signing key is process-local and removed in `finally`.

## R12.2 offline implementation handoff (2026-12-20)

R12.1 is **CLOSED/PASS** on owner-confirmed guarded disposable-PostgreSQL
evidence: the expanded run recorded **112 passed, 1 failed and 6 warnings in
192.29 seconds**, the historical ownership assertion was corrected test-only,
and the final targeted regression recorded **58/58 passed in 215.82 seconds**
with `pytest_database_guard=PASS`. Immutable migration verification is
**18/18 PASS** with all seventeen predecessors unchanged; migration 18 SHA-256
is `263acfdc3e34e6f4a5936506584bf678504c0ffa2e925aedddea6b17a2920d5f`.

The retained browser fixture remains intentionally at migration 17. The
current disposable schema is migration 18, and no retained-fixture upgrade,
provider activation or production monetization follows from this closure.
R12.2 offline implementation is formally **CLOSED/PASS** on owner-confirmed
guarded evidence: the corrected final regression recorded **81/81 passed in
223.35 seconds**, with one non-blocking warning, and migration integrity is
**18/18 PASS**. Changed implementation files are
`app/services/payment_adapter.py`,
`app/services/subscription_command_service.py`,
`app/api/subscription_api.py`, `app/schemas/subscription.py`, and the focused
contract module `tests/test_r12_subscription_commands.py`; no migration file
was changed. Candidate mutations derive identity from the session and require
CSRF. Employer mutations lock an active VERIFIED organization and active OWNER
membership and require recent TOTP/CSRF. Durable command rows are committed
before the adapter call, exact retries recheck authorization and payload hash,
and ambiguous outcomes remain UNKNOWN until explicit owner reconciliation.

The initial owner runtime reached **75 passed, 1 failed and 1 warning in 223.35 seconds**;
migration hashes were **18/18 PASS**. The failure was a stale exact source
string that expected the pre-snapshot `subscription.public_id` spelling. The
test now verifies the durable commit boundary behaviorally for checkout and
cancel, lock ordering structurally, interruption after adapter success, and
reconciliation with ORM-expiration protection. Review also corrected a real
reconciliation defect by capturing command ID/state/provider reference before
the UNKNOWN commit and committing before both adapter lookup paths, preventing
an implicit SQLAlchemy transaction during lookup or result persistence.

Local evidence after the correction: compile PASS; **19 focused tests
collected**; migration hashes 18/18 PASS with all predecessors unchanged; diff
check PASS. The corrected guarded PostgreSQL suite is accepted on the owner
81/81 result; no database, retained fixture, DPAPI vault or network provider
was accessed by this documentation update. The retained browser fixture
remains at migration 17.

Historical next action (superseded): obtain separate owner approval for the
R12.3 preflight. The current handoff below records the approved implementation;
no provider activation or production monetization follows from R12.2 closure.

## R12.3 offline payment lifecycle handoff (2026-12-20)

R12.3 implementation is **PRESENT/OPEN pending owner runtime verification**.
The new signed webhook service verifies original bounded bytes and the
canonical HTTP path/key binding before parsing, uses provider-scoped immutable event digests, keeps processing/reconciliation
state separate, and applies capture-only entitlement with fail-closed expiry,
refund, reversal and chargeback handling. The route is disabled unless the
non-production offline setting and signing key are explicitly configured;
production rejects payment webhook activation. No migration 19 or retained
fixture operation was performed.

Changed files: `app/core/config.py`, `app/main.py`,
`app/services/payment_webhook_service.py`, `app/services/subscription_service.py`,
`app/api/subscription_api.py`, `app/schemas/subscription.py`,
`tests/test_r12_payment_webhooks.py`, and updated R12 route contracts. The
service now uses the existing `payment_events.id` BIGSERIAL as local ingestion
order, allowlists offline provider keys, preserves repeated payment
references for refund/reversal evidence, rejects unknown causal parents and
causal gaps, and exposes explicit stale-processing recovery without replaying
financial effects. Local evidence is Python compilation PASS, 27 focused tests
collected, the database-independent parser/signature contract PASS, OpenAPI
route contract PASS, migration hashes 18/18
PASS and `git diff --check` PASS. The guarded PostgreSQL lifecycle suite must
verify duplicate/conflicting events, capture/renewal, causal ordering,
refunds/reversals/chargebacks, concurrency, stale-processing recovery, crash
boundaries, entitlement denial and free-workflow compatibility before R12.3
can close. PostgreSQL execution is BLOCKED here because `TEST_DATABASE_URL` is
absent; no database or retained fixture was accessed.

Runtime provisioning root cause: the DPAPI vault schema deliberately has no
`SJSG_R12_WEBHOOK_SIGNING_KEY`, but the previous command required that
persistent variable after restore. The corrected owner command reports missing
database variables by name only and creates a cryptographically secure,
process-local 32-byte signing key. It never mutates the vault, preserves all
existing credentials, and removes the temporary key and database variables in
`finally`. A focused regression now proves an enabled context with missing key
material rejects signatures rather than generating or accepting a replacement.

Historical owner command (superseded; do not run until the disposable PostgreSQL authority is
available). The webhook signing key is generated ephemerally inside this
process; it is never persisted to or restored from the DPAPI vault:

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "& '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; $required=@('SJSG_PYTEST_DATABASE_URL','SJSG_PYTEST_DATABASE_NAME'); $missing=@($required | Where-Object { [string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($_,'Process')) }); if ($missing.Count -gt 0) { Write-Output ('r123_missing_environment=' + ($missing -join ',')); throw 'Missing guarded disposable database environment' }; Write-Output 'r123_environment=PASS; webhook_signing_key=ephemeral'; $keyBytes=New-Object byte[] 32; $rng=[Security.Cryptography.RandomNumberGenerator]::Create(); try { $rng.GetBytes($keyBytes); $env:PAYMENT_WEBHOOK_SIGNING_KEY=[Convert]::ToBase64String($keyBytes) } finally { $rng.Dispose(); [Array]::Clear($keyBytes,0,$keyBytes.Length) }; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME + '@127.0.0.1:55432'; $env:PAYMENT_WEBHOOK_OFFLINE_ENABLED='1'; $env:PAYMENT_WEBHOOK_SIGNING_KEY_ID='r12-offline-v1'; try { .\.venv\Scripts\python.exe .\scripts\pytest_database_guard.py; if ($LASTEXITCODE -ne 0) { $code=$LASTEXITCODE; exit $code }; .\.venv\Scripts\python.exe .\scripts\verify_migration_hashes.py; if ($LASTEXITCODE -ne 0) { $code=$LASTEXITCODE; exit $code }; .\.venv\Scripts\python.exe -m pytest -q tests\test_r12_payment_webhooks.py tests\test_r12_subscription_commands.py tests\test_r12_subscription_foundation.py tests\test_identity_schema_migration.py tests\test_r11_learning_catalog_migration.py tests\test_security_and_routes.py tests\test_organization_authorization.py tests\test_retained_fixture_safety_contract.py; $code=$LASTEXITCODE } finally { Remove-Item Env:TEST_DATABASE_URL,Env:ALLOW_DISPOSABLE_DATABASE_RESET,Env:PAYMENT_WEBHOOK_OFFLINE_ENABLED,Env:PAYMENT_WEBHOOK_SIGNING_KEY,Env:PAYMENT_WEBHOOK_SIGNING_KEY_ID -ErrorAction SilentlyContinue }; exit $code"
```

Required markers are `pytest_database_guard=PASS`, `immutable_migration_hashes=PASS
18/18`, and a zero pytest exit code. Stop on any guard, ledger, migration,
fixture, authorization, causal-order, reconciliation or privacy failure. This
command must not be pointed at the retained browser database or the main
database.

The following command is retained as a historical audit artifact only; it is
not a current action and must not be rerun solely for R12.2 closure.

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "& '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; if ([string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_URL) -or [string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_NAME)) { throw 'Missing guarded pytest database environment' }; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME + '@127.0.0.1:55432'; .\.venv\Scripts\python.exe .\scripts\pytest_database_guard.py; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; .\.venv\Scripts\python.exe .\scripts\verify_migration_hashes.py; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; .\.venv\Scripts\python.exe -m pytest -q tests\test_r12_subscription_commands.py tests\test_r12_subscription_foundation.py tests\test_identity_schema_migration.py tests\test_r11_learning_catalog_migration.py tests\test_security_and_routes.py tests\test_organization_authorization.py tests\test_retained_fixture_safety_contract.py; $code=$LASTEXITCODE; Remove-Item Env:TEST_DATABASE_URL,Env:ALLOW_DISPOSABLE_DATABASE_RESET -ErrorAction SilentlyContinue; exit $code"
```

## Historical R12.1 ownership-boundary correction checkpoint (superseded)

The expanded owner run reported **112 passed, 1 failed and 6 warnings in
192.29 seconds**. The sole failure is the identity migration historical
ownership assertion; the four earlier R12.1 failures are resolved.

`tests/test_identity_schema_migration.py` deliberately uses
`upgrade_catalog_history`, so its `after` schema ends at migration
`20261211_01_catalog_lifecycle_evidence_integrity`, not the current migration
18. `HISTORICAL_MIGRATION_OWNED_TABLES` was subtracting R9-R11 table groups but
not R12.1. The six missing historical-boundary exclusions were
`subscription_plans`, `subscriptions`, `payment_events`,
`payment_event_processing`, `payment_reconciliation` and
`subscription_commands`. The correction derives all post-catalog declared
`_TABLES` from the ordered runner (including migration 18), rather than
maintaining a hand-copied list; migration code and all 18 hashes remain
unchanged.

The repository audit found no other historical ownership set using the current
registry this way. Migration-specific tests use `set(migration._TABLES) <=
MIGRATION_OWNED_TABLES`, and historical suites use explicit
`upgrade_catalog_history`, `upgrade_provenance_history` or
`restore_history_through` boundaries. Local compile/hash/diff checks remain
PASS; pytest is blocked here because guarded `TEST_DATABASE_URL` is absent.
The targeted ownership/compatibility collection succeeds with **58 tests**,
and a direct import contract confirms the migration-18 table group is excluded
from the catalog-boundary set.

### Historical owner action (superseded)

Run the targeted disposable-PostgreSQL command below. It covers the corrected
identity boundary plus adjacent migration ownership/ledger contracts; do not
rerun the already passing 112-test expansion or begin R12.2 until it passes.

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "& '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; if ([string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_URL) -or [string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_NAME)) { throw 'Missing guarded pytest database environment' }; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME + '@127.0.0.1:55432'; .\.venv\Scripts\python.exe .\scripts\pytest_database_guard.py; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; .\.venv\Scripts\python.exe .\scripts\verify_migration_hashes.py; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; .\.venv\Scripts\python.exe -m pytest -q tests\test_identity_schema_migration.py tests\test_r11_learning_catalog_migration.py tests\test_r11_catalog_contract.py tests\test_r12_subscription_foundation.py tests\test_retained_fixture_safety_contract.py; $code=$LASTEXITCODE; Remove-Item Env:TEST_DATABASE_URL,Env:ALLOW_DISPOSABLE_DATABASE_RESET -ErrorAction SilentlyContinue; exit $code"
```

## Historical R12.1 focused regression correction checkpoint (superseded)

The previous owner run reached **57 passed, 4 failed and 6 warnings in 50.59
seconds**. R12.1 was **OPEN/BLOCKED at that earlier checkpoint**. The failures were traced as follows:

1. The server-owned plan seed is valid: candidate premium contains
   `PREMIUM_HISTORY_VIEW`, employer premium contains
   `PREMIUM_OPERATIONAL_SUMMARIES`, and employer plans do not require the
   candidate-only `CORE_AUTH` feature. The test now checks the audience-specific
   matrix and INR price snapshots rather than applying a candidate invariant to
   employers.
2. The entitlement API/schema contract uses `EXPIRED` and
   `RECONCILIATION_REQUIRED`; `PERIOD_EXPIRED` and
   `PLAN_RECONCILIATION_REQUIRED` were stale source-test labels. The test now
   inserts disposable expired and plan-version-mismatched subscriptions and
   proves both return the free plan tier/features without premium access.
3. `test_r11_learning_catalog_migration.py` called `upgrade_through` without
   importing it. The import is restored from `tests.migration_test_helpers`.
4. Its latest-schema seed case restored migration 16 and called production
   `upgrade_all()`, which correctly applied migrations 17 and 18. It now calls
   `upgrade_through(..., migration.VERSION)` for the intended R11 boundary; the
   fixture teardown still restores migration 18.

The adjacent migration audit found only intentional current-schema uses of
`upgrade_all()` and intentional historical aliases (`upgrade_catalog_history`,
`upgrade_provenance_history`). Migration-18 guards, route allowlists, seed
timestamps, ORM ownership, retained R11 boundary and synthetic password hashes
were checked and require no production change. Migration 18 remains
`263acfdc3e34e6f4a5936506584bf678504c0ffa2e925aedddea6b17a2920d5f`, with
**18/18 hashes PASS** and all 17 predecessors unchanged.

Local compile/hash/diff checks pass and the database-independent retained-fixture
contract module collects **26 tests**. Pytest execution is blocked in this
process by missing `pyotp` and guarded `TEST_DATABASE_URL`; no database,
retained fixture or DPAPI operation ran.

### Historical owner action (superseded)

Run the guarded focused command below. Stop on any database identity, isolation,
ledger, migration, constraint or compatibility failure; do not begin R12.2 or a
full aggregate until this focused run passes.

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "& '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; if ([string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_URL) -or [string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_NAME)) { throw 'Missing guarded pytest database environment' }; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME + '@127.0.0.1:55432'; .\.venv\Scripts\python.exe .\scripts\pytest_database_guard.py; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; .\.venv\Scripts\python.exe .\scripts\verify_migration_hashes.py; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; .\.venv\Scripts\python.exe -m pytest -q tests\test_r12_subscription_foundation.py tests\test_r11_catalog_contract.py tests\test_r11_learning_catalog_migration.py tests\test_employer_recruitment_workspace.py tests\test_employer_candidate_submissions.py tests\test_job_provenance_compatibility.py tests\test_learning_progress_integrity.py tests\test_security_and_routes.py tests\test_retained_fixture_safety_contract.py tests\test_identity_schema_migration.py tests\test_r11_credentials.py; $code=$LASTEXITCODE; Remove-Item Env:TEST_DATABASE_URL,Env:ALLOW_DISPOSABLE_DATABASE_RESET -ErrorAction SilentlyContinue; exit $code"
```

## Historical R12.1 offline implementation checkpoint (superseded)

Implemented the approved R12.1 boundary only. Added migration
`20261220_01_subscription_payment_foundation` (six tables), ORM ownership,
server-owned INR plan seed, derived read-only entitlement service and the
three approved GET routes. Current migration guards/manifests now expect 18;
historical tests use explicit migration boundaries and the retained browser
fixture remains a separately protected older boundary. No checkout, webhook,
refund, affiliate or live-provider code was added.

Local checks: Python compilation PASS; ORM import PASS; immutable migration
hashes **18/18 PASS (17 predecessors unchanged)**; `git diff --check` PASS.
Migration 18 SHA-256 is
`263acfdc3e34e6f4a5936506584bf678504c0ffa2e925aedddea6b17a2920d5f`.
Normal guarded PostgreSQL execution is BLOCKED because `TEST_DATABASE_URL`
and DPAPI authority are unavailable in this process. No database, retained
fixture, provider or DPAPI mutation was performed.

### Historical owner action (superseded)

Run the guarded disposable PostgreSQL R12.1 command in the final report. Stop
on any identity, ledger, migration, constraint, downgrade or compatibility
failure. The later owner-confirmed closure supersedes that temporary pending
state; do not start R12.2 without its separate approval.

## R11 closure checkpoint (2026-12-20)

R11.1-R11.5 and aggregate R11 are formally **CLOSED/PASS**. Owner evidence:
full backend aggregate **772 passed, 9 warnings in 1121.60 seconds**; full
browser workflow PASS; targeted PostgreSQL regression **59/59 PASS**; migration
integrity **17/17 PASS**; retained-fixture backup, verification, upgrade,
provisioning and focused R11 browser acceptance PASS. The nine warnings,
including Starlette TestClient deprecations, are non-blocking
framework-maintenance debt.

The active-roadmap completion is **11/14 high-level batches = 78.6% (79%
rounded)**. R12 subscription/payment preflight is the next authorized planning
task. Production activation, live providers, monetization and automatic
credential verification remain blocked by their release gates. Historical
boundary-helper and shared-password-hash corrections are recorded as
preventive compatibility lessons for R12-R14.
The implementation-ready, documentation-only proposal is
`docs/R12_SUBSCRIPTION_PAYMENT_PREFLIGHT.md`; it awaits owner architecture,
business, privacy, security, provider and compliance approval. No R12
application, migration, provider or database work has started.
Older OPEN/BLOCKED R11 entries below are retained as chronological audit
history and are superseded by this closure checkpoint.

## Historical regression compatibility correction checkpoint (2026-12-20)

This investigation checkpoint is retained for audit history; the R11 closure
checkpoint above supersedes its temporary OPEN/BLOCKED status.

Owner aggregate evidence was **769 passed, 3 failed, 9 warnings**. Investigation
confirmed two historical-boundary test defects and one synthetic-fixture defect:

1. `tests/test_employer_recruitment_workspace.py` intentionally restores to the
   R10.4 migration-16 boundary, but its exact-boundary assertions called the
   production `upgrade_all()` runner. Since `upgrade_all()` now includes R11
   migration 17, credential tables were reapplied and compared against the
   migration-16 expectations. Both exact assertions now call
   `upgrade_through(engine, migration.VERSION)`; fixture teardown restores the
   latest migration 17 schema. Populated-schema downgrade protection,
   deterministic submission backfill and consent evidence assertions remain
   intact.
2. `tests/test_identity_schema_migration.py` scans all synthetic user fixtures
   for the shared bcrypt compatibility hash. Seven `password_hash="synthetic"`
   literals in `tests/test_r11_credentials.py` were the sole offenders. They
   now import and use `SYNTHETIC_PASSWORD_HASH` from
   `tests.synthetic_identity`; no allowlist or password verification weakening
   was added.

The prior compatibility audit missed these because it did not execute the
affected PostgreSQL tests, did not inspect the exact restore-then-upgrade call
pair, and the password-hash scan only runs as part of the aggregate. Local
checks after correction: **37 tests collected**, direct hash compatibility
check PASS, Python compilation PASS, immutable hashes **17/17 PASS**, and
`git diff --check` PASS (only existing line-ending warnings). No database,
retained fixture or DPAPI operation was performed.
Normal pytest execution is unavailable in this process because the repository
session guard requires `TEST_DATABASE_URL`; it stopped before any database
access. The direct password-compatibility function and collection checks above
were the available database-independent evidence.

### Guarded owner rerun (disposable PostgreSQL only)

Run from a fresh Windows CMD with the approved disposable PostgreSQL authority
available; do not point `TEST_DATABASE_URL` at a development or main database:

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "& '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; if ([string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_URL) -or [string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_NAME)) { throw 'Missing guarded pytest database environment' }; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME + '@127.0.0.1:55432'; .\.venv\Scripts\python.exe .\scripts\pytest_database_guard.py; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; .\.venv\Scripts\python.exe .\scripts\verify_migration_hashes.py; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; .\.venv\Scripts\python.exe -m pytest -q tests\test_employer_recruitment_workspace.py tests\test_identity_schema_migration.py tests\test_r11_credentials.py tests\test_employer_candidate_submissions.py tests\test_r11_learning_catalog_migration.py; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; Remove-Item Env:TEST_DATABASE_URL,Env:ALLOW_DISPOSABLE_DATABASE_RESET -ErrorAction SilentlyContinue"
```

The command currently collects **59 tests** across the three failing modules and
the adjacent R10.3/R11.1 migration contracts. Expected stop/pass markers are
`pytest_database_guard=PASS`, all 59 collected tests completing with zero
failures, and `immutable_migration_hashes=PASS
17/17` where enabled by the repository guard. Stop immediately on any database
identity, migration-ledger, isolation, or test failure. This command has not
been executed by Codex; R11 remains **BLOCKED** until owner runtime evidence
passes.

## R11 cross-module compatibility audit checkpoint (2026-12-20)

The owner aggregate stopped after the first 16 browser tests because the
historical administrator accessibility test still expected five tabs. The
current production dashboard intentionally has six tabs, including the R11
`Credential review` tab. `AdminDashboard.tsx:146-160` defines the exact
name/ID/panel triples for Overview, Users, Companies, Jobs, Credential review
and Audit log; `AdminTabPanel` at lines 55-64 supplies the matching `tabpanel`
role and `aria-labelledby` relationship.

`frontend/e2e/specs/navigation-accessibility.spec.ts` now asserts the six exact
tabs, unique IDs, exact `aria-controls`, panel role/label association,
keyboard traversal and responsive visibility. The historical source contract
`tests/test_r7_admin_tab_accessibility.py` was updated for the same intentional
six-tab surface, and `tests/test_r11_frontend_contract.py` now guards the
browser/source mapping. No application behavior or authorization was changed.

Audit result: all 23 browser specs were enumerated; route allowlists,
credential permissions, catalog metadata, theme consumers, fixture contracts
and migration assumptions were reviewed. The only confirmed stale current
contract was the five-tab assertion. Migration-16 references remain explicit
historical/retained-fixture boundaries; current guards and hashes remain
17/17. Owner evidence has five R11 browser tests and the first 16 aggregate
browser tests passing; the full backend aggregate is unavailable, so R11
remains **OPEN/BLOCKED**.

Local checks: focused R7/R10/R11 contract calls PASS, E2E TypeScript PASS,
frontend lint PASS, production build PASS, Python compilation PASS, Playwright
collection **23 tests PASS**, backend pytest collection **772 tests** (no
execution), migration hashes **17/17 PASS**, and diff check PASS. No database,
DPAPI, launcher or browser runtime operation was executed.

### Historical owner action (superseded)

Using the already verified retained fixture and launcher prerequisites, rerun
the complete guarded aggregate. Do not repeat backup, upgrade or provisioning:

```bat
test-all.cmd
```

Record the complete backend count and all 23 browser outcomes. Keep R11 open
until that clean aggregate genuinely passes.

## R11.5 final browser-contract audit checkpoint (2026-12-20)

The fourth owner browser workflow failed because the test asked for
`Save credential`, while the actual create/correct/resubmit editor renders the
bounded submit text `Save` (`frontend/src/pages/Credentials.tsx:145-175`). MUI's
dialog accessible name is correctly supplied by `DialogTitle` (`Add credential
claim`, `Correct self-reported credential` or `Resubmit credential claim`), so
the fix is a test contract correction, not a UI or security change.

The fifth workflow was audited proactively. `AdminDashboard.tsx:55-64` renders
the credential panel as `role="tabpanel"` with `aria-labelledby` pointing to
the `Credential review` tab; it is not a `region`. The browser spec now uses
the exact tabpanel name, checks `aria-selected=true`, the manual-review heading,
and that review/lifecycle controls are initially disabled until a server-issued
ID/version and recent-TOTP step-up are supplied. The fourth test also closes any
remaining dialog in `finally`.

`r11Diagnostics.ts` now reports sanitized dialog type/presence and submit
presence/enabled booleans for candidate/admin workflows. No entered values,
IDs, evidence URLs, headers, credentials or response bodies are emitted.

Local verification after these edits: **10 direct frontend contract checks
passed**, E2E TypeScript PASS, frontend lint PASS, production build PASS,
Python compilation PASS, Playwright collection **5 R11 / 23 total PASS**,
migration hashes **17/17 PASS**, and `git diff --check` PASS. PostgreSQL and
browser execution were intentionally not run in this process, so runtime
acceptance remains **BLOCKED**.

### Historical owner action (superseded)

Run the focused R11 spec from a fresh Windows CMD terminal after the existing
guarded launcher/fixture prerequisites are available:

```bat
call stop-dev.cmd
if errorlevel 1 exit /b %errorlevel%
set "SJSG_E2E_DIAGNOSTIC=1"
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "& '.\scripts\run-e2e.ps1' -Suite Full -TestFile r11-learning-credentials.spec.ts; if ($LASTEXITCODE) { exit $LASTEXITCODE }"
if errorlevel 1 exit /b %errorlevel%
```

Do not repeat backup, upgrade or provisioning; keep R11.5 open until this
focused run and one clean aggregate pass.

## R11.5 credential lifecycle browser checkpoint (2026-12-20)

The third R11 browser workflow failed on an empty action snapshot for the
retained SELF_REPORTED credential. This is confirmed as worker-scoped test
state leakage: the preceding credential-details dialog remained open, and
same-path `navigateInApp` returned without a reload. MUI made the underlying
credential cards inert/aria-hidden, so Playwright's visible button role query
returned `[]`; the backend list contract and authorization were not implicated.

The browser spec now closes that dialog in `finally`, reloads an already-open
`/credentials` route before each credential workflow, and asserts exact
state-to-action counts with web-first locators. SELF_REPORTED requires
`Correct claim`, `Request review` and `Withdraw`; terminal states require only
`Resubmit`; reviewed states retain only `Withdraw` and the non-issuer-confirmed
label. The diagnostic helper now reports sanitized navigation, branch,
loading/error, card/selection and authorized/rendered action counts.

Executed locally: nine R11 frontend contract functions, E2E TypeScript,
frontend lint and production build PASS; Playwright collection PASS (5 R11 /
23 total); Python compilation, migration hashes 17/17 and diff check PASS. No
database, DPAPI, server or browser runtime was executed here. Owner must run
the guarded focused R11 browser command and then one clean aggregate; R11.5
remains BLOCKED.

### Historical owner action (superseded)

With the already verified retained fixture and launcher prerequisites, run this
focused command from a fresh Windows CMD terminal. It stops on launcher failure,
lets the guarded runner restore its scoped environment and perform its existing
database/fixture/readiness checks, and does not reprovision or upgrade anything:

```bat
call stop-dev.cmd
if errorlevel 1 exit /b %errorlevel%
set "SJSG_E2E_DIAGNOSTIC=1"
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "& '.\scripts\run-e2e.ps1' -Suite Full -TestFile r11-learning-credentials.spec.ts; if ($LASTEXITCODE) { exit $LASTEXITCODE }"
if errorlevel 1 exit /b %errorlevel%
```

## R11.5 accessibility checkpoint (2026-12-20)

Owner runtime passed all infrastructure guards and the recommendation browser
test. The credential test reached `/credentials` and axe found
`.MuiButton-textWarning`. The exact cause was MUI default warning `#ed6c02`
against the light surface: **3.11:1** for normal text. Audit also found light
secondary `#008a72` at **4.30:1** and dark error `#f44336` with white contained
text at **3.68:1`.

`frontend/src/theme/theme.ts` now supplies semantic, contrast-safe warning,
secondary and dark-error tokens. Warning text/outlined controls, Chips,
Alerts, helper/status text and related roadmap consumers inherit the corrected
tokens; primary, success, safe links and focus outlines were checked and need
no change. New deterministic contrast contracts cover both themes.

Evidence: **20 local R11 contracts passed**, frontend typecheck/lint/build
passed, Playwright collection reports **23 tests**, migration hashes are
**17/17 PASS**, and diff validation passed. Browser runtime was not executed
here; the remaining three R11 tests were not reached by the owner run. Next
action is the guarded focused browser command, then aggregate acceptance.
R11.5 remains **BLOCKED**.

## R11.5 recommendation API/UI contract checkpoint (2026-12-20)

The latest owner browser response was HTTP 200/current-target/valid JSON. The
recommendation service had already selected both eligible synthetic groups, but
its pagination helper emitted a continuation cursor merely because another
group existed. The second request therefore returned an expected empty page;
this was a backend cursor bug, not a fixture eligibility failure. The helper
now continues only for a genuinely truncated group or when `skill_limit` leaves
unemitted groups.

The prior sanitized `error=true` signal was diagnostic misclassification:
MUI informational empty-state Alerts also carry role `alert`. Diagnostics now
use the error color class and emit only safe group/resource counts, first/latest
response counts, schema validity/rejection, alert metadata and an allowlisted
UI rejection reason.

Changed files: `app/services/learning_recommendation_service.py`,
`tests/test_r11_recommendations.py`, `frontend/e2e/support/r11Diagnostics.ts`,
`tests/test_r11_frontend_contract.py`, `docs/PROJECT_STATE.md` and this
handoff. Local focused contracts are **18 passed**; 44 tests collect, the R11
Playwright spec collects **5 tests**, frontend lint/build/E2E TypeScript and
Python compilation pass, and migration hashes are **17/17 PASS**. Browser and
PostgreSQL runtime were not executed here; no fixture or database was changed.

Next action: with the already verified retained fixture and launcher gates,
the owner should run the guarded focused R11 browser command. Keep R11.5
BLOCKED until those five tests and the clean aggregate pass.

## R11.5 browser acceptance debugging checkpoint (2026-12-20)

Latest owner diagnostics prove the stale-target repair worked: the real API
returned HTTP 200 and valid JSON. It returned zero recommendation items because
the retained migration-16 catalog was conservatively migrated to
`UNREVIEWED`/no `canonical_url`, while the R11 provisioner never added any
explicitly reviewed catalog fixture. The production service correctly excludes
those rows; this is a fixture defect, not an eligibility or frontend defect.

`scripts/provision_retained_e2e_r11.py` now curates two deterministic,
policy-approved synthetic learning rows for the retained Docker and REST API
gaps in the same transaction as the target/credential work. Exact retry keeps
the same rows; conflicting titles fail closed. `VerifyFixture` now runs the
production ranking predicate and emits the sanitized
`approved_learning_catalog` invariant on absence. The new PostgreSQL test in
`tests/test_retained_fixture_safety_contract.py` covers actual inserts,
idempotency, stable IDs and recommendation eligibility.

Executed here: 14/14 database-independent recommendation/catalog tests PASS,
40 focused tests collect, Python compilation and PowerShell parsing PASS,
frontend lint/build/E2E TypeScript PASS, migration hashes 17/17 PASS and diff
validation PASS. PostgreSQL execution and retained browser execution are
BLOCKED because the scoped database/DPAPI environment is unset. Do not run the
browser before the owner-authorized idempotent Provision step succeeds; the
strengthened verifier will intentionally reject the current fixture.
The one guarded runtime attempt stopped before database access when CurrentUser
DPAPI returned `Access is denied`. The focused PostgreSQL/compatibility suite
collects **56 tests**. No retained provisioning, launcher or browser operation
was attempted afterward.

The recommendation browser failure had two separate causes. The negative
assertion matched the panel's legitimate transparency disclosure, so it now
checks loaded recommendation cards, exact `Learning`/`Certificate` metadata,
safe links and card-local absence of prohibited commercial labels. The
unexpected `TARGET_STALE` response is reproducible from source data: the
retained target's stored derived skills and percentage were stale relative to
the server analyzer. The API correctly fails closed; no production
authorization or stale handling was changed.

The R11 provisioner now repairs only the synthetic target's derived fields,
leaving target identity, roadmap and progress intact, and `VerifyFixture`
rejects an unrepaired target with the sanitized `target_skill_state` label.
The R11 browser spec now has opt-in diagnostics for recommendation/credential
status, parsing, target state, rendered branch and counts. Diagnostics flush on
test failure and the runner replays `[r11-diagnostic]` lines only when
`SJSG_E2E_DIAGNOSTIC=1`; no sensitive values are logged.

Executed evidence: R11 frontend/fixture contracts **32 passed**; related
frontend/runner/fixture contracts **54 passed**; Python compilation,
PowerShell parsing, frontend lint/build, E2E TypeScript, Playwright collection
**5/23**, migration hashes **17/17** and diff check PASS. No database, server,
DPAPI or retained-fixture mutation ran. The owner must first run the approved
R11 `Provision` operation (which now repairs the target) and then the focused
browser command; R11.5 remains BLOCKED until that runtime evidence passes.

### Historical owner action (superseded)

From a new owner CMD terminal, run this one guarded sequence. It stops on every
nonzero result, resets only the verified `sjsg_pytest_*` database for the
56-test suite, clears destructive pytest authority before the separately
approved idempotent retained-fixture repair, verifies the corrected fixture,
then runs all five R11 browser tests:

```bat
call stop-dev.cmd
if errorlevel 1 exit /b %errorlevel%
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "& '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if ($LASTEXITCODE) { exit $LASTEXITCODE }; if ([string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_URL) -or [string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_NAME)) { throw 'Missing guarded pytest database environment' }; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME + '@127.0.0.1:55432'; .\.venv\Scripts\python.exe .\scripts\pytest_database_guard.py; if ($LASTEXITCODE) { exit $LASTEXITCODE }; .\.venv\Scripts\python.exe .\scripts\verify_migration_hashes.py; if ($LASTEXITCODE) { exit $LASTEXITCODE }; .\.venv\Scripts\python.exe -m pytest -q tests\test_retained_fixture_safety_contract.py tests\test_r11_recommendations.py tests\test_r11_catalog_contract.py tests\test_r11_learning_catalog_migration.py tests\test_skill_gap_upgrade.py tests\test_learning_progress_integrity.py; if ($LASTEXITCODE) { exit $LASTEXITCODE }; Remove-Item Env:TEST_DATABASE_URL,Env:ALLOW_DISPOSABLE_DATABASE_RESET -ErrorAction SilentlyContinue; & '.\scripts\provision-retained-e2e-r11.ps1' -Action Provision -ApprovalToken 'PROVISION-sjsg_e2e_r7_isolated-r11-credential'; if ($LASTEXITCODE) { exit $LASTEXITCODE }; & '.\scripts\provision-retained-e2e-r11.ps1' -Action VerifyFixture; if ($LASTEXITCODE) { exit $LASTEXITCODE }; $env:SJSG_E2E_DIAGNOSTIC='1'; & '.\scripts\run-e2e.ps1' -Suite Full -TestFile r11-learning-credentials.spec.ts; if ($LASTEXITCODE) { exit $LASTEXITCODE }"
```

Stop if database isolation, 17/17 hashes, `approved_learning_catalog`, launcher,
authorization or browser assertions fail. Do not reset or restore the retained
fixture. The full aggregate remains a later owner gate.

## R11.5 migration-17 integration audit (2026-12-20)

The retained fixture was correctly at migration 17; the stale integration
defect was `dev_database_guard.py` hardcoding the previous 16-entry current
ledger. It now validates the exact ordered 17-entry ledger. Migration-16
references in backup/restore/provisioning remain intentional source-boundary
and recovery compatibility checks, not current-schema expectations.

Added regression coverage for exact, missing, unexpected, reordered and
altered ledger evidence. Python compilation, PowerShell parsing, frontend
lint/build, E2E TypeScript, focused/full Playwright collection (5/23), hashes
17/17 and diff checks pass. No database or retained-fixture operation ran;
owner runtime verification is still required.

## R11.5 runner integration correction (2026-12-20)

The focused browser block was caused by the strict `TestFile` ValidateSet in
`scripts/run-e2e.ps1` omitting `r11-learning-credentials.spec.ts`. The allowlist
now includes it. A regression contract compares the allowlist with every
browser spec filename. Focused collection is **5 tests** and full collection is
**23 tests**, both one worker and PASS. Full `test-all.cmd` wiring remains
automatic because the Full branch runs Playwright without a file filter.

PowerShell parsing, parameter binding, Python compilation, migration hashes
17/17 and diff checks passed. No browser runtime or retained-fixture operation
was repeated; R11.5 remains open pending runtime acceptance.

## R11.5 retained-tooling import correction (2026-12-20)

The two owner-reported safety-test failures were an import-resolution defect,
not safety logic failures: `scripts/` lacked `__init__.py`, so direct helper
execution worked but normal pytest could not import
`provision_retained_e2e_r11`. Added a minimal package marker only.

Direct safety execution passed wrong database/migration rejection and missing
approval rejection. Python compilation, PowerShell parsing, migration hashes
17/17 and diff checks passed. Full pytest remains owner-gated because
`TEST_DATABASE_URL` is missing; no database, DPAPI or retained-fixture action
was performed. R11.5 remains open.

## R11.5 browser coverage update (2026-12-20)

The dedicated R11 spec now collects **5 tests**: recommendation metadata,
pagination and safe links; candidate credential ownership/status/details;
server-authorized lifecycle-control visibility; bounded creation/review-dialog
contracts; and admin recent-TOTP review controls. PostgreSQL R11.3 remains the
authoritative mutation, conflict, withdrawal, resubmission, expiry and
revocation coverage; browser tests intentionally avoid terminal mutations so
repeated runs do not collide with the stable provisioned credential.

Executed checks: E2E TypeScript PASS, frontend lint PASS, production build
PASS, Playwright collection PASS (`5 tests`, one worker), migration hashes
17/17 PASS and diff check PASS (repository line-ending warnings only). Browser
runtime and retained-fixture operations remain owner-gated. The attempted
`tests/test_r11_frontend_contract.py` run was BLOCKED at pytest session start
because `TEST_DATABASE_URL` was unavailable; no database was touched.

## R11.5 acceptance-preflight checkpoint (2026-12-20)

Owner-confirmed R11.4 update: 51 tests passed in 28.65 seconds; the
PostgreSQL gate is PASS and one Starlette TestClient deprecation warning is
non-blocking. The latest frontend command completion is not independently
confirmed, and browser acceptance remains PENDING/BLOCKED. The prepared
R11.5 preflight is `docs/R11_5_ACCEPTANCE_AND_RETAINED_FIXTURE_PREFLIGHT.md`.
R11-aware tooling now exists in `scripts/provision-retained-e2e-r11.ps1` and
`scripts/provision_retained_e2e_r11.py`, while the R10 defaults remain intact.
Static contract tests, PowerShell parsing, Python compilation, diff checks and
17/17 migration hashes pass; all 17 database-independent tooling-contract
functions pass directly. The pytest module remains blocked by the missing
TEST_DATABASE_URL. No database, DPAPI mutation, retained-fixture
upgrade/provisioning or browser execution occurred.

- R11.1 is formally **CLOSED/PASS** on owner evidence: DPAPI restoration,
  `pytest_database_guard=PASS`, migration hashes 17/17 and eight focused tests
  passed in 19.00 seconds.
- R11.2 is formally **CLOSED/PASS** on owner evidence: DPAPI restoration,
  `pytest_database_guard=PASS`, migration hashes 17/17 and 37 tests passed in
  25.13 seconds with one non-blocking Starlette TestClient warning.
- R11.3 is formally **CLOSED/PASS** on owner-confirmed guarded evidence: 46
  tests passed in 28.30 seconds, one non-blocking Starlette TestClient warning,
  and prior migration integrity verification `17/17 PASS`.
- R11.4 implements candidate learning recommendations, credential screens and
  admin manual-review controls using typed API clients, CSRF, server-authoritative
  versions/idempotency and sensitive request cancellation.
- R11.4 changed `frontend/src/api/learningApi.ts`,
  `frontend/src/api/credentialApi.ts`, the recommendation and credential/admin
  components/pages, learning/roadmap route and navigation integration,
  `frontend/src/utils/externalUrl.ts` and
  `tests/test_r11_frontend_contract.py`. Recommendation and credential state is
  cleared on scope/account changes and authorization loss; external links use
  the local safe-URL guard in addition to backend filtering.
- R11.3 implements candidate-only credential ownership, lifecycle transitions,
  request-review/withdraw/resubmit, recent-TOTP admin review, expiry/revocation,
  immutable events and payload-bound idempotency over migration 17.
- Candidate writes enforce owner/session/CSRF checks; admin review and lifecycle
  decisions enforce recent TOTP. Evidence URLs are locally validated, exposed
  only in owner current-state responses, removed on withdrawal and retained in
  immutable evidence only as SHA-256 digests. No employer credential routes or
  automatic issuer verification exist.
- The owner-reported conflict assertion was test-invalid: it changed the title
  and idempotency key together. A new key is a new command, while a changed
  payload with the same actor/owner/operation/key is the 409 conflict boundary.
  Service hashing now removes presentation-only title/issuer copies when their
  normalized identities are present; review scopes are canonicalized before
  hashing and review-code generation.
- Added PostgreSQL regressions cover exact replay/conflict safety across create,
  correction, review request, manual review, lifecycle revocation, withdrawal
  and resubmission, including event/idempotency counts and cross-owner reads.
  R11.3 focused collection was **46 tests** and owner runtime passed. R11.4
  frontend contract collection is 5 tests with direct deterministic execution
  `5/5 PASS`; prior lint, production build, E2E TypeScript, Python compilation,
  `git diff --check` and immutable hashes **17/17** pass. Owner confirms 51
  R11.4 tests passed in 28.65 seconds and the PostgreSQL gate is **PASS**, with
  one non-blocking Starlette warning. Browser acceptance remains
  **PENDING/BLOCKED** and the latest frontend command completion is
  **UNCONFIRMED**; no database or fixture was accessed here.

Owner next action: separately approve the R11 backup, independent verification,
upgrade, provisioning, fixture verification and restore commands. Do not run
any retained-fixture operation or browser test without explicit approval.

The following historical R11.4 disposable-PostgreSQL command is retained for
audit traceability only; it is not authorization to mutate the retained browser
fixture:

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "& '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; if ([string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_URL) -or [string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_NAME)) { throw 'Missing guarded pytest database environment' }; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME + '@127.0.0.1:55432'; .\.venv\Scripts\python.exe .\scripts\pytest_database_guard.py; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; .\.venv\Scripts\python.exe .\scripts\verify_migration_hashes.py; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; .\.venv\Scripts\python.exe -m pytest -q tests\test_r11_credentials.py tests\test_r11_recommendations.py tests\test_r11_catalog_contract.py tests\test_r11_learning_catalog_migration.py tests\test_r11_frontend_contract.py tests\test_skill_gap_upgrade.py tests\test_learning_progress_integrity.py tests\test_regressions.py"
```

## R11.1 implementation checkpoint (2026-12-19)

- Owner authorized R11.1 only. Migration
  `20261219_01_learning_catalog_credentials`, additive catalog metadata,
  conservative URL quarantine and ORM ownership registration are implemented;
  credential APIs remain absent until R11.3.
- The owner-reported initialization failure was traced to the historical
  baseline raw catalog insert omitting mandatory `created_at`; that schema has
  no server default. `content_seed.py` now supplies one UTC batch timestamp on
  the raw path, while latest-schema ORM defaults and R11 quarantine metadata
  remain intact. No other raw catalog seed insert was found.
- Python compilation, OpenAPI import, database-free URL/catalog contracts
  (5/5 direct checks), focused collection (8 tests) and frontend
  lint/build/E2E TypeScript checks pass. Guarded PostgreSQL migration,
  downgrade, constraint/progress compatibility and the real seed regression
  are **BLOCKED** because `TEST_DATABASE_URL` is unavailable; no database or
  retained fixture was accessed.
- All sixteen predecessor migrations remain protected. Migration 17 SHA-256 is
  `c4b2db4e0133ee11e040383d58aba8e329ab6b0be21cd7d286b9e17f1c5afba2`; the
  read-only ledger verifier reports 17/17 (16 predecessors unchanged).
  R11.2-R11.5 are not started.

Owner-confirmed closure evidence is recorded above; no R11.1 runtime rerun is
required by this batch.

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "& '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; if ([string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_URL) -or [string]::IsNullOrWhiteSpace($env:SJSG_PYTEST_DATABASE_NAME)) { throw 'Missing guarded pytest database environment' }; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME + '@127.0.0.1:55432'; .\.venv\Scripts\python.exe .\scripts\pytest_database_guard.py; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; .\.venv\Scripts\python.exe .\scripts\verify_migration_hashes.py; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; .\.venv\Scripts\python.exe -m pytest -q tests\test_r11_catalog_contract.py tests\test_r11_learning_catalog_migration.py"
```

## R11 refined preflight checkpoint (2026-12-19)

- R11.1 is owner-authorized and implemented at
  `20261219_01_learning_catalog_credentials`; PostgreSQL runtime remains
  owner-gated. R11.2-R11.5 are not approved.
- Existing target/skill-gap/roadmap/progress/resource and assessment services
  remain reusable. Migration 17 adds only the approved catalog metadata and
  protected evidence boundary; credential APIs remain disabled until R11.3.
- R1-R10 closure and all sixteen immutable migration hashes remain unchanged.

Owner next action: review and approve/revise the migration boundary, manual
credential status policy, URL safety/legacy-link handling, R13 retention
decision and ordered R11 batches before any implementation.

## R10.5 and R10 formal closure checkpoint (2026-12-19)

- Owner clean aggregate: **713 Python tests passed, 9 non-blocking warnings in
  891.53 seconds**; `[sjsg-e2e] Full browser workflow PASS`.
- Combined with the previously verified 18/18 browser tests, migration ledger
  16/16, retained-fixture backup/restore/upgrade/provisioning, launcher
  lifecycle, database isolation and focused authorization/recruitment checks,
  all R10.5 and R10 acceptance criteria are satisfied. R10.5 and aggregate
  R10 are formally **CLOSED/PASS**.
- Closure records the resolved publication route allowlist, tenant/browser
  state, semantic alert, diagnostic delivery, recruitment serialization and
  publication authorization-contract defects. No runtime or database action
  was performed during this documentation-only closure.
- The nine warnings remain non-blocking maintenance items. Production
  recruitment and live integrations remain disabled pending release gates.

Next action: owner reviews the refined R11 preflight; do not implement R11
until final approval.

Older R10.5 blocked/pending entries below are retained for audit history and
are superseded by this formal closure checkpoint.

## R10.5 publication route contract correction checkpoint (2026-12-19)

- Latest owner aggregate: 18 browser tests passed; Python reported 712 passed,
  one failed and nine non-blocking warnings. The sole failure was the stale
  historical exact publication route allowlist.
- `/organizations/{organization_id}/job-publications` is an intentional R10.5
  GET compatibility route. Its dependency is `require_totp_tenant_user`, and
  the service enforces active tenant membership with
  `READ_JOB_PUBLICATIONS`. Publication creation, update, close and reactivation
  remain recent-TOTP mutation routes (six guarded write handlers).
- The test contract now covers the GET-only route, the dependency distinction,
  the tenant permission and the explicit publication response/non-disclosure
  fields. No application behavior or migration changed.
- Source contract, Python compilation, diff check and migration ledger
  (`16/16`) pass. Runtime targeted pytest is **BLOCKED** in this environment
  because `TEST_DATABASE_URL` is missing.

Owner next action: execute the guarded targeted command below, then rerun the
full aggregate only if it passes. Do not reset or reprovision fixtures.

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "& '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME + '@127.0.0.1:55432'; .\.venv\Scripts\python.exe .\scripts\pytest_database_guard.py; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; .\.venv\Scripts\python.exe -m pytest tests\test_employer_job_publication_lifecycle.py -q"
```

## R10.5 employer-organization runtime evidence correction checkpoint (2026-12-18)

- Owner diagnostics confirmed the candidate fixture is MFA-denied: the
  organization request was initiated, returned HTTP 403, and rendered exactly
  one main-scoped TOTP-session denial alert. It did not render the empty state.
- The focused test now asserts the real HTTP 403, the confirmed visible alert
  fragment, one visible match, and continued non-disclosure. The 200-empty
  organization state remains a separate generic branch and test contract.
- `loading=true` plus `error=true` was diagnostic-only misclassification from
  counting unrelated `role=status` content. The probe is now loader-text
  specific and prioritizes the error branch. Recruitment candidate-denial
  coverage was reviewed and remains intentionally distinct.
- E2E TypeScript, lint, focused contracts, diff hygiene and migration ledger
  **16/16** pass. No browser rerun or database operation was performed here;
  R10.5 remains **BLOCKED** pending focused owner runs.

Owner next action: run the guarded employer-organization and recruitment
specs separately; stop before aggregate acceptance unless both pass.

## R10.5 employer-organization diagnostic checkpoint (2026-12-18)

- Evidence collection only: no app behavior, authorization, assertion,
  timeout, fixture or migration change was made. The failing employer
  organization test has an opt-in sanitized recorder covering route/main
  readiness, coarse auth/MFA status classification, organization request and
  response status/parse/count, UI branch, heading/text semantics, allowlisted
  alert identifiers, redirects and cancellation.
- The recorder flushes in `finally`, so failed assertions still produce output.
  `run-e2e.ps1` clears and replays the artifact only when diagnostics are
  explicitly enabled. No raw DOM, bodies, headers, credentials, cookies,
  tokens, screenshots or traces are emitted.
- E2E TypeScript, lint, diagnostic contract, PowerShell parse and diff checks
  pass; migration ledger is **16/16 PASS**. Browser runtime is not available in
  this process. R10.5 remains **BLOCKED** pending owner diagnostic output.

Owner next action: execute the guarded employer-organization command with
`SJSG_E2E_DIAGNOSTIC=1` and return its sanitized diagnostic line. Stop before
aggregate acceptance.

## R10.5 empty-organization state review checkpoint (2026-12-18)

- The prior unconditional TOTP alert was rejected as misleading. The session
  user contract does not expose employer membership/MFA state, and an empty
  authorized `/organizations` response is intentionally shared by candidate
  accounts, employers without organizations and inactive/revoked memberships.
- Only the HTTP 403/API-error path proves missing TOTP or an authorization
  failure; `organizationErrorMessage` already maps that path to the TOTP denial
  through `ErrorState`. The empty branch is therefore generic and non-
  disclosing, with no inferred authentication claim.
- The employer-organization browser test now asserts the generic empty state,
  absence of legal identity and continued candidate navigation. A deterministic
  contract prevents conflating empty and denied states; the contract module
  collects **17 tests**. Frontend TypeScript, lint and build pass. No backend,
  migration, fixture or diagnostics changes were made.
- R10.5 remains **BLOCKED** until the focused employer-organization and
  recruitment specs, followed by one clean aggregate, pass on the retained
  guarded fixture.

## R10.5 employer denial-state correction checkpoint (2026-12-18)

- This attempted alert addition is superseded by the state review above and
  was removed. An empty authorized list is deliberately generic; only the
  existing HTTP 403/error path maps to a TOTP-session denial.

Owner next action: run the guarded `employer-organizations.spec.ts` command,
then `test-all.cmd` without resetting or reprovisioning the retained fixture.

## R10.5 resumed aggregate investigation checkpoint (2026-12-18)

- Confirmed source root cause for the latest employer-organization regression:
  MUI `Alert` has a role and visible text but no accessible name. Every affected
  R10 assertion now uses an intentional semantic scope plus an anchored exact
  visible-text filter and requires one visible match. The 18-case suite was
  audited for repeated alerts, headings, regions and session transitions; no
  `first()`/`nth()` or weakened security assertion was added.
- Diagnostics remain sanitized and opt-in. The runner only replays the result
  artifact when `SJSG_E2E_DIAGNOSTIC=1`, so normal aggregate runs cannot emit a
  stale `diagnostics_unavailable` line. Browser fixtures are hard-bound to
  `sjsg_e2e_r7_isolated`; network guards allow only the two loopback origins.
  Backend recruitment authorization and history serialization are unchanged
  except for the existing explicit tuple-to-object response adapter.
- Static/source evidence: E2E TypeScript, lint/build, Python compile, OpenAPI,
  PowerShell parse, diff hygiene and migration ledger **16/16 PASS**; the
  database-free contract module collects 16 tests and its direct behavioral
  checks previously passed.
- The guarded targeted command was attempted in this process and failed closed
  at vault restoration (`Access is denied`), followed by missing `PGPASSWORD`.
  It did not reach the browser database guard or Playwright and did not access
  the main database. Focused browser and aggregate acceptance remain
  **BLOCKED**.

Owner next action (fresh CMD with the existing CurrentUser vault): run the
targeted employer-organizations spec, verify its PASS, then run `test-all.cmd`
once. Preserve the retained fixture and do not reset/reprovision it.

## R10.5 MUI alert semantics correction checkpoint (2026-12-18)

- The named-MUI-alert failure remains corrected for alerts that render. The
  candidate empty-organization path is intentionally a generic non-disclosing
  `EmptyState`, so its browser assertion no longer assumes a TOTP alert.
  Recruitment/suspended alerts and receipt/detail/access-evidence regions use
  semantic scopes, exact visible-text filters and one-visible-match checks.
  No `first()`/`nth()` or timeout workaround was introduced.
- Deterministic checks include actual ReactDOMServer/MUI Alert rendering,
  18-case browser-suite enumeration and locator contracts: **16 direct checks
  PASS**. E2E TypeScript, lint/build, Python compile, OpenAPI, PowerShell
  parse, diff hygiene and migration ledger **16/16 PASS**.
- Focused/aggregate browser runtime remains owner-only and **BLOCKED**. No
  database, DPAPI, fixture, reset or reprovision operation ran.

Next action: run the guarded aggregate command only after the owner fixture and
environment are ready; retain R10.5 BLOCKED until one clean aggregate passes.

## R10.5 aggregate assertion correction checkpoint (2026-12-18)

- Superseded for the empty-organization path by the state review above: it is a
  generic non-disclosing empty result, not proof of missing TOTP. The alert
  ambiguity analysis remains applicable to rendered recruitment denials.
- Owner aggregate evidence reached employer recruitment test 14 and exposed a
  test-only ambiguity: `getByRole("alert")` matched both the intentional
  recruitment authorization denial and a separate no-employer-authorization
  state. Source tracing confirms the recruitment denial is rendered; the
  organization page now deliberately presents the generic empty state when no
  authorized organizations are returned. No stale state or production
  authorization defect was established.
- MUI `Alert` has a role and visible text but no accessible name in this
  rendering, so the prior `name:` locator caused a regression. The employer
  specs now scope alerts to `main`, filter by anchored exact visible text and
  assert one visible instance; candidate receipts remain scoped to the
  `Employer submissions` region. A rendered-MUI semantics regression and
  locator contract cover this boundary and prevent the old broad regex.
- `run-e2e.ps1` now gates result-artifact replay/fallback on
  `SJSG_E2E_DIAGNOSTIC=1`, fixing the misleading `job_drafts
  diagnostics_unavailable` output when diagnostics are disabled. No raw
  response, credential, header or applicant data is logged.
- Static evidence: E2E TypeScript, frontend lint/build, Python compilation,
  guarded OpenAPI import, 14 direct frontend contract checks, diff check and
  migration hashes 16/16 **PASS**. Playwright collection was **BLOCKED** here
  by missing guarded owner `SJSG_E2E_RUN_ROOT`; no runtime or fixture mutation
  occurred.

Next action: owner runs the exact guarded full aggregate command below. R10.5
must remain BLOCKED until that one clean aggregate (including browser tests,
database guard, launcher lifecycle and static gates) passes.

## R10.5 conditional implementation checkpoint (2026-12-18)

- Applicant-detail root cause is confirmed and corrected: the backend detail
  route reached the service but `_view()` passed tuple history entries directly
  to `EmployerApplicantView`, producing a sanitized HTTP 500. List responses
  were unaffected because they omit history. The response adapter now emits the
  required explicit history objects; a deterministic populated-history adapter
  check passes. This is an application compatibility fix, not an authorization
  or migration change.
- Static follow-up is PASS: Python compilation, guarded OpenAPI import,
  frontend lint/build/E2E TypeScript, diff hygiene and immutable migration
  hashes 16/16. Pytest runtime is BLOCKED here because the guarded
  `TEST_DATABASE_URL` is unavailable; no browser rerun was requested or
  executed. The prior browser `transport_failure` label must be interpreted with
  the HTTP/launcher evidence, which showed the 500 response.
- Historical next owner action (superseded): a fresh guarded focused employer-recruitment browser run
  with `-VerifyLauncherRestart` so the Python response-adapter fix is loaded,
  followed only after focused PASS by the approved aggregate. R10.5 remains
  BLOCKED until both pass.

- R10.5 implementation is conditionally authorized and present in the existing
  working tree: typed employer job/publication and recruitment clients,
  candidate consent/status/withdrawal UI, navigation/accessibility surfaces,
  generation-bound cancellation and object-URL revocation, payload-bound
  mutation retries, synthetic employer browser coverage, and guarded backup,
  additive-upgrade, provisioning and restore tooling.
- Non-database checks are PASS: frontend lint/build/E2E TypeScript; Python
  compileall and guarded OpenAPI import; PowerShell parsing of all six scripts;
  migration hashes 16/16; thirteen direct frontend contract checks; and Playwright
  collection of 18 tests with one worker. No database, DPAPI, fixture upgrade,
  provisioning or destructive restore was executed.
- Remaining blocker is owner-only runtime evidence: verified migration-12
  backup, additive upgrade to 16, read-only fixture verification, synthetic
  provisioning and one clean `test-all.cmd` aggregate (including isolated
  PostgreSQL, full pytest, browser runtime and launcher lifecycle). R10.5 is
  not PASS/CLOSED.

## R10.4 closed / R10.5 preflight handoff (2026-12-18)

- R10.4 is complete; do not restart it. The approved migration 16,
  models, tenant repository/service, employer applicant/detail/resume and human
  transition APIs, candidate-safe status, R10.3 submit/withdraw coordination,
  16-version guards/ownership and historical boundaries are implemented.
- Final security review is **PASS** for the owner refinements: revocable-only
  interview URL storage and digest-only events; immediate withdrawal,
  eligibility, publication/job and resume-state denial; verification-epoch
  binding that prevents silent restoration; committed PII-free release evidence
  before response/file delivery without claiming a human viewed it; approved
  organization -> membership -> session -> publication/job -> submission/
  disclosure -> resume -> case ordering; 50-row pagination/audit bounds; and
  R13 restrictive-FK/access-ledger retention documentation.
- Static evidence: `compileall` PASS; guarded application/OpenAPI import PASS
  with the resume route present; diff hygiene PASS; focused collection **PASS
  (52 tests)**; all predecessor hashes **PASS 15/15**. Migration 16 SHA-256:
  `9cadd3b527c467c2daebe1d535e0f6d50cb0dd094680458b116f0a1c170e1805`.
- The first guarded run's three failures were test-only and were corrected
  without application or migration changes. Owner-confirmed guarded acceptance
  is **PASS: 52/52 tests, 5 non-blocking deprecation warnings, 168.89 seconds**.
  Database isolation and all migration hashes **16/16 PASS**. R10.4 is formally
  **CLOSED/PASS**.
- R10.5 planning and implementation evidence are in
  `docs/R10_5_FRONTEND_AGGREGATE_PREFLIGHT.md`; the exact owner-only fixture
  procedure is `docs/R10_5_RETAINED_FIXTURE_UPGRADE.md`. Do not upgrade the
  retained browser fixture, provision it, run aggregate acceptance or enable
  production recruitment until those commands receive separate approval.

## R10.3 closed / R10.4 proposal handoff (2026-12-18)

- R10.3 is **CLOSED/PASS** using owner-confirmed database guard PASS, 19/19
  focused tests and explicitly split-run **674/674 aggregate acceptance**: 673
  tests passed before one historical fixture failure, then the corrected
  migration module passed 10/10 in 45.27 seconds. Do not describe this as one
  clean aggregate run. The first aggregate's seven warnings are non-blocking
  maintenance items.
- All **15/15 immutable migration hashes** remain preserved. This batch made
  documentation changes only; no database, browser fixture, application code or
  migration was accessed or changed.
- Schema inspection found migration 16 necessary because legacy application
  history is candidate-private/deletable and R10.3 has no employer stage,
  interview, command or disclosure-access evidence. The proposed additive
  migration `20261218_01_employer_recruitment_workspace` uses four separate
  tables and is documented in
  `docs/R10_4_RECRUITMENT_WORKSPACE_MIGRATION_PROPOSAL.md`.
- The proposal requires tenant-scoped SQL predicates; OWNER/ADMIN/RECRUITER
  access only; current TOTP for reads and recent TOTP/CSRF for writes; common
  organization -> membership -> publication/job -> submission/disclosure ->
  recruitment-case locking; active eligibility/disclosure rechecks on exact
  replay; immutable human transition and PII-free access evidence; safe
  candidate status; and HTTPS-only external interview destinations. VIEWER,
  withdrawn/ineligible and cross-tenant access fail closed.
- R10.4 is **BLOCKED/AWAITING EXPLICIT OWNER APPROVAL**. The next action is
  owner review of the migration name, four-table boundary, stage graph, role
  matrix, deterministic R10.3 backfill, access ledger and protected downgrade.
  Do not implement migration 16, expose employer applicant routes, upgrade the
  retained browser fixture or begin R10.5.

## R10.3 aggregate regression correction (2026-12-18)

- Owner-confirmed R10.3 focused runtime is **PASS: 19 tests**. The first full
  regression is **FAIL: 673 passed, 1 failed, 7 warnings in 899.10 seconds**.
  The sole failure is
  `test_concurrent_scraped_application_has_one_deterministic_winner`.
- Root cause is isolated to test setup. The module-wide historical fixture
  correctly restores the catalog migration boundary, but that current
  application-service concurrency test inherited the old schema and called the
  fail-closed visibility query before `employer_job_publications` existed. A
  dedicated test fixture now upgrades only that current-service test through
  migration 15. Historical upgrade/downgrade assertions, concurrency assertions
  and production visibility logic are unchanged.
- Post-fix static evidence is **PASS**: Python compilation, affected-module
  collection (**10 tests**), diff hygiene and migration hashes (**15/15**).
  Migration 15 remains
  `b37725f80c0223397edc415350bd9bba7f67905cca25e9f513e7cd8be587d100`.
- Security design currently reauthorizes exact submit replay, derives identity,
  timestamps, snapshots and digests server-side, locks organization ->
  publication -> job -> submission/tracker -> resume, deletes current
  disclosure atomically on terminal withdrawal, and rechecks resume state for
  every internal disclosure. The candidate FK is intentionally restrictive.
- Review corrections now lock resume disclosure reads against deletion, make
  receipt availability honor current employer eligibility, enforce canonical
  scope arrays and strictly validate allowlisted skill entries. The restrictive
  R13 account-deletion implication is documented in `docs/DATABASE.md`.
- Final static review is **PASS**: Python compilation, ORM PostgreSQL DDL,
  application/OpenAPI import, 15-version guard contracts, PowerShell parsing,
  tracked/untracked whitespace checks and no-R10.4 route inspection. Focused
  R10.3 collection is **19**; full collection is **674** with one known
  non-blocking Starlette deprecation warning during collection.
- Guarded runtime is **BLOCKED here** because `TEST_DATABASE_URL` is absent.
  No DPAPI restore, fallback database or browser-fixture access was attempted.
  Run this once from an owner CMD in repository root; it verifies the dedicated
  database and runs only the affected migration module:

```cmd
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "& '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME + '@127.0.0.1:55432'; .\.venv\Scripts\python.exe .\scripts\pytest_database_guard.py; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; .\.venv\Scripts\python.exe -m pytest tests\test_application_target_role_integrity_migration.py -q"
```

- Expected affected-module count was **10 tests**. The owner-confirmed 10/10
  result and R10.3 closure are recorded in the current handoff above.

## R10.2 closed / R10.3 migration proposal handoff (2026-12-17)

- Resume point completed: the approved fourteenth migration and R10.2 service
  boundary are implemented. Three additive tables store canonical publication,
  append-only lifecycle events and payload-bound idempotency; a supporting
  tenant/draft revision key and deterministic first-party `employer_portal`
  source complete the schema without changing migrations 1-13.
- Backend-authorized publish/update/close/reactivate operations preserve the
  approved lock order, creator/updater attribution, current eligibility,
  expected versions and immutable organization/job evidence. Explicit
  organization or verification loss withholds publications transactionally.
  Time expiry is independently enforced on reads, and a renewed verification
  epoch cannot restore visibility without explicit reactivation.
- A central visibility predicate now protects candidate job lists/search,
  recommendations, analytics, Career GPS, target selection, learning plans,
  resume recommendations and new tracker applications. Imported jobs retain
  their legacy behavior and existing application/target history stays readable.
- Guards/manifests/ownership and historical R9, R10.1 and identity boundaries
  are updated for 14. Predecessor hash verification is **PASS 13/13**;
  migration 14 SHA-256 is
  `a1dc5373d8cec79cb9e99f43b341d8d63914bdd3c56c013f844699e7e8673472`.
- Owner-confirmed acceptance is **PASS 74/74 across two runs**: database guard
  **PASS** with **73 passes** in the corrected aggregate, then the one corrected
  tenant-role test **passed in 1.57 seconds**. Non-blocking deprecation warnings
  remain recorded for framework maintenance. The immutable ledger remains
  **PASS 14/14**. R10.2 is formally **CLOSED/PASS**.
- R10.3 inspection found no safe existing home for consented employer
  submissions. Private tracker rows are deletable and contain non-disclosable
  notes/history; resume metadata is owner-scoped but deletable; publications
  contain no candidate, consent, disclosure, withdrawal or submission-command
  identity. The smallest proposed migration 15 adds a distinct submission,
  revocable current disclosure, immutable event and immutable idempotency
  boundary plus one composite resume-ownership key.
- Proposal: `docs/R10_3_CONSENTED_SUBMISSION_MIGRATION_PROPOSAL.md`. No
  migration/ORM/API/service change was made. R10.3 is **BLOCKED/AWAITING OWNER
  APPROVAL**; stop before implementation and do not begin R10.4.
- Retained browser fixture remains untouched at 12 migrations. Do not run or
  upgrade it in this batch. Next action is owner review of the migration 15
  proposal; no test command or implementation is due before approval.

## R10.1 closure / R10.2 migration approval handoff (2026-12-17)

- R10.1 only is implemented: tenant-owned drafts, immutable revisions,
  creator/reviser attribution, expected-version stale protection,
  organization/actor/operation-scoped payload-bound idempotency and tenant-only
  API routes. Drafts remain physically and publicly separate from imported
  `jobs`; R10.2 publishing is not implemented.
- Added the thirteenth migration
  `20261217_01_employer_job_drafts` with hash
  `44320905e17790c5c4e35092a13a86a69ebf2d7cf4fd9399c44b3e56ef724571`.
  All twelve predecessor hashes pass and the full immutable ledger verifies
  **PASS 13/13**. Migration runners, guards, ownership inventory and explicit
  historical test boundaries are updated for 13.
- Static gates **PASS**: compilation, ORM/OpenAPI contracts, 45-test focused
  collection and whitespace validation. Owner-confirmed guarded runtime is
  **PASS**: `pytest_database_guard=PASS`, **45 passed in 156.32 seconds**.
- The retained browser fixture was not accessed or upgraded; it remains at 12
  migrations. Do not run browser tests or upgrade it without separate approval.
- R10.1 is **CLOSED/PASS**. R10.2 is authorized in scope, but migration 13
  cannot represent a canonical publication/job link, explicit lifecycle state,
  eligibility withholding, publication idempotency and immutable lifecycle
  evidence. The proposed fourteenth migration is documented in
  `docs/R10_2_PUBLICATION_MIGRATION_PROPOSAL.md`.
- Next action: owner approves or revises that migration proposal. Do not change
  schema or application behavior until approval; then implement R10.2 only.

## R9 closed / R10 preflight handoff (2026-12-17)

- R9.1-R9.4 and aggregate R9 are **CLOSED/PASS**. Owner evidence: **634 passed,
  3 non-blocking deprecation warnings in 722.10 seconds**; full browser workflow
  PASS; focused employer browser tests **2/2 PASS**; retained fixture upgrade,
  exact **12/12** migration ledger, database isolation and launcher lifecycle
  PASS.
- Preserve all twelve migration files and hashes. The three deprecation warnings
  are deferred maintenance (including the previously recorded Starlette
  warning), not an R9 acceptance blocker.
- The refined preflight and R10.1 were subsequently approved; see the current
  R10.1 handoff above. R10.2 and production capability remain unauthorized.
- The approval candidate now fixes the withdrawal allowlist/minimal evidence,
  immediate eligibility-loss behavior, shared lock order/expected-version
  policy and complete sequential additive-migration obligations across R10.
- Do not rerun R9, upgrade the retained fixture, or enable publication,
  recruitment or live integrations.

## R9.4 aggregate-acceptance handoff (2026-12-17)

- R9.3 is **CLOSED/PASS**: owner-confirmed 21 passed in 6.34 seconds with
  database isolation PASS.
- R9.4 implementation is complete at the approved minimal portal boundary:
  organization selector/profile, safe lifecycle and verification status,
  membership administration and digest-only invitation workflow presentation.
  Backend membership/RBAC remains authoritative; the browser cannot establish
  tenant authority. No live provider, recruitment, publishing, applicant,
  hiring or payment capability was added.
- Current local gates: lint **PASS**, production build **PASS**, application and
  E2E TypeScript **PASS**, non-database portal contracts **6/6 PASS**, immutable
  migration hashes **12/12 PASS**. The six R9.4 pytest contracts and two new
  browser cases are included in the pending aggregates.
- Guarded pytest was attempted once and stopped fail-closed because
  `TEST_DATABASE_URL` was missing. No DPAPI retry, main database access or
  repeated browser fixture upgrade occurred.
- Owner-confirmed retained fixture upgrade, exact **12/12** ledger, fixture
  verification, launcher lifecycle and frontend checks are **PASS**. Do not
  repeat the database upgrade. The browser failure was test-only: the first new
  spec used an unscoped alert locator that also matched the email verification
  banner. It now requires exactly one TOTP denial alert inside `main`; the
  second new test likewise scopes its lifecycle denial alert and requires a
  unique match.
- The synthetic-heading failure had a separate deterministic cause: the
  worker-scoped page was already on the employer route, so the navigation
  helper returned without remounting and the synthetic `/organizations` route
  was never called. The second test now leaves the route, installs the mock,
  returns to remount, and asserts that its GET response was served. No
  membership, TOTP assurance, lifecycle row or fixture data was changed.
- Static evidence after the correction: E2E TypeScript **PASS**, ESLint **PASS**
  and guarded runner PowerShell syntax **PASS**. Runtime is **BLOCKED here**
  because DPAPI-backed E2E values are unavailable; no restoration was tried.
- The latest owner run reached the axe gate and exposed MUI's default warning
  Chip contrast. The employer status Chips now use local, mode-aware semantic
  pairs with calculated ratios of **6.57:1–11.32:1**. Frontend lint, production
  build and E2E TypeScript checks all **PASS** after the fix. The visible status
  labels remain the non-color semantic cue; no accessibility rule or assertion
  was suppressed. Focused browser runtime remains owner-pending.
- This pending handoff is superseded by the owner-confirmed R9 closure above.
- No migration, dependency, live integration, main database, commit, push or
  R10 action occurred.

## R9.3 implementation handoff (2026-12-17)

- R9.2 is **CLOSED/PASS**: owner-confirmed `13 passed, 1 non-blocking Starlette
  deprecation warning in 7.27 seconds`. The warning is a deferred framework
  maintenance item and did not trigger unrelated changes.
- R9.3 implements only approved onboarding/manual-verification/lifecycle work:
  tenant submission, separate platform-admin decisions, immutable transition
  evidence, owner lifecycle requests, admin activation/suspension/closure/
  reactivation, strict future capability eligibility and fail-closed offline
  provider interfaces. R9.4 is not implemented.
- Static gates **PASS**: compilation, 21-test focused collection, 13-route
  OpenAPI generation, whitespace validation and migration hashes **12/12**.
  Guarded runtime is **BLOCKED here** because scoped CurrentUser DPAPI values
  are unavailable. Run only this focused command from the repository root:

```cmd
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "& '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME + '@127.0.0.1:55432'; .\.venv\Scripts\python.exe .\scripts\pytest_database_guard.py; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; .\.venv\Scripts\python.exe -m pytest tests\test_organization_verification_lifecycle.py -q"
```

  Expected focused count: **21 tests**, with `pytest_database_guard=PASS`.
- No migration, dependency, frontend, main database, browser fixture, live
  integration, commit, push or R9.4 action occurred.

## R9.2 implementation handoff (2026-12-17)

- R9.1 is **CLOSED/PASS** on owner-confirmed evidence: 116 focused tests plus
  the corrected historical migration test in 6.19 seconds, with database
  isolation passing.
- R9.2 runtime code is complete at the approved boundary: centralized tenant
  authorization, TOTP/session/CSRF enforcement, organization creation,
  digest-only invitations and acceptance, least-privilege membership RBAC,
  transactional role/state changes, ownership transfer, stale-session
  invalidation and immutable audit writes. R9.3 is not implemented.
- Static gates **PASS**: compilation, 13-test focused collection, nine-route
  OpenAPI generation, diff whitespace and immutable migration hashes **12/12**.
  Guarded runtime is **BLOCKED here** because CurrentUser DPAPI values are not
  available. Run only this focused owner command from the repository root:

```cmd
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "& '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME + '@127.0.0.1:55432'; .\.venv\Scripts\python.exe .\scripts\pytest_database_guard.py; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; .\.venv\Scripts\python.exe -m pytest tests\test_organization_authorization.py -q"
```

  Expected focused count: **13 tests**, with `pytest_database_guard=PASS`.
- No migration, dependency, frontend, main database, browser fixture, live
  integration, commit, push or R9.3 action occurred.

## R9.1 implementation handoff (2026-12-14)

- R9.1 schema/ORM implementation is complete: six migration-owned tenant tables,
  exact legal-identity uniqueness, membership and invitation constraints,
  composite tenant references, deferred active-owner enforcement, preserved
  organization/membership identity and immutable verification/audit evidence.
  Catalog companies have no authority relationship to legal organizations.
- Static gates **PASS**: compilation, ORM mapper/PostgreSQL DDL generation,
  twelve-entry runner/browser manifests, predecessor hashes **11/11**, and
  focused collection **117 tests**. New migration hash is
  `356622db70c5e790d3156aac9ca8afa5a0337e31fbd600b8e23a410cbd402509`.
- Guarded runtime is **BLOCKED here** because the CurrentUser DPAPI database
  environment is unavailable. Run this one owner command from the repository
  root; it restores scoped values without displaying them, verifies isolation,
  and runs R9.1 plus every historical migration-boundary regression:

```cmd
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "& '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME + '@127.0.0.1:55432'; .\.venv\Scripts\python.exe .\scripts\pytest_database_guard.py; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; .\.venv\Scripts\python.exe -m pytest tests\test_application_target_role_integrity_migration.py tests\test_authentication_session_security_migration.py tests\test_catalog_lifecycle_evidence_integrity_migration.py tests\test_identity_schema_migration.py tests\test_mfa_foundation_migration.py tests\test_mfa_privileged_recovery_migration.py tests\test_ownership_integrity_migration.py tests\test_resume_storage_migration.py tests\test_verification_delivery_migration.py tests\test_job_source_provenance_migration.py tests\test_employer_organization_foundation_migration.py tests\test_job_provenance_compatibility.py -q"
```

  Expected count: **117 passed**, with `pytest_database_guard=PASS`.
- The guarded browser manifest now correctly requires twelve migrations. The
  existing eleven-migration browser fixture was not accessed or changed; do not
  run E2E until an owner-approved explicit upgrade and retained-fixture check.
- R9.2 is not approved or implemented. No employer routes, runtime invitations,
  onboarding/verification service, portal UI, main database, live integration,
  commit or push action occurred.
- Historical identity-schema ownership regression is corrected: catalog-boundary
  assertions exclude only the later R9.1 organization tables, while latest-schema
  ownership coverage remains unchanged. The single targeted test was blocked in
  this process by unavailable `TEST_DATABASE_URL`/CurrentUser DPAPI.

## R8 closed; R9 preflight awaiting review (2026-12-14)

- Owner-confirmed aggregate closure is **PASS**: **582 Python tests passed with
  2 warnings in 597.01 seconds**, **13/13 browser tests passed**, isolated
  browser database upgrade and fixture verification **PASS**, eleven migrations
  verified, and launcher lifecycle **PASS**. R8 is **CLOSED/PASS**.
- The stale E2E text was corrected from ten to eleven migrations. Inspection
  confirms a reporting defect only: the launcher invokes the read-only database
  guard, whose exact eleven-entry ledger includes the R8.1 provenance migration;
  provisioning uses the same eleven-entry requirement.
- R9 preflight is complete at `docs/R9_EMPLOYER_ORGANIZATIONS_PREFLIGHT.md`.
  Proposed implementation is divided into four reviewable batches: additive
  tenant schema; membership/RBAC; onboarding/verification/lifecycle; and portal
  compatibility/aggregate closure. No R9 source, schema or migration work is
  authorized or implemented.
- Next action: owner review of R9 preflight and explicit approval or correction
  of the first implementation batch. No successful regression was rerun, no
  owner command is required, and no main database, live integration, commit or
  push action occurred.

## R8 aggregate migration-regression correction (2026-12-14)

- Owner full regression is **FAIL**: **528 passed, 54 failed, 2 warnings in
  239.94 seconds**. The correction bounds nine historical migration suites at
  `20261211_01_catalog_lifecycle_evidence_integrity`, then restores the true
  latest schema at teardown. It does not add provenance to old expected lists
  or weaken downgrade/evidence assertions.
- The distinct parent-deletion regex failure was a boundary-ordering failure,
  not changed catalog behavior: `downgrade_latest` reached R8.1 provenance
  first. The original `historical evidence relies` assertion remains intact.
- Local compilation **PASS**, affected collection **PASS (93)**, immutable
  migration hashes **PASS (11/11)**. Guarded runtime is **BLOCKED here** because
  the CurrentUser DPAPI database environment is unavailable.
- Run this single owner command from the repository root; it restores scoped
  secrets without displaying them, proves database isolation, and executes all
  affected migration groups:

```cmd
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "& '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME + '@127.0.0.1:55432'; .\.venv\Scripts\python.exe .\scripts\pytest_database_guard.py; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; .\.venv\Scripts\python.exe -m pytest tests\test_application_target_role_integrity_migration.py tests\test_authentication_session_security_migration.py tests\test_catalog_lifecycle_evidence_integrity_migration.py tests\test_identity_schema_migration.py tests\test_mfa_foundation_migration.py tests\test_mfa_privileged_recovery_migration.py tests\test_ownership_integrity_migration.py tests\test_resume_storage_migration.py tests\test_verification_delivery_migration.py -q"
```

  Expected count: **93 passed**. Only after this passes, rerun the guarded full
  **582-test** regression. R8 remains open; no main database, browser, commit,
  push or R9 action was performed.

## R8.3 closure and R8.4 handoff (2026-12-14)

- Owner-confirmed R8.3 guarded regression is **PASS**:
  `pytest_database_guard=PASS`, **34 passed in 12.34 seconds**. R8.3 is
  **CLOSED/PASS**.
- R8.4 compatibility implementation is complete: legacy Greenhouse API fields
  remain available, provider posting time is accurately nullable, the frontend
  presents attribution/freshness/lifecycle safely, and administrator sync
  reporting matches all backend counters. Existing application/target history,
  ownership checks, stable job IDs and subscription-independent matching are
  preserved.
- Local gates: compatibility runtime **5 PASS** plus the production source gate;
  frontend TypeScript, lint and
  build **PASS**; Python compilation, dependencies and diff **PASS**; aggregate
  R8 collection **40**, full collection **582**; immutable migrations **11/11
  PASS**.
- Aggregate R8 is **OPEN/BLOCKED** pending guarded full runtime. Owner command:

```cmd
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "& '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME + '@127.0.0.1:55432'; .\.venv\Scripts\python.exe .\scripts\pytest_database_guard.py; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; .\.venv\Scripts\python.exe -m pytest -q"
```

  Expected current result: **582 passed** (plus only already-documented
  nonblocking warnings).
- Browser E2E is **BLOCKED before execution**: the last recorded
  `sjsg_e2e_r7_isolated` fixture has ten migrations, while the read-only guard
  now correctly requires eleven. Do not run E2E until the owner explicitly
  applies migrations without reset and verifies the preserved fixtures. The
  following separate owner command makes that schema change explicit, verifies
  the retained fixtures read-only, and only then runs the 13-test browser suite:

```cmd
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "& '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; Remove-Item Env:TEST_DATABASE_URL -ErrorAction SilentlyContinue; Remove-Item Env:ALLOW_DISPOSABLE_DATABASE_RESET -ErrorAction SilentlyContinue; .\.venv\Scripts\python.exe .\scripts\provision_isolated_e2e.py databases; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; .\.venv\Scripts\python.exe .\scripts\provision_isolated_e2e.py verify; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; & '.\test-e2e.cmd'"
```

  No browser database was accessed or changed here.
- Production source activation remains blocked pending separate legal/terms,
  attribution, security, credential, rate-limit, live-provider and release
  approval. No main database, live provider, dependency, R9, commit or push
  action was performed.

## R8.2 closure and R8.3 handoff (2026-12-14)

- Owner-confirmed R8.2 guarded regression is **PASS**:
  `pytest_database_guard=PASS`, **30 passed in 9.33 seconds**. R8.2 is
  **CLOSED/PASS**; R8.1 remains closed on its recorded 17-pass evidence.
- R8.3 is implemented on the existing R8.1 schema. It adds deterministic
  freshness/ordering, explicit CLOSED/EXPIRED/REMOVED and reactivation
  evidence, material-only immutable versions, and durable complete/incomplete/
  failed ingestion runs. Complete-snapshot absence is atomic with run
  completion and fenced against newer concurrent observations.
- Partial feeds, malformed/provider failures and interrupted RUNNING evidence
  never close jobs. Source-scoped identities and job IDs remain stable; no
  application, target or historical row is deleted or reassigned.
- Candidate responses expose provider posted/updated/last-seen values,
  ingestion time and non-secret attribution separately. No live provider ran.
- Local gates: compilation and diff check **PASS**; deterministic lifecycle
  runtime **4 PASS**; compatibility runtime **4 PASS**; focused collection
  **27**, aggregate R8 collection **34**; immutable migrations **11/11 PASS**.
  Guarded pytest runtime is **BLOCKED here** because the isolated
  `TEST_DATABASE_URL` was unavailable; the database guard stopped before any
  database access.
- One owner-executable CMD command from the repository root (restores scoped
  DPAPI values without displaying them, verifies isolation, then runs the
  34-test aggregate R8 regression):

```cmd
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "& '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME + '@127.0.0.1:55432'; .\.venv\Scripts\python.exe .\scripts\pytest_database_guard.py; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; .\.venv\Scripts\python.exe -m pytest tests\test_job_lifecycle.py tests\test_job_provider_adapter.py tests\test_job_ingestion_hardening.py tests\test_job_source_provenance_migration.py -q"
```

- No migration, main database, live provider, dependency, frontend, R8.4,
  commit or push action was performed.

## R8.1 closure and R8.2 handoff (2026-12-14)

- R8.1 owner confirmation: database isolation **PASS**, **17 passed in 5.96
  seconds**. R8.1 is **CLOSED/PASS**.
- Static migration integrity is **PASS, 11/11**: all ten predecessor baselines
  match and `v20261213_01_job_source_provenance.py` is pinned at SHA-256
  `4411cb1a8d74969ba2628f7a8a41eea8a69f09838550f524d47b3ce4668786c1`.
- R8.2 introduces `NormalizedJobObservation`, `JobProviderBatch` and the
  adapter protocol; Greenhouse now crosses that boundary before persistence.
  The adapter bounds/normalizes documented fields and source timestamps,
  validates registered HTTPS listing/API hosts and secret-free attribution,
  rejects redirects, credentials, sensitive URL queries, malformed/oversized
  payloads and conflicting identities, and classifies provider failures without
  logging board tokens or raw errors.
- Exact source identities remain atomic/idempotent. Weak company/title/location
  matches are counted only as review candidates; they never select, merge or
  delete a canonical job. Incomplete batches cannot deactivate historical jobs,
  and one provider failure rolls back its unit without poisoning later work.
- Local evidence: synthetic offline runtime **PASS (13 R8.2 cases)**;
  compatibility runtime **PASS (6 cases)**; `py_compile` and `git diff --check`
  **PASS**; focused collection **PASS (30 tests)**; migration integrity
  **PASS (11/11)**. Guarded pytest is **BLOCKED here** because CurrentUser DPAPI
  restore was denied before any database access.
- Owner CMD command (repository root; restores secrets without displaying them,
  verifies the isolated database, runs the 13 R8.2 tests, then the 30-test
  R8.1/R8.2 aggregate):

```cmd
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "& '.\scripts\isolated-e2e-vault.ps1' -Action Restore -Scope All; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; $env:TEST_DATABASE_URL=$env:SJSG_PYTEST_DATABASE_URL; $env:ALLOW_DISPOSABLE_DATABASE_RESET=$env:SJSG_PYTEST_DATABASE_NAME + '@127.0.0.1:55432'; .\.venv\Scripts\python.exe .\scripts\pytest_database_guard.py; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; .\.venv\Scripts\python.exe -m pytest tests\test_job_provider_adapter.py -q; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }; .\.venv\Scripts\python.exe -m pytest tests\test_job_provider_adapter.py tests\test_job_ingestion_hardening.py tests\test_job_source_provenance_migration.py -q"
```

- No migration/schema, main database, live provider, frontend, R8.3, commit or
  push action was performed.

## Fresh isolated R7 E2E checkpoint (2026-12-13)

- Aggregate R7 is **CLOSED/PASS**. Owner-confirmed final evidence is **552
  Python tests passed, 2 warnings in 322.61 seconds**, **13/13 browser tests
  passed**, and all mandatory human accessibility checks passed across both
  roles, actual browser zoom, screen-reader announcements and visual usability.
  Do not repeat R7 verification without a relevant change.
- Production readiness-card sharing remains disabled and separately BLOCKED
  pending durable persistence/revocation design plus explicit security and
  release approval. No production activation is implied by R7 closure.
- R8 Job Data Provenance preflight is complete at
  `docs/R8_JOB_DATA_PROVENANCE_PREFLIGHT.md`. It found a reusable Greenhouse,
  transaction, uniqueness and evidence-preservation foundation, but no durable
  source registry, multi-source namespace, version history or complete-run
  freshness proof. The minimal R8.1-R8.4 plan awaits owner review; no R8 code or
  migration has been implemented.

- Owner-confirmed final aggregate browser regression: **PASS, 13/13 tests in
  one run**. The guarded isolated runner restored the DPAPI configuration and
  exercised the complete suite after the two targeted tests passed. Automated
  R7 browser acceptance is closed. The owner has now confirmed the essential
  human screen-reader/visual-usability checks; the production readiness-sharing
  release gate remains separate and blocked. The current Python collection is
  **552 tests**, including the authentication namespace fail-closed, HTTP 429
  and deterministic cooldown-recovery security coverage. Owner-confirmed full
  Python runtime: **552 passed, 2 warnings in 322.61 seconds**. Complete R7
  automated acceptance is PASS; only the human and production gates below
  remain open.

- Remaining R7 browser tests are individually **PASS** in actual installed
  browser runtime: **2 passed in 32.2s** with one worker, DPAPI restoration and
  the read-only `sjsg_e2e_r7_isolated` database guard. The administrator test
  now keyboard-activates each conditionally rendered tab before asserting its
  panel ID, `role=tabpanel`, `aria-labelledby`, selected state and visibility at
  320/768/1280px; Audit Log remains keyboard reachable. The readiness test
  passed its disclosure, fragment removal, body-only token transport,
  referrer/cache headers, browser-state redaction and indistinguishable invalid
  token assertions. Combined owner evidence is 11 prior aggregate passes plus
  these 2 targeted passes; a final clean aggregate remains the next verification
  command before R7 closure. That aggregate has now passed 13/13 as recorded
  above.

- Authentication cooldown delays are removed without changing security limits:
  each E2E run now injects a random non-secret namespace into loopback auth
  requests. FastAPI scopes abuse identifiers only when `SJSG_ISOLATED_E2E=1`,
  environment is development, the namespace is 32 lowercase hex characters,
  and `DATABASE_URL` exactly identifies passwordless
  `sjsg_e2e_r7_isolated@127.0.0.1:55432`; otherwise the header fails closed with
  HTTP 403. Production/default requests remain unscoped. LOGIN, MFA and REFRESH
  limits, MFA verification and durable audit rows are unchanged. Existing
  injected-clock tests still exercise expiry without wall-clock waiting.
  Guarded targeted security result: **3 passed, 1 nonblocking warning in
  6.13s** (namespace gate, HTTP 429, expiry/recovery). Restart launcher-owned
  services once before the next E2E run so FastAPI loads this change.

- The subsequent strict-mode failure at
  `navigation-accessibility.spec.ts:59` was an ambiguous generic status-role
  locator: both the persistent route announcement and a legitimate page-loading
  announcement were present. The assertion now selects the route announcer by
  its `role=status`, `aria-live=polite` and `aria-atomic=true` contract and
  requires the exact text `Learning page loaded`. Other E2E status assertions
  were reviewed: loading is text/name constrained, assessment feedback is
  scoped to its tabpanel, and the readiness loader is explicitly named. No
  legitimate loading announcement or application behavior changed. Runtime
  verification remains delegated to the owner.

- Latest owner aggregate: **10 passed, 1 failed, 2 not executed**. Authentication,
  candidate workflows and first-Tab skip-link behavior passed. The remaining
  failure was a test-modeling error: applying CSS `zoom: 2` at a 1280px CSS
  viewport does not activate Material UI's sub-900px responsive breakpoint, so
  desktop navigation correctly remained rendered. The test now models 200%
  browser zoom on a 1280px display with a 640px CSS viewport, then retains the
  overflow and mobile-menu accessibility assertions. The unexecuted admin-tab
  test already exercises 320/768/1280 against the actual breakpoint, and the
  readiness test has no viewport-dependent locator assumption. E2E runtime
  verification remains delegated to the owner.

- Latest owner aggregate passed candidate authentication and administrator
  MFA/role isolation, then failed the session-isolation test at its first
  candidate login. Durable read-only evidence showed an active LOGIN bucket at
  account attempt 6 and network attempt 9 (171 seconds remaining). Because the
  ACCOUNT/LOGIN policy permits five attempts, the backend deterministically
  returned HTTP 429 before password verification; this was throttling, not an
  invalid password, leaked session or application authentication defect.
  `run-e2e.ps1` now reserves the full suite's three candidate-account login
  attempts before starting, while targeted/smoke runs reserve one. It fails
  closed without changing abuse records when the budget is insufficient.
  `auth.ts` now reports only the safe HTTP status on password-login failure so
  future sanitized evidence distinguishes throttling from credential failure.
  Browser runtime verification remains delegated to the owner after expiry.

- Latest aggregate: **9 passed, 1 failed, 3 not executed**. The sole failure was
  the skip-link focus assertion in `navigation-accessibility.spec.ts`. The
  worker-scoped candidate page retained Edge's sequential focus-navigation
  origin across tests; blurring the active element did not reset it. The test
  now reloads the authenticated document, awaits the real load event and shell
  readiness, then presses Tab without programmatically focusing the skip link.
  This performs one ordinary authenticated session restoration and introduces
  no extra login/MFA attempt or refresh retry loop. Remaining navigation
  assertions do not use the invalid reset assumption. Runtime verification is
  delegated to the owner after cooldown; no browser test was run here.

- Do not rerun provisioning. `sjsg_e2e_r7_isolated` and
  `sjsg_pytest_r7_isolated` exist with 10/10 migrations. Supported synthetic
  accounts, confirmed administrator MFA and deterministic fixtures are present.
  The preserved `sjsg_test_db` and legacy vault were not accessed or changed.
- The `isolated-e2e.v1.json` vault is DPAPI CurrentUser protected with a private
  ACL; independent-process restoration passed and replacement is refused.
- Actual installed-Edge smoke cases are 3/3 PASS across bounded runs. The latest
  aggregate passed four authentication/role tests and failed only because the
  Dashboard test expected a fresh `/targets/active` request during cached SPA
  navigation. `candidate-workflows.spec.ts` now deliberately reloads Dashboard,
  then awaits the server-authoritative response; role contexts remain isolated
  and the assertion is not order-dependent. Cooldown check: 0 seconds, 0
  account attempts, 0 network attempts. A single targeted retest was **BLOCKED
  before login** by `ERR_CONNECTION_REFUSED` at the stopped frontend. Start the
  verified launcher, then delegate the clean aggregate to `test-e2e.cmd`.
- Static PASS: E2E TypeScript, frontend lint/build, helper compilation,
  PowerShell parsing, CMD transport, diff check, launcher mock lifecycle and
  ten immutable hashes.

One-time setup and daily verification:

```cmd
setup-e2e-environment.cmd
test-e2e.cmd
```

The aggregate browser suite and human accessibility acceptance are now
owner-confirmed PASS; R7 is closed. Production readiness sharing remains a
separate disabled gate. R8 stops at the reviewed preflight boundary.

## Historical lost-key checkpoint (superseded by isolated recovery above)

- Added `setup-dev-secrets.cmd` and `scripts/dev-secrets.ps1`. The vault is one
  DPAPI CurrentUser ciphertext with a protected current-user-only ACL at
  `%LOCALAPPDATA%\SmartJobSkillGapAnalyzer\dev-secrets\current-user.v1.json`;
  no plaintext values or tracked credential files are created.
- Setup verifies the exact `sjsg-test-postgres` name, image, database/user
  metadata and `127.0.0.1:55432 -> 5432` binding before recovering
  `POSTGRES_PASSWORD` from Docker metadata in memory. It performs no database
  connection, migration, reset, account change or key generation.
- Existing vault/process values are reused; local `.env` candidates require an
  explicit `YES` confirmation. Missing JWT,
  abuse-control, original MFA keyring and synthetic E2E credentials are read
  through hidden interactive prompts. The original MFA keyring is mandatory;
  loss is BLOCKED because generating another key would make enrolled factor
  ciphertext unavailable.
- Recovery audit: `.env` retains only an authorized JWT value. The temporary R7
  CMD helper merely inherited its secrets, and launcher state/logs, current
  process, matching Credential Manager targets and PowerShell history retain no
  abuse/MFA values. Therefore the owner must supply the original keyring and
  existing synthetic credentials once; do not guess or create replacements.
- `start-dev.cmd` restores Development scope. `test-e2e-smoke.cmd` and
  `test-e2e.cmd` restore Development plus E2E scope; `test-all.cmd` additionally
  restores the isolated `sjsg_pytest_*` contract. Existing backend/frontend and
  browser environment scrubbing remains in place.
- Real synthetic validation PASS: DPAPI protect/unprotect, current-user ACL,
  atomic restore, missing critical key rejection and ciphertext-tamper rejection.
  `start-dev.cmd --validate` also PASS with ephemeral Python/Vite listeners,
  PID ownership, stop/restart and UTF-8 checks. Docker and PostgreSQL were not
  accessed during these validations. Missing-vault E2E startup fails closed
  with one actionable error and no secret output.

Initial private setup and daily commands:

```cmd
setup-dev-secrets.cmd
start-dev.cmd
test-e2e-smoke.cmd
test-e2e.cmd
```

Do not run setup with a guessed/replacement MFA key. This historical launcher
checkpoint is superseded by the R7 closure and R8 preflight at the top.

## R7 automated-browser framework checkpoint (2026-12-13)

- Implemented TypeScript Playwright 1.66.0 plus axe 4.14.1 with an installed
  Edge/Chrome executable, one worker, no Playwright browser download, no
  screenshots/video/traces, a redacting reporter and loopback-only networking.
- The suite collects **13 tests**, **3 smoke**. It covers real password/TOTP
  login and synthetic account-ID binding, role denial, logout/expiry/account
  isolation, responsive navigation/admin tabs, keyboard/focus/announcements,
  axe, workflow persistence/mutations, chart alternatives, safe-rubric history,
  execution-request exclusion and readiness-token privacy.
- Historical implementation-time evidence began with one public Edge+axe PASS;
  the later owner-confirmed authenticated aggregate passed 13/13 as recorded at
  the top.
- `sjsg_test_db` is now protected for browser fixtures. Pytest reset is allowed
  only for a separately provisioned `sjsg_pytest_*` database after both the
  wrapper guard and pytest bootstrap verify its identity. No database was
  accessed during this implementation.
- Frontend E2E TypeScript, lint/build, native CMD error/usage paths, PowerShell
  parsing and the launcher mock stop/restart lifecycle pass. Python collection
  is **552 tests**; the owner-confirmed runtime is **552 passed, 2 warnings in
  322.61 seconds**, `pip check` passes and all ten immutable migration hashes
  match.
- Coverage is mapped in `docs/R7_BROWSER_AUTOMATION.md`; the owner subsequently
  confirmed the mandatory human checks and R7 is closed.

Minimum private-CMD browser verification, after restoring the existing
launcher and seven documented E2E variables, is:

```cmd
test-e2e.cmd
```

Use `test-all.cmd` only after a distinct `sjsg_pytest_*` database is
provisioned and its two documented environment variables are set. It includes
the full browser suite, static frontend checks and the preserved pytest suite;
it cannot reset `sjsg_test_db`.

## Active task state

R6.1-R6.5 and aggregate R6 are **CLOSED/PASS for the approved
offline/disposable scope**. R6.2 retains its owner-confirmed 497-test closure.
R6.3 and R6.4 runtime closure is established by the owner-confirmed **516
passed, 2 warnings in 583.73 seconds** after all targeted fixture corrections.
R6.5 found no implementation defect and made documentation changes only.

R7 candidate UX read-only preflight is complete. R7.1 privacy/route contracts
are **CLOSED/PASS** on owner-confirmed successful verification: 10 focused and
525 full tests. R7.2 unified accessible navigation is **CLOSED/PASS for
automated verification** on the owner-confirmed **533 passed, 2 warnings in
571.38 seconds** result. Actual browser accessibility and responsive
verification remains pending. R7.3 overview/workflow consolidation is
**CLOSED/PASS** on the owner-confirmed **541 passed, 2 warnings in 561.26
seconds** result. R7.4 safe-rubric replacement and aggregate R7 static audit
are **CLOSED/PASS for automated/offline acceptance** on the owner-confirmed
**549 passed, 2 warnings in 585.73 seconds** result. Complete R7 acceptance is
not claimed: the consolidated browser matrix and production readiness-sharing
approval remain blocked. R8 has not started.

## Guarded Windows development launcher

- `start-dev.cmd` and `stop-dev.cmd` provide the one-command entry points;
  shared orchestration is in `scripts/dev-launcher.ps1`, while
  `scripts/dev_process_guard.py` supplies permission-independent Windows
  process identity/ancestry checks using only the Python standard library.
- Startup reuses only the exact existing `sjsg-test-postgres` container
  (`postgres:15.5-alpine`, host `127.0.0.1:55432`, container port 5432), then
  verifies `sjsg_test_db` / `sjsg_test` and the exact ten-version migration
  ledger inside a rolled-back read-only transaction. It never creates,
  migrates, resets or repairs a database.
- Existing `PGPASSWORD`, JWT, abuse-control and MFA keys and the external
  isolated resume root are required. MFA authentication remains enabled while
  the bootstrap CLI, reset permission, external AI, code execution, email
  delivery and public email-verification integration remain disabled. No key
  is generated, persisted or printed.
- FastAPI and Vite bind only to `127.0.0.1:8000` and `127.0.0.1:5174`.
  Readiness retries are bounded, backend readiness precedes Vite and child
  exits fail immediately. Vite and automatic browser launch use a sanitized
  environment so backend credentials are not inherited. Atomic schema-v2
  state and UTF-8 logs live under
  `%LOCALAPPDATA%\SmartJobSkillGapAnalyzer\dev-launcher`; shutdown stops only
  verified launcher-owned process trees and preserves PostgreSQL and all data.
- Root cause of the last owner failure: the Windows `.venv` Python executable
  was a launcher parent, while its base-Python child (Uvicorn PID 20636) owned
  port 8000. The prior equality check rejected this legitimate relationship;
  CIM executable/command-line queries were also access-denied in ordinary
  sessions. The revised guard records root and listener separately, proves
  ancestry via Toolhelp, and binds both to PID + creation time + executable
  path to prevent PID-reuse/stale-state adoption. `netstat -ano` replaces the
  permission-sensitive TCP CIM provider.
- Real safe-mock runtime verification is PASS: `start-dev.cmd --validate`
  launched temporary loopback Python and Vite HTTP services, attributed the
  child listeners, rejected missing/stale ownership, decoded Vite output as
  UTF-8, stopped both owned trees and restarted the backend on the same port
  with a fresh identity. It accessed neither Docker nor PostgreSQL. Complete
  disposable application lifecycle verification is still an owner action
  because this Codex process intentionally lacks the verified security and
  database secrets. Existing unrelated listeners fail closed.
- Usage from the already-verified CMD environment: `start-dev.cmd`; shutdown:
  `stop-dev.cmd`. Cross-session secret persistence, if needed, must use a
  user-scoped Credential Manager or DPAPI-protected bootstrap outside the
  repository, never a plaintext tracked or local project file.
- R7 browser acceptance remains pending at the manual matrix below. This
  launcher work does not close R7 and does not start R8.
- Runtime correction: the original PowerShell 5.1 native invocation passed a
  multiline Python `-c` value containing SQL double quotes. Native argument
  marshalling truncated it at `text("SELECT...`) and produced the reported
  line-12 `SyntaxError`. The database guard now lives in
  `scripts/dev_database_guard.py`; no multiline code crosses CMD/PowerShell.
  Both CMD validation paths execute that helper with a spaced transport marker
  and an exact, nonconnecting disposable-URL input. Failures return a complete
  traceback with configured secret values and URL passwords redacted.
- Readiness correction: owner runtime logs proved FastAPI exited during import,
  rather than timing out. The launcher had injected string `"false"` values
  for two `Literal[False]` AI settings, which Pydantic intentionally rejected.
  Those variables are now absent so the typed fail-closed defaults remain
  boolean false; attempted activation still fails configuration validation.
  Backend readiness is now mandatory before Vite starts, process exit is
  checked during each bounded retry, and the backend allowance is 120 seconds
  for slower Windows hosts. Startup failures print secret-redacted log tails
  and stop only processes created by that launcher invocation. Vite no longer
  uses PowerShell's system-profile `UseNewEnvironment` mode (which also caused
  the observed Node CSPRNG assertion); backend-only variables are removed only
  while the Vite child is created and then restored in the launcher process.
- Reliability audit correction: PowerShell 5.1 native arguments are explicitly
  quoted; console and redirected logs use UTF-8; state is written atomically;
  stale/unbound saved roots are rejected; partial failure cleanup uses the
  verified invocation tree; and a browser-open error no longer converts two
  healthy, safely recorded services into a destructive startup failure.

## Historical manual-browser checkpoint (superseded by R7 closure above)

- Owner-confirmed **PASS**: administrator 385 completed the approved bootstrap
  replacement, Google Authenticator enrollment, recovery-code storage and a
  fresh password-plus-TOTP login. Admin Dashboard loaded; administrator
  navigation contained Admin Dashboard, Profile and MFA Security; candidate
  dashboard access returned HTTP 403. The 400x551 administrator view rendered
  responsive cards and mobile navigation.
- Owner-confirmed **PASS**: candidate login reached the candidate dashboard and
  displayed the role-appropriate workflow navigation groups and destinations.
- Historical diagnosis: the compromised predecessor had three
  `totp_invalid_or_replayed` denials and no accepted timestep before expiry.
  Replay was excluded; the approved replacement preserved administrator 384,
  the encryption keyring and audit history. No application defect was found.
- Owner evidence: disposable database and ten migrations verified; candidate
  ID 383 and administrator ID 384 plus curated/synthetic evidence prepared;
  backend/frontend running on loopback; administrator bootstrap credential
  redeemed; restricted TOTP enrollment screen reached.
- Diagnosis: the server-created enrollment secret is necessarily 32 uppercase
  Base32 characters and the UI displays it verbatim. The reported PyOTP
  Base32 error came from selecting different text (or from using an expired
  enrollment screen), not from confirmed application corruption.
- Temporary-only correction: `%TEMP%\sjsg_r7_browser_setup_helper.py` now has
  a secret-safe `totp-code` command. Compilation and its offline self-check
  pass; no application file, key, account or database record was changed.
- Two anonymous invalid-token runtime probes produced identical `404`,
  `no-store` and `no-referrer` results. This is partial readiness-card evidence,
  not a substitute for authenticated issuance, expiry and browser privacy
  verification.
- There is no available browser-control tool, installed E2E runner, WebDriver,
  remote-debug listener or GUI-input bridge. The remaining matrix is therefore
  **BLOCKED pending one consolidated owner pass**; R7 is not fully accepted,
  production readiness sharing remains a separate blocked gate, and R8 must
  not start.
- **Automated FIX/PASS, browser retest pending:** Admin Dashboard now gives its
  tab list an accessible name; Overview, Users, Companies, Jobs and Audit log
  have stable unique IDs and `aria-controls`; each rendered panel has the
  reciprocal `role="tabpanel"`, `aria-labelledby` and `tabIndex={0}`. The
  scrollable list exposes automatic mobile scroll buttons and remains width
  bounded. Admin APIs, mutations, authorization and routes are unchanged.
  Two focused source regressions pass. Real keyboard/screen-reader and
  320/768/1280 browser evidence remains pending.

### R7 administrator-tab defect verification

- PASS: TypeScript project build mode, ESLint and Vite production build.
- PASS: Python compilation, guarded application import and `pip check`.
- PASS: two database-free focused assertions executed directly.
- PASS: current full runtime is owner-confirmed at **552 passed, 2 warnings in
  322.61 seconds** against the guarded isolated pytest database.
- PASS: all ten immutable migration hashes match.

### Consolidated remaining owner pass

1. Sign out of the administrator, sign in as candidate 383 and confirm `/` and
   `/dashboard` load while `/admin` returns 403. At 320, 768 and 1280 px for
   each role, open the mobile drawer where applicable, reach every destination
   and every administrator tab including Audit log, and record any page-level
   horizontal scroll, clipped control or hidden action.
2. Without a mouse, use the skip link, drawer, tabs and route links. Confirm
   visible focus, Escape/focus return from the drawer, focus on `main` after a
   route change, active-page indication and a polite "page loaded"
   announcement with the browser accessibility tree or a screen reader.
   Repeat representative pages at 200% zoom and in light and dark themes.
3. As the candidate, exercise Resume -> Jobs/Target -> Roadmap -> Learning;
   change one learning item, refresh and revisit to confirm persistence. Open
   Dashboard, Analytics, Career GPS and Applications; confirm text/table chart
   alternatives, distinct loading/error/empty states, one reversible
   application-stage mutation and retained history.
4. In Coding Practice, complete one curated written-answer assessment, confirm
   deterministic rubric feedback and History, and confirm historical execution
   attempts are read-only. With DevTools Network open, verify no request path
   contains runner health, run, custom-test or submit-code.
5. From Career GPS, review the exact readiness disclosure, create one link and
   open it in a private window. Confirm the fragment disappears from the
   address/history, no token appears in local/session storage, logs, analytics
   or referrers, only disclosed fields render, and the same unavailable state
   appears after expiry and for an unknown token.
6. Sign out, confirm protected routes require login, then sign in as the other
   role in the same browser. Confirm no prior account target, roadmap, learning
   state, readiness data or actions appear; also verify normal session-expiry
   handling if an already-expiring disposable session is available.

## Aggregate R7 audit

| Sub-batch | Automated/offline result | Outstanding gate |
| --- | --- | --- |
| R7.1 privacy and route contracts | PASS - identity-scoped workflow state, authoritative server target, corrected routes/PDF contract/safe links and sanitized token handling retain their security regressions. | In-memory readiness sharing is not production-ready. |
| R7.2 responsive accessible navigation | PASS - one role-aware definition plus owner-confirmed browser coverage for keyboard, zoom and responsive viewports. | Human screen-reader announcement quality and visual-usability judgment. |
| R7.3 overview and workflow consolidation | PASS - concise overview, retained drill-downs, server-owned progress and browser-verified workflows/chart alternatives preserve API compatibility. | Human screen-reader and visual clarity judgment. |
| R7.4 safe-rubric and exclusions | PASS - browser-verified rubric assessment/history and execution-request exclusion preserve fail-closed backend boundaries. | Human form/error-state usability judgment. |

The historical R7.4 runtime was 549 passed with two warnings in 585.73 seconds.
The current owner-confirmed aggregate is **552 passed, 2 warnings in 322.61
seconds**, plus **13/13 browser tests**. All ten immutable migration hashes
retain their verified baseline.

## R7.4 implementation handoff

- `CodingPractice` no longer imports or calls runner health, run, custom-test
  or submit-code APIs. It uses the established `/assessments` safe-rubric flow
  and retains curated problems, examples, hints, target-aware recommendations,
  deterministic results and owner-scoped assessment history.
- All assigned questions require written answers. Submission errors preserve
  those answers for retry. Existing execution attempts remain visible only as
  read-only historical evidence.
- Dormant execution wrappers and the disabled, fail-closed backend endpoints
  remain compatible. Monaco and all other dependencies remain installed.
- Gamification data remains intact but XP, levels, badges and missions are now
  optional secondary disclosures that explicitly do not influence hiring.
- Coding-assessment and interview controls have labels and responsive stacks;
  interview trends provide text direction independent of color. Analytics has
  labelled loading states and retains native tables for every chart.
- Eleven focused and all 36 aggregate R7 source/API-contract assertions pass
  directly. Collections are **11 focused**, **36 aggregate R7** and **549
  full**. TypeScript, ESLint, Vite build, Python
  compilation, guarded import, `pip check`, `git diff --check` and all ten
  immutable migration hashes pass. No database was accessed.

## R7.3 implementation handoff

- Dashboard is a concise overview backed only by the existing dashboard call.
  Analytics and Career GPS remain unchanged drill-down routes; Dashboard no
  longer duplicates the Career GPS request or its dense charts.
- `CandidateWorkflow` renders Resume -> Target -> Roadmap -> Learning on the
  overview, roadmap and learning pages. `ActiveTargetSummary` is shared by
  Dashboard, Target Company and Career GPS. It never constructs a target from
  client state.
- Roadmap accepts navigation state only when its `roadmap_id` matches the
  server-owned active target. Workflow refresh reloads topic completion from
  the existing owner-scoped learning endpoint with account-change stale-result
  guards. Learning mutations remain on the existing replay-safe endpoint.
- Applications remains the sole mutation/history surface. Dashboard shows at
  most three read-only recent entries and links to `/applications`.
- `PageState` provides labelled loading, retryable error and empty states.
  Dashboard, Target Company, Roadmap, Learning, Career GPS and Application
  Progress no longer present loading or request failures as empty content.
- All ten Analytics Recharts panels have visible-on-request native data tables;
  charts are `aria-hidden` to prevent duplicated screen-reader output.
- No backend, API, schema, migration or dependency changed. Eight deterministic
  source regressions increase full collection from 533 to **541**.

Offline evidence: TypeScript build mode, ESLint, Vite production build, Python
compilation, guarded import, `pip check`, `git diff --check`, eight directly
executed R7.3 source assertions, 541-test collection and all ten immutable
migration hashes pass. Pytest runtime correctly refused to run without
`TEST_DATABASE_URL`; the application database was not used.

## R7.2 implementation handoff

- `navigation/navigation.ts` is the only candidate/administrator destination
  definition. It groups candidate work by journey, preserves every URL and
  treats `/dashboard` as the `/` Dashboard alias. Administrator navigation has
  no candidate workflow destinations.
- Desktop `Sidebar` and the temporary mobile `Drawer` both render
  `NavigationList`; active links use selected styling and `aria-current`.
  Mobile navigation exposes expanded/control state, closes on selection or
  Escape through MUI's modal behavior and restores focus through that existing
  focus-management boundary.
- `MainLayout` now provides a visible-on-focus skip link, semantic header/nav/
  main landmarks, a focusable main target, route-change focus and a polite
  page-loaded announcement. `PageLoading` labels both suspense and secure
  session restoration.
- Shell width/min-width, responsive padding, compact mobile title, bounded
  mobile drawer and vertical menu scrolling address the source-level 320/768/
  1280 contracts without hiding actions through blanket page overflow rules.
- Eight deterministic regressions cover grouping, role separation, shared
  rendering, alias/active behavior, bookmark preservation, landmarks/focus/
  announcements, mobile keyboard contracts and labelled responsive loading.

Automated evidence: standalone TypeScript build mode, ESLint, Vite build,
Python compilation, guarded application import, `pip check`, `git diff
--check`, eight directly executed source assertions, 8 focused / 533 full
collection and all ten immutable migration hashes pass. Static/source checks
cannot verify pixels, tab order, focus restoration or screen-reader output in
a real browser; those remain BLOCKED pending the checklist below.

## R7.1 implementation handoff

- `WorkflowContext` scopes stored learning plans to the authenticated user,
  clears the departing identity and legacy global keys, masks stale state
  during account transitions, rejects stale async results and treats the
  server active target as authoritative.
- Broken interview CTAs use `/interviews`; resume selection is PDF-only; the
  job destination uses `target="_blank"` with `noopener noreferrer`.
- The new public `/readiness-card` page uses only a URL fragment, removes it
  immediately with `history.replaceState`, never writes tokens to storage and
  calls a credential-free, no-referrer POST at the fixed
  `/career-gps/readiness-card` API path.
- Sharing requires an explicit allowlist disclosure. The backend returns only
  the eight disclosed fields and makes expired/unknown tokens identical. It
  sets no-store/no-referrer/noindex headers. The in-memory 15-minute token
  design is intentionally offline-only; this is not production readiness.
- The old authenticated GET API remains compatible. A logging filter redacts
  its token path; the active frontend never puts a token in a request URL.
- Nine deterministic tests cover field sanitization, token-state equivalence,
  public/protected route boundaries, private headers, log redaction, workflow
  scoping, fragment handling, registered CTAs, PDF media and safe links.

Verification: TypeScript build mode, frontend lint/build, Python compilation,
guarded application/OpenAPI import, `pip check`, `git diff --check`, 525-test
collection and all ten immutable hashes pass. A database-free TestClient
diagnostic passed the anonymous generic-404/header contract. Pytest runtime was
correctly blocked because `TEST_DATABASE_URL` was unset and this task forbids
database access; the guard did not fall back to the application database.

## R7 preflight handoff (historical plan)

- The complete audit and four-sub-batch proposal are in
  `docs/R7_CANDIDATE_UX_PREFLIGHT.md`.
- R7.1 was subsequently approved and completed as recorded above. It closed
  the global learning-plan exposure, broken interview/readiness routes,
  PDF-picker mismatch and unsafe external-link behavior identified here.
- R7.2 was subsequently implemented as recorded above; desktop/mobile now use
  one grouped role-aware definition and the missing mobile destinations,
  skip/focus/announcement and labelled-loading contracts are present.
- R7.3 subsequently delivered the concise Dashboard overview, retained
  Analytics and Career GPS drill-downs and made the candidate workflow handoffs
  explicit without merging services or deleting pages.
- R7.4 subsequently replaced candidate execution controls with the owned
  safe-rubric assessment flow while preserving curated content, feedback,
  history, fail-closed backend endpoints, stored evidence and dependencies.
- Frontend has lint/build scripts but no component test runner. Use the existing
  Python frontend-contract pattern plus focused security/ownership tests and a
  documented keyboard/responsive manual matrix; do not add a dependency
  silently.
- No code, migration, dependency, database or runtime state changed during the
  preflight. Preserve the ten migration hashes and owner-confirmed 516-test
  baseline.
- Fresh verification: all ten hashes match; the preflight/checkpoint documents
  pass trailing-whitespace/final-newline checks; `git diff --check` passes with
  existing Windows line-ending warnings only. Runtime tests were intentionally
  not rerun because this batch changed documentation only.

## Preserved R6 implementation

- Ten ordered migrations manage a 40-table active baseline followed by resume,
  identity, delivery, session, MFA and R6 integrity layers. Runtime ingestion
  verifies schema readiness and performs no DDL.
- R6.2 requires application and resume owners. Administrator job deletion
  locks the job and applications, snapshots missing display evidence, detaches
  applications and commits deletion/audit atomically. Timelines and stage
  history remain; downgrade blocks after preserved deleted-job history exists.
- The isolated historical resume fixture retains null-owner validation and
  redaction coverage without creating migration functions in the active test
  schema.
- R6.3 adds partial unique scraped-application and active-target identities.
  Application races return the established duplicate response; target
  replacement locks the user and changes target/career state atomically.
- Four composite company-role references plus service validation reject
  mismatched pairs. Role deletion clears only the role reference and preserves
  company linkage and display snapshots.
- R6.4 adds seven normalized catalog identities, interview-sequence uniqueness,
  active source/status/lifecycle/range checks and six approved user-scoped
  composite query indexes.
- Stage actors, coding questions and coding assessment definitions use nullable
  `SET NULL` evidence references. Guarded downgrade refuses a predecessor shape
  after retained evidence relies on a deleted parent.
- The identity migration regression explicitly expects R6.4's sole approved
  user-FK transition from stage-actor `CASCADE` to `SET NULL`; every other user
  FK and all account/token/audit preservation assertions remain unchanged.
- The startup-ingestion SQLite fixture supplies a deterministic, NULL-preserving
  ASCII-space `btrim` shim so it executes the PostgreSQL-native R6.4 check and
  expression index rather than bypassing them.
- Every integrity upgrade performs read-only fail-closed preflight, takes
  bounded deterministic table locks, repeats preflight and executes inside the
  runner's advisory-locked transaction. No migration merges, deletes, assigns
  ownership or repairs ambiguous historical rows.
- Compatible legacy schemas are adopted without rewriting data. Dormant OAuth,
  legacy refresh-token and resume-migration compatibility surfaces remain for
  separately reviewed cleanup.

## R6.5 verification evidence

- PASS: owner full runtime — 516 passed, 2 warnings in 583.73 seconds.
- PASS: R6.3 and R6.4 runtime closure at that confirmed source baseline.
- PASS: aggregate ownership/evidence, uniqueness/concurrency, company-role,
  catalog/lifecycle/index, legacy and guarded-downgrade audit.
- PASS: Python compilation and guarded application import.
- PASS: `pip check`.
- PASS: PostgreSQL ORM DDL compilation — 18 affected tables / 82 indexes.
- PASS: 516 backend tests collected; one existing Starlette/httpx collection
  warning was emitted locally.
- PASS: ten ordered versions and 40 baseline tables verified.
- PASS: all ten immutable migration SHA-256 hashes match the baselines in
  `PROJECT_STATE.md`.
- PASS: `git diff --check`; line-ending warnings only.
- NOT APPLICABLE: new runtime regression in R6.5 because no implementation
  changed; the confirmed 516-test owner result was reused as instructed.
- NOT APPLICABLE: frontend gates because R6.5 made no frontend change.
- BLOCKED outside R6 closure: main-database/live-data preflight, verified
  backup/restore, production-scale query-plan validation, production rollout,
  provider gates and overall commercial release readiness.

## Outstanding roadmap risks

- R8 still owns broader job-source identity, provenance/version history and
  multi-source ingestion closure.
- R9/R10 still own legal employer tenants, membership RBAC, employer jobs and
  consented tenant-scoped recruitment submissions. Catalog `companies` must not
  be treated as legal organizations.
- Privacy/retention consolidation, durable general tasks/notifications,
  dependency vulnerability evidence, licensing audit, backup/restore and
  supported-browser/production gates remain later approved work.
- Essential index definitions are verified offline; production-sized query
  plans were not inspected because main-database access was prohibited.

## Owner verification commands (Windows CMD)

Frontend and static gates:

```bat
cd frontend
node_modules\.bin\tsc.cmd -b --pretty false
npm run lint
npm run build
cd ..
.venv\Scripts\python.exe -m compileall -q app tests runner
set "DATABASE_URL=postgresql+psycopg2://guarded:guarded@127.0.0.1:1/guarded_import"
.venv\Scripts\python.exe -c "from app.main import app; assert app.openapi()['info']['title']; print('guarded application import: PASS')"
set "DATABASE_URL="
.venv\Scripts\python.exe -m pip check
git diff --check
.venv\Scripts\python.exe -m pytest --collect-only -q
.venv\Scripts\python.exe -c "from pathlib import Path; import hashlib; e={'v20261128_01_active_schema_baseline.py':'043f4632e2eaf39480f1c344edfc35ebf297a5063b72f66c7238583f8fc1014d','v20261129_01_resume_storage_metadata.py':'052cfda9a621a01f5b3d8a8ba98fccbbaacafbfeca0ba173d982283c54a3a4f7','v20261130_01_identity_foundation.py':'179356a63e1d93c5080b059707252fe6a37314cddbc35ae3e57ff3bb6d86912c','v20261201_01_verification_delivery_fencing.py':'2d9b9b7d66b103be3f8d66edcf9057a478bdb192c0ca867aaa517e1f22d266f1','v20261201_02_authentication_session_security.py':'9881ae6c19449a3b00dbbe9a65b77eb0bf19264afc2f6129fbb6dcf3b24b960c','v20261203_01_mfa_foundation.py':'3d7b7df21b0c3127ab7c6881a96ea5bb5d1c1e28d91acf6598ae3538be3cc4b2','v20261203_02_mfa_privileged_recovery.py':'2d846d83891d9b0338c5042e1f6c2cb63da9c915776226bb8b32d51771c318dd','v20261204_01_ownership_integrity.py':'a26ab5b593f816b018d8744ade5be47cb5be3a9836a41790c0828c5763a5d252','v20261205_01_application_target_role_integrity.py':'adfe5aa0d2d489beb93be845ba3a51c9ef0dde6cd5a5ab2f51b6402dec5509f2','v20261211_01_catalog_lifecycle_evidence_integrity.py':'23f73739da21fc57d66bc2f2b2ee1bf095b4106e13319d349dc95c7751424aea'}; p=Path('app/db/migrations/versions'); assert all(hashlib.sha256((p/n).read_bytes()).hexdigest()==h for n,h in e.items()); print('migration hashes: 10/10 PASS')"
```

Current expected full baseline: **552 tests** with two nonblocking warnings.

Run only with the already-approved disposable PostgreSQL 15 test database:

```bat
set "SJSG_PYTEST_DATABASE_NAME=sjsg_pytest_db"
set "TEST_DATABASE_URL=postgresql+psycopg2://sjsg_test@127.0.0.1:55432/sjsg_pytest_db"
set "ALLOW_DISPOSABLE_DATABASE_RESET=sjsg_pytest_db@127.0.0.1:55432"
.venv\Scripts\python.exe -m pytest -q tests\test_r7_candidate_overview.py
```

The owner-confirmed R7.3 baseline is **541 passed, 2 warnings in 561.26
seconds**. Run the R7.4 focused regressions:

```bat
.venv\Scripts\python.exe -m pytest -q tests\test_frontend_execution_contract.py tests\test_r7_readiness_accessibility.py
```

Expected R7.4 focused result: **11 passed**. Run the focused administrator-tab
regression:

```bat
.venv\Scripts\python.exe -m pytest -q tests\test_r7_admin_tab_accessibility.py
```

Expected focused result: **2 passed**. Run all current R7 contracts:

```bat
.venv\Scripts\python.exe -m pytest -q tests\test_r7_candidate_privacy.py tests\test_r7_navigation_accessibility.py tests\test_r7_candidate_overview.py tests\test_frontend_execution_contract.py tests\test_r7_readiness_accessibility.py tests\test_r7_admin_tab_accessibility.py
```

Expected current aggregate R7 result: **38 passed**. Then run the independently
resetting full regression:

```bat
.venv\Scripts\python.exe -m pytest -q
set "TEST_DATABASE_URL="
set "ALLOW_DISPOSABLE_DATABASE_RESET="
```

The current owner-confirmed full result is **552 passed, 2 warnings in 322.61
seconds**. Do not use a main/application database for any future rerun.

## Manual browser checklist

At **320 px**, **768 px** and **1280 px**, with candidate and administrator
accounts separately:

1. Confirm no page-level horizontal scroll and no clipped navigation, profile,
   theme, dialog or primary action; verify the mobile drawer scrolls vertically.
2. Use keyboard only: Tab to the visible skip link, activate it, confirm focus
   moves visibly to main content, then open the mobile menu with Enter/Space,
   traverse every destination and close with Escape with focus restored.
3. Confirm the active page is visually distinct and announced as current for
   every link, including direct loads of both `/` and `/dashboard`.
4. Direct-load, refresh, back and forward through every preserved candidate
   route. Confirm mobile and desktop contain the same grouped destinations.
5. Confirm administrator navigation shows only Admin Dashboard, Profile and
   MFA Security; candidate navigation must never expose Admin Dashboard.
6. With NVDA, VoiceOver or an equivalent screen reader, verify the header,
   navigation and main landmarks, labelled loading state and one useful route
   announcement after navigation.
7. Repeat at 200% zoom and in light/dark modes; confirm focus indicators,
   labels and actions remain visible and usable.
8. On Dashboard, confirm the four workflow handoffs remain usable at each
   viewport and that Analytics/Career GPS open as drill-downs while all status
   changes and custom additions remain on Application Progress.
9. Complete a learning topic, navigate through Dashboard and Roadmap, refresh,
   and confirm the same server-saved percentage returns for the active target.
10. In Analytics, use keyboard and a screen reader to open each "View ... data"
    disclosure and confirm all ten chart values are available without hover or
    color interpretation.
11. In Coding Assessments, verify the browser makes no requests to runner
    health, run, custom-test or submit-code endpoints. Confirm there is no code
    editor, custom input, run or hidden-test control.
12. Keyboard-navigate assessment tabs, difficulty/topic/skill filters, every
    question button, hints and the written-answer form. Confirm the question
    and action layouts stack without clipping at every viewport.
13. Submit a complete safe-rubric assessment and confirm deterministic feedback
    and the new assessment-history entry. Force a failed request and confirm
    all written answers remain available for retry.
14. Confirm any historical execution attempt remains read-only and no action
    can rerun, edit or delete it. Confirm examples, hints and target-aware
    recommendations remain available.
15. Confirm interview selectors have announced labels, score-trend direction is
    understandable without color, and XP/levels/badges/missions are secondary
    disclosures while progress/readiness remain primary.

## R10.5 resumed implementation checkpoint (2026-12-18)

- Owner approval is recorded for R10.5 implementation only. Existing edits
  implement the frontend publication/recruitment and candidate consent/status/
  withdrawal surfaces, typed API allowlists, stale-response cancellation and
  temporary resume URL revocation, stable payload/idempotency retry behavior,
  backend-compatible read endpoints, synthetic employer E2E fixtures and
  guarded retained-fixture backup/upgrade verification.
- No database has been accessed, the retained browser fixture remains at its
  verified migration-12 boundary, and no migration 17 exists. Do not run its
  upgrade or provision new retained fixtures without the distinct owner
  authorization required by the approved preflight.
- Completed evidence before the final tooling edits: Python compilation,
  frontend lint/build and E2E TypeScript PASS. Remaining work is final source
  review, focused contract regressions, all static checks/collection, exact
  16/16 hash verification, backup/restore procedure reconciliation and the
  final checkpoint report. R10.5 remains IN PROGRESS/BLOCKED on retained-fixture
  upgrade and one clean aggregate owner run.

## Stop point

Stop at R10.5 preflight review. R5-R9 and R10.1-R10.4 are CLOSED/PASS. R10.5
implementation and the retained browser-fixture upgrade from migration 12 to
16 require explicit, separately recorded owner approvals. Production source,
publishing and recruitment activation remain blocked. Do not access the main
database, activate production, commit, push, reset, clean or stash.

Latest retained-fixture safety batch: entrypoints now require launcher
`AssertStopped`; missing Provisioning DPAPI vaults fail closed; CMD shutdown
errors are guarded; and archive catalog/hash limitations are documented.
Static safety contracts: 3 passed. Migration hashes: 16/16 PASS. No DPAPI,
launcher, database, upgrade, provisioning or restore operation was executed.

Follow-up correction: `backup-retained-e2e.ps1` now uses a PowerShell 5.1-safe
canonical relative-path helper with containment and traversal rejection. The
failed backup directory is preserved; owner retries must select a new unused
backup destination. Static safety tests are 4/4 and migration hashes 16/16.

Provisioning correction: the synthetic caller now sends the supported
`APPROVED` verification action. Organization identity idempotency, draft
idempotency keys and resume digest/existence checks preserve deterministic
retries after interruption. Focused safety tests are 6/6; migration hashes
remain 16/16. No runtime provisioning or database operation was executed.

Interrupted MFA recovery correction: provisioning writes a private checkpoint
before the confirming factor commit, retains it on failed runs, and reuses it
only when the committed factor exists. Successful runs persist it through the
existing DPAPI update; existing-factor retries without checkpoint/vault
material remain blocked rather than regenerating MFA. The current partial
migration-16 fixture therefore requires verified migration-12 restore, ordered
upgrade and provisioning. Focused safety tests are 10/10 and migration hashes
16/16. No database, DPAPI or provisioning operation was executed.

Employer recruitment browser failure remains under investigation. `EmployerJobs`
uses semantic draft-title headings and tenant-scoped organization/draft APIs;
the failing title must not be corrected by changing the locator. Obtain a
guarded owner-side sanitized diagnostic for `/organizations` and
`/{organization_id}/job-drafts` after employer MFA login before editing. It
must report only status, item count, synthetic-organization match, selected
tenant match and expected-title presence; no trace, screenshot, video, headers,
tokens, response bodies or applicant data is permitted.

Current non-mutating verification: E2E TypeScript **PASS**, frontend aggregate
contract tests **9/9 PASS**, `git diff --check` **PASS** (with only repository
LF/CRLF normalization warnings), and immutable migration hashes **16/16 PASS**.
Focused Playwright runtime was not executed here because the retained fixture
and DPAPI state are owner-controlled. R10.5 remains open until the owner runs
the sanitized diagnostic in `R10_5_RETAINED_FIXTURE_UPGRADE.md` and establishes
the tenant/API root cause.

The owner reported no diagnostic lines from the first run. Delivery is now
fail-visible: opt-in diagnostics write only sanitized metadata directly to the
existing E2E result artifact and stdout, distinguish a missing, failed or
unmatched job-drafts request, and `run-e2e.ps1` replays only those lines even
when Playwright fails. Source review confirmed the initial empty-tenant
workspace effect was clearing the shared request generation and preventing the
selected tenant/job-drafts request; both employer pages now skip that clear
until a tenant exists. Focused contract coverage is **10/10 PASS**; no browser
runtime or fixture mutation was executed here.

Owner runtime then confirmed tenant initialization and draft loading: the
organization response was 200 with one synthetic match, the drafts response
was 200 with two items and the expected title was present. The next failure was
test-only locator ambiguity; the publication assertion is now scoped to the
accessible `R10 Synthetic Backend Engineer job draft` region with an exact
status label. Nearby title, applicant-card and security assertions were
reviewed and remain appropriately specific. Static/E2E TypeScript, lint,
contract tests **10/10** and diff checks pass; focused runtime remains pending.

Recruitment follow-up (2026-12-18): source review confirms the access-evidence
alert is conditional on a successful authorized applicant-detail response, so
the browser failure cannot be classified from the prior organization/draft
diagnostics alone. The employer spec now emits opt-in sanitized diagnostics for
recruitment list/detail initiation, failure, unmatched responses and status,
item-count and expected-title metadata; the guarded runner replays these lines
even when Playwright fails. The page now clears applicant cards before every
non-pagination tenant reload, preventing stale cross-tenant disclosure while
authorization is pending. Static/E2E TypeScript, frontend lint, frontend
contract tests **12/12**, diff check and migration hashes **16/16** pass. No
database, fixture, reset, reprovisioning or browser runtime was executed; R10.5
remains BLOCKED pending the focused owner run and subsequent aggregate gate.

Latest lifecycle repair (2026-12-18): the owner diagnostic showed a recruitment
detail `request_failed` after list success. Source review confirmed a real
cross-operation cancellation hazard: `loadApplicants()` called the shared
sensitive-scope `clear()`, so list reloads/effect cleanup could abort detail.
The page now uses independent list/detail monotonic sequences to reject stale
results; shared abort remains reserved for tenant or authenticated-user
changes. Detail and list paths emit opt-in sanitized categories for intentional abort,
unexpected cancellation, transport failure, HTTP failure and stale-generation
rejection. Browser assertions now target named detail regions rather than a
list/detail-ambiguous heading. Contract tests **12/12**, E2E TypeScript, lint,
production build, Python compilation, diff-check and migration hashes **16/16**
pass. No DB/DPAPI/fixture operation ran; the next action is the guarded
focused owner browser run, followed only by aggregate acceptance if it passes.
## R11.5 browser coverage checkpoint (2026-12-20)

Added `frontend/e2e/specs/r11-learning-credentials.spec.ts` (3 tests):
recommendation metadata/pagination/safe links, candidate credential ownership
and manual-review labeling, and admin recent-TOTP review controls. Static E2E
TypeScript and frontend lint passed. Playwright collection could not start
because `SJSG_E2E_RUN_ROOT` was unavailable; no runtime or retained-fixture
operation was attempted. Owner must run the guarded focused spec after the
migration-17 fixture is separately approved and provisioned.
## R11.5 browser coverage update (2026-12-20)

The dedicated R11 spec now collects **4 tests**: recommendation metadata,
pagination and safe-link checks; candidate credential ownership/status/details;
server-authorized lifecycle-control visibility; and admin manual-review/TOTP
controls. Mutation/concurrency semantics remain covered by the owner-confirmed
R11.3 PostgreSQL suite; browser tests intentionally do not create terminal
credential states, preserving repeatability of the stable fixture.

Executed checks: E2E TypeScript PASS, frontend lint PASS, production build
PASS, Playwright collection PASS (`4 tests`, one worker), migration hashes
17/17 PASS and diff check PASS (repository line-ending warnings only). Browser
runtime and all retained-fixture operations remain unexecuted and owner-gated.

## R11.5 execution-chain audit and verifier correction (2026-12-20)

Owner runtime stopped before Playwright after the legacy
`provision_isolated_e2e.py verify` emitted the generic isolated-fixture failure.
Source tracing confirmed that `run-e2e.ps1` was calling that legacy verifier,
whose `verify()` compared the migration-16 source tuple rather than the
current 17-entry ledger. The current runner now uses the dedicated R11 wrapper
(`provision-retained-e2e-r11.ps1 -Action VerifyFixture`), while the legacy
provisioner remains available for its intentional migration-16 backup/recovery
boundary. Its direct verifier now uses `CURRENT_MIGRATIONS`.

The R11 wrapper retains the established R10 account/resume/target/application,
organization and publication invariants by invoking that corrected read-only
verifier before checking migration-17 self-reported credential evidence.

The verifier's SQL projection audit found a second confirmed mapping defect:
12 projections are returned; coding attempts occupy index 8, organization-owner
evidence index 9, and publication evidence indexes 10-11. The helper now checks
that exact shape and returns only sanitized invariant labels, never credentials,
PII, URLs, tokens or database contents. The associated test-only historical
assertion was corrected to expect migration 16 for the legacy tuple; current
runner integration is asserted separately.

Executed after the correction:

- `pytest --noconftest tests/test_retained_fixture_safety_contract.py`: **24
  passed**.
- Related runner/provenance/R10/R11 frontend contracts with no database
  conftest: **52 passed**.
- R11 catalog/frontend contracts: **10 passed**.
- Python compilation, PowerShell 5.1 parsing, E2E TypeScript, frontend lint,
  production build and `git diff --check`: **PASS**.
- Playwright collection: focused R11 **5 tests**, full **23 tests**, both PASS
  with one worker.
- Immutable migration ledger: **17/17 PASS**, with all sixteen predecessor
  hashes unchanged.

Normal guarded pytest and browser runtime were not executed in this environment:
`TEST_DATABASE_URL` is unavailable, and DPAPI/retained fixture operations are
owner-controlled. Do not treat static or collection evidence as runtime PASS.

### Next owner command (read-only fixture verification)

From a new Windows CMD at repository root, after launcher shutdown and the
existing vault/fixture prerequisites are satisfied:

```bat
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\provision-retained-e2e-r11.ps1 -Action VerifyFixture
if errorlevel 1 exit /b %errorlevel%
```

Expected markers are `isolated_e2e_r11_fixture_verify=PASS` and
`[sjsg-r11-retained] VerifyFixture PASS`. This was the pending action at the
time of the historical checkpoint; the owner has since confirmed it. The later
backend-readiness checkpoint below is authoritative for the next action.

## R11.5 backend readiness recovery checkpoint (2026-12-20)

The owner subsequently confirmed the fixture verifier and all pre-browser
guards: database isolation PASS, migration ledger/hash **17/17**, stopped-writer
PASS and `isolated_e2e_r11_fixture_verify=PASS`. The browser runner then stopped
with a backend loopback readiness error. The source-level cause that is
confirmed is a lifecycle mismatch in the non-restart path: verification leaves
writers stopped, while `run-e2e.ps1` previously called only HTTP probes unless
`-VerifyLauncherRestart` was supplied. The runner now calls
`Ensure-LauncherReady` for that path. It starts `start-dev.cmd` only when the
launcher-owned state file is absent; otherwise it requires the existing owned
state and backend/frontend readiness. Unknown listeners remain a fail-closed
launcher error. The restart path still performs start → readiness → stop →
start → readiness before Playwright.

`Start-LauncherAndWait` now emits a sanitized readiness line on startup failure
(state presence, listener booleans and backend/frontend error-log sizes only),
then preserves the original error. No raw logs, credentials, URLs with IDs,
database access or process termination were added. The exact condition of the
latest full-run HTTP failure remains unresolved until the owner reruns with
these diagnostics; it must not be called PASS from static evidence.

Checks after this correction: selected no-database contracts **56 passed**;
Python compilation PASS; PowerShell 5.1 parse PASS; E2E TypeScript/lint/build
PASS; Playwright full collection **23 tests** PASS; immutable migration hashes
**17/17** PASS; diff check PASS (existing line-ending warnings only). Normal
pytest and browser runtime were not executed here.

### Next owner command (full guarded aggregate)

From a new Windows CMD at repository root, with the existing DPAPI vault and
already-upgraded/provisioned isolated fixture retained, do not repeat backup,
upgrade, provisioning or restoration:

```bat
set "TEST_DATABASE_URL="
set "ALLOW_DISPOSABLE_DATABASE_RESET="
call stop-dev.cmd
if errorlevel 1 exit /b %errorlevel%
test-all.cmd
if errorlevel 1 exit /b %errorlevel%
```

The command must report the existing database/hash/fixture gates, launcher
shutdown/restart and backend/frontend readiness, then browser and Python
results. Stop on any sanitized readiness, ownership or aggregate failure and
retain the reported diagnostic metadata. R11.5 remains BLOCKED until focused
browser execution and one clean aggregate pass.
