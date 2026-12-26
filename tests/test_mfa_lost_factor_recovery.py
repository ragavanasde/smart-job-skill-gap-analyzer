from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import uuid4

import pyotp
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import or_

from app.core.config import settings
from app.core.mfa_security import digest_recovery_code
from app.core.security import hash_password
from app.db.database import SessionLocal
from app.main import app
from app.models.admin import AdminActivityLog
from app.models.identity import (
    AuthenticationSession,
    MfaAuthenticationChallenge,
    MfaFactor,
    MfaRecoveryCode,
    SecurityEvent,
)
from app.models.user import Role, User
from app.services.authentication_session_service import issue_session
from app.services.mfa_authentication_service import (
    MfaLoginError,
    begin_password_login,
    mfa_challenge_cookie_name,
)
from app.services.mfa_enrollment_service import (
    confirm_totp_enrollment,
    start_totp_enrollment,
)
from app.services.mfa_lost_factor_recovery_service import (
    MfaLostFactorRecoveryError,
    begin_lost_factor_recovery,
    confirm_lost_factor_recovery,
)
import app.services.mfa_lost_factor_recovery_service as recovery_service


PASSWORD = "R5.4d-Lost-Factor-Recovery!"
BASE_TIME = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _enable_offline_mfa(monkeypatch):
    monkeypatch.setattr(settings, "MFA_AUTHENTICATION_ENABLED", True)


