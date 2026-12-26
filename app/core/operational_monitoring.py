"""Small, provider-neutral operational event helpers.

The application deliberately emits only bounded, allowlisted fields.  This
module is shared by the durable worker and deployment diagnostics so metrics
and logs cannot accidentally become a second data store for credentials,
payloads or tenant data.
"""

from __future__ import annotations

from datetime import UTC, datetime
import json
import logging
from typing import Any, Mapping


_ALLOWED_FIELDS = frozenset(
    {
        "worker_id",
        "task_kind",
        "handler_key",
        "state",
        "outcome",
        "failure_class",
        "claimed",
        "completed",
        "recovered",
        "stale",
        "duration_ms",
        "active_workers",
        "max_concurrency",
        "shutdown_reason",
        "ready",
        "database",
        "migrations",
        "elapsed_ms",
    }
)
_SENSITIVE_KEY_PARTS = (
    "password",
    "secret",
    "token",
    "cookie",
    "payload",
    "resume",
    "credential",
    "payment",
    "url",
    "email",
    "phone",
)


def _safe_value(value: Any) -> Any:
    if isinstance(value, bool | int | float) or value is None:
        return value
    if isinstance(value, str):
        return value[:96]
    return str(value)[:96]


def sanitize_operational_fields(fields: dict[str, Any]) -> dict[str, Any]:
    """Return only bounded operational fields; never serialize arbitrary data."""

    safe: dict[str, Any] = {}
    for key, value in fields.items():
        normalized = str(key).casefold()
        if normalized not in _ALLOWED_FIELDS:
            continue
        if any(part in normalized for part in _SENSITIVE_KEY_PARTS):
            continue
        safe[normalized] = _safe_value(value)
    return safe


def emit_operational_event(
    logger: logging.Logger,
    event: str,
    *,
    level: int = logging.INFO,
    **fields: Any,
) -> None:
    """Emit one JSON event with a stable schema and no sensitive payloads."""

    record = {
        "event": str(event)[:64],
        "occurred_at": datetime.now(UTC).isoformat(),
        **sanitize_operational_fields(fields),
    }
    logger.log(level, json.dumps(record, sort_keys=True, separators=(",", ":")))


def evaluate_operational_alerts(snapshot: Mapping[str, int]) -> tuple[str, ...]:
    """Return bounded alert codes for an external log/alert collector.

    Alert delivery stays outside the application.  The codes are stable and
    contain no identifiers, so a platform log rule can page an operator
    without introducing a paid notification dependency or leaking task data.
    """

    alerts: list[str] = []
    if int(snapshot.get("failures", 0)) > 0:
        alerts.append("WORKER_FAILURES_PRESENT")
    if int(snapshot.get("active_workers", 0)) > int(snapshot.get("max_concurrency", 1)):
        alerts.append("WORKER_CONCURRENCY_BOUND_BREACHED")
    return tuple(alerts)
