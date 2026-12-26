from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
import secrets
from uuid import uuid4

import pytest
from fastapi import HTTPException, Request, Response
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.security import decode_token, hash_password, token_digest
from app.db.database import SessionLocal
from app.main import app
from app.models.auth import PasswordResetToken
from app.models.identity import (
    AuthenticationAbuseBucket,
    AuthenticationSession,
    SecurityEvent,
)
from app.models.user import Role, User
from app.services.authentication_abuse_service import digest_identifier
from app.services.authentication_session_service import (
    _scoped_auth_identifier,
    set_session_cookies,
)
from tests.session_helpers import create_access_token


PASSWORD = "SessionPassword123!"


def _namespace_request(value: str) -> Request:
    return Request({
        "type": "http",
        "method": "POST",
        "path": "/auth/login",
        "headers": [(b"x-sjsg-e2e-auth-namespace", value.encode("ascii"))],
        "client": ("127.0.0.1", 50000),
    })


def test_e2e_auth_namespace_requires_exact_isolated_configuration(monkeypatch):
    request = _namespace_request("a" * 32)
    with pytest.raises(HTTPException) as blocked:
        _scoped_auth_identifier(request, "candidate@example.test")
    assert blocked.value.status_code == 403

    monkeypatch.setenv("SJSG_ISOLATED_E2E", "1")
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(
        settings,
        "DATABASE_URL",
        "postgresql+psycopg2://sjsg_test@127.0.0.1:55432/sjsg_e2e_r7_isolated",
    )
    scoped = _scoped_auth_identifier(request, "candidate@example.test")
    assert scoped != "candidate@example.test"
    assert scoped.endswith(":candidate@example.test")

    # E1 catalog runs use a unique current-schema disposable database.  The
    # same strict loopback/role/passwordless identity contract applies, but it
    # is admitted only when the runner explicitly selects the E1 profile.
    monkeypatch.setenv("SJSG_E2E_FIXTURE_PROFILE", "E1")
    monkeypatch.setattr(
        settings,
        "DATABASE_URL",
        "postgresql+psycopg2://sjsg_test@127.0.0.1:55432/sjsg_e2e_catalog_0123456789abcdef",
    )
    catalog_scoped = _scoped_auth_identifier(request, "candidate@example.test")
    assert catalog_scoped.endswith(":candidate@example.test")

    monkeypatch.delenv("SJSG_E2E_FIXTURE_PROFILE")
    with pytest.raises(HTTPException) as unprofiled_catalog:
        _scoped_auth_identifier(request, "candidate@example.test")
    assert unprofiled_catalog.value.status_code == 403

    with pytest.raises(HTTPException) as malformed:
        _scoped_auth_identifier(_namespace_request("not-a-valid-namespace"), "candidate@example.test")
    assert malformed.value.status_code == 403


