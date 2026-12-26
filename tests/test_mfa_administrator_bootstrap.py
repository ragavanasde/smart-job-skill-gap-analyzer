from __future__ import annotations

from base64 import urlsafe_b64decode
from concurrent.futures import ThreadPoolExecutor
from copy import copy
from datetime import UTC, datetime, timedelta
from io import StringIO
from threading import Barrier
from uuid import uuid4

import pyotp
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import or_

from app.core.config import settings
from app.core.security import hash_password
from app.db.database import SessionLocal
from app.main import app
from app.models.admin import AdminActivityLog
from app.models.identity import (
    AdministratorMfaBootstrapCredential,
    AuthenticationAbuseBucket,
    AuthenticationSession,
    MfaAuthenticationChallenge,
    MfaFactor,
    MfaRecoveryCode,
    SecurityEvent,
)
from app.models.user import Role, User
from app.scripts.admin_mfa_bootstrap import run as run_bootstrap_cli
from app.services.authentication_session_service import issue_session
from app.services.mfa_administrator_bootstrap_service import (
    AdministratorMfaBootstrapError,
    begin_administrator_bootstrap_enrollment,
    confirm_administrator_bootstrap_enrollment,
    issue_administrator_bootstrap_credential,
    replace_administrator_bootstrap_credential,
    revoke_administrator_bootstrap_credential,
)
from app.services.mfa_authentication_service import (
    mfa_challenge_cookie_name,
    mfa_challenge_csrf_cookie_name,
)
from app.services.mfa_enrollment_service import MfaOperationError
import app.services.mfa_administrator_bootstrap_service as bootstrap_service


PASSWORD = "R5.4e-Administrator-Bootstrap!"
BASE_TIME = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)


class PrivateTty(StringIO):
    def isatty(self) -> bool:
        return True


@pytest.fixture(autouse=True)
def _enable_offline_bootstrap(monkeypatch):
    monkeypatch.setattr(settings, "MFA_AUTHENTICATION_ENABLED", True)
    monkeypatch.setattr(settings, "MFA_ADMIN_BOOTSTRAP_CLI_ENABLED", True)


