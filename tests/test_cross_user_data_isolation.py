from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api import resume_api
from app.core.security import create_token
from tests.session_helpers import create_access_token
from app.db.database import SessionLocal
from app.main import app
from app.models.job import Job, JobStatus
from app.models.job_application import JobApplication
from app.models.resume_history import ResumeHistory
from app.models.user import Role, User
from tests.synthetic_identity import SYNTHETIC_PASSWORD_HASH


def _headers(user_id: int) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {create_access_token(user_id)}"
    }


@pytest.fixture
def isolated_accounts():
    suffix = uuid4().hex
    now = datetime.now(UTC)
    with SessionLocal() as db:
        first = User(
            full_name="Isolation First",
            email=f"isolation-first-{suffix}@example.test",
            password_hash=SYNTHETIC_PASSWORD_HASH,
            role=Role.USER,
        )
        second = User(
            full_name="Isolation Second",
            email=f"isolation-second-{suffix}@example.test",
            password_hash=SYNTHETIC_PASSWORD_HASH,
            role=Role.USER,
        )
        empty = User(
            full_name="Isolation Empty",
            email=f"isolation-empty-{suffix}@example.test",
            password_hash=SYNTHETIC_PASSWORD_HASH,
            role=Role.USER,
        )
        admin = User(
            full_name="Isolation Administrator",
            email=f"isolation-admin-{suffix}@example.test",
            password_hash=SYNTHETIC_PASSWORD_HASH,
            role=Role.ADMIN,
        )
        db.add_all([first, second, empty, admin])
        db.flush()

        first_resume = ResumeHistory(
            user_id=first.id,
            filename="first-private.pdf",
            extracted_skills="python",
            recommended_jobs=0,
            uploaded_at=now - timedelta(minutes=2),
            ats_analysis={"overall_score": 91, "private_marker": f"first-{suffix}"},
        )
        second_resume = ResumeHistory(
            user_id=second.id,
            filename="second-private.pdf",
            extracted_skills=f"second_private_skill_{suffix}",
            recommended_jobs=0,
            uploaded_at=now,
            ats_analysis={"overall_score": 17, "private_marker": f"second-{suffix}"},
        )
        job = Job(
            greenhouse_job_id=f"isolation-job-{suffix}",
            title="Python Engineer",
            company="Isolation Test Company",
            location="Remote",
            description="Python Python Python",
            url=f"https://jobs.example/{suffix}",
            status=JobStatus.ACTIVE,
        )
        db.add_all([first_resume, second_resume, job])
        db.flush()
        application = JobApplication(
            user_id=first.id,
            job_id=job.id,
            status="Applied",
            notes=f"first-application-secret-{suffix}",
        )
        db.add(application)
        db.commit()
        result = {
            "suffix": suffix,
            "first": first.id,
            "second": second.id,
            "empty": empty.id,
            "admin": admin.id,
            "first_resume": first_resume.id,
            "second_resume": second_resume.id,
            "job": job.id,
            "application_secret": application.notes,
        }

    yield result

    with SessionLocal() as db:
        from tests.session_helpers import remove_default_r13_subject_states

        user_ids = [
            result["first"],
            result["second"],
            result["empty"],
            result["admin"],
        ]
        # Migration 20 protects privacy subject rows with a restrictive FK.
        # Remove only untouched synthetic defaults; meaningful privacy
        # evidence must fail closed instead of being erased by cleanup.
        remove_default_r13_subject_states(db.connection(), user_ids)
        # Remove the synthetic job before users so fixture ordering never
        # relies on a nullable legacy job FK.
        db.query(Job).filter(Job.id == result["job"]).delete(
            synchronize_session=False
        )
        db.query(User).filter(
            User.id.in_(user_ids)
        ).delete(synchronize_session=False)
        db.commit()


def test_analytics_overview_uses_only_the_authenticated_users_resume(isolated_accounts):
    with TestClient(app) as client:
        first = client.get(
            "/analytics/overview", headers=_headers(isolated_accounts["first"])
        )
        second = client.get(
            "/analytics/overview", headers=_headers(isolated_accounts["second"])
        )
        empty = client.get(
            "/analytics/overview", headers=_headers(isolated_accounts["empty"])
        )

    assert first.status_code == second.status_code == empty.status_code == 200
    assert first.json()["average_match_percentage"] > 0
    assert second.json()["average_match_percentage"] == 0
    assert empty.json()["average_match_percentage"] == 0


