"""R5.3 password-to-MFA login challenges and atomic verification."""

from __future__ import annotations

from base64 import urlsafe_b64decode, urlsafe_b64encode
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
import hashlib
import hmac
import secrets

from fastapi import HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.mfa_security import (
    MFA_CHALLENGE_LIFETIME_SECONDS,
    MFA_CHALLENGE_MAX_ATTEMPTS,
    MfaSecurityError,
    digest_recovery_code,
    verify_totp_and_get_timestep,
)
from app.core.security import token_digest
from app.models.identity import (
    MfaAuthenticationChallenge,
    MfaFactor,
    MfaRecoveryCode,
    SecurityEvent,
)
from app.models.user import Role, User
from app.services.authentication_session_service import (
    CSRF_HEADER,
    IssuedSession,
    issue_session,
)
from app.services.mfa_enrollment_service import (
    MfaOperationError,
    _decrypt_factor,
    require_mfa_enrollment,
)


MFA_CHALLENGE_COOKIE_PRODUCTION = "__Host-sjsg_mfa_challenge"
MFA_CHALLENGE_COOKIE_NONPRODUCTION = "sjsg_mfa_challenge"
MFA_CHALLENGE_CSRF_COOKIE_PRODUCTION = "__Host-sjsg_mfa_csrf"
MFA_CHALLENGE_CSRF_COOKIE_NONPRODUCTION = "sjsg_mfa_csrf"
GENERIC_MFA_LOGIN_FAILURE = "MFA authentication failed"
_SECURITY_VERSION_BYTES = 8
_CHALLENGE_RANDOM_BYTES = 32
_CHALLENGE_TOKEN_BYTES = _SECURITY_VERSION_BYTES + _CHALLENGE_RANDOM_BYTES


class MfaLoginError(Exception):
    """Expected secret-safe login result with explicit transaction handling."""

    def __init__(
        self,
        status_code: int = status.HTTP_401_UNAUTHORIZED,
        detail: str = GENERIC_MFA_LOGIN_FAILURE,
        *,
        commit: bool = True,
        clear_cookie: bool = False,
    ) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.commit = commit
        self.clear_cookie = clear_cookie


@dataclass(frozen=True)
class LoginChallengeIssued:
    raw_token: str = field(repr=False)
    csrf_token: str = field(repr=False)
    expires_at: datetime


@dataclass(frozen=True)
class MfaLoginCompleted:
    issued_session: IssuedSession = field(repr=False)
    user_id: int


def _utc(value: datetime | None) -> datetime:
    instant = value or datetime.now(UTC)
    if instant.tzinfo is None:
        raise ValueError("MFA timestamps must be timezone-aware")
    return instant.astimezone(UTC)


def _encode(value: bytes) -> str:
    return urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _decode_token(raw_token: object) -> tuple[str, int] | None:
    if not isinstance(raw_token, str) or not raw_token or "=" in raw_token:
        return None
    try:
        raw_token.encode("ascii")
        decoded = urlsafe_b64decode(raw_token + "=" * (-len(raw_token) % 4))
    except (TypeError, ValueError, UnicodeEncodeError):
        return None
    if len(decoded) != _CHALLENGE_TOKEN_BYTES or _encode(decoded) != raw_token:
        return None
    security_version = int.from_bytes(decoded[:_SECURITY_VERSION_BYTES], "big")
    return raw_token, security_version


def _new_token(security_version: int) -> str:
    if security_version < 0 or security_version >= 2 ** (8 * _SECURITY_VERSION_BYTES):
        raise MfaLoginError(status.HTTP_503_SERVICE_UNAVAILABLE, commit=False)
    return _encode(
        security_version.to_bytes(_SECURITY_VERSION_BYTES, "big")
        + secrets.token_bytes(_CHALLENGE_RANDOM_BYTES)
    )


def _challenge_digest(raw_token: str) -> str:
    return hashlib.sha256(
        b"sjsg.mfa-login-challenge|v=1\x00" + raw_token.encode("utf-8")
    ).hexdigest()


