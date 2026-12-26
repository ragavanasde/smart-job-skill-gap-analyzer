---
name: SJSG Security Audit
description: Use when performing or preparing security review for the Smart Job Skill Gap Analyzer - isolated scanner gates, secret scanning, authorization review scope, and honest security status reporting.
---

# SJSG Security Audit

## Scanner gate (the only authoritative local gate)

```cmd
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File scripts\e5_scanner_acceptance.ps1 -PrepareGitleaks -PipAuditOsvUrl https://api.osv.dev/v1/query
```

Behavior contract (do not modify):

- Scanners install only in a temporary venv from the hash-pinned manifest
  `scripts\security_scanner_requirements.txt`; application dependencies are
  never touched.
- Gitleaks binary is verified against its published checksum before use.
- A scanner that cannot reach its advisory service reports DEFERRED and keeps
  the gate BLOCKED — never converted to PASS.
- Findings are reduced to sanitized status markers in release logs.
- Current status and evidence history: `docs/SECURITY_SCANNING.md`.

## Independent review

The read-only independent audit prompt is
`docs/ANTIGRAVITY_SECURITY_AUDIT_PROMPT.md`. It defines the review scope:
authentication/MFA/CSRF, tenant isolation, Razorpay boundaries (server-owned
plan mapping, signature verification, no premium before captured-payment
evidence, reconciliation fencing), resume storage lifecycle, Docker
hardening, migration integrity, worker fencing, and dependency scanning.
Run it read-only; it authorizes nothing.

## Review checklist for security-sensitive changes

- Negative authorization and fail-closed cases stay covered by executable
  behavioral tests (source-string contracts are not proof).
- No secret values, tokens, credentials or full environment values in logs,
  reports, traces or diagnostics.
- Razorpay: production rejects all activation settings; checkout callback
  returns only `awaiting_capture`; only a signed captured-payment webhook
  grants entitlement.
- Never treat client-supplied assessment scores, subscription status, XP or
  progress as trusted.
- The historical unguarded `SessionLocal` incident stays UNCONFIRMED unless
  independent evidence proves otherwise; do not reconnect to investigate.

## Reporting

Classify every finding verified PASS / FAIL / BLOCKED / UNCONFIRMED with
severity, path, impact and remediation. Never claim a clean result beyond
the emitted markers. Hosted CI, the independent review and production
authorization are external gates that local PASS markers cannot substitute
for.
