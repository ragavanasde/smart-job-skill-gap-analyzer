# Production Readiness

## Runtime checks

- Backend health: `GET /health`
- OpenAPI documentation: `/docs` and `/redoc`
- Frontend build: `npm ci && npm run build`
- Backend compile: `python -m compileall -q app`
- Backend tests: `python -m pytest -q`
- Frontend quality: `npm run lint`

## Security checklist

- Use a unique `JWT_SECRET_KEY` with at least 32 characters.
- Keep access tokens short-lived and validate refresh-token digest, expiry, type, and revocation.
- Set `CORS_ORIGINS` to explicit HTTPS frontend origins; wildcards are rejected by configuration validation.
- Keep `ENVIRONMENT=production` and never commit `.env` files or uploaded resumes.
- Confirm `/admin/*` returns 403 for authenticated non-admin users.
- Confirm resume uploads are restricted to bounded PDF content and stored in the configured private S3-compatible backend. Production rejects local storage.
- Keep `CODE_EXECUTION_ENABLED=false` and
  `UNSAFE_LOCAL_EXECUTION_ACKNOWLEDGED=false` in production. The included local
  runner uses host subprocesses, is not a security sandbox, and must never
  receive candidate or other untrusted code.

## Operational checklist

- Run `python create_tables.py`, then `python -m app.db.migrations.runner check`, `upgrade`, and `status` as documented in `RESUME_STORAGE_OPERATIONS.md`.
- Use PostgreSQL with SSL and monitor connection health.
- Configure the approved private HTTPS S3-compatible endpoint, AES256 encryption, explicit versioning policy and least-privilege runtime credentials. Do not place credentials in environment examples or logs.
- Run job synchronization through an external scheduler or a worker when the web service can sleep.
- Monitor structured application, authentication, synchronization, and admin audit logs.
- Back up PostgreSQL before schema changes. Additive bootstrap remains for legacy tables, while Phase 02 resume metadata uses the explicit `schema_migrations` ledger and idempotent runner.

## Request flows

Authentication is JWT access-token based with refresh-token rotation. Protected FastAPI dependencies enforce authenticated user or admin roles. React restores the session, retries one expired access token through refresh, and clears the session when refresh fails. Resume processing validates the upload before parsing, persists ATS and skill-gap results, and feeds dashboard, roadmap, learning, and analytics services.

## Phase 01-D password recovery boundary

- Public recovery responses are generic. Account lookup, eligibility checks,
  token issuance and bounded-timeout SMTP delivery run only after response
  transmission, using a fresh database session. SMTP failures roll back token
  issuance.
- Administrative recovery is limited to active non-privileged accounts and
  records metadata-only audit events. Verification state now exists, but B2
  deliberately does not enforce it for recovery; rollout enforcement is a B4
  decision and existing authentication behavior remains unchanged.
- Reset redemption is row-locked, single-use and atomic with password update
  and refresh-session revocation. Refresh rotation locks the same user row so
  concurrent rotation cannot escape revocation.
- Existing access JWTs are stateless and cannot be immediately revoked without
  a future approved schema/design change. Their residual lifetime is capped at
  15 minutes; immediate invalidation remains a mandatory Phase 02/03 dependency.
- FastAPI background delivery is in-process and best-effort: a process crash or
  restart after the `202` response can interrupt or lose pending delivery. Slow
  SMTP also consumes bounded thread-pool and database capacity. Full rate
  limiting and durable queued delivery remain mandatory pre-release work; this
  batch intentionally adds no worker or infrastructure.
- Automated tests mock SMTP. Successful live email delivery requires separate
  owner-controlled provider verification and is not established by the test
  suite.

## Phase 03-B2 email-verification boundary

- Verification tokens contain 256 bits of randomness and only SHA-256 digests
  are stored. Redemption is purpose-, user- and exact-email-identity-bound,
  row-locked, expiring, single-use and transactionally audited without secrets.
- Issuance is capped at five challenges per identity per rolling hour and each
  replacement invalidates the prior active challenge under the user lock.
- There is no public issuance/resend path and no SMTP delivery in B2. Production
  verification cannot be enabled until B3 durable delivery, B4 rollout gates,
  disposable runtime evidence and separate live-provider approval are complete.