@pytest.fixture
def recovery_user():
    email = f"lost-factor-{uuid4().hex}@example.test"
    with SessionLocal() as db:
        user = User(
            full_name="Synthetic Lost Factor User",
            email=email,
            password_hash=hash_password(PASSWORD),
            role=Role.USER,
            is_active=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        user_id = user.id
    # Keep deterministic service tests anchored to BASE_TIME while ensuring the
    # real-clock API test never creates a factor confirmed in its own future.
    enrollment_time = min(
        BASE_TIME - timedelta(minutes=30),
        datetime.now(UTC) - timedelta(minutes=30),
    )
    with SessionLocal() as db:
        pending = start_totp_enrollment(
            db, user_id=user_id, password=PASSWORD, now=enrollment_time
        )
        db.commit()
    with SessionLocal() as db:
        issued = confirm_totp_enrollment(
            db,
            user_id=user_id,
            code=pyotp.TOTP(pending.secret).at(enrollment_time),
            now=enrollment_time,
        )
        db.commit()
    try:
        yield {
            "id": user_id,
            "email": email,
            "old_secret": pending.secret,
            "codes": issued.codes,
            "confirmed_at": enrollment_time,
        }
    finally:
        with SessionLocal() as db:
            db.query(AdminActivityLog).filter(
                AdminActivityLog.admin_user_id == user_id
            ).delete(synchronize_session=False)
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


def _begin(user: dict[str, object], *, now: datetime = BASE_TIME):
    with SessionLocal() as db:
        issued = begin_lost_factor_recovery(
            db,
            email=str(user["email"]),
            password=PASSWORD,
            recovery_code=str(user["codes"][0]),
            now=now,
        )
        db.commit()
        return issued


def test_valid_recovery_atomically_revokes_old_authority_and_erases_secret(
    recovery_user,
):
    with SessionLocal() as db:
        user = db.query(User).filter(User.id == recovery_user["id"]).with_for_update().one()
        session = issue_session(db, user, now=BASE_TIME - timedelta(minutes=1))
        begin_password_login(db, user=user, now=BASE_TIME)
        db.commit()
        session_id = session.session_id

    issued = _begin(recovery_user)
    selected_digest = digest_recovery_code(recovery_user["codes"][0])
    with SessionLocal() as db:
        user = db.get(User, recovery_user["id"])
        factors = db.query(MfaFactor).filter_by(user_id=user.id).order_by(MfaFactor.id).all()
        old_factor = next(row for row in factors if row.confirmed_at is not None)
        successor = next(row for row in factors if row.confirmed_at is None)
        codes = db.query(MfaRecoveryCode).filter_by(factor_id=old_factor.id).all()
        selected = next(row for row in codes if row.code_hash == selected_digest)
        challenge = db.query(MfaAuthenticationChallenge).filter_by(
            user_id=user.id, purpose="RECOVERY"
        ).one()
        old_login = db.query(MfaAuthenticationChallenge).filter_by(
            user_id=user.id, purpose="LOGIN"
        ).one()
        old_session = db.get(AuthenticationSession, session_id)

        assert user.security_version == 2
        assert old_factor.disabled_at == BASE_TIME
        assert old_factor.protected_secret is None
        assert old_factor.secret_key_version is None
        assert selected.used_at == BASE_TIME and selected.revoked_at is None
        assert all(
            row.revoked_at == BASE_TIME
            for row in codes
            if row.id != selected.id and row.used_at is None
        )
        assert successor.enrollment_expires_at == BASE_TIME + timedelta(minutes=5)
        assert issued.secret.encode("ascii") not in successor.protected_secret
        assert challenge.factor_id == successor.id
        assert challenge.recovery_code_id == selected.id
        assert challenge.security_version == user.security_version
        assert challenge.token_hash != issued.raw_token
        assert old_login.invalidated_at == BASE_TIME
        assert old_session.revoked_at == BASE_TIME
        assert db.query(AuthenticationSession).filter_by(user_id=user.id).count() == 1
        events = db.query(SecurityEvent).filter_by(
            user_id=user.id, event_type="mfa_lost_factor_recovery"
        ).all()
        rendered = repr(events)
        assert PASSWORD not in rendered
        assert recovery_user["codes"][0] not in rendered
        assert issued.raw_token not in rendered
        assert issued.secret not in rendered


def test_recovery_api_issues_no_session_and_requires_fresh_totp_login_for_admin(
    recovery_user, monkeypatch,
):
    now = datetime.now(UTC)
    with SessionLocal() as db:
        user = db.query(User).filter(User.id == recovery_user["id"]).with_for_update().one()
        user.role = Role.ADMIN
        user.security_version += 1
        old_session = issue_session(
            db,
            user,
            now=now,
            assurance_level="MFA",
            mfa_verified_at=now,
            mfa_proof_type="TOTP",
        )
        db.commit()

    with TestClient(app) as client:
        current_time = recovery_service._current_time
        monkeypatch.setattr(
            recovery_service,
            "_current_time",
            lambda: recovery_user["confirmed_at"] - timedelta(seconds=1),
        )
        regressed_start = client.post(
            "/auth/mfa/recovery",
            json={
                "email": recovery_user["email"],
                "current_password": PASSWORD,
                "recovery_code": recovery_user["codes"][0],
            },
        )
        assert regressed_start.status_code == 503, regressed_start.text
        assert regressed_start.json() == {"detail": "MFA recovery is unavailable"}
        monkeypatch.setattr(recovery_service, "_current_time", current_time)

        started = client.post(
            "/auth/mfa/recovery",
            json={
                "email": recovery_user["email"],
                "current_password": PASSWORD,
                "recovery_code": recovery_user["codes"][0],
            },
        )
        assert started.status_code == 202, started.text
        body = started.json()
        assert body["recovery_required"] is True
        assert "access_token" not in body and "refresh_token" not in body
        assert client.cookies.get("sjsg_refresh") is None
        raw_recovery = client.cookies.get(mfa_challenge_cookie_name())
        assert raw_recovery

        with SessionLocal() as db:
            recovery_challenge = db.query(MfaAuthenticationChallenge).filter_by(
                user_id=recovery_user["id"], purpose="RECOVERY"
            ).one()
            challenge_created_at = recovery_challenge.created_at
        monkeypatch.setattr(
            recovery_service,
            "_current_time",
            lambda: challenge_created_at - timedelta(seconds=1),
        )
        regressed_confirm = client.post(
            "/auth/mfa/recovery/confirm",
            headers={"X-CSRF-Token": body["csrf_token"]},
            json={"totp_code": pyotp.TOTP(body["secret"]).now()},
        )
        assert regressed_confirm.status_code == 503, regressed_confirm.text
        assert regressed_confirm.json() == {
            "detail": "MFA recovery is unavailable"
        }
        monkeypatch.setattr(recovery_service, "_current_time", current_time)

        missing_csrf = client.post(
            "/auth/mfa/recovery/confirm",
            json={"totp_code": pyotp.TOTP(body["secret"]).now()},
        )
        assert missing_csrf.status_code == 403
        with SessionLocal() as db:
            assert db.query(MfaAuthenticationChallenge).filter_by(
                user_id=recovery_user["id"], purpose="RECOVERY"
            ).one().attempt_count == 0

        old_privilege = client.get(
            "/admin/users",
            headers={"Authorization": f"Bearer {old_session.access_token}"},
        )
        restricted_privilege = client.get(
            "/admin/users",
            headers={"Authorization": f"Bearer {raw_recovery}"},
        )
        assert old_privilege.status_code == restricted_privilege.status_code == 401

        confirmed = client.post(
            "/auth/mfa/recovery/confirm",
            headers={"X-CSRF-Token": body["csrf_token"]},
            json={"totp_code": pyotp.TOTP(body["secret"]).now()},
        )
        assert confirmed.status_code == 200, confirmed.text
        confirmed_body = confirmed.json()
        assert confirmed_body["fresh_authentication_required"] is True
        assert len(confirmed_body["recovery_codes"]) == 10
        assert "access_token" not in confirmed_body and "refresh_token" not in confirmed_body
        assert client.cookies.get("sjsg_refresh") is None
        assert client.cookies.get(mfa_challenge_cookie_name()) is None

        fresh_login = client.post(
            "/auth/login",
            json={"email": recovery_user["email"], "password": PASSWORD},
        )
        assert fresh_login.status_code == 202
        assert "access_token" not in fresh_login.json()
        fresh_csrf = fresh_login.json()["csrf_token"]
        future_code = pyotp.TOTP(body["secret"]).at(datetime.now(UTC) + timedelta(seconds=30))
        fresh_factor = client.post(
            "/auth/mfa/verify",
            headers={"X-CSRF-Token": fresh_csrf},
            json={"totp_code": future_code},
        )
        assert fresh_factor.status_code == 200, fresh_factor.text
        privileged = client.get(
            "/admin/users",
            headers={"Authorization": f"Bearer {fresh_factor.json()['access_token']}"},
        )
        assert privileged.status_code == 200, privileged.text


def test_password_and_code_are_independent_and_no_override_or_lost_code_bypass(
    recovery_user,
):
    markers = ("wrong-password-marker", "AAAA-BBBB-CCCC-DDDD-EEEE-FFFF-0000-1111")
    attempts = (
        (markers[0], recovery_user["codes"][0]),
        (PASSWORD, markers[1]),
    )
    for password, code in attempts:
        with SessionLocal() as db:
            with pytest.raises(MfaLostFactorRecoveryError):
                begin_lost_factor_recovery(
                    db,
                    email=recovery_user["email"],
                    password=password,
                    recovery_code=code,
                    now=BASE_TIME,
                )
            db.commit()

    with TestClient(app) as client:
        password_only = client.post(
            "/auth/mfa/recovery",
            headers={"Authorization": "Bearer administrative-override"},
            json={
                "email": recovery_user["email"],
                "current_password": PASSWORD,
            },
        )
        fake_bootstrap = client.post(
            "/auth/mfa/recovery",
            headers={"Authorization": "Bearer administrative-override"},
            json={
                "email": recovery_user["email"],
                "current_password": PASSWORD,
                "recovery_code": "bootstrap-credential",
            },
        )
        assert password_only.status_code == 422
        assert fake_bootstrap.status_code == 401
        assert "access_token" not in fake_bootstrap.text

    with SessionLocal() as db:
        user = db.get(User, recovery_user["id"])
        factor = db.query(MfaFactor).filter_by(
            user_id=user.id, disabled_at=None
        ).one()
        assert user.security_version == 1
        assert factor.protected_secret is not None
        assert db.query(MfaAuthenticationChallenge).filter_by(
            user_id=user.id, purpose="RECOVERY"
        ).count() == 0
        rendered = repr(
            db.query(SecurityEvent).filter_by(
                user_id=user.id, event_type="mfa_lost_factor_recovery"
            ).all()
        )
        assert all(marker not in rendered for marker in markers)
        db.query(MfaRecoveryCode).filter_by(user_id=user.id).update(
            {MfaRecoveryCode.revoked_at: BASE_TIME}, synchronize_session=False
        )
        db.commit()
    with SessionLocal() as db:
        with pytest.raises(MfaLostFactorRecoveryError):
            begin_lost_factor_recovery(
                db,
                email=recovery_user["email"],
                password=PASSWORD,
                recovery_code=recovery_user["codes"][1],
                now=BASE_TIME,
            )
        db.commit()
    with SessionLocal() as db:
        assert db.query(MfaFactor).filter_by(
            user_id=recovery_user["id"], disabled_at=None
        ).count() == 1


def test_consumed_code_cannot_restart_or_bypass_restricted_reenrollment(recovery_user):
    _begin(recovery_user)
    with SessionLocal() as db:
        with pytest.raises(MfaLostFactorRecoveryError):
            begin_lost_factor_recovery(
                db,
                email=recovery_user["email"],
                password=PASSWORD,
                recovery_code=recovery_user["codes"][0],
                now=BASE_TIME + timedelta(seconds=1),
            )
        db.commit()
    with SessionLocal() as db:
        user = db.query(User).filter(User.id == recovery_user["id"]).with_for_update().one()
        with pytest.raises(MfaLoginError) as blocked:
            begin_password_login(db, user=user, now=BASE_TIME + timedelta(seconds=1))
        assert blocked.value.status_code == 403
        db.commit()
    with SessionLocal() as db:
        assert db.query(MfaAuthenticationChallenge).filter_by(
            user_id=recovery_user["id"], purpose="RECOVERY"
        ).count() == 1
        assert db.query(AuthenticationSession).filter_by(
            user_id=recovery_user["id"], revoked_at=None
        ).count() == 0


def test_concurrent_recovery_has_exactly_one_atomic_winner(recovery_user):
    barrier = Barrier(2)

    def attempt():
        with SessionLocal() as db:
            barrier.wait(timeout=5)
            try:
                result = begin_lost_factor_recovery(
                    db,
                    email=recovery_user["email"],
                    password=PASSWORD,
                    recovery_code=recovery_user["codes"][0],
                    now=BASE_TIME,
                )
                db.commit()
                return ("success", result.raw_token)
            except MfaLostFactorRecoveryError as error:
                db.commit() if error.commit else db.rollback()
                return ("denied", error.status_code)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(attempt), executor.submit(attempt)]
        results = [future.result(timeout=10) for future in futures]
    assert [row[0] for row in results].count("success") == 1
    assert [row[0] for row in results].count("denied") == 1
    with SessionLocal() as db:
        assert db.query(MfaAuthenticationChallenge).filter_by(
            user_id=recovery_user["id"], purpose="RECOVERY"
        ).count() == 1
        assert db.query(MfaFactor).filter_by(
            user_id=recovery_user["id"], confirmed_at=None
        ).count() == 1


