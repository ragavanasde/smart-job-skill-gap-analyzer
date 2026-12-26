"""Operator-owned lifecycle for the R13 PostgreSQL durable task queue.

Claims are committed before a handler runs and completions use a fresh session.
Consequently no database transaction is held across handler I/O.  The existing
``durable_task_service`` remains the sole owner of lease fencing, retries and
terminal payload erasure; this module only supplies bounded orchestration.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
import logging
import threading
import time
from typing import Any

from sqlalchemy.orm import Session

from app.core.operational_monitoring import emit_operational_event, evaluate_operational_alerts
from app.models.r13 import R13TaskIntent
from app.services.durable_task_service import (
    DEFAULT_POLICY,
    TaskOutcome,
    TaskOutcomeKind,
    TaskPolicy,
    claim_task,
    complete_task,
    recover_expired_leases,
)


@dataclass(frozen=True)
class DurableWorkerPolicy:
    """Bounded process policy; values are deliberately conservative."""

    max_concurrency: int = 4
    max_batch_size: int = 4
    poll_interval_seconds: float = 2.0
    shutdown_grace_seconds: float = 15.0
    lease_recovery_interval_seconds: float = 15.0
    task_policy: TaskPolicy = DEFAULT_POLICY

    def __post_init__(self) -> None:
        if isinstance(self.max_concurrency, bool) or not 1 <= self.max_concurrency <= 16:
            raise ValueError("Worker max_concurrency is invalid")
        if isinstance(self.max_batch_size, bool) or not 1 <= self.max_batch_size <= self.max_concurrency:
            raise ValueError("Worker max_batch_size is invalid")
        if not 0.1 <= self.poll_interval_seconds <= 60:
            raise ValueError("Worker poll interval is invalid")
        if not 1 <= self.shutdown_grace_seconds <= 120:
            raise ValueError("Worker shutdown grace is invalid")
        if not 1 <= self.lease_recovery_interval_seconds <= 300:
            raise ValueError("Worker lease recovery interval is invalid")


@dataclass(frozen=True)
class TaskLease:
    task_id: int
    task_kind: str
    handler_key: str
    generation: int
    lease_owner: str
    lease_expires_at: datetime

    @classmethod
    def from_model(cls, task: R13TaskIntent, owner: str) -> "TaskLease":
        if task.lease_expires_at is None:
            raise RuntimeError("Claimed task has no lease expiry")
        return cls(
            task_id=int(task.id),
            task_kind=task.task_kind,
            handler_key=task.handler_key,
            generation=int(task.lease_generation),
            lease_owner=owner,
            lease_expires_at=task.lease_expires_at,
        )


@dataclass
class WorkerMetrics:
    cycles: int = 0
    claimed: int = 0
    completed: int = 0
    recovered: int = 0
    stale: int = 0
    failures: int = 0
    active_workers: int = 0
    max_active_workers: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def increment(self, name: str, amount: int = 1) -> None:
        with self._lock:
            setattr(self, name, getattr(self, name) + amount)

    def active(self, amount: int) -> None:
        with self._lock:
            self.active_workers += amount
            self.max_active_workers = max(self.max_active_workers, self.active_workers)


Handler = Callable[[TaskLease], TaskOutcome]
Clock = Callable[[], datetime]
Sleep = Callable[[float], None]


class DurableTaskWorker:
    """Bounded polling worker with explicit stop and fresh-session boundaries."""

    def __init__(
        self,
        session_factory: Callable[[], Session],
        handlers: Mapping[str, Handler],
        *,
        owner: str,
        policy: DurableWorkerPolicy = DurableWorkerPolicy(),
        clock: Clock | None = None,
        sleep: Sleep | None = None,
        logger: logging.Logger | None = None,
        claim_operation: Callable[[Session, str, datetime, TaskPolicy], R13TaskIntent | None] = claim_task,
        complete_operation: Callable[[Session, int, str, int, TaskOutcome, datetime, TaskPolicy], Any] = complete_task,
        recovery_operation: Callable[[Session, datetime, TaskPolicy], int] = recover_expired_leases,
    ) -> None:
        if not owner or len(owner) > 120:
            raise ValueError("Worker owner is invalid")
        self.session_factory = session_factory
        self.handlers = dict(handlers)
        self.owner = owner
        self.policy = policy
        self.clock = clock or (lambda: datetime.now(UTC))
        self.sleep = sleep or time.sleep
        self.logger = logger or logging.getLogger(__name__)
        self.claim_operation = claim_operation
        self.complete_operation = complete_operation
        self.recovery_operation = recovery_operation
        self.metrics = WorkerMetrics()

    def _recover(self, now: datetime) -> int:
        session = self.session_factory()
        try:
            recovered = int(
                self.recovery_operation(
                    session,
                    now=now,
                    policy=self.policy.task_policy,
                )
            )
            session.commit()
            self.metrics.increment("recovered", recovered)
            return recovered
        except Exception:
            session.rollback()
            self.metrics.increment("failures")
            raise
        finally:
            session.close()

    def _claim(self, now: datetime) -> TaskLease | None:
        session = self.session_factory()
        try:
            task = self.claim_operation(
                session,
                owner=self.owner,
                now=now,
                policy=self.policy.task_policy,
            )
            if task is None:
                session.rollback()
                return None
            lease = TaskLease.from_model(task, self.owner)
            # The lease is durable before any handler is called.
            session.commit()
            self.metrics.increment("claimed")
            return lease
        except Exception:
            session.rollback()
            self.metrics.increment("failures")
            raise
        finally:
            session.close()

    def _complete(self, lease: TaskLease, outcome: TaskOutcome, now: datetime) -> None:
        session = self.session_factory()
        try:
            self.complete_operation(
                session,
                task_id=lease.task_id,
                owner=self.owner,
                generation=lease.generation,
                outcome=outcome,
                now=now,
                policy=self.policy.task_policy,
            )
            session.commit()
            self.metrics.increment("completed")
        except Exception as exc:
            session.rollback()
            self.metrics.increment("failures")
            # A completion failure must not be silently retried: lease fencing
            # or an unavailable database requires reconciliation/recovery.
            emit_operational_event(
                self.logger,
                "durable_worker_completion_failed",
                level=logging.ERROR,
                worker_id=self.owner,
                task_kind=lease.task_kind,
                handler_key=lease.handler_key,
                failure_class=type(exc).__name__,
            )
        finally:
            session.close()

    def _execute(self, lease: TaskLease) -> None:
        started = time.monotonic()
        self.metrics.active(1)
        try:
            handler = self.handlers.get(lease.handler_key)
            if handler is None:
                outcome = TaskOutcome(TaskOutcomeKind.AMBIGUOUS, failure_class="handler_unavailable")
            else:
                try:
                    # Production registries bind a handler to its task kind and
                    # activation state.  Plain callables remain supported for
                    # injected unit tests, but the process entrypoint rejects
                    # them before opening the database.
                    registered_kind = getattr(handler, "task_kind", None)
                    if registered_kind is not None:
                        if not getattr(handler, "enabled", False) or registered_kind != lease.task_kind:
                            outcome = TaskOutcome(TaskOutcomeKind.AMBIGUOUS, failure_class="handler_unavailable")
                        else:
                            outcome = handler.callback(lease)
                    else:
                        outcome = handler(lease)
                    if not isinstance(outcome, TaskOutcome):
                        raise TypeError("handler must return TaskOutcome")
                except Exception as exc:
                    # External ambiguity is fail-closed.  The durable row is
                    # moved to reconciliation rather than blindly replayed.
                    outcome = TaskOutcome(TaskOutcomeKind.AMBIGUOUS, failure_class=type(exc).__name__[:48])
            self._complete(lease, outcome, self.clock())
            emit_operational_event(
                self.logger,
                "durable_worker_task_completed",
                worker_id=self.owner,
                task_kind=lease.task_kind,
                handler_key=lease.handler_key,
                outcome=outcome.kind.value,
                duration_ms=int((time.monotonic() - started) * 1000),
            )
        finally:
            self.metrics.active(-1)

    def run_cycle(self, *, now: datetime | None = None) -> int:
        moment = now or self.clock()
        self.metrics.increment("cycles")
        self._recover(moment)
        leases: list[TaskLease] = []
        for _ in range(self.policy.max_batch_size):
            lease = self._claim(moment)
            if lease is None:
                break
            leases.append(lease)
        if leases:
            with ThreadPoolExecutor(max_workers=self.policy.max_concurrency, thread_name_prefix="sjsg-worker") as pool:
                list(pool.map(self._execute, leases))
        emit_operational_event(
            self.logger,
            "durable_worker_cycle",
            worker_id=self.owner,
            claimed=len(leases),
            recovered=self.metrics.recovered,
            active_workers=self.metrics.active_workers,
            max_concurrency=self.policy.max_concurrency,
        )
        for alert in evaluate_operational_alerts(
            {
                "failures": self.metrics.failures,
                "active_workers": self.metrics.active_workers,
                "max_concurrency": self.policy.max_concurrency,
            }
        ):
            emit_operational_event(
                self.logger,
                "durable_worker_alert",
                level=logging.ERROR,
                worker_id=self.owner,
                failure_class=alert,
            )
        return len(leases)

    def run(self, stop_event: threading.Event, *, max_cycles: int | None = None) -> WorkerMetrics:
        cycles = 0
        while not stop_event.is_set() and (max_cycles is None or cycles < max_cycles):
            self.run_cycle()
            cycles += 1
            if not stop_event.is_set() and (max_cycles is None or cycles < max_cycles):
                self.sleep(self.policy.poll_interval_seconds)
        emit_operational_event(
            self.logger,
            "durable_worker_stopped",
            worker_id=self.owner,
            shutdown_reason="requested" if stop_event.is_set() else "cycle_limit",
            claimed=self.metrics.claimed,
            completed=self.metrics.completed,
            recovered=self.metrics.recovered,
            stale=self.metrics.stale,
        )
        return self.metrics
