"""Guarded PostgreSQL behavioral coverage for the R12.3 payment lifecycle.

These tests deliberately exercise the real webhook processor and migration-18
constraints.  They are not a replacement for the owner aggregate; they make
the acceptance matrix explicit and keep the lifecycle boundary executable.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import hashlib
import hmac
import json
from threading import Barrier, Thread
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import SecretStr
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.db.database import SessionLocal, engine
from app.models.subscription import (
    PaymentEvent,
    PaymentEventProcessing,
    PaymentReconciliation,
    Subscription,
    SubscriptionPlan,
)
from app.models.organization import Organization, OrganizationMembership
from app.models.user import User
from app.services.payment_webhook_service import (
    WebhookKeyRing,
    WebhookRejected,
    process_webhook,
    recover_stale_processing,
)
from app.services.payment_adapter import AdapterResult
from app.services.subscription_command_service import cancel_candidate
from tests.migration_test_helpers import reset_latest_disposable_schema
from tests.synthetic_identity import SYNTHETIC_PASSWORD_HASH


NOW = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
KEY = b"r12-postgres-lifecycle-key"


@pytest.fixture(scope="module", autouse=True)
def _restore_latest_disposable_schema_after_immutable_lifecycle_tests():
    """Keep committed payment evidence out of later historical tests.

    Lifecycle rows are intentionally immutable, so deleting them in teardown
    would bypass the production evidence guard.  The guarded disposable
    database is instead rebuilt before and after this module, before historical
    migration modules execute.  This is never enabled for the retained or main
    database.
    """
    reset_latest_disposable_schema(engine)
    yield
    reset_latest_disposable_schema(engine)


@pytest.fixture
def webhook_context(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "test")
    monkeypatch.setattr(settings, "PAYMENT_WEBHOOK_OFFLINE_ENABLED", True)
    monkeypatch.setattr(settings, "PAYMENT_WEBHOOK_SIGNING_KEY", SecretStr(KEY.decode()))
    monkeypatch.setattr(settings, "PAYMENT_WEBHOOK_SIGNING_KEY_ID", "test-v1")
    return WebhookKeyRing(current_id="test-v1", current_key=KEY)


def _subscription(db, *, amount_minor: int = 19900, organization_id: int | None = None) -> Subscription:
    token = uuid4().hex
    plan = (
        db.query(SubscriptionPlan)
        .filter(SubscriptionPlan.audience == ("EMPLOYER" if organization_id else "CANDIDATE"), SubscriptionPlan.tier == "PREMIUM")
        .order_by(SubscriptionPlan.id)
        .first()
    )
    assert plan is not None
    user = None
    if organization_id is None:
        user = User(
            full_name="R12.3 lifecycle candidate",
            email=f"r123-{token}@example.test",
            password_hash=SYNTHETIC_PASSWORD_HASH,
        )
        db.add(user)
        db.flush()
    sub = Subscription(
        audience=plan.audience,
        user_id=user.id if user else None,
        organization_id=organization_id,
        plan_id=plan.id,
        plan_version=plan.version,
        currency="INR",
        amount_minor=amount_minor,
        interval=plan.interval,
        status="PENDING",
        provider_key="test",
        provider_checkout_id=f"co-{token}",
        provider_subscription_id=f"ps-{token}",
        state_version=1,
        created_at=NOW,
        updated_at=NOW,
    )
    db.add(sub)
    db.commit()
    db.refresh(sub)
    return sub


def _body(
    *,
    event_id: str,
    kind: str,
    subscription: Subscription,
    payment_id: str | None = None,
    amount_minor: int | None = None,
    currency: str = "INR",
    revision: int | None = None,
    parent_event_id: str | None = None,
    plan_version: int | None = 1,
    provider_checkout_id: str | None = None,
    provider_subscription_id: str | None = None,
    occurred_at: datetime | None = None,
) -> tuple[bytes, str]:
    event_time = occurred_at or NOW
    value = {
        "event_id": event_id,
        "kind": kind,
        "checkout_id": provider_checkout_id or subscription.provider_checkout_id,
        "subscription_id": provider_subscription_id or subscription.provider_subscription_id,
        "payment_id": payment_id,
        "amount_minor": amount_minor,
        "currency": currency,
        "occurred_at": event_time.isoformat(),
        "revision": revision,
        "parent_event_id": parent_event_id,
        "plan_version": plan_version,
    }
    raw = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    timestamp = int(event_time.timestamp())
    digest = hmac.new(KEY, str(timestamp).encode() + b"." + raw, hashlib.sha256).hexdigest()
    return raw, f"t={timestamp},v1={digest},kid=test-v1"


def _deliver(ring, *, event_id, kind, subscription, payment_id=None, amount_minor=None, revision=None, parent_event_id=None, plan_version=1, currency="INR", provider_checkout_id=None, provider_subscription_id=None, now: datetime | None = None, occurred_at: datetime | None = None):
    instant = now or NOW
    raw, signature = _body(
        event_id=event_id,
        kind=kind,
        subscription=subscription,
        payment_id=payment_id,
        amount_minor=amount_minor,
        currency=currency,
        revision=revision,
        parent_event_id=parent_event_id,
        plan_version=plan_version,
        provider_checkout_id=provider_checkout_id,
        provider_subscription_id=provider_subscription_id,
        occurred_at=occurred_at or instant,
    )
    with SessionLocal() as db:
        return process_webhook(
            db,
            provider_key="test",
            raw_body=raw,
            signature_header=signature,
            keyring=ring,
            now=instant,
        )


def test_r123_capture_only_grants_entitlement_and_authorization_does_not(webhook_context):
    ring = webhook_context
    with SessionLocal() as db:
        subscription = _subscription(db)
        sub_id = subscription.id
        from app.services.subscription_service import candidate_entitlement

        # Authorization is evidence only; no premium entitlement exists until
        # a verified capture is applied.
        assert candidate_entitlement(db, db.get(User, subscription.user_id)).tier == "FREE"
    authorized = _deliver(ring, event_id=f"auth-{uuid4().hex}", kind="AUTHORIZED", subscription=subscription)
    assert authorized.processing_state == "APPLIED"
    with SessionLocal() as db:
        assert db.get(Subscription, sub_id).status == "PENDING"
        subscription = db.get(Subscription, sub_id)
    captured = _deliver(ring, event_id=f"cap-{uuid4().hex}", kind="CAPTURED", subscription=subscription, payment_id=f"pay-{uuid4().hex}", amount_minor=19900, revision=1)
    assert captured.processing_state == "APPLIED"
    with SessionLocal() as db:
        current = db.get(Subscription, sub_id)
        assert current.status == "ACTIVE"
        assert current.period_end is not None
        assert candidate_entitlement(db, db.get(User, current.user_id)).tier == "PREMIUM"


def test_r123_exact_replay_conflict_and_immutable_evidence(webhook_context):
    ring = webhook_context
    with SessionLocal() as db:
        subscription = _subscription(db)
        event_id = f"cap-{uuid4().hex}"
        payment_id = f"pay-{uuid4().hex}"
    first = _deliver(ring, event_id=event_id, kind="CAPTURED", subscription=subscription, payment_id=payment_id, amount_minor=19900, revision=1)
    assert first.processing_state == "APPLIED"
    replay = _deliver(ring, event_id=event_id, kind="CAPTURED", subscription=subscription, payment_id=payment_id, amount_minor=19900, revision=1)
    assert replay.processing_state == "APPLIED"
    assert first.event_recorded and replay.replayed
    with pytest.raises(WebhookRejected) as conflict:
        _deliver(ring, event_id=event_id, kind="CAPTURED", subscription=subscription, payment_id=payment_id, amount_minor=19000, revision=1)
    assert conflict.value.code == "CONFLICTING_EVENT_IDENTITY"
    with SessionLocal() as db:
        assert db.query(PaymentEvent).filter(PaymentEvent.provider_event_id == event_id).count() == 1
        assert db.query(PaymentEventProcessing).join(PaymentEvent).filter(PaymentEvent.provider_event_id == event_id).one().state == "APPLIED"
        event = db.query(PaymentEvent).filter(PaymentEvent.provider_event_id == event_id).one()
        original_digest = event.payload_digest
        event.payload_digest = "b" * 64
        with pytest.raises(SQLAlchemyError):
            db.commit()
        db.rollback()
        assert db.get(PaymentEvent, event.id).payload_digest == original_digest


def test_r123_renewal_expiry_and_stale_capture_cannot_reactivate(webhook_context):
    ring = webhook_context
    with SessionLocal() as db:
        subscription = _subscription(db)
        sub_id = subscription.id
    first_capture_id = f"cap-{uuid4().hex}"
    _deliver(ring, event_id=first_capture_id, kind="CAPTURED", subscription=subscription, payment_id=f"pay-{uuid4().hex}", amount_minor=19900, revision=1)
    with SessionLocal() as db:
        current = db.get(Subscription, sub_id)
    failed_id = f"failed-{uuid4().hex}"
    failed = _deliver(
        ring,
        event_id=failed_id,
        kind="FAILED",
        subscription=current,
        revision=2,
        parent_event_id=first_capture_id,
    )
    assert failed.processing_state == "APPLIED"
    with SessionLocal() as db:
        assert db.get(Subscription, sub_id).status == "PAST_DUE"
        current = db.get(Subscription, sub_id)
    renewal_id = f"renew-{uuid4().hex}"
    renewal_payment_id = f"pay-{uuid4().hex}"
    renewal = _deliver(ring, event_id=renewal_id, kind="CAPTURED", subscription=current, payment_id=renewal_payment_id, amount_minor=19900, revision=3, parent_event_id=failed_id)
    assert renewal.processing_state == "APPLIED"
    renewal_replay = _deliver(ring, event_id=renewal_id, kind="CAPTURED", subscription=current, payment_id=renewal_payment_id, amount_minor=19900, revision=3, parent_event_id=failed_id)
    assert renewal_replay.replayed and renewal_replay.processing_state == "APPLIED"
    with SessionLocal() as db:
        current = db.get(Subscription, sub_id)
        assert current.period_end is not None
        assert current.period_start is not None
        expected_period_days = 365 if current.interval == "YEAR" else 30
        assert current.period_end - current.period_start >= timedelta(days=expected_period_days - 1)
        paid_period_end = current.period_end
        from app.services.subscription_service import candidate_entitlement

        evaluation_time = current.period_end + timedelta(seconds=1)
        entitlement = candidate_entitlement(
            db,
            db.get(User, current.user_id),
            now=evaluation_time,
        )
        assert entitlement.tier == "FREE"
        assert entitlement.state == "EXPIRED"
        stale = _deliver(
            ring,
            event_id=f"stale-{uuid4().hex}",
            kind="CAPTURED",
            subscription=current,
            payment_id=f"pay-{uuid4().hex}",
            amount_minor=19900,
            revision=1,
            now=evaluation_time,
            occurred_at=evaluation_time,
        )
    assert stale.processing_state == "NOOP_STALE"
    with SessionLocal() as db:
        current = db.get(Subscription, sub_id)
        assert current.status == "ACTIVE"
        assert current.period_end == paid_period_end
        assert current.period_end is not None
        current.status = "EXPIRED"
        current.state_version += 1
        current.updated_at = evaluation_time + timedelta(microseconds=1)
        db.commit()
        current = db.get(Subscription, sub_id)
    terminal = _deliver(
        ring,
        event_id=f"terminal-{uuid4().hex}",
        kind="CAPTURED",
        subscription=current,
        payment_id=f"pay-{uuid4().hex}",
        amount_minor=19900,
        revision=4,
        now=evaluation_time + timedelta(seconds=1),
        occurred_at=evaluation_time + timedelta(seconds=1),
    )
    assert terminal.processing_state == "NOOP_STALE"
    assert terminal.reason_code == "TERMINAL_SUBSCRIPTION"
    with SessionLocal() as db:
        assert db.get(Subscription, sub_id).status == "EXPIRED"


def test_r123_adverse_events_for_prior_payment_apply_after_later_renewal(webhook_context):
    """A newer aggregate revision must not discard legitimate old-payment adjustments."""
    ring = webhook_context

    def renewed_subscription() -> tuple[int, Subscription, str, str, str]:
        with SessionLocal() as db:
            subscription = _subscription(db)
            sub_id = subscription.id
        capture_id = f"prior-capture-{uuid4().hex}"
        prior_payment_id = f"prior-payment-{uuid4().hex}"
        _deliver(
            ring,
            event_id=capture_id,
            kind="CAPTURED",
            subscription=subscription,
            payment_id=prior_payment_id,
            amount_minor=19900,
            revision=1,
        )
        with SessionLocal() as db:
            current = db.get(Subscription, sub_id)
        renewal_id = f"later-renewal-{uuid4().hex}"
        _deliver(
            ring,
            event_id=renewal_id,
            kind="CAPTURED",
            subscription=current,
            payment_id=f"later-payment-{uuid4().hex}",
            amount_minor=19900,
            revision=2,
            parent_event_id=capture_id,
        )
        with SessionLocal() as db:
            return sub_id, db.get(Subscription, sub_id), capture_id, prior_payment_id, renewal_id

    _, current, _, prior_payment_id, renewal_id = renewed_subscription()
    partial = _deliver(
        ring,
        event_id=f"prior-partial-{uuid4().hex}",
        kind="REFUND_PARTIAL",
        subscription=current,
        payment_id=prior_payment_id,
        amount_minor=5000,
        revision=3,
        parent_event_id=renewal_id,
    )
    assert partial.processing_state == "APPLIED"
    with SessionLocal() as db:
        assert db.get(Subscription, current.id).status == "RECONCILIATION_REQUIRED"

    _, current, _, prior_payment_id, renewal_id = renewed_subscription()
    full = _deliver(
        ring,
        event_id=f"prior-full-{uuid4().hex}",
        kind="REFUND_FULL",
        subscription=current,
        payment_id=prior_payment_id,
        amount_minor=19900,
        revision=3,
        parent_event_id=renewal_id,
    )
    assert full.processing_state == "APPLIED"
    with SessionLocal() as db:
        assert db.get(Subscription, current.id).status == "REVOKED"

    _, current, _, prior_payment_id, renewal_id = renewed_subscription()
    reversed_result = _deliver(
        ring,
        event_id=f"prior-reversal-{uuid4().hex}",
        kind="REVERSED",
        subscription=current,
        payment_id=prior_payment_id,
        amount_minor=19900,
        revision=3,
        parent_event_id=renewal_id,
    )
    assert reversed_result.processing_state == "APPLIED"
    with SessionLocal() as db:
        assert db.get(Subscription, current.id).status == "REVOKED"

    sub_id, current, _, prior_payment_id, renewal_id = renewed_subscription()
    pending_id = f"prior-chargeback-pending-{uuid4().hex}"
    pending = _deliver(
        ring,
        event_id=pending_id,
        kind="CHARGEBACK_PENDING",
        subscription=current,
        payment_id=prior_payment_id,
        revision=3,
        parent_event_id=renewal_id,
    )
    assert pending.processing_state == "APPLIED"
    with SessionLocal() as db:
        current = db.get(Subscription, sub_id)
    confirmed = _deliver(
        ring,
        event_id=f"prior-chargeback-confirmed-{uuid4().hex}",
        kind="CHARGEBACK_CONFIRMED",
        subscription=current,
        payment_id=prior_payment_id,
        revision=4,
        parent_event_id=pending_id,
    )
    assert confirmed.processing_state == "APPLIED"
    with SessionLocal() as db:
        assert db.get(Subscription, sub_id).status == "REVOKED"


def test_r123_mismatch_and_cross_tenant_association_fail_closed(webhook_context):
    ring = webhook_context
    with SessionLocal() as db:
        first = _subscription(db)
        second = _subscription(db)
        with pytest.raises(WebhookRejected) as amount:
            _deliver(
                ring,
                event_id=f"amount-{uuid4().hex}",
                kind="CAPTURED",
                subscription=first,
                payment_id=f"pay-{uuid4().hex}",
                amount_minor=19000,
                revision=1,
            )
        assert amount.value.code == "AMOUNT_MISMATCH"
        with pytest.raises(WebhookRejected) as cross_tenant:
            _deliver(
                ring,
                event_id=f"cross-{uuid4().hex}",
                kind="CAPTURED",
                subscription=first,
                payment_id=f"pay-{uuid4().hex}",
                amount_minor=19900,
                revision=1,
                provider_subscription_id=second.provider_subscription_id,
            )
        assert cross_tenant.value.code is not None
        # An explicitly malformed currency never reaches persistence.
        raw, signature = _body(event_id=f"bad-{uuid4().hex}", kind="CAPTURED", subscription=second, payment_id=f"pay-{uuid4().hex}", amount_minor=19900, revision=1, currency="USD")
        with pytest.raises(WebhookRejected) as currency:
            process_webhook(db, provider_key="test", raw_body=raw, signature_header=signature, keyring=ring, now=NOW)
        assert currency.value.code == "INVALID_CURRENCY"


def test_r123_causal_gap_out_of_order_and_plan_mismatch_are_reconciliation_safe(webhook_context):
    ring = webhook_context
    with SessionLocal() as db:
        subscription = _subscription(db)
    gap_id = f"gap-{uuid4().hex}"
    gap = _deliver(ring, event_id=gap_id, kind="CAPTURED", subscription=subscription, payment_id=f"pay-{uuid4().hex}", amount_minor=19900, revision=2)
    assert gap.processing_state == "RECONCILIATION_REQUIRED"
    with SessionLocal() as db:
        assert db.get(Subscription, subscription.id).status == "PENDING"
        current = db.get(Subscription, subscription.id)
    mismatch_id = f"mismatch-{uuid4().hex}"
    with pytest.raises(WebhookRejected) as mismatch_error:
        _deliver(ring, event_id=mismatch_id, kind="CAPTURED", subscription=current, payment_id=f"pay-{uuid4().hex}", amount_minor=19900, revision=1, plan_version=99)
    assert mismatch_error.value.code == "PLAN_VERSION_MISMATCH"
    with SessionLocal() as db:
        assert db.query(PaymentEventProcessing).join(PaymentEvent).filter(
            PaymentEvent.provider_event_id == mismatch_id
        ).one().state == "REJECTED"
    with SessionLocal() as db:
        current = db.get(Subscription, subscription.id)
    unapplied_parent = _deliver(
        ring,
        event_id=f"unapplied-parent-child-{uuid4().hex}",
        kind="CAPTURED",
        subscription=current,
        payment_id=f"pay-{uuid4().hex}",
        amount_minor=19900,
        revision=3,
        parent_event_id=gap_id,
    )
    assert unapplied_parent.processing_state == "RECONCILIATION_REQUIRED"
    assert unapplied_parent.reason_code == "CAUSAL_PARENT_NOT_APPLIED"
    with SessionLocal() as db:
        assert db.get(Subscription, subscription.id).status == "PENDING"
        current = db.get(Subscription, subscription.id)
    recovered = _deliver(
        ring,
        event_id=f"recovered-{uuid4().hex}",
        kind="CAPTURED",
        subscription=current,
        payment_id=f"pay-{uuid4().hex}",
        amount_minor=19900,
        revision=1,
    )
    assert recovered.processing_state == "APPLIED"


def test_r123_refund_full_overrefund_reversal_and_chargeback_transitions(webhook_context):
    ring = webhook_context
    with SessionLocal() as db:
        subscription = _subscription(db)
        sub_id = subscription.id
    capture_id = f"cap-{uuid4().hex}"
    payment_id = f"pay-{uuid4().hex}"
    _deliver(ring, event_id=capture_id, kind="CAPTURED", subscription=subscription, payment_id=payment_id, amount_minor=19900, revision=1)
    with SessionLocal() as db:
        current = db.get(Subscription, sub_id)
    stale_adjustment = _deliver(
        ring,
        event_id=f"stale-adjustment-{uuid4().hex}",
        kind="REFUND_PARTIAL",
        subscription=current,
        payment_id=payment_id,
        amount_minor=1000,
        revision=1,
        parent_event_id=None,
    )
    assert stale_adjustment.processing_state == "NOOP_STALE"
    partial_id = f"partial-{uuid4().hex}"
    partial = _deliver(ring, event_id=partial_id, kind="REFUND_PARTIAL", subscription=current, payment_id=payment_id, amount_minor=5000, revision=2, parent_event_id=capture_id)
    assert partial.processing_state == "APPLIED"
    with SessionLocal() as db:
        current = db.get(Subscription, sub_id)
        reconciliation = db.query(PaymentReconciliation).filter_by(provider_payment_id=payment_id).one()
        assert reconciliation.refunded_minor == 5000
        assert current.status == "RECONCILIATION_REQUIRED"
    over = _deliver(ring, event_id=f"over-{uuid4().hex}", kind="REFUND_PARTIAL", subscription=current, payment_id=payment_id, amount_minor=20000, revision=3, parent_event_id=partial_id)
    assert over.processing_state == "REJECTED"
    with SessionLocal() as db:
        assert db.query(PaymentReconciliation).filter_by(provider_payment_id=payment_id).one().refunded_minor == 5000


def test_r123_full_refund_reversal_and_chargeback_states_revoke_or_deny(webhook_context):
    ring = webhook_context

    def captured_subscription() -> tuple[int, Subscription, str, str]:
        with SessionLocal() as db:
            sub = _subscription(db)
            sub_id = sub.id
        capture_id = f"cap-{uuid4().hex}"
        payment_id = f"pay-{uuid4().hex}"
        _deliver(ring, event_id=capture_id, kind="CAPTURED", subscription=sub, payment_id=payment_id, amount_minor=19900, revision=1)
        with SessionLocal() as db:
            return sub_id, db.get(Subscription, sub_id), capture_id, payment_id

    sub_id, current, capture_id, payment_id = captured_subscription()
    full = _deliver(ring, event_id=f"full-{uuid4().hex}", kind="REFUND_FULL", subscription=current, payment_id=payment_id, amount_minor=19900, revision=2, parent_event_id=capture_id)
    assert full.processing_state == "APPLIED"
    with SessionLocal() as db:
        assert db.get(Subscription, sub_id).status == "REVOKED"

    sub_id, current, capture_id, payment_id = captured_subscription()
    reversed_result = _deliver(ring, event_id=f"reverse-{uuid4().hex}", kind="REVERSED", subscription=current, payment_id=payment_id, amount_minor=19900, revision=2, parent_event_id=capture_id)
    assert reversed_result.processing_state == "APPLIED"
    with SessionLocal() as db:
        assert db.get(Subscription, sub_id).status == "REVOKED"

    sub_id, current, capture_id, payment_id = captured_subscription()
    pending_id = f"cb-pending-{uuid4().hex}"
    pending = _deliver(ring, event_id=pending_id, kind="CHARGEBACK_PENDING", subscription=current, payment_id=payment_id, revision=2, parent_event_id=capture_id)
    assert pending.processing_state == "APPLIED"
    with SessionLocal() as db:
        assert db.get(Subscription, sub_id).status == "RECONCILIATION_REQUIRED"
        current = db.get(Subscription, sub_id)
    with SessionLocal() as db:
        assert db.query(PaymentEvent).filter_by(provider_event_id=pending_id).one()
        current = db.get(Subscription, sub_id)
    confirmed = _deliver(ring, event_id=f"cb-confirmed-{uuid4().hex}", kind="CHARGEBACK_CONFIRMED", subscription=current, payment_id=payment_id, revision=3, parent_event_id=pending_id)
    assert confirmed.processing_state == "APPLIED"
    with SessionLocal() as db:
        assert db.get(Subscription, sub_id).status == "REVOKED"


def test_r123_concurrent_duplicate_delivery_has_one_event_and_one_effect(webhook_context):
    ring = webhook_context
    with SessionLocal() as db:
        subscription = _subscription(db)
        event_id = f"concurrent-{uuid4().hex}"
        payment_id = f"pay-{uuid4().hex}"
    delivery_barrier = Barrier(2)
    results: list[object] = []
    errors: list[BaseException] = []

    def deliver() -> None:
        delivery_barrier.wait()
        try:
            results.append(_deliver(ring, event_id=event_id, kind="CAPTURED", subscription=subscription, payment_id=payment_id, amount_minor=19900, revision=1))
        except BaseException as error:
            errors.append(error)

    threads = [Thread(target=deliver) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=15)
    assert all(not thread.is_alive() for thread in threads)
    assert not errors
    assert len(results) == 2
    assert sorted(result.replayed for result in results) == [False, True]
    assert {result.processing_state for result in results} == {"APPLIED"}
    with SessionLocal() as db:
        assert db.query(PaymentEvent).filter_by(provider_event_id=event_id).count() == 1
        assert db.query(PaymentReconciliation).filter_by(provider_payment_id=payment_id).one().captured_minor == 19900

    # A different provider event cannot reuse a capture identity.  This is a
    # genuine financial conflict, unlike the exact concurrent replay above.
    with pytest.raises(WebhookRejected) as conflict:
        _deliver(
            ring,
            event_id=f"different-{uuid4().hex}",
            kind="CAPTURED",
            subscription=subscription,
            payment_id=payment_id,
            amount_minor=19900,
            revision=2,
        )
    assert conflict.value.code == "DUPLICATE_PAYMENT_IDENTITY"


def test_r123_concurrent_cancellation_and_capture_have_one_serialized_outcome(webhook_context):
    ring = webhook_context
    with SessionLocal() as db:
        subscription = _subscription(db)
        subscription.status = "ACTIVE"
        subscription.period_start = NOW
        subscription.period_end = NOW + timedelta(days=30)
        subscription.state_version += 1
        subscription.updated_at = NOW + timedelta(microseconds=1)
        db.commit()
        db.refresh(subscription)
        actor_id = subscription.user_id
        public_id = subscription.public_id
        expected_subscription_version = subscription.state_version
    start_barrier = Barrier(2)
    outcomes: list[str] = []
    errors: list[BaseException] = []

    class CancelAdapter:
        def cancel_subscription(self, **_kwargs):
            return AdapterResult("offline-cancel-r123", "SUCCEEDED")

        def create_checkout_intent(self, **_kwargs):  # pragma: no cover
            raise AssertionError("unexpected checkout")

        def lookup(self, **_kwargs):  # pragma: no cover
            return AdapterResult("offline-cancel-r123", "UNKNOWN")

    def cancel() -> None:
        try:
            start_barrier.wait()
            with SessionLocal() as db:
                result = cancel_candidate(
                    db,
                    actor_id=actor_id,
                    subscription_public_id=public_id,
                    expected_subscription_version=expected_subscription_version,
                    idempotency_key=f"cancel-{uuid4().hex}",
                    now=NOW,
                    adapter=CancelAdapter(),
                )
                outcomes.append(result.command.command_state)
        except HTTPException as error:
            outcomes.append(str(error.status_code))
        except BaseException as error:
            errors.append(error)

    def capture() -> None:
        try:
            start_barrier.wait()
            result = _deliver(
                ring,
                event_id=f"concurrent-capture-{uuid4().hex}",
                kind="CAPTURED",
                subscription=subscription,
                payment_id=f"pay-{uuid4().hex}",
                amount_minor=19900,
                revision=1,
            )
            outcomes.append(result.processing_state)
        except WebhookRejected as error:
            outcomes.append(error.code)
        except BaseException as error:
            errors.append(error)

    threads = [Thread(target=cancel), Thread(target=capture)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=15)
    assert not errors
    assert len(outcomes) == 2
    with SessionLocal() as db:
        current = db.get(Subscription, subscription.id)
        assert current.status in {"ACTIVE", "CANCEL_AT_PERIOD_END"}


def test_r123_stale_processing_recovery_is_non_replaying_and_persistent(webhook_context):
    ring = webhook_context
    with SessionLocal() as db:
        subscription = _subscription(db)
        event_id = f"crash-{uuid4().hex}"
        payment_id = f"pay-{uuid4().hex}"
        event = PaymentEvent(
            provider_key="test", provider_event_id=event_id, provider_payment_id=payment_id,
            subscription_id=subscription.id, event_kind="CAPTURED", payload_digest="a" * 64,
            amount_minor=19900, currency="INR", occurred_at=NOW, received_at=NOW,
            verification_state="VERIFIED",
        )
        db.add(event)
        db.flush()
        db.add(PaymentEventProcessing(payment_event_id=event.id, state="PROCESSING", attempt_count=1, created_at=NOW - timedelta(minutes=10), updated_at=NOW - timedelta(minutes=10)))
        db.commit()
        result = recover_stale_processing(db, provider_key="test", provider_event_id=event_id, now=NOW, max_age=timedelta(minutes=5))
        assert result.reason_code == "PROCESSING_TIMEOUT"
        assert db.get(Subscription, subscription.id).status == "PENDING"


def test_r123_free_access_survives_unconfirmed_and_reconciliation_states(webhook_context):
    from app.services.subscription_service import candidate_entitlement

    with SessionLocal() as db:
        subscription = _subscription(db)
        user_id = subscription.user_id
        entitlement = candidate_entitlement(db, db.get(User, user_id))
        assert entitlement.tier == "FREE"
        assert entitlement.state == "FREE_BASELINE"
        subscription.status = "RECONCILIATION_REQUIRED"
        subscription.period_start = NOW
        subscription.period_end = NOW + timedelta(days=30)
        subscription.state_version += 1
        subscription.updated_at = NOW + timedelta(microseconds=1)
        db.commit()
        entitlement = candidate_entitlement(db, db.get(User, user_id))
        assert entitlement.tier == "FREE"
        assert entitlement.state == "RECONCILIATION_REQUIRED"


def test_r123_employer_reconciliation_denies_premium_without_cross_tenant_leak(webhook_context):
    from app.services.subscription_service import organization_entitlement

    with SessionLocal() as db:
        token = uuid4().hex
        owner = User(
            full_name="R12.3 employer owner",
            email=f"r123-owner-{token}@example.test",
            password_hash=SYNTHETIC_PASSWORD_HASH,
        )
        db.add(owner)
        db.flush()
        org = Organization(
            legal_name=f"R12.3 Legal {token}",
            display_name=f"R12.3 Employer {token}",
            jurisdiction="IN",
            entity_type="COMPANY",
            lifecycle_status="ACTIVE",
            verification_status="VERIFIED",
            created_by_user_id=owner.id,
            lifecycle_changed_at=NOW,
            verification_changed_at=NOW,
            created_at=NOW,
            updated_at=NOW,
        )
        db.add(org)
        db.flush()
        db.add(
            OrganizationMembership(
                organization_id=org.id,
                user_id=owner.id,
                role="OWNER",
                status="ACTIVE",
                joined_at=NOW,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        db.flush()
        subscription = _subscription(db, organization_id=org.id, amount_minor=99900)
        subscription.status = "RECONCILIATION_REQUIRED"
        subscription.period_start = NOW
        subscription.period_end = NOW + timedelta(days=30)
        subscription.state_version += 1
        subscription.updated_at = NOW + timedelta(microseconds=1)
        db.commit()
        result = organization_entitlement(db, owner, org.public_id)
        assert result.tier == "FREE"
        assert result.state == "RECONCILIATION_REQUIRED"
