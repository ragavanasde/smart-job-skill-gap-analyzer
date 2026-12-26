from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import app.models.job_application  # noqa: F401
from app.api.job_api import _job_response
from app.models.job import (
    Job,
    JobIngestionRun,
    JobSource,
    JobSourceRecord,
    JobVersion,
)
from app.repositories.job_repository import JobRepository
from app.services.job_fetch_service import JobFetchService
from app.services.job_provider import (
    JobProviderBatch,
    JobProviderPayloadError,
    NormalizedJobObservation,
    weak_job_fingerprint,
)
from app.services.job_service import JobService
from app.services.job_sync_service import JobSyncService


BASE = datetime(2026, 12, 14, 9, tzinfo=UTC)


def _engine():
    engine = create_engine("sqlite://")
    Job.__table__.create(engine)
    JobSource.__table__.create(engine)
    JobIngestionRun.__table__.create(engine)
    JobSourceRecord.__table__.create(engine)
    JobVersion.__table__.create(engine)
    return engine


def _source() -> JobSource:
    return JobSource(
        source_key="synthetic",
        display_name="Synthetic Provider",
        adapter_kind="synthetic",
        allowed_host="jobs.example.test",
        attribution_url="https://jobs.example.test/",
        authorization_status="TEST_APPROVED",
        enabled=True,
    )


def _observation(
    *,
    status: str = "ACTIVE",
    updated_minute: int = 1,
    title: str = "Platform Engineer",
) -> NormalizedJobObservation:
    return NormalizedJobObservation(
        source_key="synthetic",
        external_job_id="job-1",
        title=title,
        company="Example Company",
        location="Remote",
        department="Engineering",
        employment_type="Full-time",
        description="Python and PostgreSQL",
        canonical_url="https://jobs.example.test/job-1",
        source_posted_at=BASE,
        source_updated_at=BASE + timedelta(minutes=updated_minute),
        weak_fingerprint=weak_job_fingerprint(
            company="Example Company",
            title=title,
            location="Remote",
        ),
        source_status=status,
    )


class SyntheticAdapter:
    source_key = "synthetic"

    def __init__(self, batch: JobProviderBatch | Exception):
        self.batch = batch

    def fetch(self, _company, _source):
        if isinstance(self.batch, Exception):
            raise self.batch
        return self.batch

    def close(self):
        pass


class Clock:
    def __init__(self, *values: datetime):
        self.values = iter(values)

    def __call__(self) -> datetime:
        return next(self.values)


def _batch(*observations, complete: bool) -> JobProviderBatch:
    return JobProviderBatch(
        source_key="synthetic",
        scope_key="Example Company",
        attribution_url="https://jobs.example.test/",
        observations=tuple(observations),
        is_complete=complete,
        next_cursor=None if complete else "next-page",
    )


def test_versions_freshness_explicit_lifecycle_and_safe_reactivation():
    engine = _engine()
    with Session(engine) as db:
        db.add(_source())
        db.commit()
        service = JobService(JobRepository(db))
        cache = {}

        assert service.save_observation(
            _observation(), cache, observed_at=BASE + timedelta(minutes=2)
        ) == "created"
        job_id = db.query(Job).one().id
        assert service.save_observation(
            _observation(), cache, observed_at=BASE + timedelta(minutes=3)
        ) == "skipped"
        assert db.query(JobVersion).count() == 1
        assert db.query(JobSourceRecord).one().last_seen_at == (
            BASE + timedelta(minutes=3)
        ).replace(tzinfo=None)

        assert service.save_observation(
            _observation(title="Senior Platform Engineer", updated_minute=4),
            cache,
            observed_at=BASE + timedelta(minutes=4),
        ) == "updated"
        for minute, status in enumerate(
            ("CLOSED", "ACTIVE", "EXPIRED", "ACTIVE", "REMOVED", "ACTIVE"),
            start=5,
        ):
            assert service.save_observation(
                _observation(
                    status=status,
                    updated_minute=minute,
                    title="Senior Platform Engineer",
                ),
                cache,
                observed_at=BASE + timedelta(minutes=minute),
            ) == "updated"

        record = db.query(JobSourceRecord).one()
        job = db.query(Job).one()
        assert job.id == job_id
        assert job.status.value == "ACTIVE"
        assert job.inactive_at is None
        assert record.source_status == "ACTIVE"
        assert record.removed_at is None
        assert db.query(JobVersion).count() == 8
        assert [row.snapshot["source_status"] for row in db.query(JobVersion).order_by(JobVersion.version_number)] == [
            "ACTIVE", "ACTIVE", "CLOSED", "ACTIVE", "EXPIRED", "ACTIVE", "REMOVED", "ACTIVE"
        ]
    engine.dispose()


