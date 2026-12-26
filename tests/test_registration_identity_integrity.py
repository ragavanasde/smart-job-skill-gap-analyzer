from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api import auth_api
from app.core.identity_normalization import normalize_identity_email
from app.db.database import SessionLocal
from app.main import app
from app.models.auth import RefreshToken
from app.models.identity import EmailIdentity
from app.models.user import Role, User


PREFIX = "phase03-b1-"
PASSWORD = "Phase03-B1-Password!"


def _payload(email: str) -> dict[str, str]:
    return {
        "full_name": "Phase 03 B1 Candidate",
        "email": email,
        "password": PASSWORD,
        "confirm_password": PASSWORD,
    }


@pytest.fixture(autouse=True)
def cleanup_registration_fixtures():
    yield
    with SessionLocal() as db:
        from tests.session_helpers import remove_default_r13_subject_states_by_email

        remove_default_r13_subject_states_by_email(db.connection(), f"{PREFIX}%")
        db.query(User).filter(User.email.like(f"{PREFIX}%")).delete(
            synchronize_session=False
        )
        db.commit()


def test_registration_atomically_creates_one_canonical_unverified_identity():
    submitted_email = f"  {PREFIX}{uuid4().hex}@Example.Test  "
    canonical_email = normalize_identity_email(submitted_email)

    with TestClient(app) as client:
        response = client.post("/auth/register", json=_payload(submitted_email))
        assert response.status_code == 202
        assert response.json() == {"message": auth_api.GENERIC_REGISTRATION_MESSAGE}
        login = client.post(
            "/auth/login",
            json={"email": submitted_email.upper(), "password": PASSWORD},
        )
        assert login.status_code == 200

    with SessionLocal() as db:
        user = db.query(User).filter(User.email == canonical_email).one()
        identity = db.query(EmailIdentity).filter_by(user_id=user.id).one()
        assert identity.email == canonical_email
        assert identity.normalized_email == canonical_email
        assert identity.is_primary is True
        assert identity.verified_at is None


def test_normalized_duplicate_is_rejected_generically_without_partial_rows():
    local_part = f"{PREFIX}{uuid4().hex}"
    first = f"{local_part}@example.test"
    duplicate = f"  {local_part.upper()}@EXAMPLE.TEST  "

    with TestClient(app) as client:
        first_response = client.post("/auth/register", json=_payload(first))
        response = client.post("/auth/register", json=_payload(duplicate))

    assert first_response.status_code == response.status_code == 202
    assert first_response.json() == response.json() == {
        "message": auth_api.GENERIC_REGISTRATION_MESSAGE
    }
    serialized = response.text.casefold()
    for sensitive in (first.casefold(), duplicate.strip().casefold(), PASSWORD.casefold(), "uq_email"):
        assert sensitive not in serialized
    register_page = (
        Path(__file__).parents[1] / "frontend" / "src" / "pages" / "Register.tsx"
    ).read_text(encoding="utf-8")
    assert "An account with this email already exists" not in register_page
    assert "response?.status === 409" not in register_page

    with SessionLocal() as db:
        assert db.query(User).filter(User.email == first).count() == 1
        assert db.query(EmailIdentity).filter(
            EmailIdentity.normalized_email == first
        ).count() == 1


def test_concurrent_normalized_registration_creates_exactly_one_account():
    local_part = f"{PREFIX}{uuid4().hex}"
    canonical_email = f"{local_part}@example.test"
    variants = (canonical_email, f" {local_part.upper()}@EXAMPLE.TEST ")

    def submit(email: str) -> int:
        with TestClient(app) as client:
            return client.post("/auth/register", json=_payload(email)).status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        statuses = list(executor.map(submit, variants))

    assert statuses == [202, 202]
    with SessionLocal() as db:
        users = db.query(User).filter(User.email == canonical_email).all()
        assert len(users) == 1
        assert db.query(EmailIdentity).filter_by(user_id=users[0].id).count() == 1
        assert db.query(RefreshToken).filter_by(user_id=users[0].id).count() == 0


def test_registration_failure_rolls_back_account_and_identity(monkeypatch):
    email = f"{PREFIX}{uuid4().hex}@example.test"

    original_create = auth_api.create_candidate_account

    def fail_after_account_staging(*args, **kwargs):
        original_create(*args, **kwargs)
        raise RuntimeError("synthetic registration persistence failure")

    monkeypatch.setattr(auth_api, "create_candidate_account", fail_after_account_staging)
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post("/auth/register", json=_payload(email))
    assert response.status_code == 500
    assert email not in response.text
    assert PASSWORD not in response.text

    with SessionLocal() as db:
        assert db.query(User).filter(User.email == email).count() == 0
        assert db.query(EmailIdentity).filter(
            EmailIdentity.normalized_email == email
        ).count() == 0


def test_public_registration_cannot_assign_a_privileged_role():
    email = f"{PREFIX}{uuid4().hex}@example.test"
    payload = {**_payload(email), "role": Role.ADMIN.value}

    with TestClient(app) as client:
        response = client.post("/auth/register", json=payload)
    assert response.status_code == 422

    with SessionLocal() as db:
        assert db.query(User).filter(User.email == email).count() == 0
