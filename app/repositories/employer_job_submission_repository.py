from __future__ import annotations

from uuid import UUID

from sqlalchemy.orm import Session

from app.models.employer_job import (
    EmployerJobSubmission,
    EmployerJobSubmissionDisclosure,
    EmployerJobSubmissionEvent,
    EmployerJobSubmissionIdempotency,
)


class EmployerJobSubmissionRepository:
    @staticmethod
    def owned_submissions(
        db: Session, *, candidate_user_id: int
    ) -> list[EmployerJobSubmission]:
        return (
            db.query(EmployerJobSubmission)
            .filter_by(candidate_user_id=candidate_user_id)
            .order_by(EmployerJobSubmission.created_at.desc())
            .all()
        )

    @staticmethod
    def submission_for_update(
        db: Session,
        *,
        organization_id: int,
        publication_id: int,
        candidate_user_id: int,
    ) -> EmployerJobSubmission | None:
        return (
            db.query(EmployerJobSubmission)
            .filter_by(
                organization_id=organization_id,
                publication_id=publication_id,
                candidate_user_id=candidate_user_id,
            )
            .populate_existing()
            .with_for_update()
            .one_or_none()
        )

    @staticmethod
    def owned_public_submission_for_update(
        db: Session, *, public_id: UUID, candidate_user_id: int
    ) -> EmployerJobSubmission | None:
        return (
            db.query(EmployerJobSubmission)
            .filter_by(public_id=public_id, candidate_user_id=candidate_user_id)
            .populate_existing()
            .with_for_update()
            .one_or_none()
        )

    @staticmethod
    def owned_public_submission(
        db: Session, *, public_id: UUID, candidate_user_id: int
    ) -> EmployerJobSubmission | None:
        return (
            db.query(EmployerJobSubmission)
            .filter_by(public_id=public_id, candidate_user_id=candidate_user_id)
            .one_or_none()
        )

    @staticmethod
    def disclosure(
        db: Session, *, submission_id: int
    ) -> EmployerJobSubmissionDisclosure | None:
        return (
            db.query(EmployerJobSubmissionDisclosure)
            .filter_by(submission_id=submission_id)
            .one_or_none()
        )

    @staticmethod
    def idempotency_for_update(
        db: Session,
        *,
        organization_id: int,
        candidate_user_id: int,
        operation: str,
        idempotency_key: str,
    ) -> EmployerJobSubmissionIdempotency | None:
        return (
            db.query(EmployerJobSubmissionIdempotency)
            .filter_by(
                organization_id=organization_id,
                candidate_user_id=candidate_user_id,
                operation=operation,
                idempotency_key=idempotency_key,
            )
            .with_for_update()
            .one_or_none()
        )

    @staticmethod
    def event_for_version(
        db: Session, *, submission_id: int, version: int
    ) -> EmployerJobSubmissionEvent:
        return (
            db.query(EmployerJobSubmissionEvent)
            .filter_by(submission_id=submission_id, to_version=version)
            .one()
        )