def test_expired_capability_is_terminal_and_password_login_remains_closed(
    recovery_user,
):
    issued = _begin(recovery_user)
    with SessionLocal() as db:
        with pytest.raises(MfaLostFactorRecoveryError) as expired:
            confirm_lost_factor_recovery(
                db,
                raw_token=issued.raw_token,
                totp_code=pyotp.TOTP(issued.secret).at(issued.expires_at),
                now=issued.expires_at,
            )
        assert expired.value.clear_cookie
        db.commit()
    with SessionLocal() as db:
        challenge = db.query(MfaAuthenticationChallenge).filter_by(
            user_id=recovery_user["id"], purpose="RECOVERY"
        ).one()
        user = db.query(User).filter(User.id == recovery_user["id"]).with_for_update().one()
        assert challenge.invalidated_at == issued.expires_at
        assert db.query(MfaFactor).filter_by(
            user_id=user.id, confirmed_at=None
        ).one().protected_secret is not None
        with pytest.raises(MfaLoginError):
            begin_password_login(db, user=user, now=issued.expires_at + timedelta(seconds=1))
        db.commit()


def test_security_version_change_rejects_stale_recovery_capability(recovery_user):
    issued = _begin(recovery_user)
    with SessionLocal() as db:
        user = db.query(User).filter(User.id == recovery_user["id"]).with_for_update().one()
        user.security_version += 1
        db.commit()
    with SessionLocal() as db:
        with pytest.raises(MfaLostFactorRecoveryError) as stale:
            confirm_lost_factor_recovery(
                db,
                raw_token=issued.raw_token,
                totp_code=pyotp.TOTP(issued.secret).at(BASE_TIME + timedelta(seconds=30)),
                now=BASE_TIME + timedelta(seconds=30),
            )
        assert stale.value.clear_cookie
        db.commit()
    with SessionLocal() as db:
        challenge = db.query(MfaAuthenticationChallenge).filter_by(
            user_id=recovery_user["id"], purpose="RECOVERY"
        ).one()
        assert challenge.invalidated_at == BASE_TIME + timedelta(seconds=30)
        assert db.query(MfaFactor).filter_by(
            user_id=recovery_user["id"], confirmed_at=None
        ).one().confirmed_at is None
        assert db.query(AuthenticationSession).filter_by(
            user_id=recovery_user["id"], revoked_at=None
        ).count() == 0


