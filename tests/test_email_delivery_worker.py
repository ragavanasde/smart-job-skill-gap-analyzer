from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import uuid4

import pytest

from app.db.database import SessionLocal
from app.models.identity import (
    EmailIdentity,
    SecurityEvent,
    VerificationChallenge,
    VerificationDeliveryIntent,
)
from app.models.user import User
from app.services.email_delivery_worker import (
    DeliveryOutcome,
    DeliveryOutcomeKind,
    claim_delivery_intent,
    complete_delivery_intent,
    reconcile_delivery_intents,
    run_delivery_batch,
)
from app.services.email_verification_service import issue_email_verification_challenge
from tests.synthetic_identity import SYNTHETIC_PASSWORD_HASH
from tests.synthetic_verification import synthetic_payload_cipher


PREFIX = "phase03-b34-"
BASE_NOW = datetime(2035, 1, 2, 3, 4, 5, tzinfo=UTC)


class FakeProvider:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []
        self.timeouts = []

    def deliver(self, request, *, timeout_seconds):
        self.requests.append(request)
        self.timeouts.append(timeout_seconds)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def _outcome(kind: DeliveryOutcomeKind) -> DeliveryOutcome:
    return DeliveryOutcome(kind)


def _create_account() -> tuple[int, int, str]:
    email = f"{PREFIX}{uuid4().hex}@example.test"
    with SessionLocal() as db:
        user = User(
            full_name="Phase 03 B3.4 Synthetic",
            email=email,
            password_hash=SYNTHETIC_PASSWORD_HASH,
        )
        db.add(user)
        db.flush()
        identity = EmailIdentity(
            user_id=user.id,
            email=email,
            normalized_email=email,
            is_primary=True,
        )
        db.add(identity)
        db.commit()
        return user.id, identity.id, email


def _issue(*, now: datetime = BASE_NOW):
    user_id, identity_id, email = _create_account()
    with SessionLocal() as db:
        issued = issue_email_verification_challenge(
            db,
            user_id=user_id,
            email_identity_id=identity_id,
            now=now,
            payload_cipher=synthetic_payload_cipher(),
        )
        db.commit()
    return user_id, identity_id, email, issued


def _intent(intent_id: int) -> VerificationDeliveryIntent:
    with SessionLocal() as db:
        intent = db.get(VerificationDeliveryIntent, intent_id)
        assert intent is not None
        db.expunge(intent)
        return intent


@pytest.fixture(autouse=True)
def cleanup_delivery_worker_fixtures():
    yield
    with SessionLocal() as db:
        user_ids = [
            row[0]
            for row in db.query(User.id).filter(User.email.like(f"{PREFIX}%")).all()
        ]
        if user_ids:
            db.query(SecurityEvent).filter(
                SecurityEvent.user_id.in_(user_ids)
                | SecurityEvent.actor_user_id.in_(user_ids)
            ).delete(synchronize_session=False)
            from tests.session_helpers import remove_default_r13_subject_states

            remove_default_r13_subject_states(db.connection(), user_ids)
            db.query(User).filter(User.id.in_(user_ids)).delete(
                synchronize_session=False
            )
        db.commit()


def test_concurrent_workers_claim_distinct_rows_with_skip_locked():
    issued = [_issue()[3], _issue()[3]]
    barrier = Barrier(2)

    def claim(owner: str):
        with SessionLocal() as db:
            barrier.wait()
            lease = claim_delivery_intent(db, owner=owner, now=BASE_NOW)
            barrier.wait()
            db.commit()
            return lease

    with ThreadPoolExecutor(max_workers=2) as executor:
        leases = list(executor.map(claim, ("worker-a", "worker-b")))

    assert all(lease is not None for lease in leases)
    assert {lease.intent_id for lease in leases} == {
        item.delivery_intent_id for item in issued
    }
    assert {lease.owner for lease in leases} == {"worker-a", "worker-b"}
    with SessionLocal() as db:
        rows = db.query(VerificationDeliveryIntent).filter(
            VerificationDeliveryIntent.id.in_([item.delivery_intent_id for item in issued])
        ).all()
        assert all(row.status == "LEASED" for row in rows)
        assert all(row.attempt_count == row.lease_generation == 1 for row in rows)


def test_concurrent_workers_cannot_claim_the_same_row():
    issued = _issue()[3]
    barrier = Barrier(2)

    def claim(owner: str):
        with SessionLocal() as db:
            barrier.wait()
            lease = claim_delivery_intent(db, owner=owner, now=BASE_NOW)
            barrier.wait()
            db.commit()
            return lease

    with ThreadPoolExecutor(max_workers=2) as executor:
        leases = list(executor.map(claim, ("worker-one", "worker-two")))

    winners = [lease for lease in leases if lease is not None]
    assert len(winners) == 1
    assert winners[0].intent_id == issued.delivery_intent_id
    intent = _intent(issued.delivery_intent_id)
    assert intent.status == "LEASED"
    assert intent.attempt_count == intent.lease_generation == 1


