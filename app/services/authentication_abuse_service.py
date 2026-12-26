"""Standalone PostgreSQL authentication abuse-bucket foundation.

Endpoint enforcement intentionally begins in R4.2. This module accepts only a
canonical identifier from its caller, immediately HMACs it with a dedicated
environment-injected secret, and persists no raw account, network or token data.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import hmac
from typing import Final

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.models.identity import AuthenticationAbuseBucket


_ADVISORY_LOCK_ID: Final[int] = 2026120103
MAX_CLEANUP_BATCH: Final[int] = 1_000
DEFAULT_MAX_ACTIVE_BUCKETS: Final[int] = 50_000
DEFAULT_MAX_NAMESPACE_BUCKETS: Final[int] = 10_000


@dataclass(frozen=True)
class AbusePolicy:
    limit: int
    window: timedelta


POLICIES: Final[dict[tuple[str, str], AbusePolicy]] = {
    ("ACCOUNT", "LOGIN"): AbusePolicy(5, timedelta(minutes=15)),
    ("NETWORK", "LOGIN"): AbusePolicy(50, timedelta(minutes=15)),
    ("ACCOUNT", "RECOVERY"): AbusePolicy(3, timedelta(minutes=15)),
    ("NETWORK", "RECOVERY"): AbusePolicy(20, timedelta(minutes=15)),
    ("SESSION", "REFRESH"): AbusePolicy(10, timedelta(minutes=5)),
    ("NETWORK", "REFRESH"): AbusePolicy(60, timedelta(minutes=5)),
    ("ACCOUNT", "MFA"): AbusePolicy(10, timedelta(minutes=15)),
    ("NETWORK", "MFA"): AbusePolicy(50, timedelta(minutes=15)),
    ("CHALLENGE", "MFA"): AbusePolicy(5, timedelta(minutes=5)),
}


@dataclass(frozen=True)
class AbuseDecision:
    allowed: bool
    attempt_count: int
    retry_after_seconds: int
    capacity_exhausted: bool = False


def _utc(value: datetime | None) -> datetime:
    result = value or datetime.now(UTC)
    if result.tzinfo is None:
        raise ValueError("Abuse-control timestamps must be timezone-aware")
    return result.astimezone(UTC)


def _secret_bytes(secret: str | bytes, forbidden_secrets: tuple[str | bytes, ...]) -> bytes:
    value = secret.encode("utf-8") if isinstance(secret, str) else secret
    if len(value) < 32:
        raise ValueError("The abuse HMAC key must contain at least 32 bytes")
    if len(set(value)) < 12:
        raise ValueError("The abuse HMAC key must have sufficient diversity")
    for forbidden in forbidden_secrets:
        candidate = forbidden.encode("utf-8") if isinstance(forbidden, str) else forbidden
        if candidate and hmac.compare_digest(value, candidate):
            raise ValueError("The abuse HMAC key must be independent")
    return value


def digest_identifier(
    *,
    secret: str | bytes,
    scope: str,
    action: str,
    canonical_identifier: str,
    forbidden_secrets: tuple[str | bytes, ...] = (),
) -> str:
    """Return a domain-separated digest without retaining the raw identifier."""
    scope = scope.upper()
    action = action.upper()
    if (scope, action) not in POLICIES:
        raise ValueError("Unsupported abuse-control scope/action")
    identifier = canonical_identifier.strip()
    if not identifier or len(identifier) > 1_024:
        raise ValueError("Canonical abuse identifier is missing or oversized")
    key = _secret_bytes(secret, forbidden_secrets)
    message = f"sjsg-auth-abuse-v1\0{scope}\0{action}\0{identifier}".encode("utf-8")
    return hmac.new(key, message, sha256).hexdigest()


def cleanup_expired_buckets(
    db: Session,
    *,
    now: datetime | None = None,
    batch_size: int = 250,
) -> int:
    """Delete at most one bounded, skip-locked batch inside the caller transaction."""
    instant = _utc(now)
    if not 1 <= batch_size <= MAX_CLEANUP_BATCH:
        raise ValueError("Cleanup batch size is outside the safe bound")
    ids = list(
        db.scalars(
            select(AuthenticationAbuseBucket.id)
            .where(AuthenticationAbuseBucket.window_expires_at <= instant)
            .order_by(AuthenticationAbuseBucket.window_expires_at, AuthenticationAbuseBucket.id)
            .limit(batch_size)
            .with_for_update(skip_locked=True)
        )
    )
    if not ids:
        return 0
    result = db.execute(
        delete(AuthenticationAbuseBucket).where(AuthenticationAbuseBucket.id.in_(ids))
    )
    return int(result.rowcount or 0)


def record_attempt(
    db: Session,
    *,
    secret: str | bytes,
    scope: str,
    action: str,
    canonical_identifier: str,
    now: datetime | None = None,
    max_active_buckets: int = DEFAULT_MAX_ACTIVE_BUCKETS,
    max_namespace_buckets: int = DEFAULT_MAX_NAMESPACE_BUCKETS,
    cleanup_batch_size: int = 250,
    forbidden_secrets: tuple[str | bytes, ...] = (),
) -> AbuseDecision:
    """Atomically record an attempt, failing closed when bounded capacity is full."""
    # Validate an injected clock before doing database work, but do not sample
    # the live clock until this attempt has serialized with competing writers.
    injected_instant = _utc(now) if now is not None else None
    scope = scope.upper()
    action = action.upper()
    policy = POLICIES.get((scope, action))
    if policy is None:
        raise ValueError("Unsupported abuse-control scope/action")
    if max_active_buckets < 1 or max_namespace_buckets < 1:
        raise ValueError("Abuse bucket capacities must be positive")
    digest = digest_identifier(
        secret=secret,
        scope=scope,
        action=action,
        canonical_identifier=canonical_identifier,
        forbidden_secrets=forbidden_secrets,
    )

    # A transaction-scoped lock serializes capacity checks and first creation.
    # Existing counters are additionally row-locked. No process-local state is
    # authoritative, and callers decide commit/rollback with their auth work.
    db.execute(text("SELECT pg_advisory_xact_lock(:lock_id)"), {"lock_id": _ADVISORY_LOCK_ID})
    cleanup_expired_buckets(db, now=injected_instant, batch_size=cleanup_batch_size)
    bucket = db.scalar(
        select(AuthenticationAbuseBucket)
        .where(
            AuthenticationAbuseBucket.scope == scope,
            AuthenticationAbuseBucket.action == action,
            AuthenticationAbuseBucket.identifier_digest == digest,
        )
        .with_for_update()
    )
    # A live timestamp is acquired only after advisory serialization and the
    # target-row lookup/lock. Injected clocks remain deterministic, but an
    # out-of-order request cannot move a persisted bucket backward in time.
    instant = injected_instant or _utc(None)
    if bucket is not None:
        instant = max(instant, _utc(bucket.created_at), _utc(bucket.updated_at))
    expires = instant + policy.window
    if bucket is not None:
        if bucket.window_expires_at <= instant:
            bucket.window_started_at = instant
            bucket.window_expires_at = expires
            bucket.attempt_count = 1
            bucket.blocked_until = None
        else:
            bucket.attempt_count += 1
        bucket.updated_at = instant
    else:
        active_total = int(
            db.scalar(
                select(func.count(AuthenticationAbuseBucket.id)).where(
                    AuthenticationAbuseBucket.window_expires_at > instant
                )
            )
            or 0
        )
        active_namespace = int(
            db.scalar(
                select(func.count(AuthenticationAbuseBucket.id)).where(
                    AuthenticationAbuseBucket.window_expires_at > instant,
                    AuthenticationAbuseBucket.scope == scope,
                    AuthenticationAbuseBucket.action == action,
                )
            )
            or 0
        )
        if active_total >= max_active_buckets or active_namespace >= max_namespace_buckets:
            return AbuseDecision(
                allowed=False,
                attempt_count=0,
                retry_after_seconds=int(policy.window.total_seconds()),
                capacity_exhausted=True,
            )
        bucket = AuthenticationAbuseBucket(
            scope=scope,
            action=action,
            identifier_digest=digest,
            window_started_at=instant,
            window_expires_at=expires,
            attempt_count=1,
            created_at=instant,
            updated_at=instant,
        )
        db.add(bucket)

    allowed = bucket.attempt_count <= policy.limit
    if not allowed:
        bucket.blocked_until = bucket.window_expires_at
    retry_after = 0 if allowed else max(
        1, int((bucket.window_expires_at - instant).total_seconds())
    )
    db.flush()
    return AbuseDecision(
        allowed=allowed,
        attempt_count=bucket.attempt_count,
        retry_after_seconds=retry_after,
    )