## Phase 01-F resume deletion boundary

- Resume deletion resolves only the authenticated user's persisted storage
  path and requires it to be a direct, non-symlink child of the upload root.
- Files are renamed to an unguessable quarantine name before the database
  delete commits. Database failure restores the original file; a rare
  post-commit unlink failure leaves only the quarantined file for reviewed
  cleanup and is logged without resume content or filenames.
- Missing files are handled safely. Historical uploads are not automatically
  scanned or deleted. Phase 02 adds durable managed storage while preserving
  this separate legacy deletion path.

## Phase 02 durable resume storage boundary

- Uploads persist `PENDING` intent before storage I/O and become `AVAILABLE`
  only after SHA-256 and size verification. Ownership and lifecycle filtering
  apply to every candidate-facing metadata read.
- Deletion persists `DELETE_PENDING`, uses exact version metadata when
  configured, confirms absence, and never scans or purges unknown objects.
  Administrative account deletion is blocked while resume history exists so
  database cascade cannot orphan objects.
- Historical migration is dry-run by default, retains original PDFs and
  `storage_path`, and is approved only for synthetic rehearsal. Real historical
  migration requires separate authorization.
- Local and injected-client S3 tests establish offline implementation only.
  Provider selection, live compatibility, bucket policy, credentials,
  monitoring and reconciliation scheduling remain blocked production gates.

## Phase 01-G assessment integrity boundary

- Assessment start persists the exact assigned question IDs and a private
  scoring-rubric snapshot in the attempt's existing JSON record. Submission
  accepts exactly that complete assignment and never accepts a client score.
- Submission locks the authenticated user's attempt. An identical completed
  submission is idempotent; changed replays conflict, and concurrent changed
  submissions cannot overwrite the first completion.
- Pre-existing in-progress attempts without a persisted assignment fail closed
  and must be restarted. A normalized assignment/version schema with database
  constraints remains migration-dependent hardening.

## Phase 01-H learning-progress integrity boundary

- Roadmap identity and membership are generated from the authenticated user's
  persisted target. Client-supplied company, skills, progress membership and XP
  are not authoritative.
- Progress, goal counters, XP, badges and achievements use a consistent
  user-to-target-to-item lock order and commit in one transaction. Completed
  items are terminal, identical replay is idempotent, and existing uniqueness
  constraints protect reward records.
- Historical noncanonical progress rows are preserved but excluded from XP,
  progress, analytics and Career GPS calculations. Learning completion and its
  rewards are self-reported evidence, never verified technical skill evidence.
- Roadmap definitions remain derived rather than stored in a normalized,
  versioned roadmap schema. Library changes require roadmap regeneration;
  normalized durable roadmap versions remain migration-dependent hardening.

## Phase 01-I AI inference boundary

- Local language and embedding model inference is disabled. Runtime code does
  not import model frameworks, initialize models or download model weights.
- External AI calls are also disabled until a provider, privacy review,
  explicit user-data controls, bounded timeouts and operational approval are
  separately approved. Configuration rejects attempts to enable either path.
- Skill matching uses the canonical taxonomy and approved aliases. Interview
  answers use the deterministic heuristic scorer, so core behavior remains
  available without AI.

## Phase 01-J additional security boundary

- Candidate-facing company payloads use an explicit field allowlist and never
  expose ingestion tokens or internal synchronization metadata.
- Readiness-card share tokens use cryptographic randomness, expire after 15
  minutes, and are replaced per user under a process lock. They remain
  authenticated, single-process and best effort; restart invalidation and
  multi-process sharing are accepted limitations until a durable design is
  separately approved.
- Export report types are allowlisted before use in response filenames.
  Persisted resume display filenames reject paths, control characters and
  excessive length.
- Career-goal and assessment payloads reject extra fields and excessive values.
  The public root no longer reports the runtime environment.

Code execution is an optional development-only capability. It is disabled by
default, fails closed when any required setting is missing or invalid, permits
only a literal loopback runner URL, and is prohibited in production. Coding
questions, recommendations, and owned history remain available while execution
is unavailable. The local runner is for trusted developer-written code only;
genuine isolation remains deferred to Phase 16.
