from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.db.database import SessionLocal, engine
from app.db.migrations.runner import (
    downgrade_latest,
    migration_preflight,
    migration_status,
    upgrade_all as upgrade_latest,
)
from app.db.migrations.runner_types import MigrationSafetyError
from app.db.migrations.versions import v20261213_01_job_source_provenance as migration
from app.models.job import Job, JobSource, JobSourceRecord, JobVersion
from app.models.job_application import JobApplication
from app.models.user import Role, User
from app.models.user_target import TargetSourceType, UserTarget
from app.repositories.job_repository import JobRepository
from app.services.job_service import JobService
from tests.synthetic_identity import SYNTHETIC_PASSWORD_HASH
from tests.migration_test_helpers import upgrade_provenance_history as upgrade_all


PREFIX = "r81-provenance-"


def _is_applied() -> bool:
    return any(
        item.version == migration.VERSION and item.applied
        for item in migration_status(engine)
    )


def _cleanup() -> None:
    tables = set(inspect(engine).get_table_names())
    with engine.begin() as connection:
        from tests.session_helpers import remove_default_r13_subject_states_by_email

        remove_default_r13_subject_states_by_email(connection, f"{PREFIX}%")
        connection.execute(
            text("DELETE FROM users WHERE email LIKE :prefix"),
            {"prefix": f"{PREFIX}%"},
        )
        if "job_versions" in tables:
            connection.execute(
                text(
                    "ALTER TABLE job_versions DISABLE TRIGGER "
                    "trg_job_versions_immutable"
                )
            )
            connection.execute(
                text(
                    "DELETE FROM job_versions WHERE source_record_id IN ("
                    "SELECT id FROM job_source_records "
                    "WHERE external_job_id LIKE :prefix)"
                ),
                {"prefix": f"{PREFIX}%"},
            )
            connection.execute(
                text(
                    "DELETE FROM job_source_records "
                    "WHERE external_job_id LIKE :prefix"
                ),
                {"prefix": f"{PREFIX}%"},
            )
            connection.execute(
                text(
                    "DELETE FROM job_ingestion_runs WHERE source_id IN ("
                    "SELECT id FROM job_sources WHERE source_key LIKE :prefix)"
                ),
                {"prefix": f"{PREFIX}%"},
            )
            connection.execute(
                text(
                    "ALTER TABLE job_versions ENABLE TRIGGER "
                    "trg_job_versions_immutable"
                )
            )
        connection.execute(
            text("DELETE FROM jobs WHERE greenhouse_job_id LIKE :prefix"),
            {"prefix": f"{PREFIX}%"},
        )
        if "job_sources" in tables:
            connection.execute(
                text("DELETE FROM job_sources WHERE source_key LIKE :prefix"),
                {"prefix": f"{PREFIX}%"},
            )


@pytest.fixture(autouse=True)
def restore_latest_schema():
    upgrade_all(engine)
    _cleanup()
    try:
        yield
    finally:
        _cleanup()
        upgrade_latest(engine)


def _downgrade_r81() -> None:
    _cleanup()
    if _is_applied():
        assert downgrade_latest(engine) == migration.VERSION
    assert not _is_applied()


def _job_payload(external_id: str, *, title: str = "Platform Engineer") -> dict:
    return {
        "id": external_id,
        "title": title,
        "content": "Python PostgreSQL",
        "absolute_url": f"https://jobs.example.test/{external_id}",
        "location": {"name": "Chennai"},
        "departments": [{"name": "Engineering"}],
    }


def _user(db, suffix: str) -> User:
    row = User(
        full_name="R8.1 Synthetic",
        email=f"{PREFIX}{suffix}-{uuid4().hex}@example.test",
        password_hash=SYNTHETIC_PASSWORD_HASH,
        role=Role.USER,
        is_active=True,
    )
    db.add(row)
    db.flush()
    return row


def test_populated_upgrade_preserves_ids_ownership_and_backfills_history():
    _downgrade_r81()
    external_id = f"{PREFIX}legacy-{uuid4().hex}"
    with SessionLocal() as db:
        owner = _user(db, "owner")
        job = Job(
            greenhouse_job_id=external_id,
            title="Legacy Platform Engineer",
            company="Legacy Company",
            location="Chennai",
            description="Python",
            url="https://jobs.example.test/legacy",
        )
        db.add(job)
        db.flush()
        application = JobApplication(
            user_id=owner.id,
            job_id=job.id,
            source_type="scraped",
            status="Applied",
        )
        target = UserTarget(
            user_id=owner.id,
            source_type=TargetSourceType.SCRAPED,
            job_id=job.id,
            company=job.company,
            role_title=job.title,
            location=job.location,
            job_description=job.description,
            match_percentage=50,
            matched_skills=["Python"],
            missing_skills=["PostgreSQL"],
            is_active=True,
        )
        db.add_all([application, target])
        db.commit()
        ids = owner.id, job.id, application.id, target.id

    assert upgrade_all(engine) == [migration.VERSION]
    with SessionLocal() as db:
        owner = db.get(User, ids[0])
        job = db.get(Job, ids[1])
        application = db.get(JobApplication, ids[2])
        target = db.get(UserTarget, ids[3])
        record = db.query(JobSourceRecord).filter_by(job_id=job.id).one()
        version = db.query(JobVersion).filter_by(source_record_id=record.id).one()
        assert owner is not None and job is not None
        assert application.user_id == owner.id and application.job_id == job.id
        assert target.user_id == owner.id and target.job_id == job.id
        assert record.external_job_id == external_id
        assert record.is_legacy_backfill is True
        assert version.job_id == job.id
        assert version.snapshot["title"] == "Legacy Platform Engineer"
        assert version.is_legacy_backfill is True