def test_stale_owner_generation_and_expired_lease_update_zero_rows():
    issued = _issue()[3]
    with SessionLocal() as db:
        lease = claim_delivery_intent(db, owner="worker-current", now=BASE_NOW)
        db.commit()
    assert lease is not None

    with SessionLocal() as db:
        wrong_owner = complete_delivery_intent(
            db,
            lease=replace(lease, owner="worker-stale"),
            outcome=_outcome(DeliveryOutcomeKind.ACCEPTED),
            now=BASE_NOW + timedelta(seconds=1),
        )
        db.commit()
    assert wrong_owner.updated_rows == 0

    with SessionLocal() as db:
        wrong_generation = complete_delivery_intent(
            db,
            lease=replace(lease, generation=lease.generation + 1),
            outcome=_outcome(DeliveryOutcomeKind.ACCEPTED),
            now=BASE_NOW + timedelta(seconds=1),
        )
        db.commit()
    assert wrong_generation.updated_rows == 0

    with SessionLocal() as db:
        expired = complete_delivery_intent(
            db,
            lease=lease,
            outcome=_outcome(DeliveryOutcomeKind.ACCEPTED),
            now=lease.expires_at,
        )
        db.commit()
    assert expired.updated_rows == 0
    assert _intent(issued.delivery_intent_id).status == "LEASED"


def test_successful_delivery_records_acceptance_and_erases_payload():
    _, _, email, issued = _issue()
    provider = FakeProvider(_outcome(DeliveryOutcomeKind.ACCEPTED))

    result = run_delivery_batch(
        SessionLocal,
        provider=provider,
        payload_cipher=synthetic_payload_cipher(),
        owner="worker-success",
        max_items=1,
        clock=lambda: BASE_NOW + timedelta(seconds=1),
    )

    assert result.claimed == result.sent == 1
    assert provider.timeouts == [30.0]
    assert provider.requests[0].recipient == email
    assert provider.requests[0].token == issued.token
    assert email not in repr(provider.requests[0])
    assert issued.token not in repr(provider.requests[0])
    intent = _intent(issued.delivery_intent_id)
    assert intent.status == "SENT"
    assert intent.sent_at == BASE_NOW + timedelta(seconds=1)
    assert intent.protected_payload is None
    assert intent.payload_key_version is None
    assert intent.lease_owner is None


def test_retryable_and_permanent_failures_use_controlled_states():
    retry_issued = _issue()[3]
    retry_provider = FakeProvider(_outcome(DeliveryOutcomeKind.RETRYABLE))
    retry_result = run_delivery_batch(
        SessionLocal,
        provider=retry_provider,
        payload_cipher=synthetic_payload_cipher(),
        owner="worker-retry",
        max_items=1,
        clock=lambda: BASE_NOW,
        jitter=lambda upper: upper / 2,
    )
    retry_intent = _intent(retry_issued.delivery_intent_id)
    assert retry_result.retry_wait == 1
    assert retry_intent.status == "RETRY_WAIT"
    assert retry_intent.next_attempt_at == BASE_NOW + timedelta(seconds=15)
    assert retry_intent.sanitized_failure_class == "PROVIDER_RETRYABLE"
    assert retry_intent.protected_payload is not None

    permanent_issued = _issue()[3]
    permanent_provider = FakeProvider(_outcome(DeliveryOutcomeKind.PERMANENT))
    permanent_result = run_delivery_batch(
        SessionLocal,
        provider=permanent_provider,
        payload_cipher=synthetic_payload_cipher(),
        owner="worker-permanent",
        max_items=1,
        clock=lambda: BASE_NOW,
    )
    permanent_intent = _intent(permanent_issued.delivery_intent_id)
    assert permanent_result.failed_review == 1
    assert permanent_intent.status == "FAILED_REVIEW"
    assert permanent_intent.sanitized_failure_class == "PROVIDER_PERMANENT"
    assert permanent_intent.protected_payload is None
    with SessionLocal() as db:
        challenge = db.get(VerificationChallenge, permanent_issued.challenge_id)
        assert challenge is not None and challenge.cancelled_at == BASE_NOW


