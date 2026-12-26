"""Database-independent R14-C staging/release gate.

This gate verifies that the release package is internally consistent.  It does
not connect to PostgreSQL, start containers, call providers, or mutate a
retained fixture.  Staging execution remains an explicit owner operation.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys


REQUIRED_FILES = (
    "Dockerfile",
    "docker-compose.r14.yml",
    "render.yaml",
    "scripts/deploy_bootstrap.py",
    "scripts/verify_migration_hashes.py",
    "scripts/r14a_project_recovery.ps1",
    "scripts/backup-retained-e2e.ps1",
    "scripts/restore-retained-e2e-r10.ps1",
    "scripts/r14c_staging_acceptance.ps1",
    "docs/R14_C_RELEASE_RUNBOOK.md",
    ".github/workflows/r14-ci.yml",
)


def _read(root: Path, relative: str) -> str:
    path = root / relative
    if not path.is_file():
        raise RuntimeError(f"release_gate_missing_file={relative}")
    return path.read_text(encoding="utf-8", errors="strict")


def audit(root: Path) -> list[str]:
    for relative in REQUIRED_FILES:
        _read(root, relative)
    compose = _read(root, "docker-compose.r14.yml")
    workflow = _read(root, ".github/workflows/r14-ci.yml")
    render = _read(root, "render.yaml")
    bootstrap = _read(root, "scripts/deploy_bootstrap.py")
    checks: list[str] = []
    required_compose = (
        "read_only: true",
        "cap_drop:",
        "no-new-privileges:true",
        "stop_grace_period:",
        'profiles: ["worker"]',
    )
    if not all(value in compose for value in required_compose):
        raise RuntimeError("release_gate_compose_hardening=FAIL")
    if "permissions:\n  contents: read" not in workflow:
        raise RuntimeError("release_gate_ci_permissions=FAIL")
    if "persist-credentials: false" not in workflow:
        raise RuntimeError("release_gate_ci_checkout=FAIL")
    if "preDeployCommand: python create_tables.py" not in render:
        raise RuntimeError("release_gate_render_bootstrap=FAIL")
    if "upgrade_all" not in bootstrap or "schema_migrations" not in bootstrap:
        raise RuntimeError("release_gate_ledger_first_bootstrap=FAIL")
    for line in compose.splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        if re.search(r"(?i)(password|secret|token)", key) and value.strip() and not value.strip().startswith("${"):
            raise RuntimeError("release_gate_repository_secret=FAIL")
    checks.extend(
        (
            "release_gate_files=PASS",
            "release_gate_compose_hardening=PASS",
            "release_gate_ci_permissions=PASS",
            "release_gate_ledger_first_bootstrap=PASS",
            "release_gate_secret_boundary=PASS",
            "release_gate_staging_runtime=OWNER_REQUIRED",
            "release_gate_security_review=OWNER_REQUIRED",
            "release_gate_provider_activation=BLOCKED",
        )
    )
    return checks


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--owner-approved", action="store_true", help="document that runtime is separately approved")
    args = parser.parse_args(argv)
    try:
        for line in audit(args.root):
            print(line)
        if args.owner_approved:
            print("release_gate_owner_approval=DECLARED; runtime still requires staging execution")
        return 0
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
