import csv
import io
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.api import admin_api
from app.core.security import create_token
from tests.session_helpers import create_access_token
from app.db.database import SessionLocal
from app.main import app
from app.models.admin import AdminActivityLog, SystemSetting
from app.models.auth import PasswordResetToken, RefreshToken
from app.models.company import Company
from app.models.company_intelligence import StartupInformation
from app.models.job import Job, JobStatus
from app.models.user import Role, User
from app.services import admin_export_service
from tests.synthetic_identity import SYNTHETIC_PASSWORD_HASH


ADMIN_EMAIL = "phase01b-admin@example.test"
CANDIDATE_EMAIL = "phase01b-candidate@example.test"
PASSWORD_MARKER = SYNTHETIC_PASSWORD_HASH
REFRESH_MARKER = "a" * 64
RESET_MARKER = "b" * 64
SETTING_MARKER = "phase01b-internal-secret-must-never-export"
COMPANY_TOKEN_MARKER = "phase01b-private-greenhouse-token"
UNICODE_COMPANY = "Unicode \u682a\u5f0f\u4f1a\u793e"

EXPECTED_FIELDS = {
    "users": (
        "id", "full_name", "email", "role", "is_active", "last_login", "created_at",
    ),
    "companies": (
        "id", "name", "career_url", "is_active", "last_scraped_at", "created_at",
        "platform", "industry", "headquarters", "country", "founded_year", "company_size",
        "website_url", "public_email", "tech_stack", "hiring_status", "internship_available",
        "freshers_hiring", "remote_policy", "data_source_url", "last_verified_at",
        "verification_status",
    ),
    "startups": (
        "id", "name", "industry", "location", "state", "country", "funding_stage",
        "latest_funding_amount", "funding_date", "founded_year", "employees", "website_url",
        "careers_url", "public_email", "open_positions", "tech_stack", "hiring_status",
        "source_url", "source_name", "last_verified_at", "verification_status", "last_updated",
    ),
    "jobs": (
        "id", "greenhouse_job_id", "title", "company", "location", "department",
        "employment_type", "url", "status", "inactive_at", "created_at",
    ),
}


def _startup() -> StartupInformation:
    return StartupInformation(
        name=UNICODE_COMPANY,
        industry="Technology",
        location="Chennai",
        state=None,
        country="India",
        funding_stage=None,
        website_url="https://unicode.example",
        careers_url=None,
        public_email=None,
        open_positions=None,
        source_url="https://unicode.example/about",
        source_name="phase01b-fixture",
        last_verified_at=datetime.now(UTC),
        verification_status="verified",
    )


@pytest.fixture(scope="module", autouse=True)
def isolated_export_records():
    with SessionLocal() as db:
        admin = User(
            full_name="Phase 01-B Administrator",
            email=ADMIN_EMAIL,
            password_hash=SYNTHETIC_PASSWORD_HASH,
            role=Role.ADMIN,
            is_active=True,
        )
        candidate = User(
            full_name="Zo\u00eb Candidate",
            email=CANDIDATE_EMAIL,
            password_hash=SYNTHETIC_PASSWORD_HASH,
            role=Role.USER,
            is_active=True,
        )
        db.add_all([admin, candidate])
        db.flush()
        db.add_all([
            RefreshToken(
                user_id=candidate.id,
                token_hash=REFRESH_MARKER,
                expires_at=datetime.now(UTC) + timedelta(days=1),
            ),
            PasswordResetToken(
                user_id=candidate.id,
                token_hash=RESET_MARKER,
                expires_at=datetime.now(UTC) + timedelta(hours=1),
            ),
            Company(
                name="=HYPERLINK(\"https://evil.example\") Café",
                greenhouse_token=COMPANY_TOKEN_MARKER,
                career_url="https://company.example/careers",
                is_active=True,
                platform="greenhouse",
                industry="Technology",
                headquarters=None,
                country="India",
                website_url="https://company.example",
                public_email=None,
                verification_status="Unverified",
            ),
            _startup(),
            Job(
                greenhouse_job_id="phase01b-job",
                title="+SUM(1,1)",
                company=UNICODE_COMPANY,
                location="Chennai",
                department=None,
                employment_type="Full-time",
                description="Public job description excluded for bounded exports.",
                url="https://jobs.example/phase01b",
                status=JobStatus.ACTIVE,
            ),
            SystemSetting(key="phase01b.smtp_password", value=SETTING_MARKER, updated_by=admin.id),
        ])
        db.commit()

    yield

    with SessionLocal() as db:
        admin_id = db.query(User.id).filter(User.email == ADMIN_EMAIL).scalar()
        if admin_id is not None:
            db.query(AdminActivityLog).filter(AdminActivityLog.admin_user_id == admin_id).delete(
                synchronize_session=False
            )
        db.query(SystemSetting).filter(SystemSetting.key == "phase01b.smtp_password").delete(
            synchronize_session=False
        )
        db.query(Job).filter(Job.greenhouse_job_id == "phase01b-job").delete(
            synchronize_session=False
        )
        db.query(StartupInformation).filter(
            StartupInformation.source_name == "phase01b-fixture"
        ).delete(synchronize_session=False)
        db.query(Company).filter(Company.greenhouse_token == COMPANY_TOKEN_MARKER).delete(
            synchronize_session=False
        )
        from tests.session_helpers import remove_default_r13_subject_states

        user_ids = list(
            db.query(User.id).filter(User.email.in_([ADMIN_EMAIL, CANDIDATE_EMAIL])).all()
        )
        remove_default_r13_subject_states(db.connection(), [item[0] for item in user_ids])
        db.query(User).filter(User.email.in_([ADMIN_EMAIL, CANDIDATE_EMAIL])).delete(
            synchronize_session=False
        )
        db.commit()


