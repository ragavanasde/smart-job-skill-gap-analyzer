from __future__ import annotations

import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
import json
import secrets
import threading
import time
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.api import auth_api
from app.core.config import settings
from app.core.security import create_token, decode_token, hash_password, token_digest, verify_password
from tests.session_helpers import create_access_token
from app.db.database import SessionLocal, get_db
from app.main import app
from app.models.admin import AdminActivityLog
from app.models.auth import PasswordResetToken, RefreshToken
from app.models.user import Role, User
from app.services import password_recovery_service


OLD_PASSWORD = "OldPassword123!"
NEW_PASSWORD = "NewPassword456!"


@pytest.fixture
def recovery_accounts(monkeypatch):
    suffix = uuid4().hex
    urls: list[str] = []

    def capture_email(_name: str, _recipient: str, reset_url: str) -> None:
        urls.append(reset_url)

    monkeypatch.setattr(
        password_recovery_service.email_service,
        "send_password_reset_email",
        capture_email,
    )
    with SessionLocal() as db:
        admin = User(
            full_name="Recovery Administrator",
            email=f"recovery-admin-{suffix}@example.test",
            password_hash=hash_password(OLD_PASSWORD),
            role=Role.ADMIN,
            is_active=True,
        )
        candidate = User(
            full_name="Recovery Candidate",
            email=f"recovery-candidate-{suffix}@example.test",
            password_hash=hash_password(OLD_PASSWORD),
            role=Role.USER,
            is_active=True,
        )
        other = User(
            full_name="Other Candidate",
            email=f"recovery-other-{suffix}@example.test",
            password_hash=hash_password(OLD_PASSWORD),
            role=Role.USER,
            is_active=True,
        )
        db.add_all([admin, candidate, other])
        db.commit()
        ids = {"admin": admin.id, "candidate": candidate.id, "other": other.id}
        emails = {"admin": admin.email, "candidate": candidate.email, "other": other.email}

    yield {"ids": ids, "emails": emails, "urls": urls}

    with SessionLocal() as db:
        db.query(AdminActivityLog).filter(
            (AdminActivityLog.admin_user_id == ids["admin"])
            | (
                (AdminActivityLog.action == "password_recovery_initiated")
                & (AdminActivityLog.resource == "user")
                & (AdminActivityLog.resource_id.in_((ids["candidate"], ids["other"])))
            )
        ).delete(synchronize_session=False)
        from tests.session_helpers import remove_default_r13_subject_states

        remove_default_r13_subject_states(db.connection(), list(ids.values()))
        db.query(User).filter(User.id.in_(ids.values())).delete(synchronize_session=False)
        db.commit()


def _headers(user_id: int) -> dict[str, str]:
    token = create_access_token(user_id)
    return {"Authorization": f"Bearer {token}"}


def _token_from_url(url: str) -> str:
    return parse_qs(urlsplit(url).query)["token"][0]


def _request_public_recovery(client: TestClient, email: str) -> str:
    response = client.post("/auth/forgot-password", json={"email": email})
    assert response.status_code == 202
    assert set(response.json()) == {"message"}
    return response.json()["message"]


def _asgi_public_recovery(email: str, response_sent: threading.Event) -> tuple[int, dict]:
    """Invoke the ASGI app while observing the actual response-body send event."""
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
        if message["type"] == "http.response.body" and not message.get("more_body", False):
            response_sent.set()

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/auth/forgot-password",
        "raw_path": b"/auth/forgot-password",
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
        message["status"] for message in sent_messages if message["type"] == "http.response.start"
    )
    response_body = b"".join(
        message.get("body", b"")
        for message in sent_messages
        if message["type"] == "http.response.body"
    )
    return status_code, json.loads(response_body)