def test_preflight_rejects_noncanonical_legacy_identity_without_partial_schema():
    _downgrade_r81()
    external_id = f" {PREFIX}ambiguous-{uuid4().hex} "
    try:
        with SessionLocal() as db:
            db.add(
                Job(
                    greenhouse_job_id=external_id,
                    title="Ambiguous",
                    company="Example",
                    location="Remote",
                    description="",
                    url="",
                )
            )
            db.commit()
        assessment = migration_preflight(engine)[migration.VERSION]
        assert assessment["invalid_legacy_rows"] == 1
        with pytest.raises(MigrationSafetyError, match="invalid_legacy_rows"):
            upgrade_all(engine)
        assert not _is_applied()
        assert "job_sources" not in inspect(engine).get_table_names()
    finally:
        with engine.begin() as connection:
            connection.execute(
                text("DELETE FROM jobs WHERE greenhouse_job_id = :identity"),
                {"identity": external_id},
            )
        upgrade_all(engine)


def test_namespaced_external_identity_does_not_merge_different_sources():
    external_id = f"{PREFIX}shared-{uuid4().hex}"
    second_key = f"{PREFIX}source-{uuid4().hex}"
    with SessionLocal() as db:
        db.add(
            JobSource(
                source_key=second_key,
                display_name="Offline Test Source",
                adapter_kind="offline_test",
                allowed_host="jobs.example.test",
                attribution_url="https://jobs.example.test/",
                authorization_status="TEST_APPROVED",
                enabled=True,
            )
        )
        db.commit()
        service = JobService(JobRepository(db))
        cache: dict = {}
        assert service.save_job(_job_payload(external_id), "Company A", cache) == "created"
        assert service.save_job(
            _job_payload(external_id),
            "Company B",
            cache,
            source_key=second_key,
        ) == "created"
        db.commit()
        records = (
            db.query(JobSourceRecord)
            .filter(JobSourceRecord.external_job_id == external_id)
            .all()
        )
        assert len(records) == 2
        assert len({item.source_id for item in records}) == 2
        assert len({item.job_id for item in records}) == 2


def test_ingestion_is_idempotent_and_material_changes_append_immutable_version():
    external_id = f"{PREFIX}versions-{uuid4().hex}"
    with SessionLocal() as db:
        service = JobService(JobRepository(db))
        cache: dict = {}
        assert service.save_job(_job_payload(external_id), "Example", cache) == "created"
        assert service.save_job(_job_payload(external_id), "Example", cache) == "skipped"
        assert service.save_job(
            _job_payload(external_id, title="Senior Platform Engineer"),
            "Example",
            cache,
        ) == "updated"
        db.commit()
        record = db.query(JobSourceRecord).filter_by(external_job_id=external_id).one()
        versions = (
            db.query(JobVersion)
            .filter_by(source_record_id=record.id)
            .order_by(JobVersion.version_number)
            .all()
        )
        assert [item.version_number for item in versions] == [1, 2]
        assert [item.snapshot["title"] for item in versions] == [
            "Platform Engineer",
            "Senior Platform Engineer",
        ]
        version_id = versions[0].id

    with engine.begin() as connection:
        with pytest.raises(DBAPIError, match="immutable"):
            connection.execute(
                text("UPDATE job_versions SET version_number = 99 WHERE id = :id"),
                {"id": version_id},
            )


def test_database_rejects_duplicate_source_identity():
    external_id = f"{PREFIX}duplicate-{uuid4().hex}"
    with SessionLocal() as db:
        source = db.query(JobSource).filter_by(source_key="greenhouse").one()
        first = Job(
            greenhouse_job_id=external_id,
            title="First",
            company="Example",
            location="Remote",
            description="",
            url="",
        )
        second = Job(
            greenhouse_job_id=external_id,
            title="Second",
            company="Example",
            location="Remote",
            description="",
            url="",
        )
        db.add_all([first, second])
        db.flush()
        values = dict(
            source_id=source.id,
            external_job_id=external_id,
            canonical_url=None,
            payload_hash="0" * 64,
            source_status="ACTIVE",
            first_seen_at=first.created_at,
            last_seen_at=first.created_at,
            is_legacy_backfill=False,
            created_at=first.created_at,
            updated_at=first.created_at,
        )
        db.add(JobSourceRecord(job_id=first.id, **values))
        db.flush()
        db.add(JobSourceRecord(job_id=second.id, **values))
        with pytest.raises(IntegrityError):
            db.flush()
        db.rollback()


def test_concurrent_same_source_ingestion_selects_one_canonical_job():
    external_id = f"{PREFIX}concurrent-{uuid4().hex}"
    barrier = Barrier(2)

    def ingest() -> str:
        with SessionLocal() as db:
            service = JobService(JobRepository(db))
            barrier.wait(timeout=10)
            result = service.save_job(_job_payload(external_id), "Concurrent", {})
            db.commit()
            return result

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: ingest(), range(2)))

    assert "created" in results
    with SessionLocal() as db:
        records = db.query(JobSourceRecord).filter_by(external_job_id=external_id).all()
        assert len(records) == 1
        assert records[0].job_id is not None
        assert db.query(Job).filter_by(greenhouse_job_id=external_id).count() == 1
        assert db.query(JobVersion).filter_by(source_record_id=records[0].id).count() == 1


def test_guarded_downgrade_refuses_new_provenance_evidence():
    external_id = f"{PREFIX}downgrade-{uuid4().hex}"
    with SessionLocal() as db:
        service = JobService(JobRepository(db))
        assert service.save_job(_job_payload(external_id), "Example", {}) == "created"
        db.commit()
    with pytest.raises(MigrationSafetyError, match="provenance or version history"):
        downgrade_latest(engine)
    assert _is_applied()
