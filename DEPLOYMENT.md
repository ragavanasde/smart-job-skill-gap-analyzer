# Production Deployment

This project deploys as two Render services:

- `smart-job-skill-gap-api`: FastAPI web service
- `smart-job-skill-gap-frontend`: React/Vite static site

The root `render.yaml` contains both service definitions.

## Backend environment variables

Configure these in the Render API service:

| Variable | Required value |
| --- | --- |
| `ENVIRONMENT` | `production` |
| `DATABASE_URL` | PostgreSQL SQLAlchemy URL, for example `postgresql+psycopg2://...?...` |
| `JWT_SECRET_KEY` | Random secret of at least 32 characters |
| `JWT_ACCESS_TOKEN_MINUTES` | `15` or another short lifetime |
| `JWT_REFRESH_TOKEN_DAYS` | `7` or the selected refresh lifetime |
| `FRONTEND_URL` | Public frontend URL |
| `BACKEND_URL` | Public API URL |
| `TRUSTED_PROXY_IPS` | Explicit provider proxy IP/CIDR allowlist; production rejects blank or `*` |
| `CORS_ORIGINS` | Comma-separated trusted frontend origins only |
| `MAX_RESUME_SIZE_BYTES` | `5242880` by default |
| `RESUME_STORAGE_BACKEND` | `s3`; production rejects local storage |
| `RESUME_S3_ENDPOINT_URL` | Approved credential-free HTTPS S3-compatible endpoint |
| `RESUME_S3_REGION` | Provider region identifier |
| `RESUME_S3_BUCKET` | Private bucket name |
| `RESUME_S3_PREFIX` | Fixed private prefix, normally `resumes` |
| `RESUME_S3_ADDRESSING_STYLE` | Approved `path` or `virtual` style |
| `RESUME_S3_ENCRYPTION` | `AES256` |
| `RESUME_S3_VERSIONING` | Explicit `enabled` or `disabled` matching bucket policy |
| `LOG_LEVEL` | `INFO` or `WARNING` |
| `SMTP_HOST` | SMTP provider host |
| `SMTP_PORT` | Usually `587` |
| `SMTP_USERNAME` | SMTP account |
| `SMTP_PASSWORD` | SMTP app password or provider secret |
| `SMTP_FROM_EMAIL` | Verified sender address |

S3 credentials come only from the boto3 runtime credential chain. Do not put
them in repository files, API requests or logs. Do not commit `.env` files,
database URLs, SMTP passwords, or JWT secrets.

The optional R14-B worker uses `R14_WORKER_OWNER` and an approved
`R14_WORKER_HANDLER_MODULE` registry. The repository-owned
`app.services.r14_task_handlers:HANDLER_REGISTRY` is an explicit, task-kind
bound allowlist with all side-effect adapters disabled by default. Keep the
Compose worker profile disabled until each adapter has passed its
handler-specific side-effect review.

## Frontend environment variables

Configure this at the frontend build service:

```text
VITE_API_URL=https://your-api.onrender.com
```

Vite injects this value during the production build. It must be the public HTTPS API URL and must not use Render's private hostname.

## Render configuration

Backend:

```text
Build: pip install --no-cache-dir -r requirements.txt
Pre-deploy: `python create_tables.py` (ledger-first, ordered and idempotent)
Start: `uvicorn app.main:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips $TRUSTED_PROXY_IPS`
Health: `/ready` (database and exact migration ledger)
```

Frontend:

```text
Root directory: frontend
Build: npm ci && npm run build
Publish directory: frontend/dist
SPA fallback: /* → /index.html
```

The pre-deploy command refuses a populated database without the migration
ledger, then applies the ordered migration runner transactionally and verifies
the exact current ledger. It never calls `Base.metadata.create_all` and never
silently adopts an untracked schema. Future destructive changes require a
separately approved migration design.

For local disposable staging, `docker-compose.r14.yml` supplies a minimal
PostgreSQL/API/frontend topology. Set all required variables in the invoking
environment; no repository credentials are provided. The API container is
read-only except for its tmpfs and fails readiness until an explicitly run
bootstrap has completed.

Backup verification is manifest-bound and database-independent through
`scripts/verify_backup_manifest.py`. `--require-encryption` accepts only an
external AES-256 attestation; the existing retained-fixture PowerShell
procedures remain the only approved restore path and never overwrite a backup.

## Production checklist

- Create or select a PostgreSQL database and use its SSL connection string.
- Set a unique production `JWT_SECRET_KEY`.
- Set `CORS_ORIGINS` to the exact frontend origin(s).
- Confirm `FRONTEND_URL` and `BACKEND_URL` use HTTPS.
- Deploy the API and confirm `/health` and `/docs` respond.
- Deploy the frontend with `VITE_API_URL` set before the build.
- Verify registration, login, refresh, logout, resume upload, job matching, roadmap, learning progress, XP, badges, Career GPS, analytics, and admin access.
- Keep production deployment blocked until the selected private S3-compatible
  provider passes the separately approved TLS, encryption, versioning,
  least-privilege, integrity and deletion compatibility checks.
- Approve and monitor a bounded resume reconciliation schedule before serving
  production uploads; the implementation never scans or deletes unknown keys.
- Use an external scheduler or worker for guaranteed job synchronization; free web services can sleep.
- Review SMTP delivery and password-reset behavior.
- Monitor logs and database connection health after the first deployment.

See `docs/RESUME_STORAGE_OPERATIONS.md`. Offline tests do not establish live
provider readiness, and no provider or account is selected by this repository.

## Durable worker operations (R14-B)

The durable queue remains PostgreSQL-backed; Redis, Celery and external
schedulers are not required. `python -m scripts.durable_worker` is an
operator-owned, bounded polling process. It refuses to start unless
`R14_WORKER_HANDLER_MODULE` names an audited module attribute containing the
handler registry. Claims are committed before handlers run, completions use a
fresh session, lease generations fence stale workers, and ambiguous handler or
completion failures move work to reconciliation rather than blindly retrying.
The process handles SIGTERM/SIGINT through a stop event and finishes the
current bounded cycle before exit.

The Compose worker is deliberately opt-in (`--profile worker`), uses the same
non-root/read-only hardening as the API and publishes no port. Supply only an
approved handler registry and the isolated database environment. A missing or
invalid registry is a safe startup failure; it must not be worked around by
granting broader permissions or embedding secrets. Operational events are
allowlisted JSON and exclude payloads, credentials, URLs, payment material and
tenant identifiers.

R14-B local contracts do not prove worker PostgreSQL runtime, provider-specific
vulnerability status, CI-host permissions, backup custody, proxy behavior or
staging recovery. Those remain owner/staging gates for R14-C.
