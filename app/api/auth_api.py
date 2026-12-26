"""Simple JWT authentication endpoints for the application."""
from datetime import UTC, datetime
import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.identity_normalization import is_valid_identity_email, normalize_identity_email
from app.core.security import decode_token, get_current_user, hash_password, token_digest, validate_password, verify_password
from app.db.database import SessionLocal, get_db
from app.models.auth import PasswordResetToken
from app.models.identity import AuthenticationSession, EmailIdentity
from app.models.user import Role, User
from app.models.admin import AdminActivityLog
from app.services.password_recovery_service import (
    GENERIC_RECOVERY_MESSAGE,
    process_public_password_recovery,
    revoke_refresh_sessions,
)
from app.services.identity_registration_service import create_candidate_account
from app.services.mfa_enrollment_service import (
    MfaOperationError,
    confirm_totp_enrollment,
    mfa_status,
    remove_totp_factor,
    replace_recovery_codes,
    start_totp_enrollment,
)
from app.services.mfa_authentication_service import (
    GENERIC_MFA_LOGIN_FAILURE,
    MfaLoginError,
    begin_password_login,
    challenge_csrf_token_for,
    challenge_bucket_identifier,
    clear_mfa_challenge_cookies,
    find_login_challenge_identity,
    mfa_challenge_cookie_name,
    set_mfa_challenge_cookies,
    validate_mfa_challenge_csrf,
    verify_login_challenge,
)
from app.services.mfa_step_up_service import (
    GENERIC_STEP_UP_FAILURE,
    MfaStepUpError,
    begin_step_up_challenge,
    find_step_up_challenge_identity,
    require_recent_totp_step_up,
    require_totp_for_factor_change,
    verify_step_up_challenge,
)
from app.services.mfa_lost_factor_recovery_service import (
    GENERIC_MFA_RECOVERY_FAILURE,
    MfaLostFactorRecoveryError,
    begin_lost_factor_recovery,
    confirm_lost_factor_recovery,
    find_recovery_challenge_identity,
)
from app.services.mfa_administrator_bootstrap_service import (
    GENERIC_ADMIN_BOOTSTRAP_FAILURE,
    AdministratorMfaBootstrapError,
    begin_administrator_bootstrap_enrollment,
    bootstrap_bucket_identifier,
    confirm_administrator_bootstrap_enrollment,
    find_bootstrap_credential_identity,
)
from app.services.authentication_session_service import (
    RefreshReuseDetected,
    clear_session_cookies,
    client_network_identifier,
    csrf_session_for_refresh,
    csrf_token_for,
    find_session_by_refresh,
    issue_session,
    record_auth_attempt,
    refresh_cookie_name,
    require_session_security,
    require_trusted_origin,
    revoke_all_user_sessions,
    rotate_refresh_session,
    set_session_cookies,
    validate_csrf,
)
from app.services.email_verification_service import (
    GENERIC_VERIFICATION_REQUEST_MESSAGE,
    VerificationChallengeError,
    consume_email_verification_challenge,
    email_verification_enforcement_ready,
    process_public_email_verification_request,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])
logger = logging.getLogger(__name__)
GENERIC_REGISTRATION_MESSAGE = (
    "If registration is eligible, you can sign in and continue email verification."
)
# Compatibility import for older tests/clients; duplicate registration no
# longer returns a distinct conflict response.
GENERIC_REGISTRATION_CONFLICT = GENERIC_REGISTRATION_MESSAGE
GENERIC_VERIFICATION_FAILURE = "Email verification link is invalid or expired."


def normalize_email(value: str) -> str:
    email = normalize_identity_email(value)
    if not is_valid_identity_email(email):
        raise ValueError("Enter a valid email address")
    return email


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=2, max_length=120)
    email: str
    password: str = Field(min_length=8, max_length=128)
    confirm_password: str = Field(min_length=8, max_length=128)

    _validate_email = field_validator("email")(normalize_email)


class LoginRequest(BaseModel):
    email: str
    password: str = Field(min_length=1, max_length=128)

    _validate_email = field_validator("email")(normalize_email)


class MfaLoginVerificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    totp_code: SecretStr | None = Field(default=None, max_length=16)
    recovery_code: SecretStr | None = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def require_exactly_one_proof(self) -> "MfaLoginVerificationRequest":
        if (self.totp_code is None) == (self.recovery_code is None):
            raise ValueError("Exactly one MFA proof is required")
        return self


class MfaStepUpStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MfaStepUpVerificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    totp_code: SecretStr = Field(min_length=1, max_length=16)


class ForgotPasswordRequest(BaseModel):
    email: str

    _validate_email = field_validator("email")(normalize_email)


class PasswordResetRequest(BaseModel):
    token: str = Field(min_length=32, max_length=2048)
    password: str = Field(min_length=8, max_length=128)
    confirm_password: str = Field(min_length=8, max_length=128)


class EmailVerificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # SecretStr prevents accidental representation or response serialization.
    # Shape validation stays in the service so malformed strings receive the
    # same public response without Pydantic echoing their value.
    token: SecretStr


class EmailVerificationIssuanceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str

    _validate_email = field_validator("email")(normalize_email)


class MfaEnrollmentStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: SecretStr = Field(min_length=1, max_length=128)
    totp_code: SecretStr | None = Field(default=None, max_length=16)
    recovery_code: SecretStr | None = Field(default=None, max_length=64)


class MfaEnrollmentConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: SecretStr = Field(min_length=1, max_length=16)


class MfaFactorChangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: SecretStr = Field(min_length=1, max_length=128)
    totp_code: SecretStr | None = Field(default=None, max_length=16)
    recovery_code: SecretStr | None = Field(default=None, max_length=64)


class MfaLostFactorRecoveryStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str
    current_password: SecretStr = Field(min_length=1, max_length=128)
    recovery_code: SecretStr = Field(min_length=1, max_length=64)

    _validate_email = field_validator("email")(normalize_email)


class MfaLostFactorRecoveryConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    totp_code: SecretStr = Field(min_length=1, max_length=16)


class AdministratorMfaBootstrapStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    credential: SecretStr = Field(min_length=1, max_length=256)


class AdministratorMfaBootstrapConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    totp_code: SecretStr = Field(min_length=1, max_length=16)


def _secret(value: SecretStr | None) -> str | None:
    return value.get_secret_value() if value is not None else None


def _record_mfa_attempts(
    db: Session,
    request: Request,
    *,
    user_id: int,
    challenge: str | None = None,
) -> None:
    record_auth_attempt(
        db, scope="ACCOUNT", action="MFA", identifier=str(user_id)
    )
    record_auth_attempt(
        db,
        scope="NETWORK",
        action="MFA",
        identifier=client_network_identifier(request),
    )
    if challenge is not None:
        record_auth_attempt(
            db,
            scope="CHALLENGE",
            action="MFA",
            identifier=f"{challenge}:{user_id}",
        )


def _lock_live_mfa_session(db: Session, request: Request, *, user_id: int) -> None:
    """Revalidate the exact bearer session after durable throttle commits.

    The user lock is intentionally retained by the caller transaction so a
    concurrent reset, logout-all, role change, or deactivation is serialized
    before the factor mutation rather than racing the dependency check.
    """
    scheme, separator, raw_token = request.headers.get("authorization", "").partition(" ")
    if not separator or scheme.casefold() != "bearer" or not raw_token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Authentication required")
    payload = decode_token(raw_token, "access")
    user = (
        db.query(User)
        .filter(User.id == user_id)
        .populate_existing()
        .with_for_update()
        .first()
    )
    session = (
        db.query(AuthenticationSession)
        .filter(AuthenticationSession.id == payload["sid"])
        .populate_existing()
        .with_for_update()
        .first()
    )
    now = datetime.now(UTC)
    expiry = session.expires_at if session is not None else None
    if expiry is not None and expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=UTC)
    if (
        user is None
        or not user.is_active
        or session is None
        or int(payload["sub"]) != user.id
        or session.user_id != user.id
        or session.revoked_at is not None
        or expiry is None
        or expiry <= now
        or session.security_version != user.security_version
        or payload["sv"] != user.security_version
    ):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account is unavailable")


def _raise_mfa_error(db: Session, error: MfaOperationError) -> None:
    if error.commit:
        db.commit()
    else:
        db.rollback()
    raise HTTPException(error.status_code, error.detail) from None


def _primary_email_verified(db: Session, user_id: int) -> bool:
    verified_at = (
        db.query(EmailIdentity.verified_at)
        .filter(
            EmailIdentity.user_id == user_id,
            EmailIdentity.is_primary.is_(True),
        )
        .scalar()
    )
    return verified_at is not None


