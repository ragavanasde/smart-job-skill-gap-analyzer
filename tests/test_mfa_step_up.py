from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import uuid4

import pyotp
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from starlette.requests import Request

from app.core.config import settings
from app.core.security import hash_password
from app.db.database import SessionLocal
from app.main import app
from app.models.admin import AdminActivityLog, SystemSetting
from app.models.identity import (
    AuthenticationSession,
    MfaAuthenticationChallenge,
    SecurityEvent,
)
from app.models.user import Role, User
from app.services.authentication_session_service import issue_session
from app.services.mfa_authentication_service import (
    mfa_challenge_cookie_name,
    mfa_challenge_csrf_cookie_name,
)
from app.services.mfa_enrollment_service import (
    confirm_totp_enrollment,
    start_totp_enrollment,
)
from app.services.mfa_step_up_service import (
    MfaStepUpError,
    begin_step_up_challenge,
    require_recent_totp_admin_target,
    require_recent_totp_context,
    verify_step_up_challenge,
)
import app.services.mfa_step_up_service as step_up_service


PASSWORD = "R5.4c-Step-Up-Password!"


@pytest.fixture(autouse=True)
def _enable_offline_mfa(monkeypatch):
    monkeypatch.setattr(settings, "MFA_AUTHENTICATION_ENABLED", True)


@pytest.fixture
def step_up_user():
    email = f"step-up-{uuid4().hex}@example.test"
    with SessionLocal() as db:
        user = User(
            full_name="Synthetic Step Up User",
            email=email,
            password_hash=hash_password(PASSWORD),
            role=Role.USER,
            is_active=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        user_id = user.id
    enrollment_time = datetime.now(UTC) - timedelta(minutes=30)
    with SessionLocal() as db:
        pending = start_totp_enrollment(
            db, user_id=user_id, password=PASSWORD, now=enrollment_time
        )
        db.commit()
    with SessionLocal() as db:
        confirm_totp_enrollment(
            db,
            user_id=user_id,
            code=pyotp.TOTP(pending.secret).at(enrollment_time),
            now=enrollment_time,
        )
        db.commit()
    try:
        yield {"id": user_id, "email": email, "secret": pending.secret}
    finally:
        with SessionLocal() as db:
            db.query(SystemSetting).filter(
                SystemSetting.updated_by == user_id
            ).delete(synchronize_session=False)
            db.query(AdminActivityLog).filter(
                AdminActivityLog.admin_user_id == user_id
            ).delete(synchronize_session=False)
            db.query(SecurityEvent).filter(
                (SecurityEvent.user_id == user_id)
                | (SecurityEvent.actor_user_id == user_id)
            ).delete(synchronize_session=False)
            from tests.session_helpers import remove_default_r13_subject_states

            remove_default_r13_subject_states(db.connection(), [user_id])
            db.query(User).filter(User.id == user_id).delete(synchronize_session=False)
            db.commit()


def _issue(
    user_id: int,
    *,
    verified_at: datetime,
    proof_type: str = "TOTP",
):
    with SessionLocal() as db:
        user = db.query(User).filter(User.id == user_id).with_for_update().one()
        issued = issue_session(
            db,
            user,
            now=verified_at,
            assurance_level="MFA",
            mfa_verified_at=verified_at,
            mfa_proof_type=proof_type,
        )
        db.commit()
        return issued


def _request(issued, *, challenge_csrf: str | None = None) -> Request:
    csrf = challenge_csrf or issued.csrf_token
    cookie = f"sjsg_refresh={issued.refresh_token}; sjsg_csrf={issued.csrf_token}"
    headers = [
        (b"authorization", f"Bearer {issued.access_token}".encode()),
        (b"cookie", cookie.encode()),
        (b"x-csrf-token", csrf.encode()),
        (b"origin", b"http://testserver"),
        (b"content-type", b"application/json"),
    ]
    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/auth/mfa/step-up",
            "headers": headers,
            "client": ("testclient", 50000),
            "server": ("testserver", 80),
            "scheme": "http",
            "query_string": b"",
        }
    )


def _client_with_session(issued) -> tuple[TestClient, dict[str, str]]:
    client = TestClient(app)
    client.cookies.set("sjsg_refresh", issued.refresh_token)
    client.cookies.set("sjsg_csrf", issued.csrf_token)
    return client, {
        "Authorization": f"Bearer {issued.access_token}",
        "X-CSRF-Token": issued.csrf_token,
    }


