"""Shared, secret-safe password-recovery operations."""

from datetime import UTC, datetime, timedelta
from urllib.parse import quote
import logging
import secrets

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import token_digest
from app.db.database import SessionLocal
from app.models.auth import PasswordResetToken, RefreshToken
from app.models.identity import AuthenticationSession
from app.models.user import Role, User
from app.services import email_service


GENERIC_RECOVERY_MESSAGE = (
    "If an eligible account with that email exists, password recovery instructions will be sent."
)
MAX_RESET_TOKEN_MINUTES = 15
logger = logging.getLogger(__name__)


def issue_reset_token(db: Session, user: User, *, now: datetime | None = None) -> str:
    """Invalidate outstanding tokens and persist only a digest of a new token.

    Callers must hold a row lock on ``user`` so concurrent issuance is ordered.
    ``token_urlsafe(32)`` draws 32 random bytes (256 bits) before encoding.
    """
    issued_at = now or datetime.now(UTC)
    db.query(PasswordResetToken).filter(
        PasswordResetToken.user_id == user.id,
        PasswordResetToken.used_at.is_(None),
    ).update({PasswordResetToken.used_at: issued_at}, synchronize_session=False)
    token = secrets.token_urlsafe(32)
    db.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=token_digest(token),
            # Keep legacy deployments with a larger configured value secure
            # without requiring an unauthorized .env edit in this batch.
            expires_at=issued_at
            + timedelta(
                minutes=min(settings.PASSWORD_RESET_TOKEN_MINUTES, MAX_RESET_TOKEN_MINUTES)
            ),
        )
    )
    return token


def reset_url_for(token: str) -> str:
    """Build a link exclusively from the trusted configured frontend URL."""
    return f"{settings.FRONTEND_URL.rstrip('/')}/reset-password?token={quote(token, safe='')}"


def send_reset_email(user: User, token: str) -> None:
    email_service.send_password_reset_email(user.full_name, user.email, reset_url_for(token))


def process_public_password_recovery(email: str) -> None:
    """Best-effort public recovery work executed after the HTTP response.

    A background task must never inherit the request session. Keeping token
    invalidation, replacement-token creation, and SMTP acceptance in one
    transaction means a delivery failure rolls all token changes back. The
    eligible user's row lock is therefore held only for this bounded operation.
    """
    db = SessionLocal()
    try:
        # Public recovery intentionally excludes privileged accounts until
        # verified recovery addresses and MFA are available.
        user = db.query(User).filter(User.email == email).with_for_update().first()
        if user is None or not user.is_active or user.role != Role.USER:
            db.rollback()
            return

        token = issue_reset_token(db, user)
        db.flush()
        send_reset_email(user, token)
        db.commit()
    except Exception:
        db.rollback()
        # SMTP/driver exceptions may contain sensitive message metadata.
        logger.warning("Background password recovery failed; database changes rolled back")
    finally:
        db.close()


def revoke_refresh_sessions(db: Session, user_id: int, *, now: datetime | None = None) -> int:
    revoked_at = now or datetime.now(UTC)
    legacy_count = db.query(RefreshToken).filter(
        RefreshToken.user_id == user_id,
        RefreshToken.revoked_at.is_(None),
    ).update({RefreshToken.revoked_at: revoked_at}, synchronize_session=False)
    session_count = db.query(AuthenticationSession).filter(
        AuthenticationSession.user_id == user_id,
        AuthenticationSession.revoked_at.is_(None),
    ).update({AuthenticationSession.revoked_at: revoked_at}, synchronize_session=False)
    db.query(User).filter(User.id == user_id).update(
        {User.security_version: User.security_version + 1},
        synchronize_session="fetch",
    )
    return int(legacy_count) + int(session_count)
