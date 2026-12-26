"""R13.3 organization closure on the existing privacy/task boundary.

Closure is deliberately implemented without a new migration.  Organizations
and memberships already have trigger-protected timestamps; an opaque digest of
the server-owned row state is the optimistic version token returned to the
owner.  The privacy request and durable organization task retain the immutable
command identity while the organization lifecycle change revokes employer
access immediately.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import hashlib
import json
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.employer_job import EmployerJobSubmissionDisclosure
from app.models.organization import (
    Organization,
    OrganizationLifecycle,
    OrganizationMembership,
    OrganizationRole,
    OrganizationMembershipStatus,
)
from app.models.r13 import R13PrivacyRequest, R13PrivacyRequestEvent, R13TaskIntent
from app.models.subscription import Subscription
from app.schemas.organization import OrganizationClosureRequest
from app.services.durable_task_service import (
    TaskOutcome,
    TaskOutcomeKind,
    assert_side_effect_lease,
    complete_task,
    enqueue_task,
)
from app.services.employer_job_publication_service import withhold_publications_for_organization
from app.services.notification_service import create_notification


_ACTIVE_TASK_STATES = frozenset({"QUEUED", "LEASED", "RETRY_WAIT"})
_FINANCIAL_STATES = frozenset(
    {"PENDING", "ACTIVE", "PAST_DUE", "CANCEL_AT_PERIOD_END", "RECONCILIATION_REQUIRED"}
)
_REASON_PATTERN = r"^[A-Z][A-Z0-9_]{1,79}$"


def _utc(value: datetime | None = None) -> datetime:
    instant = value or datetime.now(UTC)
    if instant.tzinfo is None:
        raise ValueError("Organization closure timestamps must be timezone-aware")
    return instant.astimezone(UTC)


def _next_time(previous: datetime | None, now: datetime) -> datetime:
    moment = _utc(now)
    if previous is None or moment > previous:
        return moment
    return previous + timedelta(microseconds=1)


def _reason(value: str) -> str:
    normalized = value.strip().upper()
    import re

    if re.fullmatch(_REASON_PATTERN, normalized) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid reason code")
    return normalized


def _version_digest(*values: object) -> str:
    rendered = json.dumps(values, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(rendered.encode("utf-8")).hexdigest()


def organization_version(organization: Organization) -> str:
    return _version_digest(
        "organization-v1",
        organization.id,
        organization.lifecycle_status,
        organization.verification_status,
        _utc(organization.updated_at).isoformat(),
    )


def membership_version(membership: OrganizationMembership) -> str:
    return _version_digest(
        "membership-v1",
        membership.organization_id,
        membership.id,
        membership.user_id,
        membership.role,
        membership.status,
        _utc(membership.updated_at).isoformat(),
    )


def _owner_context(
    db: Session,
    *,
    user_id: int,
    organization_public_id: UUID,
    for_update: bool,
) -> tuple[Organization, OrganizationMembership]:
    query = db.query(Organization).filter(Organization.public_id == organization_public_id)
    if for_update:
        query = query.populate_existing().with_for_update()
    organization = query.one_or_none()
    if organization is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization is unavailable")
    membership_query = db.query(OrganizationMembership).filter(
        OrganizationMembership.organization_id == organization.id,
        OrganizationMembership.user_id == user_id,
        OrganizationMembership.role == OrganizationRole.OWNER.value,
        OrganizationMembership.status == OrganizationMembershipStatus.ACTIVE.value,
    )
    if for_update:
        membership_query = membership_query.populate_existing().with_for_update()
    membership = membership_query.one_or_none()
    if membership is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization is unavailable")
    return organization, membership


def _financial_reconciliation_required(db: Session, organization_id: int) -> bool:
    return (
        db.query(Subscription.id)
        .filter(
            Subscription.organization_id == organization_id,
            Subscription.status.in_(_FINANCIAL_STATES),
        )
        .first()
        is not None
    )


def _serialize(
    row: R13PrivacyRequest,
    organization: Organization,
    membership: OrganizationMembership,
    financial_reconciliation_required: bool,
) -> dict[str, object]:
    return {
        "public_id": row.public_id,
        "request_kind": row.request_kind,
        "state": row.state,
        "state_version": row.state_version,
        "lifecycle_status": organization.lifecycle_status,
        "financial_reconciliation_required": financial_reconciliation_required,
        "organization_version": organization_version(organization),
        "membership_version": membership_version(membership),
        "created_at": row.created_at,
        "updated_at": row.updated_at,
        "completed_at": row.completed_at,
    }


def _event(
    db: Session,
    row: R13PrivacyRequest,
    *,
    actor_id: int,
    from_state: str | None,
    now: datetime,
    reason: str,
) -> None:
    db.add(
        R13PrivacyRequestEvent(
            request_id=row.id,
            subject_user_id=None,
            organization_id=row.organization_id,
            requested_by_user_id=row.requested_by_user_id,
            actor_user_id=actor_id,
            event_type=row.state,
            from_state=from_state,
            to_state=row.state,
            from_version=row.state_version - 1 if from_state is not None else None,
            to_version=row.state_version,
            reason_code=reason,
            occurred_at=now,
        )
    )


def _cancel_sensitive_tasks(db: Session, *, organization_id: int, now: datetime, keep_task_id: int | None) -> int:
    rows = (
        db.query(R13TaskIntent)
        .filter(
            R13TaskIntent.organization_id == organization_id,
            R13TaskIntent.state.in_(_ACTIVE_TASK_STATES),
            R13TaskIntent.task_kind != "PAYMENT_RECONCILIATION_REMINDER",
        )
        .with_for_update()
        .all()
    )
    count = 0
    for task in rows:
        if keep_task_id is not None and task.id == keep_task_id:
            continue
        terminal = _next_time(task.updated_at, now)
        task.state = "CANCELLED"
        task.lease_owner = None
        task.lease_expires_at = None
        task.payload_ciphertext = None
        task.payload_key_version = None
        task.outcome_code = "ORGANIZATION_CLOSURE"
        task.failure_class = "ORGANIZATION_CLOSURE"
        task.terminal_at = terminal
        task.updated_at = terminal
        count += 1
    return count


def _revoke_disclosures(db: Session, *, organization_id: int) -> int:
    rows = (
        db.query(EmployerJobSubmissionDisclosure)
        .filter(EmployerJobSubmissionDisclosure.organization_id == organization_id)
        .with_for_update()
        .all()
    )
    for row in rows:
        db.delete(row)
    return len(rows)


def closure_state(db: Session, *, user_id: int, organization_public_id: UUID) -> dict[str, object]:
    organization, membership = _owner_context(
        db, user_id=user_id, organization_public_id=organization_public_id, for_update=False
    )
    active_request = (
        db.query(R13PrivacyRequest)
        .filter(
            R13PrivacyRequest.organization_id == organization.id,
            R13PrivacyRequest.request_kind == "CLOSE_ORGANIZATION",
            R13PrivacyRequest.state.in_(("REQUESTED", "PROCESSING")),
        )
        .order_by(R13PrivacyRequest.id.desc())
        .first()
    )
    return {
        "public_id": organization.public_id,
        "lifecycle_status": organization.lifecycle_status,
        "role": membership.role,
        "can_request": organization.lifecycle_status in {OrganizationLifecycle.ACTIVE.value},
        "organization_version": organization_version(organization),
        "membership_version": membership_version(membership),
        "active_request_state": active_request.state if active_request else None,
    }


def request_closure(
    db: Session,
    *,
    user_id: int,
    organization_public_id: UUID,
    payload: OrganizationClosureRequest,
    now: datetime | None = None,
) -> tuple[dict[str, object], bool]:
    instant = _utc(now)
    organization, membership = _owner_context(
        db, user_id=user_id, organization_public_id=organization_public_id, for_update=True
    )
    reason = _reason(payload.reason_code)
    canonical = {
        "request_kind": "CLOSE_ORGANIZATION",
        "organization_public_id": str(organization.public_id),
        "expected_organization_version": payload.expected_organization_version,
        "expected_membership_version": payload.expected_membership_version,
        "reason_code": reason,
    }
    payload_digest = hashlib.sha256(
        json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    existing = (
        db.query(R13PrivacyRequest)
        .filter(
            R13PrivacyRequest.requested_by_user_id == user_id,
            R13PrivacyRequest.request_kind == "CLOSE_ORGANIZATION",
            R13PrivacyRequest.idempotency_key == payload.idempotency_key,
        )
        .with_for_update()
        .first()
    )
    if existing is not None:
        if existing.organization_id != organization.id or existing.payload_digest != payload_digest:
            raise HTTPException(status.HTTP_409_CONFLICT, "Organization closure idempotency conflict")
        return _serialize(
            existing,
            organization,
            membership,
            _financial_reconciliation_required(db, organization.id),
        ), False
    if organization.lifecycle_status != OrganizationLifecycle.ACTIVE.value:
        raise HTTPException(status.HTTP_409_CONFLICT, "Organization closure is unavailable")
    if organization.verification_status != "VERIFIED":
        raise HTTPException(status.HTTP_409_CONFLICT, "Verified organization is required")
    if payload.expected_organization_version != organization_version(organization):
        raise HTTPException(status.HTTP_409_CONFLICT, "Organization version is stale")
    if payload.expected_membership_version != membership_version(membership):
        raise HTTPException(status.HTTP_409_CONFLICT, "Membership version is stale")
    public_id = uuid4()
    financial_reconciliation_required = _financial_reconciliation_required(db, organization.id)
    try:
        task, _ = enqueue_task(
            db,
            task_kind="ORGANIZATION_CLOSURE",
            handler_key="r13.3.organization_closure",
            deduplication_key=f"organization-closure:{public_id}",
            side_effect_key=f"organization-closure-effect:{organization.public_id}",
            aggregate_type="organization_closure",
            aggregate_id=str(public_id),
            payload={
                "request_public_id": str(public_id),
                "organization_public_id": str(organization.public_id),
            },
            organization_id=organization.id,
            now=instant,
        )
        row = R13PrivacyRequest(
            public_id=public_id,
            organization_id=organization.id,
            request_kind="CLOSE_ORGANIZATION",
            state="REQUESTED",
            requested_by_user_id=user_id,
            idempotency_key=payload.idempotency_key,
            payload_digest=payload_digest,
            state_version=1,
            reason_code=reason,
            result_task_id=task.id,
            created_at=instant,
            updated_at=instant,
        )
        db.add(row)
        # The organization row is locked before all tenant side effects.
        organization.lifecycle_status = OrganizationLifecycle.CLOSED.value
        organization.lifecycle_changed_at = _next_time(organization.lifecycle_changed_at, instant)
        organization.updated_at = _next_time(organization.updated_at, instant)
        withhold_publications_for_organization(
            db,
            organization=organization,
            actor_user_id=user_id,
            reason_code="ORGANIZATION_CLOSED",
            now=organization.lifecycle_changed_at,
        )
        _revoke_disclosures(db, organization_id=organization.id)
        _cancel_sensitive_tasks(db, organization_id=organization.id, now=instant, keep_task_id=task.id)
        db.flush()
        _event(db, row, actor_id=user_id, from_state=None, now=instant, reason=reason)
        db.flush()
    except IntegrityError:
        db.rollback()
        existing = (
            db.query(R13PrivacyRequest)
            .filter(
                R13PrivacyRequest.requested_by_user_id == user_id,
                R13PrivacyRequest.request_kind == "CLOSE_ORGANIZATION",
                R13PrivacyRequest.idempotency_key == payload.idempotency_key,
            )
            .first()
        )
        if existing is not None and existing.payload_digest == payload_digest:
            organization, membership = _owner_context(
                db, user_id=user_id, organization_public_id=organization_public_id, for_update=False
            )
            return _serialize(existing, organization, membership, _financial_reconciliation_required(db, organization.id)), False
        raise HTTPException(status.HTTP_409_CONFLICT, "Organization closure conflicts with current state") from None
    return _serialize(row, organization, membership, financial_reconciliation_required), True


def process_closure_task(
    db: Session,
    *,
    task_id: int,
    owner: str,
    generation: int,
    now: datetime | None = None,
) -> dict[str, object]:
    instant = _utc(now)
    task = db.query(R13TaskIntent).filter(R13TaskIntent.id == task_id).one()
    if task.organization_id is None or task.task_kind != "ORGANIZATION_CLOSURE":
        raise HTTPException(status.HTTP_409_CONFLICT, "Organization closure task is invalid")
    organization = (
        db.query(Organization)
        .filter(Organization.id == task.organization_id)
        .with_for_update()
        .one()
    )
    task = db.query(R13TaskIntent).filter(R13TaskIntent.id == task_id).with_for_update().one()
    assert_side_effect_lease(task, owner=owner, generation=generation, now=instant)
    request = (
        db.query(R13PrivacyRequest)
        .filter(
            R13PrivacyRequest.public_id == UUID(task.aggregate_id),
            R13PrivacyRequest.organization_id == organization.id,
            R13PrivacyRequest.request_kind == "CLOSE_ORGANIZATION",
        )
        .with_for_update()
        .one_or_none()
    )
    if request is None or organization.lifecycle_status != OrganizationLifecycle.CLOSED.value:
        outcome = TaskOutcome(TaskOutcomeKind.PERMANENT, failure_class="CLOSURE_STATE_INVALID")
        complete_task(db, task_id=task.id, owner=owner, generation=generation, outcome=outcome, now=instant)
        raise HTTPException(status.HTTP_409_CONFLICT, "Organization closure state is invalid")
    if request.state == "REQUESTED":
        request.state = "PROCESSING"
        request.state_version += 1
        request.updated_at = _next_time(request.updated_at, instant)
        _event(db, request, actor_id=request.requested_by_user_id, from_state="REQUESTED", now=request.updated_at, reason="CLOSURE_PROCESSING")
        db.flush()
    if request.state == "PROCESSING":
        request.state = "COMPLETED"
        request.state_version += 1
        request.updated_at = _next_time(request.updated_at, instant)
        request.completed_at = request.updated_at
        request.receipt_version = 1
        request.receipt_digest = hashlib.sha256(
            json.dumps(
                {"request": str(request.public_id), "organization": str(organization.public_id), "state": "COMPLETED"},
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        _event(db, request, actor_id=request.requested_by_user_id, from_state="PROCESSING", now=request.updated_at, reason="CLOSURE_COMPLETED")
        create_notification(
            db,
            user_id=request.requested_by_user_id,
            template_code="ORGANIZATION_CLOSURE_COMPLETED",
            parameters={"organization_state": "CLOSED"},
            notification_kind="ORGANIZATION",
            now=request.updated_at,
            source_task_id=task.id,
        )
        db.flush()
    complete_task(
        db,
        task_id=task.id,
        owner=owner,
        generation=generation,
        outcome=TaskOutcome(TaskOutcomeKind.ACCEPTED, result_digest=request.receipt_digest),
        now=instant,
    )
    return {"public_id": request.public_id, "state": request.state}