def _issue_token(user_id: int, *, expires_at: datetime | None = None) -> str:
    with SessionLocal() as db:
        user = db.query(User).filter(User.id == user_id).with_for_update().one()
        token = password_recovery_service.issue_reset_token(db, user)
        db.flush()
        if expires_at is not None:
            db.query(PasswordResetToken).filter(
                PasswordResetToken.token_hash == token_digest(token)
            ).update({PasswordResetToken.expires_at: expires_at})
        db.commit()
    return token


def _add_refresh_token(user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    with SessionLocal() as db:
        db.add(
            RefreshToken(
                user_id=user_id,
                token_hash=token_digest(token),
                expires_at=datetime.now(UTC) + timedelta(days=1),
            )
        )
        db.commit()
    return token


def test_admin_recovery_authorization_and_privileged_account_restriction(recovery_accounts):
    ids = recovery_accounts["ids"]
    endpoint = f"/admin/users/{ids['candidate']}/reset-password"
    with TestClient(app) as client:
        assert client.post(endpoint).status_code == 401
        assert client.post(endpoint, headers=_headers(ids["candidate"])).status_code == 403
        assert client.post(
            endpoint,
            headers=_headers(ids["candidate"]),
            json={"role": "admin"},
        ).status_code == 403
        privileged = client.post(
            f"/admin/users/{ids['admin']}/reset-password",
            headers=_headers(ids["admin"]),
        )
    assert privileged.status_code == 403
    assert recovery_accounts["urls"] == []


def test_admin_recovery_does_not_change_password_or_expose_credentials(recovery_accounts):
    ids = recovery_accounts["ids"]
    refresh_token = _add_refresh_token(ids["candidate"])
    response: object
    with TestClient(app) as client:
        response = client.post(
            f"/admin/users/{ids['candidate']}/reset-password",
            headers=_headers(ids["admin"]),
        )
    assert response.status_code == 200
    serialized = response.text.lower()
    assert "temporary_password" not in serialized
    assert "reset_url" not in serialized
    assert "token" not in serialized
    assert OLD_PASSWORD not in serialized
    assert len(recovery_accounts["urls"]) == 1

    token = _token_from_url(recovery_accounts["urls"][0])
    with SessionLocal() as db:
        candidate = db.get(User, ids["candidate"])
        stored = db.query(PasswordResetToken).filter_by(user_id=ids["candidate"]).one()
        refresh = db.query(RefreshToken).filter_by(token_hash=token_digest(refresh_token)).one()
        audit = db.query(AdminActivityLog).filter_by(
            action="password_recovery_initiated", resource_id=ids["candidate"]
        ).one()
        assert verify_password(OLD_PASSWORD, candidate.password_hash)
        assert stored.token_hash == token_digest(token)
        assert stored.token_hash != token
        assert refresh.revoked_at is not None
        audit_text = f"{audit.detail}{audit.metadata_json}"
        assert token not in audit_text
        assert OLD_PASSWORD not in audit_text
        assert recovery_accounts["emails"]["candidate"] not in audit_text


def test_reset_token_uses_at_least_256_bits_and_fifteen_minute_expiry(recovery_accounts):
    user_id = recovery_accounts["ids"]["candidate"]
    token = _issue_token(user_id)
    padded = token + "=" * (-len(token) % 4)
    assert len(base64.urlsafe_b64decode(padded)) >= 32
    with SessionLocal() as db:
        stored = db.query(PasswordResetToken).filter_by(token_hash=token_digest(token)).one()
        lifetime = stored.expires_at - stored.created_at
    assert timedelta(minutes=14, seconds=55) <= lifetime <= timedelta(minutes=15, seconds=5)


def test_public_recovery_is_generic_uses_trusted_url_and_persists_only_digest(recovery_accounts):
    with TestClient(app) as client:
        known = _request_public_recovery(client, recovery_accounts["emails"]["candidate"])
        unknown = _request_public_recovery(client, f"unknown-{uuid4().hex}@example.test")
        hostile = client.post(
            "/auth/forgot-password",
            json={"email": recovery_accounts["emails"]["other"]},
            headers={"host": "evil.example", "x-forwarded-host": "evil.example"},
        )
    assert hostile.status_code == 202
    assert hostile.json()["message"] == known == unknown
    assert len(recovery_accounts["urls"]) == 2
    for url in recovery_accounts["urls"]:
        assert url.startswith(f"{settings.FRONTEND_URL.rstrip('/')}/reset-password?token=")
        assert "evil.example" not in url
    token = _token_from_url(recovery_accounts["urls"][0])
    with SessionLocal() as db:
        row = db.query(PasswordResetToken).filter_by(token_hash=token_digest(token)).one()
        assert row.token_hash != token


def test_public_recovery_responses_match_for_eligible_missing_and_ineligible_accounts(
    recovery_accounts,
):
    with TestClient(app) as client:
        eligible_message = _request_public_recovery(
            client, recovery_accounts["emails"]["candidate"]
        )
        admin_message = _request_public_recovery(client, recovery_accounts["emails"]["admin"])
        missing_message = _request_public_recovery(client, f"missing-{uuid4().hex}@example.test")
    assert eligible_message == admin_message == missing_message
    assert len(recovery_accounts["urls"]) == 1


def test_response_is_transmitted_before_background_recovery_starts(
    recovery_accounts, monkeypatch
):
    response_sent = threading.Event()
    processing_started = threading.Event()

    def observe_background(email: str) -> None:
        assert email == recovery_accounts["emails"]["candidate"]
        assert response_sent.is_set()
        processing_started.set()

    monkeypatch.setattr(auth_api, "process_public_password_recovery", observe_background)
    status_code, body = _asgi_public_recovery(
        recovery_accounts["emails"]["candidate"], response_sent
    )
    assert status_code == 202
    assert body == {"message": password_recovery_service.GENERIC_RECOVERY_MESSAGE}
    assert processing_started.is_set()


@pytest.mark.parametrize("delivery_outcome", ["slow", "failure"])
def test_slow_or_failing_smtp_starts_only_after_public_response_transmission(
    recovery_accounts, monkeypatch, delivery_outcome
):
    response_sent = threading.Event()
    smtp_started = threading.Event()

    def controlled_delivery(_name: str, _recipient: str, _reset_url: str) -> None:
        assert response_sent.is_set()
        smtp_started.set()
        if delivery_outcome == "slow":
            time.sleep(0.1)
            return
        raise RuntimeError("synthetic SMTP failure")

    monkeypatch.setattr(
        password_recovery_service.email_service,
        "send_password_reset_email",
        controlled_delivery,
    )
    status_code, body = _asgi_public_recovery(
        recovery_accounts["emails"]["candidate"], response_sent
    )
    assert status_code == 202
    assert body == {"message": password_recovery_service.GENERIC_RECOVERY_MESSAGE}
    assert smtp_started.is_set()
    with SessionLocal() as db:
        token_count = db.query(PasswordResetToken).filter_by(
            user_id=recovery_accounts["ids"]["candidate"]
        ).count()
    assert token_count == (1 if delivery_outcome == "slow" else 0)


def test_background_recovery_uses_and_closes_a_fresh_database_session(
    recovery_accounts, monkeypatch
):
    created_sessions: list[int] = []
    closed_sessions: list[int] = []
    real_session_factory = password_recovery_service.SessionLocal

    def tracked_session_factory():
        session = real_session_factory()
        session_identity = id(session)
        created_sessions.append(session_identity)
        real_close = session.close

        def tracked_close() -> None:
            closed_sessions.append(session_identity)
            real_close()

        session.close = tracked_close  # type: ignore[method-assign]
        return session

    def forbidden_request_session():
        raise AssertionError("public recovery must not resolve the request-scoped database dependency")
        yield  # pragma: no cover

    monkeypatch.setattr(password_recovery_service, "SessionLocal", tracked_session_factory)
    app.dependency_overrides[get_db] = forbidden_request_session
    try:
        with TestClient(app) as client:
            response = client.post(
                "/auth/forgot-password",
                json={"email": recovery_accounts["emails"]["candidate"]},
            )
    finally:
        app.dependency_overrides.pop(get_db, None)
    assert response.status_code == 202
    assert len(created_sessions) == 1
    assert closed_sessions == created_sessions


def test_previous_token_is_invalidated_and_cannot_reset_another_user(recovery_accounts):
    ids = recovery_accounts["ids"]
    with TestClient(app) as client:
        _request_public_recovery(client, recovery_accounts["emails"]["candidate"])
        first = _token_from_url(recovery_accounts["urls"][-1])
        _request_public_recovery(client, recovery_accounts["emails"]["candidate"])
        second = _token_from_url(recovery_accounts["urls"][-1])
        rejected = client.post(
            "/auth/reset-password",
            json={"token": first, "password": NEW_PASSWORD, "confirm_password": NEW_PASSWORD},
        )
        accepted = client.post(
            "/auth/reset-password",
            json={"token": second, "password": NEW_PASSWORD, "confirm_password": NEW_PASSWORD},
        )
    assert rejected.status_code == 400
    assert accepted.status_code == 200
    with SessionLocal() as db:
        candidate = db.get(User, ids["candidate"])
        other = db.get(User, ids["other"])
        assert verify_password(NEW_PASSWORD, candidate.password_hash)
        assert verify_password(OLD_PASSWORD, other.password_hash)


def test_successful_reset_is_single_use_changes_login_and_revokes_sessions(recovery_accounts):
    ids = recovery_accounts["ids"]
    token = _issue_token(ids["candidate"])
    payload = {"token": token, "password": NEW_PASSWORD, "confirm_password": NEW_PASSWORD}
    with TestClient(app) as session_client:
        login = session_client.post(
            "/auth/login",
            json={"email": recovery_accounts["emails"]["candidate"], "password": OLD_PASSWORD},
        )
        assert login.status_code == 200
        refresh_token = session_client.cookies.get("sjsg_refresh")
        csrf_token = session_client.cookies.get("sjsg_csrf")
        assert refresh_token and csrf_token

        reset = session_client.post("/auth/reset-password", json=payload)
        replay = session_client.post("/auth/reset-password", json=payload)
        revoked_refresh = session_client.post(
            "/auth/refresh", headers={"X-CSRF-Token": csrf_token}
        )

    # A JSON body is never converted into a cookie credential. Use a fresh
    # client so no valid cookie can turn this legacy-contract assertion into a
    # CSRF assertion.
    with TestClient(app) as legacy_client:
        legacy_refresh = legacy_client.post(
            "/auth/refresh", json={"refresh_token": refresh_token}
        )

    with TestClient(app) as login_client:
        old_login = login_client.post(
            "/auth/login",
            json={"email": recovery_accounts["emails"]["candidate"], "password": OLD_PASSWORD},
        )
        new_login = login_client.post(
            "/auth/login",
            json={"email": recovery_accounts["emails"]["candidate"], "password": NEW_PASSWORD},
        )
    assert reset.status_code == 200
    assert replay.status_code == 400
    assert old_login.status_code == 401
    assert new_login.status_code == 200
    assert revoked_refresh.status_code == 401
    assert legacy_refresh.status_code == 401


@pytest.mark.parametrize("kind", ["invalid", "expired"])
def test_invalid_or_expired_reset_does_not_change_password(recovery_accounts, kind):
    ids = recovery_accounts["ids"]
    token = "x" * 43
    if kind == "expired":
        token = _issue_token(ids["candidate"], expires_at=datetime.now(UTC) - timedelta(seconds=1))
    with TestClient(app) as client:
        response = client.post(
            "/auth/reset-password",
            json={"token": token, "password": NEW_PASSWORD, "confirm_password": NEW_PASSWORD},
        )
    assert response.status_code == 400
    with SessionLocal() as db:
        assert verify_password(OLD_PASSWORD, db.get(User, ids["candidate"]).password_hash)


def test_oversized_bcrypt_password_is_rejected_without_truncation(recovery_accounts):
    ids = recovery_accounts["ids"]
    token = _issue_token(ids["candidate"])
    oversized = "A1!" + "é" * 35
    assert len(oversized) < 128 and len(oversized.encode("utf-8")) > 72
    with TestClient(app) as client:
        response = client.post(
            "/auth/reset-password",
            json={"token": token, "password": oversized, "confirm_password": oversized},
        )
    assert response.status_code == 422
    with SessionLocal() as db:
        assert verify_password(OLD_PASSWORD, db.get(User, ids["candidate"]).password_hash)
        assert db.query(PasswordResetToken).filter_by(token_hash=token_digest(token)).one().used_at is None


def test_email_failure_rolls_back_token_changes_and_admin_session_revocation(
    recovery_accounts, monkeypatch, caplog
):
    ids = recovery_accounts["ids"]
    old_token = _issue_token(ids["candidate"])
    refresh_token = _add_refresh_token(ids["candidate"])

    failed_urls: list[str] = []

    def fail_delivery(_name: str, _recipient: str, reset_url: str) -> None:
        failed_urls.append(reset_url)
        raise RuntimeError("synthetic delivery failure containing no credentials")

    monkeypatch.setattr(
        password_recovery_service.email_service,
        "send_password_reset_email",
        fail_delivery,
    )
    with TestClient(app) as client:
        public = client.post(
            "/auth/forgot-password", json={"email": recovery_accounts["emails"]["candidate"]}
        )
        admin = client.post(
            f"/admin/users/{ids['candidate']}/reset-password",
            headers=_headers(ids["admin"]),
        )
    assert public.status_code == 202
    assert set(public.json()) == {"message"}
    assert admin.status_code == 503
    assert "token" not in admin.text.lower()
    log_text = caplog.text
    for reset_url in failed_urls:
        assert _token_from_url(reset_url) not in log_text
    assert OLD_PASSWORD not in log_text
    assert NEW_PASSWORD not in log_text
    with SessionLocal() as db:
        reset_rows = db.query(PasswordResetToken).filter_by(user_id=ids["candidate"]).all()
        refresh = db.query(RefreshToken).filter_by(token_hash=token_digest(refresh_token)).one()
        assert len(reset_rows) == 1
        assert reset_rows[0].token_hash == token_digest(old_token)
        assert reset_rows[0].used_at is None
        assert refresh.revoked_at is None
        assert db.query(AdminActivityLog).filter_by(
            action="password_recovery_initiated", resource_id=ids["candidate"]
        ).count() == 0


def test_concurrent_redemption_succeeds_at_most_once(recovery_accounts):
    token = _issue_token(recovery_accounts["ids"]["candidate"])
    payload = {"token": token, "password": NEW_PASSWORD, "confirm_password": NEW_PASSWORD}

    def redeem() -> int:
        with TestClient(app) as client:
            return client.post("/auth/reset-password", json=payload).status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        statuses = list(executor.map(lambda _index: redeem(), range(2)))
    assert sorted(statuses) == [200, 400]


def test_concurrent_refresh_cannot_bypass_password_reset_revocation(recovery_accounts):
    ids = recovery_accounts["ids"]
    reset_token = _issue_token(ids["candidate"])
    refresh_token = _add_refresh_token(ids["candidate"])

    def redeem() -> tuple[str, int, dict]:
        with TestClient(app) as client:
            response = client.post(
                "/auth/reset-password",
                json={
                    "token": reset_token,
                    "password": NEW_PASSWORD,
                    "confirm_password": NEW_PASSWORD,
                },
            )
            return "reset", response.status_code, response.json()

    def rotate() -> tuple[str, int, dict]:
        with TestClient(app) as client:
            response = client.post("/auth/refresh", json={"refresh_token": refresh_token})
            return "refresh", response.status_code, response.json()

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda function: function(), (redeem, rotate)))
    by_name = {name: (status_code, body) for name, status_code, body in results}
    assert by_name["reset"][0] == 200
    assert by_name["refresh"][0] in {200, 401}
    if by_name["refresh"][0] == 200:
        rotated_token = by_name["refresh"][1]["refresh_token"]
        with TestClient(app) as client:
            assert client.post("/auth/refresh", json={"refresh_token": rotated_token}).status_code == 401