def user_data(db: Session, user: User) -> dict:
    return {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "role": user.role.value,
        "is_active": user.is_active,
        "created_at": user.created_at,
        "updated_at": user.updated_at,
        "last_login": user.last_login,
        "email_verified": _primary_email_verified(db, user.id),
    }


def token_response(db: Session, user: User, access_token: str) -> dict:
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": settings.JWT_ACCESS_TOKEN_MINUTES * 60,
        "user": user_data(db, user),
    }


def is_expired(expires_at: datetime) -> bool:
    """Compare token expirations safely across PostgreSQL and local SQLite tests."""
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    return expires_at <= datetime.now(UTC)


@router.post("/register", status_code=status.HTTP_202_ACCEPTED)
def register(
    data: RegisterRequest,
    background_tasks: BackgroundTasks,
    request: Request,
    db: Session = Depends(get_db),
):
    require_session_security()
    require_trusted_origin(request, require_json=True)
    if data.password != data.confirm_password:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Passwords do not match")
    validate_password(data.password)
    try:
        create_candidate_account(
            db,
            full_name=data.full_name,
            email=data.email,
            password_hash=hash_password(data.password),
        )
        db.commit()
    except IntegrityError:
        db.rollback()
    except Exception:
        db.rollback()
        raise
    # Both successful and duplicate normalized registrations take the same
    # public response path. Work begins only after the response is sent and is
    # independently bounded by the verification service.
    background_tasks.add_task(process_public_email_verification_request, data.email)
    return {"message": GENERIC_REGISTRATION_MESSAGE}


