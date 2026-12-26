import httpx
import pytest
from datetime import UTC, datetime
from types import SimpleNamespace
from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

# Register relationship targets used by Job before configuring the test mapper.
import app.models.job_application  # noqa: F401
from app.clients.greenhouse_client import GreenhouseBoardUnavailableError, GreenhouseClient
from app.db import init_db
from app.models.job import Job, JobIngestionRun, JobSkill, JobSource, JobSourceRecord, JobVersion
from app.models.unknown_skill import UnknownSkill
from app.repositories.job_repository import JobRepository
from app.services.job_service import JobService, normalize_job_url
from app.services.technical_skills_engine import TechnicalSkillsEngine
from app.services.semantic_skill_matcher import SemanticSkillMatcher
from app.services.job_sync_service import JobSyncService


def _create_job_provenance_schema(engine) -> None:
    Job.__table__.create(engine)
    JobSource.__table__.create(engine)
    JobIngestionRun.__table__.create(engine)
    JobSourceRecord.__table__.create(engine)
    JobVersion.__table__.create(engine)
    with Session(engine) as db:
        db.add(
            JobSource(
                source_key="greenhouse",
                display_name="Greenhouse Job Board",
                adapter_kind="greenhouse",
                allowed_host="boards-api.greenhouse.io",
                attribution_url="https://www.greenhouse.com/",
                authorization_status="LEGACY_APPROVED",
                enabled=True,
            )
        )
        db.commit()


def test_normalize_job_url_removes_only_tracking_parameters():
    assert normalize_job_url("https://Jobs.Example.com/role?utm_source=x&location=india#apply") == "https://jobs.example.com/role?location=india"


def test_repeated_provider_job_is_updated_not_duplicated():
    engine = create_engine("sqlite://")
    _create_job_provenance_schema(engine)
    with Session(engine) as db:
        service = JobService(JobRepository(db))
        existing = {}
        first = {"id": 42, "title": "Backend Engineer", "content": "Python", "absolute_url": "https://example.com/42?utm_source=test", "location": {"name": "Remote"}}
        second = {**first, "title": "Senior Backend Engineer"}
        assert service.save_job(first, "Example", existing) == "created"
        assert service.save_job(second, "Example", existing) == "updated"
        db.commit()
        assert db.query(Job).count() == 1
        assert db.query(Job).one().title == "Senior Backend Engineer"


def test_similar_titles_from_different_companies_use_distinct_fallback_identities():
    engine = create_engine("sqlite://")
    _create_job_provenance_schema(engine)
    with Session(engine) as db:
        service = JobService(JobRepository(db))
        existing = {}
        payload = {"title": "Software Engineer", "content": "", "absolute_url": "https://jobs.example.com/role", "location": {"name": "Remote"}}
        assert service.save_job(payload, "Company A", existing) == "created"
        assert service.save_job(payload, "Company B", existing) == "created"
        assert len(existing) == 2


def test_html_aliases_multiword_skills_and_more_than_ten_skills_are_recognized():
    skills = TechnicalSkillsEngine().extract("""
        <p>Required: Python, FastAPI, PostgreSQL, PySpark, CI/CD, Amazon S3, GitHub Actions,</p>
        <ul><li>data modeling</li><li>data quality</li><li>machine learning</li><li>continuous integration</li><li>Docker</li></ul>
    """)
    assert {"PostgreSQL", "Apache Spark", "Continuous Integration", "Amazon S3", "GitHub Actions", "Data Modeling", "Data Quality", "Machine Learning"} <= set(skills)
    assert len(skills) > 10
    assert "R" not in TechnicalSkillsEngine().extract("ordinary requirements are reviewed regularly")


def test_unknown_skill_is_recorded_for_review_but_not_used_before_approval():
    engine = create_engine("sqlite://")
    UnknownSkill.__table__.create(engine)
    catalog = TechnicalSkillsEngine()
    with Session(engine) as db:
        assert "AcmeDB" not in catalog.extract("Skills: AcmeDB, Python", db=db, source="resume")
        db.commit()
        candidate = db.query(UnknownSkill).filter_by(normalized_name="acmedb").one()
        assert candidate.status == "pending"
        candidate.status = "approved"
        db.commit()
        assert "AcmeDB" in catalog.extract("Experience with AcmeDB", db=db, source="job")


