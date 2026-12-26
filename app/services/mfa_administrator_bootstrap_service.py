"""R5.4e offline administrator bootstrap lifecycle and restricted enrollment."""

from __future__ import annotations

from base64 import urlsafe_b64decode, urlsafe_b64encode
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
import hashlib
import hmac
import secrets

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.identity_normalization import normalize_identity_email
from app.core.mfa_security import (
    MFA_CHALLENGE_MAX_ATTEMPTS,
    MFA_ENROLLMENT_LIFETIME_SECONDS,
    MfaSecretContext,
    build_totp_enrollment_material,
    generate_totp_secret,
    verify_totp_and_get_timestep,
)
from app.models.identity import (
    AdministratorMfaBootstrapCredential,
    AuthenticationSession,
    MfaAuthenticationChallenge,
    MfaFactor,
    MfaRecoveryCode,
    SecurityEvent,
)
from app.models.user import Role, User
from app.services.authentication_session_service import revoke_all_user_sessions
from app.services.mfa_enrollment_service import (
    MfaOperationError,
    _cipher,
    _decrypt_factor,
    _store_recovery_codes,
    require_mfa_enrollment,
)


BOOTSTRAP_CREDENTIAL_LIFETIME_SECONDS = 10 * 60
GENERIC_ADMIN_BOOTSTRAP_FAILURE = "Administrator MFA bootstrap failed"
_CREDENTIAL_BYTES = 32
_CREDENTIAL_DOMAIN = b"sjsg.admin-mfa-bootstrap|v=1\x00"


class AdministratorMfaBootstrapError(Exception):
    """Secret-safe expected failure with explicit transaction semantics."""

    def __init__(
        self,
        reason: str,
        status_code: int = 401,
        *,
        commit: bool = True,
        clear_cookie: bool = False,
    ) -> None:
        super().__init__(GENERIC_ADMIN_BOOTSTRAP_FAILURE)
        self.reason = reason
        self.status_code = status_code
        self.detail = GENERIC_ADMIN_BOOTSTRAP_FAILURE
        self.commit = commit
        self.clear_cookie = clear_cookie


@dataclass(frozen=True)
class BootstrapCredentialIssued:
    credential_id: int
    expires_at: datetime
    raw_credential: str = field(repr=False)


@dataclass(frozen=True)
class BootstrapCredentialRevoked:
    credential_id: int
    sessions_revoked: int


@dataclass(frozen=True)
class BootstrapEnrollmentIssued:
    expires_at: datetime
    secret: str = field(repr=False)
    provisioning_uri: str = field(repr=False)


@dataclass(frozen=True)
class BootstrapEnrollmentCompleted:
    recovery_codes: tuple[str, ...] = field(repr=False)
    sessions_revoked: int


def _current_time() -> datetime:
    return datetime.now(UTC)


def _utc(value: datetime | None) -> datetime:
    instant = value if value is not None else _current_time()
    if instant.tzinfo is None:
        raise ValueError("Administrator bootstrap timestamps must be timezone-aware")
    return instant.astimezone(UTC)


def _encode(value: bytes) -> str:
    return urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _canonical_credential(raw_credential: object) -> str | None:
    if not isinstance(raw_credential, str) or not raw_credential or "=" in raw_credential:
        return None
    try:
        raw_credential.encode("ascii")
        decoded = urlsafe_b64decode(
            raw_credential + "=" * (-len(raw_credential) % 4)
        )
    except (TypeError, ValueError, UnicodeEncodeError):
        return None
    if len(decoded) != _CREDENTIAL_BYTES or _encode(decoded) != raw_credential:
        return None
    return raw_credential


def _credential_digest(raw_credential: str) -> str:
    return hashlib.sha256(
        _CREDENTIAL_DOMAIN + raw_credential.encode("ascii")
    ).hexdigest()


def _new_credential() -> tuple[str, str]:
    raw = _encode(secrets.token_bytes(_CREDENTIAL_BYTES))
    return raw, _credential_digest(raw)


def bootstrap_bucket_identifier(raw_credential: str) -> str:
    value = raw_credential if isinstance(raw_credential, str) else ""
    return hashlib.sha256(
        b"sjsg.admin-mfa-bootstrap-bucket|v=1\x00"
        + value[:1024].encode("utf-8", errors="replace")
    ).hexdigest()


