"""Tenant-scoped persistence helpers for R10.4 recruitment."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.orm import Session

from app.models.employer_job import (
    EmployerJobSubmission,
    EmployerRecruitmentCase,
    EmployerRecruitmentEvent,
    EmployerRecruitmentIdempotency,
)


class EmployerRecruitmentRepository:
    @staticmethod
    def case_for_update(
        db: Session, *, organization_id: int, submission_id: int
    ) -> EmployerRecruitmentCase | None:
        return (
            db.query(EmployerRecruitmentCase)
            .filter(
                EmployerRecruitmentCase.organization_id == organization_id,
                EmployerRecruitmentCase.submission_id == submission_id,
            )
            .populate_existing()
            .with_for_update()
            .one_or_none()
        )

    @staticmethod
    def owned_case(
        db: Session, *, candidate_user_id: int, submission_public_id: UUID
    ) -> tuple[EmployerRecruitmentCase, EmployerJobSubmission] | None:
        return (
            db.query(EmployerRecruitmentCase, EmployerJobSubmission)
            .join(
                EmployerJobSubmission,
                EmployerJobSubmission.id == EmployerRecruitmentCase.submission_id,
            )
            .filter(
                EmployerJobSubmission.public_id == submission_public_id,
                EmployerJobSubmission.candidate_user_id == candidate_user_id,
                EmployerRecruitmentCase.candidate_user_id == candidate_user_id,
            )
            .one_or_none()
        )

    @staticmethod
    def events(
        db: Session, *, case_id: int
    ) -> list[EmployerRecruitmentEvent]:
        return (
            db.query(EmployerRecruitmentEvent)
            .filter(EmployerRecruitmentEvent.case_id == case_id)
            .order_by(EmployerRecruitmentEvent.to_version)
            .all()
        )

    @staticmethod
    def idempotency_for_update(
        db: Session,
        *,
        organization_id: int,
        actor_user_id: int,
        operation: str,
        idempotency_key: str,
    ) -> EmployerRecruitmentIdempotency | None:
        return (
            db.query(EmployerRecruitmentIdempotency)
            .filter(
                EmployerRecruitmentIdempotency.organization_id == organization_id,
                EmployerRecruitmentIdempotency.actor_user_id == actor_user_id,
                EmployerRecruitmentIdempotency.operation == operation,
                EmployerRecruitmentIdempotency.idempotency_key == idempotency_key,
            )
            .with_for_update()
            .one_or_none()
        )
