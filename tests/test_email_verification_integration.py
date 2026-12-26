from __future__ import annotations

import asyncio
from base64 import urlsafe_b64encode
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
import threading
import time
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api import auth_api
from app.core.config import settings
from app.core.security import create_token
from tests.session_helpers import create_access_token
from app.db.database import SessionLocal
from app.main import app
from app.models.identity import (
    EmailIdentity,
    SecurityEvent,
    VerificationChallenge,
    VerificationDeliveryIntent,
)
from app.models.user import User
from app.services.email_delivery_worker import (
    DeliveryOutcome,
    DeliveryOutcomeKind,
    run_delivery_batch,
)
from app.services.email_verification_service import (
    GENERIC_VERIFICATION_REQUEST_MESSAGE,
)
from tests.synthetic_identity import SYNTHETIC_PASSWORD_HASH
from tests.synthetic_verification import SYNTHETIC_KEY_V1, synthetic_payload_cipher


ROOT = Path(__file__).resolve().parents[1]
PREFIX = "phase03-b4-"
PASSWORD = "Phase03-A3-Test!1"


class CapturingProvider:
    def __init__(self) -> None:
        self.requests = []

    def deliver(self, request, *, timeout_seconds):
        self.requests.append(request)
        return DeliveryOutcome(DeliveryOutcomeKind.ACCEPTED)


def _configure_offline_verification(monkeypatch, *, enforcement: bool = False) -> None:
    encoded = urlsafe_b64encode(SYNTHETIC_KEY_V1).rstrip(b"=").decode("ascii")
    monkeypatch.setattr(settings, "EMAIL_VERIFICATION_PUBLIC_ISSUANCE_ENABLED", True)
    monkeypatch.setattr(settings, "EMAIL_VERIFICATION_ENFORCEMENT_ENABLED", enforcement)
    monkeypatch.setattr(settings, "EMAIL_VERIFICATION_PAYLOAD_ACTIVE_KEY_VERSION", "1")
    monkeypatch.setattr(
        settings,
        "EMAIL_VERIFICATION_PAYLOAD_KEYS",
        SecretStr(json.dumps({"1": encoded}, separators=(",", ":"))),
    )


def _create_account(*, verified: bool = False) -> tuple[int, int, str]:
    email = f"{PREFIX}{uuid4().hex}@example.test"
    with SessionLocal() as db:
        user = User(
            full_name="Phase 03 B4 Synthetic",
            email=email,
            password_hash=SYNTHETIC_PASSWORD_HASH,
        )
        db.add(user)
        db.flush()
        identity = EmailIdentity(
            user_id=user.id,
            email=email,
            normalized_email=email,
            is_primary=True,
            verified_at=datetime.now(UTC) if verified else None,
        )
        db.add(identity)
        db.commit()
        return user.id, identity.id, email


def _headers(user_id: int) -> dict[str, str]:
    token = create_access_token(user_id)
    return {"Authorization": f"Bearer {token}"}


def _asgi_public_verification_request(
    email: str,
    response_sent: threading.Event,
) -> tuple[int, dict]:
    body = json.dumps({"email": email}).encode()
    sent_messages: list[dict] = []
    request_sent = False

    async def receive() -> dict:
        nonlocal request_sent
        if not request_sent:
            request_sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        return {"type": "http.disconnect"}

    async def send(message: dict) -> None:
        sent_messages.append(message)
        if message["type"] == "http.response.body" and not message.get(
            "more_body", False
        ):
            response_sent.set()

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/auth/request-email-verification",
        "raw_path": b"/auth/request-email-verification",
        "query_string": b"",
        "root_path": "",
        "headers": [
            (b"host", b"testserver"),
            (b"origin", b"http://testserver"),
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode()),
        ],
        "client": ("127.0.0.1", 50000),
        "server": ("testserver", 80),
    }
    asyncio.run(app(scope, receive, send))
    status_code = next(
        message["status"]
        for message in sent_messages
        if message["type"] == "http.response.start"
    )
    response_body = b"".join(
        message.get("body", b"")
        for message in sent_messages
        if message["type"] == "http.response.body"
    )
    return status_code, json.loads(response_body)


