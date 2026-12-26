# R14 Production Readiness and Release Closure Preflight

## Current R14 completion checkpoint (2026-12-24)

R14-A, R14-B, R14-C and the local aggregate are **CLOSED/PASS** on
owner-confirmed evidence: **929 passed, 16 warnings in 2040.34 seconds**, full
browser workflow PASS, `r14b_c_disposable_acceptance=PASS`, and all preceding
guarded phases succeeded. Immutable migration verification remains separately
recorded as 21/21 with 20 predecessors unchanged. This closes local engineering
and disposable acceptance only; hosted CI, staging runtime/security review,
Python vulnerability/license scans and production authorization remain open.
The historical unguarded SessionLocal incident remains UNCONFIRMED. The 16
Starlette/HTTPX compatibility warnings are R14 maintenance debt. Affiliate
integration is excluded and live payments remain disabled.

Next authorized sequence: expanded role/skill catalog, smart employer
job-creation enhancements, then Razorpay sandbox integration, each after its
own reviewed preflight.

The next catalog batch has an additive migration-22 foundation locally
implemented (`20261225_01_role_skill_catalog`, SHA-256
`7ad9ea255249f5b6ab1bc6d2c9934a7db45c28d0e96989713be490ae2e509224`), with
22/22 immutable verification and 21 predecessors unchanged. Its importer is
offline-only and does not claim any imported record counts until an approved
official dataset package is supplied.

R14-A is **CLOSED/PASS** on owner-confirmed runtime evidence: 22 Python
contracts with one known warning; immutable migration hashes 21/21 and all 20
predecessors unchanged; PowerShell contracts; image preflight; backend/frontend
health and runtime hardening; repeated bootstrap; genuine outage HTTP 503;
bounded readiness 503 in 4021.3 ms; liveness 200; automatic recovery;
incompatible-ledger rejection; backup/restore/tamper rejection; graceful
shutdown; five-resource cleanup; and `r14a_compose_acceptance=PASS`.

R14-B owner-confirmed focused evidence is **11 contracts in 2.24s plus 22
PostgreSQL durable-task compatibility tests in 54.38s**, with disposable
database guard PASS, migration integrity 21/21 PASS, dependency inventory
(80 Python pins/319 npm resolved entries), frontend lint/build/E2E TypeScript
PASS and `r14b_focused=PASS`. This evidence does not claim hosted CI or
staging deployment. The worker
boundary is `app/services/durable_task_worker.py` and
`scripts/durable_worker.py`: it reuses R13 lease/generation fencing and
terminal erasure, commits a claim before handler execution, never holds a
database session across handler I/O, bounds concurrency/batch size, performs
lease recovery, drains on a stop event, treats missing/failed handlers as
ambiguous reconciliation outcomes and emits allowlisted JSON operational
events. `docker-compose.r14.yml` provides an opt-in `worker` profile with the
same non-root/read-only hardening and no host port. `.github/workflows/r14-ci.yml`
runs pinned installs, compilation, hashes, focused contracts, dependency
inventory, pip check and frontend gates with `contents: read` only.
`app/services/durable_task_registry.py` now provides the explicit task-kind
allowlist; `app.services.r14_task_handlers:HANDLER_REGISTRY` keeps all
side-effect adapters disabled until separate review, while the disposable
worker probe uses only a no-I/O synthetic handler.

The local R14-B gate is **24/24 independent contracts** after the explicit
registry and worker-binding regressions. R14-A contracts remain
22/22 with one known Starlette/HTTPX warning. Python compilation,
`dependency_manifest=PASS`, migration hashes 21/21 and diff validation pass.
The worker wrapper now binds `DATABASE_URL` to the independently guarded
`SJSG_PYTEST_DATABASE_URL` only after the read-only guard succeeds, restores
any inherited value, and rejects conflicting application or stored pytest URLs
before importing SQLAlchemy. Its live probe also verifies the internal
PostgreSQL server port. The prior owner identity failure did not include a
sanitized endpoint or mutation evidence; both remain **UNCONFIRMED**.
The latest owner aggregate exposed two test-infrastructure boundaries now
corrected locally: R14-A production `Settings` contracts omitted the offline
webhook fields, so an inherited process-local signing key caused the payment
activation error to appear before the HTTPS/proxy assertion; and four R14-B
negative identity tests were not marked as database-independent, allowing
normal autouse schema teardown to run against intentionally invalid settings.
The production contract now supplies explicit disabled webhook values, while
the four tests carry `database_guard_contract`; both autouse database fixtures
skip that marker only. Normal aggregate collection remains **929 tests** and
includes each negative test exactly once.
The owner command in `docs/SESSION_HANDOFF.md` additionally exercises the
accepted R13 durable-task/email compatibility modules under disposable
PostgreSQL. The new worker-process registry path and CI-host run still require
the consolidated owner gate; no staging deployment or production provider
activation is claimed.

