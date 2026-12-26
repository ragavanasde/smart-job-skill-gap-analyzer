from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app.db.database import SessionLocal, engine
from app.db.migrations.runner import (
    downgrade_latest,
    migration_preflight,
    migration_status,
    upgrade_all as upgrade_latest,
)
from app.db.migrations.runner_types import MigrationSafetyError
from app.db.migrations.versions import (
    v20261205_01_application_target_role_integrity as migration,
)
from app.db.migrations.versions import (
    v20261211_01_catalog_lifecycle_evidence_integrity as catalog_migration,
)
from app.models.company import Company
from app.models.company_intelligence import CompanyRole
from app.models.job import Job
from app.models.job_application import JobApplication
from app.models.user import Role, User
from app.models.user_target import TargetSourceType, UserTarget
from app.services.job_application_service import job_application_service
from app.services.mock_interview_service import MockInterviewService
from app.services.target_service import TargetService
from tests.synthetic_identity import SYNTHETIC_PASSWORD_HASH
from tests.migration_test_helpers import upgrade_catalog_history as upgrade_all


PREFIX = "r63-integrity-"


def _is_applied() -> bool:
    return any(
        item.version == migration.VERSION and item.applied
        for item in migration_status(engine)
    )


def _cleanup() -> None:
    with engine.begin() as connection:
        from tests.session_helpers import remove_default_r13_subject_states_by_email

        remove_default_r13_subject_states_by_email(connection, f"{PREFIX}%")
        connection.execute(
            text(
                "DELETE FROM users WHERE email LIKE :prefix"
            ),
            {"prefix": f"{PREFIX}%"},
        )
        connection.execute(
            text("DELETE FROM jobs WHERE greenhouse_job_id LIKE :prefix"),
            {"prefix": f"{PREFIX}%"},
        )
        connection.execute(
            text("DELETE FROM companies WHERE greenhouse_token LIKE :prefix"),
            {"prefix": f"{PREFIX}%"},
        )


@pytest.fixture(autouse=True)
def restore_r63_integrity():
    upgrade_all(engine)
    _cleanup()
    try:
        yield
    finally:
        _cleanup()
        upgrade_latest(engine)


@pytest.fixture
def latest_application_service_schema():
    """Run current service regressions against the complete migration chain."""
    upgrade_latest(engine)


def _downgrade() -> None:
    _cleanup()
    if any(
        item.version == catalog_migration.VERSION and item.applied
        for item in migration_status(engine)
    ):
        assert downgrade_latest(engine) == catalog_migration.VERSION
    if _is_applied():
        assert downgrade_latest(engine) == migration.VERSION
    assert not _is_applied()


def _user(db, suffix: str) -> User:
    row = User(
        full_name="R6.3 Synthetic",
        email=f"{PREFIX}{suffix}-{uuid4().hex}@example.test",
        password_hash=SYNTHETIC_PASSWORD_HASH,
        role=Role.USER,
        is_active=True,
    )
    db.add(row)
    db.flush()
    return row


def _job(db, suffix: str) -> Job:
    row = Job(
        greenhouse_job_id=f"{PREFIX}{suffix}-{uuid4().hex}",
        title="Platform Engineer",
        company="R6.3 Evidence",
        location="Chennai",
        description="Python PostgreSQL",
        url="https://example.test/r63-role",
    )
    db.add(row)
    db.flush()
    return row


def _company(db, suffix: str) -> Company:
    row = Company(
        name=f"R6.3 Company {suffix} {uuid4().hex}",
        greenhouse_token=f"{PREFIX}{suffix}-{uuid4().hex}",
        career_url="https://example.test/careers",
        platform="greenhouse",
    )
    db.add(row)
    db.flush()
    return row


def _target(owner_id: int, suffix: str) -> UserTarget:
    return UserTarget(
        user_id=owner_id,
        source_type=TargetSourceType.CUSTOM,
        company=f"R6.3 {suffix}",
        role_title="Platform Engineer",
        job_description="Python PostgreSQL",
        match_percentage=50,
        matched_skills=["Python"],
        missing_skills=["PostgreSQL"],
        is_active=True,
    )


def test_upgrade_schema_and_orm_match_approved_integrity_contract():
    inspector = inspect(engine)
    application_indexes = {
        item["name"]: item for item in inspector.get_indexes("job_applications")
    }
    target_indexes = {
        item["name"]: item for item in inspector.get_indexes("user_targets")
    }
    assert application_indexes["uq_job_applications_scraped_identity"]["unique"]
    assert target_indexes["uq_user_targets_one_active"]["unique"]
    assert {
        item["name"] for item in inspector.get_unique_constraints("company_roles")
    } >= {"uq_company_roles_id_company"}

    for table_name in migration._CHILD_TABLES:
        pair = next(
            item
            for item in inspector.get_foreign_keys(table_name)
            if item["constrained_columns"] == ["company_role_id", "company_id"]
        )
        assert pair["referred_columns"] == ["id", "company_id"]
        assert str((pair.get("options") or {}).get("ondelete", "")).startswith(
            "SET NULL"
        )
        assert f"ck_{table_name}_role_requires_company" in {
            item["name"] for item in inspector.get_check_constraints(table_name)
        }

    assert {
        item.name for item in JobApplication.__table__.indexes
    } >= {"uq_job_applications_scraped_identity"}
    assert {item.name for item in UserTarget.__table__.indexes} >= {
        "uq_user_targets_one_active"
    }


