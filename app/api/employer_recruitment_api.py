"""R10.4 tenant recruitment routes; backend authorization is authoritative."""

from __future__ import annotations

from uuid import UUID
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.security import require_roles
from app.core.config import settings
from app.db.database import get_db
from app.models.user import Role, User
from app.schemas.employer_job import (
    EmployerApplicantPage,
    EmployerApplicantView,
    EmployerRecruitmentTransition,
    EmployerRecruitmentTransitionView,
)
from app.services.employer_recruitment_service import (
    applicant_detail,
    authorize_resume_access,
    list_applicants,
    transition_case,
)
from app.services.resume_file_service import (
    ResumeStoragePathError,
    open_legacy_resume_for_read,
)
from app.storage import ResumeStorageError, create_resume_storage


router = APIRouter(
    prefix="/organizations/{organization_id}/recruitment",
    tags=["employer-recruitment"],
)


def _view(item) -> EmployerApplicantView:
    values = dict(item.__dict__)
    values.pop("case_cursor", None)
    # The service keeps history as a compact tuple sequence internally.  The
    # public response contract is an explicit object allowlist; normalize the
    # tuples before Pydantic validation so detail responses cannot fail after
    # the access-evidence transaction has been flushed.
    values["history"] = [
        {"stage": stage, "occurred_at": occurred_at}
        for stage, occurred_at in values.get("history", ())
    ]
    return EmployerApplicantView(**values)


@router.get("/applicants", response_model=EmployerApplicantPage)
def employer_applicants(
    organization_id: UUID,
    request: Request,
    after_case_id: int | None = Query(default=None, ge=1),
    page_size: int = Query(default=25, ge=1, le=50),
    actor: User = Depends(require_roles(Role.USER)),
    db: Session = Depends(get_db),
):
    page = list_applicants(
        db,
        request=request,
        actor=actor,
        organization_public_id=organization_id,
        after_case_id=after_case_id,
        page_size=page_size,
    )
    # Access evidence must commit before allowlisted content is released.
    db.commit()
    return EmployerApplicantPage(
        items=[_view(item) for item in page.items],
        next_after_case_id=page.next_after_case_id,
    )


@router.get("/applicants/{submission_id}", response_model=EmployerApplicantView)
def employer_applicant_detail(
    organization_id: UUID,
    submission_id: UUID,
    request: Request,
    actor: User = Depends(require_roles(Role.USER)),
    db: Session = Depends(get_db),
):
    item = applicant_detail(
        db,
        request=request,
        actor=actor,
        organization_public_id=organization_id,
        submission_public_id=submission_id,
    )
    db.commit()
    return _view(item)


@router.get("/applicants/{submission_id}/resume")
def employer_applicant_resume(
    organization_id: UUID,
    submission_id: UUID,
    request: Request,
    actor: User = Depends(require_roles(Role.USER)),
    db: Session = Depends(get_db),
):
    release = authorize_resume_access(
        db,
        request=request,
        actor=actor,
        organization_public_id=organization_id,
        submission_public_id=submission_id,
    )
    # Commit the PII-free authorization ledger before opening any private bytes.
    db.commit()
    try:
        if release.storage_backend is None:
            stream = open_legacy_resume_for_read(
                Path(settings.RESUME_LOCAL_STORAGE_ROOT), release.storage_path
            )
        else:
            storage = create_resume_storage(settings)
            if not release.storage_key:
                raise ResumeStorageError("Resume storage identity is unavailable")
            metadata = storage.head(
                release.storage_key, version_id=release.storage_version_id
            )
            if metadata.sha256 != release.content_hash or (
                release.size_bytes is not None
                and metadata.size_bytes != release.size_bytes
            ):
                raise ResumeStorageError("Resume integrity check failed")
            stream = storage.open(
                release.storage_key, version_id=release.storage_version_id
            )
    except (ResumeStorageError, ResumeStoragePathError) as exc:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "Recruitment resource is unavailable"
        ) from exc
    return StreamingResponse(
        stream,
        media_type="application/pdf",
        headers={
            "Cache-Control": "no-store",
            "Content-Disposition": 'attachment; filename="candidate-resume.pdf"',
            "Referrer-Policy": "no-referrer",
        },
    )


@router.post(
    "/applicants/{submission_id}/transition",
    response_model=EmployerRecruitmentTransitionView,
)
def employer_recruitment_transition(
    organization_id: UUID,
    submission_id: UUID,
    payload: EmployerRecruitmentTransition,
    request: Request,
    actor: User = Depends(require_roles(Role.USER)),
    db: Session = Depends(get_db),
):
    result = transition_case(
        db,
        request=request,
        actor=actor,
        organization_public_id=organization_id,
        submission_public_id=submission_id,
        expected_stage=payload.expected_stage,
        expected_state_version=payload.expected_state_version,
        target_stage=payload.target_stage,
        interview_at=payload.interview_at,
        interview_url=payload.interview_url,
        idempotency_key=payload.idempotency_key,
    )
    db.commit()
    return EmployerRecruitmentTransitionView(
        stage=result.result_stage,
        stage_version=result.result_version,
        created=result.created,
    )
