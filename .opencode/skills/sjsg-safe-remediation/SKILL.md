---
name: SJSG Safe Remediation
description: Use when remediating confirmed security findings (for example pip-audit advisories) in the Smart Job Skill Gap Analyzer with owner-approved, minimal, evidence-backed dependency or source changes.
---

# SJSG Safe Remediation

Follow the verified Option A workflow (2026-12-26 E5 remediation). Never
deviate without explicit owner approval.

## Workflow

1. **Inspect first (read-only).** Read the top of `docs/SESSION_HANDOFF.md`
   and `docs/SECURITY_SCANNING.md`. Check `git status` and preserve all
   pre-existing uncommitted changes.
2. **Obtain full evidence.** If the report was sanitized, regenerate it in a
   disposable temp venv outside the repository using the cached hash-pinned
   wheelhouse in `%LOCALAPPDATA%\SmartJobSkillGapAnalyzer\security-scanners\<manifest-sha256>`
   (see the `sjsg-dependency-management` skill). Never fabricate advisory
   details.
3. **Triage every finding.** For each advisory extract: advisory ID, package,
   installed version, OSV-verified fix version, direct vs transitive reachability,
   and actual exposure in `app/` (grep for real imports and runtime chains).
   Distinguish unique advisories from duplicate report rows.
4. **Present options to the owner.** Offer minimal-fix vs latest-version vs
   partial-with-risk-acceptance. Wait for an explicit pin-by-pin approval.
5. **Dry-run resolution before any edit.** Copy `requirements.txt` to a temp
   file, apply the approved pins, and run:
   `pip install --dry-run --ignore-installed --report <report.json> -r <proposed.txt>`.
   Programmatically diff the report against the baseline report: added,
   removed and changed packages must be exactly the approved set. If anything
   else changes or resolution fails, STOP and report.
6. **Edit only the approved pins** in `requirements.txt` with targeted edits.
   Never regenerate, re-sort or reformat the manifest.
7. **Install and verify:**
   - `pip install -r requirements.txt`
   - `pip check`
   - `python -m compileall -q app scripts`
   - Runtime smoke checks for major-version bumps (e.g. soupsieve selector
     smoke through beautifulsoup4, filelock acquire/release, certifi bundle
     load).
   - The relevant database-free contract subset with `pytest --noconftest -q`.
   - pytest collection count must remain unchanged (currently 970).
8. **Rerun the existing gate unchanged:**
   `scripts\e5_scanner_acceptance.ps1 -PrepareGitleaks -PipAuditOsvUrl https://api.osv.dev/v1/query`.
   A PASS must come from zero findings, never from suppression.
9. **Review the final git diff.** Only the approved pins plus documented
   evidence may appear. No source, migration, scanner or acceptance-criteria
   changes.
10. **Update documentation with verified results only:**
    `docs/SECURITY_SCANNING.md`, `docs/PROJECT_STATE.md`,
    `docs/SESSION_HANDOFF.md`. Preserve prior checkpoints as history.

## Never

- Suppress, ignore or allowlist advisories to force a PASS.
- Change scanner behavior or acceptance criteria.
- Upgrade dependencies beyond the approved set.
- Commit raw vulnerability reports or secrets.
- Claim a gate PASS without the actual emitted markers and exit code.