def test_concurrent_old_password_login_cannot_bypass_reset_revocation(recovery_accounts):
    ids = recovery_accounts["ids"]
    reset_token = _issue_token(ids["candidate"])

    def redeem() -> tuple[str, int, dict]:
        with TestClient(app) as client:
            response = client.post(
                "/auth/reset-password",
                json={
                    "token": reset_token,
                    "password": NEW_PASSWORD,
                    "confirm_password": NEW_PASSWORD,
                },
            )
            return "reset", response.status_code, response.json()

    def old_login() -> tuple[str, int, dict]:
        with TestClient(app) as client:
            response = client.post(
                "/auth/login",
                json={
                    "email": recovery_accounts["emails"]["candidate"],
                    "password": OLD_PASSWORD,
                },
            )
            return "login", response.status_code, response.json()

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda function: function(), (redeem, old_login)))
    by_name = {name: (status_code, body) for name, status_code, body in results}
    assert by_name["reset"][0] == 200
    assert by_name["login"][0] in {200, 401}
    if by_name["login"][0] == 200:
        access_token = by_name["login"][1]["access_token"]
        with TestClient(app) as client:
            assert client.get(
                "/auth/me",
                headers={"Authorization": f"Bearer {access_token}"},
            ).status_code == 401


def test_existing_login_refresh_rotation_and_logout_remain_functional(recovery_accounts):
    with TestClient(app) as client:
        login = client.post(
            "/auth/login",
            json={
                "email": recovery_accounts["emails"]["candidate"],
                "password": OLD_PASSWORD,
            },
        )
        assert login.status_code == 200
        assert "refresh_token" not in login.json()
        csrf = client.cookies.get("sjsg_csrf")
        rotated = client.post("/auth/refresh", headers={"X-CSRF-Token": csrf})
        assert rotated.status_code == 200
        assert "refresh_token" not in rotated.json()
        csrf = client.cookies.get("sjsg_csrf")
        logout = client.post("/auth/logout", headers={"X-CSRF-Token": csrf})
        assert logout.status_code == 204
        assert client.post("/auth/refresh", headers={"X-CSRF-Token": csrf}).status_code == 401


def test_database_commit_failure_rolls_back_recovery_changes(recovery_accounts):
    ids = recovery_accounts["ids"]
    old_token = _issue_token(ids["candidate"])

    def failing_database():
        db = SessionLocal()
        db.commit = lambda: (_ for _ in ()).throw(SQLAlchemyError("synthetic commit failure"))  # type: ignore[method-assign]
        try:
            yield db
        finally:
            db.rollback()
            db.close()

    app.dependency_overrides[get_db] = failing_database
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.post(
                f"/admin/users/{ids['candidate']}/reset-password",
                headers=_headers(ids["admin"]),
            )
    finally:
        app.dependency_overrides.pop(get_db, None)
    assert response.status_code == 503
    with SessionLocal() as db:
        rows = db.query(PasswordResetToken).filter_by(user_id=ids["candidate"]).all()
        assert len(rows) == 1
        assert rows[0].token_hash == token_digest(old_token)
        assert rows[0].used_at is None


def test_access_tokens_are_bounded_to_fifteen_minutes(recovery_accounts):
    token = create_access_token(recovery_accounts["ids"]["candidate"])
    payload = decode_token(token, "access")
    assert payload["exp"] - payload["iat"] <= 15 * 60