def test_freshness_boundary_and_proof_type_rejection(step_up_user):
    verified_at = datetime.now(UTC) - timedelta(minutes=1)
    issued = _issue(step_up_user["id"], verified_at=verified_at)
    with SessionLocal() as db:
        accepted = require_recent_totp_context(
            db,
            _request(issued),
            expected_user_id=step_up_user["id"],
            now=verified_at + timedelta(minutes=10),
        )
        assert accepted.session.mfa_proof_type == "TOTP"
        db.rollback()
    with SessionLocal() as db:
        with pytest.raises(HTTPException) as stale:
            require_recent_totp_context(
                db,
                _request(issued),
                expected_user_id=step_up_user["id"],
                now=verified_at + timedelta(minutes=10, microseconds=1),
            )
        assert stale.value.status_code == 403
        db.rollback()

    with SessionLocal() as db:
        row = db.get(AuthenticationSession, issued.session_id)
        row.mfa_verified_at = datetime.now(UTC) + timedelta(seconds=1)
        db.commit()
    with SessionLocal() as db:
        with pytest.raises(HTTPException) as future:
            require_recent_totp_context(
                db,
                _request(issued),
                expected_user_id=step_up_user["id"],
                now=datetime.now(UTC),
            )
        assert future.value.status_code == 403
        db.rollback()

    for proof_type in ("RECOVERY_CODE", "LEGACY_UNKNOWN"):
        candidate = _issue(
            step_up_user["id"],
            verified_at=datetime.now(UTC),
            proof_type=("RECOVERY_CODE" if proof_type == "RECOVERY_CODE" else "TOTP"),
        )
        if proof_type == "LEGACY_UNKNOWN":
            with SessionLocal() as db:
                row = db.get(AuthenticationSession, candidate.session_id)
                row.mfa_proof_type = "LEGACY_UNKNOWN"
                db.commit()
        with SessionLocal() as db:
            with pytest.raises(HTTPException) as denied:
                require_recent_totp_context(
                    db,
                    _request(candidate),
                    expected_user_id=step_up_user["id"],
                )
            assert denied.value.status_code == 403
            db.rollback()


def test_step_up_updates_only_bound_session_and_refresh_cannot_extend(step_up_user):
    stale_at = datetime.now(UTC) - timedelta(minutes=11)
    issued = _issue(step_up_user["id"], verified_at=stale_at)
    other = _issue(step_up_user["id"], verified_at=stale_at)
    client, headers = _client_with_session(issued)
    with client:
        begun = client.post("/auth/mfa/step-up", headers=headers, json={})
        assert begun.status_code == 202, begun.text
        challenge_csrf = begun.json()["csrf_token"]
        verified = client.post(
            "/auth/mfa/step-up/verify",
            headers={
                "Authorization": headers["Authorization"],
                "X-CSRF-Token": challenge_csrf,
            },
            json={"totp_code": pyotp.TOTP(step_up_user["secret"]).now()},
        )
        assert verified.status_code == 204, verified.text

    with SessionLocal() as db:
        stepped = db.get(AuthenticationSession, issued.session_id)
        untouched = db.get(AuthenticationSession, other.session_id)
        assert stepped.mfa_proof_type == "TOTP"
        assert stepped.mfa_verified_at > stale_at
        refreshed_at = stepped.mfa_verified_at
        assert untouched.mfa_verified_at == stale_at

    client, headers = _client_with_session(issued)
    with client:
        refreshed = client.post("/auth/refresh", headers=headers)
        assert refreshed.status_code == 200, refreshed.text
        refreshed_csrf = client.get("/auth/csrf").json()["csrf_token"]
        refreshed_again = client.post(
            "/auth/refresh",
            headers={"X-CSRF-Token": refreshed_csrf},
        )
        assert refreshed_again.status_code == 200, refreshed_again.text
    with SessionLocal() as db:
        row = db.get(AuthenticationSession, issued.session_id)
        assert row.mfa_verified_at == refreshed_at
        assert row.mfa_proof_type == "TOTP"


