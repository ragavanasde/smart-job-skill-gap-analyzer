# Admin Guide

Admin accounts use `role = admin`. After login, admins land on **/admin**.

## Capabilities

### Dashboard stats

View high-level counts (users, resumes, jobs, pending skills).

### Users

List users and deactivate accounts when needed.

Administrative password recovery sends a 15-minute, single-use link to an
active non-administrator account's stored primary email. It never changes the
password immediately or returns a temporary password or reset link. Existing
refresh sessions are revoked when recovery is successfully initiated. Because
the current user schema has no email-verification state, this stored primary
email is an explicitly documented interim recovery channel; privileged-account
recovery remains unavailable until verified recovery addresses and MFA are
implemented.

### Resumes & jobs

Inspect uploaded resume history and scraped job inventory.

User deletion is blocked while any resume history exists. Deactivate the
account and complete the approved resume retention/deletion process first; this
prevents database cascade from orphaning private managed objects.

### Skill taxonomy queue

Unknown skills discovered during extraction appear under pending skills:

1. Review the skill name and frequency.
2. **Approve** — adds to the approved technical skills engine for future matching.
3. **Reject** — dismisses the pending entry.

### Job synchronization

Trigger Greenhouse sync via `POST /jobs/sync` (admin). The response distinguishes
created, updated, unchanged, removed, stale and failed work. Incomplete,
malformed and failed provider runs preserve existing listings.

Greenhouse is the only registered adapter and remains approved only for the
current offline/test scope. Production scheduling or activation requires a
separate documented legal/terms and attribution review, security review,
credential approval, provider rate-limit/retry policy, live-provider sandbox
verification and release approval. Never add or enable a source solely by
inserting a `job_sources` row.

## Creating an admin

Admins are typically promoted in the database (`users.role = 'admin'`) or seeded during setup. Regular registration creates `user` role accounts.

## Offline administrator MFA bootstrap

R5.4e bootstrap is an emergency enrollment handover, not an administrative
login or account-recovery override. It may be operated only by an explicitly
authorized security operator from a controlled offline maintenance host, using
a least-privilege database identity and a private interactive terminal. It is
default-off, rejected in production configuration, and must not be activated on
an application server or exposed as a service.

The operator must independently verify the target account owner, then use the
numeric user ID and exact normalized email when prompted. Issuance and
replacement also require `--confirm-private-handover`. The supported commands
are:

```cmd
.venv\Scripts\python.exe -m app.scripts.admin_mfa_bootstrap issue --user-id 123 --confirm-private-handover
.venv\Scripts\python.exe -m app.scripts.admin_mfa_bootstrap revoke --user-id 123
.venv\Scripts\python.exe -m app.scripts.admin_mfa_bootstrap replace --user-id 123 --confirm-private-handover
```

Never supply a bootstrap credential in an argument or environment variable.
Never pipe or redirect CLI output, and never copy the credential into logs,
shell history, email, chat, tickets, screenshots, shared clipboard automation or
persistent files. The credential is shown once after commit and must be handed
directly to the verified owner through the approved private channel. Record only
the operation/row ID, account, time and recipient acknowledgement in the custody
record; do not record the raw value or digest.

If display or delivery is interrupted, treat the credential as compromised or
lost and use explicit revoke/replace; do not attempt to recover plaintext. It
expires after ten minutes, is single-use and grants only initial TOTP enrollment.
The owner must complete enrollment and then perform a fresh password-plus-TOTP
login. Any historical confirmed factor permanently prohibits bootstrap; those
accounts use the audited owner recovery flow and fail closed if recovery proofs
are unavailable. Clock anomalies, stale security versions and uncertain
operator/host custody require stopping and incident review, not timestamp or
database-constraint workarounds. Production CLI activation requires separate
authorization, custody rehearsal and operational approval.

## Security checklist

- Use a strong `JWT_SECRET_KEY` (32+ characters in production).  
- Restrict `CORS_ORIGINS` to the real frontend origin.  
- Never commit `.env` secrets.  
- Keep SMTP credentials as App Passwords, not account passwords.  
- Rotate refresh tokens on logout.
- Keep access tokens at 15 minutes or less; password recovery cannot invalidate
  an already-issued access JWT immediately with the current schema.

## Operational notes

- Local `uploads/` storage is development-only and ephemeral. Production fails
  closed unless an approved private S3-compatible backend is fully configured.
- Schema bootstrap uses SQLAlchemy `create_all` / lightweight legacy checks;
  Phase 02 resume metadata additionally requires the explicit versioned
  migration runner. Destructive schema work still requires a separately
  approved migration design.
