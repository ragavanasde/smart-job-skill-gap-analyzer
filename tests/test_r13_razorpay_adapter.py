"""Database-free E3 Razorpay Test Mode contracts.

These tests prove configuration, payload redaction, timeout classification and
raw-body webhook verification without contacting Razorpay or a database.
"""

from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import hmac
import json

import httpx
import pytest
from fastapi import HTTPException

from app.core.config import Settings, settings
from app.services.payment_adapter import AmbiguousProviderFailure, DefinitiveProviderFailure
from app.services.razorpay_adapter import RazorpaySandboxConfig, RazorpaySandboxPaymentAdapter
from app.services.razorpay_webhook_service import (
    translate_razorpay_event,
    verify_razorpay_checkout_signature,
    verify_razorpay_signature,
)


def _config() -> RazorpaySandboxConfig:
    return RazorpaySandboxConfig(
        key_id="rzp_test_abc",
        key_secret="test-secret-never-logged",
        webhook_secret="webhook-secret-never-logged",
        api_base_url="https://api.razorpay.com",
        plan_map={"INR:MONTH:19900": "plan_candidate_month"},
        connect_timeout_seconds=1.0,
        read_timeout_seconds=1.0,
    )


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler), base_url="https://api.razorpay.com")


def test_razorpay_adapter_posts_server_owned_plan_and_redacts_local_identity():
    observed = {}

    def handler(request: httpx.Request):
        observed["authorization"] = request.headers.get("authorization")
        observed["body"] = json.loads(request.content)
        return httpx.Response(200, json={"id": "sub_abc123"})

    adapter = RazorpaySandboxPaymentAdapter(_config(), client=_client(handler))
    result = adapter.create_checkout_intent(
        owner_reference="subscription:owner-sensitive-id",
        amount_minor=19900,
        currency="INR",
        interval="MONTH",
        idempotency_reference="command-private-key",
    )
    assert result.provider_reference == "sub_abc123"
    assert result.provider_key == "razorpay"
    assert result.reference_kind == "subscription"
    assert observed["authorization"].startswith("Basic ")
    assert observed["body"]["plan_id"] == "plan_candidate_month"
    assert observed["body"]["total_count"] == 120
    serialized = json.dumps(observed["body"])
    assert "owner-sensitive-id" not in serialized
    assert "command-private-key" not in serialized


def test_razorpay_checkout_signature_uses_server_subscription_identity_and_never_grants_capture():
    monkeypatch_values = {
        "ENVIRONMENT": "test",
        "PAYMENT_PROVIDER": "razorpay_test",
        "RAZORPAY_TEST_MODE_ENABLED": True,
        "RAZORPAY_KEY_SECRET": type(settings.RAZORPAY_KEY_SECRET)("api-secret-never-logged"),
        "RAZORPAY_WEBHOOK_SECRET": type(settings.RAZORPAY_WEBHOOK_SECRET)("webhook-secret-never-logged"),
    }
    original = {name: getattr(settings, name) for name in monkeypatch_values}
    try:
        for name, value in monkeypatch_values.items():
            setattr(settings, name, value)
        material = b"pay_abc123|sub_server123"
        signature = hmac.new(b"api-secret-never-logged", material, hashlib.sha256).hexdigest()
        verify_razorpay_checkout_signature(
            payment_id="pay_abc123",
            returned_subscription_id="sub_server123",
            expected_subscription_id="sub_server123",
            supplied_signature=signature,
        )
        with pytest.raises(HTTPException) as error:
            verify_razorpay_checkout_signature(
                payment_id="pay_abc123",
                returned_subscription_id="sub_browser123",
                expected_subscription_id="sub_server123",
                supplied_signature=signature,
            )
        assert error.value.detail == "SUBSCRIPTION_ID_MISMATCH"
    finally:
        for name, value in original.items():
            setattr(settings, name, value)


def test_razorpay_adapter_maps_timeout_to_ambiguous_without_retrying():
    calls = []

    def handler(_request: httpx.Request):
        calls.append(1)
        raise httpx.ReadTimeout("synthetic timeout")

    adapter = RazorpaySandboxPaymentAdapter(_config(), client=_client(handler))
    with pytest.raises(AmbiguousProviderFailure):
        adapter.create_checkout_intent(
            owner_reference="subscription:owner",
            amount_minor=19900,
            currency="INR",
            interval="MONTH",
            idempotency_reference="command-1234",
        )
    assert calls == [1]


