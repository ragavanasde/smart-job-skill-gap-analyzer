from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

import pytest
from sqlalchemy import event, inspect, text

from app.api import admin_api
from app.db.database import SessionLocal, engine
from app.db.migrations.runner import (
    downgrade_latest,
    migration_preflight,
    migration_status,
    upgrade_all as upgrade_latest,
)
from app.db.migrations.runner_types import MigrationSafetyError
from app.db.migrations.versions import v20261204_01_ownership_integrity as migration
from app.db.migrations.versions import (
    v20261205_01_application_target_role_integrity as integrity_migration,
)
from app.db.migrations.versions import (
    v20261211_01_catalog_lifecycle_evidence_integrity as catalog_migration,
)
from app.models.job import Job
from app.models.job_application import (
    ApplicationStageHistory,
    ApplicationTimeline,
    JobApplication,
)
from app.models.resume_history import ResumeHistory
from app.models.user import Role, User
from app.services.job_deletion_service import (
    lock_job_for_deletion,
    preserve_applications_before_job_deletion,
)
from app.services.job_application_service import job_application_service
from tests.synthetic_identity import SYNTHETIC_PASSWORD_HASH
from tests.migration_test_helpers import upgrade_catalog_history as upgrade_all


PREFIX = "r62-ownership-"


def _is_applied() -> bool:
    return any(
        item.version == migration.VERSION and item.applied
        for item in migration_status(engine)
    )


def _cleanup() -> None:
    with engine.begin() as connection:
        connection.execute(
            text(
                "DELETE FROM admin_activity_logs WHERE admin_user_id IN "
                "(SELECT id FROM users WHERE email LIKE :prefix)"
            ),
            {"prefix": f"{PREFIX}%"},
        )
        connection.execute(
            text(
                "DELETE FROM job_applications WHERE user_id IN "
                "(SELECT id FROM users WHERE email LIKE :prefix)"
            ),
            {"prefix": f"{PREFIX}%"},
        )
        connection.execute(
            text(
                "DELETE FROM resume_history WHERE user_id IN "
                "(SELECT id FROM users WHERE email LIKE :prefix)"
            ),
            {"prefix": f"{PREFIX}%"},
        )
        connection.execute(
            text("DELETE FROM jobs WHERE greenhouse_job_id LIKE :prefix"),
            {"prefix": f"{PREFIX}%"},
        )
        from tests.session_helpers import remove_default_r13_subject_states_by_email

        remove_default_r13_subject_states_by_email(connection, f"{PREFIX}%")
        connection.execute(
            text("DELETE FROM users WHERE email LIKE :prefix"),
            {"prefix": f"{PREFIX}%"},
        )


@pytest.fixture(autouse=True)
def restore_ownership_integrity():
    upgrade_all(engine)
    _cleanup()
    try:
        yield
    finally:
        _cleanup()
        upgrade_latest(engine)


def _downgrade() -> None:
    _cleanup()
    if any(
        item.version == catalog_migration.VERSION and item.applied
        for item in migration_status(engine)
    ):
        assert downgrade_latest(engine) == catalog_migration.VERSION
    if any(
        item.version == integrity_migration.VERSION and item.applied
        for item in migration_status(engine)
    ):
        assert downgrade_latest(engine) == integrity_migration.VERSION
    if _is_applied():
        assert downgrade_latest(engine) == migration.VERSION
    assert not _is_applied()


def _user(db, suffix: str, role: Role = Role.USER) -> User:
    row = User(
        full_name="R6.2 Synthetic",
        email=f"{PREFIX}{suffix}-{uuid4().hex}@example.test",
        password_hash=SYNTHETIC_PASSWORD_HASH,
        role=role,
        is_active=True,
    )
    db.add(row)
    db.flush()
    return row


def _job(db, suffix: str = "job") -> Job:
    row = Job(
        greenhouse_job_id=f"{PREFIX}{suffix}-{uuid4().hex}",
        title="Platform Engineer",
        company="Evidence Company",
        location="Chennai",
        description="Historical role description",
        url="https://example.test/jobs/platform",
    )
    db.add(row)
    db.flush()
    return row


def _application_evidence(db, owner: User, job: Job) -> JobApplication:
    application = JobApplication(
        user_id=owner.id,
        job_id=job.id,
        source_type="scraped",
        status="Applied",
    )
    db.add(application)
    db.flush()
    db.add_all(
        [
            ApplicationTimeline(
                application_id=application.id,
                status="Applied",
                progress_percentage=10,
            ),
            ApplicationStageHistory(
                application_id=application.id,
                previous_stage=None,
                new_stage="Applied",
                changed_by_user_id=owner.id,
            ),
        ]
    )
    db.flush()
    return application


