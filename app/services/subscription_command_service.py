"""R12.2 durable offline checkout and cancellation commands.

This service deliberately uses migration-18's existing subscription and command
tables.  It commits each durable boundary before calling the adapter and never
holds a database transaction across that call.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import hashlib
import json
import re
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.organization import (
    Organization,
    OrganizationMembership,
    OrganizationMembershipStatus,
    OrganizationRole,
)
from app.models.subscription import Subscription, SubscriptionCommand, SubscriptionPlan
from app.models.user import Role, User
from app.services.payment_adapter import (
    AdapterResult,
    AmbiguousProviderFailure,
    DefinitiveProviderFailure,
    PaymentAdapter,
    default_payment_adapter,
    ensure_offline_payment_context,
)


_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,119}$")
_REFERENCE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,179}$")
_CURRENT = (
    "PENDING",
    "ACTIVE",
    "PAST_DUE",
    "CANCEL_AT_PERIOD_END",
    "RECONCILIATION_REQUIRED",
)
_COMMAND_TRANSITIONS = {
    # CREATED -> UNKNOWN is the explicit recovery path when a worker dies
    # after durable command creation but before it can mark the adapter call
    # as requested.  It prevents a later retry from silently issuing a second
    # provider operation.
    "CREATED": frozenset({"PROVIDER_REQUESTED", "UNKNOWN"}),
    "PROVIDER_REQUESTED": frozenset({"SUCCEEDED", "FAILED", "UNKNOWN"}),
    "UNKNOWN": frozenset({"SUCCEEDED", "FAILED"}),
    "SUCCEEDED": frozenset(),
    "FAILED": frozenset(),
}


@dataclass(frozen=True)
class CommandResult:
    command: SubscriptionCommand
    subscription: Subscription
    replayed: bool = False


def _now(value: datetime | None = None) -> datetime:
    instant = value or datetime.now(UTC)
    if instant.tzinfo is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid command timestamp")
    return instant.astimezone(UTC)


def _after(previous: datetime | None, candidate: datetime) -> datetime:
    if previous is None:
        return candidate
    previous = previous if previous.tzinfo else previous.replace(tzinfo=UTC)
    if candidate > previous:
        return candidate
    from datetime import timedelta

    return previous + timedelta(microseconds=1)


def _key(value: str) -> str:
    normalized = value.strip()
    if not _KEY.fullmatch(normalized):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid idempotency key")
    return normalized


def _safe_reference(value: Any, fallback: str) -> str:
    if isinstance(value, str) and _REFERENCE.fullmatch(value):
        return value
    return fallback


def _hash(payload: dict[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _lock_candidate(db: Session, user_id: int) -> User:
    user = (
        db.query(User)
        .filter(User.id == user_id, User.is_active.is_(True), User.role == Role.USER)
        .populate_existing()
        .with_for_update()
        .one_or_none()
    )
    if user is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Subscription authority is unavailable")
    return user


def _lock_employer(db: Session, *, actor_id: int, organization_public_id: UUID) -> tuple[Organization, OrganizationMembership]:
    organization = (
        db.query(Organization)
        .filter(Organization.public_id == organization_public_id)
        .populate_existing()
        .with_for_update()
        .one_or_none()
    )
    if organization is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization is unavailable")
    membership = (
        db.query(OrganizationMembership)
        .filter(
            OrganizationMembership.organization_id == organization.id,
            OrganizationMembership.user_id == actor_id,
            OrganizationMembership.status == OrganizationMembershipStatus.ACTIVE.value,
            OrganizationMembership.role == OrganizationRole.OWNER.value,
        )
        .populate_existing()
        .with_for_update()
        .one_or_none()
    )
    if (
        membership is None
        or organization.lifecycle_status != "ACTIVE"
        or organization.verification_status != "VERIFIED"
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization is unavailable")
    actor = _lock_candidate(db, actor_id)
    del actor
    return organization, membership


def _plan_for_checkout(
    db: Session, *, plan_public_id: UUID, audience: str, now: datetime
) -> SubscriptionPlan:
    plan = (
        db.query(SubscriptionPlan)
        .filter(
            SubscriptionPlan.public_id == plan_public_id,
            SubscriptionPlan.audience == audience,
            SubscriptionPlan.tier == "PREMIUM",
            SubscriptionPlan.active.is_(True),
            SubscriptionPlan.effective_from <= now,
            (SubscriptionPlan.effective_until.is_(None) | (SubscriptionPlan.effective_until > now)),
        )
        .populate_existing()
        .with_for_update()
        .one_or_none()
    )
    if plan is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Subscription plan is unavailable")
    return plan


def _current_for_update(
    db: Session, *, user_id: int | None = None, organization_id: int | None = None
) -> Subscription | None:
    query = db.query(Subscription).filter(Subscription.status.in_(_CURRENT))
    if user_id is not None:
        query = query.filter(Subscription.user_id == user_id, Subscription.audience == "CANDIDATE")
    else:
        query = query.filter(Subscription.organization_id == organization_id, Subscription.audience == "EMPLOYER")
    return query.populate_existing().with_for_update().order_by(Subscription.id.desc()).first()


def _subscription_by_public_id(
    db: Session, *, public_id: UUID, user_id: int | None = None, organization_id: int | None = None
) -> Subscription:
    query = db.query(Subscription).filter(Subscription.public_id == public_id)
    if user_id is not None:
        query = query.filter(Subscription.user_id == user_id, Subscription.audience == "CANDIDATE")
    else:
        query = query.filter(Subscription.organization_id == organization_id, Subscription.audience == "EMPLOYER")
    row = query.populate_existing().with_for_update().one_or_none()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Subscription is unavailable")
    return row


def _command_for_update(
    db: Session,
    *,
    user_id: int | None,
    organization_id: int | None,
    actor_id: int,
    operation: str,
    key: str,
) -> SubscriptionCommand | None:
    query = db.query(SubscriptionCommand).filter(
        SubscriptionCommand.actor_user_id == actor_id,
        SubscriptionCommand.operation == operation,
        SubscriptionCommand.idempotency_key == key,
    )
    query = query.filter(
        SubscriptionCommand.user_id == user_id
        if user_id is not None
        else SubscriptionCommand.organization_id == organization_id
    )
    return query.populate_existing().with_for_update().one_or_none()


def _conflicting_actor_command(
    db: Session,
    *,
    user_id: int | None,
    organization_id: int | None,
    actor_id: int,
    operation: str,
    key: str,
) -> bool:
    query = db.query(SubscriptionCommand).filter(
        SubscriptionCommand.operation == operation,
        SubscriptionCommand.idempotency_key == key,
        SubscriptionCommand.actor_user_id != actor_id,
    )
    query = query.filter(
        SubscriptionCommand.user_id == user_id
        if user_id is not None
        else SubscriptionCommand.organization_id == organization_id
    )
    return query.first() is not None


def _response(command: SubscriptionCommand, subscription: Subscription, *, replayed: bool) -> CommandResult:
    return CommandResult(command=command, subscription=subscription, replayed=replayed)


def _check_replay(command: SubscriptionCommand | None, payload_hash: str) -> CommandResult | None:
    if command is None:
        return None
    if command.payload_hash != payload_hash:
        raise HTTPException(status.HTTP_409_CONFLICT, "Idempotency key was already used for different content")
    return command


def _transition(command: SubscriptionCommand, destination: str, now: datetime) -> None:
    if destination not in _COMMAND_TRANSITIONS.get(command.command_state, frozenset()):
        raise HTTPException(status.HTTP_409_CONFLICT, "Subscription command state is not transitionable")
    command.command_state = destination
    command.updated_at = _after(command.updated_at, now)


def _checkout_payload(plan_public_id: UUID, expected: int | None) -> str:
    return _hash(
        {
            "operation": "CHECKOUT",
            "plan_public_id": str(plan_public_id),
            "expected_subscription_version": expected,
        }
    )


def _cancel_payload(subscription_public_id: UUID, expected: int) -> str:
    return _hash(
        {
            "operation": "CANCEL",
            "subscription_public_id": str(subscription_public_id),
            "expected_subscription_version": expected,
        }
    )


def _create_checkout_command(
    db: Session,
    *,
    actor_id: int,
    user_id: int | None,
    organization_id: int | None,
    plan_public_id: UUID,
    expected_subscription_version: int | None,
    key: str,
    now: datetime,
) -> CommandResult:
    payload_hash = _checkout_payload(plan_public_id, expected_subscription_version)
    # Lock the current owner subscription before command identity, matching
    # the documented owner -> subscription -> command order.
    current = _current_for_update(db, user_id=user_id, organization_id=organization_id)
    command = _command_for_update(
        db,
        user_id=user_id,
        organization_id=organization_id,
        actor_id=actor_id,
        operation="CHECKOUT",
        key=key,
    )
    if command is not None:
        checked = _check_replay(command, payload_hash)
        assert checked is not None
        subscription = db.get(Subscription, checked.subscription_id)
        if subscription is None:
            raise HTTPException(status.HTTP_409_CONFLICT, "Subscription command evidence is unavailable")
        return _response(checked, subscription, replayed=True)
    if _conflicting_actor_command(
        db,
        user_id=user_id,
        organization_id=organization_id,
        actor_id=actor_id,
        operation="CHECKOUT",
        key=key,
    ):
        raise HTTPException(status.HTTP_409_CONFLICT, "Idempotency key belongs to another actor")
    plan = _plan_for_checkout(
        db,
        plan_public_id=plan_public_id,
        audience="CANDIDATE" if user_id is not None else "EMPLOYER",
        now=now,
    )
    if current is None and expected_subscription_version is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Subscription version is stale")
    if current is not None:
        if expected_subscription_version is not None and current.state_version != expected_subscription_version:
            raise HTTPException(status.HTTP_409_CONFLICT, "Subscription version is stale")
        raise HTTPException(status.HTTP_409_CONFLICT, "An active subscription already exists")
    subscription = Subscription(
        public_id=uuid4(),
        audience=plan.audience,
        user_id=user_id,
        organization_id=organization_id,
        plan_id=plan.id,
        plan_version=plan.version,
        currency=plan.currency,
        amount_minor=plan.amount_minor,
        interval=plan.interval,
        status="PENDING",
        cancel_at_period_end=False,
        state_version=1,
        created_at=now,
        updated_at=now,
    )
    db.add(subscription)
    db.flush()
    command = SubscriptionCommand(
        public_id=uuid4(),
        user_id=user_id,
        organization_id=organization_id,
        actor_user_id=actor_id,
        operation="CHECKOUT",
        idempotency_key=key,
        payload_hash=payload_hash,
        subscription_id=subscription.id,
        command_state="CREATED",
        created_at=now,
        updated_at=now,
    )
    db.add(command)
    db.flush()
    db.commit()
    return _response(command, subscription, replayed=False)


def _create_cancel_command(
    db: Session,
    *,
    actor_id: int,
    user_id: int | None,
    organization_id: int | None,
    subscription_public_id: UUID,
    expected_subscription_version: int,
    key: str,
    now: datetime,
) -> CommandResult:
    subscription = _subscription_by_public_id(
        db,
        public_id=subscription_public_id,
        user_id=user_id,
        organization_id=organization_id,
    )
    payload_hash = _cancel_payload(subscription_public_id, expected_subscription_version)
    command = _command_for_update(
        db,
        user_id=user_id,
        organization_id=organization_id,
        actor_id=actor_id,
        operation="CANCEL",
        key=key,
    )
    if command is not None:
        checked = _check_replay(command, payload_hash)
        assert checked is not None
        return _response(checked, subscription, replayed=True)
    if _conflicting_actor_command(
        db,
        user_id=user_id,
        organization_id=organization_id,
        actor_id=actor_id,
        operation="CANCEL",
        key=key,
    ):
        raise HTTPException(status.HTTP_409_CONFLICT, "Idempotency key belongs to another actor")
    if subscription.state_version != expected_subscription_version:
        raise HTTPException(status.HTTP_409_CONFLICT, "Subscription version is stale")
    if subscription.status in {"EXPIRED", "REVOKED"}:
        raise HTTPException(status.HTTP_409_CONFLICT, "Subscription is terminal")
    if subscription.status == "CANCEL_AT_PERIOD_END":
        raise HTTPException(status.HTTP_409_CONFLICT, "Subscription is already cancelling")
    command = SubscriptionCommand(
        public_id=uuid4(),
        user_id=user_id,
        organization_id=organization_id,
        actor_user_id=actor_id,
        operation="CANCEL",
        idempotency_key=key,
        payload_hash=payload_hash,
        subscription_id=subscription.id,
        command_state="CREATED",
        created_at=now,
        updated_at=now,
    )
    db.add(command)
    db.flush()
    db.commit()
    return _response(command, subscription, replayed=False)


def _lock_for_command(
    db: Session, *, command_id: int, actor_id: int, user_id: int | None, organization_id: int | None
) -> tuple[SubscriptionCommand, Subscription]:
    if user_id is not None:
        _lock_candidate(db, actor_id)
    else:
        organization = (
            db.query(Organization)
            .filter(Organization.id == organization_id)
            .populate_existing()
            .with_for_update()
            .one_or_none()
        )
        if organization is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization is unavailable")
        membership = (
            db.query(OrganizationMembership)
            .filter(
                OrganizationMembership.organization_id == organization.id,
                OrganizationMembership.user_id == actor_id,
                OrganizationMembership.status == OrganizationMembershipStatus.ACTIVE.value,
                OrganizationMembership.role == OrganizationRole.OWNER.value,
            )
            .populate_existing()
            .with_for_update()
            .one_or_none()
        )
        if membership is None or organization.lifecycle_status != "ACTIVE" or organization.verification_status != "VERIFIED":
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization is unavailable")
        _lock_candidate(db, actor_id)
    # Read command identity without locking it, then lock the referenced
    # subscription and finally lock the command row.  This is the same order
    # used by creation/cancellation and avoids command/subscription deadlocks.
    command_identity = db.query(SubscriptionCommand).filter(SubscriptionCommand.id == command_id).one()
    subscription = db.query(Subscription).filter(Subscription.id == command_identity.subscription_id).with_for_update().one()
    command = db.query(SubscriptionCommand).filter(SubscriptionCommand.id == command_id).with_for_update().one()
    return command, subscription


def _persist_adapter_result(
    db: Session,
    *,
    command_id: int,
    actor_id: int,
    user_id: int | None,
    organization_id: int | None,
    result: AdapterResult,
    now: datetime,
) -> CommandResult:
    command, subscription = _lock_for_command(
        db,
        command_id=command_id,
        actor_id=actor_id,
        user_id=user_id,
        organization_id=organization_id,
    )
    if command.command_state in {"SUCCEEDED", "FAILED"}:
        return _response(command, subscription, replayed=True)
    if result.outcome not in {"SUCCEEDED", "FAILED", "UNKNOWN"}:
        result = AdapterResult(result.provider_reference, "UNKNOWN", "INVALID_ADAPTER_RESULT")
    fallback_reference = f"subscription:{subscription.public_id}"
    safe_reference = _safe_reference(result.provider_reference, fallback_reference)
    if safe_reference == fallback_reference and result.provider_reference != fallback_reference:
        result = AdapterResult(safe_reference, "UNKNOWN", "INVALID_ADAPTER_REFERENCE")
    _transition(command, result.outcome, now)
    command.provider_reference = safe_reference
    if result.outcome == "SUCCEEDED":
        subscription.updated_at = _after(subscription.updated_at, now)
        subscription.state_version += 1
        subscription.provider_key = subscription.provider_key or result.provider_key or "offline"
        if command.operation == "CHECKOUT":
            if result.reference_kind == "subscription":
                subscription.provider_subscription_id = result.provider_reference[:180]
            else:
                subscription.provider_checkout_id = result.provider_reference[:180]
        else:
            subscription.status = "CANCEL_AT_PERIOD_END"
            subscription.cancel_at_period_end = True
    elif result.outcome == "FAILED" and command.operation == "CHECKOUT":
        subscription.updated_at = _after(subscription.updated_at, now)
        subscription.state_version += 1
        subscription.status = "REVOKED"
    command.result_state_version = subscription.state_version
    db.commit()
    return _response(command, subscription, replayed=False)


def _execute(
    db: Session,
    *,
    initial: CommandResult,
    actor_id: int,
    user_id: int | None,
    organization_id: int | None,
    adapter: PaymentAdapter,
    now: datetime,
) -> CommandResult:
    if initial.replayed or initial.command.command_state in {"SUCCEEDED", "FAILED", "UNKNOWN"}:
        return initial
    command, subscription = _lock_for_command(
        db,
        command_id=initial.command.id,
        actor_id=actor_id,
        user_id=user_id,
        organization_id=organization_id,
    )
    # Capture all adapter inputs while the short command transaction is still
    # open.  SQLAlchemy expires instances on commit; reading them afterwards
    # would transparently open a new transaction across the adapter call.
    operation = command.operation
    command_id = command.id
    subscription_public_id = subscription.public_id
    amount_minor = subscription.amount_minor
    currency = subscription.currency
    interval = subscription.interval
    provider_reference = (
        subscription.provider_subscription_id
        or subscription.provider_checkout_id
        or f"subscription:{subscription_public_id}"
    )
    idempotency_reference = command.idempotency_key
    _transition(command, "PROVIDER_REQUESTED", now)
    db.commit()
    reference = f"subscription:{subscription_public_id}"
    try:
        if operation == "CHECKOUT":
            result = adapter.create_checkout_intent(
                owner_reference=reference,
                amount_minor=amount_minor,
                currency=currency,
                interval=interval,
                idempotency_reference=idempotency_reference,
            )
        else:
            result = adapter.cancel_subscription(
                provider_reference=provider_reference,
                idempotency_reference=idempotency_reference,
            )
    except DefinitiveProviderFailure:
        result = AdapterResult(reference, "FAILED", "PROVIDER_REJECTED")
    except AmbiguousProviderFailure:
        result = AdapterResult(reference, "UNKNOWN", "PROVIDER_OUTCOME_UNKNOWN")
    except Exception:
        # Never expose or persist raw provider errors; an unexpected adapter
        # failure is ambiguous and requires explicit reconciliation.
        result = AdapterResult(reference, "UNKNOWN", "ADAPTER_FAILURE")
    finally:
        close = getattr(adapter, "close", None)
        if callable(close):
            close()
    return _persist_adapter_result(
        db,
        command_id=command_id,
        actor_id=actor_id,
        user_id=user_id,
        organization_id=organization_id,
        result=result,
        now=now,
    )


def checkout_candidate(
    db: Session,
    *,
    actor_id: int,
    plan_public_id: UUID,
    idempotency_key: str,
    expected_subscription_version: int | None = None,
    now: datetime | None = None,
    adapter: PaymentAdapter | None = None,
) -> CommandResult:
    ensure_offline_payment_context()
    instant = _now(now)
    key = _key(idempotency_key)
    _lock_candidate(db, actor_id)
    initial = _create_checkout_command(
        db,
        actor_id=actor_id,
        user_id=actor_id,
        organization_id=None,
        plan_public_id=plan_public_id,
        expected_subscription_version=expected_subscription_version,
        key=key,
        now=instant,
    )
    return _execute(
        db,
        initial=initial,
        actor_id=actor_id,
        user_id=actor_id,
        organization_id=None,
        adapter=adapter or default_payment_adapter(),
        now=instant,
    )


def checkout_employer(
    db: Session,
    *,
    actor_id: int,
    organization_public_id: UUID,
    plan_public_id: UUID,
    idempotency_key: str,
    expected_subscription_version: int | None = None,
    now: datetime | None = None,
    adapter: PaymentAdapter | None = None,
) -> CommandResult:
    ensure_offline_payment_context()
    instant = _now(now)
    key = _key(idempotency_key)
    organization, _membership = _lock_employer(
        db, actor_id=actor_id, organization_public_id=organization_public_id
    )
    initial = _create_checkout_command(
        db,
        actor_id=actor_id,
        user_id=None,
        organization_id=organization.id,
        plan_public_id=plan_public_id,
        expected_subscription_version=expected_subscription_version,
        key=key,
        now=instant,
    )
    return _execute(
        db,
        initial=initial,
        actor_id=actor_id,
        user_id=None,
        organization_id=organization.id,
        adapter=adapter or default_payment_adapter(),
        now=instant,
    )


def cancel_candidate(
    db: Session,
    *,
    actor_id: int,
    subscription_public_id: UUID,
    expected_subscription_version: int,
    idempotency_key: str,
    now: datetime | None = None,
    adapter: PaymentAdapter | None = None,
) -> CommandResult:
    ensure_offline_payment_context()
    instant = _now(now)
    key = _key(idempotency_key)
    _lock_candidate(db, actor_id)
    initial = _create_cancel_command(
        db,
        actor_id=actor_id,
        user_id=actor_id,
        organization_id=None,
        subscription_public_id=subscription_public_id,
        expected_subscription_version=expected_subscription_version,
        key=key,
        now=instant,
    )
    return _execute(
        db,
        initial=initial,
        actor_id=actor_id,
        user_id=actor_id,
        organization_id=None,
        adapter=adapter or default_payment_adapter(),
        now=instant,
    )


def cancel_employer(
    db: Session,
    *,
    actor_id: int,
    organization_public_id: UUID,
    subscription_public_id: UUID,
    expected_subscription_version: int,
    idempotency_key: str,
    now: datetime | None = None,
    adapter: PaymentAdapter | None = None,
) -> CommandResult:
    ensure_offline_payment_context()
    instant = _now(now)
    key = _key(idempotency_key)
    organization, _membership = _lock_employer(
        db, actor_id=actor_id, organization_public_id=organization_public_id
    )
    initial = _create_cancel_command(
        db,
        actor_id=actor_id,
        user_id=None,
        organization_id=organization.id,
        subscription_public_id=subscription_public_id,
        expected_subscription_version=expected_subscription_version,
        key=key,
        now=instant,
    )
    return _execute(
        db,
        initial=initial,
        actor_id=actor_id,
        user_id=None,
        organization_id=organization.id,
        adapter=adapter or default_payment_adapter(),
        now=instant,
    )


def reconcile(
    db: Session,
    *,
    actor_id: int,
    subscription_public_id: UUID,
    user_id: int | None = None,
    organization_id: int | None = None,
    now: datetime | None = None,
    adapter: PaymentAdapter | None = None,
) -> CommandResult:
    """Resolve a provider-requested/unknown command without blind execution."""
    ensure_offline_payment_context()
    instant = _now(now)
    if user_id is not None:
        _lock_candidate(db, actor_id)
    else:
        # Reuse the same fail-closed owner lock and active-owner membership
        # check used by every employer mutation.
        organization = db.query(Organization).filter(Organization.id == organization_id).one_or_none()
        if organization is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Organization is unavailable")
        _lock_employer(db, actor_id=actor_id, organization_public_id=organization.public_id)
    subscription = _subscription_by_public_id(
        db,
        public_id=subscription_public_id,
        user_id=user_id,
        organization_id=organization_id,
    )
    command = (
        db.query(SubscriptionCommand)
        .filter(SubscriptionCommand.subscription_id == subscription.id, SubscriptionCommand.operation.in_(("CHECKOUT", "CANCEL")))
        .order_by(SubscriptionCommand.id.desc())
        .with_for_update()
        .first()
    )
    if command is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Subscription command is unavailable")
    if command.command_state in {"SUCCEEDED", "FAILED"}:
        return _response(command, subscription, replayed=True)
    # Snapshot all values needed by the adapter before committing UNKNOWN.
    # SQLAlchemy expires ORM instances on commit; reading these fields after
    # the boundary would implicitly open a new transaction during lookup.
    command_id = command.id
    command_state = command.command_state
    provider_reference = command.provider_reference or f"subscription:{subscription.public_id}"
    if command_state in {"CREATED", "PROVIDER_REQUESTED"}:
        _transition(command, "UNKNOWN", instant)
        command_state = "UNKNOWN"
    if command_state != "UNKNOWN":
        raise HTTPException(status.HTTP_409_CONFLICT, "Subscription command is not reconcilable")
    # Release the command lock and close the short transaction for both a
    # newly-marked UNKNOWN command and one already awaiting reconciliation.
    db.commit()
    active_adapter = adapter or default_payment_adapter()
    try:
        result = active_adapter.lookup(provider_reference=provider_reference)
    finally:
        close = getattr(active_adapter, "close", None)
        if callable(close):
            close()
    if result.outcome == "UNKNOWN":
        return _response(command, subscription, replayed=True)
    return _persist_adapter_result(
        db,
        command_id=command_id,
        actor_id=actor_id,
        user_id=user_id,
        organization_id=organization_id,
        result=result,
        now=instant,
    )