The probe binds `R14_WORKER_PROBE_TASK_ID` so a prior queued task cannot be
claimed accidentally, preserves sanitized child stdout/stderr on nonzero exit,
and retires active synthetic rows through the legal `CANCELLED` transition;
immutable task evidence is never deleted.
The latest owner run reached the child process but its nonzero diagnostic was
masked by an illegal probe `DELETE`. Source tracing confirmed a positional
call into the keyword-only durable-task service APIs; the worker now uses
keyword arguments and the corrected path preserves primary child diagnostics
while reporting cleanup failures separately.

R14-C is **IMPLEMENTED AS A DATABASE-INDEPENDENT RELEASE GATE; OWNER
STAGING/SECURITY REVIEW PENDING**. `scripts/r14c_release_gate.py` validates the
ledger-first bootstrap, hardened Compose profile, least-privilege workflow,
secret boundary and recovery tooling without connecting to a database.
`scripts/r14c_staging_acceptance.ps1` requires an explicit process-scoped
approval token and uses the existing PowerShell-native wrapper for Compose
configuration checks. The ordered operator runbook is
`docs/R14_C_RELEASE_RUNBOOK.md`. External TLS/domain, secret custody, private
storage, scanner reports, hosted CI and independent security review remain
release blockers.
The current database-independent collection is **929 tests**. Offline npm
audit reports zero vulnerabilities across 319 resolved entries; `pip-audit`
and a license scanner are not installed, so Python vulnerability and license
inventories remain deferred rather than claimed.

## R14-A implementation status (closed; historical detail)

The pre-acceptance R14-A record below is superseded; R14-A is now
**CLOSED/PASS**. The
implementation is additive and does not alter any of the 21 migration files.
`create_tables.py` now delegates to `scripts/deploy_bootstrap.py`, which refuses
unledgered populated schemas, applies only the ordered migration registry and
prints `deployment_bootstrap=PASS migration_count=21` after exact-ledger
verification. `/ready` is a sanitized 503/200 readiness contract that checks
database reachability and the complete ledger without exposing identity data.

The backend and frontend have reproducible non-root container definitions,
read-only runtime filesystems, bounded tmpfs/resource settings, health checks,
graceful Uvicorn shutdown and explicit trusted-proxy configuration. Production
settings now require HTTPS for both public URLs, a literal proxy IP/CIDR
allowlist, explicit CORS origins and the existing durable S3/offline-payment
fail-closed controls. The manifest verifier checks artifact hashes and can
require an externally attested AES-256 encryption boundary; it does not fetch,
restore or mutate a database.

Database-independent R14-A contracts are in
`tests/test_r14a_production_readiness.py` and run only with the explicit
`--r14a-contracts -m r14a_contract` guard. Local checks performed in this batch
are recorded in the handoff; no database, retained fixture or production
service was accessed. R14-A is not PASS until the guarded owner command below
executes its focused contracts, migration hashes, frontend checks and container
configuration checks successfully.