def test_concurrent_confirmation_and_replay_have_one_winner(recovery_user):
    issued = _begin(recovery_user)
    confirm_time = BASE_TIME + timedelta(seconds=30)
    code = pyotp.TOTP(issued.secret).at(confirm_time)
    barrier = Barrier(2)

    def attempt():
        with SessionLocal() as db:
            barrier.wait(timeout=5)
            try:
                result = confirm_lost_factor_recovery(
                    db,
                    raw_token=issued.raw_token,
                    totp_code=code,
                    now=confirm_time,
                )
                db.commit()
                return ("success", len(result.recovery_codes))
            except MfaLostFactorRecoveryError as error:
                db.commit() if error.commit else db.rollback()
                return ("denied", error.status_code)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(attempt), executor.submit(attempt)]
        results = sorted(future.result(timeout=10) for future in futures)
    assert results == [("denied", 401), ("success", 10)]
    with SessionLocal() as db:
        challenge = db.query(MfaAuthenticationChallenge).filter_by(
            user_id=recovery_user["id"], purpose="RECOVERY"
        ).one()
        user = db.get(User, recovery_user["id"])
        assert challenge.consumed_at == confirm_time
        assert user.security_version == 3
        assert db.query(MfaRecoveryCode).filter(
            MfaRecoveryCode.user_id == user.id,
            MfaRecoveryCode.factor_id == challenge.factor_id,
            MfaRecoveryCode.used_at.is_(None),
            MfaRecoveryCode.revoked_at.is_(None),
        ).count() == 10
        assert db.query(AuthenticationSession).filter_by(
            user_id=user.id, revoked_at=None
        ).count() == 0


