from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import uuid4

import pyotp
import pytest
from fastapi import Response
from fastapi.testclient import TestClient
from sqlalchemy import or_

from app.core.config import settings
from app.core.security import decode_token, hash_password
from app.db.database import SessionLocal
from app.main import app
from app.models.identity import (
    AuthenticationAbuseBucket,
    AuthenticationSession,
    MfaAuthenticationChallenge,
    MfaFactor,
    MfaRecoveryCode,
    SecurityEvent,
)
from app.models.user import Role, User
from app.services.mfa_authentication_service import (
    LoginChallengeIssued,
    MfaLoginError,
    begin_password_login,
    clear_mfa_challenge_cookies,
    mfa_challenge_cookie_name,
    mfa_challenge_csrf_cookie_name,
    set_mfa_challenge_cookies,
    verify_login_challenge,
)
from app.services.mfa_enrollment_service import (
    confirm_totp_enrollment,
    start_totp_enrollment,
)
import app.services.mfa_authentication_service as mfa_login_service


PASSWORD = "R5.3-Mfa-Login-Password!"


@pytest.fixture(autouse=True)
def _enable_offline_mfa(monkeypatch):
    monkeypatch.setattr(settings, "MFA_AUTHENTICATION_ENABLED", True)


@pytest.fixture
def login_user():
    email = f"mfa-login-{uuid4().hex}@example.test"
    with SessionLocal() as db:
        user = User(
            full_name="Synthetic MFA Login User",
            email=email,
            password_hash=hash_password(PASSWORD),
            role=Role.USER,
            is_active=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        user_id = user.id
    try:
        yield {"id": user_id, "email": email}
    finally:
        with SessionLocal() as db:
            db.query(SecurityEvent).filter(
                or_(
                    SecurityEvent.user_id == user_id,
                    SecurityEvent.actor_user_id == user_id,
                )
            ).delete(synchronize_session=False)
            from tests.session_helpers import remove_default_r13_subject_states

            remove_default_r13_subject_states(db.connection(), [user_id])
            db.query(User).filter(User.id == user_id).delete(synchronize_session=False)
            db.commit()


def _totp(secret: str, instant: datetime) -> str:
    return pyotp.TOTP(secret, digits=6, interval=30).at(instant)


def _enroll(user_id: int, *, instant: datetime | None = None):
    enrollment_time = instant or datetime.now(UTC) - timedelta(minutes=2)
    with SessionLocal() as db:
        pending = start_totp_enrollment(
            db, user_id=user_id, password=PASSWORD, now=enrollment_time
        )
        db.commit()
    with SessionLocal() as db:
        codes = confirm_totp_enrollment(
            db,
            user_id=user_id,
            code=_totp(pending.secret, enrollment_time),
            now=enrollment_time,
        )
        db.commit()
    return pending, codes


def _begin(client: TestClient, email: str):
    response = client.post(
        "/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert response.status_code == 202, response.text
    raw = client.cookies.get(mfa_challenge_cookie_name())
    csrf = client.cookies.get(mfa_challenge_csrf_cookie_name())
    assert raw and csrf
    return response, raw, csrf


def _verify_totp(client: TestClient, secret: str, csrf: str, instant: datetime | None = None):
    return client.post(
        "/auth/mfa/verify",
        headers={"X-CSRF-Token": csrf},
        json={"totp_code": _totp(secret, instant or datetime.now(UTC))},
    )


def test_password_success_creates_only_digest_challenge_then_mfa_session(login_user):
    pending, _ = _enroll(login_user["id"])
    with TestClient(app) as client:
        challenge_response, raw, csrf = _begin(client, login_user["email"])
        body = challenge_response.json()
        assert body == {
            "mfa_required": True,
            "expires_in": 300,
            "csrf_token": csrf,
        }
        assert "access_token" not in body and "refresh_token" not in body
        assert client.cookies.get("sjsg_refresh") is None
        cookie_headers = "\n".join(challenge_response.headers.get_list("set-cookie"))
        challenge_cookie = next(
            item for item in cookie_headers.splitlines()
            if item.startswith("sjsg_mfa_challenge=")
        )
        assert "HttpOnly" in challenge_cookie and "SameSite=lax" in challenge_cookie

        with SessionLocal() as db:
            challenge = db.query(MfaAuthenticationChallenge).filter_by(
                user_id=login_user["id"]
            ).one()
            assert challenge.token_hash != raw
            assert raw not in repr(challenge.__dict__)
            assert db.query(AuthenticationSession).filter_by(
                user_id=login_user["id"]
            ).count() == 0

        proof = _totp(pending.secret, datetime.now(UTC))
        verified = client.post(
            "/auth/mfa/verify",
            headers={"X-CSRF-Token": csrf},
            json={"totp_code": proof},
        )
        assert verified.status_code == 200, verified.text
        assert verified.json()["access_token"]
        assert client.cookies.get("sjsg_refresh")
        assert client.cookies.get("sjsg_mfa_challenge") is None

    with SessionLocal() as db:
        challenge = db.query(MfaAuthenticationChallenge).filter_by(
            user_id=login_user["id"]
        ).one()
        session = db.query(AuthenticationSession).filter_by(
            user_id=login_user["id"]
        ).one()
        assert challenge.consumed_at is not None
        assert session.assurance_level == "MFA"
        assert session.mfa_verified_at is not None
        assert session.mfa_proof_type == "TOTP"
        events = db.query(SecurityEvent).filter_by(user_id=login_user["id"]).all()
        assert raw not in repr(events)
        assert csrf not in repr(events)
        assert proof not in repr(events)
        payload = decode_token(verified.json()["access_token"], "access")
        assert payload["sid"] == session.id


def test_historical_candidate_login_survives_but_privileged_bootstrap_fails_closed(login_user):
    with TestClient(app) as client:
        historical = client.post(
            "/auth/login",
            json={"email": login_user["email"], "password": PASSWORD},
        )
        assert historical.status_code == 200
        assert historical.json()["access_token"]

    with SessionLocal() as db:
        user = db.query(User).filter(User.id == login_user["id"]).with_for_update().one()
        user.role = Role.ADMIN
        db.query(AuthenticationSession).filter_by(user_id=user.id).delete(
            synchronize_session=False
        )
        db.commit()
    with TestClient(app) as client:
        denied = client.post(
            "/auth/login",
            json={"email": login_user["email"], "password": PASSWORD},
        )
        assert denied.status_code == 403
        assert denied.json() == {"detail": "MFA authentication failed"}
        assert "access_token" not in denied.text
        assert client.cookies.get("sjsg_refresh") is None


def test_challenge_expiry_is_terminal_and_creates_no_session(login_user):
    enrollment_time = datetime(2026, 12, 3, 10, 0, tzinfo=UTC)
    pending, _ = _enroll(login_user["id"], instant=enrollment_time)
    issued_at = enrollment_time + timedelta(minutes=2)
    with SessionLocal() as db:
        user = db.query(User).filter(User.id == login_user["id"]).with_for_update().one()
        challenge = begin_password_login(db, user=user, now=issued_at)
        db.commit()
    with SessionLocal() as db:
        with pytest.raises(MfaLoginError) as captured:
            verify_login_challenge(
                db,
                raw_token=challenge.raw_token,
                totp_code=_totp(pending.secret, issued_at + timedelta(minutes=5)),
                now=issued_at + timedelta(minutes=5),
            )
        assert captured.value.clear_cookie
        db.commit()
    with SessionLocal() as db:
        row = db.query(MfaAuthenticationChallenge).filter_by(
            user_id=login_user["id"]
        ).one()
        assert row.invalidated_at == issued_at + timedelta(minutes=5)
        assert db.query(AuthenticationSession).filter_by(
            user_id=login_user["id"]
        ).count() == 0


def test_csrf_rejection_does_not_consume_attempt_and_five_failures_are_durable(login_user):
    _enroll(login_user["id"])
    with TestClient(app) as client:
        _, _, csrf = _begin(client, login_user["email"])
        missing = client.post(
            "/auth/mfa/verify", json={"totp_code": "not-a-code"}
        )
        wrong = client.post(
            "/auth/mfa/verify",
            headers={"X-CSRF-Token": "wrong"},
            json={"totp_code": "not-a-code"},
        )
        assert missing.status_code == wrong.status_code == 403
        with SessionLocal() as db:
            assert db.query(MfaAuthenticationChallenge).filter_by(
                user_id=login_user["id"]
            ).one().attempt_count == 0

        for _ in range(5):
            denied = client.post(
                "/auth/mfa/verify",
                headers={"X-CSRF-Token": csrf},
                json={"totp_code": "not-a-code"},
            )
            assert denied.status_code == 401
            assert denied.json() == {"detail": "MFA authentication failed"}

    with SessionLocal() as db:
        challenge = db.query(MfaAuthenticationChallenge).filter_by(
            user_id=login_user["id"]
        ).one()
        assert challenge.attempt_count == 5 and challenge.invalidated_at is not None
        buckets = {
            (row.scope, row.action): row.attempt_count
            for row in db.query(AuthenticationAbuseBucket).filter_by(action="MFA")
        }
        assert buckets[("ACCOUNT", "MFA")] == 5
        assert buckets[("NETWORK", "MFA")] == 5
        assert buckets[("CHALLENGE", "MFA")] == 5
        assert db.query(AuthenticationSession).filter_by(
            user_id=login_user["id"]
        ).count() == 0


def test_account_throttle_blocks_eleventh_attempt_across_replaced_challenges(login_user):
    _enroll(login_user["id"])
    with TestClient(app) as client:
        for _ in range(2):
            _, _, csrf = _begin(client, login_user["email"])
            for _ in range(5):
                denied = client.post(
                    "/auth/mfa/verify",
                    headers={"X-CSRF-Token": csrf},
                    json={"totp_code": "not-a-code"},
                )
                assert denied.status_code == 401
        _, _, csrf = _begin(client, login_user["email"])
        blocked = client.post(
            "/auth/mfa/verify",
            headers={"X-CSRF-Token": csrf},
            json={"totp_code": "not-a-code"},
        )
        assert blocked.status_code == 429
        assert blocked.headers["Retry-After"]

    with SessionLocal() as db:
        account = db.query(AuthenticationAbuseBucket).filter_by(
            scope="ACCOUNT", action="MFA"
        ).one()
        newest = db.query(MfaAuthenticationChallenge).filter_by(
            user_id=login_user["id"]
        ).order_by(MfaAuthenticationChallenge.id.desc()).first()
        assert account.attempt_count == 11
        assert newest.attempt_count == 0


def test_totp_replay_and_recovery_code_reuse_cannot_create_second_session(login_user):
    pending, recovery = _enroll(login_user["id"])
    with TestClient(app) as client:
        _, _, first_csrf = _begin(client, login_user["email"])
        proof_time = datetime.now(UTC)
        code = _totp(pending.secret, proof_time)
        first = client.post(
            "/auth/mfa/verify",
            headers={"X-CSRF-Token": first_csrf},
            json={"totp_code": code},
        )
        assert first.status_code == 200
        _, _, second_csrf = _begin(client, login_user["email"])
        replay = client.post(
            "/auth/mfa/verify",
            headers={"X-CSRF-Token": second_csrf},
            json={"totp_code": code},
        )
        assert replay.status_code == 401

        _, _, recovery_csrf = _begin(client, login_user["email"])
        recovered = client.post(
            "/auth/mfa/verify",
            headers={"X-CSRF-Token": recovery_csrf},
            json={"recovery_code": recovery.codes[0]},
        )
        assert recovered.status_code == 200
        _, _, reused_csrf = _begin(client, login_user["email"])
        reused = client.post(
            "/auth/mfa/verify",
            headers={"X-CSRF-Token": reused_csrf},
            json={"recovery_code": recovery.codes[0]},
        )
        assert reused.status_code == 401

    with SessionLocal() as db:
        recovery_row = db.query(MfaRecoveryCode).filter_by(
            user_id=login_user["id"]
        ).order_by(MfaRecoveryCode.id).first()
        assert recovery_row.used_at is not None
        assert db.query(AuthenticationSession).filter_by(
            user_id=login_user["id"]
        ).count() == 2
        proof_types = {
            row.mfa_proof_type
            for row in db.query(AuthenticationSession).filter_by(
                user_id=login_user["id"]
            ).all()
        }
        assert proof_types == {"TOTP", "RECOVERY_CODE"}


def test_concurrent_challenge_reuse_issues_exactly_one_session(login_user):
    now = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)
    pending, _ = _enroll(login_user["id"], instant=now - timedelta(minutes=2))
    with SessionLocal() as db:
        user = db.query(User).filter(User.id == login_user["id"]).with_for_update().one()
        challenge = begin_password_login(db, user=user, now=now)
        db.commit()
    code = _totp(pending.secret, now)
    barrier = Barrier(2)

    def attempt():
        with SessionLocal() as db:
            barrier.wait(timeout=5)
            try:
                result = verify_login_challenge(
                    db,
                    raw_token=challenge.raw_token,
                    totp_code=code,
                    now=now,
                )
                db.commit()
                return ("success", result.issued_session.session_id)
            except MfaLoginError as error:
                db.commit() if error.commit else db.rollback()
                return ("denied", error.status_code)

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = [future.result(timeout=10) for future in (
            executor.submit(attempt), executor.submit(attempt)
        )]
    assert sorted(item[0] for item in results) == ["denied", "success"]
    with SessionLocal() as db:
        assert db.query(AuthenticationSession).filter_by(
            user_id=login_user["id"]
        ).count() == 1
        assert db.query(MfaAuthenticationChallenge).filter_by(
            user_id=login_user["id"]
        ).one().consumed_at == now


def test_security_version_change_and_replaced_challenge_are_stale(login_user):
    pending, _ = _enroll(login_user["id"])
    with TestClient(app) as client:
        _, old_raw, old_csrf = _begin(client, login_user["email"])
        _begin(client, login_user["email"])

    with TestClient(app) as stale_client:
        stale_client.cookies.set("sjsg_mfa_challenge", old_raw)
        stale_client.cookies.set("sjsg_mfa_csrf", old_csrf)
        replaced = _verify_totp(stale_client, pending.secret, old_csrf)
        assert replaced.status_code == 401

    with TestClient(app) as client:
        _, _, csrf = _begin(client, login_user["email"])
        with SessionLocal() as db:
            user = db.query(User).filter(User.id == login_user["id"]).with_for_update().one()
            user.security_version += 1
            db.commit()
        stale_version = _verify_totp(client, pending.secret, csrf)
        assert stale_version.status_code == 401
    with SessionLocal() as db:
        assert db.query(AuthenticationSession).filter_by(
            user_id=login_user["id"]
        ).count() == 0


def test_session_issuance_failure_rolls_back_challenge_and_totp_state(login_user, monkeypatch):
    now = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)
    pending, _ = _enroll(login_user["id"], instant=now - timedelta(minutes=2))
    with SessionLocal() as db:
        user = db.query(User).filter(User.id == login_user["id"]).with_for_update().one()
        challenge = begin_password_login(db, user=user, now=now)
        factor = db.query(MfaFactor).filter_by(user_id=user.id, disabled_at=None).one()
        previous_timestep = factor.last_accepted_timestep
        db.commit()

    original_issue_session = mfa_login_service.issue_session

    def fail_session(*args, **kwargs):
        raise RuntimeError("synthetic session issuance failure")

    monkeypatch.setattr(mfa_login_service, "issue_session", fail_session)
    with SessionLocal() as db:
        with pytest.raises(RuntimeError, match="synthetic session issuance failure"):
            verify_login_challenge(
                db,
                raw_token=challenge.raw_token,
                totp_code=_totp(pending.secret, now),
                now=now,
            )
        db.rollback()
    with SessionLocal() as db:
        row = db.query(MfaAuthenticationChallenge).filter_by(
            user_id=login_user["id"]
        ).one()
        factor = db.query(MfaFactor).filter_by(
            user_id=login_user["id"], disabled_at=None
        ).one()
        assert row.consumed_at is None and row.attempt_count == 0
        assert factor.last_accepted_timestep == previous_timestep
        assert db.query(AuthenticationSession).filter_by(
            user_id=login_user["id"]
        ).count() == 0

    monkeypatch.setattr(mfa_login_service, "issue_session", original_issue_session)
    with SessionLocal() as db:
        verified = verify_login_challenge(
            db,
            raw_token=challenge.raw_token,
            totp_code=_totp(pending.secret, now),
            now=now,
        )
        db.commit()
        assert verified.issued_session.session_id


def test_challenge_cookie_helpers_are_secure_and_secret_safe(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    response = Response()
    set_mfa_challenge_cookies(response, "opaque-challenge", "bound-csrf")
    cookies = response.headers.getlist("set-cookie")
    challenge = next(
        item for item in cookies if item.startswith("__Host-sjsg_mfa_challenge=")
    )
    csrf = next(item for item in cookies if item.startswith("__Host-sjsg_mfa_csrf="))
    assert "Secure" in challenge and "HttpOnly" in challenge and "Domain=" not in challenge
    assert "Secure" in csrf and "HttpOnly" not in csrf and "Domain=" not in csrf
    issued = LoginChallengeIssued(
        raw_token="opaque-challenge",
        csrf_token="bound-csrf",
        expires_at=datetime.now(UTC),
    )
    assert "opaque-challenge" not in repr(issued)
    assert "bound-csrf" not in repr(issued)

    cleared = Response()
    clear_mfa_challenge_cookies(cleared)
    assert len(cleared.headers.getlist("set-cookie")) == 2
