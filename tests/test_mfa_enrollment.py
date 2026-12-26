from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import uuid4

import pyotp
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import or_

from app.core.mfa_security import digest_recovery_code
from app.core.config import settings
from app.core.security import hash_password
from app.db.database import SessionLocal
from app.main import app
from app.models.identity import (
    AuthenticationSession,
    MfaFactor,
    MfaRecoveryCode,
    SecurityEvent,
)
from app.models.user import Role, User
from app.services.authentication_session_service import issue_session
from app.services.authentication_session_service import revoke_all_user_sessions
import app.api.auth_api as auth_api
import app.services.mfa_enrollment_service as mfa_service
from app.services.mfa_enrollment_service import (
    MfaOperationError,
    confirm_totp_enrollment,
    mfa_status,
    remove_totp_factor,
    replace_recovery_codes,
    start_totp_enrollment,
)


PASSWORD = "R5.2-Enrollment-Password!"
BASE_TIME = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _enable_offline_mfa(monkeypatch):
    monkeypatch.setattr(settings, "MFA_AUTHENTICATION_ENABLED", True)


@pytest.fixture
def mfa_user():
    email = f"mfa-{uuid4().hex}@example.test"
    with SessionLocal() as db:
        user = User(
            full_name="Synthetic MFA User",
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


def _enroll(user_id: int, *, instant: datetime = BASE_TIME):
    with SessionLocal() as db:
        pending = start_totp_enrollment(
            db, user_id=user_id, password=PASSWORD, now=instant
        )
        db.commit()
    code = _totp(pending.secret, instant)
    with SessionLocal() as db:
        issued = confirm_totp_enrollment(
            db, user_id=user_id, code=code, now=instant
        )
        db.commit()
    return pending, issued


def _login(client: TestClient, email: str) -> str:
    response = client.post(
        "/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def test_mfa_endpoints_require_a_live_authenticated_session(mfa_user):
    with TestClient(app) as client:
        assert client.get("/auth/mfa").status_code == 401
        response = client.post(
            "/auth/mfa/enrollment", json={"current_password": PASSWORD}
        )
        assert response.status_code == 401


def test_initial_enrollment_requires_password_and_records_only_redacted_denial(mfa_user):
    marker = "must-not-appear-in-audit"
    with SessionLocal() as db:
        with pytest.raises(MfaOperationError) as captured:
            start_totp_enrollment(
                db,
                user_id=mfa_user["id"],
                password=marker,
                now=BASE_TIME,
            )
        assert captured.value.status_code == 401
        db.commit()

    with SessionLocal() as db:
        assert db.query(MfaFactor).filter_by(user_id=mfa_user["id"]).count() == 0
        event = db.query(SecurityEvent).filter_by(user_id=mfa_user["id"]).one()
        assert marker not in str(event.redacted_metadata)
        assert marker not in str(captured.value)


def test_enrollment_secret_is_returned_once_but_persisted_only_encrypted(mfa_user):
    with SessionLocal() as db:
        pending = start_totp_enrollment(
            db, user_id=mfa_user["id"], password=PASSWORD, now=BASE_TIME
        )
        db.commit()
        factor = db.get(MfaFactor, pending.factor_id)
        assert factor is not None
        assert pending.secret.encode("ascii") not in factor.protected_secret
        assert pending.secret not in repr(pending)
        assert pending.secret in pending.provisioning_uri

    with SessionLocal() as db:
        status = mfa_status(db, user_id=mfa_user["id"], now=BASE_TIME)
        assert status == {
            "enabled": False,
            "pending_enrollment": True,
            "pending_expires_at": pending.expires_at,
            "recovery_codes_remaining": 0,
        }
        assert "secret" not in status


def test_expired_pending_enrollment_is_erased_and_cannot_confirm(mfa_user):
    with SessionLocal() as db:
        pending = start_totp_enrollment(
            db, user_id=mfa_user["id"], password=PASSWORD, now=BASE_TIME
        )
        db.commit()
    with SessionLocal() as db:
        with pytest.raises(MfaOperationError) as captured:
            confirm_totp_enrollment(
                db,
                user_id=mfa_user["id"],
                code=_totp(pending.secret, BASE_TIME),
                now=pending.expires_at,
            )
        assert captured.value.status_code == 410
        db.commit()
    with SessionLocal() as db:
        assert db.get(MfaFactor, pending.factor_id) is None


def test_confirmation_atomically_activates_factor_issues_ten_digest_only_codes_and_revokes_sessions(mfa_user):
    with SessionLocal() as db:
        user = db.get(User, mfa_user["id"])
        session = issue_session(db, user, now=BASE_TIME - timedelta(minutes=1))
        session_id = session.session_id
        pending = start_totp_enrollment(
            db, user_id=user.id, password=PASSWORD, now=BASE_TIME
        )
        db.commit()

    with SessionLocal() as db:
        issued = confirm_totp_enrollment(
            db,
            user_id=mfa_user["id"],
            code=_totp(pending.secret, BASE_TIME),
            now=BASE_TIME,
        )
        db.commit()
        assert len(issued.codes) == 10
        assert len(set(issued.codes)) == 10

    with SessionLocal() as db:
        factor = db.get(MfaFactor, pending.factor_id)
        rows = db.query(MfaRecoveryCode).filter_by(factor_id=factor.id).all()
        user = db.get(User, mfa_user["id"])
        session = db.get(AuthenticationSession, session_id)
        assert factor.confirmed_at == BASE_TIME
        assert factor.last_accepted_timestep is not None
        assert len(rows) == 10
        assert {row.code_hash for row in rows} == {
            digest_recovery_code(code) for code in issued.codes
        }
        assert all(code not in str(rows) for code in issued.codes)
        assert user.security_version == 1
        assert session.revoked_at == BASE_TIME


def test_invalid_confirmation_rolls_back_factor_state_but_denial_event_is_durable(mfa_user):
    with SessionLocal() as db:
        pending = start_totp_enrollment(
            db, user_id=mfa_user["id"], password=PASSWORD, now=BASE_TIME
        )
        db.commit()
    with SessionLocal() as db:
        with pytest.raises(MfaOperationError):
            confirm_totp_enrollment(
                db, user_id=mfa_user["id"], code="000000", now=BASE_TIME
            )
        db.commit()
    with SessionLocal() as db:
        factor = db.get(MfaFactor, pending.factor_id)
        assert factor.confirmed_at is None
        event = (
            db.query(SecurityEvent)
            .filter_by(user_id=mfa_user["id"], event_type="mfa_enrollment_confirmed")
            .one()
        )
        assert event.redacted_metadata == {"reason": "totp_invalid_or_replayed"}


def test_concurrent_confirmation_has_exactly_one_success(mfa_user):
    with SessionLocal() as db:
        pending = start_totp_enrollment(
            db, user_id=mfa_user["id"], password=PASSWORD, now=BASE_TIME
        )
        db.commit()
    code = _totp(pending.secret, BASE_TIME)
    barrier = Barrier(2)

    def attempt():
        with SessionLocal() as db:
            barrier.wait(timeout=5)
            try:
                result = confirm_totp_enrollment(
                    db, user_id=mfa_user["id"], code=code, now=BASE_TIME
                )
                db.commit()
                return ("success", len(result.codes))
            except MfaOperationError as error:
                db.commit() if error.commit else db.rollback()
                return ("error", error.status_code)

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = [future.result(timeout=10) for future in [executor.submit(attempt), executor.submit(attempt)]]
    assert sorted(results) == [("error", 409), ("success", 10)]
    with SessionLocal() as db:
        assert db.query(MfaFactor).filter_by(user_id=mfa_user["id"], disabled_at=None).count() == 1
        assert db.query(MfaRecoveryCode).filter_by(user_id=mfa_user["id"]).count() == 10


def test_replacement_requires_two_proofs_erases_predecessor_and_invalidates_old_codes(mfa_user):
    old_pending, old_issued = _enroll(mfa_user["id"])
    replacement_time = BASE_TIME + timedelta(seconds=30)
    with SessionLocal() as db:
        replacement = start_totp_enrollment(
            db,
            user_id=mfa_user["id"],
            password=PASSWORD,
            totp_code=_totp(old_pending.secret, replacement_time),
            now=replacement_time,
        )
        db.commit()
    with SessionLocal() as db:
        new_issued = confirm_totp_enrollment(
            db,
            user_id=mfa_user["id"],
            code=_totp(replacement.secret, replacement_time),
            now=replacement_time,
        )
        db.commit()

    with SessionLocal() as db:
        old_factor = db.get(MfaFactor, old_pending.factor_id)
        new_factor = db.get(MfaFactor, replacement.factor_id)
        stored = {row.code_hash for row in db.query(MfaRecoveryCode).filter_by(user_id=mfa_user["id"])}
        assert old_factor.disabled_at == replacement_time
        assert old_factor.protected_secret is None
        assert old_factor.secret_key_version is None
        assert new_factor.disabled_at is None
        assert not stored.intersection(digest_recovery_code(code) for code in old_issued.codes)
        assert stored == {digest_recovery_code(code) for code in new_issued.codes}


def test_totp_replay_cannot_authorize_a_second_replacement(mfa_user):
    pending, _ = _enroll(mfa_user["id"])
    proof_time = BASE_TIME + timedelta(seconds=30)
    code = _totp(pending.secret, proof_time)
    with SessionLocal() as db:
        start_totp_enrollment(
            db,
            user_id=mfa_user["id"],
            password=PASSWORD,
            totp_code=code,
            now=proof_time,
        )
        db.commit()
    with SessionLocal() as db:
        with pytest.raises(MfaOperationError) as captured:
            start_totp_enrollment(
                db,
                user_id=mfa_user["id"],
                password=PASSWORD,
                totp_code=code,
                now=proof_time,
            )
        assert captured.value.status_code == 401
        db.commit()


def test_recovery_code_replacement_invalidates_every_previous_code_and_is_single_use(mfa_user):
    _, original = _enroll(mfa_user["id"])
    proof = original.codes[0]
    with SessionLocal() as db:
        replacement = replace_recovery_codes(
            db,
            user_id=mfa_user["id"],
            password=PASSWORD,
            recovery_code=proof,
            now=BASE_TIME + timedelta(minutes=1),
        )
        db.commit()
    with SessionLocal() as db:
        stored = {row.code_hash for row in db.query(MfaRecoveryCode).filter_by(user_id=mfa_user["id"])}
        assert stored == {digest_recovery_code(code) for code in replacement.codes}
        assert not stored.intersection(digest_recovery_code(code) for code in original.codes)
        with pytest.raises(MfaOperationError):
            replace_recovery_codes(
                db,
                user_id=mfa_user["id"],
                password=PASSWORD,
                recovery_code=proof,
                now=BASE_TIME + timedelta(minutes=2),
            )
        db.commit()


def test_recovery_replacement_rolls_back_deletion_consumption_and_revocation_on_failure(mfa_user, monkeypatch):
    _, original = _enroll(mfa_user["id"])
    operation_time = BASE_TIME + timedelta(seconds=30)
    with SessionLocal() as db:
        user = db.get(User, mfa_user["id"])
        session_id = issue_session(db, user, now=operation_time).session_id
        before_version = user.security_version
        db.commit()

    def fail_generation():
        raise RuntimeError("synthetic generation failure")

    monkeypatch.setattr(mfa_service, "generate_recovery_codes", fail_generation)
    with SessionLocal() as db:
        with pytest.raises(RuntimeError, match="synthetic generation failure"):
            replace_recovery_codes(
                db,
                user_id=mfa_user["id"],
                password=PASSWORD,
                recovery_code=original.codes[0],
                now=operation_time,
            )
        db.rollback()
    with SessionLocal() as db:
        stored = db.query(MfaRecoveryCode).filter_by(user_id=mfa_user["id"]).all()
        assert {row.code_hash for row in stored} == {
            digest_recovery_code(code) for code in original.codes
        }
        assert all(row.used_at is None for row in stored)
        assert db.get(User, mfa_user["id"]).security_version == before_version
        assert db.get(AuthenticationSession, session_id).revoked_at is None


def test_factor_removal_erases_secret_codes_and_invalidates_sessions(mfa_user):
    pending, issued = _enroll(mfa_user["id"])
    operation_time = BASE_TIME + timedelta(seconds=30)
    with SessionLocal() as db:
        user = db.get(User, mfa_user["id"])
        session_id = issue_session(db, user, now=operation_time).session_id
        before_version = user.security_version
        db.commit()
    with SessionLocal() as db:
        remove_totp_factor(
            db,
            user_id=mfa_user["id"],
            password=PASSWORD,
            recovery_code=issued.codes[0],
            now=operation_time,
        )
        db.commit()
    with SessionLocal() as db:
        factor = db.get(MfaFactor, pending.factor_id)
        assert factor.disabled_at == operation_time
        assert factor.protected_secret is None
        assert factor.secret_key_version is None
        assert db.query(MfaRecoveryCode).filter_by(user_id=mfa_user["id"]).count() == 0
        assert db.get(User, mfa_user["id"]).security_version == before_version + 1
        assert db.get(AuthenticationSession, session_id).revoked_at == operation_time


def test_privileged_account_cannot_remove_its_last_factor(mfa_user):
    pending, issued = _enroll(mfa_user["id"])
    with SessionLocal() as db:
        db.get(User, mfa_user["id"]).role = Role.ADMIN
        db.commit()
    with SessionLocal() as db:
        with pytest.raises(MfaOperationError) as captured:
            remove_totp_factor(
                db,
                user_id=mfa_user["id"],
                password=PASSWORD,
                recovery_code=issued.codes[0],
                now=BASE_TIME + timedelta(minutes=1),
            )
        assert captured.value.status_code == 403
        db.commit()
    with SessionLocal() as db:
        factor = db.get(MfaFactor, pending.factor_id)
        assert factor.disabled_at is None
        assert factor.protected_secret is not None
        assert db.query(MfaRecoveryCode).filter_by(user_id=mfa_user["id"]).count() == 10


def test_historical_account_without_factor_remains_compatible(mfa_user):
    with SessionLocal() as db:
        assert mfa_status(db, user_id=mfa_user["id"], now=BASE_TIME) == {
            "enabled": False,
            "pending_enrollment": False,
            "pending_expires_at": None,
            "recovery_codes_remaining": 0,
        }


def test_api_enrollment_is_bounded_by_durable_account_policy(mfa_user):
    with TestClient(app) as client:
        token = _login(client, mfa_user["email"])
        headers = {"Authorization": f"Bearer {token}"}
        for _ in range(10):
            response = client.post(
                "/auth/mfa/enrollment",
                headers=headers,
                json={"current_password": "incorrect-password"},
            )
            assert response.status_code == 401
        blocked = client.post(
            "/auth/mfa/enrollment",
            headers=headers,
            json={"current_password": "incorrect-password"},
        )
        assert blocked.status_code == 429
        assert blocked.headers["Retry-After"]
        assert "incorrect-password" not in blocked.text


def test_api_confirmation_is_bounded_and_rejects_untrusted_origin(mfa_user):
    with TestClient(app) as client:
        token = _login(client, mfa_user["email"])
        headers = {"Authorization": f"Bearer {token}"}
        untrusted = client.post(
            "/auth/mfa/enrollment",
            headers={**headers, "Origin": "https://attacker.example"},
            json={"current_password": PASSWORD},
        )
        assert untrusted.status_code == 403
        started = client.post(
            "/auth/mfa/enrollment",
            headers=headers,
            json={"current_password": PASSWORD},
        )
        assert started.status_code == 201, started.text
        secret = started.json()["secret"]
        for _ in range(5):
            denied = client.post(
                "/auth/mfa/enrollment/confirm",
                headers=headers,
                json={"code": "not-a-code"},
            )
            assert denied.status_code == 401
            assert secret not in denied.text
        blocked = client.post(
            "/auth/mfa/enrollment/confirm",
            headers=headers,
            json={"code": "not-a-code"},
        )
        assert blocked.status_code == 429


def test_session_revoked_after_dependency_check_cannot_mutate_mfa(mfa_user, monkeypatch):
    with TestClient(app) as client:
        token = _login(client, mfa_user["email"])

        def revoke_between_dependency_and_operation(db, request, *, user_id, challenge=None):
            with SessionLocal() as revocation_db:
                user = (
                    revocation_db.query(User)
                    .filter(User.id == user_id)
                    .with_for_update()
                    .one()
                )
                revoke_all_user_sessions(revocation_db, user)
                revocation_db.commit()

        monkeypatch.setattr(auth_api, "_record_mfa_attempts", revoke_between_dependency_and_operation)
        response = client.post(
            "/auth/mfa/enrollment",
            headers={"Authorization": f"Bearer {token}"},
            json={"current_password": PASSWORD},
        )
        assert response.status_code == 401
    with SessionLocal() as db:
        assert db.query(MfaFactor).filter_by(user_id=mfa_user["id"]).count() == 0