def test_duplicate_scraped_applications_block_without_repairing_rows():
    _downgrade()
    with SessionLocal() as db:
        owner = _user(db, "duplicate-application")
        job = _job(db, "duplicate-application")
        db.add_all(
            [
                JobApplication(user_id=owner.id, job_id=job.id, source_type="scraped"),
                JobApplication(user_id=owner.id, job_id=job.id, source_type="scraped"),
            ]
        )
        db.commit()
        owner_id = owner.id
        job_id = job.id

    assessment = migration_preflight(engine)[migration.VERSION]
    assert assessment["duplicate_scraped_applications"] == 1
    with pytest.raises(MigrationSafetyError, match="duplicate_scraped_applications"):
        upgrade_all(engine)
    with SessionLocal() as db:
        rows = db.query(JobApplication).filter_by(
            user_id=owner_id,
            job_id=job_id,
        ).all()
        assert len(rows) == 2


def test_multiple_active_targets_block_without_changing_history():
    _downgrade()
    with SessionLocal() as db:
        owner = _user(db, "duplicate-target")
        first = _target(owner.id, "first")
        second = _target(owner.id, "second")
        db.add_all([first, second])
        db.commit()
        owner_id = owner.id

    assessment = migration_preflight(engine)[migration.VERSION]
    assert assessment["multiple_active_targets"] == 1
    with pytest.raises(MigrationSafetyError, match="multiple_active_targets"):
        upgrade_all(engine)
    with SessionLocal() as db:
        rows = db.query(UserTarget).filter_by(user_id=owner_id).all()
        assert len(rows) == 2
        assert all(row.is_active for row in rows)


def test_mismatched_company_role_blocks_without_reassignment():
    _downgrade()
    with SessionLocal() as db:
        owner = _user(db, "mismatched-role")
        first_company = _company(db, "role-owner")
        other_company = _company(db, "stored-company")
        role = CompanyRole(company_id=first_company.id, title="Platform Engineer")
        db.add(role)
        db.flush()
        application = JobApplication(
            user_id=owner.id,
            source_type="custom",
            company_id=other_company.id,
            company_role_id=role.id,
            custom_company_name="Historical Company",
            custom_job_title="Historical Role",
        )
        db.add(application)
        db.commit()
        application_id = application.id
        stored_company_id = other_company.id

    assessment = migration_preflight(engine)[migration.VERSION]
    assert assessment["inconsistent_company_role_references"] == 1
    with pytest.raises(
        MigrationSafetyError,
        match="inconsistent_company_role_references",
    ):
        upgrade_all(engine)
    with SessionLocal() as db:
        preserved = db.get(JobApplication, application_id)
        assert preserved is not None
        assert preserved.company_id == stored_company_id