@pytest.fixture(autouse=True)
def cleanup_b4_fixtures():
    yield
    with SessionLocal() as db:
        user_ids = [
            row[0]
            for row in db.query(User.id).filter(User.email.like(f"{PREFIX}%")).all()
        ]
        if user_ids:
            db.query(SecurityEvent).filter(
                SecurityEvent.user_id.in_(user_ids)
                | SecurityEvent.actor_user_id.in_(user_ids)
            ).delete(synchronize_session=False)
            from tests.session_helpers import remove_default_r13_subject_states

            remove_default_r13_subject_states(db.connection(), user_ids)
            db.query(User).filter(User.id.in_(user_ids)).delete(
                synchronize_session=False
            )
        db.commit()


def test_registration_delivery_and_verification_integrate_without_exposing_token(
    monkeypatch,
):
    _configure_offline_verification(monkeypatch)
    email = f"{PREFIX}{uuid4().hex}@example.test"
    payload = {
        "full_name": "B4 Registration Integration",
        "email": email,
        "password": PASSWORD,
        "confirm_password": PASSWORD,
    }
    with TestClient(app) as client:
        registration = client.post("/auth/register", json=payload)
    assert registration.status_code == 202
    assert registration.json() == {"message": auth_api.GENERIC_REGISTRATION_MESSAGE}
    assert email not in registration.text
    assert "access_token" not in registration.text

    with SessionLocal() as db:
        user = db.query(User).filter_by(email=email).one()
        identity = db.query(EmailIdentity).filter_by(user_id=user.id).one()
        intent = (
            db.query(VerificationDeliveryIntent)
            .join(VerificationChallenge)
            .filter(VerificationChallenge.user_id == user.id)
            .one()
        )
        assert identity.verified_at is None
        assert intent.status == "PENDING"
        assert intent.protected_payload is not None

    provider = CapturingProvider()
    delivered = run_delivery_batch(
        SessionLocal,
        provider=provider,
        payload_cipher=synthetic_payload_cipher(),
        owner="b4-integration-worker",
        max_items=1,
    )
    assert delivered.sent == 1
    assert len(provider.requests) == 1
    token = provider.requests[0].token

    with TestClient(app) as client:
        consumed = client.post("/auth/verify-email", json={"token": token})
        login = client.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert consumed.status_code == 200
    assert token not in consumed.text
    assert login.status_code == 200
    assert login.json()["user"]["email_verified"] is True


def test_registration_and_public_request_are_enumeration_resistant(monkeypatch):
    calls: list[str] = []

    def record_background_request(email: str) -> None:
        calls.append(email)

    monkeypatch.setattr(
        auth_api,
        "process_public_email_verification_request",
        record_background_request,
    )
    email = f"{PREFIX}{uuid4().hex}@example.test"
    payload = {
        "full_name": "B4 Enumeration",
        "email": email,
        "password": PASSWORD,
        "confirm_password": PASSWORD,
    }
    with TestClient(app) as client:
        first = client.post("/auth/register", json=payload)
        duplicate = client.post("/auth/register", json=payload)
        known = client.post("/auth/request-email-verification", json={"email": email})
        unknown = client.post(
            "/auth/request-email-verification",
            json={"email": f"{PREFIX}absent-{uuid4().hex}@example.test"},
        )

    assert first.status_code == duplicate.status_code == 202
    assert first.json() == duplicate.json() == {
        "message": auth_api.GENERIC_REGISTRATION_MESSAGE
    }
    assert known.status_code == unknown.status_code == 202
    assert known.json() == unknown.json() == {
        "message": GENERIC_VERIFICATION_REQUEST_MESSAGE
    }
    assert len(calls) == 4


def test_public_verification_response_is_sent_before_account_work(monkeypatch):
    response_sent = threading.Event()
    release_background = threading.Event()

    def blocked_background_work(_email: str) -> None:
        assert response_sent.is_set()
        assert release_background.wait(timeout=5)

    monkeypatch.setattr(
        auth_api,
        "process_public_email_verification_request",
        blocked_background_work,
    )
    email = f"{PREFIX}{uuid4().hex}@example.test"
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(
            _asgi_public_verification_request,
            email,
            response_sent,
        )
        assert response_sent.wait(timeout=2)
        time.sleep(0.05)
        assert not future.done()
        release_background.set()
        status_code, body = future.result(timeout=5)
    assert status_code == 202
    assert body == {"message": GENERIC_VERIFICATION_REQUEST_MESSAGE}