def test_retry_limit_and_exponential_backoff_are_bounded():
    issued = _issue()[3]
    now = BASE_NOW
    upper_bounds = []

    def full_jitter(upper):
        upper_bounds.append(upper)
        return upper

    for expected_attempt in range(1, 6):
        with SessionLocal() as db:
            lease = claim_delivery_intent(
                db,
                owner=f"worker-{expected_attempt}",
                now=now,
            )
            db.commit()
        assert lease is not None
        with SessionLocal() as db:
            completed = complete_delivery_intent(
                db,
                lease=lease,
                outcome=_outcome(DeliveryOutcomeKind.RETRYABLE),
                now=now,
                jitter=full_jitter,
            )
            db.commit()
        if expected_attempt < 5:
            assert completed.status == "RETRY_WAIT"
            now = _intent(issued.delivery_intent_id).next_attempt_at
        else:
            assert completed.status == "FAILED_REVIEW"

    intent = _intent(issued.delivery_intent_id)
    assert intent.attempt_count == 5
    assert intent.status == "FAILED_REVIEW"
    assert intent.sanitized_failure_class == "MAX_ATTEMPTS"
    assert intent.protected_payload is None
    assert upper_bounds == [30.0, 60.0, 120.0, 240.0]


def test_interrupted_worker_recovery_preserves_fencing_and_consumes_attempt():
    issued = _issue()[3]
    with SessionLocal() as db:
        old_lease = claim_delivery_intent(db, owner="worker-crashed", now=BASE_NOW)
        db.commit()
    assert old_lease is not None
    recovery_time = old_lease.expires_at

    recovered = reconcile_delivery_intents(
        SessionLocal,
        now=recovery_time,
        max_items=1,
        jitter=lambda upper: 0,
    )
    assert recovered.retry_wait == 1
    waiting = _intent(issued.delivery_intent_id)
    assert waiting.status == "RETRY_WAIT"
    assert waiting.attempt_count == 1
    assert waiting.lease_generation == 1

    with SessionLocal() as db:
        new_lease = claim_delivery_intent(
            db,
            owner="worker-recovered",
            now=recovery_time,
        )
        db.commit()
    assert new_lease is not None and new_lease.generation == 2
    with SessionLocal() as db:
        stale = complete_delivery_intent(
            db,
            lease=old_lease,
            outcome=_outcome(DeliveryOutcomeKind.ACCEPTED),
            now=recovery_time + timedelta(seconds=1),
        )
        db.commit()
    assert stale.updated_rows == 0


def test_ambiguous_result_retries_the_same_challenge_and_token():
    issued = _issue()[3]
    ambiguous_provider = FakeProvider(_outcome(DeliveryOutcomeKind.AMBIGUOUS))
    first = run_delivery_batch(
        SessionLocal,
        provider=ambiguous_provider,
        payload_cipher=synthetic_payload_cipher(),
        owner="worker-ambiguous",
        max_items=1,
        clock=lambda: BASE_NOW,
        jitter=lambda upper: 0,
    )
    assert first.retry_wait == 1
    waiting = _intent(issued.delivery_intent_id)
    assert waiting.sanitized_failure_class == "PROVIDER_AMBIGUOUS"

    accepted_provider = FakeProvider(_outcome(DeliveryOutcomeKind.ACCEPTED))
    second = run_delivery_batch(
        SessionLocal,
        provider=accepted_provider,
        payload_cipher=synthetic_payload_cipher(),
        owner="worker-after-ambiguity",
        max_items=1,
        clock=lambda: BASE_NOW + timedelta(seconds=1),
    )
    assert second.sent == 1
    assert ambiguous_provider.requests[0].challenge_id == issued.challenge_id
    assert accepted_provider.requests[0].challenge_id == issued.challenge_id
    assert ambiguous_provider.requests[0].token == accepted_provider.requests[0].token


def test_expired_and_superseded_challenges_are_never_dispatched():
    expired = _issue()[3]
    with SessionLocal() as db:
        challenge = db.get(VerificationChallenge, expired.challenge_id)
        challenge.expires_at = BASE_NOW - timedelta(seconds=1)
        db.commit()
    reconciled = reconcile_delivery_intents(
        SessionLocal,
        now=BASE_NOW,
        max_items=1,
    )
    assert reconciled.cancelled == 1
    assert _intent(expired.delivery_intent_id).status == "CANCELLED"

    user_id, identity_id, _, first = _issue()
    with SessionLocal() as db:
        second = issue_email_verification_challenge(
            db,
            user_id=user_id,
            email_identity_id=identity_id,
            now=BASE_NOW + timedelta(seconds=1),
            payload_cipher=synthetic_payload_cipher(),
        )
        db.commit()
    provider = FakeProvider(_outcome(DeliveryOutcomeKind.ACCEPTED))
    result = run_delivery_batch(
        SessionLocal,
        provider=provider,
        payload_cipher=synthetic_payload_cipher(),
        owner="worker-latest-only",
        max_items=1,
        clock=lambda: BASE_NOW + timedelta(seconds=2),
    )
    assert _intent(first.delivery_intent_id).status == "CANCELLED"
    assert result.sent == 1
    assert provider.requests[0].challenge_id == second.challenge_id