@pytest.fixture
def bootstrap_admin():
    email = f"bootstrap-admin-{uuid4().hex}@example.test"
    with SessionLocal() as db:
        user = User(
            full_name="Synthetic Bootstrap Administrator",
            email=email,
            password_hash=hash_password(PASSWORD),
            role=Role.ADMIN,
            is_active=True,
            created_at=BASE_TIME - timedelta(days=1),
            updated_at=BASE_TIME - timedelta(days=1),
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        user_id = user.id
    try:
        yield {"id": user_id, "email": email}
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
            db.query(User).filter(User.id == user_id).delete(
                synchronize_session=False
            )
            db.commit()


def _issue(admin: dict[str, object], *, now: datetime = BASE_TIME):
    with SessionLocal() as db:
        issued = issue_administrator_bootstrap_credential(
            db,
            user_id=int(admin["id"]),
            email_confirmation=str(admin["email"]),
            now=now,
        )
        db.commit()
        return issued


def _begin(raw_credential: str, *, now: datetime = BASE_TIME + timedelta(seconds=1)):
    with SessionLocal() as db:
        issued = begin_administrator_bootstrap_enrollment(
            db, raw_credential=raw_credential, now=now
        )
        db.commit()
        return issued


def test_cli_requires_private_tty_and_displays_256_bit_credential_once(
    bootstrap_admin,
):
    bootstrap_routes = {
        path for path in app.openapi()["paths"] if "/mfa/bootstrap" in path
    }
    assert bootstrap_routes == {
        "/auth/mfa/bootstrap",
        "/auth/mfa/bootstrap/confirm",
    }
    redirected = StringIO()
    refused = run_bootstrap_cli(
        [
            "issue",
            "--user-id",
            str(bootstrap_admin["id"]),
            "--confirm-private-handover",
        ],
        input_stream=PrivateTty(f"{bootstrap_admin['email']}\n"),
        output_stream=redirected,
        error_stream=StringIO(),
        now=BASE_TIME,
    )
    assert refused == 2
    with SessionLocal() as db:
        assert db.query(AdministratorMfaBootstrapCredential).filter_by(
            user_id=bootstrap_admin["id"]
        ).count() == 0

    output = PrivateTty()
    errors = StringIO()
    result = run_bootstrap_cli(
        [
            "issue",
            "--user-id",
            str(bootstrap_admin["id"]),
            "--confirm-private-handover",
        ],
        input_stream=PrivateTty(f"{bootstrap_admin['email']}\n"),
        output_stream=output,
        error_stream=errors,
        now=BASE_TIME,
    )
    assert result == 0 and errors.getvalue() == ""
    lines = output.getvalue().splitlines()
    raw = lines[1]
    assert len(urlsafe_b64decode(raw + "=" * (-len(raw) % 4))) == 32

    with SessionLocal() as db:
        row = db.query(AdministratorMfaBootstrapCredential).filter_by(
            user_id=bootstrap_admin["id"]
        ).one()
        assert row.credential_hash != raw
        assert raw not in repr(row)
        assert row.expires_at == BASE_TIME + timedelta(minutes=10)
        rendered = repr(
            db.query(SecurityEvent).filter_by(user_id=bootstrap_admin["id"]).all()
        )
        assert raw not in rendered


def test_eligibility_requires_active_admin_and_permanently_denies_confirmed_history(
    bootstrap_admin,
):
    with SessionLocal() as db:
        user = db.query(User).filter_by(id=bootstrap_admin["id"]).with_for_update().one()
        user.role = Role.USER
        db.commit()
    with SessionLocal() as db:
        with pytest.raises(AdministratorMfaBootstrapError) as not_admin:
            issue_administrator_bootstrap_credential(
                db,
                user_id=bootstrap_admin["id"],
                email_confirmation=bootstrap_admin["email"],
                now=BASE_TIME,
            )
        assert not_admin.value.reason == "account_ineligible"
        db.commit()

    with SessionLocal() as db:
        user = db.query(User).filter_by(id=bootstrap_admin["id"]).with_for_update().one()
        user.role = Role.ADMIN
        user.is_active = False
        db.commit()
    with SessionLocal() as db:
        with pytest.raises(AdministratorMfaBootstrapError):
            issue_administrator_bootstrap_credential(
                db,
                user_id=bootstrap_admin["id"],
                email_confirmation=bootstrap_admin["email"],
                now=BASE_TIME,
            )
        db.commit()

    with SessionLocal() as db:
        user = db.query(User).filter_by(id=bootstrap_admin["id"]).with_for_update().one()
        user.is_active = True
        factor = MfaFactor(
            user_id=user.id,
            factor_type="TOTP",
            protected_secret=None,
            secret_key_version=None,
            enrollment_expires_at=None,
            confirmed_at=BASE_TIME - timedelta(minutes=20),
            disabled_at=BASE_TIME - timedelta(minutes=10),
            created_at=BASE_TIME - timedelta(minutes=30),
        )
        db.add(factor)
        db.commit()
    with SessionLocal() as db:
        with pytest.raises(AdministratorMfaBootstrapError) as historical:
            issue_administrator_bootstrap_credential(
                db,
                user_id=bootstrap_admin["id"],
                email_confirmation=bootstrap_admin["email"],
                now=BASE_TIME,
            )
        assert historical.value.reason == "account_ineligible"
        db.commit()


def test_valid_bootstrap_consumes_once_issues_no_session_and_requires_fresh_login(
    bootstrap_admin,
):
    issued_at = datetime.now(UTC)
    credential = _issue(bootstrap_admin, now=issued_at)
    with TestClient(app) as client:
        started = client.post(
            "/auth/mfa/bootstrap",
            json={"credential": credential.raw_credential},
        )
        assert started.status_code == 202, started.text
        body = started.json()
        assert body["bootstrap_required"] is True
        assert "access_token" not in body and "refresh_token" not in body
        raw_cookie = client.cookies.get(mfa_challenge_cookie_name())
        assert raw_cookie == credential.raw_credential

        missing_csrf = client.post(
            "/auth/mfa/bootstrap/confirm",
            json={"totp_code": pyotp.TOTP(body["secret"]).now()},
        )
        assert missing_csrf.status_code == 403
        with SessionLocal() as db:
            row = db.get(
                AdministratorMfaBootstrapCredential, credential.credential_id
            )
            assert row.attempt_count == 0 and row.consumed_at is None

        restricted = client.get(
            "/admin/users",
            headers={"Authorization": f"Bearer {credential.raw_credential}"},
        )
        assert restricted.status_code == 401
        confirmed = client.post(
            "/auth/mfa/bootstrap/confirm",
            headers={"X-CSRF-Token": body["csrf_token"]},
            json={"totp_code": pyotp.TOTP(body["secret"]).now()},
        )
        assert confirmed.status_code == 200, confirmed.text
        assert confirmed.json()["fresh_authentication_required"] is True
        assert len(confirmed.json()["recovery_codes"]) == 10
        assert "access_token" not in confirmed.text
        assert client.cookies.get(mfa_challenge_cookie_name()) is None
        with SessionLocal() as db:
            assert db.query(AuthenticationSession).filter_by(
                user_id=bootstrap_admin["id"]
            ).count() == 0

        fresh_login = client.post(
            "/auth/login",
            json={"email": bootstrap_admin["email"], "password": PASSWORD},
        )
        assert fresh_login.status_code == 202
        future_code = pyotp.TOTP(body["secret"]).at(
            datetime.now(UTC) + timedelta(seconds=30)
        )
        authenticated = client.post(
            "/auth/mfa/verify",
            headers={"X-CSRF-Token": fresh_login.json()["csrf_token"]},
            json={"totp_code": future_code},
        )
        assert authenticated.status_code == 200, authenticated.text
        privileged = client.get(
            "/admin/users",
            headers={
                "Authorization": f"Bearer {authenticated.json()['access_token']}"
            },
        )
        assert privileged.status_code == 200

    with SessionLocal() as db:
        row = db.get(AdministratorMfaBootstrapCredential, credential.credential_id)
        assert row.consumed_at is not None and row.revoked_at is None
        assert db.query(AuthenticationSession).filter_by(
            user_id=bootstrap_admin["id"]
        ).count() == 1
        assert db.query(MfaRecoveryCode).filter_by(
            user_id=bootstrap_admin["id"]
        ).count() == 10
    with SessionLocal() as db:
        with pytest.raises(AdministratorMfaBootstrapError):
            confirm_administrator_bootstrap_enrollment(
                db,
                raw_credential=credential.raw_credential,
                totp_code="000000",
                now=datetime.now(UTC),
            )
        db.commit()


def test_expired_credential_fails_closed_until_explicit_replacement(bootstrap_admin):
    first = _issue(bootstrap_admin)
    with SessionLocal() as db:
        with pytest.raises(AdministratorMfaBootstrapError) as expired:
            begin_administrator_bootstrap_enrollment(
                db,
                raw_credential=first.raw_credential,
                now=BASE_TIME + timedelta(minutes=10),
            )
        assert expired.value.reason == "credential_unavailable"
        db.commit()
    with SessionLocal() as db:
        replacement = replace_administrator_bootstrap_credential(
            db,
            user_id=bootstrap_admin["id"],
            email_confirmation=bootstrap_admin["email"],
            now=BASE_TIME + timedelta(minutes=10, seconds=1),
        )
        db.commit()
    with SessionLocal() as db:
        first_row = db.get(AdministratorMfaBootstrapCredential, first.credential_id)
        replacement_row = db.get(
            AdministratorMfaBootstrapCredential, replacement.credential_id
        )
        user = db.get(User, bootstrap_admin["id"])
        assert first_row.revocation_reason == "REPLACED"
        assert first_row.replaced_by_id == replacement_row.id
        assert replacement_row.issued_security_version == user.security_version == 1
    with SessionLocal() as db:
        with pytest.raises(AdministratorMfaBootstrapError):
            begin_administrator_bootstrap_enrollment(
                db,
                raw_credential=first.raw_credential,
                now=BASE_TIME + timedelta(minutes=10, seconds=2),
            )
        db.commit()
    _begin(
        replacement.raw_credential,
        now=BASE_TIME + timedelta(minutes=10, seconds=2),
    )


def test_concurrent_redemption_and_confirmation_have_exactly_one_winner(
    bootstrap_admin,
):
    credential = _issue(bootstrap_admin)
    start_barrier = Barrier(2)

    def start_once():
        with SessionLocal() as db:
            start_barrier.wait(timeout=5)
            try:
                result = begin_administrator_bootstrap_enrollment(
                    db,
                    raw_credential=credential.raw_credential,
                    now=BASE_TIME + timedelta(seconds=1),
                )
                db.commit()
                return ("success", result.secret)
            except AdministratorMfaBootstrapError as error:
                db.commit() if error.commit else db.rollback()
                return ("denied", None)

    with ThreadPoolExecutor(max_workers=2) as pool:
        starts = list(pool.map(lambda _: start_once(), range(2)))
    assert [result[0] for result in starts].count("success") == 1
    secret = next(result[1] for result in starts if result[0] == "success")

    confirm_barrier = Barrier(2)

    def confirm_once():
        with SessionLocal() as db:
            confirm_barrier.wait(timeout=5)
            try:
                confirm_administrator_bootstrap_enrollment(
                    db,
                    raw_credential=credential.raw_credential,
                    totp_code=pyotp.TOTP(secret).at(BASE_TIME + timedelta(seconds=2)),
                    now=BASE_TIME + timedelta(seconds=2),
                )
                db.commit()
                return "success"
            except AdministratorMfaBootstrapError as error:
                db.commit() if error.commit else db.rollback()
                return "denied"

    with ThreadPoolExecutor(max_workers=2) as pool:
        confirms = list(pool.map(lambda _: confirm_once(), range(2)))
    assert confirms.count("success") == confirms.count("denied") == 1
    with SessionLocal() as db:
        assert db.query(MfaFactor).filter_by(
            user_id=bootstrap_admin["id"], disabled_at=None
        ).count() == 1
        assert db.query(MfaRecoveryCode).filter_by(
            user_id=bootstrap_admin["id"]
        ).count() == 10


def test_operator_revocation_invalidates_sessions_challenges_and_pending_factor(
    bootstrap_admin,
):
    credential = _issue(bootstrap_admin)
    pending = _begin(credential.raw_credential)
    with SessionLocal() as db:
        user = db.query(User).filter_by(id=bootstrap_admin["id"]).with_for_update().one()
        session = issue_session(db, user, now=BASE_TIME + timedelta(seconds=1))
        challenge = MfaAuthenticationChallenge(
            user_id=user.id,
            purpose="LOGIN",
            token_hash="a" * 64,
            attempt_count=0,
            security_version=user.security_version,
            expires_at=BASE_TIME + timedelta(minutes=5),
            created_at=BASE_TIME + timedelta(seconds=1),
        )
        db.add(challenge)
        db.commit()
        session_id = session.session_id
        challenge_id = challenge.id
    with SessionLocal() as db:
        revoked = revoke_administrator_bootstrap_credential(
            db,
            user_id=bootstrap_admin["id"],
            email_confirmation=bootstrap_admin["email"],
            now=BASE_TIME + timedelta(seconds=2),
        )
        db.commit()
        assert revoked.sessions_revoked == 1
    with SessionLocal() as db:
        row = db.get(AdministratorMfaBootstrapCredential, credential.credential_id)
        user = db.get(User, bootstrap_admin["id"])
        assert row.revocation_reason == "OPERATOR_REVOKED" and row.factor_id is None
        assert db.get(AuthenticationSession, session_id).revoked_at is not None
        assert db.get(MfaAuthenticationChallenge, challenge_id).invalidated_at is not None
        assert db.query(MfaFactor).filter_by(user_id=user.id).count() == 0
        assert user.security_version == 1
        assert pending.secret not in repr(row)


def test_security_version_change_invalidates_use_and_requires_replacement(
    bootstrap_admin,
):
    first = _issue(bootstrap_admin)
    with SessionLocal() as db:
        user = db.query(User).filter_by(id=bootstrap_admin["id"]).with_for_update().one()
        user.security_version += 1
        db.commit()
    with SessionLocal() as db:
        with pytest.raises(AdministratorMfaBootstrapError) as stale:
            begin_administrator_bootstrap_enrollment(
                db,
                raw_credential=first.raw_credential,
                now=BASE_TIME + timedelta(seconds=1),
            )
        assert stale.value.reason == "security_version_changed"
        db.commit()
    with SessionLocal() as db:
        first_row = db.get(AdministratorMfaBootstrapCredential, first.credential_id)
        assert first_row.consumed_at is first_row.revoked_at is None
        replacement = replace_administrator_bootstrap_credential(
            db,
            user_id=bootstrap_admin["id"],
            email_confirmation=bootstrap_admin["email"],
            now=BASE_TIME + timedelta(seconds=2),
        )
        db.commit()
    assert replacement.raw_credential != first.raw_credential
    with SessionLocal() as db:
        user = db.get(User, bootstrap_admin["id"])
        successor = db.get(
            AdministratorMfaBootstrapCredential, replacement.credential_id
        )
        assert successor.issued_security_version == user.security_version == 2


def test_invalid_totp_is_durably_throttled_and_exhausts_credential(
    bootstrap_admin, monkeypatch
):
    issued_at = datetime.now(UTC)
    credential = _issue(bootstrap_admin, now=issued_at)
    monkeypatch.setattr(
        bootstrap_service, "verify_totp_and_get_timestep", lambda **_: None
    )
    with TestClient(app) as client:
        started = client.post(
            "/auth/mfa/bootstrap",
            json={"credential": credential.raw_credential},
        )
        assert started.status_code == 202
        csrf = started.json()["csrf_token"]
        original_cookies = {
            cookie.name: copy(cookie)
            for cookie in client.cookies.jar
            if cookie.name
            in {mfa_challenge_cookie_name(), mfa_challenge_csrf_cookie_name()}
        }
        assert set(original_cookies) == {
            mfa_challenge_cookie_name(),
            mfa_challenge_csrf_cookie_name(),
        }
        assert {
            (cookie.domain, cookie.path, cookie.domain_specified)
            for cookie in original_cookies.values()
        } == {("testserver.local", "/", False)}
        for _ in range(5):
            denied = client.post(
                "/auth/mfa/bootstrap/confirm",
                headers={"X-CSRF-Token": csrf},
                json={"totp_code": "000000"},
            )
            assert denied.status_code == 401
        # Exhaustion deliberately clears both cookies. Restore the original
        # bound pair to exercise the durable challenge throttle rather than
        # failing earlier at the independent CSRF boundary.
        for cookie in original_cookies.values():
            client.cookies.jar.set_cookie(copy(cookie))
        throttled = client.post(
            "/auth/mfa/bootstrap/confirm",
            headers={"X-CSRF-Token": csrf},
            json={"totp_code": "000000"},
        )
        assert throttled.status_code == 429
        exhausted = client.post(
            "/auth/mfa/bootstrap",
            json={"credential": credential.raw_credential},
        )
        assert exhausted.status_code == 401
        deletion_headers = exhausted.headers.get_list("set-cookie")
        for cookie_name in (
            mfa_challenge_cookie_name(),
            mfa_challenge_csrf_cookie_name(),
        ):
            directives = [
                value
                for value in deletion_headers
                if value.startswith(f'{cookie_name}=""')
            ]
            assert len(directives) == 1
            assert "Max-Age=0" in directives[0]
            assert "Path=/" in directives[0]
            assert "Domain=" not in directives[0]
        assert client.cookies.get(mfa_challenge_cookie_name()) is None
        assert client.cookies.get(mfa_challenge_csrf_cookie_name()) is None

    with SessionLocal() as db:
        row = db.get(AdministratorMfaBootstrapCredential, credential.credential_id)
        assert row.attempt_count == 5
        assert row.revocation_reason == "ATTEMPTS_EXHAUSTED"
        assert row.factor_id is None
        assert db.query(AuthenticationAbuseBucket).filter_by(action="MFA").count() >= 3


def test_clock_regression_and_confirmation_failure_leave_state_rollback_safe(
    bootstrap_admin, monkeypatch
):
    credential = _issue(bootstrap_admin)
    with SessionLocal() as db:
        with pytest.raises(AdministratorMfaBootstrapError) as backwards:
            begin_administrator_bootstrap_enrollment(
                db,
                raw_credential=credential.raw_credential,
                now=BASE_TIME - timedelta(seconds=1),
            )
        assert backwards.value.status_code == 503
        db.commit()
    pending = _begin(credential.raw_credential)

    def fail_codes(*args, **kwargs):
        raise MfaOperationError(503, "synthetic rollback", commit=False)

    monkeypatch.setattr(bootstrap_service, "_store_recovery_codes", fail_codes)
    with SessionLocal() as db:
        with pytest.raises(AdministratorMfaBootstrapError) as failed:
            confirm_administrator_bootstrap_enrollment(
                db,
                raw_credential=credential.raw_credential,
                totp_code=pyotp.TOTP(pending.secret).at(
                    BASE_TIME + timedelta(seconds=2)
                ),
                now=BASE_TIME + timedelta(seconds=2),
            )
        assert failed.value.status_code == 503 and failed.value.commit is False
        db.rollback()
    with SessionLocal() as db:
        row = db.get(AdministratorMfaBootstrapCredential, credential.credential_id)
        factor = db.get(MfaFactor, row.factor_id)
        user = db.get(User, bootstrap_admin["id"])
        assert row.consumed_at is None and row.revoked_at is None
        assert factor.confirmed_at is None and factor.protected_secret is not None
        assert user.security_version == 0
        assert db.query(MfaRecoveryCode).filter_by(user_id=user.id).count() == 0
