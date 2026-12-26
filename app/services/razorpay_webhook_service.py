"""Bounded Razorpay Test Mode webhook verification and translation.

Razorpay signs the original request body with a dedicated webhook secret.  The
translator emits only the small internal event vocabulary consumed by
``payment_webhook_service``.  Events without a local causal revision are
allowed to enter the existing reconciliation path; they never bypass its
causal-order or entitlement safeguards.
"""

from __future__ import annotations

from datetime import UTC, datetime
import hmac
import json
import re
from typing import Any

from app.core.config import settings
from app.services.payment_webhook_service import (
    MAX_WEBHOOK_BODY_BYTES,
    WebhookRejected,
    ensure_payment_webhook_context,
)


_EVENT_MAP = {
    "subscription.authenticated": "AUTHORIZED",
    "subscription.activated": "AUTHORIZED",
    "subscription.charged": "CAPTURED",
    "payment.authorized": "AUTHORIZED",
    "payment.captured": "CAPTURED",
    "payment.failed": "FAILED",
    # The final refund event is classified below from the payment total and
    # cumulative refunded amount; the placeholder keeps it in the explicit
    # allowlist while incomplete refund envelopes fail closed.
    "refund.processed": "REFUND_PARTIAL",
    "payment.dispute.created": "CHARGEBACK_PENDING",
    "payment.dispute.lost": "CHARGEBACK_CONFIRMED",
}
# ``refund.created`` and failed/pending refund events are deliberately not
# mapped: they are not proof that money was returned.  They must go to the
# existing manual reconciliation path instead of changing entitlement.
_ALLOWED_RAZORPAY_TOP_LEVEL = frozenset(
    {"id", "event", "created_at", "payload", "account_id", "contains", "entity"}
)


def verify_razorpay_signature(raw_body: bytes, supplied_signature: str) -> None:
    ensure_payment_webhook_context("razorpay")
    if len(raw_body) > MAX_WEBHOOK_BODY_BYTES:
        raise WebhookRejected(413, "WEBHOOK_BODY_TOO_LARGE")
    if not isinstance(supplied_signature, str) or len(supplied_signature) != 64:
        raise WebhookRejected(401, "INVALID_WEBHOOK_SIGNATURE")
    try:
        provided = bytes.fromhex(supplied_signature)
    except ValueError as exc:
        raise WebhookRejected(401, "INVALID_WEBHOOK_SIGNATURE") from exc
    secret = settings.RAZORPAY_WEBHOOK_SECRET.get_secret_value().encode("utf-8")
    if not secret or not hmac.compare_digest(hmac.digest(secret, raw_body, "sha256"), provided):
        raise WebhookRejected(401, "INVALID_WEBHOOK_SIGNATURE")


def verify_razorpay_checkout_signature(
    *,
    payment_id: str,
    returned_subscription_id: str,
    expected_subscription_id: str,
    supplied_signature: str,
) -> None:
    """Verify the Standard Checkout callback without granting entitlement.

    Razorpay's subscription callback is signed with the API key secret over
    ``payment_id|server_subscription_id``.  The subscription ID used in the
    digest is always the value stored locally when the checkout command was
    created; a browser-supplied subscription ID cannot replace it.  A valid
    callback only proves authorization and must still wait for a signed
    captured-payment webhook before entitlement changes.
    """
    ensure_payment_webhook_context("razorpay")
    if (
        not isinstance(payment_id, str)
        or not re.fullmatch(r"^pay_[A-Za-z0-9]+$", payment_id)
        or not isinstance(returned_subscription_id, str)
        or not re.fullmatch(r"^sub_[A-Za-z0-9]+$", returned_subscription_id)
        or not isinstance(expected_subscription_id, str)
        or not re.fullmatch(r"^sub_[A-Za-z0-9]+$", expected_subscription_id)
    ):
        raise WebhookRejected(422, "INVALID_CHECKOUT_IDENTITY")
    if returned_subscription_id != expected_subscription_id:
        raise WebhookRejected(409, "SUBSCRIPTION_ID_MISMATCH")
    if not isinstance(supplied_signature, str) or len(supplied_signature) != 64:
        raise WebhookRejected(401, "INVALID_CHECKOUT_SIGNATURE")
    try:
        provided = bytes.fromhex(supplied_signature)
    except ValueError as exc:
        raise WebhookRejected(401, "INVALID_CHECKOUT_SIGNATURE") from exc
    secret = settings.RAZORPAY_KEY_SECRET.get_secret_value().encode("utf-8")
    material = f"{payment_id}|{expected_subscription_id}".encode("utf-8")
    if not secret or not hmac.compare_digest(hmac.digest(secret, material, "sha256"), provided):
        raise WebhookRejected(401, "INVALID_CHECKOUT_SIGNATURE")