def test_skill_schema_guard_is_read_only_and_requires_migration_ready_tables(monkeypatch):
    engine = create_engine("sqlite://")
    Job.__table__.create(engine)
    with Session(engine) as db:
        db.add(Job(greenhouse_job_id="existing", title="Existing", company="Example", location="Remote", description="", url=""))
        db.commit()

    monkeypatch.setattr(init_db, "engine", engine)
    with pytest.raises(
        init_db.MigrationSafetyError,
        match="job_skills, job_source_records, job_sources, job_versions, unknown_skills",
    ):
        init_db.ensure_skill_tables()

    UnknownSkill.__table__.create(engine)
    JobSkill.__table__.create(engine)
    JobSource.__table__.create(engine)
    JobSourceRecord.__table__.create(engine)
    JobVersion.__table__.create(engine)
    init_db.ensure_skill_tables()

    names = set(inspect(engine).get_table_names())
    assert {"jobs", "job_skills", "unknown_skills"} <= names
    with Session(engine) as db:
        job = db.query(Job).filter_by(greenhouse_job_id="existing").one()
        # Directly exercise the idempotent association persistence used by sync.
        from app.services.job_fetch_service import JobFetchService
        fetcher = JobFetchService(db)
        try:
            assert fetcher._store_skills(job, ["Python", "Python"]) == 1
            db.commit()
        finally:
            fetcher.close()
        assert db.query(JobSkill).filter_by(job_id=job.id, skill_name="Python").count() == 1


def test_duplicate_insert_savepoint_does_not_poison_later_work():
    engine = create_engine("sqlite://")
    _create_job_provenance_schema(engine)
    with Session(engine) as db:
        repository = JobRepository(db)
        source = repository.get_source("greenhouse")
        assert source is not None

        def identity_rows(external_id: str, title: str):
            observed_at = datetime.now(UTC)
            job = Job(
                greenhouse_job_id=external_id,
                title=title,
                company="Example",
                location="Remote",
                description="",
                url="",
            )
            record = JobSourceRecord(
                source_id=source.id,
                external_job_id=external_id,
                job=job,
                payload_hash="0" * 64,
                source_status="ACTIVE",
                first_seen_at=observed_at,
                last_seen_at=observed_at,
                is_legacy_backfill=False,
                created_at=observed_at,
                updated_at=observed_at,
            )
            return job, record

        repository.add_idempotently(*identity_rows("one", "One"))
        with pytest.raises(IntegrityError):
            repository.add_idempotently(*identity_rows("one", "Duplicate"))
        repository.add_idempotently(*identity_rows("two", "Two"))
        db.commit()
        assert db.query(Job).count() == 2
        assert db.query(JobSourceRecord).count() == 2


def test_greenhouse_404_is_classified_without_a_network_retry():
    class NotFoundTransport:
        def get(self, _: str):
            return httpx.Response(404, request=httpx.Request("GET", "https://example.test"))

        def close(self):
            pass

    client = GreenhouseClient()
    client.client = NotFoundTransport()
    with pytest.raises(GreenhouseBoardUnavailableError) as error:
        client.fetch_jobs("missing-board")
    assert "missing-board" not in str(error.value)


def test_keyword_matching_remains_available_when_semantic_dependency_is_missing():
    matcher = SemanticSkillMatcher()
    matcher._available = False
    assert matcher.find_semantic_matches(["Python"], ["Python", "Docker"]) == ([], ["Python", "Docker"])


def test_one_failed_company_rolls_back_and_the_next_company_is_processed(monkeypatch):
    engine = create_engine("sqlite://")
    _create_job_provenance_schema(engine)
    with Session(engine) as db:
        service = JobSyncService(db)
        companies = [SimpleNamespace(name="Broken", last_scraped_at=None), SimpleNamespace(name="Healthy", last_scraped_at=None)]
        monkeypatch.setattr("app.services.job_sync_service.ensure_skill_tables", lambda: None)
        monkeypatch.setattr(service.company_service, "get_all_active_companies", lambda: companies)
        calls = []

        def fetch(company, _existing):
            calls.append(company.name)
            if company.name == "Broken":
                raise RuntimeError("database write failed")
            return {"created": 0, "updated": 0, "skipped": 0, "job_ids": set()}

        monkeypatch.setattr(service.job_fetch_service, "fetch_jobs", fetch)
        result = service.sync_all_jobs()
        assert calls == ["Broken", "Healthy"]
        assert result["failed_companies"] == 1
        assert companies[1].last_scraped_at is not None
