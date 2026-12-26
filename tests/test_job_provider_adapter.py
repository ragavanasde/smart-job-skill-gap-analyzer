from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

# Register the relationship target before configuring the Job mapper.
import app.models.job_application  # noqa: F401
from app.clients.greenhouse_client import GreenhouseClient
from app.core.config import settings
from app.models.job import (
    Job,
    JobIngestionRun,
    JobSkill,
    JobSource,
    JobSourceRecord,
    JobVersion,
)
from app.services.job_fetch_service import JobFetchService
from app.services.job_provider import (
    GreenhouseJobAdapter,
    JobProviderBatch,
    JobProviderConfigurationError,
    JobProviderError,
    JobProviderPayloadError,
    NormalizedJobObservation,
    weak_job_fingerprint,
)
from app.services.job_sync_service import JobSyncService


class FakeGreenhouseClient:
    def __init__(self, payload):
        self.payload = payload
        self.closed = False

    def fetch_jobs(self, _board_token: str):
        return self.payload

    def close(self):
        self.closed = True


def _source(**overrides):
    values = {
        "source_key": "greenhouse",
        "adapter_kind": "greenhouse",
        "allowed_host": "boards-api.greenhouse.io",
        "attribution_url": "https://www.greenhouse.com/",
        "authorization_status": "LEGACY_APPROVED",
        "enabled": True,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _company(**overrides):
    values = {
        "name": "Example Company",
        "greenhouse_token": "example-board",
        "career_url": "https://careers.example.test/jobs",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _raw_job(**overrides):
    values = {
        "id": 42,
        "title": "  Platform   Engineer ",
        "content": "Python and PostgreSQL",
        "absolute_url": (
            "https://boards.greenhouse.io/example/jobs/42"
            "?utm_source=campaign&location=india#apply"
        ),
        "location": {"name": " Remote "},
        "departments": [{"name": "Engineering"}],
        "metadata": [{"name": "Employment Type", "value": "Full-time"}],
        "first_published": "2026-12-01T10:00:00Z",
        "updated_at": "2026-12-02T10:00:00Z",
    }
    values.update(overrides)
    return values


def test_greenhouse_adapter_normalizes_and_deduplicates_exact_observations():
    raw = _raw_job()
    adapter = GreenhouseJobAdapter(FakeGreenhouseClient({"jobs": [raw, raw.copy()]}))

    batch = adapter.fetch(_company(), _source())

    assert batch.source_key == "greenhouse"
    assert batch.is_complete is True and batch.next_cursor is None
    assert batch.attribution_url == "https://www.greenhouse.com/"
    assert len(batch.observations) == 1
    observation = batch.observations[0]
    assert observation.external_job_id == "42"
    assert observation.title == "Platform Engineer"
    assert observation.location == "Remote"
    assert observation.canonical_url == (
        "https://boards.greenhouse.io/example/jobs/42?location=india"
    )
    assert observation.source_posted_at == datetime(2026, 12, 1, 10, tzinfo=UTC)
    assert observation.source_updated_at == datetime(2026, 12, 2, 10, tzinfo=UTC)


@pytest.mark.parametrize(
    "url",
    [
        "http://boards.greenhouse.io/example/jobs/42",
        "https://evil.example/jobs/42",
        "https://user:secret@boards.greenhouse.io/example/jobs/42",
        "https://boards.greenhouse.io/example/jobs/42?access_token=secret",
        "javascript:alert(1)",
    ],
)
def test_greenhouse_adapter_rejects_unsafe_or_unapproved_job_urls(url):
    adapter = GreenhouseJobAdapter(
        FakeGreenhouseClient({"jobs": [_raw_job(absolute_url=url)]})
    )
    with pytest.raises(JobProviderPayloadError, match="job URL is invalid"):
        adapter.fetch(_company(), _source())


def test_adapter_rejects_secret_bearing_attribution_and_conflicting_identities():
    adapter = GreenhouseJobAdapter(FakeGreenhouseClient({"jobs": [_raw_job()]}))
    with pytest.raises(JobProviderConfigurationError, match="attribution"):
        adapter.fetch(
            _company(),
            _source(attribution_url="https://www.greenhouse.com/?token=secret"),
        )

    adapter = GreenhouseJobAdapter(
        FakeGreenhouseClient(
            {"jobs": [_raw_job(), _raw_job(title="Different role")]}
        )
    )
    with pytest.raises(JobProviderPayloadError, match="conflicting source identities"):
        adapter.fetch(_company(), _source())


def test_adapter_rejects_malformed_oversized_and_unapproved_source_data():
    with pytest.raises(JobProviderPayloadError, match="malformed"):
        GreenhouseJobAdapter(FakeGreenhouseClient([])).fetch(_company(), _source())
    with pytest.raises(JobProviderPayloadError, match="description"):
        GreenhouseJobAdapter(
            FakeGreenhouseClient({"jobs": [_raw_job(content="x" * 500_001)]})
        ).fetch(_company(), _source())
    with pytest.raises(JobProviderConfigurationError, match="unavailable"):
        GreenhouseJobAdapter(FakeGreenhouseClient({"jobs": []})).fetch(
            _company(), _source(enabled=False)
        )


def test_adapter_is_fail_closed_for_unapproved_production_activation(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    adapter = GreenhouseJobAdapter(FakeGreenhouseClient({"jobs": [_raw_job()]}))

    with pytest.raises(
        JobProviderConfigurationError,
        match="not approved for production",
    ):
        adapter.fetch(_company(), _source())


@pytest.mark.parametrize("status", [302, 500])
def test_greenhouse_client_classifies_failures_without_leaking_board_token(status):
    token = "synthetic-secret-board"

    class Transport:
        def get(self, url: str):
            return httpx.Response(
                status,
                request=httpx.Request("GET", url),
                headers={"location": "https://evil.example/redirect"},
            )

        def close(self):
            pass

    client = GreenhouseClient()
    client.client = Transport()
    with pytest.raises(JobProviderError) as error:
        client.fetch_jobs(token)
    assert token not in str(error.value)
    assert error.value.code in {"provider_redirect", "provider_http_error"}
    assert error.value.retryable is (status == 500)


class FakeAdapter:
    def __init__(self, source_key: str, observations: tuple[NormalizedJobObservation, ...]):
        self.source_key = source_key
        self.observations = observations

    def fetch(self, company, source):
        return JobProviderBatch(
            source_key=self.source_key,
            scope_key=company.name,
            attribution_url=source.attribution_url,
            observations=self.observations,
            is_complete=True,
        )

    def close(self):
        pass


def _observation(source_key: str, external_id: str) -> NormalizedJobObservation:
    company = "Same Company"
    title = "Same Title"
    location = "Remote"
    return NormalizedJobObservation(
        source_key=source_key,
        external_job_id=external_id,
        title=title,
        company=company,
        location=location,
        department="Engineering",
        employment_type="Full-time",
        description="Python",
        canonical_url=f"https://jobs.example.test/{source_key}/{external_id}",
        source_posted_at=None,
        source_updated_at=None,
        weak_fingerprint=weak_job_fingerprint(
            company=company, title=title, location=location
        ),
    )


def _job_engine():
    engine = create_engine("sqlite://")
    Job.__table__.create(engine)
    JobSkill.__table__.create(engine)
    JobSource.__table__.create(engine)
    JobIngestionRun.__table__.create(engine)
    JobSourceRecord.__table__.create(engine)
    JobVersion.__table__.create(engine)
    return engine


def _db_source(source_key: str) -> JobSource:
    return JobSource(
        source_key=source_key,
        display_name=f"{source_key} jobs",
        adapter_kind=source_key,
        allowed_host="jobs.example.test",
        attribution_url="https://jobs.example.test/",
        authorization_status="TEST_APPROVED",
        enabled=True,
    )


def test_source_scoped_idempotency_and_weak_cross_source_matches_never_merge():
    engine = _job_engine()
    with Session(engine) as db:
        db.add_all([_db_source("source-a"), _db_source("source-b")])
        db.commit()
        cache = {}
        first = JobFetchService(
            db, FakeAdapter("source-a", (_observation("source-a", "shared"),))
        )
        second = JobFetchService(
            db, FakeAdapter("source-b", (_observation("source-b", "shared"),))
        )
        first.skill_extractor.extract_skills = lambda *_args, **_kwargs: []
        second.skill_extractor.extract_skills = lambda *_args, **_kwargs: []

        mismatched = JobFetchService(
            db, FakeAdapter("source-a", (_observation("source-b", "rejected"),))
        )
        with pytest.raises(JobProviderPayloadError, match="mismatched source"):
            mismatched.fetch_jobs(_company(), cache)
        assert first.fetch_jobs(_company(), cache)["created"] == 1
        repeated = first.fetch_jobs(_company(), cache)
        assert repeated["skipped"] == 1
        cross_source = second.fetch_jobs(_company(), cache)
        assert cross_source["created"] == 1
        assert cross_source["duplicate_candidates"] == 1
        db.commit()

        assert db.query(Job).count() == 2
        assert db.query(JobSourceRecord).count() == 2
        assert {
            row.source_id for row in db.query(JobSourceRecord).all()
        } == {row.id for row in db.query(JobSource).all()}
    engine.dispose()


def test_incomplete_provider_batch_does_not_deactivate_historical_jobs(monkeypatch):
    engine = _job_engine()
    with Session(engine) as db:
        db.add(_db_source("greenhouse"))
        historical = Job(
            greenhouse_job_id="historical",
            title="Historical",
            company="Example Company",
            location="Remote",
            description="",
            url="",
        )
        db.add(historical)
        db.commit()
        service = JobSyncService(db)
        company = SimpleNamespace(name="Example Company", last_scraped_at=None)
        monkeypatch.setattr(
            "app.services.job_sync_service.ensure_skill_tables", lambda: None
        )
        monkeypatch.setattr(
            service.company_service, "get_all_active_companies", lambda: [company]
        )
        monkeypatch.setattr(
            service.job_fetch_service,
            "fetch_jobs",
            lambda *_args: {
                "created": 0,
                "updated": 0,
                "skipped": 0,
                "duplicate_candidates": 0,
                "job_ids": set(),
                "is_complete": False,
            },
        )

        result = service.sync_all_jobs()

        assert result["failed_companies"] == 0
        assert result["inactive_jobs"] == 0
        assert historical.status.value == "ACTIVE"
    engine.dispose()


def test_provider_failure_is_redacted_and_does_not_poison_later_company(
    monkeypatch, caplog
):
    engine = _job_engine()
    with Session(engine) as db:
        db.add(_db_source("greenhouse"))
        db.commit()
        service = JobSyncService(db)
        companies = [
            SimpleNamespace(name="Broken\nCompany", last_scraped_at=None),
            SimpleNamespace(name="Healthy", last_scraped_at=None),
        ]
        monkeypatch.setattr(
            "app.services.job_sync_service.ensure_skill_tables", lambda: None
        )
        monkeypatch.setattr(
            service.company_service, "get_all_active_companies", lambda: companies
        )
        calls = []

        def fetch(company, _existing):
            calls.append(company.name)
            if company.name.startswith("Broken"):
                raise JobProviderError(
                    "provider_timeout",
                    "synthetic-secret-must-not-be-logged",
                    retryable=True,
                )
            return {
                "created": 0,
                "updated": 0,
                "skipped": 0,
                "duplicate_candidates": 0,
                "job_ids": set(),
                "is_complete": True,
            }

        monkeypatch.setattr(service.job_fetch_service, "fetch_jobs", fetch)
        result = service.sync_all_jobs()

        assert calls == ["Broken\nCompany", "Healthy"]
        assert result["failed_companies"] == 1
        assert companies[1].last_scraped_at is not None
        assert "synthetic-secret-must-not-be-logged" not in caplog.text
        assert "Broken\nCompany" not in caplog.text
        assert "code=provider_timeout" in caplog.text
    engine.dispose()
