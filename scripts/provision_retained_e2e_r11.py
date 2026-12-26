"""Guarded migration-16-to-17 and synthetic R11 credential fixture operations.

This module is deliberately separate from the R10 provisioning helper.  It
reuses the approved migration runner and isolated identity checks, but refuses
the migration-12 boundary and never creates or replaces MFA material.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.models.credential import CandidateCredential, CandidateCredentialIdempotency
from app.models.content import LearningResource
from app.models.user_target import UserTarget
from app.models.user import Role, User
from app.schemas.credential import CredentialCreate
from app.services.credential_service import CredentialService
from app.services.learning_recommendation_service import rank_learning_resources
from app.services.learning_resource_policy import canonical_learning_url
from app.services.skill_gap_service import skill_gap_service
from scripts.provision_isolated_e2e import (
    E2E_DATABASE,
    EXPECTED_MIGRATIONS,
    ProvisioningError,
    _assert_url,
    _required,
    _sha256_file,
    apply_migrations,
    assert_launcher_stopped,
    SYNTHETIC_TARGET_DESCRIPTION,
    SYNTHETIC_TARGET_MATCHED_SKILLS,
    SYNTHETIC_TARGET_MISSING_SKILLS,
    SYNTHETIC_TARGET_MATCH_PERCENTAGE,
    SYNTHETIC_TARGET_ROLE,
    verify as verify_legacy_fixture,
    verify_ledger,
)

SOURCE_MIGRATIONS = EXPECTED_MIGRATIONS
R11_CURRENT_MIGRATIONS = EXPECTED_MIGRATIONS + (
    "20261219_01_learning_catalog_credentials",
)
APPROVAL_TOKEN = "UPGRADE-sjsg_e2e_r7_isolated-16-to-17"
PROVISION_APPROVAL_TOKEN = "PROVISION-sjsg_e2e_r7_isolated-r11-credential"
IDEMPOTENCY_KEY = "e2e-r11-credential-v1"
SYNTHETIC_CATALOG_SOURCE = "R11 synthetic retained fixture"
SYNTHETIC_CATALOG_REVIEWED_AT = datetime(2026, 12, 19, tzinfo=UTC)
SYNTHETIC_LEARNING_RESOURCES = (
    {
        "title": "R11 Synthetic Docker Learning",
        "description": "Reviewed Docker documentation for the retained R11 browser fixture.",
        "category": "Tools",
        "topic": "Docker",
        "skill": "Docker",
        "url": "https://docs.docker.com/get-started/",
    },
    {
        "title": "R11 Synthetic REST API Learning",
        "description": "Reviewed REST API documentation for the retained R11 browser fixture.",
        "category": "Backend",
        "topic": "REST API",
        "skill": "REST API",
        "url": "https://developer.mozilla.org/en-US/docs/Glossary/REST",
    },
)


def _target_matches_current_contract(db: Session, candidate_id: int) -> bool:
    target = (
        db.query(UserTarget)
        .filter(UserTarget.user_id == candidate_id, UserTarget.is_active.is_(True))
        .one_or_none()
    )
    if target is None:
        return False
    return (
        target.role_title == SYNTHETIC_TARGET_ROLE
        and target.job_description == SYNTHETIC_TARGET_DESCRIPTION
        and target.match_percentage == SYNTHETIC_TARGET_MATCH_PERCENTAGE
        and list(target.matched_skills or []) == SYNTHETIC_TARGET_MATCHED_SKILLS
        and list(target.missing_skills or []) == SYNTHETIC_TARGET_MISSING_SKILLS
    )


def _repair_synthetic_target(db: Session, candidate_id: int) -> None:
    target = (
        db.query(UserTarget)
        .filter(UserTarget.user_id == candidate_id, UserTarget.is_active.is_(True))
        .one_or_none()
    )
    if target is None:
        raise ProvisioningError("R11 synthetic candidate target is missing")
    # This is a deterministic fixture repair, not a production target rewrite.
    # Preserve target identity, roadmap_id and all progress/evidence rows.
    target.role_title = SYNTHETIC_TARGET_ROLE
    target.job_description = SYNTHETIC_TARGET_DESCRIPTION
    target.match_percentage = SYNTHETIC_TARGET_MATCH_PERCENTAGE
    target.matched_skills = list(SYNTHETIC_TARGET_MATCHED_SKILLS)
    target.missing_skills = list(SYNTHETIC_TARGET_MISSING_SKILLS)


def _curate_synthetic_learning_resources(db: Session) -> None:
    """Create the explicit R11 catalog review evidence needed by the fixture.

    Migration 17 deliberately leaves legacy links unreviewed.  These two
    synthetic rows are therefore provisioned as an explicit, deterministic
    curation action rather than inferred from legacy URLs or hostnames.
    """

    for definition in SYNTHETIC_LEARNING_RESOURCES:
        safe_url = canonical_learning_url(definition["url"])
        if safe_url != definition["url"]:
            raise ProvisioningError("R11 synthetic learning destination is not policy-approved")
        row = (
            db.query(LearningResource)
            .filter(LearningResource.title == definition["title"])
            .one_or_none()
        )
        if row is not None and row.source != SYNTHETIC_CATALOG_SOURCE:
            raise ProvisioningError("R11 synthetic learning identity conflicts with retained catalog data")
        if row is None:
            row = LearningResource(
                title=definition["title"],
                created_at=SYNTHETIC_CATALOG_REVIEWED_AT,
            )
            db.add(row)
        row.description = definition["description"]
        row.category = definition["category"]
        row.topic = definition["topic"]
        row.skill = definition["skill"]
        row.resource_type = "Documentation"
        row.url = definition["url"]
        row.source = SYNTHETIC_CATALOG_SOURCE
        row.verified = True
        row.active = True
        row.resource_kind = "DOCUMENTATION"
        row.difficulty = "UNKNOWN"
        row.learning_cost = "FREE"
        row.certificate_cost = "UNKNOWN"
        row.provider_key = None
        row.provider_external_key = None
        row.canonical_url = safe_url
        row.estimated_hours = None
        row.credential_outcome = None
        row.review_status = "APPROVED"
        row.last_reviewed_at = SYNTHETIC_CATALOG_REVIEWED_AT


def _synthetic_catalog_is_recommendable(db: Session) -> bool:
    rows = (
        db.query(LearningResource)
        .filter(
            LearningResource.title.in_(
                [definition["title"] for definition in SYNTHETIC_LEARNING_RESOURCES]
            )
        )
        .all()
    )
    if len(rows) != len(SYNTHETIC_LEARNING_RESOURCES):
        return False
    by_title = {row.title: row for row in rows}
    for definition in SYNTHETIC_LEARNING_RESOURCES:
        row = by_title.get(definition["title"])
        if row is None or row.source != SYNTHETIC_CATALOG_SOURCE:
            return False
        ranked = rank_learning_resources(
            [row],
            skill_key=skill_gap_service._key(definition["skill"]),
            target_text=(SYNTHETIC_TARGET_ROLE + " " + SYNTHETIC_TARGET_DESCRIPTION).casefold(),
        )
        if len(ranked) != 1 or ranked[0]["learning_cost"] != "FREE":
            return False
    return True


def _manifest_path() -> Path:
    path = Path(_required("SJSG_E2E_BACKUP_MANIFEST")).resolve()
    repo_root = str(REPO_ROOT.resolve()).casefold()
    if str(path).casefold() == repo_root or str(path).casefold().startswith(repo_root + os.sep):
        raise ProvisioningError("R11 backup manifest must remain outside the repository")
    if not path.is_file():
        raise ProvisioningError("R11 backup manifest is unavailable")
    return path


def _verify_manifest(*, require_independent_verification: bool) -> Path:
    path = _manifest_path()
    repo_root = str(REPO_ROOT.resolve()).casefold()
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ProvisioningError("R11 backup manifest is invalid") from exc
    if (
        manifest.get("profile") != "R11"
        or manifest.get("database") != E2E_DATABASE
        or tuple(manifest.get("source_ledger", ())) != SOURCE_MIGRATIONS
    ):
        raise ProvisioningError("R11 backup manifest identity or migration-16 ledger is invalid")
    for artifact_key, digest_key in (("database_dump", "database_sha256"), ("resume_archive", "resume_sha256")):
        artifact = Path(str(manifest.get(artifact_key, ""))).resolve()
        expected = str(manifest.get(digest_key, ""))
        artifact_path = str(artifact).casefold()
        if artifact_path == repo_root or artifact_path.startswith(repo_root + os.sep):
            raise ProvisioningError("R11 backup artifact must remain outside the repository")
        if not artifact.is_file() or not re.fullmatch(r"[0-9a-f]{64}", expected):
            raise ProvisioningError("R11 backup artifact is unavailable or malformed")
        if _sha256_file(artifact) != expected:
            raise ProvisioningError("R11 backup artifact hash mismatch")
    resume_root = Path(str(manifest.get("resume_root", ""))).resolve()
    resume_path = str(resume_root).casefold()
    if resume_path == repo_root or resume_path.startswith(repo_root + os.sep):
        raise ProvisioningError("R11 resume storage must remain outside the repository")
    if require_independent_verification:
        verification = path.with_name("verification.json")
        try:
            record = json.loads(verification.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ProvisioningError("Independent R11 backup verification is missing") from exc
        if (
            record.get("profile") != "R11"
            or record.get("database") != E2E_DATABASE
            or record.get("manifest_sha256") != _sha256_file(path)
        ):
            raise ProvisioningError("Independent R11 backup verification does not match the manifest")
    return path


def _database_url() -> str:
    return _assert_url(_required("SJSG_E2E_DATABASE_URL"), E2E_DATABASE)


def _assert_safe_process() -> None:
    assert_launcher_stopped()
    if os.name == "nt":
        result = subprocess.run(
            ["docker.exe", "inspect", "--type", "container", "sjsg-test-postgres"],
            capture_output=True, text=True, check=False,
        )
        if result.returncode:
            raise ProvisioningError("Exact disposable PostgreSQL container is unavailable")
        try:
            container = json.loads(result.stdout)[0]
            bindings = container["HostConfig"]["PortBindings"]["5432/tcp"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ProvisioningError("Disposable PostgreSQL container metadata is invalid") from exc
        if (
            container.get("Name") != "/sjsg-test-postgres"
            or container.get("Config", {}).get("Image") != "postgres:15.5-alpine"
            or not container.get("State", {}).get("Running")
            or len(bindings) != 1
            or bindings[0].get("HostIp") != "127.0.0.1"
            or bindings[0].get("HostPort") != "55432"
        ):
            raise ProvisioningError("Disposable PostgreSQL container identity or binding is invalid")
    if os.environ.get("TEST_DATABASE_URL") or os.environ.get("ALLOW_DISPOSABLE_DATABASE_RESET"):
        raise ProvisioningError("Reset authority and TEST_DATABASE_URL must remain unset")


def upgrade_retained() -> None:
    _assert_safe_process()
    if os.environ.get("SJSG_E2E_RETAINED_UPGRADE_APPROVAL") != APPROVAL_TOKEN:
        raise ProvisioningError("Exact R11 retained-fixture upgrade approval token is missing")
    _verify_manifest(require_independent_verification=True)
    raw_url = _database_url()
    verify_ledger(raw_url, SOURCE_MIGRATIONS)
    apply_migrations(raw_url, E2E_DATABASE)
    verify_ledger(raw_url, R11_CURRENT_MIGRATIONS)
    print("isolated_e2e_upgrade-retained-r11=PASS")


def preupgrade() -> None:
    _assert_safe_process()
    verify_ledger(_database_url(), SOURCE_MIGRATIONS)
    print("isolated_e2e_preupgrade-r11=PASS")


def postupgrade() -> None:
    _assert_safe_process()
    verify_ledger(_database_url(), R11_CURRENT_MIGRATIONS)
    print("isolated_e2e_postupgrade-r11=PASS")


def provision_credential() -> None:
    _assert_safe_process()
    if os.environ.get("SJSG_E2E_R11_PROVISION_APPROVAL") != PROVISION_APPROVAL_TOKEN:
        raise ProvisioningError("Exact R11 credential provisioning approval token is missing")
    verify_ledger(_database_url(), R11_CURRENT_MIGRATIONS)
    candidate_id = int(_required("SJSG_E2E_CANDIDATE_ID"))
    engine = create_engine(_database_url(), pool_pre_ping=True)
    try:
        with Session(engine) as db:
            candidate = db.get(User, candidate_id)
            if candidate is None or candidate.role != Role.USER:
                raise ProvisioningError("R11 synthetic candidate identity is invalid")
            _repair_synthetic_target(db, candidate_id)
            _curate_synthetic_learning_resources(db)
            payload = CredentialCreate(
                credential_kind="COURSE_CERTIFICATE",
                title="R11 Synthetic Python Credential",
                issuer="Python Software Foundation",
                skill_keys=["Python"],
                evidence_url="https://docs.python.org/3/tutorial/",
                idempotency_key=IDEMPOTENCY_KEY,
            )
            existing = (
                db.query(CandidateCredential)
                .filter(
                    CandidateCredential.user_id == candidate_id,
                    CandidateCredential.title_normalized == "r11 synthetic python credential",
                    CandidateCredential.issuer_normalized == "python software foundation",
                    CandidateCredential.credential_kind == "COURSE_CERTIFICATE",
                )
                .one_or_none()
            )
            if existing is not None and not db.query(CandidateCredentialIdempotency).filter_by(
                user_id=candidate_id, actor_user_id=candidate_id,
                operation="CREATE", idempotency_key=IDEMPOTENCY_KEY,
            ).one_or_none():
                raise ProvisioningError("Existing R11 credential lacks its idempotency evidence; refusing duplicate recovery")
            CredentialService(db).create(candidate_id, payload)
            db.commit()
            count = db.query(CandidateCredential).filter_by(user_id=candidate_id).count()
            if count < 1:
                raise ProvisioningError("R11 credential fixture was not persisted")
    finally:
        engine.dispose()
    print("isolated_e2e_r11_credential_provision=PASS")


def verify_fixture() -> None:
    _assert_safe_process()
    # Retain the established R10 fixture invariants (accounts, resume,
    # target/application, organization and publications) while adding the
    # migration-17 credential evidence check below.  The imported verifier is
    # read-only and compares its ledger to the explicit R11 current boundary.
    verify_legacy_fixture(expected_migrations=R11_CURRENT_MIGRATIONS)
    verify_ledger(_database_url(), R11_CURRENT_MIGRATIONS)
    candidate_id = int(_required("SJSG_E2E_CANDIDATE_ID"))
    engine = create_engine(_database_url(), pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            connection.exec_driver_sql("SET TRANSACTION READ ONLY")
            identity = tuple(connection.execute(text("SELECT current_database(), current_user, current_setting('transaction_read_only')")).one())
            count = connection.execute(
                text("SELECT count(*) FROM candidate_credentials WHERE user_id = :user_id AND status = 'SELF_REPORTED'"),
                {"user_id": candidate_id},
            ).scalar_one()
            with Session(bind=connection) as db:
                target_matches = _target_matches_current_contract(db, candidate_id)
                catalog_ready = _synthetic_catalog_is_recommendable(db)
            transaction.rollback()
        failures = []
        if identity != (E2E_DATABASE, "sjsg_test", "on"):
            failures.append("identity")
        if count < 1:
            failures.append("self_reported_credential")
        if not target_matches:
            failures.append("target_skill_state")
        if not catalog_ready:
            failures.append("approved_learning_catalog")
        if failures:
            raise ProvisioningError(
                "R11 credential fixture verification failed: " + ",".join(failures)
            )
    finally:
        engine.dispose()
    print("isolated_e2e_r11_fixture_verify=PASS")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("preupgrade", "upgrade", "postupgrade", "provision", "verify"))
    args = parser.parse_args()
    try:
        {
            "preupgrade": preupgrade,
            "upgrade": upgrade_retained,
            "postupgrade": postupgrade,
            "provision": provision_credential,
            "verify": verify_fixture,
        }[args.action]()
        return 0
    except ProvisioningError as exc:
        print(f"[sjsg-r11-retained] BLOCKED: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