def test_concurrent_public_resends_are_serialized_and_cooldown_bounded(monkeypatch):
    _configure_offline_verification(monkeypatch)
    user_id, _, email = _create_account()

    def request_once() -> tuple[int, dict]:
        with TestClient(app) as client:
            response = client.post(
                "/auth/request-email-verification",
                json={"email": email},
            )
            return response.status_code, response.json()

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(lambda _: request_once(), range(2)))
    assert responses == [
        (202, {"message": GENERIC_VERIFICATION_REQUEST_MESSAGE}),
        (202, {"message": GENERIC_VERIFICATION_REQUEST_MESSAGE}),
    ]
    with SessionLocal() as db:
        challenges = db.query(VerificationChallenge).filter_by(user_id=user_id).all()
        assert len(challenges) == 1
        assert (
            db.query(VerificationDeliveryIntent)
            .filter_by(challenge_id=challenges[0].id)
            .count()
            == 1
        )


def test_authenticated_resend_cannot_target_another_user(monkeypatch):
    _configure_offline_verification(monkeypatch)
    first_user_id, _, first_email = _create_account()
    second_user_id, _, _ = _create_account()
    with TestClient(app) as client:
        login = client.post(
            "/auth/login", json={"email": first_email, "password": PASSWORD}
        )
        assert login.status_code == 200
        response = client.post(
            "/auth/resend-email-verification",
            headers={
                "Authorization": f"Bearer {login.json()['access_token']}",
                "X-CSRF-Token": client.cookies.get("sjsg_csrf"),
            },
            json={"user_id": second_user_id},
        )
    assert response.status_code == 202
    assert response.json() == {"message": GENERIC_VERIFICATION_REQUEST_MESSAGE}
    with SessionLocal() as db:
        assert db.query(VerificationChallenge).filter_by(user_id=first_user_id).count() == 1
        assert db.query(VerificationChallenge).filter_by(user_id=second_user_id).count() == 0


def test_unverified_and_historical_accounts_keep_login_and_recovery_access(
    monkeypatch,
):
    monkeypatch.setattr(auth_api, "process_public_password_recovery", lambda _email: None)
    user_id, identity_id, email = _create_account()
    with TestClient(app) as client:
        login = client.post("/auth/login", json={"email": email, "password": PASSWORD})
        recovery = client.post("/auth/forgot-password", json={"email": email})
        status_response = client.get(
            "/auth/email-verification-status",
            headers=_headers(user_id),
        )
    assert login.status_code == 200
    assert login.json()["user"]["email_verified"] is False
    assert recovery.status_code == 202
    assert status_response.status_code == 200
    assert status_response.json() == {
        "email_verified": False,
        "verification_required": True,
        "enforcement_active": False,
    }
    with SessionLocal() as db:
        assert db.get(User, user_id).is_active is True
        assert db.get(EmailIdentity, identity_id).verified_at is None


def test_verified_status_is_bound_to_the_authenticated_user():
    verified_user_id, _, _ = _create_account(verified=True)
    unverified_user_id, _, _ = _create_account()
    with TestClient(app) as client:
        verified = client.get(
            "/auth/email-verification-status",
            headers=_headers(verified_user_id),
        )
        unverified = client.get(
            "/auth/email-verification-status",
            headers=_headers(unverified_user_id),
        )
    assert verified.json()["email_verified"] is True
    assert verified.json()["verification_required"] is False
    assert unverified.json()["email_verified"] is False
    assert unverified.json()["verification_required"] is True