def test_upgrade_enforces_owned_rows_and_preserving_job_foreign_key():
    application_columns = {
        item["name"]: item for item in inspect(engine).get_columns("job_applications")
    }
    resume_columns = {
        item["name"]: item for item in inspect(engine).get_columns("resume_history")
    }
    job_fk = next(
        item
        for item in inspect(engine).get_foreign_keys("job_applications")
        if item["constrained_columns"] == ["job_id"]
    )
    assert application_columns["user_id"]["nullable"] is False
    assert resume_columns["user_id"]["nullable"] is False
    assert (job_fk.get("options") or {}).get("ondelete") == "SET NULL"
    assert JobApplication.__table__.c.user_id.nullable is False
    assert ResumeHistory.__table__.c.user_id.nullable is False
    assert next(iter(JobApplication.__table__.c.job_id.foreign_keys)).ondelete == "SET NULL"


def test_null_owners_block_upgrade_without_modifying_rows():
    _downgrade()
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO resume_history "
                "(user_id, filename, extracted_skills, recommended_jobs, uploaded_at) "
                "VALUES (NULL, :filename, '', 0, CURRENT_TIMESTAMP)"
            ),
            {"filename": f"{PREFIX}null-owner.pdf"},
        )
    try:
        assessment = migration_preflight(engine)[migration.VERSION]
        assert assessment["null_owners"] == 1
        with pytest.raises(MigrationSafetyError, match="null_owners"):
            upgrade_all(engine)
        with engine.connect() as connection:
            assert connection.execute(
                text("SELECT COUNT(*) FROM resume_history WHERE filename = :filename"),
                {"filename": f"{PREFIX}null-owner.pdf"},
            ).scalar_one() == 1
    finally:
        with engine.begin() as connection:
            connection.execute(
                text("DELETE FROM resume_history WHERE filename = :filename"),
                {"filename": f"{PREFIX}null-owner.pdf"},
            )


def test_orphans_fail_closed_inside_the_locked_upgrade_transaction():
    _downgrade()
    connection = engine.connect()
    transaction = connection.begin()
    try:
        owner_fk = next(
            item
            for item in inspect(connection).get_foreign_keys("resume_history")
            if item["constrained_columns"] == ["user_id"]
        )
        connection.execute(
            text(
                f'ALTER TABLE resume_history DROP CONSTRAINT "{owner_fk["name"]}"'
            )
        )
        connection.execute(
            text(
                "INSERT INTO resume_history "
                "(user_id, filename, extracted_skills, recommended_jobs, uploaded_at) "
                "VALUES (999999999, :filename, '', 0, CURRENT_TIMESTAMP)"
            ),
            {"filename": f"{PREFIX}orphan.pdf"},
        )
        assert migration.preflight(connection)["orphan_records"] == 1
        with pytest.raises(MigrationSafetyError):
            migration.upgrade(connection)
        assert connection.execute(
            text("SELECT COUNT(*) FROM resume_history WHERE filename = :filename"),
            {"filename": f"{PREFIX}orphan.pdf"},
        ).scalar_one() == 1
    finally:
        transaction.rollback()
        connection.close()


def test_mismatched_history_owner_blocks_upgrade_without_reassignment():
    _downgrade()
    with SessionLocal() as db:
        owner = _user(db, "owner")
        other = _user(db, "other")
        job = _job(db)
        application = JobApplication(
            user_id=owner.id,
            job_id=job.id,
            source_type="scraped",
            status="Applied",
        )
        db.add(application)
        db.flush()
        history = ApplicationStageHistory(
            application_id=application.id,
            new_stage="Applied",
            changed_by_user_id=other.id,
        )
        db.add(history)
        db.commit()
        history_id = history.id
        other_id = other.id
    try:
        assert migration_preflight(engine)[migration.VERSION]["inconsistent_ownership"] == 1
        with pytest.raises(MigrationSafetyError, match="inconsistent_ownership"):
            upgrade_all(engine)
        with engine.connect() as connection:
            assert connection.execute(
                text(
                    "SELECT changed_by_user_id FROM application_stage_history "
                    "WHERE id = :history_id"
                ),
                {"history_id": history_id},
            ).scalar_one() == other_id
    finally:
        _cleanup()


def test_database_job_delete_preserves_application_timeline_and_history():
    with SessionLocal() as db:
        owner = _user(db, "database-delete")
        job = _job(db, "database-delete")
        application = _application_evidence(db, owner, job)
        db.commit()
        application_id = application.id
        job_id = job.id
    with engine.begin() as connection:
        connection.execute(text("DELETE FROM jobs WHERE id = :job_id"), {"job_id": job_id})
    with SessionLocal() as db:
        preserved = db.get(JobApplication, application_id)
        assert preserved is not None
        assert preserved.job_id is None
        assert db.query(ApplicationTimeline).filter_by(application_id=application_id).count() == 1
        assert db.query(ApplicationStageHistory).filter_by(application_id=application_id).count() == 1


