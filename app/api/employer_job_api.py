from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.models.employer_job import EmployerJobDraftRevision
from app.models.user import User
from app.schemas.employer_job import (
    EmployerJobDraftCreate,
    EmployerJobDraftSuggestion,
    EmployerJobDraftSuggestionRequest,
    EmployerJobDraftRevisionView,
    EmployerJobDraftUpdate,
    EmployerJobDraftView,
    EmployerJobPublicationTransition,
    EmployerJobPublicationUpdate,
    EmployerJobPublicationView,
    EmployerJobPublish,
)
from app.services.employer_job_draft_service import (
    DraftResult,
    create_draft,
    get_draft_revisions,
    list_drafts,
    update_draft,
    suggest_catalog_draft,
)
from app.services.employer_job_publication_service import (
    PublicationResult,
    close_publication,
    list_publications,
    publish_draft,
    reactivate_publication,
    update_publication,
)
from app.services.organization_authorization_service import (
    require_recent_totp_organization_user,
    require_totp_tenant_user,
)


router = APIRouter(prefix="/organizations", tags=["employer-job-drafts"])


@router.post(
    "/{organization_id}/job-draft-suggestions",
    response_model=EmployerJobDraftSuggestion,
)
def employer_job_draft_suggestion(
    organization_id: UUID,
    payload: EmployerJobDraftSuggestionRequest,
    actor: User = Depends(require_recent_totp_organization_user),
    db: Session = Depends(get_db),
):
    return suggest_catalog_draft(
        db,
        actor=actor,
        organization_public_id=organization_id,
        occupation_key=payload.occupation_key,
        required_skill_keys=payload.required_skill_keys,
        preferred_skill_keys=payload.preferred_skill_keys,
        custom_skills=payload.custom_skills,
    )


def _view(result: DraftResult) -> EmployerJobDraftView:
    snapshot = result.revision.snapshot
    return EmployerJobDraftView(
        public_id=result.draft.public_id,
        version=result.revision.version_number,
        content_hash=result.revision.content_hash,
        created_by_user_id=result.draft.created_by_user_id,
        revision_created_by_user_id=result.revision.created_by_user_id,
        created_at=result.draft.created_at,
        updated_at=result.revision.created_at,
        title=snapshot["title"],
        location=snapshot["location"],
        description=snapshot["description"],
        department=snapshot.get("department"),
        employment_type=snapshot.get("employment_type"),
        application_url=snapshot.get("application_url"),
        catalog_occupation_key=snapshot.get("catalog_occupation_key"),
        catalog_source_key=snapshot.get("catalog_source_key"),
        catalog_source_version=snapshot.get("catalog_source_version"),
        required_skill_keys=snapshot.get("required_skill_keys", []),
        preferred_skill_keys=snapshot.get("preferred_skill_keys", []),
        custom_skills=snapshot.get("custom_skills", []),
    )


def _revision_view(revision: EmployerJobDraftRevision) -> EmployerJobDraftRevisionView:
    snapshot = revision.snapshot
    return EmployerJobDraftRevisionView(
        version=revision.version_number,
        content_hash=revision.content_hash,
        created_by_user_id=revision.created_by_user_id,
        created_at=revision.created_at,
        title=snapshot["title"],
        location=snapshot["location"],
        description=snapshot["description"],
        department=snapshot.get("department"),
        employment_type=snapshot.get("employment_type"),
        application_url=snapshot.get("application_url"),
        catalog_occupation_key=snapshot.get("catalog_occupation_key"),
        catalog_source_key=snapshot.get("catalog_source_key"),
        catalog_source_version=snapshot.get("catalog_source_version"),
        required_skill_keys=snapshot.get("required_skill_keys", []),
        preferred_skill_keys=snapshot.get("preferred_skill_keys", []),
        custom_skills=snapshot.get("custom_skills", []),
    )


def _publication_view(result: PublicationResult) -> EmployerJobPublicationView:
    snapshot = result.revision.snapshot
    return EmployerJobPublicationView(
        public_id=result.publication.public_id,
        draft_public_id=result.revision.draft.public_id,
        job_id=result.publication.job_id,
        draft_version=result.revision.version_number,
        state=result.event.to_status,
        state_version=result.event.to_version,
        published_at=result.publication.published_at,
        updated_at=result.event.occurred_at,
        title=snapshot["title"],
        location=snapshot["location"],
        description=snapshot["description"],
        department=snapshot.get("department"),
        employment_type=snapshot.get("employment_type"),
        application_url=snapshot["application_url"],
    )


@router.post("/{organization_id}/job-drafts", response_model=EmployerJobDraftView)
def create_employer_job_draft(
    organization_id: UUID,
    payload: EmployerJobDraftCreate,
    response: Response,
    actor: User = Depends(require_recent_totp_organization_user),
    db: Session = Depends(get_db),
):
    result = create_draft(
        db,
        actor=actor,
        organization_public_id=organization_id,
        idempotency_key=payload.idempotency_key,
        title=payload.title,
        location=payload.location,
        description=payload.description,
        department=payload.department,
        employment_type=payload.employment_type,
        application_url=payload.application_url,
        catalog_occupation_key=payload.catalog_occupation_key,
        catalog_source_key=payload.catalog_source_key,
        catalog_source_version=payload.catalog_source_version,
        required_skill_keys=payload.required_skill_keys,
        preferred_skill_keys=payload.preferred_skill_keys,
        custom_skills=payload.custom_skills,
    )
    db.commit()
    response.status_code = (
        status.HTTP_201_CREATED if result.created else status.HTTP_200_OK
    )
    return _view(result)