@pytest.fixture
def session_user():
    email = f"r42-{uuid4().hex}@example.com"
    with SessionLocal() as db:
        user = User(
            full_name="R4.2 Session User",
            email=email,
            password_hash=hash_password(PASSWORD),
            role=Role.USER,
            is_active=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        user_id = user.id
    yield {"id": user_id, "email": email}
    with SessionLocal() as db:
        # Security-event user references are SET NULL on account deletion so
        # delete this fixture's events first; otherwise they survive and make
        # the guarded identity downgrade correctly refuse the populated table.
        db.query(SecurityEvent).filter(
            (SecurityEvent.user_id == user_id)
            | (SecurityEvent.actor_user_id == user_id)
        ).delete(synchronize_session=False)
        # Migration 20 creates a restrictive privacy-subject row for every
        # account.  Remove only an untouched synthetic default before deleting
        # the user; meaningful privacy evidence must fail closed.
        from tests.session_helpers import remove_default_r13_subject_states

        remove_default_r13_subject_states(db.connection(), [user_id])
        row = db.get(User, user_id)
        if row is not None:
            db.delete(row)
        db.commit()


def _login(client: TestClient, email: str):
    return client.post("/auth/login", json={"email": email, "password": PASSWORD})


def _csrf(client: TestClient) -> str:
    token = client.cookies.get("sjsg_csrf")
    assert token
    return token


def test_login_issues_live_access_and_digest_only_opaque_refresh(session_user):
    with TestClient(app) as client:
        response = _login(client, session_user["email"])
        assert response.status_code == 200
        body = response.json()
        assert "refresh_token" not in body
        refresh = client.cookies.get("sjsg_refresh")
        assert refresh and refresh.count(".") == 0
        assert len(refresh) >= 43
        cookie_headers = "\n".join(response.headers.get_list("set-cookie"))
        assert "HttpOnly" in cookie_headers
        assert "SameSite=lax" in cookie_headers
        assert "Path=/" in cookie_headers

        payload = decode_token(body["access_token"], "access")
        assert payload["sub"] == str(session_user["id"])
        assert payload["sid"] and payload["sv"] == 0
        assert payload["iss"] == "sjsg-api" and payload["aud"] == "sjsg-web"
        assert client.get(
            "/auth/me",
            headers={"Authorization": f"Bearer {body['access_token']}"},
        ).status_code == 200

    with SessionLocal() as db:
        stored = db.query(AuthenticationSession).filter_by(user_id=session_user["id"]).one()
        assert stored.refresh_token_hash == token_digest(refresh)
        assert refresh not in repr(stored.__dict__)


def test_origin_csrf_cors_and_legacy_refresh_are_fail_closed(session_user):
    with TestClient(app) as client:
        hostile = client.post(
            "/auth/login",
            json={"email": session_user["email"], "password": PASSWORD},
            headers={"Origin": "https://attacker.example"},
        )
        missing = client.post(
            "/auth/login",
            json={"email": session_user["email"], "password": PASSWORD},
            headers={"X-Test-Omit-Origin": "1"},
        )
        assert hostile.status_code == missing.status_code == 403

        login = _login(client, session_user["email"])
        assert login.status_code == 200
        assert client.post("/auth/refresh").status_code == 403
        assert client.post(
            "/auth/refresh", headers={"X-CSRF-Token": "wrong"}
        ).status_code == 403
        assert client.post(
            "/auth/refresh", headers={"X-CSRF-Token": _csrf(client)}
        ).status_code == 200

    with TestClient(app) as legacy_client:
        legacy = legacy_client.post(
            "/auth/refresh", json={"refresh_token": "x" * 64}
        )
        assert legacy.status_code == 401

        exact = legacy_client.options(
            "/auth/refresh",
            headers={
                "Origin": "http://testserver",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "X-CSRF-Token",
            },
        )
        hostile_cors = legacy_client.options(
            "/auth/refresh",
            headers={
                "Origin": "https://attacker.example",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert exact.headers["access-control-allow-origin"] == "http://testserver"
        assert "access-control-allow-origin" not in hostile_cors.headers


def test_concurrent_refresh_has_one_success_and_one_safe_conflict(session_user):
    with TestClient(app) as client:
        login = _login(client, session_user["email"])
        assert login.status_code == 200
        refresh = client.cookies.get("sjsg_refresh")
        csrf = _csrf(client)

    def rotate() -> tuple[int, dict]:
        with TestClient(app) as concurrent_client:
            concurrent_client.cookies.set("sjsg_refresh", refresh)
            concurrent_client.cookies.set("sjsg_csrf", csrf)
            response = concurrent_client.post(
                "/auth/refresh", headers={"X-CSRF-Token": csrf}
            )
            return response.status_code, response.json()

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: rotate(), range(2)))
    assert sorted(status for status, _ in results) == [200, 409]
    assert sum("access_token" in body for _, body in results) == 1

    with SessionLocal() as db:
        session = db.query(AuthenticationSession).filter_by(user_id=session_user["id"]).one()
        assert session.revoked_at is None
        assert session.previous_refresh_token_hash == token_digest(refresh)


def test_known_predecessor_reuse_revokes_but_unknown_token_does_not(session_user):
    with TestClient(app) as client:
        login = _login(client, session_user["email"])
        access = login.json()["access_token"]
        predecessor = client.cookies.get("sjsg_refresh")
        predecessor_csrf = _csrf(client)
        assert client.post(
            "/auth/refresh", headers={"X-CSRF-Token": predecessor_csrf}
        ).status_code == 200

    with SessionLocal() as db:
        session = db.query(AuthenticationSession).filter_by(user_id=session_user["id"]).one()
        session.previous_rotated_at = datetime.now(UTC) - timedelta(seconds=6)
        session_id = session.id
        db.commit()

    with TestClient(app) as attacker:
        attacker.cookies.set("sjsg_refresh", predecessor)
        attacker.cookies.set("sjsg_csrf", predecessor_csrf)
        reuse = attacker.post(
            "/auth/refresh", headers={"X-CSRF-Token": predecessor_csrf}
        )
        assert reuse.status_code == 401
        assert "access_token" not in reuse.text

    with SessionLocal() as db:
        session = db.get(AuthenticationSession, session_id)
        assert session.revoked_at is not None and session.reuse_detected_at is not None
        event = db.query(SecurityEvent).filter_by(
            target_identifier=session_id,
            event_type="refresh_predecessor_reuse",
        ).one()
        assert predecessor not in repr(event.redacted_metadata)

    with TestClient(app) as client:
        assert client.get(
            "/auth/me", headers={"Authorization": f"Bearer {access}"}
        ).status_code == 401
        second_login = _login(client, session_user["email"])
        assert second_login.status_code == 200
        active_sid = decode_token(second_login.json()["access_token"], "access")["sid"]
        client.cookies.set("sjsg_refresh", secrets.token_urlsafe(32))
        assert client.post(
            "/auth/refresh", headers={"X-CSRF-Token": _csrf(client)}
        ).status_code == 401

    with SessionLocal() as db:
        assert db.get(AuthenticationSession, active_sid).revoked_at is None


def test_logout_all_role_change_and_disablement_invalidate_access(session_user):
    with TestClient(app) as first, TestClient(app) as second:
        first_login = _login(first, session_user["email"])
        second_login = _login(second, session_user["email"])
        first_access = first_login.json()["access_token"]
        second_access = second_login.json()["access_token"]
        assert first.post(
            "/auth/logout", headers={"X-CSRF-Token": _csrf(first)}
        ).status_code == 204
        assert first.get(
            "/auth/me", headers={"Authorization": f"Bearer {first_access}"}
        ).status_code == 401
        assert second.get(
            "/auth/me", headers={"Authorization": f"Bearer {second_access}"}
        ).status_code == 200
        assert second.post(
            "/auth/logout-all",
            headers={
                "Authorization": f"Bearer {second_access}",
                "X-CSRF-Token": _csrf(second),
            },
        ).status_code == 204
        assert second.get(
            "/auth/me", headers={"Authorization": f"Bearer {second_access}"}
        ).status_code == 401

    with SessionLocal() as db:
        user = db.get(User, session_user["id"])
        assert user.security_version == 1

        admin = User(
            full_name="R4.2 Admin",
            email=f"r42-admin-{uuid4().hex}@example.com",
            password_hash=hash_password(PASSWORD),
            role=Role.ADMIN,
            is_active=True,
        )
        db.add(admin)
        db.commit()
        admin_id = admin.id
    admin_token = create_access_token(admin_id)
    user_token = create_access_token(session_user["id"])
    with TestClient(app) as client:
        changed = client.patch(
            f"/admin/users/{session_user['id']}",
            json={"role": "admin"},
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert changed.status_code == 200
        assert client.get(
            "/auth/me", headers={"Authorization": f"Bearer {user_token}"}
        ).status_code == 401
        disabled = client.patch(
            f"/admin/users/{session_user['id']}",
            json={"is_active": False},
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert disabled.status_code == 200

    with SessionLocal() as db:
        user = db.get(User, session_user["id"])
        assert user.security_version == 3 and not user.is_active
        from tests.session_helpers import remove_default_r13_subject_states

        remove_default_r13_subject_states(db.connection(), [admin_id])
        db.delete(db.get(User, admin_id))
        db.commit()


def test_approved_login_throttle_and_proxy_header_ignoring(session_user):
    with TestClient(app) as client:
        statuses = [
            client.post(
                "/auth/login",
                json={"email": session_user["email"], "password": "wrong"},
                headers={"X-Forwarded-For": f"203.0.113.{index}"},
            ).status_code
            for index in range(6)
        ]
    assert statuses == [401, 401, 401, 401, 401, 429]

    key = settings.AUTH_ABUSE_HMAC_KEY.get_secret_value()
    expected_network_digest = digest_identifier(
        secret=key,
        scope="NETWORK",
        action="LOGIN",
        canonical_identifier="testclient",
        forbidden_secrets=(settings.JWT_SECRET_KEY,),
    )
    forwarded_digest = digest_identifier(
        secret=key,
        scope="NETWORK",
        action="LOGIN",
        canonical_identifier="203.0.113.5",
        forbidden_secrets=(settings.JWT_SECRET_KEY,),
    )
    with SessionLocal() as db:
        network = db.query(AuthenticationAbuseBucket).filter_by(
            scope="NETWORK", action="LOGIN"
        ).one()
        assert network.identifier_digest == expected_network_digest
        assert network.identifier_digest != forwarded_digest
        assert session_user["email"] not in repr(network.__dict__)


def test_password_reset_revokes_live_sessions_and_increments_version(session_user):
    access = create_access_token(session_user["id"])
    reset_token = secrets.token_urlsafe(32)
    with SessionLocal() as db:
        db.add(
            PasswordResetToken(
                user_id=session_user["id"],
                token_hash=token_digest(reset_token),
                expires_at=datetime.now(UTC) + timedelta(minutes=10),
            )
        )
        db.commit()

    with TestClient(app) as client:
        reset = client.post(
            "/auth/reset-password",
            json={
                "token": reset_token,
                "password": "ReplacementPassword123!",
                "confirm_password": "ReplacementPassword123!",
            },
        )
        assert reset.status_code == 200
        assert client.get(
            "/auth/me", headers={"Authorization": f"Bearer {access}"}
        ).status_code == 401

    with SessionLocal() as db:
        user = db.get(User, session_user["id"])
        session = db.query(AuthenticationSession).filter_by(user_id=user.id).one()
        assert user.security_version == 1
        assert session.revoked_at is not None


def test_recovery_and_refresh_throttles_use_approved_buckets(session_user):
    missing_email = f"missing-{uuid4().hex}@example.com"
    with TestClient(app) as client:
        recovery_statuses = [
            client.post("/auth/forgot-password", json={"email": missing_email}).status_code
            for _ in range(4)
        ]
        assert recovery_statuses == [202, 202, 202, 429]

        assert _login(client, session_user["email"]).status_code == 200
        refresh_statuses = [client.post("/auth/refresh").status_code for _ in range(11)]
        assert refresh_statuses[:10] == [403] * 10
        assert refresh_statuses[10] == 429

    with SessionLocal() as db:
        account_recovery = db.query(AuthenticationAbuseBucket).filter_by(
            scope="ACCOUNT", action="RECOVERY"
        ).one()
        session_refresh = db.query(AuthenticationAbuseBucket).filter_by(
            scope="SESSION", action="REFRESH"
        ).one()
        assert account_recovery.attempt_count == 4
        assert session_refresh.attempt_count == 11


def test_authentication_validation_responses_redact_secrets(session_user):
    password_secret = "SensitivePasswordValue!123" * 10
    reset_secret = "sensitive-reset-token"
    with TestClient(app) as client:
        login = client.post(
            "/auth/login",
            json={"email": session_user["email"], "password": password_secret},
        )
        reset = client.post(
            "/auth/reset-password",
            json={
                "token": reset_secret,
                "password": PASSWORD,
                "confirm_password": PASSWORD,
            },
        )
    assert login.status_code == reset.status_code == 422
    assert password_secret not in login.text
    assert reset_secret not in reset.text


def test_production_cookie_profile_is_secure_host_only_and_http_only(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    response = Response()
    set_session_cookies(response, "opaque-refresh", "bound-csrf")
    cookies = response.headers.getlist("set-cookie")
    refresh = next(item for item in cookies if item.startswith("__Host-sjsg_refresh="))
    csrf = next(item for item in cookies if item.startswith("__Host-sjsg_csrf="))
    assert "HttpOnly" in refresh and "Secure" in refresh and "Path=/" in refresh
    assert "SameSite=lax" in refresh and "Domain=" not in refresh
    assert "Secure" in csrf and "HttpOnly" not in csrf and "Domain=" not in csrf
