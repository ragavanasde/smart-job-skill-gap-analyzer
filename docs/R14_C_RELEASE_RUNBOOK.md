# R14-C staging and release runbook

R14-C is an owner-operated staging gate. It does not activate live payments,
external delivery, affiliate functionality or irreversible deletion. All
runtime identities must be synthetic and disposable.

## Ordered gates

1. Stop development services and verify that the target staging database is a
   disposable instance with an exact owner-approved identity. Never reuse the
   retained browser fixture or the main database.
2. Verify the 21/21 immutable migration manifest and a manifest-bound encrypted
   backup. A restore rehearsal must be disposable and independently verified;
   rollback is verified restoration, never a destructive downgrade.
3. Run `scripts/r14c_release_gate.py`, configuration/security contracts and the
   worker process acceptance. The worker registry must be an explicit
   task-kind-bound module; missing or disabled handlers fail closed.
4. Validate the effective Compose/Render configuration, non-root/read-only
   filesystem, health/readiness, trusted proxy, HTTPS, secure cookies, CORS,
   CSP, secret redaction and graceful shutdown. Capture exited-service logs and
   exit codes before cleanup.
5. Run synthetic smoke workflows for registration, login/logout, free candidate
   workflows, employer tenant isolation, privacy/closure revocation,
   subscription reconciliation and notification access. No raw credentials,
   resume contents, evidence URLs or payment material may be captured.
6. Run the full backend and browser aggregate once all focused gates pass.
   Record the source revision, migration manifest, environment profile and
   warning inventory with the result.

## Stop conditions and recovery

Stop on an unexpected database identity, missing approval token, migration
ledger mismatch, unverified backup, provider activation, secret exposure,
failed security assertion, stale worker generation or ambiguous financial
outcome. Preserve diagnostics and restore only through the independently
verified disposable backup. Do not run global Docker prune, broad deletion or
an in-place migration downgrade.

## External blockers

TLS termination/domain ownership, secret custody, private object storage,
provider-specific vulnerability/license reports, hosted CI execution and
independent security review remain owner/staging dependencies. The repository
contracts do not claim those external gates have passed.
