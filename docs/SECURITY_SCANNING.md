# E5 security-scanner gate

The repository's manifest inventory and offline npm audit are not a substitute
for vulnerability, license or secret scanning. The release gate uses free,
provider-neutral tools with isolated installation:

| Gate | Tool | Scope | Current status |
| --- | --- | --- | --- |
| Python vulnerabilities | `pip-audit` | pinned `requirements.txt`, PyPI/OSV advisories | **PASS** (2026-12-26; previously 51 advisories / 6 packages, remediated) |
| Python licenses | `pip-licenses` | installed application dependency environment | owner environment required |
| Repository secrets | `gitleaks` (MIT) | repository files and history as approved by the owner | **PASS: v8.30.1 binary scan** |
| Frontend vulnerabilities | `npm audit --offline` | `frontend/package-lock.json` production dependencies | owner-confirmed PASS |

`pip-audit` is an advisory scanner, not a proof that native libraries are safe;
`pip-licenses` inventories declared package metadata and still requires review
of license obligations; `gitleaks` findings require triage rather than blanket
allowlisting. An unavailable advisory database, unavailable binary or scanner
failure is reported as `DEFERRED`/`FAIL` and keeps E5 blocked. It is never
converted to PASS.

## Isolated installation contract

`scripts/security_scanner_gate.ps1` never installs into `.venv`, changes
`requirements.txt`, changes `package-lock.json`, or contacts a provider. The
reviewed scanner-only manifest is
`scripts/security_scanner_requirements.txt`; every line is an exact version
with an artifact SHA-256. `scripts/prepare_security_scanners.ps1` downloads
only those hashed wheels from the official PyPI index into a cache keyed by the
manifest hash. The gate verifies the manifest's own SHA-256, creates a
temporary venv, uses `pip install --no-index --require-hashes --find-links`,
prepends only that venv to the child process, and deletes it in `finally`.

`pip-licenses` runs from the isolated scanner venv with `--python` pointing at
the repository `.venv`, so the output inventories application packages without
installing scanners into the application environment. `pip-audit` audits the
exact pinned requirements with dependency resolution disabled. If its advisory
transport cannot reach PyPI/OSV, the gate emits
`pip_audit=DEFERRED advisory-service-unavailable` and remains BLOCKED; this is
not a clean vulnerability result. A scanner finding or internal execution
error remains FAIL. `scripts/prepare_gitleaks.ps1` pins the official GitHub
v8.30.1 Windows x64 release, verifies the published checksum manifest and
archive SHA-256 (`d29144deff3a68aa93ced33dddf84b7fdc26070add4aa0f4513094c8332afc4e`)
before extraction, then verifies executable startup and the extracted binary
hash. No binary is accepted by filename alone.

Scanner output is reduced to sanitized status markers. It does not print
advisory bodies, environment values, credentials or secret findings. Findings
are a release blocker until reviewed; no automatic upgrades are performed.

The approved free sources are the official PyPI/GitHub releases for
`pip-audit`, `pip-licenses` and Gitleaks. The owner must record the exact
version, artifact hash and provenance before supplying a wheelhouse or binary.
Hosted CI should run the same isolated gate with least-privilege read-only
permissions; hosted execution is not claimed by local validation.

The official OSV endpoint can be selected process-locally with
`SJSG_PIP_AUDIT_OSV_URL=https://api.osv.dev/v1/query`; the wrapper validates
this HTTPS value and restores the caller environment. The completed OSV run
returned 51 known advisories across six pinned packages: anyio, certifi,
filelock, setuptools, soupsieve and urllib3. The advisory payload supplied no
fix-version list, so no dependency was changed speculatively; this remains an
E5 release blocker pending owner/security triage.

The copy-safe owner entrypoint is `scripts/e5_scanner_acceptance.ps1`. It
derives the manifest hash, reuses or fills the matching wheelhouse cache, then
propagates the scanner gate's exact exit code. It accepts optional
`-GitleaksPath` and `-GitleaksSha256` only after the owner has verified the
official release checksum.

## Current evidence and blockers

The 2026-12-25 OSV run recorded `pip_audit=FAIL findings=51` across anyio,
certifi, filelock, setuptools, soupsieve and urllib3 (50 unique advisories;
PYSEC-2026-4320 duplicated in the report rows). The full report was
regenerated on 2026-12-26 in a disposable temp venv outside the repository
using the existing cached hash-pinned wheelhouse; every advisory carried an
OSV-verified fix version and no advisory was suppressed.

Owner-approved Option A remediation bumped exactly six pins in
`requirements.txt`: `anyio 4.14.1 -> 4.14.2`, `certifi 2026.6.17 ->
2026.10.19`, `filelock 3.29.7 -> 4.3.0`, `setuptools 83.0.0 -> 84.1.0`,
`soupsieve 2.8.4 -> 4.0.0`, `urllib3 2.7.0 -> 2.8.0`. A dry-run resolver
report diff confirmed no other package added, removed or changed. After
installing into the project `.venv`, `pip check` reported no broken
requirements, Python compilation passed, the 74-test database-free
adapter/webhook/performance/release-contract subset passed with only the
known Starlette/HTTPX deprecation warnings, a soupsieve 4.x selector smoke
check passed through beautifulsoup4, and collection remained 970 tests.

The completed isolated gate run then records `dependency_manifest=PASS`,
`npm_audit=PASS`, `pip_licenses=PASS`, `gitleaks=PASS`, `pip_audit=PASS`
and `e5_scanner_gate=PASS` with exit code 0. No advisory was ignored or
converted to PASS. Hosted CI, the independent Antigravity review and any
production authorization remain external E5/E7 gates. No repository-secret-
clean claim is made beyond the redacted Gitleaks PASS marker. The historical
unguarded `SessionLocal` incident remains UNCONFIRMED for database identity
and mutation absence.
