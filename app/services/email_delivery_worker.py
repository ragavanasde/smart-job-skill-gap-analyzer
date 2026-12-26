"""Bounded, provider-independent verification-email delivery.

The module exposes explicitly invoked batch and reconciliation functions only.
It does not register a scheduler or a production provider.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import Enum
import re
import secrets
from typing import Protocol

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.email_verification_payload import (
    VerificationPayloadCipher,
    VerificationPayloadContext,
    VerificationPayloadError,
)
from app.core.security import token_digest
from app.models.identity import (
    EmailIdentity,
    VerificationChallenge,
    VerificationDeliveryIntent,
)
from app.models.user import User
from app.services.email_verification_service import VERIFY_EMAIL_PURPOSE


NONTERMINAL_STATES = frozenset({"PENDING", "LEASED", "RETRY_WAIT"})
TERMINAL_STATES = frozenset({"SENT", "FAILED_REVIEW", "CANCELLED"})
_OWNER = re.compile(r"^[A-Za-z0-9_.:-]{1,100}$")


class DeliveryOutcomeKind(str, Enum):
    """Provider results deliberately exclude raw response details."""

    ACCEPTED = "accepted"
    RETRYABLE = "retryable"
    AMBIGUOUS = "ambiguous"
    PERMANENT = "permanent"


@dataclass(frozen=True)
class DeliveryOutcome:
    kind: DeliveryOutcomeKind

    def __post_init__(self) -> None:
        if not isinstance(self.kind, DeliveryOutcomeKind):
            raise ValueError("Delivery outcome is invalid")


@dataclass(frozen=True)
class VerificationEmailRequest:
    """Minimal provider handoff; secret fields are always redacted from repr."""

    intent_id: int
    challenge_id: int
    purpose: str
    recipient: str = field(repr=False)
    token: str = field(repr=False)


class EmailDeliveryProvider(Protocol):
    """Injected provider boundary used by offline fake providers in B3.4."""

    def deliver(
        self,
        request: VerificationEmailRequest,
        *,
        timeout_seconds: float,
    ) -> DeliveryOutcome: ...


@dataclass(frozen=True)
class DeliveryWorkerPolicy:
    max_attempts: int = 5
    lease_seconds: int = 60
    provider_timeout_seconds: float = 30.0
    base_backoff_seconds: int = 30
    max_backoff_seconds: int = 300
    max_batch_size: int = 25

    def __post_init__(self) -> None:
        if isinstance(self.max_attempts, bool) or not 1 <= self.max_attempts <= 10:
            raise ValueError("Delivery worker policy is invalid")
        if isinstance(self.lease_seconds, bool) or not 10 <= self.lease_seconds <= 300:
            raise ValueError("Delivery worker policy is invalid")
        if not 0 < self.provider_timeout_seconds < self.lease_seconds:
            raise ValueError("Delivery worker policy is invalid")
        if (
            isinstance(self.base_backoff_seconds, bool)
            or not 1 <= self.base_backoff_seconds <= 300
            or isinstance(self.max_backoff_seconds, bool)
            or not self.base_backoff_seconds
            <= self.max_backoff_seconds
            <= 3600
        ):
            raise ValueError("Delivery worker policy is invalid")
        if isinstance(self.max_batch_size, bool) or not 1 <= self.max_batch_size <= 100:
            raise ValueError("Delivery worker policy is invalid")


DEFAULT_POLICY = DeliveryWorkerPolicy()


@dataclass(frozen=True)
class DeliveryLease:
    intent_id: int
    challenge_id: int
    user_id: int
    email_identity_id: int
    owner: str
    generation: int
    expires_at: datetime


@dataclass(frozen=True)
class PreparationResult:
    request: VerificationEmailRequest | None
    terminal_status: str | None = None


@dataclass(frozen=True)
class CompletionResult:
    updated_rows: int
    status: str | None = None


@dataclass(frozen=True)
class ReconciliationResult:
    examined: int = 0
    retry_wait: int = 0
    failed_review: int = 0
    cancelled: int = 0


@dataclass(frozen=True)
class DeliveryBatchResult:
    claimed: int = 0
    sent: int = 0
    retry_wait: int = 0
    failed_review: int = 0
    cancelled: int = 0
    stale: int = 0


SessionFactory = Callable[[], Session]
JitterSource = Callable[[float], float]
Clock = Callable[[], datetime]


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _system_jitter(upper_bound_seconds: float) -> float:
    # SystemRandom avoids predictable retry synchronization without creating
    # another dependency. It is not used for tokens or encryption nonces.
    return secrets.SystemRandom().uniform(0.0, upper_bound_seconds)


def _validate_owner(owner: str) -> None:
    if not isinstance(owner, str) or _OWNER.fullmatch(owner) is None:
        raise ValueError("Delivery worker owner is invalid")


def _bounded_batch_size(requested: int, policy: DeliveryWorkerPolicy) -> int:
    if isinstance(requested, bool) or not isinstance(requested, int):
        raise ValueError("Delivery batch size is invalid")
    if not 1 <= requested <= policy.max_batch_size:
        raise ValueError("Delivery batch size is invalid")
    return requested


def _retry_delay_seconds(
    attempt_count: int,
    *,
    policy: DeliveryWorkerPolicy,
    jitter: JitterSource,
) -> float:
    upper = float(
        min(
            policy.max_backoff_seconds,
            policy.base_backoff_seconds * (2 ** max(0, attempt_count - 1)),
        )
    )
    delay = jitter(upper)
    if isinstance(delay, bool) or not isinstance(delay, (int, float)):
        raise ValueError("Delivery jitter is invalid")
    delay = float(delay)
    if not 0.0 <= delay <= upper:
        raise ValueError("Delivery jitter is invalid")
    return delay


def _erase_terminal(
    intent: VerificationDeliveryIntent,
    *,
    status: str,
    now: datetime,
    reason: str | None,
) -> None:
    if status not in TERMINAL_STATES:
        raise ValueError("Delivery terminal state is invalid")
    intent.status = status
    intent.lease_owner = None
    intent.lease_expires_at = None
    intent.next_attempt_at = None
    intent.protected_payload = None
    intent.payload_key_version = None
    intent.sanitized_failure_class = reason
    intent.sent_at = now if status == "SENT" else None
    intent.updated_at = now


def _cancel_active_challenge(challenge: VerificationChallenge, now: datetime) -> None:
    if (
        challenge.used_at is None
        and challenge.replaced_at is None
        and challenge.cancelled_at is None
    ):
        challenge.cancelled_at = now


def _eligibility_reason(
    *,
    user: User | None,
    identity: EmailIdentity | None,
    challenge: VerificationChallenge | None,
    now: datetime,
) -> str | None:
    if user is None or identity is None or challenge is None:
        return "OWNERSHIP_INVALID"
    if identity.user_id != user.id or challenge.user_id != user.id:
        return "OWNERSHIP_INVALID"
    if challenge.email_identity_id != identity.id:
        return "OWNERSHIP_INVALID"
    if challenge.purpose != VERIFY_EMAIL_PURPOSE:
        return "PURPOSE_INVALID"
    if not user.is_active:
        return "ACCOUNT_INACTIVE"
    if identity.verified_at is not None:
        return "IDENTITY_VERIFIED"
    if challenge.used_at is not None:
        return "CHALLENGE_USED"
    if challenge.replaced_at is not None:
        return "SUPERSEDED"
    if challenge.cancelled_at is not None:
        return "CHALLENGE_CANCELLED"
    if _aware(challenge.expires_at) <= now:
        return "CHALLENGE_EXPIRED"
    return None


def _lock_delivery_graph(
    db: Session,
    *,
    lease: DeliveryLease,
    now: datetime,
) -> tuple[User | None, EmailIdentity | None, VerificationChallenge | None, VerificationDeliveryIntent | None]:
    """Lock parents before the intent to preserve the issuance lock order."""

    user = (
        db.query(User)
        .filter(User.id == lease.user_id)
        .with_for_update()
        .first()
    )
    identity = (
        db.query(EmailIdentity)
        .filter(EmailIdentity.id == lease.email_identity_id)
        .with_for_update()
        .first()
    )
    challenge = (
        db.query(VerificationChallenge)
        .filter(VerificationChallenge.id == lease.challenge_id)
        .with_for_update()
        .first()
    )
    intent = (
        db.query(VerificationDeliveryIntent)
        .filter(
            VerificationDeliveryIntent.id == lease.intent_id,
            VerificationDeliveryIntent.challenge_id == lease.challenge_id,
            VerificationDeliveryIntent.status == "LEASED",
            VerificationDeliveryIntent.lease_owner == lease.owner,
            VerificationDeliveryIntent.lease_generation == lease.generation,
            VerificationDeliveryIntent.lease_expires_at > now,
        )
        .with_for_update()
        .first()
    )
    return user, identity, challenge, intent


def claim_delivery_intent(
    db: Session,
    *,
    owner: str,
    now: datetime,
    policy: DeliveryWorkerPolicy = DEFAULT_POLICY,
) -> DeliveryLease | None:
    """Claim one eligible intent, locking only that intent with SKIP LOCKED."""

    _validate_owner(owner)
    claimed_at = _aware(now)
    row = (
        db.query(
            VerificationDeliveryIntent,
            VerificationChallenge,
            EmailIdentity,
            User,
        )
        .join(
            VerificationChallenge,
            VerificationChallenge.id == VerificationDeliveryIntent.challenge_id,
        )
        .join(EmailIdentity, EmailIdentity.id == VerificationChallenge.email_identity_id)
        .join(User, User.id == VerificationChallenge.user_id)
        .filter(
            VerificationDeliveryIntent.status.in_(("PENDING", "RETRY_WAIT")),
            VerificationDeliveryIntent.next_attempt_at <= claimed_at,
            VerificationDeliveryIntent.attempt_count < policy.max_attempts,
            VerificationChallenge.purpose == VERIFY_EMAIL_PURPOSE,
            VerificationChallenge.used_at.is_(None),
            VerificationChallenge.replaced_at.is_(None),
            VerificationChallenge.cancelled_at.is_(None),
            VerificationChallenge.expires_at > claimed_at,
            EmailIdentity.user_id == User.id,
            EmailIdentity.id == VerificationChallenge.email_identity_id,
            EmailIdentity.verified_at.is_(None),
            User.is_active.is_(True),
        )
        .order_by(VerificationDeliveryIntent.next_attempt_at, VerificationDeliveryIntent.id)
        .with_for_update(
            of=VerificationDeliveryIntent,
            skip_locked=True,
        )
        .first()
    )
    if row is None:
        return None
    intent, challenge, identity, user = row
    intent.status = "LEASED"
    intent.attempt_count += 1
    intent.lease_owner = owner
    intent.lease_generation += 1
    intent.lease_expires_at = claimed_at + timedelta(seconds=policy.lease_seconds)
    intent.next_attempt_at = None
    intent.sanitized_failure_class = None
    intent.updated_at = claimed_at
    db.flush()
    return DeliveryLease(
        intent_id=intent.id,
        challenge_id=challenge.id,
        user_id=user.id,
        email_identity_id=identity.id,
        owner=owner,
        generation=intent.lease_generation,
        expires_at=_aware(intent.lease_expires_at),
    )


def prepare_delivery_request(
    db: Session,
    *,
    lease: DeliveryLease,
    payload_cipher: VerificationPayloadCipher,
    now: datetime,
) -> PreparationResult:
    """Revalidate and decrypt under a fence; caller commits before provider I/O."""

    prepared_at = _aware(now)
    user, identity, challenge, intent = _lock_delivery_graph(
        db,
        lease=lease,
        now=prepared_at,
    )
    if intent is None:
        return PreparationResult(request=None)
    reason = _eligibility_reason(
        user=user,
        identity=identity,
        challenge=challenge,
        now=prepared_at,
    )
    if reason is not None:
        _erase_terminal(intent, status="CANCELLED", now=prepared_at, reason=reason)
        if challenge is not None:
            _cancel_active_challenge(challenge, prepared_at)
        db.flush()
        return PreparationResult(request=None, terminal_status="CANCELLED")
    assert user is not None and identity is not None and challenge is not None
    try:
        decrypted = payload_cipher.decrypt(
            context=VerificationPayloadContext(
                intent_id=intent.id,
                challenge_id=challenge.id,
                account_id=user.id,
                email_identity_id=identity.id,
                purpose=challenge.purpose,
            ),
            envelope=intent.protected_payload,
            payload_key_version=intent.payload_key_version,
        )
        if not secrets.compare_digest(token_digest(decrypted.token), challenge.token_hash):
            raise VerificationPayloadError("Verification payload is invalid")
    except VerificationPayloadError:
        _erase_terminal(
            intent,
            status="FAILED_REVIEW",
            now=prepared_at,
            reason="PAYLOAD_UNAVAILABLE",
        )
        _cancel_active_challenge(challenge, prepared_at)
        db.flush()
        return PreparationResult(request=None, terminal_status="FAILED_REVIEW")
    return PreparationResult(
        request=VerificationEmailRequest(
            intent_id=intent.id,
            challenge_id=challenge.id,
            purpose=challenge.purpose,
            recipient=identity.email,
            token=decrypted.token,
        )
    )


def complete_delivery_intent(
    db: Session,
    *,
    lease: DeliveryLease,
    outcome: DeliveryOutcome,
    now: datetime,
    policy: DeliveryWorkerPolicy = DEFAULT_POLICY,
    jitter: JitterSource = _system_jitter,
) -> CompletionResult:
    """Apply a provider result only for a matching, unexpired fenced lease."""

    completed_at = _aware(now)
    user, identity, challenge, intent = _lock_delivery_graph(
        db,
        lease=lease,
        now=completed_at,
    )
    if intent is None:
        return CompletionResult(updated_rows=0)
    reason = _eligibility_reason(
        user=user,
        identity=identity,
        challenge=challenge,
        now=completed_at,
    )
    if reason is not None:
        _erase_terminal(intent, status="CANCELLED", now=completed_at, reason=reason)
        if challenge is not None:
            _cancel_active_challenge(challenge, completed_at)
        db.flush()
        return CompletionResult(updated_rows=1, status="CANCELLED")
    assert challenge is not None
    if outcome.kind is DeliveryOutcomeKind.ACCEPTED:
        _erase_terminal(intent, status="SENT", now=completed_at, reason=None)
        db.flush()
        return CompletionResult(updated_rows=1, status="SENT")
    if outcome.kind is DeliveryOutcomeKind.PERMANENT:
        _erase_terminal(
            intent,
            status="FAILED_REVIEW",
            now=completed_at,
            reason="PROVIDER_PERMANENT",
        )
        _cancel_active_challenge(challenge, completed_at)
        db.flush()
        return CompletionResult(updated_rows=1, status="FAILED_REVIEW")
    if intent.attempt_count >= policy.max_attempts:
        _erase_terminal(
            intent,
            status="FAILED_REVIEW",
            now=completed_at,
            reason="MAX_ATTEMPTS",
        )
        _cancel_active_challenge(challenge, completed_at)
        db.flush()
        return CompletionResult(updated_rows=1, status="FAILED_REVIEW")
    delay = _retry_delay_seconds(intent.attempt_count, policy=policy, jitter=jitter)
    next_attempt_at = completed_at + timedelta(seconds=delay)
    if next_attempt_at >= _aware(challenge.expires_at):
        _erase_terminal(
            intent,
            status="CANCELLED",
            now=completed_at,
            reason="CHALLENGE_EXPIRY_BOUND",
        )
        _cancel_active_challenge(challenge, completed_at)
        db.flush()
        return CompletionResult(updated_rows=1, status="CANCELLED")
    intent.status = "RETRY_WAIT"
    intent.lease_owner = None
    intent.lease_expires_at = None
    intent.next_attempt_at = next_attempt_at
    intent.sanitized_failure_class = (
        "PROVIDER_AMBIGUOUS"
        if outcome.kind is DeliveryOutcomeKind.AMBIGUOUS
        else "PROVIDER_RETRYABLE"
    )
    intent.sent_at = None
    intent.updated_at = completed_at
    db.flush()
    return CompletionResult(updated_rows=1, status="RETRY_WAIT")


def _candidate_leases_for_reconciliation(
    db: Session,
    *,
    now: datetime,
    limit: int,
) -> list[DeliveryLease]:
    rows = (
        db.query(
            VerificationDeliveryIntent.id,
            VerificationDeliveryIntent.challenge_id,
            VerificationDeliveryIntent.lease_owner,
            VerificationDeliveryIntent.lease_generation,
            VerificationDeliveryIntent.lease_expires_at,
            VerificationChallenge.user_id,
            VerificationChallenge.email_identity_id,
        )
        .join(VerificationChallenge)
        .filter(
            VerificationDeliveryIntent.status == "LEASED",
            VerificationDeliveryIntent.lease_expires_at <= now,
        )
        .order_by(VerificationDeliveryIntent.lease_expires_at, VerificationDeliveryIntent.id)
        .limit(limit)
        .all()
    )
    return [
        DeliveryLease(
            intent_id=row.id,
            challenge_id=row.challenge_id,
            user_id=row.user_id,
            email_identity_id=row.email_identity_id,
            owner=row.lease_owner,
            generation=row.lease_generation,
            expires_at=_aware(row.lease_expires_at),
        )
        for row in rows
    ]


def _invalid_candidates_for_reconciliation(
    db: Session,
    *,
    now: datetime,
    limit: int,
) -> list[DeliveryLease]:
    rows = (
        db.query(
            VerificationDeliveryIntent.id,
            VerificationDeliveryIntent.challenge_id,
            VerificationDeliveryIntent.lease_owner,
            VerificationDeliveryIntent.lease_generation,
            VerificationDeliveryIntent.lease_expires_at,
            VerificationChallenge.user_id,
            VerificationChallenge.email_identity_id,
        )
        .join(VerificationChallenge)
        .join(EmailIdentity, EmailIdentity.id == VerificationChallenge.email_identity_id)
        .join(User, User.id == VerificationChallenge.user_id)
        .filter(
            VerificationDeliveryIntent.status.in_(tuple(NONTERMINAL_STATES)),
            or_(
                VerificationChallenge.purpose != VERIFY_EMAIL_PURPOSE,
                VerificationChallenge.used_at.is_not(None),
                VerificationChallenge.replaced_at.is_not(None),
                VerificationChallenge.cancelled_at.is_not(None),
                VerificationChallenge.expires_at <= now,
                EmailIdentity.user_id != User.id,
                EmailIdentity.verified_at.is_not(None),
                User.is_active.is_(False),
            ),
        )
        .order_by(VerificationDeliveryIntent.id)
        .limit(limit)
        .all()
    )
    return [
        DeliveryLease(
            intent_id=row.id,
            challenge_id=row.challenge_id,
            user_id=row.user_id,
            email_identity_id=row.email_identity_id,
            owner=row.lease_owner or "reconciliation",
            generation=row.lease_generation,
            expires_at=_aware(row.lease_expires_at or now),
        )
        for row in rows
    ]


def _cancel_invalid_candidate(
    db: Session,
    *,
    candidate: DeliveryLease,
    now: datetime,
) -> str | None:
    user = (
        db.query(User)
        .filter(User.id == candidate.user_id)
        .with_for_update()
        .first()
    )
    identity = (
        db.query(EmailIdentity)
        .filter(EmailIdentity.id == candidate.email_identity_id)
        .with_for_update()
        .first()
    )
    challenge = (
        db.query(VerificationChallenge)
        .filter(VerificationChallenge.id == candidate.challenge_id)
        .with_for_update()
        .first()
    )
    intent = (
        db.query(VerificationDeliveryIntent)
        .filter(
            VerificationDeliveryIntent.id == candidate.intent_id,
            VerificationDeliveryIntent.status.in_(tuple(NONTERMINAL_STATES)),
        )
        .with_for_update()
        .first()
    )
    if intent is None:
        return None
    reason = _eligibility_reason(
        user=user,
        identity=identity,
        challenge=challenge,
        now=now,
    )
    if reason is None:
        return None
    _erase_terminal(intent, status="CANCELLED", now=now, reason=reason)
    if challenge is not None:
        _cancel_active_challenge(challenge, now)
    db.flush()
    return "CANCELLED"


def _recover_expired_lease(
    db: Session,
    *,
    lease: DeliveryLease,
    now: datetime,
    policy: DeliveryWorkerPolicy,
    jitter: JitterSource,
) -> str | None:
    # An expired lease cannot pass the regular completion predicate. Lock the
    # parent graph first, then match its exact old owner/generation and expiry.
    user = db.query(User).filter(User.id == lease.user_id).with_for_update().first()
    identity = (
        db.query(EmailIdentity)
        .filter(EmailIdentity.id == lease.email_identity_id)
        .with_for_update()
        .first()
    )
    challenge = (
        db.query(VerificationChallenge)
        .filter(VerificationChallenge.id == lease.challenge_id)
        .with_for_update()
        .first()
    )
    intent = (
        db.query(VerificationDeliveryIntent)
        .filter(
            VerificationDeliveryIntent.id == lease.intent_id,
            VerificationDeliveryIntent.status == "LEASED",
            VerificationDeliveryIntent.lease_owner == lease.owner,
            VerificationDeliveryIntent.lease_generation == lease.generation,
            VerificationDeliveryIntent.lease_expires_at <= now,
        )
        .with_for_update()
        .first()
    )
    if intent is None:
        return None
    reason = _eligibility_reason(
        user=user,
        identity=identity,
        challenge=challenge,
        now=now,
    )
    if reason is not None:
        _erase_terminal(intent, status="CANCELLED", now=now, reason=reason)
        if challenge is not None:
            _cancel_active_challenge(challenge, now)
        db.flush()
        return "CANCELLED"
    assert challenge is not None
    if intent.attempt_count >= policy.max_attempts:
        _erase_terminal(
            intent,
            status="FAILED_REVIEW",
            now=now,
            reason="MAX_ATTEMPTS",
        )
        _cancel_active_challenge(challenge, now)
        db.flush()
        return "FAILED_REVIEW"
    delay = _retry_delay_seconds(intent.attempt_count, policy=policy, jitter=jitter)
    next_attempt_at = now + timedelta(seconds=delay)
    if next_attempt_at >= _aware(challenge.expires_at):
        _erase_terminal(
            intent,
            status="CANCELLED",
            now=now,
            reason="CHALLENGE_EXPIRY_BOUND",
        )
        _cancel_active_challenge(challenge, now)
        db.flush()
        return "CANCELLED"
    intent.status = "RETRY_WAIT"
    intent.lease_owner = None
    intent.lease_expires_at = None
    intent.next_attempt_at = next_attempt_at
    intent.sanitized_failure_class = "LEASE_EXPIRED"
    intent.updated_at = now
    db.flush()
    return "RETRY_WAIT"


def reconcile_delivery_intents(
    session_factory: SessionFactory,
    *,
    now: datetime,
    max_items: int = 25,
    policy: DeliveryWorkerPolicy = DEFAULT_POLICY,
    jitter: JitterSource = _system_jitter,
) -> ReconciliationResult:
    """Explicitly and boundedly recover expired leases and invalid work."""

    reconciled_at = _aware(now)
    limit = _bounded_batch_size(max_items, policy)
    with session_factory() as db:
        invalid_candidates = _invalid_candidates_for_reconciliation(
            db,
            now=reconciled_at,
            limit=limit,
        )
    counts = {"RETRY_WAIT": 0, "FAILED_REVIEW": 0, "CANCELLED": 0}
    examined = 0
    for candidate in invalid_candidates:
        with session_factory() as db:
            status = _cancel_invalid_candidate(
                db,
                candidate=candidate,
                now=reconciled_at,
            )
            db.commit()
        examined += 1
        if status is not None:
            counts[status] += 1

    remaining = limit - examined
    if remaining <= 0:
        return ReconciliationResult(
            examined=examined,
            cancelled=counts["CANCELLED"],
        )
    with session_factory() as db:
        leases = _candidate_leases_for_reconciliation(
            db,
            now=reconciled_at,
            limit=remaining,
        )
    for lease in leases:
        with session_factory() as db:
            status = _recover_expired_lease(
                db,
                lease=lease,
                now=reconciled_at,
                policy=policy,
                jitter=jitter,
            )
            db.commit()
        examined += 1
        if status is not None:
            counts[status] += 1
    return ReconciliationResult(
        examined=examined,
        retry_wait=counts["RETRY_WAIT"],
        failed_review=counts["FAILED_REVIEW"],
        cancelled=counts["CANCELLED"],
    )


def run_delivery_batch(
    session_factory: SessionFactory,
    *,
    provider: EmailDeliveryProvider,
    payload_cipher: VerificationPayloadCipher,
    owner: str,
    max_items: int = 25,
    policy: DeliveryWorkerPolicy = DEFAULT_POLICY,
    clock: Clock = lambda: datetime.now(UTC),
    jitter: JitterSource = _system_jitter,
) -> DeliveryBatchResult:
    """Run one bounded offline batch; no scheduler or live provider is wired."""

    _validate_owner(owner)
    limit = _bounded_batch_size(max_items, policy)
    counts = {
        "claimed": 0,
        "SENT": 0,
        "RETRY_WAIT": 0,
        "FAILED_REVIEW": 0,
        "CANCELLED": 0,
        "stale": 0,
    }
    for _ in range(limit):
        with session_factory() as db:
            lease = claim_delivery_intent(
                db,
                owner=owner,
                now=_aware(clock()),
                policy=policy,
            )
            db.commit()
        if lease is None:
            break
        counts["claimed"] += 1

        with session_factory() as db:
            prepared = prepare_delivery_request(
                db,
                lease=lease,
                payload_cipher=payload_cipher,
                now=_aware(clock()),
            )
            db.commit()
        if prepared.request is None:
            if prepared.terminal_status is None:
                counts["stale"] += 1
            else:
                counts[prepared.terminal_status] += 1
            continue

        # No Session exists while the injected provider performs I/O.
        try:
            outcome = provider.deliver(
                prepared.request,
                timeout_seconds=policy.provider_timeout_seconds,
            )
            if not isinstance(outcome, DeliveryOutcome):
                outcome = DeliveryOutcome(DeliveryOutcomeKind.AMBIGUOUS)
        except Exception:
            # A call may have reached the provider before failing. Retrying the
            # same challenge is allowed, but exactly-once delivery is not claimed.
            outcome = DeliveryOutcome(DeliveryOutcomeKind.AMBIGUOUS)

        with session_factory() as db:
            completed = complete_delivery_intent(
                db,
                lease=lease,
                outcome=outcome,
                now=_aware(clock()),
                policy=policy,
                jitter=jitter,
            )
            db.commit()
        if completed.updated_rows == 0 or completed.status is None:
            counts["stale"] += 1
        else:
            counts[completed.status] += 1
    return DeliveryBatchResult(
        claimed=counts["claimed"],
        sent=counts["SENT"],
        retry_wait=counts["RETRY_WAIT"],
        failed_review=counts["FAILED_REVIEW"],
        cancelled=counts["CANCELLED"],
        stale=counts["stale"],
    )