def challenge_bucket_identifier(raw_token: str) -> str:
    """Return a bounded non-secret identifier for the HMAC-keyed abuse bucket."""
    if not isinstance(raw_token, str):
        raw_token = ""
    return hashlib.sha256(
        b"sjsg.mfa-challenge-bucket|v=1\x00"
        + raw_token[:1024].encode("utf-8", errors="replace")
    ).hexdigest()


def mfa_challenge_cookie_name() -> str:
    return (
        MFA_CHALLENGE_COOKIE_PRODUCTION
        if settings.ENVIRONMENT.strip().casefold() == "production"
        else MFA_CHALLENGE_COOKIE_NONPRODUCTION
    )


def mfa_challenge_csrf_cookie_name() -> str:
    return (
        MFA_CHALLENGE_CSRF_COOKIE_PRODUCTION
        if settings.ENVIRONMENT.strip().casefold() == "production"
        else MFA_CHALLENGE_CSRF_COOKIE_NONPRODUCTION
    )


def _csrf_key() -> bytes:
    return hmac.new(
        settings.JWT_SECRET_KEY.encode("utf-8"),
        b"sjsg-mfa-challenge-csrf-key-v1",
        hashlib.sha256,
    ).digest()


def challenge_csrf_token_for(raw_token: str) -> str:
    nonce = secrets.token_urlsafe(24)
    signature = hmac.new(
        _csrf_key(),
        (
            "sjsg-mfa-challenge-csrf-v1\0"
            f"{_challenge_digest(raw_token)}\0{nonce}"
        ).encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    return f"{nonce}.{signature}"


def validate_mfa_challenge_csrf(request: Request, raw_token: str) -> None:
    cookie = request.cookies.get(mfa_challenge_csrf_cookie_name(), "")
    header = request.headers.get(CSRF_HEADER, "")
    if not cookie or not header or not hmac.compare_digest(cookie, header):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "CSRF validation failed")
    try:
        nonce, signature = cookie.split(".", 1)
    except ValueError:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "CSRF validation failed") from None
    expected = hmac.new(
        _csrf_key(),
        (
            "sjsg-mfa-challenge-csrf-v1\0"
            f"{_challenge_digest(raw_token)}\0{nonce}"
        ).encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    if not nonce or not hmac.compare_digest(signature, expected):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "CSRF validation failed")


def set_mfa_challenge_cookies(
    response: Response, raw_token: str, csrf_token: str
) -> None:
    production = settings.ENVIRONMENT.strip().casefold() == "production"
    response.set_cookie(
        mfa_challenge_cookie_name(),
        raw_token,
        max_age=MFA_CHALLENGE_LIFETIME_SECONDS,
        path="/",
        secure=production,
        httponly=True,
        samesite="lax",
    )
    response.set_cookie(
        mfa_challenge_csrf_cookie_name(),
        csrf_token,
        max_age=MFA_CHALLENGE_LIFETIME_SECONDS,
        path="/",
        secure=production,
        httponly=False,
        samesite="lax",
    )


def clear_mfa_challenge_cookies(response: Response) -> None:
    production = settings.ENVIRONMENT.strip().casefold() == "production"
    response.delete_cookie(
        mfa_challenge_cookie_name(),
        path="/",
        secure=production,
        httponly=True,
        samesite="lax",
    )
    response.delete_cookie(
        mfa_challenge_csrf_cookie_name(),
        path="/",
        secure=production,
        httponly=False,
        samesite="lax",
    )


def _event(
    db: Session,
    *,
    user_id: int,
    challenge_id: int | None,
    outcome: str,
    reason: str,
    now: datetime,
) -> None:
    db.add(
        SecurityEvent(
            user_id=user_id,
            actor_user_id=user_id,
            event_type="mfa_login_challenge",
            outcome=outcome,
            target_type="mfa_authentication_challenge",
            target_identifier=(str(challenge_id) if challenge_id is not None else None),
            redacted_metadata={"reason": reason},
            created_at=now,
        )
    )