def _headers(email: str) -> dict[str, str]:
    with SessionLocal() as db:
        user_id = db.query(User.id).filter(User.email == email).scalar()
        assert user_id is not None
    token = create_access_token(user_id)
    return {"Authorization": f"Bearer {token}"}


def test_admin_settings_never_return_sensitive_values():
    with TestClient(app) as client:
        response = client.get("/admin/settings", headers=_headers(ADMIN_EMAIL))
        assert response.status_code == 200
        setting = next(item for item in response.json() if item["key"] == "phase01b.smtp_password")
        assert setting["value"] is None
        assert setting["configured"] is True

        updated = client.put(
            "/admin/settings/phase01b.smtp_password",
            params={"value": SETTING_MARKER},
            headers=_headers(ADMIN_EMAIL),
        )
        assert updated.status_code == 200
        assert updated.json()["value"] is None
        assert SETTING_MARKER not in updated.text


@pytest.mark.parametrize("resource", tuple(EXPECTED_FIELDS))
def test_authorized_administrator_json_exports_use_exact_allowlists(resource: str):
    with TestClient(app) as client:
        response = client.get(
            f"/admin/export/{resource}",
            params={"format": "json"},
            headers=_headers(ADMIN_EMAIL),
        )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.headers["content-disposition"] == f'attachment; filename="admin-{resource}-export.json"'
    assert response.headers["x-export-limit"] == "5000"
    assert response.json()
    assert tuple(response.json()[0]) == EXPECTED_FIELDS[resource]


@pytest.mark.parametrize("resource", tuple(EXPECTED_FIELDS))
def test_authorized_administrator_csv_exports_use_exact_allowlists(resource: str):
    with TestClient(app) as client:
        response = client.get(
            f"/admin/export/{resource}",
            params={"format": "csv"},
            headers=_headers(ADMIN_EMAIL),
        )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["content-disposition"] == f'attachment; filename="admin-{resource}-export.csv"'
    reader = csv.DictReader(io.StringIO(response.text))
    assert tuple(reader.fieldnames or ()) == EXPECTED_FIELDS[resource]
    assert list(reader)


def test_password_token_secret_and_internal_company_fields_are_excluded_from_both_formats():
    forbidden_names = {
        "password_hash", "token_hash", "refresh_token", "greenhouse_token", "value",
        "jwt_secret_key", "smtp_password", "database_url",
    }
    forbidden_values = {
        PASSWORD_MARKER, REFRESH_MARKER, RESET_MARKER, SETTING_MARKER, COMPANY_TOKEN_MARKER,
    }
    with TestClient(app) as client:
        for export_format in ("json", "csv"):
            for resource in EXPECTED_FIELDS:
                response = client.get(
                    f"/admin/export/{resource}",
                    params={"format": export_format},
                    headers=_headers(ADMIN_EMAIL),
                )
                assert response.status_code == 200
                lowered = response.text.casefold()
                assert forbidden_names.isdisjoint(name.casefold() for name in EXPECTED_FIELDS[resource])
                assert all(value not in response.text for value in forbidden_values)
                assert all(name not in lowered for name in forbidden_names)


def test_export_requires_backend_administrator_authorization():
    with TestClient(app) as client:
        assert client.get("/admin/export/users").status_code == 401
        candidate = client.get("/admin/export/users", headers=_headers(CANDIDATE_EMAIL))
    assert candidate.status_code == 403


@pytest.mark.parametrize(
    "resource",
    ("system_settings", "refresh_tokens", "password_reset_tokens", "admin_activity_logs", "users.csv"),
)
def test_unsupported_resources_cannot_select_arbitrary_tables(resource: str):
    with TestClient(app) as client:
        response = client.get(f"/admin/export/{resource}", headers=_headers(ADMIN_EMAIL))
    assert response.status_code == 404
    assert "not supported" in response.text


