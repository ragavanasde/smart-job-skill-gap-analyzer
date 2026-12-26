"""Transactional R9.2 organization, invitation, and membership operations."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
import hashlib
import re
import secrets
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.identity_normalization import (
    is_valid_identity_email,
    normalize_identity_email,
)
from app.models.identity import EmailIdentity, MfaFactor
from app.models.organization import (
    Organization,
    OrganizationAuditEvent,
    OrganizationInvitation,
    OrganizationLegalIdentifier,
    OrganizationLifecycle,
    OrganizationMembership,
    OrganizationMembershipStatus,
    OrganizationRole,
    OrganizationVerificationStatus,
)
from app.models.user import User
from app.services.authentication_session_service import revoke_all_user_sessions
from app.services.organization_authorization_service import (
    OrganizationAccess,
    OrganizationPermission,
    authorize_organization,
)


INVITATION_LIFETIME = timedelta(days=7)
_INVITATION_DIGEST_DOMAIN = b"sjsg.organization-invitation|v=1\x00"
_IDENTIFIER_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9._/-]{1,99}$")
_TYPE_PATTERN = re.compile(r"^[A-Z][A-Z0-9_]{1,39}$")


@dataclass(frozen=True)
class InvitationIssued:
    invitation: OrganizationInvitation
    raw_token: str = field(repr=False)


def _utc(now: datetime | None) -> datetime:
    instant = now or datetime.now(UTC)
    if instant.tzinfo is None:
        raise ValueError("Organization timestamps must be timezone-aware")
    return instant.astimezone(UTC)


def _normalized_upper(value: str) -> str:
    return value.strip().upper()


def _validated_creation_values(
    *,
    legal_name: str,
    display_name: str,
    jurisdiction: str,
    entity_type: str,
    identifier_type: str,
    identifier_value: str,
    masked_identifier: str,
) -> dict[str, str]:
    values = {
        "legal_name": legal_name.strip(),
        "display_name": display_name.strip(),
        "jurisdiction": _normalized_upper(jurisdiction),
        "entity_type": _normalized_upper(entity_type),
        "identifier_type": _normalized_upper(identifier_type),
        "identifier_value": _normalized_upper(identifier_value),
        "masked_identifier": masked_identifier.strip(),
    }
    if (
        not values["legal_name"]
        or not values["display_name"]
        or len(values["jurisdiction"]) != 2
        or not values["jurisdiction"].isalpha()
        or not _TYPE_PATTERN.fullmatch(values["entity_type"])
        or not _TYPE_PATTERN.fullmatch(values["identifier_type"])
        or not _IDENTIFIER_PATTERN.fullmatch(values["identifier_value"])
        or not values["masked_identifier"]
    ):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid organization identity")
    return values


def _has_verified_primary_email(db: Session, user_id: int) -> bool:
    return (
        db.query(EmailIdentity.id)
        .filter(
            EmailIdentity.user_id == user_id,
            EmailIdentity.is_primary.is_(True),
            EmailIdentity.verified_at.is_not(None),
        )
        .first()
        is not None
    )


def _has_confirmed_totp(db: Session, user_id: int) -> bool:
    return (
        db.query(MfaFactor.id)
        .filter(
            MfaFactor.user_id == user_id,
            MfaFactor.factor_type == "TOTP",
            MfaFactor.confirmed_at.is_not(None),
            MfaFactor.disabled_at.is_(None),
        )
        .first()
        is not None
    )


def _audit(
    db: Session,
    *,
    organization_id: int,
    actor_user_id: int,
    event_type: str,
    now: datetime,
    subject: OrganizationMembership | None = None,
    metadata: dict | None = None,
) -> None:
    db.add(
        OrganizationAuditEvent(
            organization_id=organization_id,
            actor_user_id=actor_user_id,
            subject_membership_id=subject.id if subject else None,
            subject_user_id=subject.user_id if subject else None,
            event_type=event_type,
            outcome="SUCCESS",
            redacted_metadata=metadata or {},
            occurred_at=now,
        )
    )


def _creation_lock(db: Session, values: dict[str, str]) -> None:
    identity = "|".join(
        (
            values["jurisdiction"],
            values["identifier_type"],
            values["identifier_value"],
        )
    )
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:identity, 0))"),
        {"identity": identity},
    )


def create_organization(
    db: Session,
    *,
    actor: User,
    legal_name: str,
    display_name: str,
    jurisdiction: str,
    entity_type: str,
    identifier_type: str,
    identifier_value: str,
    masked_identifier: str,
    now: datetime | None = None,
) -> tuple[Organization, bool]:
    instant = _utc(now)
    values = _validated_creation_values(
        legal_name=legal_name,
        display_name=display_name,
        jurisdiction=jurisdiction,
        entity_type=entity_type,
        identifier_type=identifier_type,
        identifier_value=identifier_value,
        masked_identifier=masked_identifier,
    )
    if not _has_verified_primary_email(db, actor.id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Verified primary email is required")
    if not _has_confirmed_totp(db, actor.id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Confirmed TOTP is required")

    _creation_lock(db, values)
    existing_identifier = (
        db.query(OrganizationLegalIdentifier)
        .filter(
            OrganizationLegalIdentifier.jurisdiction == values["jurisdiction"],
            OrganizationLegalIdentifier.identifier_type == values["identifier_type"],
            OrganizationLegalIdentifier.normalized_value == values["identifier_value"],
        )
        .with_for_update()
        .first()
    )
    if existing_identifier is not None:
        organization = db.get(Organization, existing_identifier.organization_id)
        owner = (
            db.query(OrganizationMembership)
            .filter(
                OrganizationMembership.organization_id == existing_identifier.organization_id,
                OrganizationMembership.user_id == actor.id,
                OrganizationMembership.role == OrganizationRole.OWNER.value,
                OrganizationMembership.status == OrganizationMembershipStatus.ACTIVE.value,
            )
            .first()
        )
        exact_retry = (
            organization is not None
            and owner is not None
            and organization.created_by_user_id == actor.id
            and organization.legal_name == values["legal_name"]
            and organization.display_name == values["display_name"]
            and organization.jurisdiction == values["jurisdiction"]
            and organization.entity_type == values["entity_type"]
            and existing_identifier.masked_value == values["masked_identifier"]
        )
        if exact_retry:
            return organization, False
        raise HTTPException(status.HTTP_409_CONFLICT, "Organization identity requires review")

    organization = Organization(
        legal_name=values["legal_name"],
        display_name=values["display_name"],
        jurisdiction=values["jurisdiction"],
        entity_type=values["entity_type"],
        lifecycle_status=OrganizationLifecycle.DRAFT.value,
        verification_status=OrganizationVerificationStatus.UNVERIFIED.value,
        created_by_user_id=actor.id,
        lifecycle_changed_at=instant,
        verification_changed_at=instant,
        created_at=instant,
        updated_at=instant,
    )
    db.add(organization)
    db.flush()
    db.add(
        OrganizationLegalIdentifier(
            organization_id=organization.id,
            jurisdiction=values["jurisdiction"],
            identifier_type=values["identifier_type"],
            normalized_value=values["identifier_value"],
            masked_value=values["masked_identifier"],
            is_primary=True,
            created_by_user_id=actor.id,
            created_at=instant,
        )
    )
    membership = OrganizationMembership(
        organization_id=organization.id,
        user_id=actor.id,
        role=OrganizationRole.OWNER.value,
        status=OrganizationMembershipStatus.ACTIVE.value,
        created_by_user_id=actor.id,
        joined_at=instant,
        created_at=instant,
        updated_at=instant,
    )
    db.add(membership)
    db.flush()
    _audit(
        db,
        organization_id=organization.id,
        actor_user_id=actor.id,
        event_type="ORGANIZATION_CREATED",
        subject=membership,
        now=instant,
    )
    db.flush()
    return organization, True


def list_authorized_organizations(db: Session, *, user_id: int) -> list[OrganizationAccess]:
    rows = (
        db.query(Organization, OrganizationMembership)
        .join(OrganizationMembership, OrganizationMembership.organization_id == Organization.id)
        .filter(
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.status == OrganizationMembershipStatus.ACTIVE.value,
            Organization.lifecycle_status.in_(("DRAFT", "ACTIVE")),
        )
        .order_by(Organization.display_name, Organization.id)
        .all()
    )
    return [OrganizationAccess(organization=org, membership=membership) for org, membership in rows]


def issue_invitation(
    db: Session,
    *,
    actor: User,
    organization_public_id: UUID,
    email: str,
    role: str,
    now: datetime | None = None,
) -> InvitationIssued:
    instant = _utc(now)
    normalized_email = normalize_identity_email(email)
    normalized_role = _normalized_upper(role)
    if not is_valid_identity_email(normalized_email):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid invitation")
    if normalized_role not in {"ADMIN", "RECRUITER", "VIEWER"}:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid invitation")
    permission = (
        OrganizationPermission.INVITE_ADMIN
        if normalized_role == OrganizationRole.ADMIN.value
        else OrganizationPermission.INVITE_MEMBER
    )
    access = authorize_organization(
        db,
        user_id=actor.id,
        organization_public_id=organization_public_id,
        permission=permission,
        for_update=True,
    )
    live = (
        db.query(OrganizationInvitation)
        .filter(
            OrganizationInvitation.organization_id == access.organization.id,
            OrganizationInvitation.normalized_email == normalized_email,
            OrganizationInvitation.accepted_at.is_(None),
            OrganizationInvitation.revoked_at.is_(None),
        )
        .with_for_update()
        .first()
    )
    if live is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "An invitation is already pending")
    raw_token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(
        _INVITATION_DIGEST_DOMAIN + raw_token.encode("utf-8")
    ).hexdigest()
    invitation = OrganizationInvitation(
        organization_id=access.organization.id,
        normalized_email=normalized_email,
        role=normalized_role,
        token_digest=digest,
        invited_by_user_id=actor.id,
        expires_at=instant + INVITATION_LIFETIME,
        created_at=instant,
    )
    db.add(invitation)
    db.flush()
    _audit(
        db,
        organization_id=access.organization.id,
        actor_user_id=actor.id,
        event_type="MEMBERSHIP_INVITED",
        now=instant,
        metadata={"role": normalized_role},
    )
    db.flush()
    return InvitationIssued(invitation=invitation, raw_token=raw_token)


def accept_invitation(
    db: Session,
    *,
    actor: User,
    raw_token: str,
    now: datetime | None = None,
) -> OrganizationMembership:
    instant = _utc(now)
    if not isinstance(raw_token, str) or not raw_token or len(raw_token) > 256:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation is unavailable")
    digest = hashlib.sha256(
        _INVITATION_DIGEST_DOMAIN + raw_token.encode("utf-8")
    ).hexdigest()
    invitation = (
        db.query(OrganizationInvitation)
        .filter(OrganizationInvitation.token_digest == digest)
        .with_for_update()
        .first()
    )
    if (
        invitation is None
        or invitation.accepted_at is not None
        or invitation.revoked_at is not None
        or invitation.expires_at <= instant
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation is unavailable")
    organization = (
        db.query(Organization)
        .filter(Organization.id == invitation.organization_id)
        .with_for_update()
        .one()
    )
    if organization.lifecycle_status not in {"DRAFT", "ACTIVE"}:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation is unavailable")
    identity = (
        db.query(EmailIdentity)
        .filter(
            EmailIdentity.user_id == actor.id,
            EmailIdentity.is_primary.is_(True),
            EmailIdentity.verified_at.is_not(None),
        )
        .with_for_update()
        .first()
    )
    if identity is None or identity.normalized_email != invitation.normalized_email:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation is unavailable")
    if not _has_confirmed_totp(db, actor.id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Confirmed TOTP is required")

    membership = (
        db.query(OrganizationMembership)
        .filter(
            OrganizationMembership.organization_id == organization.id,
            OrganizationMembership.user_id == actor.id,
        )
        .with_for_update()
        .first()
    )
    if membership is None:
        membership = OrganizationMembership(
            organization_id=organization.id,
            user_id=actor.id,
            role=invitation.role,
            status=OrganizationMembershipStatus.ACTIVE.value,
            created_by_user_id=invitation.invited_by_user_id,
            joined_at=instant,
            created_at=instant,
            updated_at=instant,
        )
        db.add(membership)
        db.flush()
    elif membership.status == OrganizationMembershipStatus.ACTIVE.value:
        raise HTTPException(status.HTTP_409_CONFLICT, "Membership already exists")
    else:
        membership.role = invitation.role
        membership.status = OrganizationMembershipStatus.ACTIVE.value
        membership.joined_at = instant
        membership.suspended_at = None
        membership.removed_at = None
        membership.updated_at = instant
        db.flush()
    invitation.accepted_at = instant
    invitation.accepted_by_user_id = actor.id
    invitation.accepted_membership_id = membership.id
    _audit(
        db,
        organization_id=organization.id,
        actor_user_id=actor.id,
        event_type="MEMBERSHIP_ACCEPTED",
        subject=membership,
        now=instant,
        metadata={"role": membership.role},
    )
    db.flush()
    return membership


def list_memberships(
    db: Session,
    *,
    actor: User,
    organization_public_id: UUID,
) -> list[OrganizationMembership]:
    access = authorize_organization(
        db,
        user_id=actor.id,
        organization_public_id=organization_public_id,
        permission=OrganizationPermission.LIST_MEMBERS,
    )
    return (
        db.query(OrganizationMembership)
        .filter(OrganizationMembership.organization_id == access.organization.id)
        .order_by(OrganizationMembership.id)
        .all()
    )


def update_membership(
    db: Session,
    *,
    actor: User,
    organization_public_id: UUID,
    membership_id: int,
    role: str,
    membership_status: str,
    now: datetime | None = None,
) -> OrganizationMembership:
    instant = _utc(now)
    requested_role = _normalized_upper(role)
    requested_status = _normalized_upper(membership_status)
    if requested_role not in {"ADMIN", "RECRUITER", "VIEWER"} or requested_status not in {
        "ACTIVE",
        "SUSPENDED",
        "REMOVED",
    }:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid membership transition")
    access = authorize_organization(
        db,
        user_id=actor.id,
        organization_public_id=organization_public_id,
        permission=OrganizationPermission.MANAGE_MEMBER,
        for_update=True,
    )
    target = (
        db.query(OrganizationMembership)
        .filter(
            OrganizationMembership.organization_id == access.organization.id,
            OrganizationMembership.id == membership_id,
        )
        .with_for_update()
        .first()
    )
    if target is None or target.user_id == actor.id or target.role == OrganizationRole.OWNER.value:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Membership is unavailable")
    if access.membership.role == OrganizationRole.ADMIN.value and (
        target.role not in {"RECRUITER", "VIEWER"}
        or requested_role not in {"RECRUITER", "VIEWER"}
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Membership is unavailable")
    target_user = db.query(User).filter(User.id == target.user_id).with_for_update().one()
    prior_role, prior_status = target.role, target.status
    target.role = requested_role
    target.status = requested_status
    target.suspended_at = instant if requested_status == "SUSPENDED" else None
    target.removed_at = instant if requested_status == "REMOVED" else None
    target.updated_at = instant
    revoke_all_user_sessions(db, target_user, now=instant)
    _audit(
        db,
        organization_id=access.organization.id,
        actor_user_id=actor.id,
        event_type="MEMBERSHIP_CHANGED",
        subject=target,
        now=instant,
        metadata={
            "from_role": prior_role,
            "to_role": requested_role,
            "from_status": prior_status,
            "to_status": requested_status,
        },
    )
    db.flush()
    return target


def transfer_ownership(
    db: Session,
    *,
    actor: User,
    organization_public_id: UUID,
    target_membership_id: int,
    now: datetime | None = None,
) -> OrganizationMembership:
    instant = _utc(now)
    access = authorize_organization(
        db,
        user_id=actor.id,
        organization_public_id=organization_public_id,
        permission=OrganizationPermission.TRANSFER_OWNERSHIP,
        for_update=True,
    )
    target = (
        db.query(OrganizationMembership)
        .filter(
            OrganizationMembership.organization_id == access.organization.id,
            OrganizationMembership.id == target_membership_id,
            OrganizationMembership.status == OrganizationMembershipStatus.ACTIVE.value,
            OrganizationMembership.role != OrganizationRole.OWNER.value,
        )
        .with_for_update()
        .first()
    )
    if target is None or target.user_id == actor.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Membership is unavailable")
    users = {
        user.id: user
        for user in (
            db.query(User)
            .filter(User.id.in_((actor.id, target.user_id)))
            .order_by(User.id)
            .with_for_update()
            .all()
        )
    }
    access.membership.role = OrganizationRole.ADMIN.value
    access.membership.updated_at = instant
    target.role = OrganizationRole.OWNER.value
    target.updated_at = instant
    revoke_all_user_sessions(db, users[actor.id], now=instant)
    revoke_all_user_sessions(db, users[target.user_id], now=instant)
    _audit(
        db,
        organization_id=access.organization.id,
        actor_user_id=actor.id,
        event_type="OWNERSHIP_TRANSFERRED",
        subject=target,
        now=instant,
    )
    db.flush()
    return target