def begin_password_login(
    db: Session,
    *,
    user: User,
    now: datetime | None = None,
) -> LoginChallengeIssued | None:
    """Return a challenge for an active factor, or None for legacy candidates."""
    instant = _utc(now)
    factor = (
        db.query(MfaFactor)
        .filter(
            MfaFactor.user_id == user.id,
            MfaFactor.confirmed_at.is_not(None),
            MfaFactor.disabled_at.is_(None),
        )
        .with_for_update()
        .first()
    )
    if factor is None:
        recovery_history = (
            db.query(MfaAuthenticationChallenge.id)
            .filter(
                MfaAuthenticationChallenge.user_id == user.id,
                MfaAuthenticationChallenge.purpose == "RECOVERY",
            )
            .first()
        )
        if recovery_history is not None:
            _event(
                db,
                user_id=user.id,
                challenge_id=int(recovery_history.id),
                outcome="DENIED",
                reason="lost_factor_recovery_incomplete",
                now=instant,
            )
            raise MfaLoginError(status.HTTP_403_FORBIDDEN, clear_cookie=True)
        if user.role == Role.ADMIN:
            _event(
                db,
                user_id=user.id,
                challenge_id=None,
                outcome="DENIED",
                reason="privileged_bootstrap_required",
                now=instant,
            )
            raise MfaLoginError(status.HTTP_403_FORBIDDEN, clear_cookie=True)
        return None

    try:
        require_mfa_enrollment()
    except MfaOperationError:
        raise MfaLoginError(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            commit=False,
            clear_cookie=True,
        ) from None

    predecessors = (
        db.query(MfaAuthenticationChallenge)
        .filter(
            MfaAuthenticationChallenge.user_id == user.id,
            MfaAuthenticationChallenge.purpose == "LOGIN",
            MfaAuthenticationChallenge.consumed_at.is_(None),
            MfaAuthenticationChallenge.invalidated_at.is_(None),
        )
        .with_for_update()
        .all()
    )
    for predecessor in predecessors:
        predecessor.invalidated_at = max(instant, _utc(predecessor.created_at))
    raw_token = _new_token(user.security_version)
    challenge = MfaAuthenticationChallenge(
        user_id=user.id,
        factor_id=factor.id,
        purpose="LOGIN",
        token_hash=_challenge_digest(raw_token),
        attempt_count=0,
        security_version=user.security_version,
        expires_at=instant + timedelta(seconds=MFA_CHALLENGE_LIFETIME_SECONDS),
        created_at=instant,
    )
    db.add(challenge)
    db.flush()
    _event(
        db,
        user_id=user.id,
        challenge_id=challenge.id,
        outcome="SUCCESS",
        reason="issued",
        now=instant,
    )
    return LoginChallengeIssued(
        raw_token=raw_token,
        csrf_token=challenge_csrf_token_for(raw_token),
        expires_at=challenge.expires_at,
    )


def find_login_challenge_identity(
    db: Session, raw_token: str
) -> tuple[int, int] | None:
    parsed = _decode_token(raw_token)
    if parsed is None:
        return None
    row = (
        db.query(MfaAuthenticationChallenge.id, MfaAuthenticationChallenge.user_id)
        .filter(
            MfaAuthenticationChallenge.token_hash == _challenge_digest(parsed[0]),
            MfaAuthenticationChallenge.purpose == "LOGIN",
        )
        .first()
    )
    return (int(row.id), int(row.user_id)) if row is not None else None


def _deny(
    db: Session,
    *,
    challenge: MfaAuthenticationChallenge,
    reason: str,
    now: datetime,
    clear_cookie: bool = False,
) -> None:
    _event(
        db,
        user_id=challenge.user_id,
        challenge_id=challenge.id,
        outcome="DENIED",
        reason=reason,
        now=now,
    )
    raise MfaLoginError(clear_cookie=clear_cookie)


