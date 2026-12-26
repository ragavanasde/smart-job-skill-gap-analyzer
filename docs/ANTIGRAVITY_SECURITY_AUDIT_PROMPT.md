# Smart Job Skill Gap Analyzer — Read-only independent security audit

You are performing an independent, read-only security and release-readiness
review of this repository. Do not connect to any database, restore or mutate
fixtures, access DPAPI/vault material, call Razorpay or another provider, send
network traffic, start production services, or install dependencies. Use source,
generated manifests and sanitized local test output only. Never print secrets,
tokens, cookies, credentials, raw webhook bodies, resume contents, personal
data or full environment values.

## Review scope

Inspect the implementation and available evidence for:

1. Authentication, MFA enrollment/login/step-up/recovery, CSRF, cookie and
   session rotation, revocation, logout races, rate limits and role checks.
2. Candidate/employer/admin authorization, organization membership, tenant
   isolation, non-disclosing errors and cross-user/cross-tenant API access.
3. Razorpay Test Mode boundaries: server-owned plan and price snapshots,
   Standard Checkout callback verification, raw-body webhook signature and
   replay handling, bounded provider calls, no raw payment instruments, no
   premium entitlement before captured-payment evidence, refund/reversal/
   chargeback/reconciliation fencing, and offline/production fail-closed
   configuration. Do not make provider calls.
4. Private resume storage, object-key authorization, deletion/export lifecycle,
   retention evidence and leakage through responses, logs or notifications.
5. API route registration/OpenAPI, response schemas, error normalization,
   secret/log redaction, bounded payloads and unsafe debug paths.
6. Docker/Compose hardening: non-root users, read-only roots, bounded tmpfs,
   dropped capabilities, no-new-privileges, health/readiness/liveness,
   trusted-proxy/CORS/cookie/CSP/security-header configuration and graceful
   shutdown.
7. Migration ordering, immutable hashes, ledger-first bootstrap, backup
   manifest/encryption/restore authorization, worker leases/generation fencing,
   retry and ambiguous-outcome handling.
8. CI/CD permissions, reproducibility, dependency pinning, license and
   vulnerability scanning. The local dependency inventory currently reports
   Python pins and npm resolved entries; offline npm auditing passes, while
   pip-audit, license and repository-secret scanners remain deferred where no
   approved scanner is available.
9. Review `scripts/performance_acceptance.py` for bounded target validation,
   provider/production host rejection, authorization handling, response-body
   redaction and honest deferred CPU/memory/database/worker metrics.
10. The 16 known Starlette HTTP 422/413 and HTTPX TestClient compatibility
   deprecation warnings. Classify them as maintenance debt unless a warning
   indicates a correctness or security regression; do not blindly upgrade.
11. The historical unguarded `SessionLocal` incident. Treat database identity
    and mutation absence as **UNCONFIRMED** unless independent evidence proves
    otherwise; do not reconnect to investigate.

## Required method and report

For every finding, provide severity (critical/high/medium/low/informational),
affected source path and line, security impact, a safe reproduction or static
evidence reference, and a concrete remediation or accepted-risk rationale.
Distinguish **verified PASS**, **FAIL**, **BLOCKED/owner-required** and
**UNCONFIRMED**. Do not treat source-string contracts as proof when a safe
behavioral check is available. Confirm that negative authorization and
fail-closed cases remain covered.

Return a concise report with:

- scope and evidence inspected;
- confirmed defects and required corrections;
- external blockers (hosted CI, staging runtime/security review, provider
  account/webhook setup, backup/rollback rehearsal, dependency license and
  vulnerability scans, and production authorization);
- residual risks and a prioritized release recommendation.

This audit is independent review preparation. It does not authorize production
activation, live payment traffic, external delivery, irreversible deletion or
changes to migration files.
