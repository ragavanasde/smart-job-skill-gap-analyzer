"""Actor-bound, offline administrative payment reconciliation."""

from __future__ import annotations

import base64
import binascii
from datetime import UTC, datetime, timedelta
import hashlib
import json
from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.r13 import R13ReconciliationCommand, R13ReconciliationEvent
from app.models.subscription import PaymentEvent, PaymentEventProcessing, Subscription
from app.models.user import User
from app.schemas.reconciliation import ReconciliationActionCreate
from app.services.payment_webhook_service import _lock_subscription_owner
from app.services.notification_service import create_notification


MAX_RECONCILIATION_PAGE = 50
_ACTIONS = frozenset({"ACKNOWLEDGE", "MARK_REVIEWED", "KEEP_RECONCILIATION_REQUIRED", "REJECT_EVIDENCE"})
_STATES = frozenset({"UNSEEN", "PROCESSING", "APPLIED", "NOOP_STALE", "RECONCILIATION_REQUIRED", "REJECTED"})


def _now(value: datetime | None = None) -> datetime:
    instant = value or datetime.now(UTC)
    return instant if instant.tzinfo is not None else instant.replace(tzinfo=UTC)


def _next(previous: datetime, requested: datetime) -> datetime:
    moment = _now(requested)
    previous = _now(previous)
    return moment if moment > previous else previous + timedelta(microseconds=1)


def _digest(payload: dict[str, object]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()).hexdigest()


def _decode_cursor(value: str | None) -> int | None:
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > 128:
        raise ValueError("Reconciliation cursor is invalid")
    try:
        number = int(base64.urlsafe_b64decode(value.encode("ascii") + b"=" * (-len(value) % 4)).decode("ascii"))
    except (ValueError, UnicodeError, binascii.Error):
        raise ValueError("Reconciliation cursor is invalid") from None
    if number <= 0:
        raise ValueError("Reconciliation cursor is invalid")
    return number


def _encode_cursor(value: int) -> str:
    return base64.urlsafe_b64encode(str(value).encode()).decode().rstrip("=")


def _item(event: PaymentEvent, processing: PaymentEventProcessing, subscription: Subscription) -> dict[str, object]:
    return {
        "payment_event_id": event.id,
        "subscription_public_id": str(subscription.public_id),
        "event_kind": event.event_kind,
        "processing_state": processing.state,
        "processing_version": processing.state_version,
        "reason_code": processing.last_error_code,
        "amount_minor": event.amount_minor,
        "currency": event.currency,
        "occurred_at": event.occurred_at,
        "received_at": event.received_at,
    }


def list_reconciliation(db: Session, *, limit: int = 25, cursor: str | None = None) -> tuple[list[dict[str, object]], str | None]:
    if isinstance(limit, bool) or not 1 <= limit <= MAX_RECONCILIATION_PAGE:
        raise ValueError("Reconciliation limit is invalid")
    after = _decode_cursor(cursor)
    query = (
        db.query(PaymentEvent, PaymentEventProcessing, Subscription)
        .join(PaymentEventProcessing, PaymentEventProcessing.payment_event_id == PaymentEvent.id)
        .join(Subscription, Subscription.id == PaymentEvent.subscription_id)
        .filter(PaymentEventProcessing.state == "RECONCILIATION_REQUIRED")
    )
    if after is not None:
        query = query.filter(PaymentEvent.id < after)
    rows = query.order_by(PaymentEvent.id.desc()).limit(limit + 1).all()
    next_cursor = _encode_cursor(rows[limit][0].id) if len(rows) > limit else None
    return [_item(event, processing, subscription) for event, processing, subscription in rows[:limit]], next_cursor