def test_administrator_job_delete_preserves_snapshot_and_api_shape():
    with SessionLocal() as db:
        admin = _user(db, "admin-delete", Role.ADMIN)
        owner = _user(db, "candidate-delete")
        job = _job(db, "admin-delete")
        application = _application_evidence(db, owner, job)
        db.commit()
        application_id = application.id
        job_id = job.id
        result = admin_api.delete_job(job_id, admin=admin, db=db)
        assert result == {"deleted": job_id}

    with SessionLocal() as db:
        preserved = db.get(JobApplication, application_id)
        assert preserved is not None
        assert preserved.job_id is None
        assert preserved.custom_job_title == "Platform Engineer"
        assert preserved.custom_company_name == "Evidence Company"
        assert preserved.custom_location == "Chennai"
        assert preserved.custom_job_url == "https://example.test/jobs/platform"
        payload = job_application_service._serialize(preserved, db)
        assert payload["job_id"] is None
        assert payload["job_title"] == "Platform Engineer"
        assert payload["company"] == "Evidence Company"
        assert db.query(ApplicationTimeline).filter_by(application_id=application_id).count() == 1
        assert db.query(ApplicationStageHistory).filter_by(application_id=application_id).count() == 1


def test_administrator_delete_rolls_back_snapshot_and_job_on_failure():
    with SessionLocal() as db:
        admin = _user(db, "admin-rollback", Role.ADMIN)
        owner = _user(db, "candidate-rollback")
        job = _job(db, "rollback")
        application = _application_evidence(db, owner, job)
        db.commit()
        job_id = job.id
        application_id = application.id

        def fail_delete(*_args, **_kwargs):
            raise RuntimeError("synthetic delete failure")

        # Snapshot updates have already been flushed when the job delete is
        # emitted. A failure here proves that the outer rollback restores both.
        event.listen(Job, "before_delete", fail_delete, once=True)
        with pytest.raises(RuntimeError, match="synthetic delete failure"):
            admin_api.delete_job(job_id, admin=admin, db=db)

    with SessionLocal() as db:
        assert db.get(Job, job_id) is not None
        preserved = db.get(JobApplication, application_id)
        assert preserved is not None
        assert preserved.job_id == job_id
        assert preserved.custom_job_title is None


def test_concurrent_job_deletion_serializes_and_never_loses_application():
    with SessionLocal() as db:
        owner = _user(db, "candidate-concurrent")
        job = _job(db, "concurrent")
        application = _application_evidence(db, owner, job)
        db.commit()
        job_id = job.id
        application_id = application.id

    locked = Event()
    release = Event()

    def first_delete() -> bool:
        with SessionLocal() as db:
            job = lock_job_for_deletion(db, job_id)
            assert job is not None
            locked.set()
            assert release.wait(timeout=5)
            preserve_applications_before_job_deletion(db, job)
            db.delete(job)
            db.commit()
            return True

    def second_delete() -> bool:
        assert locked.wait(timeout=5)
        with SessionLocal() as db:
            job = lock_job_for_deletion(db, job_id)
            if job is None:
                return False
            preserve_applications_before_job_deletion(db, job)
            db.delete(job)
            db.commit()
            return True

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(first_delete)
        second = executor.submit(second_delete)
        assert locked.wait(timeout=5)
        release.set()
        assert sorted((first.result(timeout=5), second.result(timeout=5))) == [False, True]

    with SessionLocal() as db:
        application = db.get(JobApplication, application_id)
        assert application is not None
        assert application.job_id is None
        assert application.custom_job_title == "Platform Engineer"
        assert db.query(ApplicationTimeline).filter_by(application_id=application_id).count() == 1


def test_guarded_downgrade_blocks_after_preserved_job_deletion():
    with SessionLocal() as db:
        owner = _user(db, "downgrade")
        job = _job(db, "downgrade")
        application = _application_evidence(db, owner, job)
        preserve_applications_before_job_deletion(db, job)
        db.delete(job)
        db.commit()
        application_id = application.id

    assert downgrade_latest(engine) == catalog_migration.VERSION
    assert downgrade_latest(engine) == integrity_migration.VERSION
    assert _is_applied()
    try:
        with pytest.raises(
            MigrationSafetyError,
            match="preserved deleted-job history",
        ):
            downgrade_latest(engine)
        assert _is_applied()
        assert not any(
            item.version == integrity_migration.VERSION and item.applied
            for item in migration_status(engine)
        )
        with SessionLocal() as db:
            assert db.get(JobApplication, application_id) is not None
    finally:
        upgrade_all(engine)

    assert _is_applied()
    assert any(
        item.version == integrity_migration.VERSION and item.applied
        for item in migration_status(engine)
    )


def test_failed_upgrade_ddl_rolls_back_all_constraints():
    _downgrade()
    connection = engine.connect()
    transaction = connection.begin()
    try:
        assert not any(migration.preflight(connection).values())
        migration.upgrade(connection)
        assert inspect(connection).get_columns("job_applications")[1]["nullable"] is False
    finally:
        transaction.rollback()
        connection.close()
    columns = {item["name"]: item for item in inspect(engine).get_columns("job_applications")}
    job_fk = next(
        item
        for item in inspect(engine).get_foreign_keys("job_applications")
        if item["constrained_columns"] == ["job_id"]
    )
    assert columns["user_id"]["nullable"] is True
    assert (job_fk.get("options") or {}).get("ondelete") == "CASCADE"
