"""Guarded migration-17-to-18 and deterministic R12 browser-fixture checks.

R12 reuses the R11 identities, MFA material, resume storage, catalog and
credential evidence.  The R12 provisioning action is intentionally
read-only: migration 18 already seeds the server-owned free/premium catalog,
and creating payment evidence would make browser setup non-repeatable and
would imply a payment that never occurred.  The action therefore verifies the
complete prerequisite set and emits a safe fixture marker only.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import sys
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.models.credential import CandidateCredential
from app.models.subscription import SubscriptionPlan
from scripts.provision_isolated_e2e import (
    R12_CURRENT_MIGRATIONS,
    E2E_DATABASE,
    ProvisioningError,
    _assert_url,
    _required,
    _sha256_file,
    apply_migrations,
    verify as verify_legacy_fixture,
    verify_ledger,
)
from scripts.provision_retained_e2e_r11 import (
    R11_CURRENT_MIGRATIONS,
    _synthetic_catalog_is_recommendable,
    _assert_safe_process as _assert_isolated_process,
    _target_matches_current_contract,
)

APPROVAL_TOKEN = "UPGRADE-sjsg_e2e_r7_isolated-17-to-18"
PROVISION_APPROVAL_TOKEN = "PROVISION-sjsg_e2e_r7_isolated-r12-offline-subscription"
R12_PROFILE = "R12"


def _database_url() -> str:
    return _assert_url(_required("SJSG_E2E_DATABASE_URL"), E2E_DATABASE)


def _assert_safe_process() -> None:
    # Reuse the R11 exact launcher/container contract: stopped writers,
    # postgres:15.5-alpine, loopback 55432 and no pytest reset authority.
    _assert_isolated_process()
    if os.environ.get("ENVIRONMENT", "development").strip().casefold() == "production":
        raise ProvisioningError("R12 retained fixture operations are disabled in production")
    if os.environ.get("PAYMENT_WEBHOOK_OFFLINE_ENABLED") == "1":
        raw_key = os.environ.get("PAYMENT_WEBHOOK_SIGNING_KEY", "")
        try:
            decoded = base64.b64decode(raw_key, validate=True)
        except Exception as exc:  # pragma: no cover - sanitized guard
            raise ProvisioningError("Offline webhook key is invalid") from exc
        if len(decoded) != 32 or not re.fullmatch(r"r12-offline-v[0-9]+", os.environ.get("PAYMENT_WEBHOOK_SIGNING_KEY_ID", "")):
            raise ProvisioningError("Offline webhook configuration is invalid")


def _manifest_path() -> Path:
    path = Path(_required("SJSG_E2E_BACKUP_MANIFEST")).resolve()
    if not path.is_file() or path.is_relative_to(REPO_ROOT.resolve()):
        raise ProvisioningError("R12 backup manifest is unavailable or inside the repository")
    return path


def _verify_manifest(*, require_independent_verification: bool) -> Path:
    path = _manifest_path()
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ProvisioningError("R12 backup manifest is invalid") from exc
    if (
        manifest.get("profile") != R12_PROFILE
        or manifest.get("database") != E2E_DATABASE
        or tuple(manifest.get("source_ledger", ())) != R11_CURRENT_MIGRATIONS
    ):
        raise ProvisioningError("R12 backup manifest identity or migration-17 ledger is invalid")
    repo_root = REPO_ROOT.resolve()
    for artifact_key, digest_key in (("database_dump", "database_sha256"), ("resume_archive", "resume_sha256")):
        artifact = Path(str(manifest.get(artifact_key, ""))).resolve()
        expected = str(manifest.get(digest_key, ""))
        if artifact.is_relative_to(repo_root) or not artifact.is_file() or not re.fullmatch(r"[0-9a-f]{64}", expected):
            raise ProvisioningError("R12 backup artifact is unavailable or malformed")
        if _sha256_file(artifact) != expected:
            raise ProvisioningError("R12 backup artifact hash mismatch")
    if require_independent_verification:
        verification = path.with_name("verification.json")
        try:
            record = json.loads(verification.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ProvisioningError("Independent R12 backup verification is missing") from exc
        if (
            record.get("profile") != R12_PROFILE
            or record.get("database") != E2E_DATABASE
            or record.get("manifest_sha256") != _sha256_file(path)
        ):
            raise ProvisioningError("Independent R12 backup verification does not match the manifest")
    return path


def preupgrade() -> None:
    _assert_safe_process()
    verify_ledger(_database_url(), R11_CURRENT_MIGRATIONS)
    print("isolated_e2e_preupgrade-r12=PASS")


def upgrade_retained() -> None:
    _assert_safe_process()
    if os.environ.get("SJSG_E2E_RETAINED_UPGRADE_APPROVAL") != APPROVAL_TOKEN:
        raise ProvisioningError("Exact R12 migration-17-to-18 approval token is missing")
    _verify_manifest(require_independent_verification=True)
    raw_url = _database_url()
    verify_ledger(raw_url, R11_CURRENT_MIGRATIONS)
    apply_migrations(raw_url, E2E_DATABASE)
    verify_ledger(raw_url, R12_CURRENT_MIGRATIONS)
    print("isolated_e2e_upgrade-retained-r12=PASS")


def postupgrade() -> None:
    _assert_safe_process()
    verify_ledger(_database_url(), R12_CURRENT_MIGRATIONS)
    print("isolated_e2e_postupgrade-r12=PASS")


def verify_fixture() -> None:
    _assert_safe_process()
    verify_legacy_fixture(expected_migrations=R12_CURRENT_MIGRATIONS)
    raw_url = _database_url()
    verify_ledger(raw_url, R12_CURRENT_MIGRATIONS)
    candidate_id = int(_required("SJSG_E2E_CANDIDATE_ID"))
    engine = create_engine(raw_url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            connection.exec_driver_sql("SET TRANSACTION READ ONLY")
            identity = tuple(connection.execute(text("SELECT current_database(), current_user, current_setting('transaction_read_only')")).one())
            plan_count = connection.execute(text("SELECT count(*) FROM subscription_plans WHERE active IS TRUE AND currency = 'INR'")).scalar_one()
            credential_count = connection.execute(
                text("SELECT count(*) FROM candidate_credentials WHERE user_id = :user_id AND status = 'SELF_REPORTED'"),
                {"user_id": candidate_id},
            ).scalar_one()
            with Session(bind=connection) as db:
                target_ready = _target_matches_current_contract(db, candidate_id)
                catalog_ready = _synthetic_catalog_is_recommendable(db)
                source_count = db.query(SubscriptionPlan).filter(SubscriptionPlan.active.is_(True)).count()
            transaction.rollback()
        failures = []
        if identity != (E2E_DATABASE, "sjsg_test", "on"):
            failures.append("identity")
        if plan_count != 4 or source_count != 4:
            failures.append("subscription_catalog")
        if credential_count < 1:
            failures.append("self_reported_credential")
        if not target_ready:
            failures.append("target_skill_state")
        if not catalog_ready:
            failures.append("approved_learning_catalog")
        if failures:
            raise ProvisioningError("R12 fixture verification failed: " + ",".join(failures))
    finally:
        engine.dispose()
    print("isolated_e2e_r12_fixture_verify=PASS")


def provision_fixture() -> None:
    _assert_safe_process()
    if os.environ.get("SJSG_E2E_R12_PROVISION_APPROVAL") != PROVISION_APPROVAL_TOKEN:
        raise ProvisioningError("Exact R12 offline fixture provisioning approval token is missing")
    # Server-owned plans and R11 identities are the fixture.  Deliberately do
    # not create a subscription/payment row: no payment was confirmed and a
    # repeatable browser prerequisite must not grant premium access.
    verify_fixture()
    print("isolated_e2e_r12_offline_fixture_provision=PASS (read-only)")


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("preupgrade", "upgrade", "postupgrade", "provision", "verify"))
    args = parser.parse_args()
    try:
        {"preupgrade": preupgrade, "upgrade": upgrade_retained, "postupgrade": postupgrade,
         "provision": provision_fixture, "verify": verify_fixture}[args.action]()
        return 0
    except ProvisioningError as exc:
        print(f"[sjsg-r12-retained] BLOCKED: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