def apply_reconciliation_action(
    db: Session,
    *,
    actor_id: int,
    payment_event_id: int,
    payload: ReconciliationActionCreate,
    now: datetime | None = None,
) -> tuple[dict[str, object], bool]:
    instant = _now(now)
    if payload.action_code not in _ACTIONS or payload.expected_processing_state not in _STATES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid reconciliation action")
    canonical = payload.model_dump(mode="json")
    payload_digest = _digest(canonical)
    # Resolve the immutable event without taking a lock, then acquire the
    # aggregate locks in the shared order: owner, subscription, event,
    # processing, and finally actor/idempotency command identity.  This lets
    # an exact retry wait for the winner instead of racing the unique index.
    event = db.query(PaymentEvent).filter(PaymentEvent.id == payment_event_id).one_or_none()
    if event is None or event.subscription_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Reconciliation evidence is unavailable")
    subscription = db.query(Subscription).filter(Subscription.id == event.subscription_id).one()
    _lock_subscription_owner(db, subscription)
    subscription = db.query(Subscription).filter(Subscription.id == event.subscription_id).with_for_update().one()
    event = db.query(PaymentEvent).filter(PaymentEvent.id == payment_event_id).with_for_update().one()
    processing = db.query(PaymentEventProcessing).filter(PaymentEventProcessing.payment_event_id == payment_event_id).with_for_update().one_or_none()
    if processing is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Reconciliation processing state is unavailable")
    existing = (
        db.query(R13ReconciliationCommand)
        .filter(R13ReconciliationCommand.actor_user_id == actor_id, R13ReconciliationCommand.idempotency_key == payload.idempotency_key)
        .with_for_update()
        .one_or_none()
    )
    if existing is not None:
        if existing.payload_digest != payload_digest or existing.payment_event_id != payment_event_id:
            raise HTTPException(status.HTTP_409_CONFLICT, "Reconciliation idempotency conflict")
        return {
            "command_public_id": str(existing.public_id), "action_code": existing.action_code,
            "command_state": existing.command_state, "payment_event_id": payment_event_id,
            "processing_state": processing.state, "processing_version": processing.state_version,
            "replayed": True,
        }, True
    if processing.state != payload.expected_processing_state or processing.state_version != payload.expected_processing_version:
        raise HTTPException(status.HTTP_409_CONFLICT, "Reconciliation processing version is stale")
    if processing.state != "RECONCILIATION_REQUIRED":
        raise HTTPException(status.HTTP_409_CONFLICT, "Only reconciliation-required evidence may be reviewed")
    owner_user_id = subscription.user_id
    owner_organization_id = subscription.organization_id
    if owner_user_id is None and owner_organization_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Subscription owner is unavailable")
    command = R13ReconciliationCommand(
        public_id=uuid4(), actor_user_id=actor_id, user_id=owner_user_id,
        organization_id=owner_organization_id, subscription_id=subscription.id,
        payment_event_id=event.id, action_code=payload.action_code,
        reason_code=payload.reason_code, expected_processing_state=payload.expected_processing_state,
        expected_processing_version=payload.expected_processing_version,
        idempotency_key=payload.idempotency_key, payload_digest=payload_digest,
        command_state="PENDING", command_version=1, created_at=instant, updated_at=instant,
    )
    db.add(command)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        replay = db.query(R13ReconciliationCommand).filter(R13ReconciliationCommand.actor_user_id == actor_id, R13ReconciliationCommand.idempotency_key == payload.idempotency_key).one_or_none()
        if replay is not None and replay.payload_digest == payload_digest and replay.payment_event_id == payment_event_id:
            processing = db.query(PaymentEventProcessing).filter(PaymentEventProcessing.payment_event_id == payment_event_id).one()
            return {"command_public_id": str(replay.public_id), "action_code": replay.action_code, "command_state": replay.command_state, "payment_event_id": payment_event_id, "processing_state": processing.state, "processing_version": processing.state_version, "replayed": True}, True
        raise HTTPException(status.HTTP_409_CONFLICT, "Reconciliation command conflicts with current state") from None

    from_state = processing.state
    from_version = processing.state_version
    processing.state_version += 1
    processing.updated_at = _next(processing.updated_at, instant)
    if payload.action_code == "REJECT_EVIDENCE":
        processing.state = "REJECTED"
        processing.last_error_code = "ADMIN_REJECTED_EVIDENCE"
        event_type = "EVIDENCE_REJECTED"
    elif payload.action_code == "MARK_REVIEWED":
        processing.last_error_code = "ADMIN_REVIEWED"
        event_type = "REVIEWED"
    elif payload.action_code == "KEEP_RECONCILIATION_REQUIRED":
        processing.last_error_code = "ADMIN_KEPT_RECONCILIATION_REQUIRED"
        event_type = "KEPT_RECONCILIATION_REQUIRED"
    else:
        processing.last_error_code = "ADMIN_ACKNOWLEDGED"
        event_type = "ACKNOWLEDGED"
    db.add(R13ReconciliationEvent(
        command_id=command.id, payment_event_id=event.id, subscription_id=subscription.id,
        actor_user_id=actor_id, event_type=event_type, from_processing_state=from_state,
        to_processing_state=processing.state, from_processing_version=from_version,
        to_processing_version=processing.state_version, reason_code=payload.reason_code,
        occurred_at=instant,
    ))
    if owner_user_id is not None:
        create_notification(
            db,
            user_id=owner_user_id,
            template_code="RECONCILIATION_REVIEWED",
            parameters={"processing_state": processing.state, "decision": payload.action_code},
            notification_kind="BILLING",
            now=instant,
        )
    elif owner_organization_id is not None:
        from app.models.organization import OrganizationMembership, OrganizationMembershipStatus, OrganizationRole
        owner = (
            db.query(OrganizationMembership.user_id)
            .filter(
                OrganizationMembership.organization_id == owner_organization_id,
                OrganizationMembership.role == OrganizationRole.OWNER.value,
                OrganizationMembership.status == OrganizationMembershipStatus.ACTIVE.value,
            )
            .order_by(OrganizationMembership.user_id)
            .first()
        )
        if owner is not None:
            create_notification(
                db,
                user_id=owner[0],
                organization_id=owner_organization_id,
                template_code="RECONCILIATION_REVIEWED",
                parameters={"processing_state": processing.state, "decision": payload.action_code},
                notification_kind="BILLING",
                now=instant,
            )
    command.command_state = "APPLIED"
    command.command_version += 1
    command.updated_at = _next(command.updated_at, instant)
    command.completed_at = command.updated_at
    db.flush()
    return {"command_public_id": str(command.public_id), "action_code": command.action_code, "command_state": command.command_state, "payment_event_id": payment_event_id, "processing_state": processing.state, "processing_version": processing.state_version, "replayed": False}, False
