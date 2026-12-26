from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.core.security import require_roles
from app.db.database import get_db
from app.models.user import Role, User
from app.schemas.employer_job import (
    CandidateJobSubmissionCreate,
    CandidateJobSubmissionReceipt,
    CandidateJobSubmissionWithdraw,
    CandidateRecruitmentStatusView,
    RecruitmentStageHistoryView,
)
from app.services.employer_job_submission_service import (
    SubmissionResult,
    candidate_submission_receipt,
    candidate_submission_receipts,
    submit_candidate,
    withdraw_candidate_submission,
)
from app.services.employer_recruitment_service import candidate_recruitment_status


router = APIRouter(prefix="/job-submissions", tags=["candidate-job-submissions"])


def _receipt(result: SubmissionResult) -> CandidateJobSubmissionReceipt:
    submission = result.submission
    return CandidateJobSubmissionReceipt(
        public_id=submission.public_id,
        job_id=submission.job_id,
        state=submission.status,
        state_version=submission.state_version,
        consent_policy_version=submission.consent_policy_version,
        consent_scopes=list(submission.consent_scopes),
        material_kind=submission.material_kind,
        consented_at=submission.consented_at,
        withdrawn_at=submission.withdrawn_at,
        disclosure_available=result.disclosure_available,
    )


@router.get("", response_model=list[CandidateJobSubmissionReceipt])
def list_candidate_job_submissions(
    actor: User = Depends(require_roles(Role.USER)),
    db: Session = Depends(get_db),
):
    return [_receipt(result) for result in candidate_submission_receipts(db, actor=actor)]


@router.post("", response_model=CandidateJobSubmissionReceipt)
def create_candidate_job_submission(
    payload: CandidateJobSubmissionCreate,
    response: Response,
    actor: User = Depends(require_roles(Role.USER)),
    db: Session = Depends(get_db),
):
    result = submit_candidate(
        db,
        actor=actor,
        publication_public_id=payload.publication_id,
        consent_policy_version=payload.consent_policy_version,
        consent_scopes=payload.consent_scopes,
        material_kind=payload.material_kind,
        resume_history_id=payload.resume_history_id,
        candidate_application_id=payload.candidate_application_id,
        idempotency_key=payload.idempotency_key,
    )
    db.commit()
    response.status_code = (
        status.HTTP_201_CREATED if result.created else status.HTTP_200_OK
    )
    return _receipt(result)


@router.get("/{submission_id}", response_model=CandidateJobSubmissionReceipt)
def get_candidate_job_submission(
    submission_id: UUID,
    actor: User = Depends(require_roles(Role.USER)),
    db: Session = Depends(get_db),
):
    return _receipt(
        candidate_submission_receipt(
            db, actor=actor, submission_public_id=submission_id
        )
    )


@router.get(
    "/{submission_id}/recruitment-status",
    response_model=CandidateRecruitmentStatusView,
)
def get_candidate_recruitment_status(
    submission_id: UUID,
    actor: User = Depends(require_roles(Role.USER)),
    db: Session = Depends(get_db),
):
    result = candidate_recruitment_status(
        db, actor=actor, submission_public_id=submission_id
    )
    return CandidateRecruitmentStatusView(
        submission_public_id=result.submission_public_id,
        job_title=result.job_title,
        submission_state=result.submission_state,
        withdrawn_at=result.withdrawn_at,
        stage=result.stage,
        stage_version=result.stage_version,
        interview_at=result.interview_at,
        interview_url=result.interview_url,
        history=[
            RecruitmentStageHistoryView(stage=stage, occurred_at=occurred_at)
            for stage, occurred_at in result.history
        ],
    )


@router.post(
    "/{submission_id}/withdraw", response_model=CandidateJobSubmissionReceipt
)
def withdraw_candidate_job_submission(
    submission_id: UUID,
    payload: CandidateJobSubmissionWithdraw,
    actor: User = Depends(require_roles(Role.USER)),
    db: Session = Depends(get_db),
):
    result = withdraw_candidate_submission(
        db,
        actor=actor,
        submission_public_id=submission_id,
        expected_state_version=payload.expected_state_version,
        idempotency_key=payload.idempotency_key,
    )
    db.commit()
    return _receipt(result)