def find_bootstrap_credential_identity(
    db: Session, raw_credential: str
) -> tuple[int, int] | None:
    canonical = _canonical_credential(raw_credential)
    if canonical is None:
        return None
    row = (
        db.query(
            AdministratorMfaBootstrapCredential.id,
            AdministratorMfaBootstrapCredential.user_id,
        )
        .filter(
            AdministratorMfaBootstrapCredential.credential_hash
            == _credential_digest(canonical)
        )
        .first()
    )
    return (int(row.id), int(row.user_id)) if row is not None else None


def _event(
    db: Session,
    *,
    user_id: int,
    outcome: str,
    reason: str,
    now: datetime,
    credential_id: int | None = None,
    metadata: dict[str, object] | None = None,
) -> None:
    redacted = {"reason": reason}
    if metadata:
        redacted.update(metadata)
    db.add(
        SecurityEvent(
            user_id=user_id,
            actor_user_id=None,
            event_type="administrator_mfa_bootstrap",
            outcome=outcome,
            target_type="administrator_mfa_bootstrap_credential",
            target_identifier=(
                str(credential_id) if credential_id is not None else None
            ),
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
    status_code: int = 401,
    credential_id: int | None = None,
    clear_cookie: bool = False,
) -> None:
    _event(
        db,
        user_id=user_id,
        outcome="DENIED",
        reason=reason,
        now=now,
        credential_id=credential_id,
    )
    raise AdministratorMfaBootstrapError(
        reason,
        status_code,
        clear_cookie=clear_cookie,
    )


def _require_operator_cli() -> None:
    if (
        not settings.MFA_ADMIN_BOOTSTRAP_CLI_ENABLED
        or settings.ENVIRONMENT.strip().casefold() == "production"
    ):
        raise AdministratorMfaBootstrapError(
            "operator_cli_disabled", 503, commit=False
        )
    try:
        require_mfa_enrollment()
    except MfaOperationError as error:
        raise AdministratorMfaBootstrapError(
            "mfa_unavailable", 503, commit=False
        ) from error


def _locked_user(db: Session, user_id: int) -> User:
    user = (
        db.query(User)
        .filter(User.id == user_id)
        .populate_existing()
        .with_for_update()
        .first()
    )
    if user is None:
        raise AdministratorMfaBootstrapError(
            "account_missing", 404, commit=False
        )
    return user


def _locked_credentials(
    db: Session, user_id: int
) -> list[AdministratorMfaBootstrapCredential]:
    return list(
        db.query(AdministratorMfaBootstrapCredential)
        .filter(AdministratorMfaBootstrapCredential.user_id == user_id)
        .order_by(AdministratorMfaBootstrapCredential.id)
        .with_for_update()
        .all()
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


def _locked_active_sessions(db: Session, user_id: int) -> list[AuthenticationSession]:
    return list(
        db.query(AuthenticationSession)
        .filter(
            AuthenticationSession.user_id == user_id,
            AuthenticationSession.revoked_at.is_(None),
        )
        .order_by(AuthenticationSession.id)
        .with_for_update()
        .all()
    )


def _validate_email_confirmation(user: User, confirmation: str) -> bool:
    normalized = normalize_identity_email(confirmation)
    return confirmation == normalized and hmac.compare_digest(
        user.email.encode("utf-8"), normalized.encode("utf-8")
    )


def _has_confirmed_history(factors: list[MfaFactor]) -> bool:
    return any(factor.confirmed_at is not None for factor in factors)


def _reject_clock_regression(
    db: Session,
    *,
    user_id: int,
    now: datetime,
    timestamps: tuple[datetime | None, ...],
    credential_id: int | None = None,
) -> None:
    if not any(value is not None and _utc(value) > now for value in timestamps):
        return
    _event(
        db,
        user_id=user_id,
        outcome="DENIED",
        reason="clock_regression_detected",
        now=now,
        credential_id=credential_id,
    )
    raise AdministratorMfaBootstrapError(
        "clock_regression_detected", 503
    )


def _invalidate_challenges(
    challenges: list[MfaAuthenticationChallenge], now: datetime
) -> int:
    invalidated = 0
    for challenge in challenges:
        if challenge.consumed_at is None and challenge.invalidated_at is None:
            challenge.invalidated_at = now
            invalidated += 1
    return invalidated


def _discard_linked_pending_factor(
    db: Session,
    *,
    credential: AdministratorMfaBootstrapCredential,
    factors: list[MfaFactor],
) -> None:
    if credential.factor_id is None:
        return
    factor = next((row for row in factors if row.id == credential.factor_id), None)
    credential.factor_id = None
    db.flush()
    if factor is not None and factor.confirmed_at is None:
        db.delete(factor)


def _revoke_stale_credential(
    db: Session,
    *,
    user: User,
    credential: AdministratorMfaBootstrapCredential,
    challenges: list[MfaAuthenticationChallenge],
    factors: list[MfaFactor],
    reason: str,
    now: datetime,
) -> None:
    credential.revoked_at = now
    credential.revocation_reason = reason
    _discard_linked_pending_factor(db, credential=credential, factors=factors)
    _invalidate_challenges(challenges, now)
    _event(
        db,
        user_id=user.id,
        outcome="DENIED",
        reason=reason.casefold(),
        now=now,
        credential_id=credential.id,
    )


def _operator_context(
    db: Session,
    *,
    user_id: int,
    email_confirmation: str,
    now: datetime,
) -> tuple[
    User,
    list[AdministratorMfaBootstrapCredential],
    list[MfaAuthenticationChallenge],
    list[MfaFactor],
]:
    user = _locked_user(db, user_id)
    credentials = _locked_credentials(db, user.id)
    challenges = _locked_challenges(db, user.id)
    factors = _locked_factors(db, user.id)
    sessions = _locked_active_sessions(db, user.id)
    _reject_clock_regression(
        db,
        user_id=user.id,
        now=now,
        timestamps=(
            user.created_at,
            *(row.created_at for row in credentials),
            *(row.created_at for row in challenges),
            *(row.created_at for row in factors),
            *(row.confirmed_at for row in factors),
            *(row.created_at for row in sessions),
        ),
    )
    if not _validate_email_confirmation(user, email_confirmation):
        _deny(
            db,
            user_id=user.id,
            reason="email_confirmation_mismatch",
            now=now,
            status_code=409,
        )
    return user, credentials, challenges, factors


def issue_administrator_bootstrap_credential(
    db: Session,
    *,
    user_id: int,
    email_confirmation: str,
    now: datetime | None = None,
) -> BootstrapCredentialIssued:
    _require_operator_cli()
    instant = _utc(now)
    user, credentials, _, factors = _operator_context(
        db,
        user_id=user_id,
        email_confirmation=email_confirmation,
        now=instant,
    )
    if user.role != Role.ADMIN or not user.is_active or _has_confirmed_history(factors):
        _deny(
            db,
            user_id=user.id,
            reason="account_ineligible",
            now=instant,
            status_code=409,
        )
    if any(row.consumed_at is None and row.revoked_at is None for row in credentials):
        _deny(
            db,
            user_id=user.id,
            reason="live_credential_exists",
            now=instant,
            status_code=409,
        )
    linked_factor_ids = {
        row.factor_id for row in credentials if row.factor_id is not None
    }
    if any(
        factor.confirmed_at is None and factor.id not in linked_factor_ids
        for factor in factors
    ):
        _deny(
            db,
            user_id=user.id,
            reason="unrelated_pending_factor_exists",
            now=instant,
            status_code=409,
        )

    raw, digest = _new_credential()
    row = AdministratorMfaBootstrapCredential(
        user_id=user.id,
        credential_hash=digest,
        issued_security_version=user.security_version,
        attempt_count=0,
        expires_at=instant
        + timedelta(seconds=BOOTSTRAP_CREDENTIAL_LIFETIME_SECONDS),
        created_at=instant,
    )
    db.add(row)
    db.flush()
    _event(
        db,
        user_id=user.id,
        outcome="SUCCESS",
        reason="credential_issued",
        now=instant,
        credential_id=row.id,
    )
    db.flush()
    return BootstrapCredentialIssued(
        credential_id=row.id,
        expires_at=row.expires_at,
        raw_credential=raw,
    )


def revoke_administrator_bootstrap_credential(
    db: Session,
    *,
    user_id: int,
    email_confirmation: str,
    now: datetime | None = None,
) -> BootstrapCredentialRevoked:
    _require_operator_cli()
    instant = _utc(now)
    user, credentials, challenges, factors = _operator_context(
        db,
        user_id=user_id,
        email_confirmation=email_confirmation,
        now=instant,
    )
    live = next(
        (
            row
            for row in credentials
            if row.consumed_at is None and row.revoked_at is None
        ),
        None,
    )
    if live is None:
        _deny(
            db,
            user_id=user.id,
            reason="live_credential_missing",
            now=instant,
            status_code=409,
        )
    live.revoked_at = instant
    live.revocation_reason = "OPERATOR_REVOKED"
    _discard_linked_pending_factor(db, credential=live, factors=factors)
    invalidated = _invalidate_challenges(challenges, instant)
    sessions_revoked = revoke_all_user_sessions(db, user, now=instant)
    _event(
        db,
        user_id=user.id,
        outcome="SUCCESS",
        reason="credential_revoked",
        now=instant,
        credential_id=live.id,
        metadata={
            "challenges_invalidated": invalidated,
            "sessions_revoked": sessions_revoked,
        },
    )
    db.flush()
    return BootstrapCredentialRevoked(live.id, sessions_revoked)


def replace_administrator_bootstrap_credential(
    db: Session,
    *,
    user_id: int,
    email_confirmation: str,
    now: datetime | None = None,
) -> BootstrapCredentialIssued:
    _require_operator_cli()
    instant = _utc(now)
    user, credentials, challenges, factors = _operator_context(
        db,
        user_id=user_id,
        email_confirmation=email_confirmation,
        now=instant,
    )
    live = next(
        (
            row
            for row in credentials
            if row.consumed_at is None and row.revoked_at is None
        ),
        None,
    )
    if live is None:
        _deny(
            db,
            user_id=user.id,
            reason="live_credential_missing",
            now=instant,
            status_code=409,
        )
    if user.role != Role.ADMIN or not user.is_active or _has_confirmed_history(factors):
        _revoke_stale_credential(
            db,
            user=user,
            credential=live,
            challenges=challenges,
            factors=factors,
            reason="ACCOUNT_INELIGIBLE",
            now=instant,
        )
        raise AdministratorMfaBootstrapError("account_ineligible", 409)

    live.revoked_at = instant
    live.revocation_reason = "REPLACED"
    _discard_linked_pending_factor(db, credential=live, factors=factors)
    invalidated = _invalidate_challenges(challenges, instant)
    sessions_revoked = revoke_all_user_sessions(db, user, now=instant)
    db.flush()

    raw, digest = _new_credential()
    successor = AdministratorMfaBootstrapCredential(
        user_id=user.id,
        credential_hash=digest,
        issued_security_version=user.security_version,
        attempt_count=0,
        expires_at=instant
        + timedelta(seconds=BOOTSTRAP_CREDENTIAL_LIFETIME_SECONDS),
        created_at=instant,
    )
    db.add(successor)
    db.flush()
    live.replaced_by_id = successor.id
    _event(
        db,
        user_id=user.id,
        outcome="SUCCESS",
        reason="credential_replaced",
        now=instant,
        credential_id=successor.id,
        metadata={
            "predecessor_id": live.id,
            "challenges_invalidated": invalidated,
            "sessions_revoked": sessions_revoked,
        },
    )
    db.flush()
    return BootstrapCredentialIssued(
        successor.id,
        successor.expires_at,
        raw,
    )


def begin_administrator_bootstrap_enrollment(
    db: Session,
    *,
    raw_credential: str,
    now: datetime | None = None,
) -> BootstrapEnrollmentIssued:
    instant = _utc(now)
    try:
        cipher = _cipher()
    except MfaOperationError as error:
        raise AdministratorMfaBootstrapError(
            "mfa_unavailable", 503, commit=False
        ) from error
    identity = find_bootstrap_credential_identity(db, raw_credential)
    if identity is None:
        raise AdministratorMfaBootstrapError("credential_invalid", commit=False)
    credential_id, user_id = identity
    user = _locked_user(db, user_id)
    credentials = _locked_credentials(db, user.id)
    credential = next((row for row in credentials if row.id == credential_id), None)
    if credential is None:
        raise AdministratorMfaBootstrapError("credential_invalid", commit=False)
    challenges = _locked_challenges(db, user.id)
    factors = _locked_factors(db, user.id)
    _reject_clock_regression(
        db,
        user_id=user.id,
        now=instant,
        timestamps=(
            credential.created_at,
            *(row.created_at for row in challenges),
            *(row.created_at for row in factors),
            *(row.confirmed_at for row in factors),
        ),
        credential_id=credential.id,
    )
    if (
        user.role != Role.ADMIN
        or not user.is_active
        or _has_confirmed_history(factors)
    ):
        if credential.consumed_at is None and credential.revoked_at is None:
            _revoke_stale_credential(
                db,
                user=user,
                credential=credential,
                challenges=challenges,
                factors=factors,
                reason="ACCOUNT_INELIGIBLE",
                now=instant,
            )
        raise AdministratorMfaBootstrapError(
            "account_ineligible", 401, clear_cookie=True
        )
    if credential.issued_security_version != user.security_version:
        _event(
            db,
            user_id=user.id,
            outcome="DENIED",
            reason="security_version_changed",
            now=instant,
            credential_id=credential.id,
        )
        raise AdministratorMfaBootstrapError(
            "security_version_changed", 401, clear_cookie=True
        )
    if (
        credential.consumed_at is not None
        or credential.revoked_at is not None
        or _utc(credential.expires_at) <= instant
        or credential.factor_id is not None
    ):
        _deny(
            db,
            user_id=user.id,
            reason="credential_unavailable",
            now=instant,
            credential_id=credential.id,
            clear_cookie=True,
        )
    if any(factor.confirmed_at is None for factor in factors):
        _deny(
            db,
            user_id=user.id,
            reason="pending_factor_conflict",
            now=instant,
            credential_id=credential.id,
            status_code=409,
            clear_cookie=True,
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
    expires_at = min(
        _utc(credential.expires_at),
        instant + timedelta(seconds=MFA_ENROLLMENT_LIFETIME_SECONDS),
    )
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
    # The bootstrap credential uses a composite ownership FK to the factor.
    # Persist the owned factor before linking it; both writes remain in this
    # transaction and roll back together on any later failure.
    db.flush()
    credential.factor_id = factor_id
    _event(
        db,
        user_id=user.id,
        outcome="SUCCESS",
        reason="restricted_enrollment_issued",
        now=instant,
        credential_id=credential.id,
    )
    db.flush()
    material = build_totp_enrollment_material(secret=secret, account_name=user.email)
    return BootstrapEnrollmentIssued(
        expires_at=expires_at,
        secret=material.secret,
        provisioning_uri=material.provisioning_uri,
    )


def confirm_administrator_bootstrap_enrollment(
    db: Session,
    *,
    raw_credential: str,
    totp_code: str,
    now: datetime | None = None,
) -> BootstrapEnrollmentCompleted:
    instant = _utc(now)
    try:
        require_mfa_enrollment()
    except MfaOperationError as error:
        raise AdministratorMfaBootstrapError(
            "mfa_unavailable", 503, commit=False, clear_cookie=True
        ) from error
    identity = find_bootstrap_credential_identity(db, raw_credential)
    if identity is None:
        raise AdministratorMfaBootstrapError(
            "credential_invalid", commit=False, clear_cookie=True
        )
    credential_id, user_id = identity
    user = _locked_user(db, user_id)
    credentials = _locked_credentials(db, user.id)
    credential = next((row for row in credentials if row.id == credential_id), None)
    if credential is None:
        raise AdministratorMfaBootstrapError(
            "credential_invalid", commit=False, clear_cookie=True
        )
    challenges = _locked_challenges(db, user.id)
    factors = _locked_factors(db, user.id)
    _locked_recovery_codes(db, user.id)
    sessions = _locked_active_sessions(db, user.id)
    factor = next((row for row in factors if row.id == credential.factor_id), None)
    _reject_clock_regression(
        db,
        user_id=user.id,
        now=instant,
        timestamps=(
            credential.created_at,
            factor.created_at if factor is not None else None,
            *(row.created_at for row in challenges),
            *(row.created_at for row in sessions),
        ),
        credential_id=credential.id,
    )
    if (
        user.role != Role.ADMIN
        or not user.is_active
        or _has_confirmed_history(factors)
    ):
        if credential.consumed_at is None and credential.revoked_at is None:
            _revoke_stale_credential(
                db,
                user=user,
                credential=credential,
                challenges=challenges,
                factors=factors,
                reason="ACCOUNT_INELIGIBLE",
                now=instant,
            )
        raise AdministratorMfaBootstrapError(
            "account_ineligible", 401, clear_cookie=True
        )
    if credential.issued_security_version != user.security_version:
        _event(
            db,
            user_id=user.id,
            outcome="DENIED",
            reason="security_version_changed",
            now=instant,
            credential_id=credential.id,
        )
        raise AdministratorMfaBootstrapError(
            "security_version_changed", 401, clear_cookie=True
        )
    if (
        credential.consumed_at is not None
        or credential.revoked_at is not None
        or _utc(credential.expires_at) <= instant
        or factor is None
        or factor.confirmed_at is not None
        or factor.disabled_at is not None
        or factor.enrollment_expires_at is None
        or _utc(factor.enrollment_expires_at) <= instant
        or factor.protected_secret is None
        or factor.secret_key_version is None
    ):
        _deny(
            db,
            user_id=user.id,
            reason="restricted_enrollment_unavailable",
            now=instant,
            credential_id=credential.id,
            clear_cookie=True,
        )
    if credential.attempt_count >= MFA_CHALLENGE_MAX_ATTEMPTS:
        _deny(
            db,
            user_id=user.id,
            reason="attempts_exhausted",
            now=instant,
            credential_id=credential.id,
            clear_cookie=True,
        )

    credential.attempt_count += 1
    try:
        secret = _decrypt_factor(
            db,
            factor=factor,
            event_type="administrator_mfa_bootstrap",
            now=instant,
        )
    except MfaOperationError as error:
        raise AdministratorMfaBootstrapError(
            "mfa_unavailable",
            503,
            commit=error.commit,
            clear_cookie=True,
        ) from error
    timestep = verify_totp_and_get_timestep(
        secret=secret,
        code=totp_code,
        at_time=instant,
        last_accepted_timestep=factor.last_accepted_timestep,
    )
    if timestep is None:
        exhausted = credential.attempt_count >= MFA_CHALLENGE_MAX_ATTEMPTS
        if exhausted:
            credential.revoked_at = instant
            credential.revocation_reason = "ATTEMPTS_EXHAUSTED"
            _discard_linked_pending_factor(
                db, credential=credential, factors=factors
            )
        _event(
            db,
            user_id=user.id,
            outcome="DENIED",
            reason="totp_invalid_or_replayed",
            now=instant,
            credential_id=credential.id,
            metadata={"attempts_exhausted": exhausted},
        )
        raise AdministratorMfaBootstrapError(
            "totp_invalid_or_replayed",
            clear_cookie=exhausted,
        )

    factor.confirmed_at = instant
    factor.enrollment_expires_at = None
    factor.last_accepted_timestep = timestep
    try:
        recovery_codes = _store_recovery_codes(
            db, user_id=user.id, factor_id=factor.id, now=instant
        )
    except MfaOperationError as error:
        raise AdministratorMfaBootstrapError(
            "recovery_codes_unavailable",
            503,
            commit=False,
            clear_cookie=True,
        ) from error
    credential.consumed_at = instant
    invalidated = _invalidate_challenges(challenges, instant)
    sessions_revoked = revoke_all_user_sessions(db, user, now=instant)
    _event(
        db,
        user_id=user.id,
        outcome="SUCCESS",
        reason="initial_factor_confirmed_fresh_authentication_required",
        now=instant,
        credential_id=credential.id,
        metadata={
            "challenges_invalidated": invalidated,
            "sessions_revoked": sessions_revoked,
        },
    )
    db.flush()
    return BootstrapEnrollmentCompleted(recovery_codes, sessions_revoked)
