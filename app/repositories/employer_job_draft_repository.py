from __future__ import annotations

from uuid import UUID

from sqlalchemy.orm import Session

from app.models.employer_job import (
    EmployerJobDraft,
    EmployerJobDraftIdempotency,
    EmployerJobDraftRevision,
)


class EmployerJobDraftRepository:
    """Tenant-scoped persistence boundary for non-public employer drafts."""

    @staticmethod
    def idempotency_for_update(
        db: Session,
        *,
        organization_id: int,
        actor_user_id: int,
        operation: str,
        idempotency_key: str,
    ) -> EmployerJobDraftIdempotency | None:
        return (
            db.query(EmployerJobDraftIdempotency)
            .filter(
                EmployerJobDraftIdempotency.organization_id == organization_id,
                EmployerJobDraftIdempotency.actor_user_id == actor_user_id,
                EmployerJobDraftIdempotency.operation == operation,
                EmployerJobDraftIdempotency.idempotency_key == idempotency_key,
            )
            .with_for_update()
            .first()
        )

    @staticmethod
    def draft_for_update(
        db: Session,
        *,
        organization_id: int,
        public_id: UUID,
    ) -> EmployerJobDraft | None:
        return (
            db.query(EmployerJobDraft)
            .filter(
                EmployerJobDraft.organization_id == organization_id,
                EmployerJobDraft.public_id == public_id,
            )
            .with_for_update()
            .first()
        )

    @staticmethod
    def revision(
        db: Session, *, draft_id: int, version_number: int
    ) -> EmployerJobDraftRevision:
        return (
            db.query(EmployerJobDraftRevision)
            .filter(
                EmployerJobDraftRevision.draft_id == draft_id,
                EmployerJobDraftRevision.version_number == version_number,
            )
            .one()
        )

    @staticmethod
    def current_for_organization(
        db: Session, *, organization_id: int
    ) -> list[tuple[EmployerJobDraft, EmployerJobDraftRevision]]:
        return (
            db.query(EmployerJobDraft, EmployerJobDraftRevision)
            .join(
                EmployerJobDraftRevision,
                (EmployerJobDraftRevision.draft_id == EmployerJobDraft.id)
                & (
                    EmployerJobDraftRevision.version_number
                    == EmployerJobDraft.current_version
                ),
            )
            .filter(EmployerJobDraft.organization_id == organization_id)
            .order_by(EmployerJobDraft.updated_at.desc(), EmployerJobDraft.id.desc())
            .all()
        )

    @staticmethod
    def revisions_for_organization_draft(
        db: Session,
        *,
        organization_id: int,
        draft_public_id: UUID,
    ) -> list[EmployerJobDraftRevision] | None:
        draft = (
            db.query(EmployerJobDraft)
            .filter(
                EmployerJobDraft.organization_id == organization_id,
                EmployerJobDraft.public_id == draft_public_id,
            )
            .first()
        )
        if draft is None:
            return None
        return (
            db.query(EmployerJobDraftRevision)
            .filter(
                EmployerJobDraftRevision.organization_id == organization_id,
                EmployerJobDraftRevision.draft_id == draft.id,
            )
            .order_by(EmployerJobDraftRevision.version_number)
            .all()
        )