@router.get(
    "/{organization_id}/job-drafts", response_model=list[EmployerJobDraftView]
)
def organization_job_drafts(
    organization_id: UUID,
    actor: User = Depends(require_totp_tenant_user),
    db: Session = Depends(get_db),
):
    return [
        _view(result)
        for result in list_drafts(
            db, actor=actor, organization_public_id=organization_id
        )
    ]


@router.get(
    "/{organization_id}/job-publications",
    response_model=list[EmployerJobPublicationView],
)
def organization_job_publications(
    organization_id: UUID,
    actor: User = Depends(require_totp_tenant_user),
    db: Session = Depends(get_db),
):
    return [
        _publication_view(result)
        for result in list_publications(
            db, actor=actor, organization_public_id=organization_id
        )
    ]


@router.patch(
    "/{organization_id}/job-drafts/{draft_id}",
    response_model=EmployerJobDraftView,
)
def revise_employer_job_draft(
    organization_id: UUID,
    draft_id: UUID,
    payload: EmployerJobDraftUpdate,
    actor: User = Depends(require_recent_totp_organization_user),
    db: Session = Depends(get_db),
):
    result = update_draft(
        db,
        actor=actor,
        organization_public_id=organization_id,
        draft_public_id=draft_id,
        expected_version=payload.expected_version,
        idempotency_key=payload.idempotency_key,
        title=payload.title,
        location=payload.location,
        description=payload.description,
        department=payload.department,
        employment_type=payload.employment_type,
        application_url=payload.application_url,
        catalog_occupation_key=payload.catalog_occupation_key,
        catalog_source_key=payload.catalog_source_key,
        catalog_source_version=payload.catalog_source_version,
        required_skill_keys=payload.required_skill_keys,
        preferred_skill_keys=payload.preferred_skill_keys,
        custom_skills=payload.custom_skills,
    )
    db.commit()
    return _view(result)


@router.get(
    "/{organization_id}/job-drafts/{draft_id}/revisions",
    response_model=list[EmployerJobDraftRevisionView],
)
def employer_job_draft_revisions(
    organization_id: UUID,
    draft_id: UUID,
    actor: User = Depends(require_totp_tenant_user),
    db: Session = Depends(get_db),
):
    return [
        _revision_view(revision)
        for revision in get_draft_revisions(
            db,
            actor=actor,
            organization_public_id=organization_id,
            draft_public_id=draft_id,
        )
    ]


@router.post(
    "/{organization_id}/job-drafts/{draft_id}/publish",
    response_model=EmployerJobPublicationView,
)
def publish_employer_job_draft(
    organization_id: UUID,
    draft_id: UUID,
    payload: EmployerJobPublish,
    response: Response,
    actor: User = Depends(require_recent_totp_organization_user),
    db: Session = Depends(get_db),
):
    result = publish_draft(
        db,
        actor=actor,
        organization_public_id=organization_id,
        draft_public_id=draft_id,
        expected_draft_version=payload.expected_draft_version,
        idempotency_key=payload.idempotency_key,
    )
    db.commit()
    response.status_code = (
        status.HTTP_201_CREATED if result.created else status.HTTP_200_OK
    )
    return _publication_view(result)


@router.patch(
    "/{organization_id}/job-publications/{publication_id}",
    response_model=EmployerJobPublicationView,
)
def revise_employer_job_publication(
    organization_id: UUID,
    publication_id: UUID,
    payload: EmployerJobPublicationUpdate,
    actor: User = Depends(require_recent_totp_organization_user),
    db: Session = Depends(get_db),
):
    result = update_publication(
        db,
        actor=actor,
        organization_public_id=organization_id,
        publication_public_id=publication_id,
        expected_draft_version=payload.expected_draft_version,
        expected_state_version=payload.expected_state_version,
        idempotency_key=payload.idempotency_key,
    )
    db.commit()
    return _publication_view(result)


def _transition_publication(
    db: Session,
    *,
    actor: User,
    organization_id: UUID,
    publication_id: UUID,
    payload: EmployerJobPublicationTransition,
    reactivate: bool,
) -> EmployerJobPublicationView:
    operation = reactivate_publication if reactivate else close_publication
    result = operation(
        db,
        actor=actor,
        organization_public_id=organization_id,
        publication_public_id=publication_id,
        expected_draft_version=payload.expected_draft_version,
        expected_state_version=payload.expected_state_version,
        idempotency_key=payload.idempotency_key,
        reason_code=payload.reason_code,
    )
    db.commit()
    return _publication_view(result)


@router.post(
    "/{organization_id}/job-publications/{publication_id}/close",
    response_model=EmployerJobPublicationView,
)
def close_employer_job_publication(
    organization_id: UUID,
    publication_id: UUID,
    payload: EmployerJobPublicationTransition,
    actor: User = Depends(require_recent_totp_organization_user),
    db: Session = Depends(get_db),
):
    return _transition_publication(
        db,
        actor=actor,
        organization_id=organization_id,
        publication_id=publication_id,
        payload=payload,
        reactivate=False,
    )


@router.post(
    "/{organization_id}/job-publications/{publication_id}/reactivate",
    response_model=EmployerJobPublicationView,
)
def reactivate_employer_job_publication(
    organization_id: UUID,
    publication_id: UUID,
    payload: EmployerJobPublicationTransition,
    actor: User = Depends(require_recent_totp_organization_user),
    db: Session = Depends(get_db),
):
    return _transition_publication(
        db,
        actor=actor,
        organization_id=organization_id,
        publication_id=publication_id,
        payload=payload,
        reactivate=True,
    )
