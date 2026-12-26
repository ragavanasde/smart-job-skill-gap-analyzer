"""Signed, provider-neutral payment webhook processing for R12.3.

The processor is deliberately synchronous and offline-only.  Signature
verification happens on the original bounded request bytes before JSON is
parsed.  A single database transaction records immutable evidence, processing
state, reconciliation totals and any legal subscription transition; no
provider call is made from this module.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import hashlib
import hmac
import json
import re
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.organization import Organization, OrganizationMembership, OrganizationMembershipStatus, OrganizationRole
from app.models.subscription import (
    PaymentEvent,
    PaymentEventProcessing,
    PaymentReconciliation,
    Subscription,
)
from app.models.r13 import R13PrivacySubjectState
from app.models.user import User
from app.services.notification_service import create_notification


MAX_WEBHOOK_BODY_BYTES = 256 * 1024
_EVENT_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,179}$")
_PROVIDER_KEY = re.compile(r"^[a-z0-9][a-z0-9._-]{0,39}$")
_CANONICAL_PATH = re.compile(r"^/webhooks/payment/[a-z0-9][a-z0-9._-]{0,39}$")
_EVENT_KINDS = {
    "CHECKOUT_CREATED",
    "AUTHORIZED",
    "CAPTURED",
    "FAILED",
    "REVERSED",
    "REFUND_PARTIAL",
    "REFUND_FULL",
    "CHARGEBACK_PENDING",
    "CHARGEBACK_CONFIRMED",
}
_OFFLINE_PROVIDER_KEYS = frozenset({"offline", "test"})
_RAZORPAY_SIGNATURE_VERIFIED = object()
_REPEATABLE_PAYMENT_EVENT_KINDS = frozenset(
    {"REFUND_PARTIAL", "REFUND_FULL", "REVERSED", "CHARGEBACK_PENDING", "CHARGEBACK_CONFIRMED"}
)
_ALLOWED_PAYLOAD_KEYS = {
    "event_id",
    "provider_event_id",
    "event_kind",
    "kind",
    "checkout_id",
    "provider_checkout_id",
    "payment_id",
    "provider_payment_id",
    "subscription_id",
    "provider_subscription_id",
    "amount_minor",
    "currency",
    "occurred_at",
    "revision",
    "provider_revision",
    "parent_event_id",
    "causal_parent_event_id",
    "plan_version",
}


class WebhookRejected(HTTPException):
    """Sanitized rejection that never carries provider payload material."""

    def __init__(self, status_code: int, code: str):
        super().__init__(status_code=status_code, detail=code)
        self.code = code


@dataclass(frozen=True)
class WebhookKeyRing:
    current_id: str
    current_key: bytes
    previous_id: str | None = None
    previous_key: bytes | None = None
    previous_expires_at: datetime | None = None

    @classmethod
    def from_settings(cls) -> "WebhookKeyRing":
        previous_expiry = None
        raw_expiry = settings.PAYMENT_WEBHOOK_PREVIOUS_KEY_EXPIRES_AT.strip()
        if raw_expiry:
            try:
                previous_expiry = _parse_timestamp(raw_expiry)
            except WebhookRejected:
                previous_expiry = None
        return cls(
            current_id=settings.PAYMENT_WEBHOOK_SIGNING_KEY_ID.strip(),
            current_key=settings.PAYMENT_WEBHOOK_SIGNING_KEY.get_secret_value().encode("utf-8"),
            previous_id=settings.PAYMENT_WEBHOOK_PREVIOUS_SIGNING_KEY_ID.strip() or None,
            previous_key=(
                settings.PAYMENT_WEBHOOK_PREVIOUS_SIGNING_KEY.get_secret_value().encode("utf-8")
                or None
            ),
            previous_expires_at=previous_expiry,
        )


@dataclass(frozen=True)
class WebhookPayload:
    provider_event_id: str
    event_kind: str
    provider_checkout_id: str | None
    provider_payment_id: str | None
    provider_subscription_id: str | None
    amount_minor: int | None
    currency: str | None
    occurred_at: datetime
    provider_revision: int | None
    parent_event_id: str | None
    plan_version: int | None
    payload_digest: str


@dataclass(frozen=True)
class WebhookResult:
    processing_state: str
    replayed: bool
    event_recorded: bool
    subscription_state: str | None = None
    reason_code: str | None = None


def _parse_timestamp(value: Any) -> datetime:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            result = datetime.fromtimestamp(value, tz=UTC)
        except (OverflowError, OSError, ValueError) as exc:
            raise WebhookRejected(status.HTTP_422_UNPROCESSABLE_ENTITY, "INVALID_TIMESTAMP") from exc
    elif isinstance(value, str):
        text = value.strip()
        if not text or len(text) > 64:
            raise WebhookRejected(status.HTTP_422_UNPROCESSABLE_ENTITY, "INVALID_TIMESTAMP")
        try:
            result = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError as exc:
            raise WebhookRejected(status.HTTP_422_UNPROCESSABLE_ENTITY, "INVALID_TIMESTAMP") from exc
    else:
        raise WebhookRejected(status.HTTP_422_UNPROCESSABLE_ENTITY, "INVALID_TIMESTAMP")
    if result.tzinfo is None:
        raise WebhookRejected(status.HTTP_422_UNPROCESSABLE_ENTITY, "INVALID_TIMESTAMP")
    return result.astimezone(UTC)


def _bounded_identifier(value: Any, *, code: str) -> str:
    if not isinstance(value, str) or not _EVENT_ID.fullmatch(value.strip()):
        raise WebhookRejected(status.HTTP_422_UNPROCESSABLE_ENTITY, code)
    return value.strip()


def _optional_identifier(value: Any, *, code: str) -> str | None:
    if value is None:
        return None
    return _bounded_identifier(value, code=code)


def _alias(payload: dict[str, Any], *names: str) -> Any:
    present = [name for name in names if name in payload]
    if len(present) > 1:
        raise WebhookRejected(status.HTTP_422_UNPROCESSABLE_ENTITY, "DUPLICATE_FIELD_ALIAS")
    return payload[present[0]] if present else None


def parse_webhook_payload(raw_body: bytes) -> WebhookPayload:
    if len(raw_body) > MAX_WEBHOOK_BODY_BYTES:
        raise WebhookRejected(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "WEBHOOK_BODY_TOO_LARGE")
    def reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        parsed: dict[str, Any] = {}
        for key, value in pairs:
            if key in parsed:
                raise WebhookRejected(status.HTTP_422_UNPROCESSABLE_ENTITY, "DUPLICATE_WEBHOOK_FIELD")
            parsed[key] = value
        return parsed

    try:
        parsed = json.loads(raw_body.decode("utf-8"), object_pairs_hook=reject_duplicate_keys)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise WebhookRejected(status.HTTP_422_UNPROCESSABLE_ENTITY, "MALFORMED_WEBHOOK") from exc
    if not isinstance(parsed, dict) or set(parsed) - _ALLOWED_PAYLOAD_KEYS:
        raise WebhookRejected(status.HTTP_422_UNPROCESSABLE_ENTITY, "UNSUPPORTED_WEBHOOK_FIELDS")

    provider_event_id = _bounded_identifier(
        _alias(parsed, "provider_event_id", "event_id"), code="INVALID_EVENT_ID"
    )
    event_kind = _alias(parsed, "event_kind", "kind")
    if not isinstance(event_kind, str) or event_kind.strip().upper() not in _EVENT_KINDS:
        raise WebhookRejected(status.HTTP_422_UNPROCESSABLE_ENTITY, "INVALID_EVENT_KIND")
    event_kind = event_kind.strip().upper()

    amount = parsed.get("amount_minor")
    if amount is not None and (isinstance(amount, bool) or not isinstance(amount, int) or amount < 0):
        raise WebhookRejected(status.HTTP_422_UNPROCESSABLE_ENTITY, "INVALID_AMOUNT")
    currency = parsed.get("currency")
    if currency is not None:
        if not isinstance(currency, str) or currency.strip().upper() != "INR":
            raise WebhookRejected(status.HTTP_422_UNPROCESSABLE_ENTITY, "INVALID_CURRENCY")
        currency = "INR"

    revision = _alias(parsed, "provider_revision", "revision")
    if revision is not None and (isinstance(revision, bool) or not isinstance(revision, int) or revision < 0):
        raise WebhookRejected(status.HTTP_422_UNPROCESSABLE_ENTITY, "INVALID_REVISION")
    plan_version = parsed.get("plan_version")
    if plan_version is not None and (
        isinstance(plan_version, bool) or not isinstance(plan_version, int) or plan_version < 1
    ):
        raise WebhookRejected(status.HTTP_422_UNPROCESSABLE_ENTITY, "INVALID_PLAN_VERSION")

    canonical = {
        "provider_event_id": provider_event_id,
        "event_kind": event_kind,
        "provider_checkout_id": _optional_identifier(
            _alias(parsed, "provider_checkout_id", "checkout_id"), code="INVALID_CHECKOUT_ID"
        ),
        "provider_payment_id": _optional_identifier(
            _alias(parsed, "provider_payment_id", "payment_id"), code="INVALID_PAYMENT_ID"
        ),
        "provider_subscription_id": _optional_identifier(
            _alias(parsed, "provider_subscription_id", "subscription_id"), code="INVALID_SUBSCRIPTION_ID"
        ),
        "amount_minor": amount,
        "currency": currency,
        "occurred_at": _parse_timestamp(parsed.get("occurred_at")),
        "provider_revision": revision,
        "parent_event_id": _optional_identifier(
            _alias(parsed, "parent_event_id", "causal_parent_event_id"), code="INVALID_PARENT_ID"
        ),
        "plan_version": plan_version,
    }
    digest_payload = {
        key: (value.isoformat() if isinstance(value, datetime) else value)
        for key, value in canonical.items()
    }
    digest = hashlib.sha256(
        json.dumps(digest_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    ).hexdigest()
    return WebhookPayload(payload_digest=digest, **canonical)


def _signature_parts(header: str) -> dict[str, str]:
    if not isinstance(header, str) or len(header) > 512:
        raise WebhookRejected(status.HTTP_401_UNAUTHORIZED, "INVALID_WEBHOOK_SIGNATURE")
    parts: dict[str, str] = {}
    for raw_part in re.split(r"[,;]", header):
        if "=" not in raw_part:
            raise WebhookRejected(status.HTTP_401_UNAUTHORIZED, "INVALID_WEBHOOK_SIGNATURE")
        key, value = raw_part.strip().split("=", 1)
        if key not in {"t", "v1", "kid"} or key in parts or not value:
            raise WebhookRejected(status.HTTP_401_UNAUTHORIZED, "INVALID_WEBHOOK_SIGNATURE")
        parts[key] = value
    if set(parts) != {"t", "v1", "kid"}:
        raise WebhookRejected(status.HTTP_401_UNAUTHORIZED, "INVALID_WEBHOOK_SIGNATURE")
    if not _EVENT_ID.fullmatch(parts["kid"]):
        raise WebhookRejected(status.HTTP_401_UNAUTHORIZED, "INVALID_WEBHOOK_SIGNATURE")
    return parts


def verify_webhook_signature(
    raw_body: bytes,
    signature_header: str,
    *,
    keyring: WebhookKeyRing,
    now: datetime | None = None,
    tolerance_seconds: int | None = None,
    canonical_path: str | None = None,
) -> int:
    if len(raw_body) > MAX_WEBHOOK_BODY_BYTES:
        raise WebhookRejected(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "WEBHOOK_BODY_TOO_LARGE")
    parts = _signature_parts(signature_header)
    if not re.fullmatch(r"[0-9a-fA-F]{64}", parts["v1"]):
        raise WebhookRejected(status.HTTP_401_UNAUTHORIZED, "INVALID_WEBHOOK_SIGNATURE")
    try:
        timestamp = int(parts["t"])
        supplied = bytes.fromhex(parts["v1"])
    except (TypeError, ValueError) as exc:
        raise WebhookRejected(status.HTTP_401_UNAUTHORIZED, "INVALID_WEBHOOK_SIGNATURE") from exc
    if len(supplied) != 32:
        raise WebhookRejected(status.HTTP_401_UNAUTHORIZED, "INVALID_WEBHOOK_SIGNATURE")
    instant = now or datetime.now(UTC)
    if instant.tzinfo is None:
        raise WebhookRejected(status.HTTP_422_UNPROCESSABLE_ENTITY, "INVALID_WEBHOOK_TIMESTAMP")
    instant = instant.astimezone(UTC)
    tolerance = (
        settings.PAYMENT_WEBHOOK_TIMESTAMP_TOLERANCE_SECONDS
        if tolerance_seconds is None
        else tolerance_seconds
    )
    if not isinstance(tolerance, int) or tolerance < 0 or tolerance > 900:
        raise WebhookRejected(status.HTTP_401_UNAUTHORIZED, "INVALID_WEBHOOK_SIGNATURE")
    if abs(int(instant.timestamp()) - timestamp) > tolerance:
        raise WebhookRejected(status.HTTP_401_UNAUTHORIZED, "EXPIRED_WEBHOOK_SIGNATURE")
    if canonical_path is not None and not _CANONICAL_PATH.fullmatch(canonical_path):
        raise WebhookRejected(status.HTTP_401_UNAUTHORIZED, "INVALID_WEBHOOK_SIGNATURE")
    if canonical_path is None:
        # Compatibility for direct offline contract vectors.  HTTP delivery
        # always supplies the strict path-bound form below.
        signing_material = str(timestamp).encode("ascii") + b"." + raw_body
    else:
        signing_material = (
            parts["kid"].encode("ascii", "strict")
            + b"."
            + canonical_path.encode("ascii", "strict")
            + b"."
            + str(timestamp).encode("ascii")
            + b"."
            + raw_body
        )
    candidate_keys: list[bytes] = []
    if parts["kid"] == keyring.current_id and keyring.current_key:
        candidate_keys.append(keyring.current_key)
    if (
        keyring.previous_key
        and parts["kid"] == keyring.previous_id
        and keyring.previous_expires_at
        and keyring.previous_expires_at.tzinfo is not None
        and instant <= keyring.previous_expires_at
        and keyring.previous_expires_at - instant <= timedelta(hours=24)
    ):
        candidate_keys.append(keyring.previous_key)
    if not candidate_keys:
        raise WebhookRejected(status.HTTP_401_UNAUTHORIZED, "INVALID_WEBHOOK_SIGNATURE")
    if not any(hmac.compare_digest(hmac.digest(key, signing_material, "sha256"), supplied) for key in candidate_keys):
        raise WebhookRejected(status.HTTP_401_UNAUTHORIZED, "INVALID_WEBHOOK_SIGNATURE")
    return timestamp


def ensure_offline_webhook_context() -> None:
    if settings.ENVIRONMENT.strip().casefold() not in {"test", "development"}:
        raise WebhookRejected(status.HTTP_503_SERVICE_UNAVAILABLE, "PAYMENT_WEBHOOK_DISABLED")
    if not settings.PAYMENT_WEBHOOK_OFFLINE_ENABLED:
        raise WebhookRejected(status.HTTP_503_SERVICE_UNAVAILABLE, "PAYMENT_WEBHOOK_DISABLED")


def _ensure_offline_provider(provider_key: str) -> None:
    if provider_key not in _OFFLINE_PROVIDER_KEYS:
        raise WebhookRejected(status.HTTP_404_NOT_FOUND, "UNKNOWN_PAYMENT_PROVIDER")


def ensure_payment_webhook_context(provider_key: str) -> None:
    """Authorize exactly one configured provider profile without activation.

    The legacy offline/test provider remains unchanged.  Razorpay is accepted
    only when the process explicitly selects ``razorpay_test`` and supplies its
    test-mode secrets; production and unknown providers fail closed.
    """
    provider_key = provider_key.strip().casefold()
    if provider_key in _OFFLINE_PROVIDER_KEYS:
        ensure_offline_webhook_context()
        return
    if provider_key == "razorpay":
        if (
            settings.ENVIRONMENT.strip().casefold() not in {"test", "development"}
            or settings.PAYMENT_PROVIDER != "razorpay_test"
            or not settings.RAZORPAY_TEST_MODE_ENABLED
            or not settings.RAZORPAY_WEBHOOK_SECRET.get_secret_value()
        ):
            raise WebhookRejected(status.HTTP_503_SERVICE_UNAVAILABLE, "PAYMENT_PROVIDER_DISABLED")
        return
    raise WebhookRejected(status.HTTP_404_NOT_FOUND, "UNKNOWN_PAYMENT_PROVIDER")


def _resolve_subscription(db: Session, provider_key: str, payload: WebhookPayload) -> Subscription | None:
    candidates: list[Subscription] = []
    for field, value in (
        (Subscription.provider_checkout_id, payload.provider_checkout_id),
        (Subscription.provider_subscription_id, payload.provider_subscription_id),
    ):
        if value:
            row = (
                db.query(Subscription)
                .filter(Subscription.provider_key == provider_key, field == value)
                .one_or_none()
            )
            if row is not None:
                candidates.append(row)
    if payload.provider_payment_id:
        payment_subscription = (
            db.query(Subscription)
            .join(PaymentEvent, PaymentEvent.subscription_id == Subscription.id)
            .filter(
                PaymentEvent.provider_key == provider_key,
                PaymentEvent.provider_payment_id == payload.provider_payment_id,
            )
            .one_or_none()
        )
        if payment_subscription is not None:
            candidates.append(payment_subscription)
    if not candidates:
        return None
    if len({row.id for row in candidates}) != 1:
        raise WebhookRejected(status.HTTP_409_CONFLICT, "CROSS_TENANT_PAYMENT_ASSOCIATION")
    return candidates[0]


def _lock_subscription_owner(db: Session, subscription: Subscription) -> None:
    if subscription.user_id is not None:
        if db.query(User).filter(User.id == subscription.user_id).with_for_update().one_or_none() is None:
            raise WebhookRejected(status.HTTP_409_CONFLICT, "SUBSCRIPTION_OWNER_UNAVAILABLE")
    elif subscription.organization_id is not None:
        if db.query(Organization).filter(Organization.id == subscription.organization_id).with_for_update().one_or_none() is None:
            raise WebhookRejected(status.HTTP_409_CONFLICT, "SUBSCRIPTION_OWNER_UNAVAILABLE")
    else:
        raise WebhookRejected(status.HTTP_409_CONFLICT, "SUBSCRIPTION_OWNER_UNAVAILABLE")


def _subject_access_restriction(db: Session, subscription: Subscription | None) -> str | None:
    """Return a fail-closed privacy restriction for candidate subscriptions.

    The user row is locked by ``_lock_subscription_owner`` before this lookup.
    Payment evidence is still recorded, but a deleted/restricted subject must
    never regain an entitlement through a delayed provider event.  Missing
    migration-20 state is an operational failure, not permission to proceed.
    """
    if subscription is None or subscription.user_id is None:
        return None
    try:
        owner = db.get(User, subscription.user_id)
        state = (
            db.query(R13PrivacySubjectState)
            .filter(R13PrivacySubjectState.subject_user_id == subscription.user_id)
            .with_for_update()
            .one_or_none()
        )
    except SQLAlchemyError:
        db.rollback()
        raise WebhookRejected(status.HTTP_503_SERVICE_UNAVAILABLE, "PRIVACY_STATE_UNAVAILABLE") from None
    if state is None:
        return "PRIVACY_STATE_UNAVAILABLE"
    if owner is None or not owner.is_active:
        return "ACCOUNT_ACCESS_REVOKED"
    if state.state != "ACTIVE":
        return "ACCOUNT_ACCESS_REVOKED"
    return None


def _organization_access_restriction(db: Session, subscription: Subscription | None) -> str | None:
    """Keep payment evidence while preventing a closed tenant from regaining access."""
    if subscription is None or subscription.organization_id is None:
        return None
    organization = (
        db.query(Organization)
        .filter(Organization.id == subscription.organization_id)
        .one_or_none()
    )
    if organization is None:
        return "ORGANIZATION_UNAVAILABLE"
    if organization.lifecycle_status != "ACTIVE":
        return "ORGANIZATION_CLOSED"
    return None


def _notify_payment_outcome(
    db: Session,
    *,
    subscription: Subscription | None,
    processing_state: str,
    now: datetime,
    source_task_id: int | None = None,
) -> None:
    if subscription is None:
        return
    template = "PAYMENT_RECONCILIATION_REQUIRED" if processing_state == "RECONCILIATION_REQUIRED" else "SUBSCRIPTION_STATUS_UPDATED"
    params = {"processing_state": processing_state} if template == "PAYMENT_RECONCILIATION_REQUIRED" else {"subscription_state": subscription.status}
    if subscription.user_id is not None:
        create_notification(
            db,
            user_id=subscription.user_id,
            template_code=template,
            parameters=params,
            notification_kind="BILLING",
            now=now,
            source_task_id=source_task_id,
        )
        return
    if subscription.organization_id is not None:
        owner = (
            db.query(OrganizationMembership)
            .filter(
                OrganizationMembership.organization_id == subscription.organization_id,
                OrganizationMembership.role == OrganizationRole.OWNER.value,
                OrganizationMembership.status == OrganizationMembershipStatus.ACTIVE.value,
            )
            .order_by(OrganizationMembership.id)
            .first()
        )
        if owner is not None:
            create_notification(
                db,
                user_id=owner.user_id,
                organization_id=subscription.organization_id,
                template_code=template,
                parameters=params,
                notification_kind="BILLING",
                now=now,
                source_task_id=source_task_id,
            )


def _parent_event(db: Session, provider_key: str, parent_id: str | None) -> PaymentEvent | None:
    if not parent_id:
        return None
    return (
        db.query(PaymentEvent)
        .filter(PaymentEvent.provider_key == provider_key, PaymentEvent.provider_event_id == parent_id)
        .one_or_none()
    )


def _latest_subscription_revision(
    db: Session,
    *,
    subscription_id: int | None,
    exclude_event_id: int | None = None,
) -> int:
    """Return the highest applied causal revision for one subscription.

    Payment reconciliation sequences are payment-identity scoped, but provider
    revisions are an aggregate lifecycle ordering.  A delayed event must not
    bypass that ordering merely by presenting a new payment identity.  The
    Rejected, stale and reconciliation-required rows remain immutable evidence
    but are not authoritative lifecycle progress.  The subscription row is
    already locked by the caller, so this read is stable against concurrent
    processing for the same owner.
    """
    if subscription_id is None:
        return 0
    query = (
        db.query(func.max(PaymentEvent.provider_revision))
        .join(
            PaymentEventProcessing,
            PaymentEventProcessing.payment_event_id == PaymentEvent.id,
        )
        .filter(
            PaymentEvent.subscription_id == subscription_id,
            # Immutable rejected, stale and reconciliation-required evidence
            # is retained but did not advance the authoritative lifecycle.
            PaymentEventProcessing.state == "APPLIED",
        )
    )
    if exclude_event_id is not None:
        query = query.filter(PaymentEvent.id != exclude_event_id)
    value = query.scalar()
    return int(value or 0)


def _reusable_identity(
    db: Session,
    *,
    provider_key: str,
    value: str | None,
    column,
    subscription: Subscription | None,
    repeatable: bool,
    allow_unapplied_retry: bool = False,
) -> str | None:
    """Respect migration-18 identity indexes without merging tenants.

    Checkout and provider-subscription IDs identify an aggregate and may occur
    on more than one event, but migration 18 stores each only once.  Later
    events keep their immutable event ID and local subscription FK instead.
    Payment IDs identify one capture identity.  Adjustment events may carry
    that same provider payment reference, but the migration-18 unique index
    stores it only on the first immutable event; later adjustment evidence is
    linked through the local subscription and reconciliation rows.
    """
    if not value:
        return None
    existing = (
        db.query(PaymentEvent)
        .filter(PaymentEvent.provider_key == provider_key, column == value)
        .one_or_none()
    )
    if existing is None:
        return value
    if subscription is None or existing.subscription_id != subscription.id:
        raise WebhookRejected(status.HTTP_409_CONFLICT, "CROSS_TENANT_PAYMENT_ASSOCIATION")
    if repeatable:
        return None
    if allow_unapplied_retry:
        processing = (
            db.query(PaymentEventProcessing)
            .filter(PaymentEventProcessing.payment_event_id == existing.id)
            .one_or_none()
        )
        if processing is not None and processing.state == "RECONCILIATION_REQUIRED":
            return None
    raise WebhookRejected(status.HTTP_409_CONFLICT, "DUPLICATE_PAYMENT_IDENTITY")


def _period_end(start: datetime, interval: str) -> datetime:
    return start + (timedelta(days=365) if interval == "YEAR" else timedelta(days=30))


def _after(previous: datetime | None, candidate: datetime) -> datetime:
    if previous is None or candidate > previous:
        return candidate
    return previous + timedelta(microseconds=1)


def _semantic_conflict(subscription: Subscription | None, payload: WebhookPayload) -> str | None:
    if payload.event_kind in {"CAPTURED", "REFUND_PARTIAL", "REFUND_FULL", "REVERSED"}:
        if (
            payload.amount_minor is None
            or payload.amount_minor <= 0
            or payload.provider_payment_id is None
            or payload.currency != "INR"
        ):
            return "INCOMPLETE_FINANCIAL_EVENT"
    if subscription is None:
        return None
    if payload.currency not in {None, subscription.currency, "INR"}:
        return "CURRENCY_MISMATCH"
    if payload.event_kind == "CAPTURED" and payload.amount_minor != subscription.amount_minor:
        return "AMOUNT_MISMATCH"
    if payload.plan_version is not None and payload.plan_version != subscription.plan_version:
        return "PLAN_VERSION_MISMATCH"
    return None


def _apply_event(
    db: Session,
    *,
    subscription: Subscription | None,
    reconciliation: PaymentReconciliation | None,
    payload: WebhookPayload,
    now: datetime,
) -> tuple[str, str | None]:
    if subscription is None:
        return "RECONCILIATION_REQUIRED", "SUBSCRIPTION_NOT_RESOLVED"
    if subscription.status in {"EXPIRED", "REVOKED"}:
        return "NOOP_STALE", "TERMINAL_SUBSCRIPTION"
    if payload.event_kind in {"CHECKOUT_CREATED", "AUTHORIZED"}:
        return "APPLIED", None
    if payload.event_kind == "FAILED":
        if subscription.status == "ACTIVE":
            subscription.status = "PAST_DUE"
            subscription.state_version += 1
            subscription.updated_at = _after(subscription.updated_at, now)
        return "APPLIED", "PAYMENT_FAILED"
    if payload.event_kind == "CAPTURED":
        if reconciliation is None:
            return "RECONCILIATION_REQUIRED", "PAYMENT_RECONCILIATION_NOT_FOUND"
        start = subscription.period_end if subscription.period_end and subscription.period_end > payload.occurred_at else payload.occurred_at
        subscription.period_start = start
        subscription.period_end = _period_end(start, subscription.interval)
        subscription.status = "ACTIVE"
        subscription.cancel_at_period_end = False
        subscription.state_version += 1
        subscription.updated_at = _after(subscription.updated_at, now)
        reconciliation.captured_minor += payload.amount_minor or 0
        reconciliation.payment_state = "CAPTURED"
        reconciliation.updated_at = now
        return "APPLIED", None
    if reconciliation is None:
        return "RECONCILIATION_REQUIRED", "PAYMENT_RECONCILIATION_NOT_FOUND"
    amount = payload.amount_minor or 0
    if payload.event_kind == "REFUND_PARTIAL":
        if reconciliation.refunded_minor + reconciliation.reversed_minor + amount > reconciliation.captured_minor:
            return "REJECTED", "OVER_REFUND"
        reconciliation.refunded_minor += amount
        reconciliation.payment_state = "PARTIALLY_REFUNDED"
        subscription.status = "RECONCILIATION_REQUIRED"
    elif payload.event_kind == "REFUND_FULL":
        remaining = reconciliation.captured_minor - reconciliation.refunded_minor - reconciliation.reversed_minor
        if amount != remaining:
            return "REJECTED", "FULL_REFUND_MISMATCH"
        reconciliation.refunded_minor += amount
        reconciliation.payment_state = "REFUNDED"
        subscription.status = "REVOKED"
    elif payload.event_kind == "REVERSED":
        if reconciliation.refunded_minor + reconciliation.reversed_minor + amount > reconciliation.captured_minor:
            return "REJECTED", "OVER_REVERSAL"
        reconciliation.reversed_minor += amount
        reconciliation.payment_state = "REVERSED"
        subscription.status = "REVOKED"
    elif payload.event_kind == "CHARGEBACK_PENDING":
        reconciliation.payment_state = "CHARGEBACK_PENDING"
        subscription.status = "RECONCILIATION_REQUIRED"
    elif payload.event_kind == "CHARGEBACK_CONFIRMED":
        reconciliation.payment_state = "CHARGEBACK_CONFIRMED"
        subscription.status = "REVOKED"
    reconciliation.updated_at = now
    subscription.state_version += 1
    subscription.updated_at = _after(subscription.updated_at, now)
    return "APPLIED", None


def _record_processing(
    db: Session,
    *,
    event: PaymentEvent,
    state: str,
    now: datetime,
    reason: str | None,
) -> PaymentEventProcessing:
    processing = PaymentEventProcessing(
        payment_event_id=event.id,
        state=state,
        attempt_count=1,
        last_error_code=reason,
        created_at=now,
        updated_at=now,
        state_version=1,
    )
    db.add(processing)
    db.flush()
    return processing


def _advance_processing(
    processing: PaymentEventProcessing,
    *,
    state: str,
    now: datetime,
    reason: str | None = None,
) -> None:
    """Advance the migration-21 processing version for every mutation."""
    processing.state = state
    processing.state_version += 1
    processing.last_error_code = reason
    processing.updated_at = _after(processing.updated_at, now)


def _replay_existing_event(
    db: Session,
    *,
    existing: PaymentEvent,
    payload: WebhookPayload,
) -> WebhookResult:
    """Return the durable result for an already-committed provider event.

    The first event-id lookup happens before the aggregate lock.  A concurrent
    exact delivery can therefore miss that row while another worker is still
    applying it.  Callers repeat the lookup after taking the owner/subscription
    locks and use this helper so an exact retry is idempotent while a changed
    payload remains a hard identity conflict.
    """
    processing = (
        db.query(PaymentEventProcessing)
        .filter(PaymentEventProcessing.payment_event_id == existing.id)
        .with_for_update()
        .one_or_none()
    )
    if existing.payload_digest != payload.payload_digest:
        # A conflicting retry is not evidence that the already-applied event
        # became ambiguous.  Preserve its processing state and immutable
        # evidence; reject only the new request and roll back the lock.
        db.rollback()
        raise WebhookRejected(status.HTTP_409_CONFLICT, "CONFLICTING_EVENT_IDENTITY")
    state = processing.state if processing else "RECONCILIATION_REQUIRED"
    reason = None
    if state == "PROCESSING":
        state = "RECONCILIATION_REQUIRED"
        reason = "PROCESSING_INCOMPLETE"
    db.commit()
    return WebhookResult(
        processing_state=state,
        replayed=True,
        event_recorded=False,
        subscription_state=None,
        reason_code=reason,
    )


def process_webhook(
    db: Session,
    *,
    provider_key: str,
    raw_body: bytes,
    signature_header: str,
    keyring: WebhookKeyRing | None = None,
    now: datetime | None = None,
    canonical_path: str | None = None,
    signature_verified: object = False,
) -> WebhookResult:
    provider_key = provider_key.strip().casefold()
    if not _PROVIDER_KEY.fullmatch(provider_key):
        raise WebhookRejected(status.HTTP_404_NOT_FOUND, "UNKNOWN_PAYMENT_PROVIDER")
    ensure_payment_webhook_context(provider_key)
    instant = now or datetime.now(UTC)
    if instant.tzinfo is None:
        raise WebhookRejected(status.HTTP_422_UNPROCESSABLE_ENTITY, "INVALID_WEBHOOK_TIMESTAMP")
    instant = instant.astimezone(UTC)
    if signature_verified is not _RAZORPAY_SIGNATURE_VERIFIED:
        verify_webhook_signature(
            raw_body,
            signature_header,
            keyring=keyring or WebhookKeyRing.from_settings(),
            now=instant,
            canonical_path=canonical_path,
        )
    payload = parse_webhook_payload(raw_body)

    try:
        existing = (
            db.query(PaymentEvent)
            .filter(
                PaymentEvent.provider_key == provider_key,
                PaymentEvent.provider_event_id == payload.provider_event_id,
            )
            .with_for_update()
            .one_or_none()
        )
        if existing is not None:
            return _replay_existing_event(db, existing=existing, payload=payload)

        subscription = _resolve_subscription(db, provider_key, payload)
        privacy_restriction = None
        organization_restriction = None
        if subscription is not None:
            # The owner subject is always acquired before the subscription and
            # payment/reconciliation rows.  This is the same order used by
            # R12.2 commands and prevents owner/subscription deadlocks.
            _lock_subscription_owner(db, subscription)
            subscription = (
                db.query(Subscription)
                .filter(Subscription.id == subscription.id)
                .with_for_update()
                .one()
            )
            privacy_restriction = _subject_access_restriction(db, subscription)
            organization_restriction = _organization_access_restriction(db, subscription)
        # Repeat the event-id lookup after the aggregate lock.  Two identical
        # deliveries can both miss the pre-lock lookup; the second worker must
        # replay the committed winner rather than treating its payment identity
        # as an unrelated duplicate.
        existing_after_lock = (
            db.query(PaymentEvent)
            .filter(
                PaymentEvent.provider_key == provider_key,
                PaymentEvent.provider_event_id == payload.provider_event_id,
            )
            .with_for_update()
            .one_or_none()
        )
        if existing_after_lock is not None:
            return _replay_existing_event(db, existing=existing_after_lock, payload=payload)
        parent = _parent_event(db, provider_key, payload.parent_event_id)
        parent_processing = None
        if parent is not None:
            parent_processing = (
                db.query(PaymentEventProcessing)
                .filter(PaymentEventProcessing.payment_event_id == parent.id)
                .one_or_none()
            )
        causal_error = None
        if payload.parent_event_id and parent is None:
            causal_error = "UNKNOWN_CAUSAL_PARENT"
        elif parent is not None and (
            parent_processing is None or parent_processing.state != "APPLIED"
        ):
            # A causal link is valid only to an event whose financial effect
            # committed.  Reconciliation-required, rejected and other
            # unapplied evidence must never become a predecessor that lets a
            # later event advance the subscription cursor.
            causal_error = "CAUSAL_PARENT_NOT_APPLIED"
        elif parent is not None and subscription is not None and parent.subscription_id != subscription.id:
            causal_error = "CROSS_TENANT_CAUSAL_PARENT"
        elif (
            parent is not None
            and payload.provider_revision is not None
            and parent.provider_revision is not None
            and payload.provider_revision != parent.provider_revision + 1
        ):
            causal_error = "INVALID_CAUSAL_REVISION"
        stored_checkout_id = _reusable_identity(
            db,
            provider_key=provider_key,
            value=payload.provider_checkout_id,
            column=PaymentEvent.provider_checkout_id,
            subscription=subscription,
            repeatable=True,
        )
        stored_subscription_id = _reusable_identity(
            db,
            provider_key=provider_key,
            value=payload.provider_subscription_id,
            column=PaymentEvent.provider_subscription_id,
            subscription=subscription,
            repeatable=True,
        )
        stored_payment_id = _reusable_identity(
            db,
            provider_key=provider_key,
            value=payload.provider_payment_id,
            column=PaymentEvent.provider_payment_id,
            subscription=subscription,
            repeatable=payload.event_kind in _REPEATABLE_PAYMENT_EVENT_KINDS,
            allow_unapplied_retry=payload.event_kind == "CAPTURED",
        )
        semantic_error = _semantic_conflict(subscription, payload)
        if subscription is not None and subscription.status not in {"EXPIRED", "REVOKED"}:
            if (
                payload.provider_checkout_id
                and subscription.provider_checkout_id
                and payload.provider_checkout_id != subscription.provider_checkout_id
            ):
                semantic_error = "CHECKOUT_ID_MISMATCH"
            if (
                payload.provider_subscription_id
                and subscription.provider_subscription_id
                and payload.provider_subscription_id != subscription.provider_subscription_id
            ):
                semantic_error = "SUBSCRIPTION_ID_MISMATCH"
        if causal_error:
            semantic_error = None
        event = PaymentEvent(
            provider_key=provider_key,
            provider_event_id=payload.provider_event_id,
            provider_checkout_id=stored_checkout_id,
            provider_payment_id=stored_payment_id,
            provider_subscription_id=stored_subscription_id,
            subscription_id=subscription.id if subscription is not None else None,
            event_kind=payload.event_kind,
            payload_digest=payload.payload_digest,
            causal_parent_event_id=parent.id if parent is not None else None,
            provider_revision=payload.provider_revision,
            amount_minor=payload.amount_minor,
            currency=payload.currency or "INR",
            occurred_at=payload.occurred_at,
            received_at=instant,
            verification_state="CONFLICT" if semantic_error else "VERIFIED",
        )
        db.add(event)
        db.flush()
        # ``payment_events.id`` is the existing PostgreSQL BIGSERIAL local
        # ingestion sequence.  It is allocated only after the owner and
        # subscription locks above, so concurrent effects for one aggregate
        # have a deterministic local order without a new migration column.
        processing = _record_processing(
            db,
            event=event,
            state="PROCESSING",
            now=instant,
            reason=semantic_error,
        )
        if semantic_error:
            _advance_processing(processing, state="REJECTED", now=instant, reason=semantic_error)
            db.commit()
            raise WebhookRejected(status.HTTP_409_CONFLICT, semantic_error)
        if causal_error:
            _advance_processing(processing, state="RECONCILIATION_REQUIRED", now=instant, reason=causal_error)
            _notify_payment_outcome(db, subscription=subscription, processing_state="RECONCILIATION_REQUIRED", now=instant, source_task_id=None)
            db.commit()
            return WebhookResult(
                "RECONCILIATION_REQUIRED",
                False,
                True,
                subscription.status if subscription else None,
                causal_error,
            )

        if privacy_restriction is not None:
            _advance_processing(processing, state="RECONCILIATION_REQUIRED", now=instant, reason=privacy_restriction)
            _notify_payment_outcome(db, subscription=subscription, processing_state="RECONCILIATION_REQUIRED", now=instant)
            db.commit()
            return WebhookResult(
                "RECONCILIATION_REQUIRED",
                False,
                True,
                subscription.status if subscription else None,
                privacy_restriction,
            )

        if organization_restriction is not None:
            _advance_processing(processing, state="RECONCILIATION_REQUIRED", now=instant, reason=organization_restriction)
            _notify_payment_outcome(db, subscription=subscription, processing_state="RECONCILIATION_REQUIRED", now=instant)
            db.commit()
            return WebhookResult(
                "RECONCILIATION_REQUIRED",
                False,
                True,
                subscription.status if subscription else None,
                organization_restriction,
            )

        if subscription is not None and subscription.status not in {"EXPIRED", "REVOKED"}:
            if subscription.provider_key not in {None, provider_key}:
                _advance_processing(processing, state="REJECTED", now=instant, reason="PROVIDER_IDENTITY_MISMATCH")
                db.commit()
                raise WebhookRejected(status.HTTP_409_CONFLICT, "PROVIDER_IDENTITY_MISMATCH")
            identity_changed = False
            if subscription.provider_key != provider_key:
                identity_changed = True
            subscription.provider_key = provider_key
            if payload.provider_checkout_id and not subscription.provider_checkout_id:
                subscription.provider_checkout_id = payload.provider_checkout_id
                identity_changed = True
            if payload.provider_subscription_id and not subscription.provider_subscription_id:
                subscription.provider_subscription_id = payload.provider_subscription_id
                identity_changed = True
            if identity_changed:
                subscription.state_version += 1
                subscription.updated_at = _after(subscription.updated_at, instant)

        reconciliation = None
        created_reconciliation = False
        if payload.provider_payment_id:
            reconciliation = (
                db.query(PaymentReconciliation)
                .filter(
                    PaymentReconciliation.provider_key == provider_key,
                    PaymentReconciliation.provider_payment_id == payload.provider_payment_id,
                )
                .with_for_update()
                .one_or_none()
            )
            if reconciliation is None and payload.event_kind in {"REFUND_PARTIAL", "REFUND_FULL", "REVERSED", "CHARGEBACK_PENDING", "CHARGEBACK_CONFIRMED"}:
                _advance_processing(processing, state="RECONCILIATION_REQUIRED", now=instant, reason="PAYMENT_RECONCILIATION_NOT_FOUND")
                _notify_payment_outcome(db, subscription=subscription, processing_state="RECONCILIATION_REQUIRED", now=instant)
                db.commit()
                return WebhookResult("RECONCILIATION_REQUIRED", False, True, subscription.status if subscription else None, "PAYMENT_RECONCILIATION_NOT_FOUND")
            if reconciliation is None and payload.event_kind == "CAPTURED":
                reconciliation = PaymentReconciliation(
                    payment_event_id=event.id,
                    provider_key=provider_key,
                    provider_payment_id=payload.provider_payment_id,
                    captured_minor=0,
                    refunded_minor=0,
                    reversed_minor=0,
                    payment_state="CAPTURED",
                    last_causal_sequence=0,
                    created_at=instant,
                    updated_at=instant,
                )
                db.add(reconciliation)
                db.flush()
                created_reconciliation = True

        # Payment reconciliation sequences protect one payment identity, while
        # applied provider revisions order the complete subscription lifecycle.
        # Use both under the subscription lock so a delayed capture cannot
        # create a new payment identity and renew an already-expired aggregate.
        subscription_revision = _latest_subscription_revision(
            db,
            subscription_id=subscription.id if subscription is not None else None,
            exclude_event_id=event.id,
        )
        payment_revision = reconciliation.last_causal_sequence if reconciliation is not None else 0
        causal_revision = max(subscription_revision, payment_revision)
        if payload.provider_revision is not None:
            if payload.provider_revision <= causal_revision:
                _advance_processing(processing, state="NOOP_STALE", now=instant, reason="STALE_REVISION")
                if created_reconciliation:
                    db.delete(reconciliation)
                db.commit()
                return WebhookResult("NOOP_STALE", False, True, subscription.status if subscription else None, "STALE_REVISION")
            if payload.provider_revision > causal_revision + 1 and parent is None:
                _advance_processing(processing, state="RECONCILIATION_REQUIRED", now=instant, reason="CAUSAL_GAP")
                _notify_payment_outcome(db, subscription=subscription, processing_state="RECONCILIATION_REQUIRED", now=instant)
                if reconciliation is not None:
                    reconciliation.payment_state = "RECONCILIATION_REQUIRED"
                    reconciliation.updated_at = instant
                db.commit()
                return WebhookResult("RECONCILIATION_REQUIRED", False, True, subscription.status if subscription else None, "CAUSAL_GAP")
        if (
            payload.event_kind in {"CAPTURED", "REFUND_PARTIAL", "REFUND_FULL", "REVERSED", "CHARGEBACK_PENDING", "CHARGEBACK_CONFIRMED"}
            and payload.provider_revision is None
            and parent is None
            and causal_revision > 0
        ):
            _advance_processing(processing, state="RECONCILIATION_REQUIRED", now=instant, reason="MISSING_CAUSAL_ORDER")
            _notify_payment_outcome(db, subscription=subscription, processing_state="RECONCILIATION_REQUIRED", now=instant)
            if reconciliation is not None:
                reconciliation.payment_state = "RECONCILIATION_REQUIRED"
                reconciliation.updated_at = instant
            db.commit()
            return WebhookResult(
                "RECONCILIATION_REQUIRED",
                False,
                True,
                subscription.status if subscription else None,
                "MISSING_CAUSAL_ORDER",
            )

        result_state, reason = _apply_event(
            db,
            subscription=subscription,
            reconciliation=reconciliation,
            payload=payload,
            now=instant,
        )
        _advance_processing(processing, state=result_state, now=instant, reason=reason)
        processing.applied_state_version = subscription.state_version if subscription else None
        _notify_payment_outcome(db, subscription=subscription, processing_state=result_state, now=instant)
        if reconciliation is not None and payload.provider_revision is not None:
            reconciliation.last_causal_sequence = payload.provider_revision
        if result_state == "NOOP_STALE" and created_reconciliation:
            # A terminal subscription is immutable evidence, not a new
            # captured payment aggregate.  Do not leave a sequence-zero
            # reconciliation row that could be mistaken for a financial effect.
            db.delete(reconciliation)
        db.commit()
        return WebhookResult(
            processing_state=result_state,
            replayed=False,
            event_recorded=True,
            subscription_state=subscription.status if subscription else None,
            reason_code=reason,
        )
    except WebhookRejected:
        if db.in_transaction():
            db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        concurrent = (
            db.query(PaymentEvent)
            .filter(
                PaymentEvent.provider_key == provider_key,
                PaymentEvent.provider_event_id == payload.provider_event_id,
            )
            .one_or_none()
        )
        if concurrent is not None and concurrent.payload_digest == payload.payload_digest:
            db.commit()
            return WebhookResult(
                processing_state="APPLIED",
                replayed=True,
                event_recorded=False,
            )
        raise WebhookRejected(status.HTTP_409_CONFLICT, "PAYMENT_IDENTITY_CONFLICT") from exc
    except Exception as exc:
        db.rollback()
        raise WebhookRejected(status.HTTP_409_CONFLICT, "PAYMENT_PROCESSING_FAILED") from exc


def recover_stale_processing(
    db: Session,
    *,
    provider_key: str,
    provider_event_id: str,
    now: datetime | None = None,
    max_age: timedelta = timedelta(minutes=5),
) -> WebhookResult:
    """Fail closed on a durable event left in PROCESSING after a crash.

    Migration 18 has no lease column, so recovery is intentionally explicit and
    offline-only: an operator/reconciliation worker may mark an old processing
    row as reconciliation-required, but may not replay its financial effect.
    The event and any reconciliation evidence remain immutable/retained.
    """
    provider_key = provider_key.strip().casefold()
    if not _PROVIDER_KEY.fullmatch(provider_key):
        raise WebhookRejected(status.HTTP_404_NOT_FOUND, "UNKNOWN_PAYMENT_PROVIDER")
    ensure_offline_webhook_context()
    _ensure_offline_provider(provider_key)
    if max_age <= timedelta(0):
        raise WebhookRejected(status.HTTP_422_UNPROCESSABLE_ENTITY, "INVALID_RECOVERY_WINDOW")
    instant = now or datetime.now(UTC)
    if instant.tzinfo is None:
        raise WebhookRejected(status.HTTP_422_UNPROCESSABLE_ENTITY, "INVALID_RECOVERY_TIMESTAMP")
    instant = instant.astimezone(UTC)
    event_id = _bounded_identifier(provider_event_id, code="INVALID_EVENT_ID")
    event = (
        db.query(PaymentEvent)
        .filter(PaymentEvent.provider_key == provider_key, PaymentEvent.provider_event_id == event_id)
        .one_or_none()
    )
    if event is None:
        raise WebhookRejected(status.HTTP_404_NOT_FOUND, "WEBHOOK_EVENT_UNAVAILABLE")
    subscription = None
    if event.subscription_id is not None:
        subscription = db.query(Subscription).filter(Subscription.id == event.subscription_id).one()
        _lock_subscription_owner(db, subscription)
        subscription = db.query(Subscription).filter(Subscription.id == event.subscription_id).with_for_update().one()
    event = db.query(PaymentEvent).filter(PaymentEvent.id == event.id).with_for_update().one()
    processing = db.query(PaymentEventProcessing).filter(PaymentEventProcessing.payment_event_id == event.id).with_for_update().one_or_none()
    if processing is None:
        raise WebhookRejected(status.HTTP_404_NOT_FOUND, "WEBHOOK_EVENT_UNAVAILABLE")
    if processing.state != "PROCESSING":
        db.commit()
        return WebhookResult(processing.state, True, False, reason_code="ALREADY_RESOLVED")
    if processing.updated_at > instant - max_age:
        db.rollback()
        raise WebhookRejected(status.HTTP_409_CONFLICT, "PROCESSING_NOT_STALE")
    reconciliation = (
        db.query(PaymentReconciliation)
        .filter(PaymentReconciliation.payment_event_id == event.id)
        .with_for_update()
        .one_or_none()
    )
    _advance_processing(processing, state="RECONCILIATION_REQUIRED", now=instant, reason="PROCESSING_TIMEOUT")
    if reconciliation is not None:
        reconciliation.payment_state = "RECONCILIATION_REQUIRED"
        reconciliation.updated_at = instant
    db.commit()
    return WebhookResult(
        "RECONCILIATION_REQUIRED",
        False,
        False,
        subscription.status if subscription else None,
        "PROCESSING_TIMEOUT",
    )