@pytest.mark.parametrize("configuration", ["disabled", "missing_keys"])
def test_public_issuance_fails_closed_when_delivery_is_unavailable(
    monkeypatch,
    configuration,
):
    user_id, _, email = _create_account()
    if configuration == "disabled":
        monkeypatch.setattr(settings, "EMAIL_VERIFICATION_PUBLIC_ISSUANCE_ENABLED", False)
    else:
        monkeypatch.setattr(settings, "EMAIL_VERIFICATION_PUBLIC_ISSUANCE_ENABLED", True)
        monkeypatch.setattr(settings, "EMAIL_VERIFICATION_PAYLOAD_ACTIVE_KEY_VERSION", "")
        monkeypatch.setattr(
            settings,
            "EMAIL_VERIFICATION_PAYLOAD_KEYS",
            SecretStr(""),
        )
    with TestClient(app) as client:
        response = client.post(
            "/auth/request-email-verification",
            json={"email": email},
        )
    assert response.status_code == 202
    assert response.json() == {"message": GENERIC_VERIFICATION_REQUEST_MESSAGE}
    assert email not in response.text
    with SessionLocal() as db:
        assert db.query(VerificationChallenge).filter_by(user_id=user_id).count() == 0


def test_verified_email_guard_fails_closed_then_enforces_identity(monkeypatch):
    verified_user_id, _, _ = _create_account(verified=True)
    unverified_user_id, _, _ = _create_account()
    with SessionLocal() as db:
        verified_user = db.get(User, verified_user_id)
        with pytest.raises(HTTPException) as unavailable:
            auth_api.require_verified_email(user=verified_user, db=db)
        assert unavailable.value.status_code == 503

    _configure_offline_verification(monkeypatch, enforcement=True)
    with SessionLocal() as db:
        unverified_user = db.get(User, unverified_user_id)
        with pytest.raises(HTTPException) as required:
            auth_api.require_verified_email(user=unverified_user, db=db)
        assert required.value.status_code == 403
        verified_user = db.get(User, verified_user_id)
        assert auth_api.require_verified_email(user=verified_user, db=db).id == verified_user_id


def test_verification_contracts_redact_sensitive_values(monkeypatch, caplog):
    _configure_offline_verification(monkeypatch)
    user_id, _, email = _create_account()
    with TestClient(app) as client:
        request = client.post(
            "/auth/request-email-verification",
            json={"email": email},
        )
    with SessionLocal() as db:
        challenge = db.query(VerificationChallenge).filter_by(user_id=user_id).one()
        intent = db.query(VerificationDeliveryIntent).filter_by(
            challenge_id=challenge.id
        ).one()
        serialized = f"{request.text}\n{caplog.text}\n{intent!r}"
    assert email not in serialized
    assert SYNTHETIC_KEY_V1.hex() not in serialized
    assert "ciphertext" not in request.text
    assert "token" not in request.text


def test_frontend_verification_contract_does_not_persist_bearer_token():
    routes = (ROOT / "frontend" / "src" / "routes" / "AppRoutes.tsx").read_text(
        encoding="utf-8"
    )
    verify_page = (ROOT / "frontend" / "src" / "pages" / "VerifyEmail.tsx").read_text(
        encoding="utf-8"
    )
    request_page = (
        ROOT / "frontend" / "src" / "pages" / "RequestEmailVerification.tsx"
    ).read_text(encoding="utf-8")
    registration = (ROOT / "frontend" / "src" / "pages" / "Register.tsx").read_text(
        encoding="utf-8"
    )
    auth_context = (
        ROOT / "frontend" / "src" / "contexts" / "AuthContext.tsx"
    ).read_text(encoding="utf-8")
    api = (ROOT / "frontend" / "src" / "api" / "api.ts").read_text(
        encoding="utf-8"
    )

    assert 'path="/verify-email"' in routes
    assert 'path="/verify-email/request"' in routes
    assert "window.history.replaceState" in verify_page
    assert "consumptionStarted.current" in verify_page
    assert "verifyEmail(token)" in verify_page
    assert "localStorage" not in verify_page
    assert "sessionStorage" not in verify_page
    assert "localStorage" not in request_page
    assert 'navigate("/verify-email/request"' in registration
    assert "email_verified: boolean" in api
    assert "type SessionUser" in auth_context
    assert "export type AuthUser = SessionUser" in auth_context
