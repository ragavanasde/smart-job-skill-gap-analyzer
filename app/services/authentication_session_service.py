"""R4.2 opaque refresh sessions, browser binding, and revocation helpers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import hashlib
import hmac
import os
import re
import secrets

from fastapi import HTTPException, Request, Response, status
from sqlalchemy.engine import make_url
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import create_token, token_digest
from app.models.identity import AuthenticationSession, SecurityEvent
from app.models.user import User
from app.services.authentication_abuse_service import AbuseDecision, record_attempt


REFRESH_PREDECESSOR_GRACE = timedelta(seconds=5)
REFRESH_COOKIE_PRODUCTION = "__Host-sjsg_refresh"
REFRESH_COOKIE_NONPRODUCTION = "sjsg_refresh"
CSRF_COOKIE_PRODUCTION = "__Host-sjsg_csrf"
CSRF_COOKIE_NONPRODUCTION = "sjsg_csrf"
CSRF_HEADER = "X-CSRF-Token"
E2E_AUTH_NAMESPACE_HEADER = "x-sjsg-e2e-auth-namespace"
_E2E_AUTH_NAMESPACE_PATTERN = re.compile(r"^[0-9a-f]{32}$")


@dataclass(frozen=True)
class IssuedSession:
    access_token: str
    refresh_token: str
    csrf_token: str
    session_id: str


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def require_session_security() -> None:
    if not settings.AUTH_SESSION_SECURITY_ENABLED:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Session security is not enabled",
        )


def refresh_cookie_name() -> str:
    return (
        REFRESH_COOKIE_PRODUCTION
        if settings.ENVIRONMENT.strip().casefold() == "production"
        else REFRESH_COOKIE_NONPRODUCTION
    )


def csrf_cookie_name() -> str:
    return (
        CSRF_COOKIE_PRODUCTION
        if settings.ENVIRONMENT.strip().casefold() == "production"
        else CSRF_COOKIE_NONPRODUCTION
    )


def _trusted_origins() -> frozenset[str]:
    return frozenset(
        origin.strip().rstrip("/")
        for origin in settings.CORS_ORIGINS.split(",")
        if origin.strip()
    )


def require_trusted_origin(request: Request, *, require_json: bool = False) -> None:
    origin = (request.headers.get("origin") or "").rstrip("/")
    if not origin or origin not in _trusted_origins():
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Request origin is not allowed")
    if require_json:
        content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().casefold()
        if content_type != "application/json":
            raise HTTPException(
                status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                "Authentication requests require JSON",
            )


def client_network_identifier(request: Request) -> str:
    """Use only the socket peer; untrusted forwarding headers are ignored."""
    return (request.client.host if request.client else "unknown-peer").strip().casefold()


def _scoped_auth_identifier(request: Request | None, identifier: str) -> str:
    if request is None:
        return identifier
    namespace = request.headers.get(E2E_AUTH_NAMESPACE_HEADER, "").strip().casefold()
    if not namespace:
        return identifier
    try:
        database_url = make_url(settings.DATABASE_URL)
    except Exception as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Test authentication isolation is unavailable") from exc
    isolated_identity = (
        database_url.drivername,
        database_url.username,
        database_url.host,
        database_url.port,
        database_url.database,
        database_url.password,
        bool(database_url.query),
    )
    expected_identity = (
        "postgresql+psycopg2", "sjsg_test", "127.0.0.1", 55432,
        "sjsg_e2e_r7_isolated", None, False,
    )
    # The retained R7/R13 fixture keeps its stable database identity.  E1 is
    # intentionally different: each catalog browser run receives a unique
    # current-schema database.  Permit that identity only when the runner has
    # explicitly selected the E1 profile; all host, role, password and query
    # invariants remain identical and the namespace remains mandatory.
    fixture_profile = os.environ.get("SJSG_E2E_FIXTURE_PROFILE", "").strip().upper()
    catalog_identity = (
        isolated_identity[:4]
        == ("postgresql+psycopg2", "sjsg_test", "127.0.0.1", 55432)
        and isolated_identity[5:] == (None, False)
        and bool(re.fullmatch(r"sjsg_e2e_catalog_[a-z0-9]+", isolated_identity[4] or ""))
    )
    identity_allowed = isolated_identity == expected_identity or (
        fixture_profile == "E1" and catalog_identity
    )
    if (
        os.environ.get("SJSG_ISOLATED_E2E") != "1"
        or settings.ENVIRONMENT.strip().casefold() != "development"
        or not identity_allowed
        or not _E2E_AUTH_NAMESPACE_PATTERN.fullmatch(namespace)
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Test authentication isolation is unavailable")
    return f"e2e-run:{namespace}:{identifier}"


def record_auth_attempt(
    db: Session,
    *,
    scope: str,
    action: str,
    identifier: str,
    now: datetime | None = None,
    request: Request | None = None,
) -> AbuseDecision:
    require_session_security()
    secret = settings.AUTH_ABUSE_HMAC_KEY.get_secret_value()
    if not secret:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Authentication abuse controls are unavailable",
        )
    decision = record_attempt(
        db,
        secret=secret,
        scope=scope,
        action=action,
        canonical_identifier=_scoped_auth_identifier(request, identifier),
        now=now,
        forbidden_secrets=(settings.JWT_SECRET_KEY,),
    )
    db.commit()
    if not decision.allowed:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many authentication attempts",
            headers={"Retry-After": str(decision.retry_after_seconds)},
        )
    return decision


def _csrf_key() -> bytes:
    return hmac.new(
        settings.JWT_SECRET_KEY.encode("utf-8"),
        b"sjsg-session-csrf-key-v1",
        hashlib.sha256,
    ).digest()


def csrf_token_for(session_id: str) -> str:
    nonce = secrets.token_urlsafe(24)
    signature = hmac.new(
        _csrf_key(),
        f"sjsg-session-csrf-v1\0{session_id}\0{nonce}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"{nonce}.{signature}"


def validate_csrf(request: Request, session_id: str) -> None:
    cookie = request.cookies.get(csrf_cookie_name(), "")
    header = request.headers.get(CSRF_HEADER, "")
    if not cookie or not header or not hmac.compare_digest(cookie, header):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "CSRF validation failed")
    try:
        nonce, signature = cookie.split(".", 1)
    except ValueError:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "CSRF validation failed") from None
    expected = hmac.new(
        _csrf_key(),
        f"sjsg-session-csrf-v1\0{session_id}\0{nonce}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    if not nonce or not hmac.compare_digest(signature, expected):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "CSRF validation failed")


def set_session_cookies(response: Response, refresh_token: str, csrf_token: str) -> None:
    production = settings.ENVIRONMENT.strip().casefold() == "production"
    max_age = settings.JWT_REFRESH_TOKEN_DAYS * 24 * 60 * 60
    response.set_cookie(
        refresh_cookie_name(),
        refresh_token,
        max_age=max_age,
        path="/",
        secure=production,
        httponly=True,
        samesite="lax",
    )
    response.set_cookie(
        csrf_cookie_name(),
        csrf_token,
        max_age=max_age,
        path="/",
        secure=production,
        httponly=False,
        samesite="lax",
    )


def clear_session_cookies(response: Response) -> None:
    production = settings.ENVIRONMENT.strip().casefold() == "production"
    response.delete_cookie(
        refresh_cookie_name(), path="/", secure=production, httponly=True, samesite="lax"
    )
    response.delete_cookie(
        csrf_cookie_name(), path="/", secure=production, httponly=False, samesite="lax"
    )


def issue_session(
    db: Session,
    user: User,
    *,
    now: datetime | None = None,
    assurance_level: str = "PASSWORD",
    mfa_verified_at: datetime | None = None,
    mfa_proof_type: str | None = None,
) -> IssuedSession:
    instant = now or datetime.now(UTC)
    if assurance_level not in {"PASSWORD", "MFA"}:
        raise ValueError("Unsupported authentication assurance")
    if assurance_level == "MFA":
        if mfa_verified_at is None or mfa_proof_type not in {"TOTP", "RECOVERY_CODE"}:
            raise ValueError("MFA assurance requires an accurate proof and timestamp")
    elif mfa_verified_at is not None or mfa_proof_type is not None:
        raise ValueError("Non-MFA assurance cannot carry MFA proof state")
    if mfa_verified_at is not None and _utc(mfa_verified_at) < _utc(instant):
        raise ValueError("MFA verification cannot predate session issuance")
    session_id = secrets.token_urlsafe(24)
    family_id = secrets.token_urlsafe(24)
    refresh_token = secrets.token_urlsafe(32)
    session = AuthenticationSession(
        id=session_id,
        user_id=user.id,
        refresh_family_id=family_id,
        refresh_token_hash=token_digest(refresh_token),
        security_version=user.security_version,
        assurance_level=assurance_level,
        mfa_verified_at=mfa_verified_at,
        mfa_proof_type=mfa_proof_type,
        expires_at=instant + timedelta(days=settings.JWT_REFRESH_TOKEN_DAYS),
        last_used_at=instant,
        created_at=instant,
    )
    db.add(session)
    db.flush()
    return IssuedSession(
        access_token=create_token(
            user.id,
            "access",
            timedelta(minutes=settings.JWT_ACCESS_TOKEN_MINUTES),
            session_id=session_id,
            security_version=user.security_version,
        ),
        refresh_token=refresh_token,
        csrf_token=csrf_token_for(session_id),
        session_id=session_id,
    )


def find_session_by_refresh(db: Session, raw_token: str) -> AuthenticationSession | None:
    digest = token_digest(raw_token)
    return db.query(AuthenticationSession).filter(
        or_(
            AuthenticationSession.refresh_token_hash == digest,
            AuthenticationSession.previous_refresh_token_hash == digest,
        )
    ).first()


def _session_is_active(session: AuthenticationSession, user: User, now: datetime) -> bool:
    return (
        user.is_active
        and session.revoked_at is None
        and _utc(session.expires_at) > now
        and session.security_version == user.security_version
    )


def csrf_session_for_refresh(db: Session, raw_token: str) -> AuthenticationSession:
    session = find_session_by_refresh(db, raw_token)
    if session is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Refresh credential is invalid")
    user = db.get(User, session.user_id)
    if user is None or not _session_is_active(session, user, datetime.now(UTC)):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Refresh credential is invalid")
    return session


def rotate_refresh_session(
    db: Session,
    *,
    raw_token: str,
    request: Request,
    now: datetime | None = None,
) -> IssuedSession:
    instant = now or datetime.now(UTC)
    digest = token_digest(raw_token)
    identity = db.query(
        AuthenticationSession.id, AuthenticationSession.user_id
    ).filter(
        or_(
            AuthenticationSession.refresh_token_hash == digest,
            AuthenticationSession.previous_refresh_token_hash == digest,
        )
    ).first()
    if identity is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Refresh credential is invalid")

    user = db.query(User).filter(User.id == identity.user_id).with_for_update().first()
    session = db.query(AuthenticationSession).filter(
        AuthenticationSession.id == identity.id
    ).with_for_update().one()
    validate_csrf(request, session.id)
    if user is None or not _session_is_active(session, user, instant):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Refresh credential is invalid")

    if hmac.compare_digest(session.refresh_token_hash, digest):
        successor = secrets.token_urlsafe(32)
        session.previous_refresh_token_hash = session.refresh_token_hash
        session.previous_rotated_at = instant
        session.refresh_token_hash = token_digest(successor)
        session.last_used_at = instant
        csrf = csrf_token_for(session.id)
        db.flush()
        return IssuedSession(
            access_token=create_token(
                user.id,
                "access",
                timedelta(minutes=settings.JWT_ACCESS_TOKEN_MINUTES),
                session_id=session.id,
                security_version=user.security_version,
            ),
            refresh_token=successor,
            csrf_token=csrf,
            session_id=session.id,
        )

    if (
        session.previous_refresh_token_hash
        and hmac.compare_digest(session.previous_refresh_token_hash, digest)
        and session.previous_rotated_at is not None
        and instant - _utc(session.previous_rotated_at) <= REFRESH_PREDECESSOR_GRACE
    ):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Refresh already rotated; retry with the current cookie",
            headers={"Retry-After": "1"},
        )

    session.revoked_at = instant
    session.reuse_detected_at = instant
    db.add(
        SecurityEvent(
            user_id=user.id,
            event_type="refresh_predecessor_reuse",
            outcome="DENIED",
            target_type="authentication_session",
            target_identifier=session.id,
            redacted_metadata={"reason": "outside_concurrency_window"},
            created_at=instant,
        )
    )
    db.flush()
    raise RefreshReuseDetected


class RefreshReuseDetected(Exception):
    """Known predecessor reuse was persisted and must commit before rejection."""


def revoke_session(db: Session, session_id: str, *, now: datetime | None = None) -> bool:
    instant = now or datetime.now(UTC)
    session = db.query(AuthenticationSession).filter(
        AuthenticationSession.id == session_id
    ).with_for_update().first()
    if session is None or session.revoked_at is not None:
        return False
    session.revoked_at = instant
    return True


def revoke_all_user_sessions(
    db: Session,
    user: User,
    *,
    now: datetime | None = None,
    increment_version: bool = True,
) -> int:
    instant = now or datetime.now(UTC)
    if increment_version:
        user.security_version += 1
    return db.query(AuthenticationSession).filter(
        AuthenticationSession.user_id == user.id,
        AuthenticationSession.revoked_at.is_(None),
    ).update({AuthenticationSession.revoked_at: instant}, synchronize_session=False)
