# Smart Job Skill Gap Analyzer

Final-year career preparation platform that turns a resume and a **target job** (scraped company listing or pasted job description) into skill-gap analysis, a learning roadmap, XP progress, and Career GPS readiness insights.

## Highlights

- **Universal Target workflow** — scraped Greenhouse jobs or any custom company JD
- Resume parsing and technical skill extraction
- Job match percentage with matched / missing skills
- Company-aware learning roadmap (topics, projects, resources, milestones)
- Learning progress, XP, levels, badges, daily/weekly goals
- Career GPS readiness dashboard
- Analytics and application tracking
- JWT authentication and admin skill taxonomy review

## Technology stack

| Layer | Technologies |
| --- | --- |
| Frontend | React 19, TypeScript, Vite, Material UI |
| Backend | FastAPI, Python 3.12, SQLAlchemy |
| Database | PostgreSQL |
| Auth | JWT access + refresh tokens, bcrypt |
| Jobs | Greenhouse API sync (manual admin API) |

## Quick start (local)

### Verified disposable R7 environment (Windows CMD)

The repository includes a guarded launcher for the existing browser-test
environment:

```cmd
cd /d C:\Users\rsrag\PycharmProjects\smart-job-skill-gap-analyzer
start-dev.cmd
```

The launcher locates the repository virtual environment, verifies the exact
`sjsg-test-postgres` PostgreSQL 15.5 container and its loopback-only
`127.0.0.1:55432` mapping, checks the disposable database identity and all ten
already-applied migrations in a read-only transaction, then starts FastAPI on
`127.0.0.1:8000` and Vite on `127.0.0.1:5174`. It waits for both HTTP services
before opening the browser. It never creates or resets a database, runs a
migration, installs a dependency, or starts the code runner.

After loss of the former temporary keys, create the approved fresh isolated
environment once:

```cmd
setup-e2e-environment.cmd
```

Setup preserves `sjsg_test_db` and its historical MFA records. It creates only
`sjsg_e2e_r7_isolated` and `sjsg_pytest_r7_isolated`, applies the ten existing
migrations, creates supported synthetic identities, enrolls the isolated
administrator through the normal TOTP service and seeds deterministic fixtures.
Independent development-only keys and credentials are encrypted in
`%LOCALAPPDATA%\SmartJobSkillGapAnalyzer\dev-secrets\isolated-e2e.v1.json`
with Windows DPAPI CurrentUser and a current-user-only ACL. No value is printed
or written into the repository. Re-running setup never replaces established
keys or MFA material.

Subsequent `start-dev.cmd`, `test-e2e-smoke.cmd`, `test-e2e.cmd` and
`test-all.cmd` invocations restore only the configuration their child process
needs. The frontend starts with a clean process environment and receives only
its public `VITE_API_URL` from `frontend\.env`.

Stop only processes created by the launcher with:

```cmd
stop-dev.cmd
```

Versioned process-tree ownership metadata and UTF-8 logs are kept under
`%LOCALAPPDATA%\SmartJobSkillGapAnalyzer\dev-launcher-isolated-e2e`; PostgreSQL, accounts,
MFA factors, recovery history and synthetic data are left intact. A process
already using either application port is rejected unless its PID is recorded
with the same creation time and executable path as a launcher-owned process.
Virtual-environment launcher parents and their actual listening children are
tracked separately, so shutdown covers the launcher-owned tree without
adopting an unrelated listener after PID reuse. Repeated `start-dev.cmd` calls
reuse only a fully verified saved service; use `stop-dev.cmd` before a clean
restart.

To validate the complete Windows process-control path without touching Docker,
the database, ports 8000/5174 or application data, use:

```cmd
start-dev.cmd --validate
```

This starts temporary loopback Python and Vite mock services on ephemeral
ports, verifies parent/child listener ownership, stale-identity rejection,
UTF-8 output, shutdown and restart, then removes the temporary processes and
files. It is runtime validation, not merely a syntax check.

Do not put new security keys in repository `.env` files. The setup can import
an existing authorized local value for continuity, but all cross-session use
comes from the DPAPI vault. Plaintext `.cmd`, `.ps1`, `.env` or JSON secret
stores are not approved. The vault is bound to the current Windows account;
back up the original MFA keyring through an owner-approved secure channel
because DPAPI is not a substitute for a recovery escrow.

### Automated browser regression (Windows CMD)

The frontend E2E suite uses the installed Microsoft Edge or Google Chrome;
Playwright does not download or select a bundled browser. It runs one worker,
disables screenshots/video/traces, blocks non-loopback traffic, and uses a
redacting console reporter. The one-time setup stores the existing synthetic
credentials in the same DPAPI vault. They are restored only into the E2E
orchestrator, consumed by the Playwright worker, and removed from FastAPI,
Vite and browser-process environments.

```cmd
test-e2e-smoke.cmd
test-e2e.cmd
```