def test_database_rejects_mismatched_pair_and_role_without_company():
    with SessionLocal() as db:
        owner = _user(db, "database-pair")
        first_company = _company(db, "database-first")
        other_company = _company(db, "database-other")
        role = CompanyRole(company_id=first_company.id, title="Platform Engineer")
        db.add(role)
        db.commit()
        values = owner.id, role.id, other_company.id

    connection = engine.connect()
    transaction = connection.begin()
    try:
        with pytest.raises(IntegrityError):
            connection.execute(
                text(
                    "INSERT INTO job_applications "
                    "(user_id, status, source_type, company_id, company_role_id, "
                    "applied_at, updated_at) VALUES "
                    "(:user_id, 'Applied', 'custom', :company_id, :role_id, "
                    "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                ),
                {
                    "user_id": values[0],
                    "role_id": values[1],
                    "company_id": values[2],
                },
            )
    finally:
        transaction.rollback()
        connection.close()
    connection = engine.connect()
    transaction = connection.begin()
    try:
        with pytest.raises(IntegrityError):
            connection.execute(
                text(
                    "INSERT INTO job_applications "
                    "(user_id, status, source_type, company_role_id, "
                    "applied_at, updated_at) VALUES "
                    "(:user_id, 'Applied', 'custom', :role_id, "
                    "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                ),
                {"user_id": values[0], "role_id": values[1]},
            )
    finally:
        transaction.rollback()
        connection.close()


def test_company_role_deletion_preserves_company_and_display_snapshots():
    with SessionLocal() as db:
        owner = _user(db, "role-delete")
        company = _company(db, "role-delete")
        role = CompanyRole(company_id=company.id, title="Platform Engineer")
        db.add(role)
        db.flush()
        application = JobApplication(
            user_id=owner.id,
            source_type="custom",
            company_id=company.id,
            company_role_id=role.id,
            custom_company_name=company.name,
            custom_job_title=role.title,
        )
        db.add(application)
        db.commit()
        application_id = application.id
        company_id = company.id
        role_id = role.id

    with engine.begin() as connection:
        connection.execute(
            text("DELETE FROM company_roles WHERE id = :role_id"),
            {"role_id": role_id},
        )
    with SessionLocal() as db:
        application = db.get(JobApplication, application_id)
        assert application is not None
        assert application.company_role_id is None
        assert application.company_id == company_id
        assert application.custom_company_name is not None
        assert application.custom_job_title is not None


def test_mock_interview_rejects_cross_company_role_before_writing():
    with SessionLocal() as db:
        owner = _user(db, "mock-role")
        first_company = _company(db, "mock-first")
        other_company = _company(db, "mock-other")
        role = CompanyRole(company_id=first_company.id, title="Platform Engineer")
        db.add(role)
        db.flush()
        target = _target(owner.id, "mock-role")
        target.company_id = first_company.id
        target.company_role_id = role.id
        db.add(target)
        db.commit()

        payload = SimpleNamespace(
            interview_type="technical",
            experience_level="mid",
            company_id=other_company.id,
            company_role_id=role.id,
        )
        with pytest.raises(HTTPException) as error:
            MockInterviewService().start(db, owner.id, payload)
        assert error.value.status_code == 404
        assert error.value.detail == "Company role not found."


def test_concurrent_scraped_application_has_one_deterministic_winner(
    monkeypatch,
    latest_application_service_schema,
):
    with SessionLocal() as db:
        owner = _user(db, "concurrent-application")
        job = _job(db, "concurrent-application")
        db.commit()
        owner_id = owner.id
        job_id = job.id

    barrier = Barrier(2)
    original = job_application_service.repository.already_applied

    def synchronized_check(db, user_id, requested_job_id):
        result = original(db, user_id, requested_job_id)
        barrier.wait(timeout=5)
        return result

    monkeypatch.setattr(
        job_application_service.repository,
        "already_applied",
        synchronized_check,
    )

    def apply() -> str:
        with SessionLocal() as db:
            try:
                job_application_service.apply_for_job(db, owner_id, job_id)
            except HTTPException as exc:
                assert exc.status_code == 400
                assert exc.detail == "You have already applied for this job."
                return "duplicate"
            return "created"

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = sorted(executor.map(lambda _: apply(), range(2)))
    assert results == ["created", "duplicate"]
    with SessionLocal() as db:
        assert db.query(JobApplication).filter_by(
            user_id=owner_id,
            job_id=job_id,
        ).count() == 1


def test_concurrent_target_replacement_serializes_to_one_active_row():
    with SessionLocal() as db:
        owner = _user(db, "concurrent-target")
        db.add(_target(owner.id, "original"))
        db.commit()
        owner_id = owner.id

    barrier = Barrier(2)

    def replace(suffix: str) -> int:
        with SessionLocal() as db:
            barrier.wait(timeout=5)
            target = TargetService(db)._replace_active(
                user_id=owner_id,
                source_type=TargetSourceType.CUSTOM,
                job_id=None,
                company=f"R6.3 {suffix}",
                role_title="Platform Engineer",
                location=None,
                job_description="Python PostgreSQL",
                match_percentage=50,
                matched_skills=["Python"],
                missing_skills=["PostgreSQL"],
            )
            db.commit()
            return target.id

    with ThreadPoolExecutor(max_workers=2) as executor:
        ids = list(executor.map(replace, ("first", "second")))
    assert len(set(ids)) == 2
    with SessionLocal() as db:
        rows = db.query(UserTarget).filter_by(user_id=owner_id).all()
        assert len(rows) == 3
        assert sum(row.is_active for row in rows) == 1


def test_upgrade_rollback_and_guarded_downgrade_preserve_prior_shape():
    _downgrade()
    connection = engine.connect()
    transaction = connection.begin()
    try:
        assert not any(migration.preflight(connection).values())
        migration.upgrade(connection)
        assert "uq_user_targets_one_active" in {
            item["name"] for item in inspect(connection).get_indexes("user_targets")
        }
    finally:
        transaction.rollback()
        connection.close()
    assert "uq_user_targets_one_active" not in {
        item["name"] for item in inspect(engine).get_indexes("user_targets")
    }

    upgrade_all(engine)
    with engine.connect() as connection:
        transaction = connection.begin()
        connection.execute(text("DROP INDEX uq_user_targets_one_active"))
        with pytest.raises(
            MigrationSafetyError,
            match="missing or incompatible uniqueness",
        ):
            migration.downgrade(connection)
        transaction.rollback()
    assert _is_applied()
