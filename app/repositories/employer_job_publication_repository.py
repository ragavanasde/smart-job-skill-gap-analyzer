from __future__ import annotations

from uuid import UUID

from sqlalchemy.orm import Session

from app.models.employer_job import (
    EmployerJobDraft,
    EmployerJobDraftRevision,
    EmployerJobPublication,
    EmployerJobPublicationEvent,
    EmployerJobPublicationIdempotency,
)
from app.models.job import JobSource, JobSourceRecord


class EmployerJobPublicationRepository:
    @staticmethod
    def source_for_update(db: Session) -> JobSource | None:
        return (
            db.query(JobSource)
            .filter(JobSource.source_key == "employer_portal")
            .with_for_update()
            .one_or_none()
        )

    @staticmethod
    def publication_by_draft_for_update(
        db: Session, *, organization_id: int, draft_id: int
    ) -> EmployerJobPublication | None:
        return (
            db.query(EmployerJobPublication)
            .filter(
                EmployerJobPublication.organization_id == organization_id,
                EmployerJobPublication.draft_id == draft_id,
            )
            .populate_existing()
            .with_for_update()
            .one_or_none()
        )

    @staticmethod
    def publication_for_update(
        db: Session, *, organization_id: int, public_id: UUID
    ) -> EmployerJobPublication | None:
        return (
            db.query(EmployerJobPublication)
            .filter(
                EmployerJobPublication.organization_id == organization_id,
                EmployerJobPublication.public_id == public_id,
            )
            .populate_existing()
            .with_for_update()
            .one_or_none()
        )

    @staticmethod
    def current_revision(
        db: Session, *, draft: EmployerJobDraft
    ) -> EmployerJobDraftRevision:
        return (
            db.query(EmployerJobDraftRevision)
            .filter(
                EmployerJobDraftRevision.organization_id == draft.organization_id,
                EmployerJobDraftRevision.draft_id == draft.id,
                EmployerJobDraftRevision.version_number == draft.current_version,
            )
            .one()
        )

    @staticmethod
    def revision_by_id(db: Session, revision_id: int) -> EmployerJobDraftRevision:
        return db.query(EmployerJobDraftRevision).filter_by(id=revision_id).one()

    @staticmethod
    def source_record_for_update(
        db: Session, *, publication: EmployerJobPublication
    ) -> JobSourceRecord:
        return (
            db.query(JobSourceRecord)
            .join(JobSource, JobSource.id == JobSourceRecord.source_id)
            .filter(
                JobSource.source_key == "employer_portal",
                JobSourceRecord.job_id == publication.job_id,
            )
            .populate_existing()
            .with_for_update()
            .one()
        )

    @staticmethod
    def idempotency_for_update(
        db: Session,
        *,
        organization_id: int,
        actor_user_id: int,
        operation: str,
        idempotency_key: str,
    ) -> EmployerJobPublicationIdempotency | None:
        return (
            db.query(EmployerJobPublicationIdempotency)
            .filter(
                EmployerJobPublicationIdempotency.organization_id
                == organization_id,
                EmployerJobPublicationIdempotency.actor_user_id == actor_user_id,
                EmployerJobPublicationIdempotency.operation == operation,
                EmployerJobPublicationIdempotency.idempotency_key == idempotency_key,
            )
            .with_for_update()
            .one_or_none()
        )

    @staticmethod
    def event_for_version(
        db: Session, *, publication_id: int, version: int
    ) -> EmployerJobPublicationEvent:
        return (
            db.query(EmployerJobPublicationEvent)
            .filter(
                EmployerJobPublicationEvent.publication_id == publication_id,
                EmployerJobPublicationEvent.to_version == version,
            )
            .one()
        )

    @staticmethod
    def publications_for_organization_update(
        db: Session, *, organization_id: int
    ) -> list[EmployerJobPublication]:
        return (
            db.query(EmployerJobPublication)
            .filter(
                EmployerJobPublication.organization_id == organization_id,
                EmployerJobPublication.lifecycle_status == "PUBLISHED",
            )
            .order_by(EmployerJobPublication.id)
            .populate_existing()
            .with_for_update()
            .all()
        )

    @staticmethod
    def publications_for_organization(
        db: Session, *, organization_id: int
    ) -> list[EmployerJobPublication]:
        return (
            db.query(EmployerJobPublication)
            .filter(EmployerJobPublication.organization_id == organization_id)
            .order_by(EmployerJobPublication.created_at.desc())
            .all()
        )