def verify_login_challenge(
    db: Session,
    *,
    raw_token: str,
    totp_code: str | None = None,
    recovery_code: str | None = None,
    now: datetime | None = None,
) -> MfaLoginCompleted:
    """Atomically consume one challenge and factor proof before session issuance."""
    instant = _utc(now)
    parsed = _decode_token(raw_token)
    if parsed is None or (totp_code is None) == (recovery_code is None):
        raise MfaLoginError(commit=False, clear_cookie=parsed is None)
    canonical_token, issued_security_version = parsed
    identity = find_login_challenge_identity(db, canonical_token)
    if identity is None:
        raise MfaLoginError(commit=False, clear_cookie=True)

    challenge_id, user_id = identity
    user = db.query(User).filter(User.id == user_id).with_for_update().first()
    challenge = (
        db.query(MfaAuthenticationChallenge)
        .filter(MfaAuthenticationChallenge.id == challenge_id)
        .with_for_update()
        .first()
    )
    if challenge is None:
        raise MfaLoginError(commit=False, clear_cookie=True)
    if (
        user is None
        or not user.is_active
        or user.security_version != issued_security_version
        or challenge.user_id != user_id
        or challenge.purpose != "LOGIN"
        or challenge.consumed_at is not None
        or challenge.invalidated_at is not None
    ):
        if challenge.consumed_at is None and challenge.invalidated_at is None:
            challenge.invalidated_at = instant
            _deny(
                db,
                challenge=challenge,
                reason="challenge_stale",
                now=instant,
                clear_cookie=True,
            )
        _deny(
            db,
            challenge=challenge,
            reason="challenge_unavailable",
            now=instant,
            clear_cookie=True,
        )
    if _utc(challenge.expires_at) <= instant:
        challenge.invalidated_at = instant
        _deny(
            db,
            challenge=challenge,
            reason="challenge_expired",
            now=instant,
            clear_cookie=True,
        )
    if challenge.attempt_count >= MFA_CHALLENGE_MAX_ATTEMPTS:
        challenge.invalidated_at = instant
        _deny(
            db,
            challenge=challenge,
            reason="challenge_attempts_exhausted",
            now=instant,
            clear_cookie=True,
        )

    factor = (
        db.query(MfaFactor)
        .filter(
            MfaFactor.id == challenge.factor_id,
            MfaFactor.user_id == user.id,
        )
        .with_for_update()
        .first()
    )
    if (
        factor is None
        or factor.confirmed_at is None
        or factor.disabled_at is not None
        or factor.protected_secret is None
        or factor.secret_key_version is None
    ):
        challenge.invalidated_at = instant
        _deny(
            db,
            challenge=challenge,
            reason="factor_unavailable",
            now=instant,
            clear_cookie=True,
        )

    challenge.attempt_count += 1
    proof_valid = False
    proof_type: str | None = None
    if totp_code is not None:
        try:
            secret = _decrypt_factor(
                db,
                factor=factor,
                event_type="mfa_login_challenge",
                now=instant,
            )
        except MfaOperationError as error:
            raise MfaLoginError(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                commit=error.commit,
                clear_cookie=True,
            ) from None
        timestep = verify_totp_and_get_timestep(
            secret=secret,
            code=totp_code,
            at_time=instant,
            last_accepted_timestep=factor.last_accepted_timestep,
        )
        if timestep is not None:
            factor.last_accepted_timestep = timestep
            proof_valid = True
            proof_type = "TOTP"
    else:
        try:
            recovery_digest = digest_recovery_code(recovery_code)
        except MfaSecurityError:
            recovery_digest = ""
        recovery = (
            db.query(MfaRecoveryCode)
            .filter(
                MfaRecoveryCode.user_id == user.id,
                MfaRecoveryCode.factor_id == factor.id,
                MfaRecoveryCode.code_hash == recovery_digest,
                MfaRecoveryCode.used_at.is_(None),
                MfaRecoveryCode.revoked_at.is_(None),
            )
            .with_for_update()
            .first()
        )
        if recovery is not None:
            recovery.used_at = instant
            proof_valid = True
            proof_type = "RECOVERY_CODE"

    if not proof_valid:
        exhausted = challenge.attempt_count >= MFA_CHALLENGE_MAX_ATTEMPTS
        if exhausted:
            challenge.invalidated_at = instant
        _deny(
            db,
            challenge=challenge,
            reason="proof_invalid_or_replayed",
            now=instant,
            clear_cookie=exhausted,
        )

    challenge.consumed_at = instant
    user.last_login = instant
    issued = issue_session(
        db,
        user,
        now=instant,
        assurance_level="MFA",
        mfa_verified_at=instant,
        mfa_proof_type=proof_type,
    )
    _event(
        db,
        user_id=user.id,
        challenge_id=challenge.id,
        outcome="SUCCESS",
        reason="verified",
        now=instant,
    )
    db.flush()
    return MfaLoginCompleted(issued_session=issued, user_id=user.id)