@router.post("/login")
def login(data: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    require_session_security()
    require_trusted_origin(request, require_json=True)
    record_auth_attempt(
        db, scope="ACCOUNT", action="LOGIN", identifier=data.email, request=request
    )
    record_auth_attempt(
        db,
        scope="NETWORK",
        action="LOGIN",
        identifier=client_network_identifier(request),
        request=request,
    )
    # Serialize password verification/session issuance with recovery so an old
    # password cannot establish a session while reset revocation is committing.
    user = db.query(User).filter(User.email == data.email).with_for_update().first()
    if user is None or not verify_password(data.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account is deactivated")

    try:
        challenge = begin_password_login(db, user=user)
        if challenge is not None:
            db.commit()
            clear_session_cookies(response)
            set_mfa_challenge_cookies(
                response, challenge.raw_token, challenge.csrf_token
            )
            response.status_code = status.HTTP_202_ACCEPTED
            return {
                "mfa_required": True,
                "expires_in": 5 * 60,
                "csrf_token": challenge.csrf_token,
            }

        user.last_login = datetime.now(UTC)
        db.add(AdminActivityLog(admin_user_id=user.id if user.role == Role.ADMIN else None, action="login", resource="auth", detail=f"user:{user.id}"))
        issued = issue_session(db, user)
        result = token_response(db, user, issued.access_token)
        db.commit()
    except MfaLoginError as error:
        db.commit() if error.commit else db.rollback()
        failure = JSONResponse(
            status_code=error.status_code,
            content={"detail": error.detail},
        )
        if error.clear_cookie:
            clear_mfa_challenge_cookies(failure)
        return failure
    except Exception:
        db.rollback()
        raise
    clear_mfa_challenge_cookies(response)
    set_session_cookies(response, issued.refresh_token, issued.csrf_token)
    return result


@router.post("/mfa/verify")
def verify_mfa_login(
    data: MfaLoginVerificationRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    require_session_security()
    require_trusted_origin(request, require_json=True)
    raw_token = request.cookies.get(mfa_challenge_cookie_name(), "")
    if not raw_token:
        failure = JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={"detail": GENERIC_MFA_LOGIN_FAILURE},
        )
        clear_mfa_challenge_cookies(failure)
        return failure
    validate_mfa_challenge_csrf(request, raw_token)

    record_auth_attempt(
        db,
        scope="NETWORK",
        action="MFA",
        identifier=client_network_identifier(request),
        request=request,
    )
    identity = find_login_challenge_identity(db, raw_token)
    if identity is not None:
        challenge_id, user_id = identity
        record_auth_attempt(
            db, scope="ACCOUNT", action="MFA", identifier=str(user_id), request=request
        )
        record_auth_attempt(
            db, scope="CHALLENGE", action="MFA", identifier=str(challenge_id), request=request
        )
    else:
        record_auth_attempt(
            db,
            scope="CHALLENGE",
            action="MFA",
            identifier=challenge_bucket_identifier(raw_token),
            request=request,
        )

    try:
        completed = verify_login_challenge(
            db,
            raw_token=raw_token,
            totp_code=_secret(data.totp_code),
            recovery_code=_secret(data.recovery_code),
        )
        user = db.get(User, completed.user_id)
        if user is None:
            raise MfaLoginError(commit=False, clear_cookie=True)
        db.add(
            AdminActivityLog(
                admin_user_id=user.id if user.role == Role.ADMIN else None,
                action="login",
                resource="auth",
                detail=f"user:{user.id}",
            )
        )
        result = token_response(
            db, user, completed.issued_session.access_token
        )
        db.commit()
    except MfaLoginError as error:
        db.commit() if error.commit else db.rollback()
        failure = JSONResponse(
            status_code=error.status_code,
            content={"detail": error.detail},
        )
        if error.clear_cookie:
            clear_mfa_challenge_cookies(failure)
        return failure
    except Exception:
        db.rollback()
        raise

    clear_mfa_challenge_cookies(response)
    set_session_cookies(
        response,
        completed.issued_session.refresh_token,
        completed.issued_session.csrf_token,
    )
    return result


@router.post("/mfa/recovery", status_code=status.HTTP_202_ACCEPTED)
def begin_mfa_lost_factor_recovery(
    data: MfaLostFactorRecoveryStartRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    require_session_security()
    require_trusted_origin(request, require_json=True)
    record_auth_attempt(
        db, scope="ACCOUNT", action="RECOVERY", identifier=data.email
    )
    record_auth_attempt(
        db,
        scope="NETWORK",
        action="RECOVERY",
        identifier=client_network_identifier(request),
    )
    try:
        issued = begin_lost_factor_recovery(
            db,
            email=data.email,
            password=data.current_password.get_secret_value(),
            recovery_code=data.recovery_code.get_secret_value(),
        )
        csrf_token = challenge_csrf_token_for(issued.raw_token)
        result = {
            "recovery_required": True,
            "expires_at": issued.expires_at,
            "csrf_token": csrf_token,
            "secret": issued.secret,
            "provisioning_uri": issued.provisioning_uri,
        }
        db.commit()
    except MfaLostFactorRecoveryError as error:
        db.commit() if error.commit else db.rollback()
        failure = JSONResponse(
            status_code=error.status_code,
            content={"detail": error.detail},
        )
        if error.clear_cookie:
            clear_mfa_challenge_cookies(failure)
        return failure
    except Exception:
        db.rollback()
        raise

    clear_session_cookies(response)
    set_mfa_challenge_cookies(response, issued.raw_token, csrf_token)
    return result


@router.post("/mfa/recovery/confirm")
def confirm_mfa_lost_factor_recovery(
    data: MfaLostFactorRecoveryConfirmRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    require_session_security()
    require_trusted_origin(request, require_json=True)
    raw_token = request.cookies.get(mfa_challenge_cookie_name(), "")
    if not raw_token:
        failure = JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={"detail": GENERIC_MFA_RECOVERY_FAILURE},
        )
        clear_mfa_challenge_cookies(failure)
        clear_session_cookies(failure)
        return failure
    validate_mfa_challenge_csrf(request, raw_token)

    record_auth_attempt(
        db,
        scope="NETWORK",
        action="MFA",
        identifier=client_network_identifier(request),
    )
    identity = find_recovery_challenge_identity(db, raw_token)
    if identity is not None:
        challenge_id, user_id = identity
        record_auth_attempt(
            db, scope="ACCOUNT", action="MFA", identifier=str(user_id)
        )
        record_auth_attempt(
            db, scope="CHALLENGE", action="MFA", identifier=str(challenge_id)
        )
    else:
        record_auth_attempt(
            db,
            scope="CHALLENGE",
            action="MFA",
            identifier=challenge_bucket_identifier(raw_token),
        )

    try:
        completed = confirm_lost_factor_recovery(
            db,
            raw_token=raw_token,
            totp_code=data.totp_code.get_secret_value(),
        )
        result = {
            "recovery_codes": list(completed.recovery_codes),
            "fresh_authentication_required": True,
        }
        db.commit()
    except MfaLostFactorRecoveryError as error:
        db.commit() if error.commit else db.rollback()
        failure = JSONResponse(
            status_code=error.status_code,
            content={"detail": error.detail},
        )
        if error.clear_cookie:
            clear_mfa_challenge_cookies(failure)
            clear_session_cookies(failure)
        return failure
    except Exception:
        db.rollback()
        raise

    clear_mfa_challenge_cookies(response)
    clear_session_cookies(response)
    return result


@router.post("/mfa/bootstrap", status_code=status.HTTP_202_ACCEPTED)
def begin_administrator_mfa_bootstrap(
    data: AdministratorMfaBootstrapStartRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """Redeem an offline-issued credential only for restricted TOTP enrollment."""
    require_session_security()
    require_trusted_origin(request, require_json=True)
    raw_credential = data.credential.get_secret_value()
    record_auth_attempt(
        db,
        scope="NETWORK",
        action="MFA",
        identifier=client_network_identifier(request),
    )
    identity = find_bootstrap_credential_identity(db, raw_credential)
    if identity is not None:
        _, user_id = identity
        record_auth_attempt(
            db, scope="ACCOUNT", action="MFA", identifier=str(user_id)
        )
    else:
        record_auth_attempt(
            db,
            scope="CHALLENGE",
            action="MFA",
            identifier=bootstrap_bucket_identifier(raw_credential),
        )
    try:
        issued = begin_administrator_bootstrap_enrollment(
            db,
            raw_credential=raw_credential,
        )
        csrf_token = challenge_csrf_token_for(raw_credential)
        result = {
            "bootstrap_required": True,
            "expires_at": issued.expires_at,
            "csrf_token": csrf_token,
            "secret": issued.secret,
            "provisioning_uri": issued.provisioning_uri,
        }
        db.commit()
    except AdministratorMfaBootstrapError as error:
        db.commit() if error.commit else db.rollback()
        failure = JSONResponse(
            status_code=error.status_code,
            content={"detail": error.detail},
        )
        if error.clear_cookie:
            clear_mfa_challenge_cookies(failure)
            clear_session_cookies(failure)
        return failure
    except Exception:
        db.rollback()
        raise

    clear_session_cookies(response)
    set_mfa_challenge_cookies(response, raw_credential, csrf_token)
    return result


@router.post("/mfa/bootstrap/confirm")
def confirm_administrator_mfa_bootstrap(
    data: AdministratorMfaBootstrapConfirmRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """Confirm the pending initial factor without creating authentication."""
    require_session_security()
    require_trusted_origin(request, require_json=True)
    raw_credential = request.cookies.get(mfa_challenge_cookie_name(), "")
    if not raw_credential:
        failure = JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={"detail": GENERIC_ADMIN_BOOTSTRAP_FAILURE},
        )
        clear_mfa_challenge_cookies(failure)
        clear_session_cookies(failure)
        return failure
    validate_mfa_challenge_csrf(request, raw_credential)
    record_auth_attempt(
        db,
        scope="NETWORK",
        action="MFA",
        identifier=client_network_identifier(request),
    )
    identity = find_bootstrap_credential_identity(db, raw_credential)
    if identity is not None:
        credential_id, user_id = identity
        record_auth_attempt(
            db, scope="ACCOUNT", action="MFA", identifier=str(user_id)
        )
        record_auth_attempt(
            db, scope="CHALLENGE", action="MFA", identifier=str(credential_id)
        )
    else:
        record_auth_attempt(
            db,
            scope="CHALLENGE",
            action="MFA",
            identifier=bootstrap_bucket_identifier(raw_credential),
        )
    try:
        completed = confirm_administrator_bootstrap_enrollment(
            db,
            raw_credential=raw_credential,
            totp_code=data.totp_code.get_secret_value(),
        )
        result = {
            "recovery_codes": list(completed.recovery_codes),
            "fresh_authentication_required": True,
        }
        db.commit()
    except AdministratorMfaBootstrapError as error:
        db.commit() if error.commit else db.rollback()
        failure = JSONResponse(
            status_code=error.status_code,
            content={"detail": error.detail},
        )
        if error.clear_cookie:
            clear_mfa_challenge_cookies(failure)
            clear_session_cookies(failure)
        return failure
    except Exception:
        db.rollback()
        raise

    clear_mfa_challenge_cookies(response)
    clear_session_cookies(response)
    return result


@router.post("/refresh")
def refresh(request: Request, response: Response, db: Session = Depends(get_db)):
    require_session_security()
    require_trusted_origin(request)
    raw_token = request.cookies.get(refresh_cookie_name(), "")
    record_auth_attempt(
        db,
        scope="NETWORK",
        action="REFRESH",
        identifier=client_network_identifier(request),
        request=request,
    )
    if not raw_token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Refresh credential is invalid")
    session = find_session_by_refresh(db, raw_token)
    if session is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Refresh credential is invalid")
    record_auth_attempt(
        db, scope="SESSION", action="REFRESH", identifier=session.id, request=request
    )
    try:
        issued = rotate_refresh_session(db, raw_token=raw_token, request=request)
        user = db.get(User, session.user_id)
        if user is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Refresh credential is invalid")
        result = token_response(db, user, issued.access_token)
        db.commit()
    except RefreshReuseDetected:
        db.commit()
        failure = JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={"detail": "Refresh credential is invalid"},
        )
        clear_session_cookies(failure)
        return failure
    except Exception:
        db.rollback()
        raise
    set_session_cookies(response, issued.refresh_token, issued.csrf_token)
    return result


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response, db: Session = Depends(get_db)) -> Response:
    require_session_security()
    require_trusted_origin(request)
    raw_token = request.cookies.get(refresh_cookie_name(), "")
    session = csrf_session_for_refresh(db, raw_token)
    validate_csrf(request, session.id)
    db.query(User).filter(User.id == session.user_id).with_for_update().one()
    locked = db.query(AuthenticationSession).filter(
        AuthenticationSession.id == session.id
    ).with_for_update().one()
    if locked.revoked_at is None:
        locked.revoked_at = datetime.now(UTC)
    db.commit()
    clear_session_cookies(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.post("/logout-all", status_code=status.HTTP_204_NO_CONTENT)
def logout_all(
    request: Request,
    response: Response,
    current_user: User = Depends(require_recent_totp_step_up),
    db: Session = Depends(get_db),
) -> Response:
    require_trusted_origin(request)
    raw_token = request.cookies.get(refresh_cookie_name(), "")
    session = csrf_session_for_refresh(db, raw_token)
    if session.user_id != current_user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "CSRF validation failed")
    validate_csrf(request, session.id)
    user = db.query(User).filter(User.id == current_user.id).with_for_update().one()
    revoke_all_user_sessions(db, user)
    db.commit()
    clear_session_cookies(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.post("/mfa/step-up", status_code=status.HTTP_202_ACCEPTED)
def begin_mfa_step_up(
    _: MfaStepUpStartRequest,
    request: Request,
    response: Response,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_trusted_origin(request, require_json=True)
    _record_mfa_attempts(db, request, user_id=user.id)
    try:
        challenge = begin_step_up_challenge(
            db, request, user_id=user.id
        )
        csrf_token = challenge_csrf_token_for(challenge.raw_token)
        db.commit()
    except MfaStepUpError as error:
        db.commit() if error.commit else db.rollback()
        failure = JSONResponse(
            status_code=error.status_code,
            content={"detail": error.detail},
        )
        if error.clear_cookie:
            clear_mfa_challenge_cookies(failure)
        return failure
    except Exception:
        db.rollback()
        raise
    set_mfa_challenge_cookies(response, challenge.raw_token, csrf_token)
    return {
        "expires_in": 5 * 60,
        "csrf_token": csrf_token,
    }


@router.post("/mfa/step-up/verify", status_code=status.HTTP_204_NO_CONTENT)
def verify_mfa_step_up(
    data: MfaStepUpVerificationRequest,
    request: Request,
    response: Response,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    require_trusted_origin(request, require_json=True)
    raw_token = request.cookies.get(mfa_challenge_cookie_name(), "")
    if not raw_token:
        failure = JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={"detail": GENERIC_STEP_UP_FAILURE},
        )
        clear_mfa_challenge_cookies(failure)
        return failure
    validate_mfa_challenge_csrf(request, raw_token)
    identity = find_step_up_challenge_identity(db, raw_token)
    _record_mfa_attempts(
        db,
        request,
        user_id=user.id,
        challenge=(str(identity[0]) if identity is not None else challenge_bucket_identifier(raw_token)),
    )
    try:
        verify_step_up_challenge(
            db,
            request,
            user_id=user.id,
            raw_token=raw_token,
            totp_code=data.totp_code.get_secret_value(),
        )
        db.commit()
    except MfaStepUpError as error:
        db.commit() if error.commit else db.rollback()
        failure = JSONResponse(
            status_code=error.status_code,
            content={"detail": error.detail},
        )
        if error.clear_cookie:
            clear_mfa_challenge_cookies(failure)
        return failure
    except Exception:
        db.rollback()
        raise
    clear_mfa_challenge_cookies(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/csrf")
def csrf(request: Request, response: Response, db: Session = Depends(get_db)):
    require_session_security()
    require_trusted_origin(request)
    raw_token = request.cookies.get(refresh_cookie_name(), "")
    session = csrf_session_for_refresh(db, raw_token)
    token = csrf_token_for(session.id)
    set_session_cookies(response, raw_token, token)
    return {"csrf_token": token}


@router.post("/forgot-password", status_code=status.HTTP_202_ACCEPTED)
def forgot_password(
    data: ForgotPasswordRequest,
    background_tasks: BackgroundTasks,
    request: Request,
):
    require_session_security()
    require_trusted_origin(request, require_json=True)
    # Public recovery deliberately does not resolve the request-scoped database
    # dependency. Throttling still uses durable PostgreSQL state, but through a
    # short-lived endpoint-owned session that is closed before the background
    # delivery task starts.
    db = SessionLocal()
    try:
        record_auth_attempt(db, scope="ACCOUNT", action="RECOVERY", identifier=data.email)
        record_auth_attempt(
            db,
            scope="NETWORK",
            action="RECOVERY",
            identifier=client_network_identifier(request),
        )
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
    # Starlette runs this task only after the response body has been sent. The
    # task accepts no request-scoped session or account-derived state.
    background_tasks.add_task(process_public_password_recovery, data.email)
    return {"message": GENERIC_RECOVERY_MESSAGE}


@router.post(
    "/request-email-verification",
    status_code=status.HTTP_202_ACCEPTED,
)
def request_email_verification(
    data: EmailVerificationIssuanceRequest,
    background_tasks: BackgroundTasks,
    request: Request,
):
    require_session_security()
    require_trusted_origin(request, require_json=True)
    background_tasks.add_task(process_public_email_verification_request, data.email)
    return {"message": GENERIC_VERIFICATION_REQUEST_MESSAGE}


@router.post(
    "/resend-email-verification",
    status_code=status.HTTP_202_ACCEPTED,
)
def resend_email_verification(
    background_tasks: BackgroundTasks,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_trusted_origin(request)
    raw_token = request.cookies.get(refresh_cookie_name(), "")
    session = csrf_session_for_refresh(db, raw_token)
    if session.user_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "CSRF validation failed")
    validate_csrf(request, session.id)
    # No caller-supplied identity is accepted on the authenticated path.
    background_tasks.add_task(process_public_email_verification_request, user.email)
    return {"message": GENERIC_VERIFICATION_REQUEST_MESSAGE}


@router.get("/email-verification-status")
def email_verification_status(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    verified = _primary_email_verified(db, user.id)
    return {
        "email_verified": verified,
        "verification_required": not verified,
        "enforcement_active": email_verification_enforcement_ready(),
    }


def require_verified_email(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> User:
    """Reusable gate for features explicitly approved as verification-only."""
    if not email_verification_enforcement_ready():
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Email verification enforcement is unavailable.",
        )
    if not _primary_email_verified(db, user.id):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Email verification is required.",
        )
    return user


@router.post("/reset-password")
def reset_password(data: PasswordResetRequest, request: Request, db: Session = Depends(get_db)):
    require_session_security()
    require_trusted_origin(request, require_json=True)
    if data.password != data.confirm_password:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Passwords do not match")
    validate_password(data.password)
    now = datetime.now(UTC)
    reset_token_hash = token_digest(data.token)
    token_identity = db.query(
        PasswordResetToken.id, PasswordResetToken.user_id
    ).filter(
        PasswordResetToken.token_hash == reset_token_hash,
        PasswordResetToken.used_at.is_(None),
    ).first()
    if token_identity is None:
        logger.info("Expired or invalid password reset token")
        db.rollback()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Reset token is invalid or expired")

    # All issuance, login, refresh and redemption paths acquire the user lock
    # first. The token is then re-read under lock to close the initial lookup's
    # time-of-check/time-of-use window without reversing the lock order.
    user = db.query(User).filter(User.id == token_identity.user_id).with_for_update().one()
    reset_token = db.query(PasswordResetToken).filter(
        PasswordResetToken.id == token_identity.id,
        PasswordResetToken.token_hash == reset_token_hash,
        PasswordResetToken.used_at.is_(None),
    ).with_for_update().first()
    if reset_token is None or is_expired(reset_token.expires_at):
        logger.info("Expired or invalid password reset token")
        db.rollback()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Reset token is invalid or expired")
    if not user.is_active:
        db.rollback()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Reset token is invalid or expired")
    reset_token.used_at = now
    user.password_hash = hash_password(data.password)
    revoke_refresh_sessions(db, user.id, now=now)
    db.commit()
    logger.info("Password reset successful")
    return {"message": "Password updated. Please sign in."}


@router.post("/verify-email")
def verify_email(data: EmailVerificationRequest, request: Request, db: Session = Depends(get_db)):
    require_session_security()
    require_trusted_origin(request, require_json=True)
    try:
        consume_email_verification_challenge(db, data.token.get_secret_value())
        db.commit()
    except VerificationChallengeError:
        db.rollback()
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            GENERIC_VERIFICATION_FAILURE,
        ) from None
    except Exception:
        db.rollback()
        raise
    return {"message": "Email verified."}


@router.get("/me")
def me(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return user_data(db, user)


@router.get("/mfa")
def get_mfa_status(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return mfa_status(db, user_id=user.id)
    except MfaOperationError as error:
        _raise_mfa_error(db, error)


@router.post("/mfa/enrollment", status_code=status.HTTP_201_CREATED)
def begin_mfa_enrollment(
    data: MfaEnrollmentStartRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_trusted_origin(request, require_json=True)
    _record_mfa_attempts(db, request, user_id=user.id)
    require_totp_for_factor_change(db, request, user_id=user.id)
    try:
        pending = start_totp_enrollment(
            db,
            user_id=user.id,
            password=data.current_password.get_secret_value(),
            totp_code=_secret(data.totp_code),
            recovery_code=_secret(data.recovery_code),
        )
        result = {
            "factor_id": pending.factor_id,
            "expires_at": pending.expires_at,
            "secret": pending.secret,
            "provisioning_uri": pending.provisioning_uri,
        }
        db.commit()
        return result
    except MfaOperationError as error:
        _raise_mfa_error(db, error)
    except Exception:
        db.rollback()
        raise


@router.post("/mfa/enrollment/confirm")
def confirm_mfa_enrollment(
    data: MfaEnrollmentConfirmRequest,
    request: Request,
    response: Response,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_trusted_origin(request, require_json=True)
    _record_mfa_attempts(
        db, request, user_id=user.id, challenge="enrollment-confirmation"
    )
    require_totp_for_factor_change(db, request, user_id=user.id)
    try:
        issued = confirm_totp_enrollment(
            db,
            user_id=user.id,
            code=data.code.get_secret_value(),
        )
        result = {"recovery_codes": list(issued.codes)}
        db.commit()
        clear_session_cookies(response)
        return result
    except MfaOperationError as error:
        _raise_mfa_error(db, error)
    except Exception:
        db.rollback()
        raise


@router.post("/mfa/recovery-codes/replace")
def replace_mfa_recovery_codes(
    data: MfaFactorChangeRequest,
    request: Request,
    response: Response,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_trusted_origin(request, require_json=True)
    _record_mfa_attempts(
        db, request, user_id=user.id, challenge="recovery-code-replacement"
    )
    require_totp_for_factor_change(db, request, user_id=user.id)
    try:
        issued = replace_recovery_codes(
            db,
            user_id=user.id,
            password=data.current_password.get_secret_value(),
            totp_code=_secret(data.totp_code),
            recovery_code=_secret(data.recovery_code),
        )
        result = {"recovery_codes": list(issued.codes)}
        db.commit()
        clear_session_cookies(response)
        return result
    except MfaOperationError as error:
        _raise_mfa_error(db, error)
    except Exception:
        db.rollback()
        raise


@router.delete("/mfa", status_code=status.HTTP_204_NO_CONTENT)
def remove_mfa(
    data: MfaFactorChangeRequest,
    request: Request,
    response: Response,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    require_trusted_origin(request, require_json=True)
    _record_mfa_attempts(db, request, user_id=user.id, challenge="factor-removal")
    require_totp_for_factor_change(db, request, user_id=user.id)
    try:
        remove_totp_factor(
            db,
            user_id=user.id,
            password=data.current_password.get_secret_value(),
            totp_code=_secret(data.totp_code),
            recovery_code=_secret(data.recovery_code),
        )
        db.commit()
        clear_session_cookies(response)
        response.status_code = status.HTTP_204_NO_CONTENT
        return response
    except MfaOperationError as error:
        _raise_mfa_error(db, error)
    except Exception:
        db.rollback()
        raise
