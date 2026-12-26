from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.models.user import User
from app.schemas.organization import (
    OrganizationCreate,
    OrganizationInvitationAccept,
    OrganizationInvitationCreate,
    OrganizationInvitationIssued,
    OrganizationMembershipCount,
    OrganizationMembershipUpdate,
    OrganizationMembershipView,
    OrganizationLifecycleRequest,
    OrganizationLifecycleTransition,
    OrganizationClosureRequest,
    OrganizationClosureRead,
    OrganizationClosureStateRead,
    OrganizationStateView,
    OrganizationSummary,
    OrganizationVerificationTransition,
)
from app.services.organization_authorization_service import (
    authorize_organization,
    require_recent_totp_organization_user,
    require_recent_totp_platform_admin,
    require_totp_tenant_user,
    require_totp_tenant_write_user,
)
from app.services.organization_service import (
    accept_invitation,
    create_organization,
    issue_invitation,
    list_authorized_organizations,
    list_memberships,
    transfer_ownership,
    update_membership,
)
from app.services.organization_lifecycle_service import (
    request_lifecycle_change,
    review_verification,
    submit_verification,
    transition_lifecycle,
)
from app.services.organization_closure_service import (
    closure_state,
    request_closure,
)


router = APIRouter(prefix="/organizations", tags=["employer-organizations"])
invitation_router = APIRouter(
    prefix="/organization-invitations", tags=["employer-organizations"]
)
platform_router = APIRouter(
    prefix="/platform/organizations", tags=["employer-organization-review"]
)


def _summary(organization, membership) -> OrganizationSummary:
    return OrganizationSummary(
        public_id=organization.public_id,
        display_name=organization.display_name,
        lifecycle_status=organization.lifecycle_status,
        verification_status=organization.verification_status,
        role=membership.role,
    )


def _membership(row) -> OrganizationMembershipView:
    return OrganizationMembershipView(
        id=row.id,
        user_id=row.user_id,
        role=row.role,
        status=row.status,
        joined_at=row.joined_at,
    )


def _state(organization) -> OrganizationStateView:
    return OrganizationStateView(
        public_id=organization.public_id,
        lifecycle_status=organization.lifecycle_status,
        verification_status=organization.verification_status,
    )


@router.post("", response_model=OrganizationSummary)
def create_employer_organization(
    payload: OrganizationCreate,
    response: Response,
    actor: User = Depends(require_recent_totp_organization_user),
    db: Session = Depends(get_db),
):
    organization, created = create_organization(
        db,
        actor=actor,
        legal_name=payload.legal_name,
        display_name=payload.display_name,
        jurisdiction=payload.jurisdiction,
        entity_type=payload.entity_type,
        identifier_type=payload.identifier_type,
        identifier_value=payload.identifier_value,
        masked_identifier=payload.masked_identifier,
    )
    db.commit()
    membership = next(
        item
        for item in organization.memberships
        if item.user_id == actor.id and item.status == "ACTIVE"
    )
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return _summary(organization, membership)


@router.get("", response_model=list[OrganizationSummary])
def organizations_for_current_user(
    actor: User = Depends(require_totp_tenant_user),
    db: Session = Depends(get_db),
):
    return [
        _summary(item.organization, item.membership)
        for item in list_authorized_organizations(db, user_id=actor.id)
    ]


@router.get("/{organization_id}", response_model=OrganizationSummary)
def get_organization(
    organization_id: UUID,
    actor: User = Depends(require_totp_tenant_user),
    db: Session = Depends(get_db),
):
    access = authorize_organization(
        db, user_id=actor.id, organization_public_id=organization_id
    )
    return _summary(access.organization, access.membership)


@router.post(
    "/{organization_id}/invitations",
    response_model=OrganizationInvitationIssued,
    status_code=status.HTTP_201_CREATED,
)
def invite_organization_member(
    organization_id: UUID,
    payload: OrganizationInvitationCreate,
    response: Response,
    actor: User = Depends(require_recent_totp_organization_user),
    db: Session = Depends(get_db),
):
    issued = issue_invitation(
        db,
        actor=actor,
        organization_public_id=organization_id,
        email=payload.email,
        role=payload.role,
    )
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    return OrganizationInvitationIssued(
        expires_at=issued.invitation.expires_at,
    )


@router.get(
    "/{organization_id}/memberships",
    response_model=list[OrganizationMembershipView],
)
def organization_memberships(
    organization_id: UUID,
    actor: User = Depends(require_totp_tenant_user),
    db: Session = Depends(get_db),
):
    return [
        _membership(item)
        for item in list_memberships(
            db, actor=actor, organization_public_id=organization_id
        )
    ]


@router.get(
    "/{organization_id}/memberships/count",
    response_model=OrganizationMembershipCount,
)
def organization_membership_count(
    organization_id: UUID,
    actor: User = Depends(require_totp_tenant_user),
    db: Session = Depends(get_db),
):
    rows = list_memberships(db, actor=actor, organization_public_id=organization_id)
    return OrganizationMembershipCount(count=len(rows))


