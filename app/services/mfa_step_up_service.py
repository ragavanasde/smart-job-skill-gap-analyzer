"""R5.4c session-bound, TOTP-only step-up authentication."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
import hashlib
import hmac
import secrets

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.mfa_security import (
    MFA_CHALLENGE_LIFETIME_SECONDS,
    MFA_CHALLENGE_MAX_ATTEMPTS,
    verify_totp_and_get_timestep,
)
from app.core.security import decode_token, get_current_user, token_digest
from app.db.database import get_db
from app.models.identity import (
    AuthenticationSession,
    MfaAuthenticationChallenge,
    MfaFactor,
    SecurityEvent,
)
from app.models.user import Role, User
from app.services.authentication_session_service import (
    refresh_cookie_name,
    validate_csrf,
)
from app.services.mfa_enrollment_service import MfaOperationError, _decrypt_factor


STEP_UP_FRESHNESS = timedelta(minutes=10)
GENERIC_STEP_UP_FAILURE = "TOTP step-up authentication failed"
_STEP_UP_DIGEST_DOMAIN = b"sjsg.mfa-step-up-challenge|v=1\x00"


class MfaStepUpError(Exception):
    """Expected secret-safe step-up result with explicit transaction handling."""

    def __init__(
        self,
        status_code: int = status.HTTP_401_UNAUTHORIZED,
        detail: str = GENERIC_STEP_UP_FAILURE,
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
class StepUpChallengeIssued:
    raw_token: str = field(repr=False)
    expires_at: datetime


@dataclass(frozen=True)
class LockedAuthenticationContext:
    user: User
    session: AuthenticationSession
    factor: MfaFactor | None


def _utc(value: datetime | None) -> datetime:
    instant = value or datetime.now(UTC)
    if instant.tzinfo is None:
        raise ValueError("MFA timestamps must be timezone-aware")
    return instant.astimezone(UTC)


def _challenge_digest(raw_token: str) -> str:
    return hashlib.sha256(_STEP_UP_DIGEST_DOMAIN + raw_token.encode("utf-8")).hexdigest()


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
            event_type="mfa_step_up_challenge",
            outcome=outcome,
            target_type="mfa_authentication_challenge",
            target_identifier=(str(challenge_id) if challenge_id is not None else None),
            redacted_metadata={"reason": reason},
            created_at=now,
        )
    )


def find_step_up_challenge_identity(
    db: Session, raw_token: str
) -> tuple[int, int, str] | None:
    if not isinstance(raw_token, str) or not raw_token or len(raw_token) > 256:
        return None
    row = (
        db.query(
            MfaAuthenticationChallenge.id,
            MfaAuthenticationChallenge.user_id,
            MfaAuthenticationChallenge.authentication_session_id,
        )
        .filter(
            MfaAuthenticationChallenge.token_hash == _challenge_digest(raw_token),
            MfaAuthenticationChallenge.purpose == "STEP_UP",
        )
        .first()
    )
    if row is None or row.authentication_session_id is None:
        return None
    return int(row.id), int(row.user_id), str(row.authentication_session_id)


def _active_factor(db: Session, user_id: int) -> MfaFactor | None:
    return (
        db.query(MfaFactor)
        .filter(
            MfaFactor.user_id == user_id,
            MfaFactor.factor_type == "TOTP",
            MfaFactor.confirmed_at.is_not(None),
            MfaFactor.disabled_at.is_(None),
        )
        .order_by(MfaFactor.id)
        .with_for_update()
        .first()
    )


def _session_is_live(
    *,
    user: User,
    session: AuthenticationSession | None,
    payload: dict,
    now: datetime,
) -> bool:
    if session is None:
        return False
    expires_at = _utc(session.expires_at)
    return (
        user.is_active
        and session.user_id == user.id
        and int(payload["sub"]) == user.id
        and payload["sid"] == session.id
        and session.revoked_at is None
        and expires_at > now
        and session.security_version == user.security_version
        and payload["sv"] == user.security_version
    )


def _validate_browser_session_csrf(
    request: Request, session: AuthenticationSession
) -> None:
    raw_refresh = request.cookies.get(refresh_cookie_name(), "")
    if not raw_refresh:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "CSRF validation failed")
    digest = token_digest(raw_refresh)
    if not hmac.compare_digest(session.refresh_token_hash, digest):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "CSRF validation failed")
    validate_csrf(request, session.id)


def lock_authentication_context(
    db: Session,
    request: Request,
    *,
    expected_user_id: int,
    now: datetime | None = None,
    related_user_ids: tuple[int, ...] = (),
    require_browser_csrf: bool = False,
    lock_factor: bool = True,
) -> LockedAuthenticationContext:
    """Lock all affected users in ID order, then the actor session and factor."""
    instant = _utc(now)
    scheme, separator, raw_access = request.headers.get("authorization", "").partition(" ")
    if not separator or scheme.casefold() != "bearer" or not raw_access:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Authentication required")
    payload = decode_token(raw_access, "access")
    if int(payload["sub"]) != expected_user_id:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account is unavailable")

    user_ids = sorted({expected_user_id, *related_user_ids})
    locked_users = {
        user.id: user
        for user in (
            db.query(User)
            .filter(User.id.in_(user_ids))
            .order_by(User.id)
            .populate_existing()
            .with_for_update()
            .all()
        )
    }
    user = locked_users.get(expected_user_id)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account is unavailable")
    session = (
        db.query(AuthenticationSession)
        .filter(AuthenticationSession.id == payload["sid"])
        .populate_existing()
        .with_for_update()
        .first()
    )
    if not _session_is_live(user=user, session=session, payload=payload, now=instant):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account is unavailable")
    assert session is not None
    if require_browser_csrf:
        _validate_browser_session_csrf(request, session)
    factor = _active_factor(db, user.id) if lock_factor else None
    return LockedAuthenticationContext(user=user, session=session, factor=factor)


def _has_recent_totp(context: LockedAuthenticationContext, now: datetime) -> bool:
    verified_at = context.session.mfa_verified_at
    if verified_at is None:
        return False
    verified = _utc(verified_at)
    age = now - verified
    return (
        context.factor is not None
        and context.session.assurance_level == "MFA"
        and context.session.mfa_proof_type == "TOTP"
        and timedelta(0) <= age <= STEP_UP_FRESHNESS
    )


def require_recent_totp_context(
    db: Session,
    request: Request,
    *,
    expected_user_id: int,
    now: datetime | None = None,
    related_user_ids: tuple[int, ...] = (),
    require_browser_csrf: bool = True,
) -> LockedAuthenticationContext:
    instant = _utc(now)
    context = lock_authentication_context(
        db,
        request,
        expected_user_id=expected_user_id,
        now=instant,
        related_user_ids=related_user_ids,
        require_browser_csrf=require_browser_csrf,
    )
    if not _has_recent_totp(context, instant):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Recent TOTP authentication is required",
        )
    return context


def require_recent_totp_step_up(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> User:
    if not settings.MFA_AUTHENTICATION_ENABLED:
        return current_user
    return require_recent_totp_context(
        db, request, expected_user_id=current_user.id
    ).user


def require_recent_totp_admin(
    user: User = Depends(require_recent_totp_step_up),
) -> User:
    if user.role != Role.ADMIN:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions")
    return user


def require_recent_totp_admin_target(
    user_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> User:
    if not settings.MFA_AUTHENTICATION_ENABLED:
        if current_user.role != Role.ADMIN:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN, "Insufficient permissions"
            )
        return current_user
    context = require_recent_totp_context(
        db,
        request,
        expected_user_id=current_user.id,
        related_user_ids=(user_id,),
    )
    # Recheck platform authority from the row refreshed under lock. The
    # dependency's earlier get_current_user() result can become stale while a
    # concurrent role transition is waiting for this transaction.
    if context.user.role != Role.ADMIN:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions")
    return context.user


def require_totp_for_factor_change(
    db: Session,
    request: Request,
    *,
    user_id: int,
    now: datetime | None = None,
) -> LockedAuthenticationContext:
    """Preserve initial enrollment while requiring step-up for existing factors."""
    instant = _utc(now)
    context = lock_authentication_context(
        db,
        request,
        expected_user_id=user_id,
        now=instant,
    )
    if context.factor is None:
        return context
    _validate_browser_session_csrf(request, context.session)
    if not _has_recent_totp(context, instant):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Recent TOTP authentication is required",
        )
    return context


def begin_step_up_challenge(
    db: Session,
    request: Request,
    *,
    user_id: int,
    now: datetime | None = None,
) -> StepUpChallengeIssued:
    instant = _utc(now)
    if not settings.MFA_AUTHENTICATION_ENABLED:
        raise MfaStepUpError(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "MFA step-up is not enabled",
            commit=False,
        )
    context = lock_authentication_context(
        db,
        request,
        expected_user_id=user_id,
        now=instant,
        require_browser_csrf=True,
        lock_factor=False,
    )
    predecessors = (
        db.query(MfaAuthenticationChallenge)
        .filter(
            MfaAuthenticationChallenge.user_id == user_id,
            MfaAuthenticationChallenge.authentication_session_id == context.session.id,
            MfaAuthenticationChallenge.purpose == "STEP_UP",
            MfaAuthenticationChallenge.consumed_at.is_(None),
            MfaAuthenticationChallenge.invalidated_at.is_(None),
        )
        .order_by(MfaAuthenticationChallenge.id)
        .with_for_update()
        .all()
    )
    for predecessor in predecessors:
        predecessor.invalidated_at = max(instant, _utc(predecessor.created_at))
    factor = _active_factor(db, user_id)
    if factor is None:
        _event(
            db,
            user_id=user_id,
            challenge_id=None,
            outcome="DENIED",
            reason="active_factor_missing",
            now=instant,
        )
        raise MfaStepUpError(status.HTTP_403_FORBIDDEN)

    raw_token = secrets.token_urlsafe(32)
    challenge = MfaAuthenticationChallenge(
        user_id=user_id,
        factor_id=factor.id,
        authentication_session_id=context.session.id,
        purpose="STEP_UP",
        token_hash=_challenge_digest(raw_token),
        attempt_count=0,
        security_version=context.user.security_version,
        expires_at=instant + timedelta(seconds=MFA_CHALLENGE_LIFETIME_SECONDS),
        created_at=instant,
    )
    db.add(challenge)
    db.flush()
    _event(
        db,
        user_id=user_id,
        challenge_id=challenge.id,
        outcome="SUCCESS",
        reason="issued",
        now=instant,
    )
    return StepUpChallengeIssued(raw_token=raw_token, expires_at=challenge.expires_at)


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
    raise MfaStepUpError(clear_cookie=clear_cookie)


def verify_step_up_challenge(
    db: Session,
    request: Request,
    *,
    user_id: int,
    raw_token: str,
    totp_code: str,
    now: datetime | None = None,
) -> None:
    """Consume a TOTP proof and refresh only the bound live session atomically."""
    instant = _utc(now)
    if not settings.MFA_AUTHENTICATION_ENABLED:
        raise MfaStepUpError(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "MFA step-up is not enabled",
            commit=False,
        )
    identity = find_step_up_challenge_identity(db, raw_token)
    if identity is None:
        raise MfaStepUpError(commit=False, clear_cookie=True)
    challenge_id, challenge_user_id, challenge_session_id = identity
    if challenge_user_id != user_id:
        raise MfaStepUpError(commit=False, clear_cookie=True)

    context = lock_authentication_context(
        db,
        request,
        expected_user_id=user_id,
        now=instant,
        lock_factor=False,
    )
    challenge = (
        db.query(MfaAuthenticationChallenge)
        .filter(MfaAuthenticationChallenge.id == challenge_id)
        .with_for_update()
        .first()
    )
    if challenge is None:
        raise MfaStepUpError(commit=False, clear_cookie=True)
    if (
        challenge.purpose != "STEP_UP"
        or challenge.user_id != context.user.id
        or challenge.authentication_session_id != context.session.id
        or challenge.authentication_session_id != challenge_session_id
        or challenge.security_version != context.user.security_version
        or challenge.consumed_at is not None
        or challenge.invalidated_at is not None
    ):
        if challenge.consumed_at is None and challenge.invalidated_at is None:
            challenge.invalidated_at = max(instant, _utc(challenge.created_at))
        _deny(
            db,
            challenge=challenge,
            reason="challenge_unavailable",
            now=instant,
            clear_cookie=True,
        )
    if _utc(challenge.expires_at) <= instant:
        challenge.invalidated_at = max(instant, _utc(challenge.created_at))
        _deny(
            db,
            challenge=challenge,
            reason="challenge_expired",
            now=instant,
            clear_cookie=True,
        )
    if challenge.attempt_count >= MFA_CHALLENGE_MAX_ATTEMPTS:
        challenge.invalidated_at = max(instant, _utc(challenge.created_at))
        _deny(
            db,
            challenge=challenge,
            reason="challenge_attempts_exhausted",
            now=instant,
            clear_cookie=True,
        )
    factor = _active_factor(db, user_id)
    if (
        factor is None
        or factor.id != challenge.factor_id
        or factor.protected_secret is None
        or factor.secret_key_version is None
    ):
        challenge.invalidated_at = max(instant, _utc(challenge.created_at))
        _deny(
            db,
            challenge=challenge,
            reason="factor_unavailable",
            now=instant,
            clear_cookie=True,
        )

    challenge.attempt_count += 1
    try:
        secret = _decrypt_factor(
            db,
            factor=factor,
            event_type="mfa_step_up_challenge",
            now=instant,
        )
    except MfaOperationError as error:
        raise MfaStepUpError(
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
    if timestep is None:
        exhausted = challenge.attempt_count >= MFA_CHALLENGE_MAX_ATTEMPTS
        if exhausted:
            challenge.invalidated_at = max(instant, _utc(challenge.created_at))
        _deny(
            db,
            challenge=challenge,
            reason="proof_invalid_or_replayed",
            now=instant,
            clear_cookie=exhausted,
        )

    factor.last_accepted_timestep = timestep
    challenge.consumed_at = instant
    context.session.assurance_level = "MFA"
    context.session.mfa_verified_at = instant
    context.session.mfa_proof_type = "TOTP"
    _event(
        db,
        user_id=user_id,
        challenge_id=challenge.id,
        outcome="SUCCESS",
        reason="verified",
        now=instant,
    )
    db.flush()
