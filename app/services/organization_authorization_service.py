"""Central, fail-closed organization tenant authorization."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.database import get_db
from app.models.organization import (
    Organization,
    OrganizationMembership,
    OrganizationMembershipStatus,
    OrganizationRole,
)
from app.models.user import User
from app.services.mfa_step_up_service import (
    lock_authentication_context,
    require_recent_totp_context,
)


class OrganizationPermission(str, Enum):
    READ = "READ"
    LIST_MEMBERS = "LIST_MEMBERS"
    INVITE_ADMIN = "INVITE_ADMIN"
    INVITE_MEMBER = "INVITE_MEMBER"
    MANAGE_MEMBER = "MANAGE_MEMBER"
    TRANSFER_OWNERSHIP = "TRANSFER_OWNERSHIP"
    SUBMIT_VERIFICATION = "SUBMIT_VERIFICATION"
    REQUEST_LIFECYCLE = "REQUEST_LIFECYCLE"
    READ_JOB_DRAFTS = "READ_JOB_DRAFTS"
    MANAGE_JOB_DRAFTS = "MANAGE_JOB_DRAFTS"
    READ_JOB_PUBLICATIONS = "READ_JOB_PUBLICATIONS"
    MANAGE_JOB_PUBLICATIONS = "MANAGE_JOB_PUBLICATIONS"
    READ_RECRUITMENT = "READ_RECRUITMENT"
    READ_RECRUITMENT_RESUME = "READ_RECRUITMENT_RESUME"
    MANAGE_RECRUITMENT = "MANAGE_RECRUITMENT"


_ROLE_PERMISSIONS = {
    OrganizationRole.OWNER.value: frozenset(OrganizationPermission),
    OrganizationRole.ADMIN.value: frozenset(
        {
            OrganizationPermission.READ,
            OrganizationPermission.LIST_MEMBERS,
            OrganizationPermission.INVITE_MEMBER,
            OrganizationPermission.MANAGE_MEMBER,
            OrganizationPermission.SUBMIT_VERIFICATION,
            OrganizationPermission.READ_JOB_DRAFTS,
            OrganizationPermission.MANAGE_JOB_DRAFTS,
            OrganizationPermission.READ_JOB_PUBLICATIONS,
            OrganizationPermission.MANAGE_JOB_PUBLICATIONS,
            OrganizationPermission.READ_RECRUITMENT,
            OrganizationPermission.READ_RECRUITMENT_RESUME,
            OrganizationPermission.MANAGE_RECRUITMENT,
        }
    ),
    OrganizationRole.RECRUITER.value: frozenset(
        {
            OrganizationPermission.READ,
            OrganizationPermission.READ_JOB_DRAFTS,
            OrganizationPermission.MANAGE_JOB_DRAFTS,
            OrganizationPermission.READ_JOB_PUBLICATIONS,
            OrganizationPermission.MANAGE_JOB_PUBLICATIONS,
            OrganizationPermission.READ_RECRUITMENT,
            OrganizationPermission.READ_RECRUITMENT_RESUME,
            OrganizationPermission.MANAGE_RECRUITMENT,
        }
    ),
    OrganizationRole.VIEWER.value: frozenset(
        {
            OrganizationPermission.READ,
            OrganizationPermission.READ_JOB_DRAFTS,
            OrganizationPermission.READ_JOB_PUBLICATIONS,
        }
    ),
}

_ACCESSIBLE_LIFECYCLES = frozenset({"DRAFT", "ACTIVE"})


@dataclass(frozen=True)
class OrganizationAccess:
    organization: Organization
    membership: OrganizationMembership


def _deny() -> None:
    # A single non-disclosing response prevents guessed tenant identifiers from
    # revealing whether an organization or membership exists.
    raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization is unavailable")


def authorize_organization(
    db: Session,
    *,
    user_id: int,
    organization_public_id: UUID,
    permission: OrganizationPermission = OrganizationPermission.READ,
    for_update: bool = False,
) -> OrganizationAccess:
    if for_update:
        organization = (
            db.query(Organization)
            .filter(
                Organization.public_id == organization_public_id,
                Organization.lifecycle_status.in_(_ACCESSIBLE_LIFECYCLES),
            )
            .populate_existing()
            .with_for_update()
            .first()
        )
        if organization is None:
            _deny()
        membership = (
            db.query(OrganizationMembership)
            .filter(
                OrganizationMembership.organization_id == organization.id,
                OrganizationMembership.user_id == user_id,
                OrganizationMembership.status
                == OrganizationMembershipStatus.ACTIVE.value,
            )
            .populate_existing()
            .with_for_update()
            .first()
        )
        if membership is None:
            _deny()
        if permission not in _ROLE_PERMISSIONS.get(membership.role, frozenset()):
            _deny()
        return OrganizationAccess(organization=organization, membership=membership)

    query = (
        db.query(Organization, OrganizationMembership)
        .join(
            OrganizationMembership,
            OrganizationMembership.organization_id == Organization.id,
        )
        .filter(
            Organization.public_id == organization_public_id,
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.status
            == OrganizationMembershipStatus.ACTIVE.value,
            Organization.lifecycle_status.in_(_ACCESSIBLE_LIFECYCLES),
        )
        .populate_existing()
    )
    row = query.first()
    if row is None:
        _deny()
    organization, membership = row
    if permission not in _ROLE_PERMISSIONS.get(membership.role, frozenset()):
        _deny()
    return OrganizationAccess(organization=organization, membership=membership)


def _require_totp_session(
    db: Session,
    request: Request,
    *,
    user: User,
    require_csrf: bool,
) -> User:
    context = lock_authentication_context(
        db,
        request,
        expected_user_id=user.id,
        require_browser_csrf=require_csrf,
    )
    if (
        context.factor is None
        or context.session.assurance_level != "MFA"
        or context.session.mfa_proof_type != "TOTP"
        or context.session.mfa_verified_at is None
    ):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "TOTP-authenticated session is required",
        )
    return context.user


def require_totp_tenant_user(
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> User:
    return _require_totp_session(db, request, user=user, require_csrf=False)


def require_totp_tenant_write_user(
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> User:
    return _require_totp_session(db, request, user=user, require_csrf=True)


def require_recent_totp_organization_user(
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> User:
    # Employer authority is never allowed to inherit the general development
    # feature-flag bypass used by legacy candidate routes.
    return require_recent_totp_context(
        db,
        request,
        expected_user_id=user.id,
    ).user


def require_recent_totp_platform_admin(
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> User:
    from app.models.user import Role

    context = require_recent_totp_context(
        db,
        request,
        expected_user_id=user.id,
    )
    if context.user.role != Role.ADMIN:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions")
    return context.user