def test_razorpay_adapter_rejects_missing_server_plan_mapping():
    adapter = RazorpaySandboxPaymentAdapter(_config(), client=_client(lambda _: httpx.Response(200, json={"id": "sub_x"})))
    with pytest.raises(DefinitiveProviderFailure):
        adapter.create_checkout_intent(
            owner_reference="subscription:owner",
            amount_minor=999900,
            currency="INR",
            interval="YEAR",
            idempotency_reference="command-1234",
        )


def test_razorpay_adapter_cancels_only_server_bound_subscription_identity():
    observed = {}

    def handler(request: httpx.Request):
        observed["method"] = request.method
        observed["path"] = request.url.path
        observed["body"] = json.loads(request.content)
        return httpx.Response(200, json={"id": "sub_abc123"})

    adapter = RazorpaySandboxPaymentAdapter(_config(), client=_client(handler))
    result = adapter.cancel_subscription(
        provider_reference="sub_abc123",
        idempotency_reference="command-private-key",
    )
    assert result.outcome == "SUCCEEDED"
    assert result.reference_kind == "subscription"
    assert observed == {
        "method": "POST",
        "path": "/v1/subscriptions/sub_abc123/cancel",
        "body": {
            "cancel_at_cycle_end": 1,
            "notes": {"command_ref": hashlib.sha256(b"command-private-key").hexdigest()[:32]},
        },
    }


def test_razorpay_payment_retrieval_is_allowlisted_and_does_not_return_raw_payload():
    def handler(request: httpx.Request):
        assert request.method == "GET"
        assert request.url.path == "/v1/payments/pay_abc123"
        return httpx.Response(
            200,
            json={
                "id": "pay_abc123",
                "amount": 19900,
                "currency": "INR",
                "status": "captured",
                "subscription_id": "sub_abc123",
                "card": {"number": "must-not-be-returned"},
            },
        )

    snapshot = RazorpaySandboxPaymentAdapter(_config(), client=_client(handler)).retrieve_payment(payment_id="pay_abc123")
    assert snapshot.payment_id == "pay_abc123"
    assert snapshot.subscription_id == "sub_abc123"
    assert snapshot.amount_minor == 19900
    assert snapshot.currency == "INR"
    assert snapshot.status == "captured"
    assert not hasattr(snapshot, "card")


def test_razorpay_configuration_is_disabled_by_default_and_production_rejects_activation():
    assert settings.PAYMENT_PROVIDER == "offline"
    with pytest.raises(Exception, match="Production Razorpay activation"):
        Settings(
            DATABASE_URL="postgresql://unused/test",
            ENVIRONMENT="production",
            JWT_SECRET_KEY="R14-production-only-synthetic-secret-9!xYz",
            FRONTEND_URL="https://frontend.example.test",
            BACKEND_URL="https://api.example.test",
            TRUSTED_PROXY_IPS="127.0.0.1/32",
            CORS_ORIGINS="https://frontend.example.test",
            RESUME_STORAGE_BACKEND="s3",
            RESUME_S3_ENDPOINT_URL="https://objects.example.test",
            RESUME_S3_REGION="region-1",
            RESUME_S3_BUCKET="private-resumes",
            RESUME_S3_PREFIX="tenant/resumes",
            RESUME_S3_VERSIONING="enabled",
            PAYMENT_PROVIDER="razorpay_test",
            RAZORPAY_TEST_MODE_ENABLED=True,
            RAZORPAY_KEY_ID="rzp_test_x",
            RAZORPAY_KEY_SECRET="secret",
            RAZORPAY_WEBHOOK_SECRET="secret",
            RAZORPAY_PLAN_MAP='{"INR:MONTH:19900":"plan_x"}',
            _env_file=None,
        )