The smoke command runs real candidate/admin authentication, administrator MFA,
role denial, responsive navigation and keyboard assertions. The full command
also proves launcher-owned stop/restart safety and runs the complete R7 matrix.
It preserves accounts, MFA factors and historical records; the safe-rubric
test creates one legitimate synthetic assessment-history entry per full run.

`test-all.cmd` additionally runs typechecks, lint/build and pytest. It refuses
to reset the protected browser database and uses only the separately provisioned
`sjsg_pytest_r7_isolated` database from the DPAPI vault:

```cmd
test-all.cmd
```

Every command fails closed before destructive pytest setup unless the URL,
connected identity and database name agree. See
`docs\R7_BROWSER_AUTOMATION.md` for the coverage and human-only matrix.

### Prerequisites

- Python 3.12+
- Node.js 22.12+ (required by the browser-test tooling)
- PostgreSQL database

### Backend

```powershell
cd C:\Users\rsrag\PycharmProjects\smart-job-skill-gap-analyzer
copy .env.example .env
# Edit .env with DATABASE_URL, JWT_SECRET_KEY, FRONTEND_URL, BACKEND_URL, CORS_ORIGINS
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python create_tables.py
python -m app.db.migrations.runner upgrade
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

API docs: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)

### Frontend

```powershell
cd frontend
copy .env.example .env
# Set VITE_API_URL=http://127.0.0.1:8000
npm install
npm run dev -- --port 5174
```

App: [http://127.0.0.1:5174](http://127.0.0.1:5174)

## Default user workflow

1. Register / login  
2. Upload resume  
3. **Choose Target** — scraped company job **or** paste custom JD  
4. Review skill gap and roadmap  
5. Learn on the Learning Dashboard (XP, badges, goals)  
6. Track readiness on Career GPS  
7. Review Analytics and job applications  

## Documentation

| Document | Description |
| --- | --- |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | System architecture and folder structure |
| [docs/API.md](docs/API.md) | API reference summary |
| [docs/DATABASE.md](docs/DATABASE.md) | Database tables |
| [docs/USER_GUIDE.md](docs/USER_GUIDE.md) | End-user guide |
| [docs/ADMIN_GUIDE.md](docs/ADMIN_GUIDE.md) | Admin guide |
| [docs/RESUME_STORAGE_OPERATIONS.md](docs/RESUME_STORAGE_OPERATIONS.md) | Durable resume-storage configuration, migration and release gates |
| [docs/R7_BROWSER_AUTOMATION.md](docs/R7_BROWSER_AUTOMATION.md) | Guarded Playwright/axe commands, coverage and remaining human checks |
| [docs/PROJECT_REPORT.md](docs/PROJECT_REPORT.md) | College project report |
| [docs/DEMO_PREPARATION.md](docs/DEMO_PREPARATION.md) | 5/10-min demo scripts & faculty Q&A |
| [docs/VIVA_QA.md](docs/VIVA_QA.md) | 50 viva Q&A |
| [DEPLOYMENT.md](DEPLOYMENT.md) | Cloud deployment guide |

## Environment variables

See [`.env.example`](.env.example). Important keys:

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | PostgreSQL SQLAlchemy URL |
| `JWT_SECRET_KEY` | Signing secret (32+ chars in production) |
| `FRONTEND_URL` / `BACKEND_URL` | Public URLs |
| `CORS_ORIGINS` | Allowed frontend origins |
| `SMTP_*` | Password-reset email (Gmail App Password) |
| `VITE_API_URL` | Frontend API base URL |
| `CODE_EXECUTION_ENABLED` | Keep `false` outside an approved trusted local-development session |
| `RESUME_STORAGE_BACKEND` | `local` for development; production requires fully configured `s3` |
| `EXECUTION_SERVICE_URL` | Keep empty until the approved Phase 16 isolated execution service exists |
| `EXECUTION_SERVICE_TOKEN` | Keep empty while code execution is disabled |

## Project structure

```text
app/                 FastAPI application (API, services, models, roadmap engine)
frontend/            React + TypeScript UI
docs/                Architecture, guides, report, viva Q&A
tests/               Backend unit tests
create_tables.py     Bootstrap SQLAlchemy tables; explicit migrations run separately
runner/              Separate localhost coding runner service
render.yaml          Render Blueprint
DEPLOYMENT.md        Production deployment notes
```

## Code execution safety

Code execution is disabled by default. The repository's host-subprocess runner
does not provide security isolation and must never receive candidate or other
untrusted code, run in production, or be publicly exposed. Normal application
development and browser smoke testing require only FastAPI and the frontend;
do not start the runner.

Genuinely isolated execution is deferred to Phase 16. Until that phase passes
its security and release gates, keep `CODE_EXECUTION_ENABLED=false`,
`UNSAFE_LOCAL_EXECUTION_ACKNOWLEDGED=false`, and the execution service URL and
token empty.

## License / academic use

Built as a final-year academic project. Do not commit `.env`, database credentials, or SMTP secrets.