def test_start_and_confirmation_failures_roll_back_every_security_transition(
    recovery_user, monkeypatch
):
    original_event = recovery_service._event

    def fail_event(*args, **kwargs):
        raise RuntimeError("synthetic event persistence failure")

    monkeypatch.setattr(recovery_service, "_event", fail_event)
    with SessionLocal() as db:
        with pytest.raises(RuntimeError):
            begin_lost_factor_recovery(
                db,
                email=recovery_user["email"],
                password=PASSWORD,
                recovery_code=recovery_user["codes"][0],
                now=BASE_TIME,
            )
        db.rollback()
    with SessionLocal() as db:
        user = db.get(User, recovery_user["id"])
        assert user.security_version == 1
        assert db.query(MfaFactor).filter_by(
            user_id=user.id, disabled_at=None, confirmed_at=None
        ).count() == 0
        assert db.query(MfaFactor).filter_by(
            user_id=user.id, disabled_at=None
        ).one().protected_secret is not None
        assert db.query(MfaRecoveryCode).filter_by(
            user_id=user.id, used_at=None, revoked_at=None
        ).count() == 10
        assert db.query(MfaAuthenticationChallenge).filter_by(
            user_id=user.id, purpose="RECOVERY"
        ).count() == 0

    monkeypatch.setattr(recovery_service, "_event", original_event)
    issued = _begin(recovery_user)
    original_store = recovery_service._store_recovery_codes

    def fail_codes(*args, **kwargs):
        raise RuntimeError("synthetic recovery-code persistence failure")

    monkeypatch.setattr(recovery_service, "_store_recovery_codes", fail_codes)
    confirm_time = BASE_TIME + timedelta(seconds=30)
    with SessionLocal() as db:
        with pytest.raises(RuntimeError):
            confirm_lost_factor_recovery(
                db,
                raw_token=issued.raw_token,
                totp_code=pyotp.TOTP(issued.secret).at(confirm_time),
                now=confirm_time,
            )
        db.rollback()
    with SessionLocal() as db:
        challenge = db.query(MfaAuthenticationChallenge).filter_by(
            user_id=recovery_user["id"], purpose="RECOVERY"
        ).one()
        pending = db.get(MfaFactor, challenge.factor_id)
        user = db.get(User, recovery_user["id"])
        assert challenge.consumed_at is None
        assert pending.confirmed_at is None
        assert pending.enrollment_expires_at is not None
        assert user.security_version == 2
        assert db.query(MfaRecoveryCode).filter_by(factor_id=pending.id).count() == 0

    monkeypatch.setattr(recovery_service, "_store_recovery_codes", original_store)
    with SessionLocal() as db:
        completed = confirm_lost_factor_recovery(
            db,
            raw_token=issued.raw_token,
            totp_code=pyotp.TOTP(issued.secret).at(confirm_time),
            now=confirm_time,
        )
        db.commit()
        assert len(completed.recovery_codes) == 10