def test_razorpay_webhook_verifies_raw_body_and_translates_only_allowlisted_fields():
    body = json.dumps(
        {
            "id": "evt_abc123",
            "event": "payment.captured",
            "created_at": int(datetime(2026, 12, 25, tzinfo=UTC).timestamp()),
            "payload": {
                "payment": {"entity": {"id": "pay_abc123", "subscription_id": "sub_abc123", "amount": 19900, "currency": "INR"}}
            },
        },
        separators=(",", ":"),
    ).encode()
    signature = hmac.new(b"webhook-secret-never-logged", body, hashlib.sha256).hexdigest()
    monkeypatch_values = {
        "ENVIRONMENT": "test",
        "PAYMENT_PROVIDER": "razorpay_test",
        "RAZORPAY_TEST_MODE_ENABLED": True,
        "RAZORPAY_WEBHOOK_SECRET": type(settings.RAZORPAY_WEBHOOK_SECRET)("webhook-secret-never-logged"),
    }
    original = {name: getattr(settings, name) for name in monkeypatch_values}
    try:
        for name, value in monkeypatch_values.items():
            setattr(settings, name, value)
        verify_razorpay_signature(body, signature)
        translated = json.loads(translate_razorpay_event(body))
    finally:
        for name, value in original.items():
            setattr(settings, name, value)
    assert translated["event_kind"] == "CAPTURED"
    assert translated["provider_payment_id"] == "pay_abc123"
    assert translated["provider_subscription_id"] == "sub_abc123"
    assert set(translated) <= {
        "provider_event_id", "event_kind", "provider_payment_id",
        "provider_subscription_id", "amount_minor", "currency", "occurred_at",
    }


def test_razorpay_webhook_rejects_bad_signature_and_unsupported_event(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "test")
    monkeypatch.setattr(settings, "PAYMENT_PROVIDER", "razorpay_test")
    monkeypatch.setattr(settings, "RAZORPAY_TEST_MODE_ENABLED", True)
    monkeypatch.setattr(settings, "RAZORPAY_WEBHOOK_SECRET", type(settings.RAZORPAY_WEBHOOK_SECRET)("webhook-secret-never-logged"))
    body = b'{"id":"evt_x","event":"payment.captured","created_at":1,"payload":{}}'
    with pytest.raises(HTTPException) as error:
        verify_razorpay_signature(body, "0" * 64)
    assert error.value.status_code == 401
    for event_name in ("subscription.cancelled", "refund.created"):
        unsupported_value = {"id": "evt_x", "event": event_name, "created_at": 1, "payload": {}}
        with pytest.raises(HTTPException) as error:
            translate_razorpay_event(json.dumps(unsupported_value).encode())
        assert error.value.status_code == 422
    unsupported_value["unexpected"] = "must-not-be-forwarded"
    with pytest.raises(HTTPException) as error:
        translate_razorpay_event(json.dumps(unsupported_value).encode())
    assert error.value.status_code == 422


@pytest.mark.parametrize(
    ("refund_amount", "cumulative_refund", "expected_kind"),
    [(5000, 5000, "REFUND_PARTIAL"), (19900, 19900, "REFUND_FULL")],
)
def test_razorpay_processed_refund_maps_only_complete_payment_evidence(
    refund_amount: int,
    cumulative_refund: int,
    expected_kind: str,
):
    body = {
        "id": f"evt_refund_{refund_amount}",
        "event": "refund.processed",
        "created_at": 1_798_761_600,
        "payload": {
            "payment": {
                "entity": {
                    "id": "pay_refund_123",
                    "amount": 19900,
                    "amount_refunded": cumulative_refund,
                    "currency": "INR",
                    "subscription_id": "sub_refund_123",
                }
            },
            "refund": {
                "entity": {
                    "id": f"rfnd_{refund_amount}",
                    "payment_id": "pay_refund_123",
                    "amount": refund_amount,
                    "currency": "INR",
                }
            },
        },
    }
    translated = json.loads(translate_razorpay_event(json.dumps(body).encode()))
    assert translated["event_kind"] == expected_kind
    assert translated["provider_payment_id"] == "pay_refund_123"
    assert translated["amount_minor"] == refund_amount


def test_razorpay_processed_refund_rejects_missing_cumulative_payment_evidence():
    body = {
        "id": "evt_refund_incomplete",
        "event": "refund.processed",
        "created_at": 1_798_761_600,
        "payload": {
            "refund": {
                "entity": {
                    "payment_id": "pay_refund_123",
                    "amount": 5000,
                    "currency": "INR",
                }
            }
        },
    }
    with pytest.raises(HTTPException) as error:
        translate_razorpay_event(json.dumps(body).encode())
    assert error.value.status_code == 422
