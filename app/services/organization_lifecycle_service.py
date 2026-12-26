"""Fail-closed R9.3 organization verification and lifecycle transitions."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import re
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.models.organization import (
    Organization,
    OrganizationAuditEvent,
    OrganizationLegalIdentifier,
    OrganizationLifecycle,
    OrganizationVerificationEvent,
    OrganizationVerificationStatus,
)
from app.models.user import Role, User
from app.models.r13 import R13PrivacyRequest
from app.core.config import settings
from app.services.organization_authorization_service import (
    OrganizationPermission,
    authorize_organization,
)


_REASON_PATTERN = re.compile(r"^[A-Z][A-Z0-9_]{1,79}$")
_VERIFICATION_TRANSITIONS = {
    "SUBMITTED": {
        "from": {"UNVERIFIED", "REJECTED", "EXPIRED", "REVOKED"},
        "to": "PENDING",
    },
    "APPROVED": {"from": {"PENDING"}, "to": "VERIFIED"},
    "REJECTED": {"from": {"PENDING"}, "to": "REJECTED"},
    "EXPIRED": {"from": {"VERIFIED"}, "to": "EXPIRED"},
    "REVOKED": {"from": {"VERIFIED"}, "to": "REVOKED"},
}
_LIFECYCLE_TRANSITIONS = {
    "DRAFT": {"ACTIVE", "SUSPENDED", "CLOSED"},
    "ACTIVE": {"SUSPENDED", "CLOSED"},
    "SUSPENDED": {"ACTIVE", "CLOSED"},
    "CLOSED": {"ACTIVE"},
}


def _utc(now: datetime | None) -> datetime:
    instant = now or datetime.now(UTC)
    if instant.tzinfo is None:
        raise ValueError("Organization timestamps must be timezone-aware")
    return instant.astimezone(UTC)


def _reason(value: str) -> str:
    normalized = value.strip().upper()
    if not _REASON_PATTERN.fullmatch(normalized):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid reason code")
    return normalized


def _require_platform_admin(actor: User) -> None:
    if actor.role != Role.ADMIN:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions")


def _lock_platform_organization(
    db: Session, organization_public_id: UUID
) -> Organization:
    organization = (
        db.query(Organization)
        .filter(Organization.public_id == organization_public_id)
        .populate_existing()
        .with_for_update()
        .first()
    )
    if organization is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization is unavailable")
    return organization


def _primary_identifier(db: Session, organization_id: int) -> OrganizationLegalIdentifier:
    identifier = (
        db.query(OrganizationLegalIdentifier)
        .filter(
            OrganizationLegalIdentifier.organization_id == organization_id,
            OrganizationLegalIdentifier.is_primary.is_(True),
        )
        .with_for_update()
        .first()
    )
    if identifier is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Organization verification is unavailable")
    return identifier


def _verification_event(
    db: Session,
    *,
    organization: Organization,
    identifier: OrganizationLegalIdentifier,
    actor: User,
    event_type: str,
    from_status: str,
    to_status: str,
    reason_code: str,
    now: datetime,
) -> None:
    db.add(
        OrganizationVerificationEvent(
            organization_id=organization.id,
            legal_identifier_id=identifier.id,
            actor_user_id=actor.id,
            event_type=event_type,
            from_status=from_status,
            to_status=to_status,
            source_type="MANUAL",
            reason_code=reason_code,
            redacted_metadata={},
            occurred_at=now,
        )
    )
    db.add(
        OrganizationAuditEvent(
            organization_id=organization.id,
            actor_user_id=actor.id,
            event_type=f"VERIFICATION_{event_type}",
            outcome="SUCCESS",
            redacted_metadata={"from": from_status, "to": to_status},
            occurred_at=now,
        )
    )


def submit_verification(
    db: Session,
    *,
    actor: User,
    organization_public_id: UUID,
    expected_status: str,
    reason_code: str = "MANUAL_REVIEW_REQUESTED",
    now: datetime | None = None,
) -> Organization:
    instant = _utc(now)
    access = authorize_organization(
        db,
        user_id=actor.id,
        organization_public_id=organization_public_id,
        permission=OrganizationPermission.SUBMIT_VERIFICATION,
        for_update=True,
    )
    organization = access.organization
    expected = expected_status.strip().upper()
    transition = _VERIFICATION_TRANSITIONS["SUBMITTED"]
    if (
        organization.verification_status != expected
        or expected not in transition["from"]
    ):
        raise HTTPException(status.HTTP_409_CONFLICT, "Verification state changed")
    identifier = _primary_identifier(db, organization.id)
    reason = _reason(reason_code)
    organization.verification_status = str(transition["to"])
    organization.verification_changed_at = instant
    organization.updated_at = instant
    _verification_event(
        db,
        organization=organization,
        identifier=identifier,
        actor=actor,
        event_type="SUBMITTED",
        from_status=expected,
        to_status=str(transition["to"]),
        reason_code=reason,
        now=instant,
    )
    db.flush()
    return organization


def review_verification(
    db: Session,
    *,
    actor: User,
    organization_public_id: UUID,
    action: str,
    expected_status: str,
    reason_code: str,
    now: datetime | None = None,
) -> Organization:
    instant = _utc(now)
    _require_platform_admin(actor)
    normalized_action = action.strip().upper()
    transition = _VERIFICATION_TRANSITIONS.get(normalized_action)
    if normalized_action == "SUBMITTED" or transition is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid verification action")
    organization = _lock_platform_organization(db, organization_public_id)
    expected = expected_status.strip().upper()
    if (
        organization.verification_status != expected
        or expected not in transition["from"]
    ):
        raise HTTPException(status.HTTP_409_CONFLICT, "Verification state changed")
    identifier = _primary_identifier(db, organization.id)
    reason = _reason(reason_code)
    destination = str(transition["to"])
    organization.verification_status = destination
    organization.verification_changed_at = instant
    organization.updated_at = instant
    _verification_event(
        db,
        organization=organization,
        identifier=identifier,
        actor=actor,
        event_type=normalized_action,
        from_status=expected,
        to_status=destination,
        reason_code=reason,
        now=instant,
    )
    if destination in {
        OrganizationVerificationStatus.EXPIRED.value,
        OrganizationVerificationStatus.REVOKED.value,
    }:
        # The organization row is already locked, so eligibility loss and
        # publication withholding commit atomically.
        from app.services.employer_job_publication_service import (
            withhold_publications_for_organization,
        )

        withhold_publications_for_organization(
            db,
            organization=organization,
            actor_user_id=actor.id,
            reason_code=f"VERIFICATION_{destination}",
            now=instant,
        )
    db.flush()
    return organization


def request_lifecycle_change(
    db: Session,
    *,
    actor: User,
    organization_public_id: UUID,
    requested_status: str,
    reason_code: str,
    now: datetime | None = None,
) -> None:
    instant = _utc(now)
    requested = requested_status.strip().upper()
    if requested not in {OrganizationLifecycle.SUSPENDED.value, OrganizationLifecycle.CLOSED.value}:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid lifecycle request")
    access = authorize_organization(
        db,
        user_id=actor.id,
        organization_public_id=organization_public_id,
        permission=OrganizationPermission.REQUEST_LIFECYCLE,
        for_update=True,
    )
    db.add(
        OrganizationAuditEvent(
            organization_id=access.organization.id,
            actor_user_id=actor.id,
            event_type="LIFECYCLE_CHANGE_REQUESTED",
            outcome="SUCCESS",
            redacted_metadata={
                "from": access.organization.lifecycle_status,
                "requested": requested,
                "reason": _reason(reason_code),
            },
            occurred_at=instant,
        )
    )
    db.flush()


def transition_lifecycle(
    db: Session,
    *,
    actor: User,
    organization_public_id: UUID,
    expected_status: str,
    target_status: str,
    reason_code: str,
    now: datetime | None = None,
) -> Organization:
    instant = _utc(now)
    _require_platform_admin(actor)
    expected = expected_status.strip().upper()
    target = target_status.strip().upper()
    organization = _lock_platform_organization(db, organization_public_id)
    if (
        organization.lifecycle_status != expected
        or target not in _LIFECYCLE_TRANSITIONS.get(expected, set())
    ):
        raise HTTPException(status.HTTP_409_CONFLICT, "Organization lifecycle changed")
    if expected == OrganizationLifecycle.CLOSED.value and target == OrganizationLifecycle.ACTIVE.value:
        # Historical migration-boundary tests stop before R13.1.  The
        # irreversible guard is additive and only applies once its evidence
        # table exists; older schemas retain their original lifecycle contract.
        bind = db.get_bind()
        if bind is not None and inspect(bind).has_table("r13_privacy_requests"):
            closure_evidence = (
                db.query(R13PrivacyRequest.id)
                .filter(
                    R13PrivacyRequest.organization_id == organization.id,
                    R13PrivacyRequest.request_kind == "CLOSE_ORGANIZATION",
                )
                .first()
            )
            if closure_evidence is not None:
                raise HTTPException(status.HTTP_409_CONFLICT, "Organization closure is irreversible")
    reason = _reason(reason_code)
    organization.lifecycle_status = target
    organization.lifecycle_changed_at = instant
    organization.updated_at = instant
    db.add(
        OrganizationAuditEvent(
            organization_id=organization.id,
            actor_user_id=actor.id,
            event_type="ORGANIZATION_LIFECYCLE_CHANGED",
            outcome="SUCCESS",
            redacted_metadata={
                "from": expected,
                "to": target,
                "reason": reason,
            },
            occurred_at=instant,
        )
    )
    if target in {
        OrganizationLifecycle.SUSPENDED.value,
        OrganizationLifecycle.CLOSED.value,
    }:
        from app.services.employer_job_publication_service import (
            withhold_publications_for_organization,
        )

        withhold_publications_for_organization(
            db,
            organization=organization,
            actor_user_id=actor.id,
            reason_code=f"ORGANIZATION_{target}",
            now=instant,
        )
    db.flush()
    return organization


def recruitment_capability_eligible(
    organization: Organization, *, now: datetime | None = None
) -> bool:
    """Require active state and a current, time-bounded verification epoch."""
    instant = _utc(now)
    if organization.verification_changed_at is None:
        return False
    verified_at = _utc(organization.verification_changed_at)
    return (
        organization.lifecycle_status == OrganizationLifecycle.ACTIVE.value
        and organization.verification_status
        == OrganizationVerificationStatus.VERIFIED.value
        and verified_at <= instant
        and instant
        < verified_at
        + timedelta(days=settings.EMPLOYER_VERIFICATION_VALIDITY_DAYS)
    )