def test_concurrent_totp_replay_has_one_atomic_winner(step_up_user):
    issued = _issue(
        step_up_user["id"],
        verified_at=datetime.now(UTC) - timedelta(minutes=11),
    )
    with SessionLocal() as db:
        challenge = begin_step_up_challenge(
            db, _request(issued), user_id=step_up_user["id"]
        )
        db.commit()
    proof_time = datetime.now(UTC) + timedelta(seconds=31)
    proof = pyotp.TOTP(step_up_user["secret"]).at(proof_time)
    barrier = Barrier(2)

    def verify_once() -> str:
        with SessionLocal() as db:
            barrier.wait()
            try:
                verify_step_up_challenge(
                    db,
                    _request(issued),
                    user_id=step_up_user["id"],
                    raw_token=challenge.raw_token,
                    totp_code=proof,
                    now=proof_time,
                )
                db.commit()
                return "success"
            except MfaStepUpError as error:
                db.commit() if error.commit else db.rollback()
                return "denied"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: verify_once(), range(2)))
    assert sorted(outcomes) == ["denied", "success"]
    with SessionLocal() as db:
        row = db.query(MfaAuthenticationChallenge).filter_by(
            user_id=step_up_user["id"], purpose="STEP_UP"
        ).one()
        assert row.consumed_at == proof_time


def test_step_up_uses_durable_mfa_throttling(step_up_user):
    issued = _issue(step_up_user["id"], verified_at=datetime.now(UTC))
    client, headers = _client_with_session(issued)
    with client:
        for _ in range(10):
            response = client.post("/auth/mfa/step-up", headers=headers, json={})
            assert response.status_code == 202, response.text
        blocked = client.post("/auth/mfa/step-up", headers=headers, json={})
        assert blocked.status_code == 429
        assert blocked.headers["Retry-After"]


def test_sensitive_admin_setting_requires_recent_totp_and_csrf(step_up_user):
    with SessionLocal() as db:
        user = db.query(User).filter(User.id == step_up_user["id"]).with_for_update().one()
        user.role = Role.ADMIN
        db.commit()
    stale = _issue(
        step_up_user["id"], verified_at=datetime.now(UTC) - timedelta(minutes=11)
    )
    client, headers = _client_with_session(stale)
    with client:
        denied = client.put(
            "/admin/settings/r5_4c_test",
            params={"value": "denied"},
            headers=headers,
        )
        assert denied.status_code == 403
        assert client.get("/admin/export/users", headers=headers).status_code == 403
        assert client.post("/auth/logout-all", headers=headers).status_code == 403
        assert client.patch(
            f"/admin/users/{step_up_user['id']}",
            headers=headers,
            json={"is_active": True},
        ).status_code == 403
    with SessionLocal() as db:
        assert db.get(SystemSetting, "r5_4c_test") is None

    fresh = _issue(step_up_user["id"], verified_at=datetime.now(UTC))
    other_session = _issue(step_up_user["id"], verified_at=datetime.now(UTC))
    mismatched_client, mismatched_headers = _client_with_session(other_session)
    with mismatched_client:
        mismatched = mismatched_client.put(
            "/admin/settings/r5_4c_test",
            params={"value": "denied"},
            headers={
                "Authorization": f"Bearer {fresh.access_token}",
                "X-CSRF-Token": mismatched_headers["X-CSRF-Token"],
            },
        )
        assert mismatched.status_code == 403
    client, headers = _client_with_session(fresh)
    with client:
        missing_csrf = client.put(
            "/admin/settings/r5_4c_test",
            params={"value": "denied"},
            headers={"Authorization": headers["Authorization"]},
        )
        assert missing_csrf.status_code == 403
        accepted = client.put(
            "/admin/settings/r5_4c_test",
            params={"value": "accepted"},
            headers=headers,
        )
        assert accepted.status_code == 200, accepted.text

    with SessionLocal() as db:
        target = User(
            full_name="Promotion Without MFA",
            email=f"promotion-{uuid4().hex}@example.test",
            password_hash=hash_password(PASSWORD),
            role=Role.USER,
            is_active=True,
        )
        db.add(target)
        db.commit()
        db.refresh(target)
        target_id = target.id
    client, headers = _client_with_session(fresh)
    with client:
        promotion = client.patch(
            f"/admin/users/{target_id}",
            headers=headers,
            json={"role": "admin"},
        )
        assert promotion.status_code == 409
    with SessionLocal() as db:
        from tests.session_helpers import remove_default_r13_subject_states

        remove_default_r13_subject_states(db.connection(), [target_id])
        db.query(User).filter(User.id == target_id).delete(synchronize_session=False)
        db.commit()
    with SessionLocal() as db:
        db.query(SystemSetting).filter_by(key="r5_4c_test").delete()
        db.commit()