@router.get(
    "/{organization_id}/memberships/export",
    response_model=list[OrganizationMembershipView],
)
def export_organization_memberships(
    organization_id: UUID,
    actor: User = Depends(require_totp_tenant_user),
    db: Session = Depends(get_db),
):
    return [
        _membership(item)
        for item in list_memberships(
            db, actor=actor, organization_public_id=organization_id
        )
    ]


@router.patch(
    "/{organization_id}/memberships/{membership_id}",
    response_model=OrganizationMembershipView,
)
def change_organization_membership(
    organization_id: UUID,
    membership_id: int,
    payload: OrganizationMembershipUpdate,
    actor: User = Depends(require_recent_totp_organization_user),
    db: Session = Depends(get_db),
):
    membership = update_membership(
        db,
        actor=actor,
        organization_public_id=organization_id,
        membership_id=membership_id,
        role=payload.role,
        membership_status=payload.status,
    )
    db.commit()
    return _membership(membership)


@router.post(
    "/{organization_id}/memberships/{membership_id}/transfer-ownership",
    response_model=OrganizationMembershipView,
)
def transfer_organization_ownership(
    organization_id: UUID,
    membership_id: int,
    actor: User = Depends(require_recent_totp_organization_user),
    db: Session = Depends(get_db),
):
    membership = transfer_ownership(
        db,
        actor=actor,
        organization_public_id=organization_id,
        target_membership_id=membership_id,
    )
    db.commit()
    return _membership(membership)


@invitation_router.post(
    "/accept",
    response_model=OrganizationMembershipView,
)
def accept_organization_invitation(
    payload: OrganizationInvitationAccept,
    actor: User = Depends(require_totp_tenant_write_user),
    db: Session = Depends(get_db),
):
    membership = accept_invitation(
        db, actor=actor, raw_token=payload.invitation_token
    )
    db.commit()
    return _membership(membership)


@router.post(
    "/{organization_id}/verification/submit",
    response_model=OrganizationStateView,
)
def submit_organization_verification(
    organization_id: UUID,
    payload: OrganizationVerificationTransition,
    actor: User = Depends(require_recent_totp_organization_user),
    db: Session = Depends(get_db),
):
    organization = submit_verification(
        db,
        actor=actor,
        organization_public_id=organization_id,
        expected_status=payload.expected_status,
        reason_code=payload.reason_code,
    )
    db.commit()
    return _state(organization)


@router.post(
    "/{organization_id}/lifecycle-requests",
    status_code=status.HTTP_204_NO_CONTENT,
)
def request_organization_lifecycle_change(
    organization_id: UUID,
    payload: OrganizationLifecycleRequest,
    actor: User = Depends(require_recent_totp_organization_user),
    db: Session = Depends(get_db),
):
    request_lifecycle_change(
        db,
        actor=actor,
        organization_public_id=organization_id,
        requested_status=payload.requested_status,
        reason_code=payload.reason_code,
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/{organization_id}/closure",
    response_model=OrganizationClosureStateRead,
)
def organization_closure_state(
    organization_id: UUID,
    actor: User = Depends(require_totp_tenant_user),
    db: Session = Depends(get_db),
):
    """Return only the owner-scoped closure state and opaque version tokens."""
    return closure_state(db, user_id=actor.id, organization_public_id=organization_id)


@router.post(
    "/{organization_id}/closure-requests",
    response_model=OrganizationClosureRead,
    status_code=status.HTTP_201_CREATED,
)
def request_organization_closure(
    organization_id: UUID,
    payload: OrganizationClosureRequest,
    response: Response,
    actor: User = Depends(require_recent_totp_organization_user),
    db: Session = Depends(get_db),
):
    result, created = request_closure(
        db,
        user_id=actor.id,
        organization_public_id=organization_id,
        payload=payload,
    )
    db.commit()
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"
    return result


@platform_router.post(
    "/{organization_id}/verification/{action}",
    response_model=OrganizationStateView,
)
def review_organization_verification(
    organization_id: UUID,
    action: str,
    payload: OrganizationVerificationTransition,
    actor: User = Depends(require_recent_totp_platform_admin),
    db: Session = Depends(get_db),
):
    organization = review_verification(
        db,
        actor=actor,
        organization_public_id=organization_id,
        action=action,
        expected_status=payload.expected_status,
        reason_code=payload.reason_code,
    )
    db.commit()
    return _state(organization)


@platform_router.post(
    "/{organization_id}/lifecycle/{target_status}",
    response_model=OrganizationStateView,
)
def change_organization_lifecycle(
    organization_id: UUID,
    target_status: str,
    payload: OrganizationLifecycleTransition,
    actor: User = Depends(require_recent_totp_platform_admin),
    db: Session = Depends(get_db),
):
    organization = transition_lifecycle(
        db,
        actor=actor,
        organization_public_id=organization_id,
        expected_status=payload.expected_status,
        target_status=target_status,
        reason_code=payload.reason_code,
    )
    db.commit()
    return _state(organization)