Local evidence: the twenty-two R14-A contracts pass under the independent guard,
including real FastAPI 200/503 endpoint behavior, fail-closed connection
timeouts and PowerShell 5.1 HTTP 503 versus transport classification;
Python compilation, PowerShell 5.1 parsing for the launcher/backup scripts,
Docker Compose config validation, frontend lint/build/E2E TypeScript,
`git diff --check`, and immutable migration hashes **21/21** pass. Full pytest
expected collection is **901 tests** (the pre-existing 879 plus twenty-two new
R14-A contracts); full collection was not rerun locally. The focused run emits
one known Starlette/HTTPX TestClient compatibility warning, deferred as
non-blocking R14 maintenance debt.
The default sandbox cannot read the Docker Desktop config/named pipe, while
explicit command-scoped escalation successfully ran read-only `docker version`
and `docker compose version` probes. No Docker resource was changed; the
mutation-capable rehearsal remains an owner approval gate.
`scripts/r14a_native.ps1` centralizes PowerShell native stderr/exit-code
handling without throwing before callers can inspect a result; its diagnostics
redact credential-like values. `r14a_native_contract.ps1` covers
success-with-stderr, missing executables, inspectable failures and partial
cleanup. `r14a_project_recovery.ps1` performs daemon-probed, exact
`com.docker.compose.project` label-bound cleanup of containers, networks and
volumes only, preserving images and build cache; `r14a_recovery_contract.ps1`
covers missing ephemeral configuration, partial initialization, ownership
mismatch, stderr-warning filtering, sanitized daemon failure and idempotent
repeated cleanup.
`scripts/r14a_compose_acceptance.ps1` now
supplies the missing disposable runtime gate: actual image builds, private
Compose PostgreSQL bootstrap and
readiness, repeated/incompatible-ledger behavior, non-root/read-only/health
checks, pg_dump/pg_restore, manifest tamper rejection and graceful shutdown;
its cleanup uses the same label-bound recovery path even after a partial
initialization.
The Windows-native integration avoids PowerShell 5.1 Docker Go-template
serialization: ownership and health checks parse structured `docker inspect`
JSON from isolated stdout, and the native process wrapper preserves Windows
argument quoting while stderr is retained only for sanitized
diagnostics. Failure output includes the current phase, readiness status,
`docker compose ps --all`, exact project-labelled service states, exit/health
codes and bounded redacted logs before cleanup. The server-level Nginx include
does not redeclare the base image's http-level request/proxy/FastCGI/uWSGI/
SCGI temporary paths, avoiding same-path different-level conflicts. Compose
mounts bounded tmpfs paths with non-root-compatible permissions for `/tmp`,
`/var/cache/nginx` and `/var/run` without relaxing the read-only root. Native,
recovery and exited-service diagnostics contracts cover successful stderr,
genuine failures, structured ownership, mismatched labels, repeated cleanup,
partial initialization and redacted service logs; Docker runtime still
requires owner execution.
The dump rehearsal is intentionally unencrypted and is never presented as a
production encryption proof; the independent manifest contract requires an
external AES-256 attestation. The default sandbox cannot access Docker's
daemon pipe; command-scoped read-only Docker probes succeed under explicit
escalation. No database-backed pytest, container startup, backup, restore, migration
execution, retained-fixture operation or browser runtime was performed here. A
local rehearsal invocation reached the Docker command boundary and stopped
before resource creation because the daemon/API was unavailable; its sanitized
exit-code/stderr diagnostic is retained for the owner run.