def _entity(parsed: dict[str, Any], name: str) -> dict[str, Any]:
    payload = parsed.get("payload")
    if not isinstance(payload, dict):
        return {}
    wrapper = payload.get(name)
    if not isinstance(wrapper, dict):
        return {}
    entity = wrapper.get("entity")
    return entity if isinstance(entity, dict) else {}


def _identifier(value: Any) -> str | None:
    return value if isinstance(value, str) and 0 < len(value) <= 180 else None


def translate_razorpay_event(raw_body: bytes) -> bytes:
    if len(raw_body) > MAX_WEBHOOK_BODY_BYTES:
        raise WebhookRejected(413, "WEBHOOK_BODY_TOO_LARGE")
    try:
        parsed = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise WebhookRejected(422, "MALFORMED_WEBHOOK") from exc
    if not isinstance(parsed, dict):
        raise WebhookRejected(422, "MALFORMED_WEBHOOK")
    if set(parsed) - _ALLOWED_RAZORPAY_TOP_LEVEL:
        raise WebhookRejected(422, "UNSUPPORTED_RAZORPAY_FIELDS")
    event_name = parsed.get("event")
    if not isinstance(event_name, str) or event_name not in _EVENT_MAP:
        raise WebhookRejected(422, "UNSUPPORTED_RAZORPAY_EVENT")
    provider_event_id = _identifier(parsed.get("id"))
    if provider_event_id is None:
        raise WebhookRejected(422, "INVALID_EVENT_ID")
    kind = _EVENT_MAP.get(event_name)
    payment = _entity(parsed, "payment")
    subscription = _entity(parsed, "subscription")
    dispute = _entity(parsed, "dispute")
    refund = _entity(parsed, "refund")
    provider_payment_id = _identifier(payment.get("id"))
    provider_subscription_id = _identifier(subscription.get("id"))
    if provider_subscription_id is None:
        provider_subscription_id = _identifier(payment.get("subscription_id"))
    if provider_payment_id is None:
        provider_payment_id = _identifier(dispute.get("payment_id"))
    amount = payment.get("amount")
    currency = payment.get("currency")
    if event_name == "refund.processed":
        provider_payment_id = _identifier(refund.get("payment_id")) or provider_payment_id
        amount = refund.get("amount")
        currency = refund.get("currency") or currency
        payment_total = payment.get("amount")
        already_refunded = payment.get("amount_refunded")
        if isinstance(payment_total, bool) or not isinstance(payment_total, int) or payment_total <= 0:
            raise WebhookRejected(422, "INCOMPLETE_REFUND_EVENT")
        if isinstance(already_refunded, bool) or not isinstance(already_refunded, int) or already_refunded <= 0:
            raise WebhookRejected(422, "INCOMPLETE_REFUND_EVENT")
        kind = "REFUND_FULL" if already_refunded >= payment_total else "REFUND_PARTIAL"
    if event_name == "payment.dispute.created" or event_name == "payment.dispute.lost":
        amount = dispute.get("amount") or payment.get("amount")
        currency = dispute.get("currency") or payment.get("currency")
    if event_name == "subscription.charged" and not provider_payment_id:
        invoice = _entity(parsed, "invoice")
        provider_payment_id = _identifier(invoice.get("payment_id"))
        amount = invoice.get("amount_paid") or amount
        currency = invoice.get("currency") or currency
    if event_name in {"payment.failed", "payment.authorized", "payment.captured", "subscription.charged", "refund.processed"}:
        if (
            not provider_payment_id
            or isinstance(amount, bool)
            or not isinstance(amount, int)
            or amount <= 0
            or currency != "INR"
        ):
            raise WebhookRejected(422, "INCOMPLETE_FINANCIAL_EVENT")
    occurred = parsed.get("created_at")
    if isinstance(occurred, int) and occurred >= 0:
        occurred_at = datetime.fromtimestamp(occurred, tz=UTC).isoformat()
    else:
        raise WebhookRejected(422, "INVALID_TIMESTAMP")
    translated = {
        "provider_event_id": provider_event_id,
        "event_kind": kind,
        "provider_payment_id": provider_payment_id,
        "provider_subscription_id": provider_subscription_id,
        "amount_minor": amount,
        "currency": currency,
        "occurred_at": occurred_at,
    }
    return json.dumps(translated, sort_keys=True, separators=(",", ":")).encode("utf-8")