def test_empty_export_has_approved_csv_headers_and_an_empty_json_array():
    with SessionLocal() as db:
        db.query(StartupInformation).filter(
            StartupInformation.source_name == "phase01b-fixture"
        ).delete(synchronize_session=False)
        db.commit()
    try:
        with TestClient(app) as client:
            json_response = client.get(
                "/admin/export/startups",
                params={"format": "json"},
                headers=_headers(ADMIN_EMAIL),
            )
            csv_response = client.get(
                "/admin/export/startups",
                params={"format": "csv"},
                headers=_headers(ADMIN_EMAIL),
            )
        assert json_response.status_code == 200
        assert json_response.json() == []
        reader = csv.DictReader(io.StringIO(csv_response.text))
        assert tuple(reader.fieldnames or ()) == EXPECTED_FIELDS["startups"]
        assert list(reader) == []
    finally:
        with SessionLocal() as db:
            db.add(_startup())
            db.commit()


def test_csv_formula_injection_is_neutralized_without_changing_json_values():
    with TestClient(app) as client:
        company_json = client.get(
            "/admin/export/companies",
            headers=_headers(ADMIN_EMAIL),
        ).json()
        company_csv = client.get(
            "/admin/export/companies",
            params={"format": "csv"},
            headers=_headers(ADMIN_EMAIL),
        )
        job_csv = client.get(
            "/admin/export/jobs",
            params={"format": "csv"},
            headers=_headers(ADMIN_EMAIL),
        )
    company_row = next(row for row in company_json if row["name"].startswith("="))
    company_csv_row = next(
        row
        for row in csv.DictReader(io.StringIO(company_csv.text))
        if row["name"].startswith("'=")
    )
    job_csv_row = next(
        row
        for row in csv.DictReader(io.StringIO(job_csv.text))
        if row["greenhouse_job_id"] == "phase01b-job"
    )
    assert company_row["name"].startswith("=")
    assert company_csv_row["name"].startswith("'=")
    assert job_csv_row["title"].startswith("'+")


def test_unicode_dates_and_null_values_are_serialized_safely():
    with TestClient(app) as client:
        json_response = client.get(
            "/admin/export/startups",
            headers=_headers(ADMIN_EMAIL),
        )
        csv_response = client.get(
            "/admin/export/startups",
            params={"format": "csv"},
            headers=_headers(ADMIN_EMAIL),
        )
    json_row = next(row for row in json_response.json() if row["source_name"] == "phase01b-fixture")
    csv_row = next(
        row
        for row in csv.DictReader(io.StringIO(csv_response.text))
        if row["source_name"] == "phase01b-fixture"
    )
    assert json_row["name"] == UNICODE_COMPANY
    assert json_row["state"] is None
    assert "T" in json_row["last_updated"]
    assert csv_row["name"] == UNICODE_COMPANY
    assert csv_row["state"] == ""


def test_new_or_unapproved_orm_columns_cannot_appear_automatically():
    for resource, expected in EXPECTED_FIELDS.items():
        definition = admin_export_service.EXPORT_DEFINITIONS[resource]
        assert definition.fields == expected
        assert set(expected) < set(definition.model.__table__.columns.keys())


def test_export_audit_metadata_and_responses_do_not_contain_authentication_secrets():
    headers = _headers(ADMIN_EMAIL)
    access_token = headers["Authorization"].removeprefix("Bearer ")
    with TestClient(app) as client:
        response = client.get("/admin/export/users", headers=headers)
    assert response.status_code == 200
    exported_row_count = len(response.json())
    assert access_token not in response.text
    assert PASSWORD_MARKER not in response.text
    with SessionLocal() as db:
        log = db.query(AdminActivityLog).filter_by(action="export", resource="users").order_by(
            AdminActivityLog.id.desc()
        ).first()
        assert log is not None
        assert log.detail is None
        assert log.metadata_json == {
            "format": "json",
            "row_count": exported_row_count,
            "max_rows": 5000,
        }
        log_text = f"{log.detail} {log.metadata_json}"
    assert access_token not in log_text
    assert PASSWORD_MARKER not in log_text


def test_exports_reject_rows_beyond_the_synchronous_limit(monkeypatch):
    monkeypatch.setattr(admin_export_service, "MAX_EXPORT_ROWS", 1)
    monkeypatch.setattr(admin_api, "MAX_EXPORT_ROWS", 1)
    with TestClient(app) as client:
        response = client.get("/admin/export/users", headers=_headers(ADMIN_EMAIL))
    assert response.status_code == 413
    assert response.json() == {"detail": "Export exceeds the 1-row limit"}
