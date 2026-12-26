from __future__ import annotations

import ast
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import app.models.job_application  # noqa: F401
from app.api.job_api import _job_response
from app.models.job import Job, JobSource, JobSourceRecord
from app.services.job_application_service import JobApplicationService
from app.services.job_match_service import JobMatchService
from app.services.target_service import TargetService


ROOT = Path(__file__).resolve().parents[1]


def _expected_migrations(path: Path) -> tuple[str, ...]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    assignment = next(
        node
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id == "EXPECTED_MIGRATIONS"
            for target in node.targets
        )
    )
    return ast.literal_eval(assignment.value)


def test_legacy_greenhouse_response_preserves_fields_and_adds_safe_provenance():
    engine = create_engine("sqlite://")
    Job.__table__.create(engine)
    JobSource.__table__.create(engine)
    JobSourceRecord.__table__.create(engine)
    observed_at = datetime(2026, 12, 14, 10, tzinfo=UTC)
    with Session(engine) as db:
        source = JobSource(
            source_key="greenhouse",
            display_name="Greenhouse Job Board",
            adapter_kind="greenhouse",
            allowed_host="boards-api.greenhouse.io",
            attribution_url="https://www.greenhouse.com/",
            authorization_status="LEGACY_APPROVED",
            enabled=True,
        )
        job = Job(
            greenhouse_job_id="legacy-1",
            title="Legacy Engineer",
            company="Legacy Company",
            location="Remote",
            department="Engineering",
            employment_type="Full-time",
            description="Python",
            url="https://boards.greenhouse.io/legacy/jobs/1",
            created_at=observed_at,
        )
        db.add_all([source, job])
        db.flush()
        db.add(
            JobSourceRecord(
                source_id=source.id,
                external_job_id="legacy-1",
                job_id=job.id,
                canonical_url=job.url,
                payload_hash="0" * 64,
                source_status="ACTIVE",
                source_posted_at=None,
                source_updated_at=None,
                first_seen_at=observed_at,
                last_seen_at=observed_at,
                is_legacy_backfill=True,
                created_at=observed_at,
                updated_at=observed_at,
            )
        )
        db.commit()

        response = _job_response(
            db.query(Job).one(),
            {
                "match_percentage": 50,
                "matched_skills": ["Python"],
                "missing_skills": ["Docker"],
            },
        )

        assert response["id"] == job.id
        assert response["title"] == "Legacy Engineer"
        assert response["status"] == "ACTIVE"
        assert response["posted_date"] is None
        assert response["ingested_at"] == job.created_at
        assert response["source"] == {
            "key": "greenhouse",
            "name": "Greenhouse Job Board",
            "attribution_url": "https://www.greenhouse.com/",
        }
        assert response["last_seen_at"] == observed_at.replace(tzinfo=None)
        serialized = repr(response).casefold()
        assert "payload_hash" not in serialized
        assert "greenhouse_token" not in serialized
        assert "authorization_status" not in serialized
    engine.dispose()


def test_closed_job_keeps_application_and_target_history_readable():
    closed_job = SimpleNamespace(
        id=41,
        title="Historical Engineer",
        company="Historical Company",
        location="Remote",
        url="https://jobs.example.test/41",
        status="INACTIVE",
    )
    application = SimpleNamespace(
        id=7,
        job_id=closed_job.id,
        company_id=None,
        company_role_id=None,
        source_type="scraped",
        job=closed_job,
        custom_job_title=None,
        custom_company_name=None,
        custom_location=None,
        custom_job_url=None,
        status="Applied",
        current_selection_round=None,
        current_round_number=None,
        notes=None,
        interview_date=None,
        applied_at=datetime(2026, 12, 1, tzinfo=UTC),
        updated_at=datetime(2026, 12, 1, tzinfo=UTC),
    )
    serialized = JobApplicationService._serialize(application, SimpleNamespace())
    assert serialized["job_id"] == closed_job.id
    assert serialized["job_title"] == closed_job.title
    assert serialized["company"] == closed_job.company

    target = SimpleNamespace(
        id=8,
        source_type="scraped",
        job_id=closed_job.id,
        company_id=None,
        company_role_id=None,
        company=closed_job.company,
        role_title=closed_job.title,
        location=closed_job.location,
        job_description="Python",
        match_percentage=50,
        matched_skills=["Python"],
        missing_skills=["Docker"],
        roadmap_id=None,
        is_active=True,
        created_at=datetime(2026, 12, 1, tzinfo=UTC),
        updated_at=datetime(2026, 12, 1, tzinfo=UTC),
    )
    target_response = TargetService._to_response(target)
    assert target_response.job_id == closed_job.id
    assert target_response.company == closed_job.company


def test_matching_does_not_accept_subscription_or_provenance_inputs():
    job = SimpleNamespace(
        id=1,
        title="Python Engineer",
        company="Example",
        location="Remote",
        description="Python FastAPI PostgreSQL",
        url="https://jobs.example.test/1",
        source_status="ACTIVE",
        subscription_status="paid",
    )
    service = JobMatchService()
    paid = service.match_job(["Python"], job)
    job.subscription_status = "free"
    job.source_status = "REMOVED"
    free = service.match_job(["Python"], job)
    assert paid == free


def test_frontend_contract_handles_nullable_dates_and_reports_provenance():
    job_type = (ROOT / "frontend/src/types/job.ts").read_text(encoding="utf-8")
    card = (ROOT / "frontend/src/components/JobCard.tsx").read_text(encoding="utf-8")
    admin_api = (ROOT / "frontend/src/api/adminApi.ts").read_text(encoding="utf-8")
    admin_page = (ROOT / "frontend/src/pages/AdminDashboard.tsx").read_text(encoding="utf-8")

    assert "posted_date: string | null" in job_type
    for field in ("ingested_at", "source_updated_at", "last_seen_at", "source_status", "attribution_url"):
        assert field in job_type
    assert "Provider posting date unavailable" in card
    assert "Last checked" in card
    assert "Source:" in card
    assert "new Date(job.posted_date)" not in card
    for field in ("updated_jobs", "inactive_jobs", "failed_companies", "stale_observations"):
        assert field in admin_api
    assert "result.updated_jobs" in admin_page
    assert "result.inactive_jobs" in admin_page


def test_browser_guard_requires_current_twenty_two_migrations_without_reset_authority():
    expected = "20261219_01_learning_catalog_credentials"
    historical_terminal = "20261218_01_employer_recruitment_workspace"
    guard_path = ROOT / "scripts/dev_database_guard.py"
    provisioner_path = ROOT / "scripts/provision_isolated_e2e.py"
    guard_migrations = _expected_migrations(guard_path)
    provisioner_migrations = _expected_migrations(provisioner_path)
    assert len(guard_migrations) == 22
    assert len(provisioner_migrations) == 16
    assert guard_migrations[-6] == expected
    # The legacy provisioner tuple is intentionally the migration-16 source
    # boundary used by retained backup/recovery operations.  Its current
    # read-only verifier uses CURRENT_MIGRATIONS and is exercised by the R11
    # runner integration contract.
    assert provisioner_migrations[-1] == historical_terminal
    assert "ledger != expected_migrations" in provisioner_path.read_text(encoding="utf-8")
    guard_source = guard_path.read_text(encoding="utf-8")
    assert "SET TRANSACTION READ ONLY" in guard_source
    assert "upgrade_all" not in guard_source
