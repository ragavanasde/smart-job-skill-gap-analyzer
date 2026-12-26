"""Provision only the named isolated R7 E2E and pytest databases.

This helper is intentionally unusable with the preserved ``sjsg_test_db``.
It emits no credentials; enrollment material is written to a caller-selected
private handoff file for immediate DPAPI import.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import re
import subprocess
import struct
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import Session


E2E_DATABASE = os.environ.get("SJSG_E2E_DATABASE_NAME", "sjsg_e2e_r7_isolated").strip()
PYTEST_DATABASE = "sjsg_pytest_r7_isolated"
EXPECTED_MIGRATIONS = (
    "20261128_01_active_schema_baseline",
    "20261129_01_resume_storage_metadata",
    "20261130_01_identity_foundation",
    "20261201_01_verification_delivery_fencing",
    "20261201_02_authentication_session_security",
    "20261203_01_mfa_foundation",
    "20261203_02_mfa_privileged_recovery",
    "20261204_01_ownership_integrity",
    "20261205_01_application_target_role_integrity",
    "20261211_01_catalog_lifecycle_evidence_integrity",
    "20261213_01_job_source_provenance",
    "20261214_01_employer_organization_foundation",
    "20261217_01_employer_job_drafts",
    "20261217_02_employer_job_publication_lifecycle",
    "20261217_03_employer_candidate_submissions",
    "20261218_01_employer_recruitment_workspace",
)
R12_CURRENT_MIGRATIONS = EXPECTED_MIGRATIONS + (
    "20261219_01_learning_catalog_credentials",
    "20261220_01_subscription_payment_foundation",
)
R13_1_CURRENT_MIGRATIONS = R12_CURRENT_MIGRATIONS + (
    "20261221_01_r13_durable_tasks_notifications",
)
R13_2_CURRENT_MIGRATIONS = R13_1_CURRENT_MIGRATIONS + (
    "20261222_01_r13_privacy_export_deletion",
)
R13_CURRENT_MIGRATIONS = R13_2_CURRENT_MIGRATIONS + (
    "20261224_01_r13_reconciliation",
)
R14_CURRENT_MIGRATIONS = R13_CURRENT_MIGRATIONS + (
    "20261225_01_role_skill_catalog",
)
CURRENT_MIGRATIONS = R14_CURRENT_MIGRATIONS
PRE_R10_MIGRATIONS = EXPECTED_MIGRATIONS[:12]

SYNTHETIC_TARGET_ROLE = "Backend Engineer"
SYNTHETIC_TARGET_DESCRIPTION = "Python FastAPI PostgreSQL Docker REST API security testing"
SYNTHETIC_TARGET_MATCHED_SKILLS = ["FastAPI", "PostgreSQL", "Python"]
SYNTHETIC_TARGET_MISSING_SKILLS = ["Docker", "REST API"]
SYNTHETIC_TARGET_MATCH_PERCENTAGE = 60


class ProvisioningError(RuntimeError):
    pass


def assert_launcher_stopped() -> None:
    """Reuse the Windows launcher ownership/listener guard before writes."""
    if os.name != "nt":
        return
    launcher = REPO_ROOT / "scripts" / "dev-launcher.ps1"
    result = subprocess.run(
        ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive",
         "-ExecutionPolicy", "Bypass", "-File", str(launcher), "-Action", "AssertStopped"],
        capture_output=True, text=True, check=False,
    )
    if result.returncode:
        raise ProvisioningError("stopped-writer precondition failed")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_upgrade_backup_manifest() -> Path:
    manifest_path = Path(_required("SJSG_E2E_BACKUP_MANIFEST")).resolve()
    if not manifest_path.is_file():
        raise ProvisioningError("Retained fixture backup manifest is unavailable")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ProvisioningError("Retained fixture backup manifest is invalid") from exc
    if manifest.get("database") != E2E_DATABASE or manifest.get("source_ledger") != list(PRE_R10_MIGRATIONS):
        raise ProvisioningError("Backup manifest does not describe the approved migration-12 fixture")
    for path_key, hash_key in (("database_dump", "database_sha256"), ("resume_archive", "resume_sha256")):
        artifact = Path(str(manifest.get(path_key, ""))).resolve()
        expected = str(manifest.get(hash_key, ""))
        if not artifact.is_file() or not re.fullmatch(r"[0-9a-f]{64}", expected) or _sha256_file(artifact) != expected:
            raise ProvisioningError("Retained fixture backup integrity verification failed")
    return manifest_path


def verify_ledger(raw_url: str, expected: tuple[str, ...]) -> None:
    engine = create_engine(_assert_url(raw_url, E2E_DATABASE), pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            connection.exec_driver_sql("SET TRANSACTION READ ONLY")
            identity = tuple(connection.execute(text("SELECT current_database(), current_user, current_setting('transaction_read_only')")).one())
            ledger = tuple(connection.execute(text("SELECT version FROM schema_migrations ORDER BY version")).scalars())
            transaction.rollback()
        if identity != (E2E_DATABASE, "sjsg_test", "on") or ledger != expected:
            raise ProvisioningError("Retained fixture identity or migration ledger mismatch")
    finally:
        engine.dispose()


def upgrade_retained_fixture(raw_url: str) -> None:
    if os.environ.get("SJSG_E2E_RETAINED_UPGRADE_APPROVAL") != "UPGRADE-sjsg_e2e_r7_isolated-12-to-16":
        raise ProvisioningError("Exact retained-fixture upgrade approval token is missing")
    verify_ledger(raw_url, PRE_R10_MIGRATIONS)
    verify_upgrade_backup_manifest()
    apply_migrations(raw_url, E2E_DATABASE)
    verify_ledger(raw_url, EXPECTED_MIGRATIONS)


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise ProvisioningError(f"Required isolated setting {name} is missing")
    return value


def _assert_url(raw: str, database: str) -> str:
    url = make_url(raw)
    if (
        url.drivername,
        url.username,
        url.password,
        url.host,
        url.port,
        url.database,
        bool(url.query),
    ) != ("postgresql+psycopg2", "sjsg_test", None, "127.0.0.1", 55432, database, False):
        raise ProvisioningError("Database URL is outside the isolated loopback contract")
    if database == "sjsg_test_db" or not re.fullmatch(r"sjsg_(?:e2e|pytest)_[a-z0-9_]+", database):
        raise ProvisioningError("Database name is not an approved isolated name")
    return raw


def _maintenance_engine():
    return create_engine(
        URL.create(
            "postgresql+psycopg2",
            username="sjsg_test",
            host="127.0.0.1",
            port=55432,
            database="postgres",
        ),
        isolation_level="AUTOCOMMIT",
        pool_pre_ping=True,
    )


def _verify_maintenance(connection) -> None:
    identity = tuple(
        connection.execute(
            text("SELECT current_database(), current_user, inet_server_port(), version()")
        ).one()
    )
    if identity[:3] != ("postgres", "sjsg_test", 5432) or not str(identity[3]).startswith("PostgreSQL 15."):
        raise ProvisioningError("Maintenance connection identity is not the approved disposable PostgreSQL instance")


def create_databases() -> None:
    engine = _maintenance_engine()
    try:
        for database in (E2E_DATABASE, PYTEST_DATABASE):
            with engine.connect() as connection:
                _verify_maintenance(connection)
                exists = connection.execute(
                    text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": database}
                ).scalar_one_or_none()
                if exists is None:
                    # Identifier is selected from constants, never user input.
                    connection.exec_driver_sql(f'CREATE DATABASE "{database}" OWNER sjsg_test')
    finally:
        engine.dispose()


def apply_migrations(raw_url: str, database: str) -> None:
    from app.db.migrations.runner import MIGRATIONS, upgrade_all

    engine = create_engine(_assert_url(raw_url, database), pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            connection.exec_driver_sql("SET TRANSACTION READ ONLY")
            identity = tuple(
                connection.execute(
                    text("SELECT current_database(), current_user, inet_server_port(), current_setting('transaction_read_only')")
                ).one()
            )
            tables = set(inspect(connection).get_table_names())
            if identity != (database, "sjsg_test", 5432, "on"):
                raise ProvisioningError("New disposable database identity verification failed")
            if tables and "schema_migrations" not in tables:
                raise ProvisioningError("Refusing to migrate a nonempty unmanaged database")
            transaction.rollback()
        if tuple(migration.VERSION for migration in MIGRATIONS) != CURRENT_MIGRATIONS:
                raise ProvisioningError("Immutable migration manifest differs from the approved current schema")
        upgrade_all(engine)
        with engine.connect() as connection:
            transaction = connection.begin()
            connection.exec_driver_sql("SET TRANSACTION READ ONLY")
            applied = tuple(connection.execute(text("SELECT version FROM schema_migrations ORDER BY version")).scalars())
            identity = tuple(connection.execute(text("SELECT current_database(), current_user, current_setting('transaction_read_only')")).one())
            transaction.rollback()
        if applied != CURRENT_MIGRATIONS or identity != (database, "sjsg_test", "on"):
            raise ProvisioningError("Post-migration identity or ledger verification failed")
    finally:
        engine.dispose()


def _totp(secret: str, instant: int | None = None) -> str:
    key = base64.b32decode(secret, casefold=False)
    counter = int((instant or int(time.time())) // 30)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 15
    code = (struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF) % 1_000_000
    return f"{code:06d}"


def _write_private_handoff(path: Path, values: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise ProvisioningError("Private enrollment handoff already exists")
    path.write_text(json.dumps(values, separators=(",", ":")), encoding="utf-8")


def _write_mfa_checkpoint(handoff: Path, values: dict[str, object]) -> Path:
    checkpoint = handoff.with_suffix(".mfa.json")
    # Catalog browser fixtures use a unique disposable database and are never
    # resumed. Keep their newly generated factor material only in the private
    # handoff consumed by the current process; do not leave a retry checkpoint
    # in TEMP. Retained R10/R11/R12/R13 provisioning keeps the normal recovery
    # checkpoint behavior.
    if os.environ.get("SJSG_E2E_DATABASE_NAME", "").startswith("sjsg_e2e_catalog_"):
        return checkpoint
    existing: dict[str, object] = {}
    if checkpoint.exists():
        try:
            existing = json.loads(checkpoint.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ProvisioningError("Private MFA checkpoint is invalid") from exc
    existing.update(values)
    temporary = checkpoint.with_suffix(checkpoint.suffix + ".tmp")
    temporary.write_text(json.dumps(existing, separators=(",", ":")), encoding="utf-8")
    os.replace(temporary, checkpoint)
    return checkpoint


def _checkpoint_secret(handoff: Path, prefix: str, expected_id: int) -> tuple[str, list[str]] | None:
    checkpoint = handoff.with_suffix(".mfa.json")
    if not checkpoint.exists():
        return None
    try:
        values = json.loads(checkpoint.read_text(encoding="utf-8"))
        if str(values.get(f"SJSG_E2E_{prefix}_ID")) != str(expected_id):
            raise ProvisioningError("Private MFA checkpoint identity mismatch")
        secret = str(values.get(f"SJSG_E2E_{prefix}_TOTP_SECRET", "")).strip()
        codes = json.loads(str(values.get(f"SJSG_E2E_{prefix}_RECOVERY_CODES", "[]")))
    except (OSError, ValueError, TypeError) as exc:
        raise ProvisioningError("Private MFA checkpoint is invalid") from exc
    if not re.fullmatch(r"[A-Z2-7]{32}", secret) or not isinstance(codes, list):
        raise ProvisioningError("Private MFA checkpoint has invalid factor material")
    return secret, [str(code) for code in codes]


def provision_accounts_and_fixtures(raw_url: str, handoff: Path) -> None:
    from app.core.security import hash_password, validate_password
    from app.models.content import CodingQuestion
    from app.models.content_seed import seed_content
    from app.models.identity import EmailIdentity, MfaFactor
    from app.models.job_application import ApplicationStageHistory, ApplicationTimeline, JobApplication
    from app.models.mock_interview import CodingAttempt
    from app.models.organization import Organization
    from app.models.resume_history import ResumeHistory
    from app.models.user import Role, User
    from app.models.user_target import TargetSourceType, UserTarget
    from app.services.identity_registration_service import create_candidate_account
    from app.services.mfa_enrollment_service import confirm_totp_enrollment, start_totp_enrollment
    from app.services.employer_job_draft_service import create_draft
    from app.services.employer_job_publication_service import publish_draft
    from app.services.organization_lifecycle_service import review_verification, submit_verification, transition_lifecycle
    from app.services.organization_service import create_organization

    candidate_email = _required("SJSG_E2E_CANDIDATE_EMAIL")
    candidate_password = _required("SJSG_E2E_CANDIDATE_PASSWORD")
    admin_email = _required("SJSG_E2E_ADMIN_EMAIL")
    admin_password = _required("SJSG_E2E_ADMIN_PASSWORD")
    employer_email = _required("SJSG_E2E_EMPLOYER_EMAIL")
    employer_password = _required("SJSG_E2E_EMPLOYER_PASSWORD")
    validate_password(candidate_password)
    validate_password(admin_password)
    validate_password(employer_password)
    if len({candidate_email, admin_email, employer_email}) != 3 or len({candidate_password, admin_password, employer_password}) != 3:
        raise ProvisioningError("Synthetic identities and passwords must be distinct")
    engine = create_engine(_assert_url(raw_url, E2E_DATABASE), pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            connection.exec_driver_sql("SET TRANSACTION READ ONLY")
            identity = tuple(connection.execute(text("SELECT current_database(), current_user, current_setting('transaction_read_only')")).one())
            transaction.rollback()
        if identity != (E2E_DATABASE, "sjsg_test", "on"):
            raise ProvisioningError("Fixture database identity verification failed")

        with Session(engine) as db:
            candidate = db.query(User).filter_by(email=candidate_email).one_or_none()
            admin = db.query(User).filter_by(email=admin_email).one_or_none()
            employer = db.query(User).filter_by(email=employer_email).one_or_none()
            if candidate is None:
                candidate = create_candidate_account(db, full_name="R7 Isolated Candidate", email=candidate_email, password_hash=hash_password(candidate_password))
            if admin is None:
                admin = create_candidate_account(db, full_name="R7 Isolated Administrator", email=admin_email, password_hash=hash_password(admin_password))
            if employer is None:
                employer = create_candidate_account(db, full_name="R10 Isolated Employer", email=employer_email, password_hash=hash_password(employer_password))
            db.commit()
            candidate_id, admin_id, employer_id = candidate.id, admin.id, employer.id

        with Session(engine) as db:
            admin = db.get(User, admin_id)
            factor = db.query(MfaFactor).filter(MfaFactor.user_id == admin_id, MfaFactor.confirmed_at.is_not(None), MfaFactor.disabled_at.is_(None)).one_or_none()
            if factor is None:
                if admin.role != Role.USER:
                    raise ProvisioningError("Unenrolled synthetic administrator is not least-privileged")
                pending = start_totp_enrollment(db, user_id=admin_id, password=admin_password)
                db.commit()
                totp_secret = pending.secret
                completed = confirm_totp_enrollment(db, user_id=admin_id, code=_totp(totp_secret))
                _write_mfa_checkpoint(handoff, {
                    "SJSG_E2E_ADMIN_ID": str(admin_id),
                    "SJSG_E2E_ADMIN_TOTP_SECRET": totp_secret,
                    "SJSG_E2E_ADMIN_RECOVERY_CODES": json.dumps(list(completed.codes), separators=(",", ":")),
                })
                db.commit()
                recovery_codes = list(completed.codes)
            else:
                # A completed rerun must restore from DPAPI, never decrypt the factor.
                totp_secret = os.environ.get("SJSG_E2E_ADMIN_TOTP_SECRET", "").strip()
                recovery_codes = json.loads(os.environ.get("SJSG_E2E_ADMIN_RECOVERY_CODES", "[]"))
                checkpoint = _checkpoint_secret(handoff, "ADMIN", admin_id)
                if not re.fullmatch(r"[A-Z2-7]{32}", totp_secret) and checkpoint:
                    totp_secret, recovery_codes = checkpoint
                if not re.fullmatch(r"[A-Z2-7]{32}", totp_secret):
                    raise ProvisioningError("Existing isolated MFA factor requires its DPAPI-protected TOTP material")
            factor = db.query(MfaFactor).filter(MfaFactor.user_id == admin_id, MfaFactor.confirmed_at.is_not(None), MfaFactor.disabled_at.is_(None)).one_or_none()
            if factor is None:
                raise ProvisioningError("Administrator promotion requires a confirmed active MFA factor")
            admin = db.get(User, admin_id)
            if admin.role == Role.USER:
                admin.role = Role.ADMIN
                db.commit()
            elif admin.role != Role.ADMIN:
                raise ProvisioningError("Synthetic administrator has an unsupported role")

        with Session(engine) as db:
            employer = db.get(User, employer_id)
            email_identity = db.query(EmailIdentity).filter_by(user_id=employer_id, is_primary=True).one()
            if email_identity.verified_at is None:
                email_identity.verified_at = datetime.now(UTC)
                db.commit()
            factor = db.query(MfaFactor).filter(MfaFactor.user_id == employer_id, MfaFactor.confirmed_at.is_not(None), MfaFactor.disabled_at.is_(None)).one_or_none()
            if factor is None:
                pending = start_totp_enrollment(db, user_id=employer_id, password=employer_password)
                db.commit()
                employer_totp_secret = pending.secret
                completed = confirm_totp_enrollment(db, user_id=employer_id, code=_totp(employer_totp_secret))
                _write_mfa_checkpoint(handoff, {
                    "SJSG_E2E_EMPLOYER_ID": str(employer_id),
                    "SJSG_E2E_EMPLOYER_TOTP_SECRET": employer_totp_secret,
                    "SJSG_E2E_EMPLOYER_RECOVERY_CODES": json.dumps(list(completed.codes), separators=(",", ":")),
                })
                db.commit()
                employer_recovery_codes = list(completed.codes)
            else:
                employer_totp_secret = os.environ.get("SJSG_E2E_EMPLOYER_TOTP_SECRET", "").strip()
                employer_recovery_codes = json.loads(os.environ.get("SJSG_E2E_EMPLOYER_RECOVERY_CODES", "[]"))
                checkpoint = _checkpoint_secret(handoff, "EMPLOYER", employer_id)
                if not re.fullmatch(r"[A-Z2-7]{32}", employer_totp_secret) and checkpoint:
                    employer_totp_secret, employer_recovery_codes = checkpoint
                if not re.fullmatch(r"[A-Z2-7]{32}", employer_totp_secret):
                    raise ProvisioningError("Existing isolated employer MFA factor requires DPAPI-protected TOTP material")
            if employer.role != Role.USER:
                raise ProvisioningError("Synthetic employer must remain a candidate-role account with tenant membership")

            # Persist newly enrolled factors before any later fixture boundary.
            # The wrapper promotes this private checkpoint into the existing
            # DPAPI vault if a later transaction is interrupted.

        fixture_now = datetime.now(UTC)
        with Session(engine) as db:
            employer = db.get(User, employer_id)
            admin = db.get(User, admin_id)
            organization, _ = create_organization(
                db,
                actor=employer,
                legal_name="R10 Isolated Employer Private Limited",
                display_name="R10 Isolated Employer",
                jurisdiction="IN",
                entity_type="PRIVATE_LIMITED",
                identifier_type="SYNTHETIC_REGISTRY",
                identifier_value="E2ER10EMPLOYER001",
                masked_identifier="E2E-****-0001",
                now=fixture_now,
            )
            db.commit()
            organization_public_id = organization.public_id

        with Session(engine) as db:
            employer = db.get(User, employer_id)
            admin = db.get(User, admin_id)
            organization = db.query(Organization).filter_by(public_id=organization_public_id).one()
            if organization.verification_status == "UNVERIFIED":
                submit_verification(
                    db,
                    actor=employer,
                    organization_public_id=organization_public_id,
                    expected_status="UNVERIFIED",
                    now=fixture_now + timedelta(seconds=1),
                )
                db.commit()
            organization = db.query(type(organization)).filter_by(public_id=organization_public_id).one()
            if organization.verification_status == "PENDING":
                review_verification(
                    db,
                    actor=admin,
                    organization_public_id=organization_public_id,
                    action="APPROVED",
                    expected_status="PENDING",
                    reason_code="SYNTHETIC_E2E_VERIFIED",
                    now=fixture_now + timedelta(seconds=2),
                )
                db.commit()
            organization = db.query(type(organization)).filter_by(public_id=organization_public_id).one()
            if organization.lifecycle_status == "DRAFT":
                transition_lifecycle(
                    db,
                    actor=admin,
                    organization_public_id=organization_public_id,
                    expected_status="DRAFT",
                    target_status="ACTIVE",
                    reason_code="SYNTHETIC_E2E_ACTIVE",
                    now=fixture_now + timedelta(seconds=3),
                )
                db.commit()

        with Session(engine) as db:
            employer = db.get(User, employer_id)
            draft = create_draft(
                db,
                actor=employer,
                organization_public_id=organization_public_id,
                idempotency_key="e2e-r10-draft-v1",
                title="R10 Synthetic Backend Engineer",
                location="Remote",
                description="Synthetic first-party role for isolated consent and tenant authorization browser regression.",
                department="Engineering",
                employment_type="Full-time",
                application_url="https://jobs.example.test/r10-backend-engineer",
                now=fixture_now + timedelta(seconds=4),
            )
            db.commit()
            publication = publish_draft(
                db,
                actor=employer,
                organization_public_id=organization_public_id,
                draft_public_id=draft.draft.public_id,
                expected_draft_version=draft.revision.version_number,
                idempotency_key="e2e-r10-publish-v1",
                now=fixture_now + timedelta(seconds=5),
            )
            db.commit()
            publication_public_id = publication.publication.public_id

            resume_draft = create_draft(
                db,
                actor=employer,
                organization_public_id=organization_public_id,
                idempotency_key="e2e-r10-resume-draft-v1",
                title="R10 Synthetic Platform Engineer",
                location="Remote",
                description="Synthetic first-party role for isolated selected-resume disclosure regression.",
                department="Platform Engineering",
                employment_type="Full-time",
                application_url="https://jobs.example.test/r10-platform-engineer",
                now=fixture_now + timedelta(seconds=6),
            )
            db.commit()
            publish_draft(
                db,
                actor=employer,
                organization_public_id=organization_public_id,
                draft_public_id=resume_draft.draft.public_id,
                expected_draft_version=resume_draft.revision.version_number,
                idempotency_key="e2e-r10-resume-publish-v1",
                now=fixture_now + timedelta(seconds=7),
            )
            db.commit()

        with Session(engine) as db:
            seed_content(db)
            candidate = db.get(User, candidate_id)
            resume_root = Path(_required("RESUME_LOCAL_STORAGE_ROOT"))
            storage_key = f"users/{candidate_id}/r7-isolated-synthetic-resume.pdf"
            resume_path = resume_root.joinpath(*storage_key.split("/"))
            resume_path.parent.mkdir(parents=True, exist_ok=True)
            pdf = b"%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\n%%EOF\n"
            if not resume_path.exists():
                resume_path.write_bytes(pdf)
            digest = hashlib.sha256(pdf).hexdigest()
            resume = db.query(ResumeHistory).filter_by(user_id=candidate_id, content_hash=digest).one_or_none()
            if resume is None:
                resume = ResumeHistory(
                    user_id=candidate_id, content_hash=digest, filename="r7-isolated-synthetic-resume.pdf",
                    extracted_skills="Python, FastAPI, PostgreSQL, React, TypeScript", recommended_jobs=1,
                    storage_backend="local", storage_key=storage_key, storage_state="AVAILABLE",
                    storage_size_bytes=len(pdf), storage_updated_at=datetime.now(UTC),
                    ats_analysis={"score": 82, "source": "isolated-e2e-fixture"},
                )
                db.add(resume)
            target = db.query(UserTarget).filter_by(user_id=candidate_id, is_active=True).one_or_none()
            if target is None:
                target = UserTarget(
                    user_id=candidate_id, source_type=TargetSourceType.CUSTOM, company="E2E Example Company",
                    role_title=SYNTHETIC_TARGET_ROLE, location="Remote",
                    job_description=SYNTHETIC_TARGET_DESCRIPTION,
                    match_percentage=SYNTHETIC_TARGET_MATCH_PERCENTAGE,
                    matched_skills=SYNTHETIC_TARGET_MATCHED_SKILLS,
                    missing_skills=SYNTHETIC_TARGET_MISSING_SKILLS,
                    roadmap_id="r7-isolated-roadmap-001", is_active=True,
                )
                db.add(target)
            else:
                # Existing retained fixtures may predate the current canonical
                # skill extractor. Repair only the synthetic target's derived
                # fields; preserve its identity, roadmap and progress rows.
                target.role_title = SYNTHETIC_TARGET_ROLE
                target.job_description = SYNTHETIC_TARGET_DESCRIPTION
                target.match_percentage = SYNTHETIC_TARGET_MATCH_PERCENTAGE
                target.matched_skills = list(SYNTHETIC_TARGET_MATCHED_SKILLS)
                target.missing_skills = list(SYNTHETIC_TARGET_MISSING_SKILLS)
            application = db.query(JobApplication).filter_by(user_id=candidate_id, source_type="custom", custom_company_name="E2E Example Company").one_or_none()
            if application is None:
                application = JobApplication(
                    user_id=candidate_id, source_type="custom", status="Applied",
                    custom_company_name="E2E Example Company", custom_job_title="Backend Engineer",
                    custom_location="Remote", custom_job_url="https://example.test/jobs/backend-engineer",
                    notes="Deterministic isolated E2E fixture",
                )
                db.add(application); db.flush()
                db.add(ApplicationTimeline(application_id=application.id, status="Applied", progress_percentage=10, notes=application.notes))
                db.add(ApplicationStageHistory(application_id=application.id, previous_stage=None, new_stage="Applied", changed_by_user_id=candidate_id, notes=application.notes))
            question = db.query(CodingQuestion).filter_by(active=True, verified=True).order_by(CodingQuestion.id).first()
            if question is None:
                raise ProvisioningError("Curated coding content was not seeded")
            historical = db.query(CodingAttempt).filter_by(user_id=candidate_id, code="// preserved isolated historical evidence").one_or_none()
            if historical is None:
                db.add(CodingAttempt(
                    user_id=candidate_id, question_id=question.id, language="javascript",
                    code="// preserved isolated historical evidence", status="ACCEPTED", runtime_ms=7,
                    passed_tests=1, failed_tests=0, total_tests=1, output="historical", is_submission=True,
                ))
            db.commit()

        _write_private_handoff(handoff, {
            # The handoff is consumed only by the current guarded E1 browser
            # process.  Binding the generated identities to the exact
            # disposable database prevents a retained R13 vault value from
            # being reused for a different schema.
            "SJSG_E2E_DATABASE_NAME": E2E_DATABASE,
            "SJSG_E2E_CANDIDATE_ID": str(candidate_id),
            "SJSG_E2E_ADMIN_ID": str(admin_id),
            "SJSG_E2E_ADMIN_TOTP_SECRET": totp_secret,
            "SJSG_E2E_ADMIN_RECOVERY_CODES": json.dumps(recovery_codes, separators=(",", ":")),
            "SJSG_E2E_EMPLOYER_ID": str(employer_id),
            "SJSG_E2E_EMPLOYER_TOTP_SECRET": employer_totp_secret,
            "SJSG_E2E_EMPLOYER_RECOVERY_CODES": json.dumps(employer_recovery_codes, separators=(",", ":")),
            "SJSG_E2E_EMPLOYER_ORGANIZATION_ID": str(organization_public_id),
            "SJSG_E2E_EMPLOYER_PUBLICATION_ID": str(publication_public_id),
        })
    finally:
        engine.dispose()


def verify(expected_migrations: tuple[str, ...] = CURRENT_MIGRATIONS) -> None:
    raw_url = _assert_url(_required("SJSG_E2E_DATABASE_URL"), E2E_DATABASE)
    engine = create_engine(raw_url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            connection.exec_driver_sql("SET TRANSACTION READ ONLY")
            identity = tuple(connection.execute(text("SELECT current_database(), current_user, current_setting('transaction_read_only')")).one())
            ledger = tuple(connection.execute(text("SELECT version FROM schema_migrations ORDER BY version")).scalars())
            counts = tuple(connection.execute(text("SELECT (SELECT count(*) FROM users WHERE email IN (:candidate_email, :admin_email, :employer_email)), (SELECT count(*) FROM users WHERE email = :candidate_email AND role::text = 'USER'), (SELECT count(*) FROM users WHERE email = :admin_email AND role::text = 'ADMIN'), (SELECT count(*) FROM users WHERE email = :employer_email AND role::text = 'USER'), (SELECT count(*) FROM mfa_factors WHERE user_id IN (:admin_id, :employer_id) AND confirmed_at IS NOT NULL AND disabled_at IS NULL), (SELECT count(*) FROM resume_history WHERE user_id = :candidate_id), (SELECT count(*) FROM user_targets WHERE user_id = :candidate_id AND is_active IS TRUE), (SELECT count(*) FROM job_applications WHERE user_id = :candidate_id AND source_type = 'custom'), (SELECT count(*) FROM coding_attempts WHERE user_id = :candidate_id), (SELECT count(*) FROM organizations o JOIN organization_memberships m ON m.organization_id = o.id WHERE o.public_id = CAST(:organization_id AS uuid) AND o.lifecycle_status = 'ACTIVE' AND o.verification_status = 'VERIFIED' AND m.user_id = :employer_id AND m.role = 'OWNER' AND m.status = 'ACTIVE'), (SELECT count(*) FROM employer_job_publications WHERE public_id = CAST(:publication_id AS uuid) AND lifecycle_status = 'PUBLISHED'), (SELECT count(*) FROM employer_job_publications p JOIN organizations o ON o.id = p.organization_id WHERE o.public_id = CAST(:organization_id AS uuid) AND p.lifecycle_status = 'PUBLISHED')"), {
                "candidate_email": _required("SJSG_E2E_CANDIDATE_EMAIL"),
                "admin_email": _required("SJSG_E2E_ADMIN_EMAIL"),
                "employer_email": _required("SJSG_E2E_EMPLOYER_EMAIL"),
                "candidate_id": int(_required("SJSG_E2E_CANDIDATE_ID")),
                "admin_id": int(_required("SJSG_E2E_ADMIN_ID")),
                "employer_id": int(_required("SJSG_E2E_EMPLOYER_ID")),
                "organization_id": _required("SJSG_E2E_EMPLOYER_ORGANIZATION_ID"),
                "publication_id": _required("SJSG_E2E_EMPLOYER_PUBLICATION_ID"),
            }).one())
            transaction.rollback()
        failures = _verification_failures(identity, ledger, counts, expected_migrations=expected_migrations)
        if failures:
            raise ProvisioningError(
                "Isolated E2E verification failed: " + ",".join(failures)
            )
    finally:
        engine.dispose()


def _verification_failures(
    identity: tuple[str, str, str],
    ledger: tuple[str, ...],
    counts: tuple[int, ...],
    *,
    expected_migrations: tuple[str, ...] = CURRENT_MIGRATIONS,
) -> tuple[str, ...]:
    """Return sanitized invariant identifiers for read-only fixture diagnostics."""
    failures: list[str] = []
    if identity != (E2E_DATABASE, "sjsg_test", "on"):
        failures.append("identity")
    if ledger != expected_migrations:
        failures.append("migration_ledger")
    # The first nine projections cover the three synthetic accounts, their
    # roles/factors and the candidate-owned resume, target, application and
    # coding attempt.  Keep the owner/publication projections separate so a
    # failed check identifies only the affected fixture invariant.
    if counts[:9] != (3, 1, 1, 1, 2, 1, 1, 1, 1):
        failures.append("candidate_fixture_counts")
    if len(counts) != 12:
        failures.append("fixture_count_shape")
        return tuple(failures)
    if counts[9] < 1:
        failures.append("verified_organization_owner")
    if counts[10:] != (1, 2):
        failures.append("publication_fixture_counts")
    return tuple(failures)


def cooldown_status() -> tuple[int, int, int]:
    raw_url = _assert_url(_required("SJSG_E2E_DATABASE_URL"), E2E_DATABASE)
    engine = create_engine(raw_url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            connection.exec_driver_sql("SET TRANSACTION READ ONLY")
            identity = tuple(connection.execute(text("SELECT current_database(), current_user, current_setting('transaction_read_only')")).one())
            remaining, account_attempts, network_attempts = tuple(connection.execute(text("SELECT GREATEST(0, COALESCE(EXTRACT(EPOCH FROM (max(window_expires_at) - now())), 0))::integer, COALESCE(max(attempt_count) FILTER (WHERE scope = 'ACCOUNT'), 0)::integer, COALESCE(max(attempt_count) FILTER (WHERE scope = 'NETWORK'), 0)::integer FROM authentication_abuse_buckets WHERE action = 'LOGIN' AND window_expires_at > now() AND attempt_count > 0")).one())
            transaction.rollback()
        if identity != (E2E_DATABASE, "sjsg_test", "on"):
            raise ProvisioningError("Cooldown read-only identity verification failed")
        return int(remaining), int(account_attempts), int(network_attempts)
    finally:
        engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("databases", "preupgrade", "postupgrade", "upgrade-retained", "provision", "verify", "cooldown"))
    parser.add_argument("--handoff")
    args = parser.parse_args()
    if args.action in {"upgrade-retained", "provision", "postupgrade"}:
        assert_launcher_stopped()
    e2e_url = _assert_url(_required("SJSG_E2E_DATABASE_URL"), E2E_DATABASE)
    if os.environ.get("ALLOW_DISPOSABLE_DATABASE_RESET") or os.environ.get("TEST_DATABASE_URL"):
        raise ProvisioningError("Reset authority and TEST_DATABASE_URL must remain unset during provisioning")
    if args.action == "databases":
        pytest_url = _assert_url(_required("SJSG_PYTEST_DATABASE_URL"), PYTEST_DATABASE)
        create_databases()
        apply_migrations(e2e_url, E2E_DATABASE)
        apply_migrations(pytest_url, PYTEST_DATABASE)
    elif args.action == "preupgrade":
        verify_ledger(e2e_url, PRE_R10_MIGRATIONS)
    elif args.action == "postupgrade":
        verify_ledger(e2e_url, EXPECTED_MIGRATIONS)
    elif args.action == "upgrade-retained":
        upgrade_retained_fixture(e2e_url)
    elif args.action == "provision":
        if not args.handoff:
            raise ProvisioningError("--handoff is required")
        provision_accounts_and_fixtures(e2e_url, Path(args.handoff).resolve())
    elif args.action == "verify":
        verify()
    else:
        remaining, account_attempts, network_attempts = cooldown_status()
        print(f"isolated_e2e_login_cooldown_seconds={remaining}")
        print(f"isolated_e2e_login_max_account_attempts={account_attempts}")
        print(f"isolated_e2e_login_network_attempts={network_attempts}")
        return 0
    print(f"isolated_e2e_{args.action}=PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
