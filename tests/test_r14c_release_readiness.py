from __future__ import annotations

from pathlib import Path

import pytest

from scripts.r14c_release_gate import audit


ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.r14c_contract


def test_release_gate_validates_ledger_first_deployment_and_hardened_compose():
    checks = audit(ROOT)
    assert "release_gate_files=PASS" in checks
    assert "release_gate_compose_hardening=PASS" in checks
    assert "release_gate_ci_permissions=PASS" in checks
    assert "release_gate_ledger_first_bootstrap=PASS" in checks
    assert "release_gate_secret_boundary=PASS" in checks
    assert "release_gate_provider_activation=BLOCKED" in checks


def test_release_gate_requires_its_complete_file_set(tmp_path):
    (tmp_path / "scripts").mkdir()
    with pytest.raises(RuntimeError, match="release_gate_missing_file"):
        audit(tmp_path)


def test_release_gate_rejects_insecure_compose_without_touching_runtime(tmp_path):
    for relative in (
        "Dockerfile", "docker-compose.r14.yml", "render.yaml",
        "scripts/deploy_bootstrap.py", "scripts/verify_migration_hashes.py",
        "scripts/r14a_project_recovery.ps1", "scripts/backup-retained-e2e.ps1",
        "scripts/restore-retained-e2e-r10.ps1", ".github/workflows/r14-ci.yml",
        "scripts/r14c_staging_acceptance.ps1", "docs/R14_C_RELEASE_RUNBOOK.md",
    ):
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("safe", encoding="utf-8")
    (tmp_path / "docker-compose.r14.yml").write_text("ports: ['0.0.0.0:80:80']", encoding="utf-8")
    with pytest.raises(RuntimeError, match="release_gate_compose_hardening=FAIL"):
        audit(tmp_path)


def test_release_gate_never_reports_live_provider_activation():
    assert "release_gate_provider_activation=BLOCKED" in audit(ROOT)
