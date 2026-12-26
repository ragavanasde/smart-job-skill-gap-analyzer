"""Small, dependency-light authentication primitives used by the API."""
import base64
import hashlib
import hmac
import json
import secrets
from datetime import UTC, datetime, timedelta

import bcrypt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.db.database import get_db
from app.models.identity import AuthenticationSession
from app.models.r13 import R13PrivacySubjectState
from app.models.user import Role, User

bearer_scheme = HTTPBearer(auto_error=False)
def validate_password(password: str) -> None:
    password_bytes = password.encode("utf-8")
    if len(password) < 8 or len(password) > 128:
        raise HTTPException(422, "Password must be between 8 and 128 characters.")
    if len(password_bytes) > 72:
        raise HTTPException(422, "Password must not exceed 72 UTF-8 bytes.")
    if (
        not any(character.isupper() for character in password)
        or not any(character.islower() for character in password)
        or not any(character.isdigit() for character in password)
        or not any(not character.isalnum() for character in password)
    ):
        raise HTTPException(
            422,
            "Password must include uppercase, lowercase, number, and special character.",
        )


def hash_password(password: str) -> str:
    password_bytes = password.encode("utf-8")
    if len(password_bytes) > 72:
        raise ValueError("Password exceeds bcrypt's 72-byte limit")
    return bcrypt.hashpw(password_bytes, bcrypt.gensalt(rounds=12)).decode()


def verify_password(password: str, password_hash: str | None) -> bool:
    if not password_hash:
        return False
    password_bytes = password.encode("utf-8")
    # Preserve verification compatibility for hashes created by bcrypt
    # implementations that historically truncated inputs at 72 bytes. New
    # passwords are rejected above rather than silently truncated.
    if len(password_bytes) > 72:
        password_bytes = password_bytes[:72]
    try:
        return bcrypt.checkpw(password_bytes, password_hash.encode())
    except (TypeError, ValueError):
        return False


def _b64(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode()


def _unb64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


JWT_ISSUER = "sjsg-api"
JWT_AUDIENCE = "sjsg-web"


def create_token(
    subject: int,
    token_type: str,
    lifetime: timedelta,
    *,
    session_id: str | None = None,
    security_version: int | None = None,
) -> str:
    if token_type != "access" or not session_id or security_version is None:
        raise ValueError("Access tokens require a live session and security version")
    if lifetime <= timedelta(0) or lifetime > timedelta(minutes=15):
        raise ValueError("Access token lifetime must be between 1 second and 15 minutes")
    now = datetime.now(UTC)
    payload = {
        "iss": JWT_ISSUER,
        "aud": JWT_AUDIENCE,
        "sub": str(subject),
        "sid": session_id,
        "sv": security_version,
        "type": token_type,
        "iat": int(now.timestamp()),
        "exp": int((now + lifetime).timestamp()),
        "jti": secrets.token_urlsafe(16),
    }
    header = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    signature = _b64(hmac.new(settings.JWT_SECRET_KEY.encode(), f"{header}.{body}".encode(), hashlib.sha256).digest())
    return f"{header}.{body}.{signature}"


def decode_token(token: str, expected_type: str) -> dict:
    try:
        header, body, signature = token.split(".")
        decoded_header = json.loads(_unb64(header))
        if decoded_header != {"alg": "HS256", "typ": "JWT"}:
            raise ValueError("algorithm")
        expected = _b64(hmac.new(settings.JWT_SECRET_KEY.encode(), f"{header}.{body}".encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(signature, expected):
            raise ValueError("signature")
        payload = json.loads(_unb64(body))
        now = int(datetime.now(UTC).timestamp())
        if (
            expected_type != "access"
            or payload["type"] != expected_type
            or payload["iss"] != JWT_ISSUER
            or payload["aud"] != JWT_AUDIENCE
            or not str(payload["sub"]).isdigit()
            or not isinstance(payload["sid"], str)
            or not payload["sid"]
            or not isinstance(payload["sv"], int)
            or payload["sv"] < 0
            or int(payload["iat"]) > now + 30
            or int(payload["exp"]) <= now
            or int(payload["exp"]) <= int(payload["iat"])
            or int(payload["exp"]) - int(payload["iat"]) > 15 * 60
            or not isinstance(payload["jti"], str)
            or not payload["jti"]
        ):
            raise ValueError("expired or wrong type")
        return payload
    except (TypeError, ValueError, KeyError, json.JSONDecodeError, UnicodeDecodeError):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token", headers={"WWW-Authenticate": "Bearer"})


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def get_current_user(request: Request, credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme), db: Session = Depends(get_db)) -> User:
    if not settings.AUTH_SESSION_SECURITY_ENABLED:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Session security is not enabled")
    token = credentials.credentials if credentials else None
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Authentication required", headers={"WWW-Authenticate": "Bearer"})
    payload = decode_token(token, "access")
    session = db.get(AuthenticationSession, payload["sid"])
    user = db.get(User, int(payload["sub"]))
    try:
        privacy_state = db.get(R13PrivacySubjectState, int(payload["sub"]))
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Privacy access state is unavailable") from None
    now = datetime.now(UTC)
    session_expiry = session.expires_at if session is not None else None
    if session_expiry is not None and session_expiry.tzinfo is None:
        session_expiry = session_expiry.replace(tzinfo=UTC)
    if (
        user is None
        or not user.is_active
        or session is None
        or session.user_id != user.id
        or session.revoked_at is not None
        or session_expiry is None
        or session_expiry <= now
        or session.security_version != user.security_version
        or payload["sv"] != user.security_version
        or privacy_state is None
        or privacy_state.state != "ACTIVE"
    ):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account is unavailable")
    return user


def require_roles(*roles: Role):
    def checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions")
        return user
    return checker