def test_admin_reactivation_increments_security_version(step_up_user):
    with SessionLocal() as db:
        actor = db.query(User).filter(User.id == step_up_user["id"]).one()
        actor.role = Role.ADMIN
        target = User(
            full_name="Inactive Reactivation Target",
            email=f"reactivation-{uuid4().hex}@example.test",
            password_hash=hash_password(PASSWORD),
            role=Role.USER,
            is_active=False,
        )
        db.add(target)
        db.commit()
        db.refresh(target)
        target_id = target.id
        initial_version = target.security_version

    fresh = _issue(step_up_user["id"], verified_at=datetime.now(UTC))
    client, headers = _client_with_session(fresh)
    with client:
        response = client.patch(
            f"/admin/users/{target_id}",
            headers=headers,
            json={"is_active": True},
        )
        assert response.status_code == 200, response.text

    with SessionLocal() as db:
        target = db.get(User, target_id)
        assert target.is_active is True
        assert target.security_version == initial_version + 1
        from tests.session_helpers import remove_default_r13_subject_states

        remove_default_r13_subject_states(db.connection(), [target_id])
        db.delete(target)
        db.commit()


def test_admin_target_dependency_rechecks_role_under_lock(step_up_user):
    with SessionLocal() as db:
        actor = db.query(User).filter(User.id == step_up_user["id"]).one()
        actor.role = Role.ADMIN
        db.commit()

    fresh = _issue(step_up_user["id"], verified_at=datetime.now(UTC))
    with SessionLocal() as stale_db:
        stale_actor = stale_db.get(User, step_up_user["id"])
        assert stale_actor.role == Role.ADMIN
        with SessionLocal() as transition_db:
            current = transition_db.query(User).filter(
                User.id == step_up_user["id"]
            ).with_for_update().one()
            current.role = Role.USER
            transition_db.commit()

        with pytest.raises(HTTPException) as denied:
            require_recent_totp_admin_target(
                user_id=step_up_user["id"],
                request=_request(fresh),
                current_user=stale_actor,
                db=stale_db,
            )
        assert denied.value.status_code == 403
        stale_db.rollback()


def test_step_up_failure_rolls_back_challenge_replay_and_session_state(
    step_up_user, monkeypatch
):
    stale_at = datetime.now(UTC) - timedelta(minutes=11)
    issued = _issue(step_up_user["id"], verified_at=stale_at)
    with SessionLocal() as db:
        challenge = begin_step_up_challenge(
            db, _request(issued), user_id=step_up_user["id"]
        )
        db.commit()
    proof_time = datetime.now(UTC) + timedelta(seconds=31)
    proof = pyotp.TOTP(step_up_user["secret"]).at(proof_time)
    original_event = step_up_service._event

    def fail_success_event(db, **kwargs):
        if kwargs["outcome"] == "SUCCESS" and kwargs["reason"] == "verified":
            raise RuntimeError("synthetic post-proof failure")
        return original_event(db, **kwargs)

    monkeypatch.setattr(step_up_service, "_event", fail_success_event)
    with SessionLocal() as db:
        with pytest.raises(RuntimeError, match="synthetic post-proof failure"):
            verify_step_up_challenge(
                db,
                _request(issued),
                user_id=step_up_user["id"],
                raw_token=challenge.raw_token,
                totp_code=proof,
                now=proof_time,
            )
        db.rollback()
    with SessionLocal() as db:
        session = db.get(AuthenticationSession, issued.session_id)
        challenge_row = db.query(MfaAuthenticationChallenge).filter_by(
            user_id=step_up_user["id"], purpose="STEP_UP"
        ).one()
        assert session.mfa_verified_at == stale_at
        assert challenge_row.consumed_at is None
        assert challenge_row.attempt_count == 0
