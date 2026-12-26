"""R5.4d owner-only lost-factor recovery and restricted TOTP re-enrollment."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
import hashlib
import hmac
import secrets

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.mfa_security import (
    MFA_CHALLENGE_LIFETIME_SECONDS,
    MFA_CHALLENGE_MAX_ATTEMPTS,
    MFA_ENROLLMENT_LIFETIME_SECONDS,
    MfaSecretContext,
    MfaSecurityError,
    build_totp_enrollment_material,
    digest_recovery_code,
    generate_totp_secret,
    verify_totp_and_get_timestep,
)
from app.core.security import verify_password
from app.models.identity import (
    MfaAuthenticationChallenge,
    MfaFactor,
    MfaRecoveryCode,
    SecurityEvent,
)
from app.models.user import User
from app.services.authentication_session_service import revoke_all_user_sessions
from app.services.mfa_enrollment_service import (
    MfaOperationError,
    _cipher,
    _decrypt_factor,
    _store_recovery_codes,
    require_mfa_enrollment,
)


GENERIC_MFA_RECOVERY_FAILURE = "MFA recovery failed"
_RECOVERY_CHALLENGE_DOMAIN = b"sjsg.mfa-lost-factor-recovery|v=1\x00"


class MfaLostFactorRecoveryError(Exception):
    """Secret-safe expected result whose durable mutations may need committing."""

    def __init__(
        self,
        status_code: int = 401,
        *,
        commit: bool = True,
        clear_cookie: bool = False,
        detail: str = GENERIC_MFA_RECOVERY_FAILURE,
    ) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.commit = commit
        self.clear_cookie = clear_cookie


@dataclass(frozen=True)
class LostFactorRecoveryIssued:
    expires_at: datetime
    secret: str = field(repr=False)
    provisioning_uri: str = field(repr=False)
    raw_token: str = field(repr=False)


@dataclass(frozen=True)
class LostFactorRecoveryCompleted:
    recovery_codes: tuple[str, ...] = field(repr=False)
    sessions_revoked: int


def _current_time() -> datetime:
    return datetime.now(UTC)


def _utc(value: datetime | None) -> datetime:
    instant = value if value is not None else _current_time()
    if instant.tzinfo is None:
        raise ValueError("MFA recovery timestamps must be timezone-aware")
    return instant.astimezone(UTC)


def _challenge_digest(raw_token: str) -> str:
    return hashlib.sha256(
        _RECOVERY_CHALLENGE_DOMAIN + raw_token.encode("utf-8")
    ).hexdigest()


def _event(
    db: Session,
    *,
    user_id: int,
    outcome: str,
    reason: str,
    now: datetime,
    challenge_id: int | None = None,
    metadata: dict[str, object] | None = None,
) -> None:
    redacted = {"reason": reason}
    if metadata:
        redacted.update(metadata)
    db.add(
        SecurityEvent(
            user_id=user_id,
            actor_user_id=user_id,
            event_type="mfa_lost_factor_recovery",
            outcome=outcome,
            target_type="mfa_authentication_challenge",
            target_identifier=(str(challenge_id) if challenge_id is not None else None),
            redacted_metadata=redacted,
            created_at=now,
        )
    )


def _deny(
    db: Session,
    *,
    user_id: int,
    reason: str,
    now: datetime,
    challenge_id: int | None = None,
    clear_cookie: bool = False,
) -> None:
    _event(
        db,
        user_id=user_id,
        outcome="DENIED",
        reason=reason,
        now=now,
        challenge_id=challenge_id,
    )
    raise MfaLostFactorRecoveryError(clear_cookie=clear_cookie)


def _reject_clock_regression(
    db: Session,
    *,
    user_id: int,
    now: datetime,
    timestamps: tuple[datetime | None, ...],
    challenge_id: int | None = None,
) -> None:
    """Fail closed before a backward clock can violate lifecycle constraints."""
    if not any(value is not None and _utc(value) > now for value in timestamps):
        return
    _event(
        db,
        user_id=user_id,
        outcome="DENIED",
        reason="clock_regression_detected",
        now=now,
        challenge_id=challenge_id,
    )
    raise MfaLostFactorRecoveryError(
        503,
        detail="MFA recovery is unavailable",
    )


def _locked_challenges(db: Session, user_id: int) -> list[MfaAuthenticationChallenge]:
    return list(
        db.query(MfaAuthenticationChallenge)
        .filter(MfaAuthenticationChallenge.user_id == user_id)
        .order_by(MfaAuthenticationChallenge.id)
        .with_for_update()
        .all()
    )


def _locked_factors(db: Session, user_id: int) -> list[MfaFactor]:
    return list(
        db.query(MfaFactor)
        .filter(MfaFactor.user_id == user_id)
        .order_by(MfaFactor.id)
        .with_for_update()
        .all()
    )


def _locked_recovery_codes(db: Session, user_id: int) -> list[MfaRecoveryCode]:
    return list(
        db.query(MfaRecoveryCode)
        .filter(MfaRecoveryCode.user_id == user_id)
        .order_by(MfaRecoveryCode.id)
        .with_for_update()
        .all()
    )


def find_recovery_challenge_identity(
    db: Session, raw_token: str
) -> tuple[int, int] | None:
    if not raw_token or len(raw_token) > 256:
        return None
    row = (
        db.query(MfaAuthenticationChallenge.id, MfaAuthenticationChallenge.user_id)
        .filter(
            MfaAuthenticationChallenge.token_hash == _challenge_digest(raw_token),
            MfaAuthenticationChallenge.purpose == "RECOVERY",
        )
        .first()
    )
    return (int(row.id), int(row.user_id)) if row is not None else None


def begin_lost_factor_recovery(
    db: Session,
    *,
    email: str,
    password: str,
    recovery_code: str,
    now: datetime | None = None,
) -> LostFactorRecoveryIssued:
    """Atomically replace an active factor with one restricted pending successor."""
    instant = _utc(now)
    try:
        cipher = _cipher()
    except MfaOperationError as error:
        raise MfaLostFactorRecoveryError(
            503, commit=False, detail="MFA recovery is unavailable"
        ) from error

    identity = db.query(User.id).filter(User.email == email).first()
    if identity is None:
        raise MfaLostFactorRecoveryError(commit=False)
    user = (
        db.query(User)
        .filter(User.id == int(identity.id))
        .populate_existing()
        .with_for_update()
        .first()
    )
    if (
        user is None
        or not user.is_active
        or user.email != email
        or not verify_password(password, user.password_hash)
    ):
        if user is None:
            raise MfaLostFactorRecoveryError(commit=False)
        _deny(db, user_id=user.id, reason="owner_password_invalid", now=instant)

    challenges = _locked_challenges(db, user.id)
    factors = _locked_factors(db, user.id)
    codes = _locked_recovery_codes(db, user.id)
    active = next(
        (
            factor
            for factor in factors
            if factor.confirmed_at is not None and factor.disabled_at is None
        ),
        None,
    )
    if active is None:
        _deny(db, user_id=user.id, reason="active_factor_missing", now=instant)

    mutable_codes = tuple(
        code
        for code in codes
        if code.factor_id == active.id
        and code.used_at is None
        and code.revoked_at is None
    )
    mutable_challenges = tuple(
        challenge
        for challenge in challenges
        if challenge.consumed_at is None and challenge.invalidated_at is None
    )
    _reject_clock_regression(
        db,
        user_id=user.id,
        now=instant,
        timestamps=(
            active.created_at,
            active.confirmed_at,
            *(code.created_at for code in mutable_codes),
            *(challenge.created_at for challenge in mutable_challenges),
        ),
    )

    try:
        supplied_digest = digest_recovery_code(recovery_code)
    except MfaSecurityError:
        supplied_digest = ""
    selected = next(
        (
            code
            for code in codes
            if code.factor_id == active.id
            and code.used_at is None
            and code.revoked_at is None
            and hmac.compare_digest(code.code_hash, supplied_digest)
        ),
        None,
    )
    if selected is None:
        _deny(
            db,
            user_id=user.id,
            reason="recovery_code_invalid_or_unusable",
            now=instant,
        )

    factor_id = int(
        db.execute(
            text("SELECT nextval(pg_get_serial_sequence('mfa_factors', 'id'))")
        ).scalar_one()
    )
    secret = generate_totp_secret()
    protected = cipher.encrypt(
        context=MfaSecretContext(account_id=user.id, factor_id=factor_id),
        secret=secret,
    )
    expires_at = instant + timedelta(seconds=MFA_ENROLLMENT_LIFETIME_SECONDS)
    successor = MfaFactor(
        id=factor_id,
        user_id=user.id,
        factor_type="TOTP",
        protected_secret=protected.envelope,
        secret_key_version=protected.key_version,
        display_label="Authenticator app",
        enrollment_expires_at=expires_at,
        created_at=instant,
    )

    for challenge in challenges:
        if challenge.consumed_at is None and challenge.invalidated_at is None:
            challenge.invalidated_at = max(instant, _utc(challenge.created_at))
    for pending in factors:
        if pending.confirmed_at is None:
            db.delete(pending)
    selected.used_at = instant
    revoked_codes = 0
    for code in codes:
        if code.id != selected.id and code.used_at is None and code.revoked_at is None:
            code.revoked_at = instant
            revoked_codes += 1
    active.protected_secret = None
    active.secret_key_version = None
    active.disabled_at = instant
    sessions_revoked = revoke_all_user_sessions(db, user, now=instant)
    db.add(successor)
    db.flush()

    raw_token = secrets.token_urlsafe(32)
    challenge = MfaAuthenticationChallenge(
        user_id=user.id,
        factor_id=successor.id,
        recovery_code_id=selected.id,
        purpose="RECOVERY",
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
        outcome="SUCCESS",
        reason="restricted_reenrollment_issued",
        now=instant,
        challenge_id=challenge.id,
        metadata={
            "recovery_codes_revoked": revoked_codes,
            "sessions_revoked": sessions_revoked,
        },
    )
    db.flush()
    material = build_totp_enrollment_material(secret=secret, account_name=user.email)
    return LostFactorRecoveryIssued(
        expires_at=challenge.expires_at,
        secret=material.secret,
        provisioning_uri=material.provisioning_uri,
        raw_token=raw_token,
    )


def confirm_lost_factor_recovery(
    db: Session,
    *,
    raw_token: str,
    totp_code: str,
    now: datetime | None = None,
) -> LostFactorRecoveryCompleted:
    """Confirm only the challenge-bound successor; deliberately create no session."""
    instant = _utc(now)
    try:
        require_mfa_enrollment()
    except MfaOperationError as error:
        raise MfaLostFactorRecoveryError(
            503,
            commit=False,
            clear_cookie=True,
            detail="MFA recovery is unavailable",
        ) from error
    identity = find_recovery_challenge_identity(db, raw_token)
    if identity is None:
        raise MfaLostFactorRecoveryError(commit=False, clear_cookie=True)
    challenge_id, user_id = identity
    user = (
        db.query(User)
        .filter(User.id == user_id)
        .populate_existing()
        .with_for_update()
        .first()
    )
    if user is None:
        raise MfaLostFactorRecoveryError(commit=False, clear_cookie=True)
    challenges = _locked_challenges(db, user.id)
    challenge = next((row for row in challenges if row.id == challenge_id), None)
    if challenge is None:
        raise MfaLostFactorRecoveryError(commit=False, clear_cookie=True)

    _reject_clock_regression(
        db,
        user_id=user.id,
        now=instant,
        timestamps=(challenge.created_at,),
        challenge_id=challenge.id,
    )

    if (
        not user.is_active
        or challenge.purpose != "RECOVERY"
        or challenge.security_version != user.security_version
        or challenge.consumed_at is not None
        or challenge.invalidated_at is not None
    ):
        if challenge.consumed_at is None and challenge.invalidated_at is None:
            challenge.invalidated_at = max(instant, _utc(challenge.created_at))
        _deny(
            db,
            user_id=user.id,
            reason="restricted_challenge_unavailable",
            now=instant,
            challenge_id=challenge.id,
            clear_cookie=True,
        )
    if _utc(challenge.expires_at) <= instant:
        challenge.invalidated_at = max(instant, _utc(challenge.created_at))
        _deny(
            db,
            user_id=user.id,
            reason="restricted_challenge_expired",
            now=instant,
            challenge_id=challenge.id,
            clear_cookie=True,
        )
    if challenge.attempt_count >= MFA_CHALLENGE_MAX_ATTEMPTS:
        challenge.invalidated_at = max(instant, _utc(challenge.created_at))
        _deny(
            db,
            user_id=user.id,
            reason="restricted_challenge_attempts_exhausted",
            now=instant,
            challenge_id=challenge.id,
            clear_cookie=True,
        )

    factors = _locked_factors(db, user.id)
    codes = _locked_recovery_codes(db, user.id)
    factor = next((row for row in factors if row.id == challenge.factor_id), None)
    recovery = next(
        (row for row in codes if row.id == challenge.recovery_code_id), None
    )
    replaced = next(
        (row for row in factors if recovery is not None and row.id == recovery.factor_id),
        None,
    )
    _reject_clock_regression(
        db,
        user_id=user.id,
        now=instant,
        timestamps=(
            factor.created_at if factor is not None else None,
            recovery.created_at if recovery is not None else None,
            recovery.used_at if recovery is not None else None,
            replaced.created_at if replaced is not None else None,
            replaced.confirmed_at if replaced is not None else None,
            replaced.disabled_at if replaced is not None else None,
            *(
                row.created_at
                for row in challenges
                if row.consumed_at is None and row.invalidated_at is None
            ),
        ),
        challenge_id=challenge.id,
    )
    if (
        factor is None
        or factor.confirmed_at is not None
        or factor.disabled_at is not None
        or factor.enrollment_expires_at is None
        or _utc(factor.enrollment_expires_at) <= instant
        or factor.protected_secret is None
        or factor.secret_key_version is None
        or recovery is None
        or recovery.user_id != user.id
        or recovery.used_at is None
        or recovery.revoked_at is not None
        or replaced is None
        or replaced.confirmed_at is None
        or replaced.disabled_at is None
        or replaced.protected_secret is not None
        or replaced.secret_key_version is not None
    ):
        challenge.invalidated_at = max(instant, _utc(challenge.created_at))
        _deny(
            db,
            user_id=user.id,
            reason="restricted_reenrollment_state_invalid",
            now=instant,
            challenge_id=challenge.id,
            clear_cookie=True,
        )

    challenge.attempt_count += 1
    try:
        secret = _decrypt_factor(
            db,
            factor=factor,
            event_type="mfa_lost_factor_recovery",
            now=instant,
        )
    except MfaOperationError as error:
        raise MfaLostFactorRecoveryError(
            503,
            commit=error.commit,
            clear_cookie=True,
            detail="MFA recovery is unavailable",
        ) from error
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
            user_id=user.id,
            reason="successor_totp_invalid_or_replayed",
            now=instant,
            challenge_id=challenge.id,
            clear_cookie=exhausted,
        )

    factor.confirmed_at = instant
    factor.enrollment_expires_at = None
    factor.last_accepted_timestep = timestep
    recovery_codes = _store_recovery_codes(
        db, user_id=user.id, factor_id=factor.id, now=instant
    )
    challenge.consumed_at = instant
    for other in challenges:
        if (
            other.id != challenge.id
            and other.consumed_at is None
            and other.invalidated_at is None
        ):
            other.invalidated_at = max(instant, _utc(other.created_at))
    sessions_revoked = revoke_all_user_sessions(db, user, now=instant)
    _event(
        db,
        user_id=user.id,
        outcome="SUCCESS",
        reason="successor_totp_confirmed_fresh_authentication_required",
        now=instant,
        challenge_id=challenge.id,
        metadata={"sessions_revoked": sessions_revoked},
    )
    db.flush()
    return LostFactorRecoveryCompleted(
        recovery_codes=recovery_codes,
        sessions_revoked=sessions_revoked,
    )
