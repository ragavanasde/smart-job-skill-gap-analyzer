"""Database-independent R12.3 signed webhook contracts.

The guarded PostgreSQL suite exercises lifecycle state and concurrency.  These
tests keep the byte-level signature, bounded parser and production gate
executable without a database or network provider.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import hashlib
import hmac
import json

import pytest
from fastapi import HTTPException

from app.core.config import settings
from app.services.payment_webhook_service import (
    MAX_WEBHOOK_BODY_BYTES,
    WebhookKeyRing,
    WebhookRejected,
    ensure_offline_webhook_context,
    _ensure_offline_provider,
    _semantic_conflict,
    parse_webhook_payload,
    verify_webhook_signature,
)


def _body(**overrides) -> bytes:
    value = {
        "event_id": "evt-r123-001",
        "kind": "CAPTURED",
        "payment_id": "pay-r123-001",
        "subscription_id": "sub-r123-001",
        "amount_minor": 19900,
        "currency": "INR",
        "occurred_at": "2026-12-20T12:00:00+00:00",
        "revision": 1,
    }
    value.update(overrides)
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _signature(body: bytes, *, key: bytes = b"r12-test-signing-key", key_id: str = "test-v1", timestamp: int = 1797768000) -> str:
    digest = hmac.new(key, str(timestamp).encode("ascii") + b"." + body, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={digest},kid={key_id}"


def _path_signature(body: bytes, *, path: str = "/webhooks/payment/test") -> str:
    timestamp = 1797768000
    material = b"test-v1." + path.encode("ascii") + b"." + str(timestamp).encode("ascii") + b"." + body
    digest = hmac.new(b"r12-test-signing-key", material, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={digest},kid=test-v1"


def test_r123_parser_is_strict_and_canonicalizes_event_identity():
    first = parse_webhook_payload(_body())
    reordered = parse_webhook_payload(json.dumps(json.loads(_body()), indent=2).encode())
    assert first.provider_event_id == "evt-r123-001"
    assert first.payload_digest == reordered.payload_digest
    with pytest.raises(WebhookRejected) as error:
        parse_webhook_payload(_body(owner_user_id=7))
    assert error.value.status_code == 422
    with pytest.raises(WebhookRejected) as duplicate:
        parse_webhook_payload(b'{"event_id":"evt-r123-dup","event_id":"evt-r123-dup","kind":"CAPTURED","occurred_at":"2026-12-20T12:00:00+00:00"}')
    assert duplicate.value.code == "DUPLICATE_WEBHOOK_FIELD"


def test_r123_financial_events_require_inr_amount_and_payment_identity():
    for overrides in ({"currency": None}, {"amount_minor": None}, {"payment_id": None}):
        payload = parse_webhook_payload(_body(**overrides))
        assert _semantic_conflict(None, payload) == "INCOMPLETE_FINANCIAL_EVENT"


def test_r123_provider_registry_is_offline_allowlisted():
    _ensure_offline_provider("offline")
    _ensure_offline_provider("test")
    with pytest.raises(WebhookRejected) as error:
        _ensure_offline_provider("live-provider")
    assert error.value.status_code == 404


def test_r123_signature_uses_original_bytes_constant_time_and_rotation_window():
    now = datetime.fromtimestamp(1797768000, tz=UTC)
    ring = WebhookKeyRing(
        current_id="test-v1",
        current_key=b"r12-test-signing-key",
        previous_id="old-v1",
        previous_key=b"old-r12-key",
        previous_expires_at=now + timedelta(hours=1),
    )
    body = _body()
    assert verify_webhook_signature(body, _signature(body), keyring=ring, now=now) == 1797768000
    old_signature = _signature(body, key=b"old-r12-key", key_id="old-v1")
    assert verify_webhook_signature(body, old_signature, keyring=ring, now=now) == 1797768000
    with pytest.raises(HTTPException):
        verify_webhook_signature(body + b" ", _signature(body), keyring=ring, now=now)
    expired = WebhookKeyRing(
        current_id="test-v1",
        current_key=b"r12-test-signing-key",
        previous_id="old-v1",
        previous_key=b"old-r12-key",
        previous_expires_at=now - timedelta(seconds=1),
    )
    with pytest.raises(HTTPException):
        verify_webhook_signature(body, old_signature, keyring=expired, now=now)
    assert verify_webhook_signature(
        body,
        _path_signature(body),
        keyring=ring,
        now=now,
        canonical_path="/webhooks/payment/test",
    ) == 1797768000
    with pytest.raises(HTTPException):
        verify_webhook_signature(
            body,
            _signature(body),
            keyring=ring,
            now=now,
            canonical_path="/webhooks/payment/test",
        )


@pytest.mark.parametrize("body", [b"{" + b"x" * 20 + b"}", b"not-json"])
def test_r123_rejects_malformed_or_oversized_payloads(body):
    with pytest.raises(WebhookRejected) as error:
        parse_webhook_payload(body)
    assert body[:24] not in str(error.value.detail).encode("utf-8")
    with pytest.raises(WebhookRejected):
        parse_webhook_payload(b"x" * (MAX_WEBHOOK_BODY_BYTES + 1))


def test_r123_production_and_disabled_context_fail_closed(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "PAYMENT_WEBHOOK_OFFLINE_ENABLED", True)
    with pytest.raises(WebhookRejected) as error:
        ensure_offline_webhook_context()
    assert error.value.status_code == 503
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "PAYMENT_WEBHOOK_OFFLINE_ENABLED", False)
    with pytest.raises(WebhookRejected):
        ensure_offline_webhook_context()


def test_r123_enabled_context_without_signing_material_rejects_signature(monkeypatch):
    """Missing test-only key material must fail closed, never self-generate."""
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "PAYMENT_WEBHOOK_OFFLINE_ENABLED", True)
    monkeypatch.setattr(settings, "PAYMENT_WEBHOOK_SIGNING_KEY", type(settings.PAYMENT_WEBHOOK_SIGNING_KEY)(""))
    monkeypatch.setattr(settings, "PAYMENT_WEBHOOK_SIGNING_KEY_ID", "r12-offline-v1")
    ring = WebhookKeyRing.from_settings()
    with pytest.raises(WebhookRejected) as error:
        verify_webhook_signature(
            _body(),
            _signature(_body(), key=b"missing-key"),
            keyring=ring,
            now=datetime.fromtimestamp(1797768000, UTC),
        )
    assert error.value.code == "INVALID_WEBHOOK_SIGNATURE"
