from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api import career_gps_api
from app.api.career_gps_api import CareerGoalsUpdate
from app.api.coding_practice_api import SubmitRequest
from app.api.resume_api import validate_resume_filename
from app.core.security import create_token
from tests.session_helpers import create_access_token
from app.db.database import SessionLocal
from app.main import app
from app.models.company import Company
from app.models.user import Role, User
from tests.synthetic_identity import SYNTHETIC_PASSWORD_HASH
from app.schemas.mock_interview import AssessmentSubmit


@pytest.fixture
def security_review_records():
    suffix = uuid4().hex
    marker = f"private-greenhouse-token-{suffix}"
    with SessionLocal() as db:
        user = User(
            full_name="Phase 01-J User",
            email=f"phase-01-j-{suffix}@example.test",
            password_hash=SYNTHETIC_PASSWORD_HASH,
            role=Role.USER,
            is_active=True,
        )
        company = Company(
            name=f"Phase 01-J Company {suffix}",
            greenhouse_token=marker,
            career_url="https://example.test/careers",
            platform="greenhouse",
            is_active=True,
        )
        db.add_all([user, company])
        db.commit()
        result = {"user_id": user.id, "company_id": company.id, "company": company.name, "marker": marker}

    yield result

    with SessionLocal() as db:
        db.query(Company).filter(Company.id == result["company_id"]).delete()
        from tests.session_helpers import remove_default_r13_subject_states

        remove_default_r13_subject_states(db.connection(), [result["user_id"]])
        db.query(User).filter(User.id == result["user_id"]).delete()
        db.commit()


def _headers(user_id: int) -> dict[str, str]:
    token = create_access_token(user_id)
    return {"Authorization": f"Bearer {token}"}


def test_company_intelligence_never_exposes_ingestion_token(security_review_records):
    headers = _headers(security_review_records["user_id"])
    with TestClient(app) as client:
        detail = client.get(
            f"/company-intelligence/companies/{security_review_records['company_id']}",
            headers=headers,
        )
        target = client.get(
            "/company-intelligence/target-intelligence",
            params={
                "company_id": security_review_records["company_id"],
                "company": security_review_records["company"],
                "role": "Engineer",
            },
            headers=headers,
        )

    assert detail.status_code == target.status_code == 200
    assert "greenhouse_token" not in detail.json()
    assert "greenhouse_token" not in target.json()["company"]
    assert security_review_records["marker"] not in detail.text
    assert security_review_records["marker"] not in target.text


def test_public_root_does_not_disclose_runtime_environment():
    with TestClient(app) as client:
        response = client.get("/")

    assert response.status_code == 200
    assert "environment" not in response.json()


def test_report_types_cannot_inject_response_headers(security_review_records):
    headers = _headers(security_review_records["user_id"])
    malicious = "ats\r\nX-Injected: true"
    with TestClient(app) as client:
        analytics = client.get(
            "/analytics/placement/report",
            params={"report_type": malicious},
            headers=headers,
        )
        resume = client.get(
            "/resume/ats-report/1/export",
            params={"report_type": malicious},
            headers=headers,
        )

    assert analytics.status_code == resume.status_code == 422
    assert "X-Injected" not in analytics.headers
    assert "X-Injected" not in resume.headers


def test_career_goal_payload_rejects_mass_assignment_and_oversized_values():
    with pytest.raises(ValidationError):
        CareerGoalsUpdate.model_validate({"is_admin": "true"})
    with pytest.raises(ValidationError):
        CareerGoalsUpdate.model_validate({"goal_role": "x" * 161})


@pytest.mark.parametrize("schema", [AssessmentSubmit, SubmitRequest])
def test_assessment_payloads_are_bounded(schema):
    values = {"answers": {"1": "x" * 10001}}
    if schema is SubmitRequest:
        values["attempt_id"] = 1
    with pytest.raises(ValidationError):
        schema.model_validate(values)

    too_many = {str(index): "answer" for index in range(101)}
    values["answers"] = too_many
    with pytest.raises(ValidationError):
        schema.model_validate(values)


def test_readiness_share_tokens_are_random_expiring_and_single_active_per_user():
    career_gps_api._share_tokens.clear()
    user = SimpleNamespace(id=1234)

    first = career_gps_api.create_share_token(user=user, db=None)
    second = career_gps_api.create_share_token(user=user, db=None)

    assert first["token"] != second["token"]
    assert len(second["token"]) >= 40
    assert first["token"] not in career_gps_api._share_tokens
    assert second["token"] in career_gps_api._share_tokens
    assert datetime.now(UTC) < second["expires_at"] <= datetime.now(UTC) + timedelta(minutes=15)

    career_gps_api._share_tokens[second["token"]] = (user.id, datetime.now(UTC) - timedelta(seconds=1))
    with pytest.raises(HTTPException) as exc_info:
        career_gps_api.public_readiness_card(second["token"], db=None)
    assert exc_info.value.status_code == 404
    assert second["token"] not in career_gps_api._share_tokens


@pytest.mark.parametrize(
    "filename",
    [None, "../resume.pdf", "folder/resume.pdf", "folder\\resume.pdf", "resume\r\nX-Test: true.pdf", "x" * 256],
)
def test_resume_filenames_reject_paths_controls_and_excessive_length(filename):
    with pytest.raises(HTTPException) as exc_info:
        validate_resume_filename(filename)
    assert exc_info.value.status_code == 422


def test_normal_resume_filename_remains_supported():
    assert validate_resume_filename("candidate-resume.pdf") == "candidate-resume.pdf"