The latest owner runtime reached healthy PostgreSQL, API readiness and Nginx
worker startup, then reported the frontend health state as `starting` after
four seconds. The frontend image declares a 30-second probe interval, so this
was before its first scheduled health probe; the previous acceptance path
treated that intermediate state as a failure. The centralized health helper now polls structured `docker inspect`
JSON with a monotonic clock, derives a bounded deadline from the actual image
healthcheck (including Docker's nanosecond duration representation), records
sanitized bounded health history, and distinguishes starting, healthy,
unhealthy, exited, dead, missing and malformed states. The same helper gates
graceful stop transitions; the HTTP readiness helper synchronizes database
outage/recovery. The deterministic contract now covers all of those transitions
and `Get-ContainerId` rejects missing or ambiguous Compose identities. This is
locally validated only; the owner must run the bounded diagnostic command at
the top of `docs/SESSION_HANDOFF.md`. R14-A remains OPEN/BLOCKED until actual runtime markers
pass.
Every Compose shell probe now propagates its native exit code before the next
phase, preventing failed SQL, dump or restore operations from being hidden by a
later readiness check.

The subsequent owner outage attempt passed startup, hardening and repeated
bootstrap, then failed only at `readiness_outage_recovery`: PostgreSQL stopped
with exit code 0, the API stayed running/unhealthy, and sequential host probes
recorded `status=0; kind=timeout` for 91.123 seconds rather than an observed
HTTP 503. Source and timeout-budget analysis confirmed that the synchronous
`/ready` route borrowed the ordinary SQLAlchemy `pool_pre_ping` engine;
`connect_timeout=3` does not bound a stale pooled socket. Readiness now uses a
dedicated `NullPool` engine with bounded connection establishment. The
instrumentation is consolidated in the existing Compose acceptance script and
requires genuine HTTP 503 outage responses, database-independent HTTP 200
liveness and HTTP 200 recovery before later ledger/backup/tamper/shutdown
phases. Docker runtime remains owner-only; no runtime PASS is claimed locally.

## Status and approval boundary

Prepared 2026-12-24 after owner-confirmed R13.5 closure and refined on owner
architecture approval. R14-A is **IMPLEMENTED LOCALLY; OWNER RUNTIME
ACCEPTANCE PENDING**. No deployment, provider selection, database operation,
live payment, or retained-fixture mutation has been performed. Owner approval
remains required for runtime execution and any production or staging
credential custody.

The first owner Docker rehearsal reached the isolated PostgreSQL health gate
but failed during `compose_build_and_start`: frontend Nginx could not create
`/tmp/proxy_temp` on the read-only image layer, and the default Compose status
view did not expose the exited API container. This confirms a runtime
filesystem/diagnostics defect, not a backend bootstrap root cause. The
correction mounts every Nginx temporary path on bounded tmpfs, makes frontend
startup wait for a healthy API, and records `compose ps --all` plus exact
project-labelled exit/health/log diagnostics. The owner must rerun the focused
rehearsal; R14-A remains OPEN/BLOCKED until runtime markers pass.

The subsequent owner run confirmed the next startup defect: the API exited
with code 1 because the entrypoint executed `python scripts/deploy_bootstrap.py`
and Python could not discover the sibling `app` package. The entrypoint and
all repeat/incompatible bootstrap calls now use `python -m scripts.deploy_bootstrap`
from `/srv/app`. A database-free preflight runs inside the built backend image
before Compose startup, validating required copied files, entrypoint
executability, import discovery and the 21-module migration chain; the
frontend image is checked with `nginx -t` under its hardened runtime.
The latest owner image-preflight failure was a test assumption rather than a
missing deployment file: `app` is an intentional PEP 420 namespace package and
has no `app/__init__.py`. The preflight now validates the namespace directory,
required module origins under `/srv/app`, entrypoint commands and the unique
21-module registry without creating a regular-package marker.

R13.5 and aggregate R13 are **CLOSED/PASS** on 879 backend tests in 1236.20s,
full browser workflow PASS and safe launcher shutdown PASS. Database isolation
and immutable migration hashes **21/21** (20 predecessors unchanged) were
verified in the preceding guarded acceptance and are recorded separately from
the final summary. The prior unguarded `SessionLocal` incident remains
UNCONFIRMED for database identity and mutation absence. Affiliate integration
is excluded from future commercial scope; learning recommendations and
candidate credentials remain supported.

## Evidence-backed inventory

The following reusable foundations were inspected. Thirteen R14-A database-
independent contracts and local static/frontend checks have now executed;
owner-only database, container-runtime and deployment operations remain
unexecuted.

| Area | Existing implementation | R14 consequence |
| --- | --- | --- |
| Configuration and fail-closed production checks | `app/core/config.py` validates explicit CORS origins, HTTPS production frontend, strong JWT, S3 resume configuration and disabled offline payment/MFA activation. | Extend only with additive production checks and safe negative tests; never infer provider readiness from settings presence. |
| HTTP security | `app/main.py` has explicit CORS, `X-Content-Type-Options`, `X-Frame-Options`, Referrer/Permissions policies, no-store sensitive responses and a production CSP. | Verify proxy/TLS assumptions, HSTS at the TLS terminator, cookie flags and CSP against the built frontend. |
| Sessions and CSRF | `app/services/authentication_session_service.py` and `app/api/auth_api.py` issue HttpOnly refresh/CSRF cookies and validate CSRF on mutations. | Confirm `Secure`, `SameSite`, trusted-origin and logout behavior in staging; no bearer-token persistence. |
| Health/readiness and launcher | `/health` in `app/main.py`; `scripts/dev-launcher.ps1`, `scripts/run-e2e.ps1`, `start-dev.cmd` and `stop-dev.cmd` own readiness, shutdown and process isolation. | Add deployment health semantics, graceful worker drain and duplicate-process/exit-code checks without weakening current guards. |
| Migrations and isolation | `app/db/migrations/runner.py`, `scripts/dev_database_guard.py`, `scripts/verify_migration_hashes.py` and retained R13 tooling enforce ordered ledgers and disposable identity. | Production rollout must use the same ordered migration preflight, backup manifest binding and rollback stop conditions. All 21 hashes stay immutable. |
| Bootstrap/deploy sequencing | `create_tables.py` now delegates to `scripts/deploy_bootstrap.py`; `render.yaml` invokes only that compatibility entry point in pre-deploy. | The ledger-first path refuses populated unledgered/incompatible schemas and verifies the exact ordered registry; no unversioned production tables or silent repair are allowed. |
| Durable work | `app/services/durable_task_service.py`, R13 task/notification models and existing lease/fencing tests provide PostgreSQL-backed polling primitives. | Define worker ownership, lease recovery, shutdown and observability; do not add Redis/Celery/WebSockets. |
| Resume storage | `app/core/config.py`, `app/services/resume_storage.py`, `DEPLOYMENT.md` and retained backup/restore scripts support local development and guarded S3 configuration. | Production requires an approved private S3-compatible store, TLS, encryption, versioning, least privilege and restore rehearsal. |
| Frontend delivery | `frontend/package.json` provides deterministic TypeScript, lint, build and Playwright commands; R7-R13 specs exercise accessibility and stale state. | Add deployment smoke checks, CSP/static-host fallback checks and preserve all accessible names, contrast and worker isolation. |
| CI/deployment definition | `render.yaml` defines a Python API and Vite static service with pre-deploy migrations and `/health`; no repository CI workflow was found. | A minimal CI/CD pipeline and protected release checklist are missing and must be owner-approved. |

## Gaps and risks

1. R14-A now supplies Dockerfiles/Compose, non-root users, read-only
   filesystems, healthchecks, graceful shutdown and resource limits. Actual
   image builds and runtime probes remain an owner-only gate in
   `scripts/r14a_compose_acceptance.ps1`.
2. `create_tables.py` and Render now use the ledger-first bootstrap. Disposable
   empty/populated/repeat/incompatible-ledger behavior is covered by the new
   owner rehearsal; production rollout still requires that evidence.
3. Production HTTPS, HSTS, trusted proxy CIDRs, cookies and exact CORS origins
   have fail-closed settings and contract tests. TLS termination and proxy
   behavior still require staging evidence.
4. CORS rejects wildcards, duplicates and path-bearing origins in executable
   contracts. A staging origin inventory remains an external release gate.
5. `/ready` now validates database reachability and the exact migration ledger
   with sanitized 503/200 responses. Worker availability and operational
   monitoring remain R14-B scope; readiness must not become an auth bypass.
6. Worker execution is currently explicit/polling-oriented. R14 needs an
   operator-owned worker lifecycle, bounded shutdown, lease fencing, retry
   metrics and crash recovery. It must not hold transactions across external
   I/O or reactivate revoked users/organizations.
7. Backup scripts have strong retained-fixture safeguards, but production RPO,
   RTO, encrypted backup custody, restore drills and incident ownership remain
   unproven. No production backup is created in R14 preflight.
8. Structured metrics, alert routing, log retention and redaction verification
   are not established as a production package. Logs must exclude credentials,
   raw resume/evidence URLs, payment material, tokens and cross-tenant data.
9. No CI workflow was found. Required gates include Python compilation,
   frontend lint/typecheck/build, OpenAPI/route contracts, migration hashes,
   disposable PostgreSQL, focused browser and one clean aggregate. Dependency
   and license/vulnerability reports are also release gates.
10. The final R13 aggregate reported 16 warnings. They remain non-blocking
    maintenance debt: known Starlette HTTP 422/413 deprecations and HTTPX
    TestClient compatibility deprecation evidence. R14 should inventory and
    budget their remediation, but must not blindly upgrade dependencies or
    suppress warnings.
11. The prior unguarded `SessionLocal` incident has unresolved database
    identity and mutation-absence status. It remains a release risk until an
    owner-approved forensic decision; R14 cannot claim that incident closed.

## Production security invariants

- `ENVIRONMENT=production` must fail closed unless a strong unique JWT,
  complete durable resume configuration, explicit HTTPS origins, approved
  secrets custody and migration ledger are present.
- Live payment, Razorpay, email, affiliate, credential-verification and other
  external providers remain disabled until separate provider, legal, privacy
  and operational approval. Offline payment tests never authorize production.
- No raw card data, UPI credentials, provider secrets, MFA factors, resume
  documents or sensitive evidence URLs are stored in application records or
  logs. Secrets come from approved runtime custody, never repository files.
- Candidate applications, required assessments, learning, credentials,
  matching and recruitment remain available under their existing free and
  tenant/security rules. Premium state cannot influence matching, ranking,
  employer visibility, credential verification or hiring decisions.
- Every mutation remains authenticated, owner/tenant scoped, CSRF protected as
  applicable, recent-TOTP protected for privileged financial/admin actions,
  idempotent and version checked. Logout, deletion and organization closure
  revoke sensitive work and cannot be undone by stale workers or webhooks.
- All migrations remain additive and ordered. Migration 21 and all 20
  predecessors are byte-for-byte immutable; populated-schema downgrade is
  rejected and recovery uses a verified backup, never an ad-hoc downgrade.

## Consolidated implementation batches

The former five-workstream outline below is retained only as historical detail;
the approved execution sequence is the following three batches. Consolidation
removes duplicate audits and commands without removing any acceptance gate.

### R14-A — Containerization, production configuration, TLS/proxy contract, migration, backup and recovery tooling

Build the smallest reviewed Docker/Compose topology (API, static frontend and
the existing PostgreSQL boundary only where disposable/local development
requires it), reusing `render.yaml` rather than introducing a second
deployment architecture. Add a non-root image, pinned build inputs, explicit
environment schema, secret-custody boundary, proxy/TLS and trusted-origin
contract, cookie/CORS/security-header checks, and redacted configuration
diagnostics. Replace the deployment sequence `create_tables.py && migration
upgrade` with an explicitly reviewed, non-destructive preflight/upgrade order;
`create_tables.py` must not create an unversioned production schema or mask a
missing/partial ledger. Reuse the migration hash verifier, disposable guard,
backup manifest binding and retained restore procedures for a production-safe
backup/recovery wrapper. No provider activation is included.

Acceptance: negative production configuration tests; non-root/read-only image
checks; exact origin/proxy/cookie/CORS/header behavior; migration 21/21 hash
verification and ordered current upgrade; protected downgrade; manifest-bound
encrypted backup and disposable restore rehearsal; explicit stop-on-mismatch,
recovery idempotency and preservation of privacy, recruitment, credentials and
financial evidence; no secret or PII leakage.

### R14-B — PostgreSQL worker lifecycle, health/readiness, monitoring, GitHub Actions CI/CD, dependency/license/vulnerability review and warning remediation

Define one operator-owned worker process using existing PostgreSQL leases,
fencing and durable task payload-erasure rules. Add bounded claim/retry/lease
recovery, graceful drain, readiness distinct from liveness, and lightweight
sanitized structured logs/metrics with bounded retention. Add a minimal
protected GitHub Actions workflow that calls existing compile, static-contract,
frontend lint/typecheck/build, OpenAPI, migration-hash, disposable PostgreSQL,
focused Playwright and clean aggregate commands. Generate dependency,
license/attribution and vulnerability inventories from pinned manifests.
Audit all 16 warnings: remediate compatible Starlette 422/413 and HTTPX
TestClient deprecations only with behavior-preserving, pinned changes; any
warning without confirmed evidence remains visible technical debt, never
suppressed.

Acceptance: duplicate-worker/crash/lease/generation tests; revocation and
closure fencing; shutdown exit-code and readiness tests; sanitized log/metric
assertions; CI artifact/source-revision binding; reproducible lockfile install;
license and vulnerability review; and warning classification with no blind
dependency upgrade.

### R14-C — Staging verification, independent security review and final release acceptance

Run the complete guarded staging matrix with synthetic identities only:
authentication/MFA, candidate/employer free workflows, learning/credentials,
privacy and organization closure, offline subscription states, accessibility,
backup/restore and worker failure injection. Perform an independent security
review of authorization, tenant isolation, secret handling, proxy trust,
headers/cookies/CORS, migration/recovery, logs and supply-chain evidence.
Require explicit operator, privacy/security and legal sign-off and one clean
final aggregate before a go/no-go decision. R14-C does not activate live
payments, Razorpay, affiliate links, irreversible deletion or external
delivery.

### Historical five-workstream detail (superseded by R14-A/B/C)

### R14.1 — Container and production configuration baseline

Add the smallest reviewed Docker/Compose or equivalent deployment artifacts,
non-root/runtime policy, explicit environment schema, proxy/TLS contract,
cookie/CORS/security-header checks and redacted configuration diagnostics.
Do not enable providers. Acceptance requires negative production configuration
tests, safe health/readiness behavior, no secret leakage, image/build
reproducibility and frontend/API origin verification.

### R14.2 — Migration, backup and recovery release tooling

Reuse the migration runner, hash verifier, database guard and retained-fixture
manifest/restore procedures. Add production-safe preflight, encrypted backup
manifest binding, restore rehearsal in disposable staging, stop-on-mismatch
behavior and documented RPO/RTO. Acceptance requires all 21 hashes, ordered
upgrade, protected downgrade, backup integrity, recovery idempotency and
preservation of privacy, recruitment, credential and financial evidence.

### R14.3 — Worker lifecycle, health and monitoring

Define one operator-owned worker process using existing PostgreSQL leases and
fencing. Add bounded claim/retry/lease recovery, graceful drain, readiness and
sanitized structured operational events/metrics. Acceptance covers duplicate
workers, crash recovery, stale generation, revocation/closure fencing,
shutdown exit codes, health/readiness separation and redaction.

### R14.4 — CI/CD and dependency hardening

Create a minimal protected pipeline using existing commands: compile, static
contracts, frontend lint/typecheck/build, OpenAPI, migration hashes, disposable
PostgreSQL, focused suites, Playwright collection and one clean aggregate.
Generate dependency/license/vulnerability inventories and classify the 16 known
warnings. Acceptance requires reproducible lockfile installs, no unreviewed
license, vulnerability or warning suppression, and release artifacts bound to
the tested source revision.

### R14.5 — Staging release gate and go/no-go

Run the complete guarded staging matrix with synthetic identities only:
authentication/MFA, candidate/employer free workflows, learning/credentials,
privacy and organization closure, subscription offline states, accessibility,
backup/restore and worker failure injection. Require explicit operator,
privacy/security and legal sign-off before any production activation. R14.5
does not activate live payments, affiliate links, irreversible deletion or
external delivery.

The planned role/skill catalog expansion and smart employer job creation are
separate product batches dependent on R13 security and R14 API/deployment
contracts. Razorpay sandbox integration is a future, separately approved
payment-provider batch; it is not part of R14.1-R14.5 and cannot change
commission/ranking or hiring independence. Affiliate integration remains
excluded.

## Critical path, effort and parallel preparation

Planning estimate for one experienced contributor is **24–36 productive
engineering hours**, plus **8–14 hours of disposable/staging runtime testing**
and owner review. This is a planning range, not a promise; it excludes hosting,
provider, legal, incident and external approval delays.

| Batch | Active engineering | Runtime testing/review | Critical dependency |
| --- | ---: | ---: | --- |
| R14-A | 10–15 h | 3–5 h | Owner chooses Render-compatible deployment versus local Compose staging; no provider commitment required. |
| R14-B | 9–13 h | 3–5 h | R14-A configuration/readiness contract and approved CI runner permissions. |
| R14-C | 5–8 h | 2–4 h | R14-A/B evidence plus independent security/operator review. |

The critical path is R14-A → R14-B → R14-C. While R14-A is under review,
the following may be prepared in parallel without deployment or secrets:
Dockerfile/Compose threat review, current configuration-variable inventory,
GitHub Actions job definitions, license/vulnerability inventory, warning-call
site inventory and a sanitized acceptance manifest. Parallel work must not
create a migration, access a database or select an irreversible provider.
Each batch requires focused runtime acceptance before the next starts; failure
stops progression and preserves the last verified state.

## Blocking owner decisions and recommended defaults

Only these decisions block R14-A approval:

- **Deployment target:** retain Render-compatible service boundaries as the
  default and use Compose only for disposable/local parity. Do not approve a
  second production topology without an operational owner.
- **TLS/proxy ownership:** terminate TLS at the selected platform, use a single
  canonical HTTPS frontend origin, and reject untrusted forwarded headers by
  default. HSTS and secure cookies require staging confirmation.
- **Secret custody:** use the platform secret store or DPAPI bootstrap for
  non-production only; never add repository or plaintext secret files. Production
  key rotation and recovery ownership must be named before deployment.
- **Resume storage:** select one private S3-compatible provider and approve its
  encryption, versioning, least-privilege policy and restore procedure. Until
  then, production remains disabled.
- **Recovery/operations:** approve RPO/RTO, encrypted backup retention,
  restore authority, worker hosting and sanitized alert destination. The
  low-maintenance default is PostgreSQL leases plus polling and platform logs,
  not a new queue or observability service.
- **CI ownership:** approve GitHub Actions permissions and protected release
  environment. Use the existing commands and pinned lockfiles by default.

Provider choice, live payment/Razorpay activation, affiliate behavior, legal
retention, irreversible deletion and production credential-verification remain
separate approval gates and are not required to begin provider-neutral R14-A
implementation preparation.

## Acceptance and regression matrix

- **Configuration:** production rejects weak/missing JWT, HTTP public origins,
  wildcard CORS, local resume storage, invalid S3 endpoint/versioning,
  accidental offline payment flags and incomplete keyrings; errors are safe.
- **HTTP/security:** exact CORS credentials/origin matrix, Secure/HttpOnly/
  SameSite cookies, CSRF and trusted-origin checks, CSP/header assertions,
  no-store sensitive responses, proxy/TLS behavior and no open redirect.
- **Database/migrations:** disposable identity guard, 21/21 hashes, ordered
  current upgrade, historical boundaries, repeat-safe initialization,
  protected downgrade, backup/restore and no mutation of retained fixtures.
- **Durable work:** claim race, lease expiry, generation fencing, retries and
  ambiguity, graceful stop, crash recovery, task payload erasure and no work
  after deletion/closure/revocation.
- **Frontend/browser:** all prior R1-R13 workflows, responsive 320/768/1280
  layouts, keyboard/focus/axe checks, stale requests, logout/tenant switching,
  accessible names/roles/contrast and safe link behavior. No raw secrets,
  evidence URLs, screenshots or traces.
- **Operations:** sanitized logs/metrics, liveness/readiness, bounded resource
  use, worker health, alert thresholds, backup freshness and restore evidence.
- **Supply chain:** pinned dependencies, lockfile consistency, license and
  vulnerability review, warning inventory and exact artifact provenance.
- **Release:** one clean aggregate and explicit owner go/no-go. A collection
  result is not runtime PASS; any required unexecuted gate is BLOCKED.

## Historical five-batch dependency estimate (superseded)

Required decisions before R14.1 are deployment target (Render versus reviewed
Compose/staging), TLS termination and domain, private object-storage provider,
backup retention/RPO/RTO, worker hosting, alert destination, CI provider,
secret custody, warning-remediation policy and legal/privacy retention policy.
Production deletion, financial retention, live Razorpay and any provider
activation remain separately blocked.

Planning estimate for one experienced contributor is **20–28 productive hours**
for R14.1-R14.5 under the active roadmap assumptions, excluding provider/legal
approval and operational incidents. The order is strict: R14.1 → R14.2 →
R14.3 → R14.4 → R14.5. Each batch requires focused runtime acceptance before
the next begins; a failed gate stops progression and preserves the prior
verified state.

## Current result

**PASS — preflight complete; R14-A is implementation-ready pending explicit
owner batch approval.** The three-batch plan preserves all mandatory gates,
21 immutable migrations, free workflows, security boundaries, learning
recommendations and credential functionality.

## Historical result (superseded by the consolidated plan)

**PASS — preflight complete; implementation BLOCKED pending owner approval.**
R13 closure is evidence-backed, R14 gaps and reusable foundations are
identified, and the plan preserves all 21 migrations, free workflows,
security boundaries, learning recommendations and credential functionality.