def test_stale_observation_and_older_complete_run_cannot_regress_newer_evidence():
    engine = _engine()
    with Session(engine) as db:
        source = _source()
        db.add(source)
        db.commit()
        repository = JobRepository(db)
        service = JobService(repository)
        cache = {}
        service.save_observation(
            _observation(title="New title", updated_minute=10),
            cache,
            observed_at=BASE + timedelta(minutes=10),
        )
        assert service.save_observation(
            _observation(status="CLOSED", title="Old title", updated_minute=5),
            cache,
            observed_at=BASE + timedelta(minutes=11),
        ) == "stale"
        assert db.query(Job).one().title == "New title"
        assert db.query(Job).one().status.value == "ACTIVE"

        assert service.mark_absent_removed(
            source_id=source.id,
            company="Example Company",
            observed_external_ids=set(),
            run_started_at=BASE + timedelta(minutes=9),
            completed_at=BASE + timedelta(minutes=12),
        ) == 0
        assert db.query(JobSourceRecord).one().source_status == "ACTIVE"
        assert db.query(JobVersion).count() == 1
    engine.dispose()


def test_complete_incomplete_and_failed_runs_have_atomic_lifecycle_evidence(monkeypatch):
    engine = _engine()
    with Session(engine) as db:
        source = _source()
        db.add(source)
        db.commit()
        JobService(JobRepository(db)).save_observation(
            _observation(), {}, observed_at=BASE + timedelta(minutes=2)
        )
        db.commit()
        company = SimpleNamespace(name="Example Company", last_scraped_at=None)
        monkeypatch.setattr(
            "app.services.job_sync_service.ensure_skill_tables", lambda: None
        )

        def run(batch, *clock_values):
            clock = Clock(*clock_values)
            service = JobSyncService(db, clock=clock)
            service.job_fetch_service.close()
            service.job_fetch_service = JobFetchService(
                db, SyntheticAdapter(batch), clock=clock
            )
            monkeypatch.setattr(
                service.company_service,
                "get_all_active_companies",
                lambda: [company],
            )
            return service.sync_all_jobs()

        incomplete = run(
            _batch(complete=False),
            BASE + timedelta(minutes=3),
            BASE + timedelta(minutes=4),
            BASE + timedelta(minutes=5),
            BASE + timedelta(minutes=6),
        )
        assert incomplete["inactive_jobs"] == 0
        assert db.query(Job).one().status.value == "ACTIVE"
        first_run = db.query(JobIngestionRun).order_by(JobIngestionRun.id).first()
        assert first_run.status == "COMPLETED" and first_run.is_complete is False

        failure = run(
            JobProviderPayloadError("malformed_payload", "Malformed provider response"),
            BASE + timedelta(minutes=7),
            BASE + timedelta(minutes=8),
            BASE + timedelta(minutes=9),
        )
        assert failure["failed_companies"] == 1
        assert db.query(Job).one().status.value == "ACTIVE"
        failed_run = db.query(JobIngestionRun).order_by(JobIngestionRun.id.desc()).first()
        assert failed_run.status == "FAILED" and failed_run.is_complete is False

        complete = run(
            _batch(complete=True),
            BASE + timedelta(minutes=10),
            BASE + timedelta(minutes=11),
            BASE + timedelta(minutes=12),
            BASE + timedelta(minutes=13),
        )
        assert complete["inactive_jobs"] == 1
        assert db.query(Job).one().status.value == "INACTIVE"
        final_run = db.query(JobIngestionRun).order_by(JobIngestionRun.id.desc()).first()
        assert final_run.status == "COMPLETED" and final_run.is_complete is True
        assert final_run.observed_count == 0
    engine.dispose()


def test_candidate_response_distinguishes_provider_and_ingestion_timestamps():
    engine = _engine()
    with Session(engine) as db:
        db.add(_source())
        db.commit()
        JobService(JobRepository(db)).save_observation(
            _observation(), {}, observed_at=BASE + timedelta(minutes=2)
        )
        db.commit()
        job = db.query(Job).one()
        response = _job_response(
            job,
            {"match_percentage": 0, "matched_skills": [], "missing_skills": []},
        )
        assert response["posted_date"] == BASE.replace(tzinfo=None)
        assert response["ingested_at"] == job.created_at
        assert response["last_seen_at"] == (BASE + timedelta(minutes=2)).replace(tzinfo=None)
        assert response["source_status"] == "ACTIVE"
        assert response["source"] == {
            "key": "synthetic",
            "name": "Synthetic Provider",
            "attribution_url": "https://jobs.example.test/",
        }
    engine.dispose()
