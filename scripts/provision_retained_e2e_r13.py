"""Guarded migration-18-to-21 and read-only R13 browser-fixture checks.

R13 reuses the verified R12 identities, resume storage, learning catalog,
credentials, recruitment evidence and subscription catalog.  Provisioning is
deliberately read-only: it verifies the R13 schema and those prerequisites but
never fabricates a deletion, closure or payment event that could make a shared
retained fixture unsafe or non-repeatable.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from sqlalchemy import create_engine, inspect, text

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.provision_isolated_e2e import (  # noqa: E402
    E2E_DATABASE,
    R12_CURRENT_MIGRATIONS,
    R13_CURRENT_MIGRATIONS,
    ProvisioningError,
    _assert_url,
    _required,
    _sha256_file,
    apply_migrations,
    assert_launcher_stopped,
    verify,
    verify_ledger,
)

R13_PROFILE = "R13"
APPROVAL_TOKEN = "UPGRADE-sjsg_e2e_r7_isolated-18-to-21"
PROVISION_APPROVAL_TOKEN = "PROVISION-sjsg_e2e_r7_isolated-r13-privacy-reconciliation"


def _database_url() -> str:
    return _assert_url(_required("SJSG_E2E_DATABASE_URL"), E2E_DATABASE)


def _assert_safe_process() -> None:
    assert_launcher_stopped()
    if os.environ.get("TEST_DATABASE_URL") or os.environ.get("ALLOW_DISPOSABLE_DATABASE_RESET"):
        raise ProvisioningError("Reset authority and TEST_DATABASE_URL must remain unset during R13 provisioning")
    if os.environ.get("ENVIRONMENT", "development").strip().casefold() == "production":
        raise ProvisioningError("R13 retained fixture operations are disabled in production")


def _manifest_path() -> Path:
    path = Path(_required("SJSG_E2E_BACKUP_MANIFEST")).resolve()
    if not path.is_file() or path.is_relative_to(REPO_ROOT.resolve()):
        raise ProvisioningError("R13 backup manifest is unavailable or inside the repository")
    return path


def _verify_manifest(*, require_independent_verification: bool) -> Path:
    path = _manifest_path()
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ProvisioningError("R13 backup manifest is invalid") from exc
    if (
        manifest.get("profile") != R13_PROFILE
        or manifest.get("database") != E2E_DATABASE
        or tuple(manifest.get("source_ledger", ())) != R12_CURRENT_MIGRATIONS
    ):
        raise ProvisioningError("R13 backup manifest identity or migration-18 ledger is invalid")
    repo_root = REPO_ROOT.resolve()
    for artifact_key, digest_key in (("database_dump", "database_sha256"), ("resume_archive", "resume_sha256")):
        artifact = Path(str(manifest.get(artifact_key, ""))).resolve()
        expected = str(manifest.get(digest_key, ""))
        if artifact.is_relative_to(repo_root) or not artifact.is_file() or len(expected) != 64:
            raise ProvisioningError("R13 backup artifact is unavailable or malformed")
        if _sha256_file(artifact) != expected:
            raise ProvisioningError("R13 backup artifact hash mismatch")
    if require_independent_verification:
        verification = path.with_name("verification.json")
        try:
            record = json.loads(verification.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ProvisioningError("Independent R13 backup verification is missing") from exc
        if (
            record.get("profile") != R13_PROFILE
            or record.get("database") != E2E_DATABASE
            or record.get("manifest_sha256") != _sha256_file(path)
        ):
            raise ProvisioningError("Independent R13 backup verification does not match the manifest")
    return path


def preupgrade() -> None:
    _assert_safe_process()
    verify_ledger(_database_url(), R12_CURRENT_MIGRATIONS)
    print("isolated_e2e_preupgrade-r13=PASS")


def upgrade_retained() -> None:
    _assert_safe_process()
    if os.environ.get("SJSG_E2E_RETAINED_UPGRADE_APPROVAL") != APPROVAL_TOKEN:
        raise ProvisioningError("Exact R13 migration-18-to-21 approval token is missing")
    _verify_manifest(require_independent_verification=True)
    raw_url = _database_url()
    verify_ledger(raw_url, R12_CURRENT_MIGRATIONS)
    apply_migrations(raw_url, E2E_DATABASE)
    verify_ledger(raw_url, R13_CURRENT_MIGRATIONS)
    print("isolated_e2e_upgrade-retained-r13=PASS")


def postupgrade() -> None:
    _assert_safe_process()
    verify_ledger(_database_url(), R13_CURRENT_MIGRATIONS)
    print("isolated_e2e_postupgrade-r13=PASS")


def verify_fixture() -> None:
    _assert_safe_process()
    # ``verify`` defaults to the current (migration-22) schema.  The retained
    # R13 browser database is intentionally frozen at migration 21, so bind
    # this read-only verification to the immutable R13 boundary explicitly.
    # Without this argument a completed E1 catalog invocation leaks the latest
    # ledger expectation into the retained-fixture transition and reports a
    # false ``migration_ledger`` failure before the R13-specific checks run.
    verify(expected_migrations=R13_CURRENT_MIGRATIONS)
    raw_url = _database_url()
    verify_ledger(raw_url, R13_CURRENT_MIGRATIONS)
    engine = create_engine(raw_url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            connection.exec_driver_sql("SET TRANSACTION READ ONLY")
            identity = tuple(connection.execute(text("SELECT current_database(), current_user, current_setting('transaction_read_only')")).one())
            tables = set(inspect(connection).get_table_names())
            required = {
                "r13_task_intents", "r13_notifications", "r13_privacy_requests",
                "r13_privacy_subject_states", "r13_privacy_artifacts",
                "r13_privacy_disposition_events", "r13_reconciliation_commands",
                "r13_reconciliation_events",
            }
            transaction.rollback()
        missing = sorted(required - tables)
        if identity != (E2E_DATABASE, "sjsg_test", "on"):
            raise ProvisioningError("R13 fixture identity is invalid")
        if missing:
            raise ProvisioningError("R13 fixture schema prerequisites are missing")
    finally:
        engine.dispose()
    print("isolated_e2e_r13_fixture_verify=PASS")


def provision_fixture() -> None:
    _assert_safe_process()
    if os.environ.get("SJSG_E2E_R13_PROVISION_APPROVAL") != PROVISION_APPROVAL_TOKEN:
        raise ProvisioningError("Exact R13 synthetic provisioning approval token is missing")
    verify_fixture()
    print("isolated_e2e_r13_synthetic_fixture_provision=PASS (read-only)")


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("preupgrade", "upgrade", "postupgrade", "provision", "verify"))
    action = parser.parse_args().action
    try:
        {"preupgrade": preupgrade, "upgrade": upgrade_retained, "postupgrade": postupgrade,
         "provision": provision_fixture, "verify": verify_fixture}[action]()
        return 0
    except ProvisioningError as exc:
        print(f"[sjsg-r13-retained] BLOCKED: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
