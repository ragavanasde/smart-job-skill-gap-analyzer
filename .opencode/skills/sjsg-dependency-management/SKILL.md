---
name: SJSG Dependency Management
description: Use when changing, auditing, inventorying or regenerating evidence for Python or npm dependencies in the Smart Job Skill Gap Analyzer - pinning rules, hash-pinned scanner wheelhouse, pip-audit/OSV evidence capture, and license inventory.
---

# SJSG Dependency Management

## Manifests and pinning

- `requirements.txt`: every entry is an exact `name==version` pin enforced by
  `scripts\dependency_audit.py` (unpinned entries fail the audit).
- `frontend/package-lock.json`: audited offline (`npm audit --offline`);
  never regenerate casually.
- `scripts\security_scanner_requirements.txt`: scanner-only manifest; every
  line carries `--hash=sha256:...`. Changing it changes the wheelhouse cache
  key — do not edit without owner approval.
- Never install, upgrade, downgrade or remove a dependency without explicit
  owner approval naming exact versions.

## Isolated scanner environment

- Wheelhouse cache:
  `%LOCALAPPDATA%\SmartJobSkillGapAnalyzer\security-scanners\<sha256-of-manifest>`.
  The directory name is the SHA-256 of `scripts\security_scanner_requirements.txt`;
  `scripts\prepare_security_scanners.ps1` fills it from official PyPI wheels
  only.
- `scripts\prepare_gitleaks.ps1` pins the official GitHub release and verifies
  the published checksum manifest and archive hash before extraction.

## Regenerating full pip-audit evidence (outside the repository)

The gate prints only sanitized markers and deletes its temp venv, so full
advisory evidence must be captured separately when triage needs detail:

1. Create a disposable venv under
   `%LOCALAPPDATA%\Temp\opencode\sjsg-e5-evidence\`.
2. Install the scanner manifest into it:
   `pip install --no-index --require-hashes --find-links <wheelhouse> -r scripts\security_scanner_requirements.txt`.
3. Run the identical gate arguments with an output file:
   `<venv>\Scripts\python.exe -m pip_audit -r requirements.txt --format json --no-deps --disable-pip --osv-url https://api.osv.dev/v1/query --output <report.json>`.
4. Preserve the report outside the repository. Never commit raw vulnerability
   reports.
5. Enrich triage with read-only OSV API queries
   (`https://api.osv.dev/v1/vulns/<id>`) for summaries, CVSS and ranges;
   verify fix versions exist on PyPI (`pip index versions <pkg>`) before
   proposing upgrades. Do not invent fix versions.

## Inventory and licenses

- `scripts\dependency_audit.py` (no scanners): validates pinning and lock
  format; reports Python pin count and npm resolved entries.
- `pip-licenses` runs from the isolated scanner venv with `--python`
  pointing at the repository `.venv`, so the inventory covers application
  packages without installing scanners into it.
- Flag GPL/AGPL/SSPL/custom/unknown licenses for explicit owner review;
  never add a dependency without checking license compatibility.
