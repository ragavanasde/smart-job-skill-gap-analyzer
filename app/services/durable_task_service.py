"""R13.1 durable task primitives.

These functions perform database-only state transitions.  A worker must commit
the claim before invoking a provider and must persist the outcome in a new
transaction.  No function in this module performs external I/O.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import Enum
import hashlib
import json
import re

from sqlalchemy.orm import Session

from app.models.r13 import R13TaskIntent
from app.models.user import User
from app.models.organization import Organization


TASK_KINDS = frozenset({
    "EMAIL_NOTIFICATION", "PRIVACY_EXPORT", "RESUME_PURGE",
    "DELETE_ACCOUNT", "ORGANIZATION_CLOSURE", "PAYMENT_RECONCILIATION_REMINDER",
})
ACTIVE_TASK_STATES = frozenset({"QUEUED", "LEASED", "RETRY_WAIT"})
TERMINAL_TASK_STATES = frozenset({"SUCCEEDED", "FAILED_REVIEW", "RECONCILIATION_REQUIRED", "CANCELLED"})
_IDENTIFIER = re.compile(r"^[A-Za-z0-9_.:-]{1,180}$")
_FORBIDDEN_PAYLOAD_KEYS = frozenset({
    "password", "token", "secret", "credential", "resume", "payment_instrument",
    "card_number", "cvv", "upi", "raw_document", "private_key", "cookie",
})


class TaskConflict(ValueError):
    """The idempotency key was reused for a different canonical payload."""


class TaskLeaseConflict(RuntimeError):
    """The caller no longer owns the task lease generation."""


class TaskOutcomeKind(str, Enum):
    ACCEPTED = "ACCEPTED"
    RETRYABLE = "RETRYABLE"
    AMBIGUOUS = "AMBIGUOUS"
    PERMANENT = "PERMANENT"
    CANCELLED = "CANCELLED"


@dataclass(frozen=True)
class TaskOutcome:
    kind: TaskOutcomeKind
    result_digest: str | None = None
    failure_class: str | None = None

    def __post_init__(self) -> None:
        if self.result_digest is not None and not re.fullmatch(r"[0-9a-f]{64}", self.result_digest):
            raise ValueError("Task result digest is invalid")
        if self.failure_class is not None and (not self.failure_class or len(self.failure_class) > 48):
            raise ValueError("Task failure class is invalid")


@dataclass(frozen=True)
class TaskPolicy:
    max_attempts: int = 5
    lease_seconds: int = 60
    base_backoff_seconds: int = 30
    max_backoff_seconds: int = 3600

    def __post_init__(self) -> None:
        if not 1 <= self.max_attempts <= 10 or not 10 <= self.lease_seconds <= 300:
            raise ValueError("Task policy is invalid")
        if not 1 <= self.base_backoff_seconds <= self.max_backoff_seconds <= 3600:
            raise ValueError("Task policy is invalid")


DEFAULT_POLICY = TaskPolicy()
_TIMESTAMP_STEP = timedelta(microseconds=1)


def _aware(now: datetime) -> datetime:
    return now if now.tzinfo is not None else now.replace(tzinfo=UTC)


def _transition_timestamp(previous: datetime | None, requested: datetime) -> datetime:
    """Return a strictly increasing timestamp for trigger-protected updates.

    Test and worker clocks may intentionally be coarse (for example, whole
    seconds).  PostgreSQL's immutable task trigger still requires every
    mutation to advance ``updated_at``; never move the row backwards or reuse
    the previous value.
    """
    moment = _aware(requested)
    if previous is None:
        return moment
    previous_aware = _aware(previous)
    return moment if moment > previous_aware else previous_aware + _TIMESTAMP_STEP


def canonical_payload(payload: Mapping[str, object]) -> tuple[str, str]:
    """Return canonical JSON and SHA-256 without retaining the payload."""
    if not isinstance(payload, Mapping) or len(payload) > 32:
        raise ValueError("Task payload is invalid")
    for key, value in payload.items():
        if not isinstance(key, str) or not 1 <= len(key) <= 64 or key.casefold() in _FORBIDDEN_PAYLOAD_KEYS:
            raise ValueError("Task payload is invalid")
        if isinstance(value, str) and len(value) > 512:
            raise ValueError("Task payload is invalid")
    try:
        rendered = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    except (TypeError, ValueError):
        raise ValueError("Task payload is invalid") from None
    if len(rendered.encode("utf-8")) > 4096:
        raise ValueError("Task payload is invalid")
    return rendered, hashlib.sha256(rendered.encode("utf-8")).hexdigest()


def _validate_key(value: str, *, maximum: int) -> None:
    if not isinstance(value, str) or not value or len(value) > maximum or _IDENTIFIER.fullmatch(value) is None:
        raise ValueError("Task identity is invalid")


def enqueue_task(
    db: Session,
    *,
    task_kind: str,
    handler_key: str,
    deduplication_key: str,
    side_effect_key: str,
    aggregate_type: str,
    aggregate_id: str,
    payload: Mapping[str, object],
    now: datetime,
    user_id: int | None = None,
    organization_id: int | None = None,
    protected_payload: bytes | None = None,
    payload_key_version: int | None = None,
    policy: TaskPolicy = DEFAULT_POLICY,
    subject_access_generation: int | None = None,
) -> tuple[R13TaskIntent, bool]:
    if task_kind not in TASK_KINDS or (user_id is not None and organization_id is not None):
        raise ValueError("Task scope is invalid")
    if task_kind == "ORGANIZATION_CLOSURE" and organization_id is None:
        raise ValueError("Task scope is invalid")
    if task_kind in {"EMAIL_NOTIFICATION", "PRIVACY_EXPORT", "RESUME_PURGE", "DELETE_ACCOUNT"} and user_id is None:
        raise ValueError("Task scope is invalid")
    if task_kind in {"PRIVACY_EXPORT", "RESUME_PURGE", "DELETE_ACCOUNT"} and subject_access_generation is None:
        raise ValueError("Task subject generation is required")
    if subject_access_generation is not None and (isinstance(subject_access_generation, bool) or subject_access_generation < 0):
        raise ValueError("Task subject generation is invalid")
    _validate_key(handler_key, maximum=80)
    _validate_key(deduplication_key, maximum=160)
    _validate_key(side_effect_key, maximum=180)
    _validate_key(aggregate_type, maximum=40)
    _validate_key(aggregate_id, maximum=120)
    _, digest = canonical_payload(payload)
    if protected_payload is not None:
        if not isinstance(protected_payload, bytes) or not protected_payload or len(protected_payload) > 8192:
            raise ValueError("Protected task payload is invalid")
        if isinstance(payload_key_version, bool) or not isinstance(payload_key_version, int) or payload_key_version <= 0:
            raise ValueError("Protected task payload is invalid")
    elif payload_key_version is not None:
        raise ValueError("Protected task payload is invalid")
    existing = (
        db.query(R13TaskIntent)
        .filter(R13TaskIntent.task_kind == task_kind, R13TaskIntent.deduplication_key == deduplication_key)
        .with_for_update()
        .first()
    )
    if existing is not None:
        if (
            existing.payload_digest != digest
            or existing.handler_key != handler_key
            or existing.side_effect_key != side_effect_key
            or existing.aggregate_type != aggregate_type
            or existing.aggregate_id != aggregate_id
            or existing.user_id != user_id
            or existing.organization_id != organization_id
            or existing.subject_access_generation != subject_access_generation
        ):
            raise TaskConflict("Task idempotency payload conflicts")
        return existing, True
    moment = _aware(now)
    task = R13TaskIntent(
        task_kind=task_kind, handler_key=handler_key, deduplication_key=deduplication_key,
        side_effect_key=side_effect_key, aggregate_type=aggregate_type, aggregate_id=aggregate_id,
        user_id=user_id, organization_id=organization_id,
        state="QUEUED", attempt_count=0, max_attempts=policy.max_attempts,
        lease_generation=0, next_attempt_at=moment, payload_ciphertext=protected_payload,
        payload_key_version=payload_key_version, payload_digest=digest,
        subject_access_generation=subject_access_generation,
        created_at=moment, updated_at=moment,
    )
    db.add(task)
    db.flush()
    return task, False


def claim_task(
    db: Session,
    *,
    owner: str,
    now: datetime,
    policy: TaskPolicy = DEFAULT_POLICY,
    task_id: int | None = None,
) -> R13TaskIntent | None:
    _validate_key(owner, maximum=120)
    if task_id is not None and (isinstance(task_id, bool) or task_id < 1):
        raise ValueError("Task id is invalid")
    moment = _aware(now)
    query = db.query(R13TaskIntent).filter(
        R13TaskIntent.state.in_(("QUEUED", "RETRY_WAIT")),
        R13TaskIntent.next_attempt_at <= moment,
    )
    if task_id is not None:
        query = query.filter(R13TaskIntent.id == task_id)
    else:
        query = query.order_by(R13TaskIntent.next_attempt_at, R13TaskIntent.id)
    candidate = query.first()
    if candidate is None:
        return None
    # Owner/tenant first, then the task row.  A concurrent worker may have
    # selected the same candidate; the second lock rechecks eligibility and
    # returns without executing a side effect.
    if candidate.user_id is not None:
        db.query(User).filter(User.id == candidate.user_id).with_for_update().one()
    elif candidate.organization_id is not None:
        db.query(Organization).filter(Organization.id == candidate.organization_id).with_for_update().one()
    task_query = db.query(R13TaskIntent).filter(R13TaskIntent.id == candidate.id)
    task = task_query.with_for_update(skip_locked=candidate.user_id is None and candidate.organization_id is None).one_or_none()
    if task is None:
        return None
    if task.state not in {"QUEUED", "RETRY_WAIT"} or task.next_attempt_at > moment:
        return None
    transition_at = _transition_timestamp(task.updated_at, moment)
    task.state = "LEASED"
    task.attempt_count += 1
    task.lease_generation += 1
    task.lease_owner = owner
    task.lease_expires_at = transition_at + timedelta(seconds=policy.lease_seconds)
    task.updated_at = transition_at
    db.flush()
    return task


def assert_side_effect_lease(task: R13TaskIntent, *, owner: str, generation: int, now: datetime) -> None:
    if task.state != "LEASED" or task.lease_owner != owner or task.lease_generation != generation or task.lease_expires_at is None or _aware(task.lease_expires_at) <= _aware(now):
        raise TaskLeaseConflict("Task lease is no longer valid")


def complete_task(db: Session, *, task_id: int, owner: str, generation: int, outcome: TaskOutcome, now: datetime, policy: TaskPolicy = DEFAULT_POLICY) -> R13TaskIntent:
    moment = _aware(now)
    candidate = db.query(R13TaskIntent).filter(R13TaskIntent.id == task_id).one()
    if candidate.user_id is not None:
        db.query(User).filter(User.id == candidate.user_id).with_for_update().one()
    elif candidate.organization_id is not None:
        db.query(Organization).filter(Organization.id == candidate.organization_id).with_for_update().one()
    task = db.query(R13TaskIntent).filter(R13TaskIntent.id == task_id).with_for_update().one()
    assert_side_effect_lease(task, owner=owner, generation=generation, now=moment)
    transition_at = _transition_timestamp(task.updated_at, moment)
    task.result_digest = outcome.result_digest
    task.failure_class = outcome.failure_class
    task.outcome_code = outcome.kind.value
    task.lease_owner = None
    task.lease_expires_at = None
    task.updated_at = transition_at
    if outcome.kind is TaskOutcomeKind.ACCEPTED:
        task.state = "SUCCEEDED"
    elif outcome.kind is TaskOutcomeKind.AMBIGUOUS:
        task.state = "RECONCILIATION_REQUIRED"
    elif outcome.kind is TaskOutcomeKind.CANCELLED:
        task.state = "CANCELLED"
    elif outcome.kind is TaskOutcomeKind.PERMANENT or task.attempt_count >= min(task.max_attempts, policy.max_attempts):
        task.state = "FAILED_REVIEW"
    else:
        task.state = "RETRY_WAIT"
        delay = min(policy.max_backoff_seconds, policy.base_backoff_seconds * (2 ** max(0, task.attempt_count - 1)))
        task.next_attempt_at = transition_at + timedelta(seconds=delay)
    if task.state in TERMINAL_TASK_STATES:
        task.payload_ciphertext = None
        task.payload_key_version = None
        task.terminal_at = transition_at
    db.flush()
    return task


def cancel_task(db: Session, *, task_id: int, now: datetime) -> R13TaskIntent | None:
    """Retire an active task through the legal terminal transition.

    Durable task rows are immutable evidence and are never deleted.  This
    narrow helper is used by bounded acceptance probes and future operator
    cancellation paths when a task must be fenced without erasing its
    provenance.
    """

    moment = _aware(now)
    task = db.query(R13TaskIntent).filter(R13TaskIntent.id == task_id).with_for_update().one_or_none()
    if task is None or task.state in TERMINAL_TASK_STATES:
        return task
    if task.user_id is not None:
        db.query(User).filter(User.id == task.user_id).with_for_update().one()
    elif task.organization_id is not None:
        db.query(Organization).filter(Organization.id == task.organization_id).with_for_update().one()
    transition_at = _transition_timestamp(task.updated_at, moment)
    task.state = "CANCELLED"
    task.lease_owner = None
    task.lease_expires_at = None
    task.payload_ciphertext = None
    task.payload_key_version = None
    task.terminal_at = transition_at
    task.updated_at = transition_at
    db.flush()
    return task


def recover_expired_leases(db: Session, *, now: datetime, policy: TaskPolicy = DEFAULT_POLICY) -> int:
    moment = _aware(now)
    candidate_ids = [
        row[0]
        for row in db.query(R13TaskIntent.id)
        .filter(R13TaskIntent.state == "LEASED", R13TaskIntent.lease_expires_at <= moment)
        .order_by(R13TaskIntent.id)
        .all()
    ]
    rows: list[R13TaskIntent] = []
    for task_id in candidate_ids:
        candidate = db.query(R13TaskIntent).filter(R13TaskIntent.id == task_id).one_or_none()
        if candidate is None:
            continue
        if candidate.user_id is not None:
            db.query(User).filter(User.id == candidate.user_id).with_for_update().one()
        elif candidate.organization_id is not None:
            db.query(Organization).filter(Organization.id == candidate.organization_id).with_for_update().one()
        task = db.query(R13TaskIntent).filter(R13TaskIntent.id == task_id).with_for_update(skip_locked=True).one_or_none()
        if task is None or task.state != "LEASED" or task.lease_expires_at is None or task.lease_expires_at > moment:
            continue
        rows.append(task)
    for task in rows:
        transition_at = _transition_timestamp(task.updated_at, moment)
        task.lease_owner = None
        task.lease_expires_at = None
        task.lease_generation += 1
        task.updated_at = transition_at
        if task.attempt_count >= min(task.max_attempts, policy.max_attempts):
            task.state = "FAILED_REVIEW"
            task.payload_ciphertext = None
            task.payload_key_version = None
            task.terminal_at = transition_at
        else:
            task.state = "RETRY_WAIT"
            task.next_attempt_at = transition_at
    db.flush()
    return len(rows)