def test_analytics_and_recommendations_do_not_leak_private_cross_user_data(
    isolated_accounts,
):
    with TestClient(app) as client:
        first_dashboard = client.get(
            "/analytics/dashboard", headers=_headers(isolated_accounts["first"])
        )
        second_dashboard = client.get(
            "/analytics/dashboard", headers=_headers(isolated_accounts["second"])
        )
        empty_dashboard = client.get(
            "/analytics/dashboard", headers=_headers(isolated_accounts["empty"])
        )
        first_placement = client.get(
            "/analytics/placement", headers=_headers(isolated_accounts["first"])
        )
        second_placement = client.get(
            "/analytics/placement", headers=_headers(isolated_accounts["second"])
        )
        first_plan = client.post(
            f"/learning/job/{isolated_accounts['job']}",
            headers=_headers(isolated_accounts["first"]),
        )
        second_plan = client.post(
            f"/learning/job/{isolated_accounts['job']}",
            headers=_headers(isolated_accounts["second"]),
        )
        empty_plan = client.post(
            f"/learning/job/{isolated_accounts['job']}",
            headers=_headers(isolated_accounts["empty"]),
        )

    assert first_dashboard.status_code == second_dashboard.status_code == 200
    assert empty_dashboard.status_code == 200
    assert first_dashboard.json()["resume_statistics"]["uploads"] == 1
    assert second_dashboard.json()["resume_statistics"]["uploads"] == 1
    assert empty_dashboard.json()["resume_statistics"] == {
        "uploads": 0,
        "latest_upload": None,
        "skills": 0,
    }
    assert first_placement.json()["applications"]["submitted"] == 1
    assert second_placement.json()["applications"]["submitted"] == 0
    assert isolated_accounts["application_secret"] not in second_placement.text
    assert first_plan.status_code == second_plan.status_code == 200
    assert first_plan.json()["resume_skills"] == ["python"]
    assert second_plan.json()["resume_skills"] == [
        f"second_private_skill_{isolated_accounts['suffix']}"
    ]
    assert empty_plan.status_code == 404
    assert empty_plan.json() == {"detail": "No resume uploaded"}


def test_resume_reads_and_manipulated_ids_are_owner_scoped(isolated_accounts):
    first_headers = _headers(isolated_accounts["first"])
    second_headers = _headers(isolated_accounts["second"])
    with TestClient(app) as client:
        first_history = client.get("/resume/history", headers=first_headers)
        second_history = client.get("/resume/history", headers=second_headers)
        legitimate = client.get(
            f"/resume/ats-report/{isolated_accounts['second_resume']}",
            headers=second_headers,
        )
        forbidden = client.get(
            f"/resume/ats-report/{isolated_accounts['second_resume']}",
            headers=first_headers,
        )
        missing = client.get("/resume/ats-report/2147483647", headers=first_headers)
        compare = client.get(
            "/resume/compare",
            params={
                "a": isolated_accounts["first_resume"],
                "b": isolated_accounts["second_resume"],
            },
            headers=first_headers,
        )

    assert [item["id"] for item in first_history.json()] == [
        isolated_accounts["first_resume"]
    ]
    assert [item["id"] for item in second_history.json()] == [
        isolated_accounts["second_resume"]
    ]
    assert legitimate.status_code == 200
    assert forbidden.status_code == missing.status_code == 404
    assert forbidden.json() == missing.json() == {"detail": "ATS report not found."}
    assert compare.status_code == 404
    assert f"second-{isolated_accounts['suffix']}" not in compare.text


def test_resume_delete_cannot_remove_another_users_record_or_file(
    isolated_accounts, tmp_path, monkeypatch
):
    monkeypatch.setattr(resume_api, "UPLOAD_DIR", tmp_path)
    first_file = tmp_path / "first-storage.pdf"
    second_file = tmp_path / "second-storage.pdf"
    first_file.write_bytes(b"first")
    second_file.write_bytes(b"second")
    with SessionLocal() as db:
        db.query(ResumeHistory).filter_by(id=isolated_accounts["first_resume"]).update(
            {ResumeHistory.storage_path: str(first_file)}
        )
        db.query(ResumeHistory).filter_by(id=isolated_accounts["second_resume"]).update(
            {ResumeHistory.storage_path: str(second_file)}
        )
        db.commit()

    with TestClient(app) as client:
        rejected = client.delete(
            f"/resume/history/{isolated_accounts['second_resume']}",
            headers=_headers(isolated_accounts["first"]),
        )
        accepted = client.delete(
            f"/resume/history/{isolated_accounts['first_resume']}",
            headers=_headers(isolated_accounts["first"]),
        )

    assert rejected.status_code == 404
    assert accepted.status_code == 200
    assert not first_file.exists()
    assert second_file.exists()
    with SessionLocal() as db:
        assert db.get(ResumeHistory, isolated_accounts["first_resume"]) is None
        assert db.get(ResumeHistory, isolated_accounts["second_resume"]) is not None


def test_career_goal_updates_are_bound_to_the_authenticated_user(isolated_accounts):
    marker = f"private-role-{isolated_accounts['suffix']}"
    with TestClient(app) as client:
        updated = client.patch(
            "/career-gps/goals",
            json={"goal_role": marker},
            headers=_headers(isolated_accounts["first"]),
        )
        other = client.get(
            "/career-gps", headers=_headers(isolated_accounts["second"])
        )

    assert updated.status_code == other.status_code == 200
    assert marker in updated.text
    assert marker not in other.text


def test_resume_administration_remains_explicitly_role_authorized(isolated_accounts):
    with TestClient(app) as client:
        candidate = client.get(
            "/admin/resumes", headers=_headers(isolated_accounts["first"])
        )
        administrator = client.get(
            "/admin/resumes", headers=_headers(isolated_accounts["admin"])
        )

    assert candidate.status_code == 403
    assert administrator.status_code == 200
    returned_ids = {item["id"] for item in administrator.json()}
    assert isolated_accounts["first_resume"] in returned_ids
    assert isolated_accounts["second_resume"] in returned_ids