def test_concurrent_cancellation_fences_completion_after_provider_io_started():
    issued = _issue()[3]

    class CancellingProvider:
        calls = 0

        def deliver(self, request, *, timeout_seconds):
            self.calls += 1
            with SessionLocal() as db:
                challenge = (
                    db.query(VerificationChallenge)
                    .filter_by(id=request.challenge_id)
                    .with_for_update()
                    .one()
                )
                challenge.cancelled_at = BASE_NOW + timedelta(seconds=1)
                intent = (
                    db.query(VerificationDeliveryIntent)
                    .filter_by(id=request.intent_id)
                    .with_for_update()
                    .one()
                )
                intent.status = "CANCELLED"
                intent.lease_owner = None
                intent.lease_expires_at = None
                intent.next_attempt_at = None
                intent.protected_payload = None
                intent.payload_key_version = None
                intent.sanitized_failure_class = "CONCURRENT_CANCELLATION"
                intent.sent_at = None
                intent.updated_at = BASE_NOW + timedelta(seconds=1)
                db.commit()
            return _outcome(DeliveryOutcomeKind.ACCEPTED)

    provider = CancellingProvider()
    result = run_delivery_batch(
        SessionLocal,
        provider=provider,
        payload_cipher=synthetic_payload_cipher(),
        owner="worker-cancel-race",
        max_items=1,
        clock=lambda: BASE_NOW + timedelta(seconds=1),
    )
    assert provider.calls == 1
    assert result.stale == 1
    intent = _intent(issued.delivery_intent_id)
    assert intent.status == "CANCELLED"
    assert intent.protected_payload is None


@pytest.mark.parametrize("failure_mode", ["tampered", "missing_key"])
def test_payload_tampering_and_missing_keys_fail_closed_without_provider_call(
    failure_mode,
):
    issued = _issue()[3]
    cipher = synthetic_payload_cipher()
    if failure_mode == "tampered":
        with SessionLocal() as db:
            intent = db.get(VerificationDeliveryIntent, issued.delivery_intent_id)
            intent.protected_payload = intent.protected_payload[:-1] + b"X"
            db.commit()
    else:
        cipher = synthetic_payload_cipher(active_version=2, include_versions=(2,))
    provider = FakeProvider(_outcome(DeliveryOutcomeKind.ACCEPTED))

    result = run_delivery_batch(
        SessionLocal,
        provider=provider,
        payload_cipher=cipher,
        owner=f"worker-{failure_mode}",
        max_items=1,
        clock=lambda: BASE_NOW,
    )
    assert result.failed_review == 1
    assert provider.requests == []
    intent = _intent(issued.delivery_intent_id)
    assert intent.status == "FAILED_REVIEW"
    assert intent.sanitized_failure_class == "PAYLOAD_UNAVAILABLE"
    assert intent.protected_payload is None


def test_provider_exception_and_representations_redact_sensitive_data(caplog):
    _, _, email, issued = _issue()
    raw_error = f"provider failed for {email} token={issued.token} credential=secret"
    provider = FakeProvider(RuntimeError(raw_error))

    result = run_delivery_batch(
        SessionLocal,
        provider=provider,
        payload_cipher=synthetic_payload_cipher(),
        owner="worker-redaction",
        max_items=1,
        clock=lambda: BASE_NOW,
        jitter=lambda upper: 0,
    )
    assert result.retry_wait == 1
    intent = _intent(issued.delivery_intent_id)
    combined = f"{caplog.text}\n{intent.sanitized_failure_class}\n{provider.requests[0]!r}"
    assert raw_error not in combined
    assert email not in combined
    assert issued.token not in combined
    assert "credential=secret" not in combined
    assert intent.sanitized_failure_class == "PROVIDER_AMBIGUOUS"


def test_provider_io_occurs_without_an_open_worker_transaction_or_row_lock():
    issued = _issue()[3]

    class LockProbeProvider:
        lock_acquired = False

        def deliver(self, request, *, timeout_seconds):
            with SessionLocal() as probe:
                row = (
                    probe.query(VerificationDeliveryIntent)
                    .filter_by(id=request.intent_id)
                    .with_for_update(nowait=True)
                    .one()
                )
                self.lock_acquired = row.status == "LEASED"
                probe.commit()
            return _outcome(DeliveryOutcomeKind.ACCEPTED)

    provider = LockProbeProvider()
    result = run_delivery_batch(
        SessionLocal,
        provider=provider,
        payload_cipher=synthetic_payload_cipher(),
        owner="worker-lock-probe",
        max_items=1,
        clock=lambda: BASE_NOW + timedelta(seconds=1),
    )
    assert result.sent == 1
    assert provider.lock_acquired is True
    assert _intent(issued.delivery_intent_id).status == "SENT"
