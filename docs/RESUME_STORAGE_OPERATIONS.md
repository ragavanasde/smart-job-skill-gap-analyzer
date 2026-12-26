# Resume Storage Operations

## Completion boundary

Phase 02 is complete only for offline implementation after its A7 quality
gates pass. Local storage and injected S3-client tests do not establish that a
specific provider, bucket policy, credential identity or production endpoint is
compatible. Live-provider readiness remains a separate blocked release gate.

Never use the main database, real resumes or live object storage for automated
tests or migration rehearsals.

## Storage configuration

Development may use `RESUME_STORAGE_BACKEND=local` with a private root outside
source control. Production rejects local storage and requires all of the
following:

- `RESUME_STORAGE_BACKEND=s3`.
- A credential-free HTTPS `RESUME_S3_ENDPOINT_URL` with normal certificate and
  hostname verification.
- Explicit region, bucket, fixed safe prefix, addressing style and versioning
  expectation.
- Provider-managed `AES256` encryption on every object.
- Runtime credentials supplied through the boto3 credential chain, never in
  repository configuration, API requests or logs.
- Bucket policy and application identity restricted to the configured
  bucket/prefix and only the object operations documented for the adapter.

Production startup fails closed when this configuration is absent or unsafe.
It never falls back to the local adapter.

## Database deployment

Back up PostgreSQL before schema work. Bootstrap missing tables, run the
versioned migration, then verify its ledger status:

```cmd
.venv\Scripts\python.exe create_tables.py
.venv\Scripts\python.exe -m app.db.migrations.runner check
.venv\Scripts\python.exe -m app.db.migrations.runner upgrade
.venv\Scripts\python.exe -m app.db.migrations.runner status
```

The migration preflight blocks duplicate user/content identities and duplicate
legacy paths. Repeated upgrade is idempotent. Downgrade is blocked after any
resume storage metadata is in use.

## Lifecycle and recovery

New uploads persist a database-known UUID key and `PENDING` state before object
I/O. Only verified SHA-256, byte size, encryption and version metadata can move
the row to `AVAILABLE`. Candidate workflows expose only `LEGACY` and
`AVAILABLE` rows.

Deletion records `DELETE_PENDING` before object I/O, uses the persisted exact
version where applicable, and removes metadata only after absence is confirmed.
Interrupted uploads and deletions remain database-known for bounded
reconciliation. Reconciliation never scans a bucket or deletes unknown keys.
No production reconciliation schedule is configured yet; approving and
monitoring that schedule is a mandatory live-readiness gate.

Administrative account deletion locks the account row and is blocked while any
resume history exists so a concurrent upload or database cascade cannot orphan
managed objects. Deactivate such an account and complete reviewed resume
retention/deletion handling before deleting it.

## Historical migration

Historical migration defaults to a read-only inventory and reports only record
IDs plus controlled reason codes. Apply requires the exact confirmation token,
retains the original PDF and `storage_path`, persists migration intent before
copying, and verifies SHA-256 and size before `AVAILABLE`. It never deletes
original files, prior versions or unknown objects.

Only the automated synthetic rehearsal is approved. A real inventory, live
provider rehearsal or historical-data apply requires separate owner approval,
a reviewed backup/rollback plan and confirmed privacy controls.

## Live-provider release gates

The following remain BLOCKED until separately authorized and evidenced:

- Provider selection, commercial/terms review and zero-cost suitability.
- Private bucket/prefix policy, public-access blocking, encryption and
  least-privilege credential verification.
- TLS, timeout, retry, checksum, versioning, retained-version and deletion
  behavior against the selected provider.
- Monitoring and a bounded reconciliation schedule.
- Backup/restore and incident-response rehearsal.
- Current dependency-vulnerability scan and the complete pre-commercial
  licensing/attribution audit.
