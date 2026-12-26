from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.database import get_db
from app.models.user import Role, User
from app.schemas.credential import (
    CredentialCorrection,
    CredentialCreate,
    CredentialLifecycleDecision,
    CredentialResubmission,
    CredentialReviewDecision,
    CredentialReviewRequest,
    CredentialWithdrawalRequest,
)
from app.services.credential_service import CredentialService
from app.services.mfa_step_up_service import lock_authentication_context, require_recent_totp_context


router = APIRouter(prefix="/credentials", tags=["Candidate Credentials"])
admin_router = APIRouter(prefix="/admin/credentials", tags=["Credential Review"])


def _candidate_mutation_user(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> User:
    if current_user.role != Role.USER:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Candidate credential access required")
    context = lock_authentication_context(
        db,
        request,
        expected_user_id=current_user.id,
        require_browser_csrf=True,
        lock_factor=False,
    )
    return context.user


def _credential_admin(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> User:
    context = require_recent_totp_context(
        db,
        request,
        expected_user_id=current_user.id,
        require_browser_csrf=True,
    )
    if context.user.role != Role.ADMIN:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions")
    return context.user


def _commit(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Credential mutation conflicts with current state") from None


@router.get("")
def list_credentials(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0, le=10000),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return CredentialService(db).list_owned(user.id, limit=limit, offset=offset)


@router.get("/{public_id}")
def get_credential(
    public_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return CredentialService(db).get_owned(user.id, public_id)


@router.post("", status_code=status.HTTP_201_CREATED)
def create_credential(
    payload: CredentialCreate,
    user: User = Depends(_candidate_mutation_user),
    db: Session = Depends(get_db),
):
    result = CredentialService(db).create(user.id, payload)
    _commit(db)
    return result


@router.patch("/{public_id}")
def correct_credential(
    public_id: UUID,
    payload: CredentialCorrection,
    user: User = Depends(_candidate_mutation_user),
    db: Session = Depends(get_db),
):
    result = CredentialService(db).correct(user.id, public_id, payload)
    _commit(db)
    return result


@router.post("/{public_id}/request-review")
def request_credential_review(
    public_id: UUID,
    payload: CredentialReviewRequest,
    user: User = Depends(_candidate_mutation_user),
    db: Session = Depends(get_db),
):
    result = CredentialService(db).request_review(user.id, public_id, payload)
    _commit(db)
    return result


@router.post("/{public_id}/withdraw")
def withdraw_credential(
    public_id: UUID,
    payload: CredentialWithdrawalRequest,
    user: User = Depends(_candidate_mutation_user),
    db: Session = Depends(get_db),
):
    result = CredentialService(db).withdraw(user.id, public_id, payload)
    _commit(db)
    return result


@router.post("/{public_id}/resubmit", status_code=status.HTTP_201_CREATED)
def resubmit_credential(
    public_id: UUID,
    payload: CredentialResubmission,
    user: User = Depends(_candidate_mutation_user),
    db: Session = Depends(get_db),
):
    result = CredentialService(db).resubmit(user.id, public_id, payload)
    _commit(db)
    return result


@admin_router.post("/{public_id}/review")
def review_credential(
    public_id: UUID,
    payload: CredentialReviewDecision,
    admin: User = Depends(_credential_admin),
    db: Session = Depends(get_db),
):
    result = CredentialService(db).review(admin.id, public_id, payload)
    _commit(db)
    return result


@admin_router.post("/{public_id}/lifecycle")
def transition_credential_lifecycle(
    public_id: UUID,
    payload: CredentialLifecycleDecision,
    admin: User = Depends(_credential_admin),
    db: Session = Depends(get_db),
):
    result = CredentialService(db).lifecycle(admin.id, public_id, payload)
    _commit(db)
    return result
