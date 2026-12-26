from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.database import get_db
from app.models.r13 import R13PrivacyArtifact
from app.models.user import Role, User
from app.schemas.privacy import PrivacyReceiptRead, PrivacyRequestCreate, PrivacyRequestRead
from app.services.mfa_step_up_service import require_recent_totp_context
from app.services.privacy_service import (
    create_request,
    get_request,
    list_requests,
    receipt,
)
from app.core.config import settings
from app.storage import create_resume_storage
import hashlib


router = APIRouter(prefix="/privacy", tags=["Privacy"])


def _candidate_current_user(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> User:
    if current_user.role != Role.USER:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Candidate privacy access required")
    return require_recent_totp_context(
        db,
        request,
        expected_user_id=current_user.id,
    ).user


def _read_candidate(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role != Role.USER:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Candidate privacy access required")
    return current_user


@router.post("/requests", response_model=PrivacyRequestRead, status_code=status.HTTP_201_CREATED)
def request_privacy_operation(
    payload: PrivacyRequestCreate,
    user: User = Depends(_candidate_current_user),
    db: Session = Depends(get_db),
):
    result = create_request(db, user_id=user.id, payload=payload)
    db.commit()
    return result


@router.get("/requests", response_model=list[PrivacyRequestRead])
def read_privacy_requests(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0, le=10000),
    user: User = Depends(_read_candidate),
    db: Session = Depends(get_db),
):
    return list_requests(db, user_id=user.id, limit=limit, offset=offset)


@router.get("/requests/{public_id}", response_model=PrivacyRequestRead)
def read_privacy_request(
    public_id: UUID,
    user: User = Depends(_read_candidate),
    db: Session = Depends(get_db),
):
    return get_request(db, user_id=user.id, public_id=public_id)


@router.get("/requests/{public_id}/receipt", response_model=PrivacyReceiptRead)
def read_privacy_receipt(
    public_id: UUID,
    user: User = Depends(_read_candidate),
    db: Session = Depends(get_db),
):
    return receipt(db, user_id=user.id, public_id=public_id)


@router.get("/artifacts/{public_id}/download")
def download_privacy_artifact(
    public_id: UUID,
    request: Request,
    user: User = Depends(_candidate_current_user),
    db: Session = Depends(get_db),
):
    artifact = (
        db.query(R13PrivacyArtifact)
        .filter(
            R13PrivacyArtifact.public_id == public_id,
            R13PrivacyArtifact.subject_user_id == user.id,
            R13PrivacyArtifact.state == "READY",
        )
        .one_or_none()
    )
    if artifact is None or artifact.expires_at <= datetime.now(UTC):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Privacy export is unavailable")
    storage = create_resume_storage(settings)
    try:
        with storage.open(artifact.storage_key) as source:
            content = source.read(artifact.byte_size + 1)
    except Exception:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Privacy export is unavailable") from None
    if len(content) != artifact.byte_size or hashlib.sha256(content).hexdigest() != artifact.content_digest:
        raise HTTPException(status.HTTP_409_CONFLICT, "Privacy export integrity check failed")
    return Response(
        content=content,
        media_type="application/json",
        headers={
            "Cache-Control": "no-store",
            "Content-Disposition": 'attachment; filename="privacy-export.json"',
            "X-Content-Digest": artifact.content_digest,
        },
    )

