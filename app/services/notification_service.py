"""Owner- and tenant-scoped in-app notification reads."""

from __future__ import annotations

import base64
import binascii
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.models.organization import Organization, OrganizationMembership, OrganizationMembershipStatus
from app.models.r13 import R13Notification
from app.models.r13 import R13PrivacySubjectState


MAX_NOTIFICATION_PAGE = 50
_TEMPLATE_PARAMETERS: dict[str, frozenset[str]] = {
    "PRIVACY_EXPORT_READY": frozenset({"request_version"}),
    "PRIVACY_REQUEST_COMPLETED": frozenset({"request_kind", "request_version"}),
    "ORGANIZATION_CLOSURE_REVIEW": frozenset({"organization_state"}),
    "ORGANIZATION_CLOSURE_COMPLETED": frozenset({"organization_state"}),
    "PAYMENT_RECONCILIATION_REQUIRED": frozenset({"processing_state"}),
    "RECONCILIATION_REVIEWED": frozenset({"processing_state", "decision"}),
    "SUBSCRIPTION_STATUS_UPDATED": frozenset({"subscription_state"}),
    "EMAIL_VERIFICATION_READY": frozenset({"challenge_version"}),
    "SECURITY_NOTICE": frozenset({"reason_code"}),
}


def create_notification(
    db: Session,
    *,
    user_id: int,
    template_code: str,
    parameters: dict[str, object],
    notification_kind: str,
    now: datetime | None = None,
    organization_id: int | None = None,
    source_task_id: int | None = None,
    expires_at: datetime | None = None,
) -> R13Notification | None:
    """Create one sanitized server-generated notice, or return an existing dedup."""
    allowed = _TEMPLATE_PARAMETERS.get(template_code)
    if allowed is None or notification_kind not in {"SECURITY", "ACCOUNT", "ORGANIZATION", "BILLING", "LEARNING", "SYSTEM"}:
        raise ValueError("Notification template is invalid")
    if set(parameters) != allowed or any(not isinstance(key, str) or not isinstance(value, (str, int, bool)) for key, value in parameters.items()):
        raise ValueError("Notification parameters are invalid")
    if any(len(str(value)) > 120 for value in parameters.values()):
        raise ValueError("Notification parameters are invalid")
    moment = now or datetime.now(UTC)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    if expires_at is not None and expires_at <= moment:
        raise ValueError("Notification expiry is invalid")
    subject_state = db.query(R13PrivacySubjectState).filter(R13PrivacySubjectState.subject_user_id == user_id).one_or_none()
    if subject_state is not None and subject_state.state != "ACTIVE":
        return None
    if organization_id is not None:
        eligible = (
            db.query(OrganizationMembership.id)
            .join(Organization, Organization.id == OrganizationMembership.organization_id)
            .filter(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.user_id == user_id,
                OrganizationMembership.status == OrganizationMembershipStatus.ACTIVE.value,
                Organization.lifecycle_status.in_(("DRAFT", "ACTIVE")),
            )
            .first()
        )
        if eligible is None:
            return None
    if source_task_id is not None:
        existing = (
            db.query(R13Notification)
            .filter(R13Notification.source_task_id == source_task_id, R13Notification.user_id == user_id)
            .one_or_none()
        )
        if existing is not None:
            return existing
    row = R13Notification(
        user_id=user_id,
        organization_id=organization_id,
        notification_kind=notification_kind,
        template_code=template_code,
        parameters=parameters,
        state="UNREAD",
        source_task_id=source_task_id,
        created_at=moment,
        expires_at=expires_at,
    )
    db.add(row)
    db.flush()
    return row


def _decode_cursor(value: str | None) -> int | None:
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > 128:
        raise ValueError("Notification cursor is invalid")
    try:
        decoded = base64.urlsafe_b64decode(value.encode("ascii") + b"=" * (-len(value) % 4)).decode("ascii")
        number = int(decoded)
    except (ValueError, UnicodeError, binascii.Error):
        raise ValueError("Notification cursor is invalid") from None
    if number <= 0:
        raise ValueError("Notification cursor is invalid")
    return number


def _encode_cursor(value: int) -> str:
    return base64.urlsafe_b64encode(str(value).encode("ascii")).decode("ascii").rstrip("=")


def list_notifications(
    db: Session,
    *,
    user_id: int,
    limit: int = 25,
    cursor: str | None = None,
    organization_id: int | None = None,
    now: datetime | None = None,
) -> tuple[list[R13Notification], str | None]:
    if isinstance(limit, bool) or not 1 <= limit <= MAX_NOTIFICATION_PAGE:
        raise ValueError("Notification limit is invalid")
    after_id = _decode_cursor(cursor)
    moment = now or datetime.now(UTC)
    query = db.query(R13Notification).filter(R13Notification.user_id == user_id)
    if organization_id is not None:
        eligible = (
            db.query(OrganizationMembership.id)
            .join(Organization, Organization.id == OrganizationMembership.organization_id)
            .filter(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.user_id == user_id,
                OrganizationMembership.status == OrganizationMembershipStatus.ACTIVE.value,
                Organization.lifecycle_status.in_(("DRAFT", "ACTIVE")),
            )
            .first()
        )
        if eligible is None:
            return [], None
        query = query.filter(R13Notification.organization_id == organization_id)
    else:
        # A tenant notification is never returned in a candidate/global read.
        query = query.filter(R13Notification.organization_id.is_(None))
    query = query.filter((R13Notification.expires_at.is_(None)) | (R13Notification.expires_at > moment))
    if after_id is not None:
        query = query.filter(R13Notification.id < after_id)
    rows = query.order_by(R13Notification.id.desc()).limit(limit + 1).all()
    next_cursor = _encode_cursor(rows[limit].id) if len(rows) > limit else None
    return rows[:limit], next_cursor


def transition_notification(
    db: Session,
    *,
    user_id: int,
    public_id,
    target_state: str,
    now: datetime | None = None,
) -> R13Notification:
    if target_state not in {"READ", "DISMISSED"}:
        raise ValueError("Notification state is invalid")
    moment = now or datetime.now(UTC)
    row = (
        db.query(R13Notification)
        .filter(R13Notification.public_id == public_id, R13Notification.user_id == user_id)
        .with_for_update()
        .first()
    )
    if row is None:
        raise LookupError("Notification is unavailable")
    subject_state = db.query(R13PrivacySubjectState).filter(R13PrivacySubjectState.subject_user_id == user_id).one_or_none()
    if subject_state is not None and subject_state.state != "ACTIVE":
        raise LookupError("Notification is unavailable")
    if row.organization_id is not None:
        eligible = (
            db.query(OrganizationMembership.id)
            .join(Organization, Organization.id == OrganizationMembership.organization_id)
            .filter(
                OrganizationMembership.organization_id == row.organization_id,
                OrganizationMembership.user_id == user_id,
                OrganizationMembership.status == OrganizationMembershipStatus.ACTIVE.value,
                Organization.lifecycle_status.in_(("DRAFT", "ACTIVE")),
            )
            .first()
        )
        if eligible is None:
            raise LookupError("Notification is unavailable")
    if row.expires_at is not None and row.expires_at <= moment:
        row.state = "EXPIRED"
        db.flush()
        return row
    if row.state == "UNREAD" and target_state == "READ":
        row.state = "READ"
        row.read_at = moment
    elif target_state == "DISMISSED" and row.state in {"UNREAD", "READ"}:
        row.state = "DISMISSED"
        row.dismissed_at = moment
    db.flush()
    return row
