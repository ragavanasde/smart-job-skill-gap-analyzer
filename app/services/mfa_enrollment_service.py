"""R5.2 TOTP enrollment and recovery-code lifecycle transactions."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.mfa_security import (
    MFA_ENROLLMENT_LIFETIME_SECONDS,
    MfaKeyring,
    MfaSecretCipher,
    MfaSecretContext,
    MfaSecurityError,
    build_totp_enrollment_material,
    digest_recovery_code,
    generate_recovery_codes,
    generate_totp_secret,
    verify_totp_and_get_timestep,
)
from app.core.security import verify_password
from app.models.identity import MfaFactor, MfaRecoveryCode, SecurityEvent
from app.models.user import Role, User
from app.services.authentication_session_service import revoke_all_user_sessions


GENERIC_MFA_PROOF_FAILURE = "MFA authentication proof is invalid"


class MfaOperationError(Exception):
    """Expected, secret-safe result whose audit mutation may need committing."""

    def __init__(self, status_code: int, detail: str, *, commit: bool = True) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.commit = commit


@dataclass(frozen=True)
class PendingEnrollment:
    factor_id: int
    expires_at: datetime
    secret: str = field(repr=False)
    provisioning_uri: str = field(repr=False)


@dataclass(frozen=True)
class RecoveryCodesIssued:
    codes: tuple[str, ...] = field(repr=False)
    sessions_revoked: int


def _utc(value: datetime | None) -> datetime:
    instant = value or datetime.now(UTC)
    if instant.tzinfo is None:
        raise ValueError("MFA timestamps must be timezone-aware")
    return instant.astimezone(UTC)


def require_mfa_enrollment() -> None:
    if not settings.MFA_AUTHENTICATION_ENABLED:
        raise MfaOperationError(503, "MFA enrollment is not enabled", commit=False)


def _cipher() -> MfaSecretCipher:
    require_mfa_enrollment()
    try:
        revoked = settings.MFA_TOTP_REVOKED_KEY_VERSIONS.strip()
        keyring = MfaKeyring.from_serialized(
            active_version=settings.MFA_TOTP_ACTIVE_KEY_VERSION.strip(),
            serialized_keys=settings.MFA_TOTP_KEYS.get_secret_value(),
            revoked_versions=(
                frozenset(int(item.strip()) for item in revoked.split(","))
                if revoked
                else frozenset()
            ),
        )
        return MfaSecretCipher(keyring)
    except (TypeError, ValueError):
        raise MfaOperationError(
            503, "MFA enrollment is unavailable", commit=False
        ) from None


def _event(
    db: Session,
    *,
    user_id: int,
    event_type: str,
    outcome: str,
    now: datetime,
    factor_id: int | None = None,
    metadata: dict[str, object] | None = None,
) -> None:
    db.add(
        SecurityEvent(
            user_id=user_id,
            actor_user_id=user_id,
            event_type=event_type,
            outcome=outcome,
            target_type="mfa_factor",
            target_identifier=str(factor_id) if factor_id is not None else None,
            redacted_metadata=metadata or {},
            created_at=now,
        )
    )


def _deny(
    db: Session,
    *,
    user_id: int,
    event_type: str,
    reason: str,
    now: datetime,
    status_code: int = 401,
    detail: str = GENERIC_MFA_PROOF_FAILURE,
    factor_id: int | None = None,
) -> None:
    _event(
        db,
        user_id=user_id,
        event_type=event_type,
        outcome="DENIED",
        now=now,
        factor_id=factor_id,
        metadata={"reason": reason},
    )
    raise MfaOperationError(status_code, detail)


def _locked_user(db: Session, user_id: int) -> User:
    user = db.query(User).filter(User.id == user_id).with_for_update().first()
    if user is None or not user.is_active:
        raise MfaOperationError(401, "Account is unavailable", commit=False)
    return user


def _active_factor(db: Session, user_id: int) -> MfaFactor | None:
    return (
        db.query(MfaFactor)
        .filter(
            MfaFactor.user_id == user_id,
            MfaFactor.confirmed_at.is_not(None),
            MfaFactor.disabled_at.is_(None),
        )
        .with_for_update()
        .first()
    )


def _pending_factors(db: Session, user_id: int) -> list[MfaFactor]:
    return list(
        db.query(MfaFactor)
        .filter(
            MfaFactor.user_id == user_id,
            MfaFactor.confirmed_at.is_(None),
            MfaFactor.disabled_at.is_(None),
        )
        .order_by(MfaFactor.created_at.desc(), MfaFactor.id.desc())
        .with_for_update()
        .all()
    )


def _decrypt_factor(
    db: Session, *, factor: MfaFactor, event_type: str, now: datetime
) -> str:
    if factor.protected_secret is None or factor.secret_key_version is None:
        _event(
            db,
            user_id=factor.user_id,
            event_type=event_type,
            outcome="FAILURE",
            now=now,
            factor_id=factor.id,
            metadata={"reason": "protected_secret_unavailable"},
        )
        raise MfaOperationError(503, "MFA enrollment is unavailable")
    try:
        return _cipher().decrypt(
            context=MfaSecretContext(
                account_id=factor.user_id,
                factor_id=factor.id,
            ),
            envelope=factor.protected_secret,
            secret_key_version=factor.secret_key_version,
        ).secret
    except MfaSecurityError:
        _event(
            db,
            user_id=factor.user_id,
            event_type=event_type,
            outcome="FAILURE",
            now=now,
            factor_id=factor.id,
            metadata={"reason": "protected_secret_invalid"},
        )
        raise MfaOperationError(503, "MFA enrollment is unavailable") from None


def _verify_password_or_deny(
    db: Session,
    *,
    user: User,
    password: str,
    event_type: str,
    now: datetime,
) -> None:
    if not verify_password(password, user.password_hash):
        _deny(
            db,
            user_id=user.id,
            event_type=event_type,
            reason="password_proof_invalid",
            now=now,
        )


def _verify_existing_factor_proof(
    db: Session,
    *,
    user: User,
    factor: MfaFactor,
    totp_code: str | None,
    recovery_code: str | None,
    event_type: str,
    now: datetime,
) -> None:
    if (totp_code is None) == (recovery_code is None):
        _deny(
            db,
            user_id=user.id,
            event_type=event_type,
            reason="factor_proof_missing",
            now=now,
            factor_id=factor.id,
        )
    if totp_code is not None:
        timestep = verify_totp_and_get_timestep(
            secret=_decrypt_factor(
                db, factor=factor, event_type=event_type, now=now
            ),
            code=totp_code,
            at_time=now,
            last_accepted_timestep=factor.last_accepted_timestep,
        )
        if timestep is None:
            _deny(
                db,
                user_id=user.id,
                event_type=event_type,
                reason="totp_invalid_or_replayed",
                now=now,
                factor_id=factor.id,
            )
        factor.last_accepted_timestep = timestep
        return

    try:
        digest = digest_recovery_code(recovery_code)
    except MfaSecurityError:
        digest = ""
    row = (
        db.query(MfaRecoveryCode)
        .filter(
            MfaRecoveryCode.user_id == user.id,
            MfaRecoveryCode.factor_id == factor.id,
            MfaRecoveryCode.code_hash == digest,
            MfaRecoveryCode.used_at.is_(None),
            MfaRecoveryCode.revoked_at.is_(None),
        )
        .with_for_update()
        .first()
    )
    if row is None:
        _deny(
            db,
            user_id=user.id,
            event_type=event_type,
            reason="recovery_code_invalid_or_used",
            now=now,
            factor_id=factor.id,
        )
    row.used_at = now


def _store_recovery_codes(
    db: Session, *, user_id: int, factor_id: int, now: datetime
) -> tuple[str, ...]:
    batch = generate_recovery_codes()
    digests = [digest_recovery_code(code) for code in batch.codes]
    if len(digests) != len(set(digests)):
        raise MfaOperationError(503, "MFA recovery codes are unavailable", commit=False)
    for digest in digests:
        db.add(
            MfaRecoveryCode(
                user_id=user_id,
                factor_id=factor_id,
                code_hash=digest,
                created_at=now,
            )
        )
    return batch.codes


def start_totp_enrollment(
    db: Session,
    *,
    user_id: int,
    password: str,
    totp_code: str | None = None,
    recovery_code: str | None = None,
    now: datetime | None = None,
) -> PendingEnrollment:
    instant = _utc(now)
    cipher = _cipher()
    user = _locked_user(db, user_id)
    if user.role == Role.ADMIN and _active_factor(db, user.id) is None:
        _deny(
            db,
            user_id=user.id,
            event_type="mfa_enrollment_started",
            reason="privileged_bootstrap_not_available",
            now=instant,
            status_code=403,
            detail="Privileged MFA bootstrap is not available",
        )
    _verify_password_or_deny(
        db,
        user=user,
        password=password,
        event_type="mfa_enrollment_started",
        now=instant,
    )
    active = _active_factor(db, user.id)
    if active is not None:
        _verify_existing_factor_proof(
            db,
            user=user,
            factor=active,
            totp_code=totp_code,
            recovery_code=recovery_code,
            event_type="mfa_replacement_started",
            now=instant,
        )
    elif totp_code is not None or recovery_code is not None:
        _deny(
            db,
            user_id=user.id,
            event_type="mfa_enrollment_started",
            reason="unexpected_factor_proof",
            now=instant,
        )

    for pending in _pending_factors(db, user.id):
        db.delete(pending)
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
    factor = MfaFactor(
        id=factor_id,
        user_id=user.id,
        factor_type="TOTP",
        protected_secret=protected.envelope,
        secret_key_version=protected.key_version,
        display_label="Authenticator app",
        enrollment_expires_at=expires_at,
        created_at=instant,
    )
    db.add(factor)
    _event(
        db,
        user_id=user.id,
        event_type="mfa_replacement_started" if active is not None else "mfa_enrollment_started",
        outcome="SUCCESS",
        now=instant,
        factor_id=factor_id,
        metadata={"replacement": active is not None},
    )
    db.flush()
    material = build_totp_enrollment_material(
        secret=secret,
        account_name=user.email,
    )
    return PendingEnrollment(
        factor_id=factor_id,
        expires_at=expires_at,
        secret=material.secret,
        provisioning_uri=material.provisioning_uri,
    )


def confirm_totp_enrollment(
    db: Session,
    *,
    user_id: int,
    code: str,
    now: datetime | None = None,
) -> RecoveryCodesIssued:
    instant = _utc(now)
    user = _locked_user(db, user_id)
    pending_rows = _pending_factors(db, user.id)
    if not pending_rows:
        _deny(
            db,
            user_id=user.id,
            event_type="mfa_enrollment_confirmed",
            reason="pending_factor_missing",
            now=instant,
            status_code=409,
            detail="MFA enrollment is not pending",
        )
    pending = pending_rows[0]
    for stale in pending_rows[1:]:
        db.delete(stale)
    if pending.enrollment_expires_at is None or _utc(pending.enrollment_expires_at) <= instant:
        factor_id = pending.id
        db.delete(pending)
        _deny(
            db,
            user_id=user.id,
            event_type="mfa_enrollment_confirmed",
            reason="pending_factor_expired",
            now=instant,
            status_code=410,
            detail="MFA enrollment has expired",
            factor_id=factor_id,
        )
    timestep = verify_totp_and_get_timestep(
        secret=_decrypt_factor(
            db,
            factor=pending,
            event_type="mfa_enrollment_confirmed",
            now=instant,
        ),
        code=code,
        at_time=instant,
    )
    if timestep is None:
        _deny(
            db,
            user_id=user.id,
            event_type="mfa_enrollment_confirmed",
            reason="totp_invalid_or_replayed",
            now=instant,
            factor_id=pending.id,
        )

    active = _active_factor(db, user.id)
    if active is not None:
        db.query(MfaRecoveryCode).filter(
            MfaRecoveryCode.user_id == user.id,
            MfaRecoveryCode.factor_id == active.id,
        ).delete(synchronize_session=False)
        active.protected_secret = None
        active.secret_key_version = None
        active.disabled_at = instant
        # Make partial-unique-index ordering explicit before activating the
        # successor factor. This is safe inside the same transaction and
        # removes dependence on ORM update ordering.
        db.flush()
    pending.confirmed_at = instant
    pending.enrollment_expires_at = None
    pending.last_accepted_timestep = timestep
    codes = _store_recovery_codes(
        db, user_id=user.id, factor_id=pending.id, now=instant
    )
    revoked = revoke_all_user_sessions(db, user, now=instant)
    _event(
        db,
        user_id=user.id,
        event_type="mfa_replacement_confirmed" if active is not None else "mfa_enrollment_confirmed",
        outcome="SUCCESS",
        now=instant,
        factor_id=pending.id,
        metadata={"replacement": active is not None, "sessions_revoked": revoked},
    )
    db.flush()
    return RecoveryCodesIssued(codes=codes, sessions_revoked=revoked)


def replace_recovery_codes(
    db: Session,
    *,
    user_id: int,
    password: str,
    totp_code: str | None = None,
    recovery_code: str | None = None,
    now: datetime | None = None,
) -> RecoveryCodesIssued:
    instant = _utc(now)
    require_mfa_enrollment()
    user = _locked_user(db, user_id)
    active = _active_factor(db, user.id)
    if active is None:
        _deny(
            db,
            user_id=user.id,
            event_type="mfa_recovery_codes_replaced",
            reason="active_factor_missing",
            now=instant,
            status_code=409,
            detail="MFA is not active",
        )
    _verify_password_or_deny(
        db,
        user=user,
        password=password,
        event_type="mfa_recovery_codes_replaced",
        now=instant,
    )
    _verify_existing_factor_proof(
        db,
        user=user,
        factor=active,
        totp_code=totp_code,
        recovery_code=recovery_code,
        event_type="mfa_recovery_codes_replaced",
        now=instant,
    )
    # A recovery proof is an ORM-loaded, row-locked object with a pending
    # ``used_at`` update. Persist that single-use transition before the bulk
    # invalidation removes every old code. Both statements remain in this
    # transaction, so rollback restores the proof and the complete old set.
    db.flush()
    db.query(MfaRecoveryCode).filter(
        MfaRecoveryCode.user_id == user.id,
        MfaRecoveryCode.factor_id == active.id,
    ).delete(synchronize_session=False)
    db.flush()
    codes = _store_recovery_codes(
        db, user_id=user.id, factor_id=active.id, now=instant
    )
    revoked = revoke_all_user_sessions(db, user, now=instant)
    _event(
        db,
        user_id=user.id,
        event_type="mfa_recovery_codes_replaced",
        outcome="SUCCESS",
        now=instant,
        factor_id=active.id,
        metadata={"sessions_revoked": revoked},
    )
    db.flush()
    return RecoveryCodesIssued(codes=codes, sessions_revoked=revoked)


def remove_totp_factor(
    db: Session,
    *,
    user_id: int,
    password: str,
    totp_code: str | None = None,
    recovery_code: str | None = None,
    now: datetime | None = None,
) -> int:
    instant = _utc(now)
    require_mfa_enrollment()
    user = _locked_user(db, user_id)
    active = _active_factor(db, user.id)
    if active is None:
        _deny(
            db,
            user_id=user.id,
            event_type="mfa_factor_removed",
            reason="active_factor_missing",
            now=instant,
            status_code=409,
            detail="MFA is not active",
        )
    if user.role == Role.ADMIN:
        _deny(
            db,
            user_id=user.id,
            event_type="mfa_factor_removed",
            reason="privileged_factor_required",
            now=instant,
            status_code=403,
            detail="Privileged accounts must retain MFA",
            factor_id=active.id,
        )
    _verify_password_or_deny(
        db,
        user=user,
        password=password,
        event_type="mfa_factor_removed",
        now=instant,
    )
    _verify_existing_factor_proof(
        db,
        user=user,
        factor=active,
        totp_code=totp_code,
        recovery_code=recovery_code,
        event_type="mfa_factor_removed",
        now=instant,
    )
    # Flush a row-locked recovery proof before deleting the full code set so
    # the identity map cannot retain a stale pending UPDATE for a deleted row.
    db.flush()
    db.query(MfaRecoveryCode).filter(
        MfaRecoveryCode.user_id == user.id,
        MfaRecoveryCode.factor_id == active.id,
    ).delete(synchronize_session=False)
    active.protected_secret = None
    active.secret_key_version = None
    active.disabled_at = instant
    revoked = revoke_all_user_sessions(db, user, now=instant)
    _event(
        db,
        user_id=user.id,
        event_type="mfa_factor_removed",
        outcome="SUCCESS",
        now=instant,
        factor_id=active.id,
        metadata={"sessions_revoked": revoked},
    )
    db.flush()
    return revoked


def mfa_status(db: Session, *, user_id: int, now: datetime | None = None) -> dict[str, object]:
    instant = _utc(now)
    require_mfa_enrollment()
    active = (
        db.query(MfaFactor.id)
        .filter(
            MfaFactor.user_id == user_id,
            MfaFactor.confirmed_at.is_not(None),
            MfaFactor.disabled_at.is_(None),
        )
        .first()
    )
    pending = (
        db.query(MfaFactor.id, MfaFactor.enrollment_expires_at)
        .filter(
            MfaFactor.user_id == user_id,
            MfaFactor.confirmed_at.is_(None),
            MfaFactor.disabled_at.is_(None),
            MfaFactor.enrollment_expires_at > instant,
        )
        .order_by(MfaFactor.created_at.desc(), MfaFactor.id.desc())
        .first()
    )
    remaining = 0
    if active is not None:
        remaining = (
            db.query(MfaRecoveryCode)
            .filter(
                MfaRecoveryCode.user_id == user_id,
                MfaRecoveryCode.factor_id == active.id,
                MfaRecoveryCode.used_at.is_(None),
                MfaRecoveryCode.revoked_at.is_(None),
            )
            .count()
        )
    return {
        "enabled": active is not None,
        "pending_enrollment": pending is not None,
        "pending_expires_at": pending.enrollment_expires_at if pending else None,
        "recovery_codes_remaining": remaining,
    }
