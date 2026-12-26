"""R13.1 durable-task and notification contract tests.

Database cases run only under the repository's disposable PostgreSQL bootstrap;
the transaction is rolled back so no fixture data is retained.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.db.database import engine
from app.db.migrations import MIGRATION_OWNED_TABLES
from app.db.migrations.runner import MIGRATIONS
from app.db.migrations.versions import v20261221_01_r13_durable_tasks_notifications as migration
from app.models.r13 import R13TaskIntent
from tests.migration_test_helpers import reset_latest_disposable_schema
from app.services.durable_task_service import (
    TaskConflict,
    TaskLeaseConflict,
    TaskOutcome,
    TaskOutcomeKind,
    TaskPolicy,
    assert_side_effect_lease,
    canonical_payload,
    claim_task,
    complete_task,
    enqueue_task,
    recover_expired_leases,
)


_DATABASE_TESTS = frozenset({
    "test_r131_postgres_task_dedup_lease_fencing_retry_and_erasure",
    "test_r131_claim_skip_locked_lease_recovery_and_owner_scope",
    "test_r131_notification_read_isolated_to_recipient",
})


@pytest.fixture(autouse=True)
def _restore_latest_schema_after_database_test(request):
    """Prevent committed concurrency evidence from reaching later modules."""
    yield
    if request.node.name in _DATABASE_TESTS:
        reset_latest_disposable_schema(engine)


def test_r131_is_ordered_additive_migration_and_owns_four_tables():
    assert MIGRATIONS.index(migration) == 18
    assert MIGRATIONS[18] is migration
    assert set(migration._TABLES) == {
        "r13_task_intents", "r13_notifications", "r13_privacy_requests", "r13_privacy_request_events",
    }
    assert set(migration._TABLES) <= MIGRATION_OWNED_TABLES
    assert all(item.VERSION != migration.VERSION for item in MIGRATIONS[:18])


def test_r131_payload_is_canonical_bounded_and_rejects_secret_material():
    left = canonical_payload({"z": 1, "a": "value"})
    right = canonical_payload({"a": "value", "z": 1})
    assert left == right
    with pytest.raises(ValueError, match="Task payload is invalid"):
        canonical_payload({"token": "do-not-store"})
    with pytest.raises(ValueError, match="Task payload is invalid"):
        canonical_payload({"large": "x" * 513})


def test_r131_migration_contains_terminal_erasure_and_protected_downgrade_guards():
    source = Path(migration.__file__).read_text(encoding="utf-8")
    for marker in (
        "ck_r13_task_terminal_erasure",
        "uq_r13_task_effect",
        "lease_generation",
        "RECONCILIATION_REQUIRED",
        "R13.1 downgrade blocked because durable task, notification or privacy evidence exists",
        "trg_r13_privacy_request_event_immutable",
    ):
        assert marker in source


def test_r131_transition_clock_advances_when_worker_clock_is_coarse():
    from app.services.durable_task_service import _transition_timestamp

    now = datetime(2026, 12, 21, tzinfo=UTC)
    assert _transition_timestamp(now, now) > now
    assert _transition_timestamp(now, now - timedelta(seconds=1)) > now
    assert _transition_timestamp(now, now + timedelta(microseconds=1)) == now + timedelta(microseconds=1)


def test_r131_postgres_task_dedup_lease_fencing_retry_and_erasure():
    from sqlalchemy.orm import Session

    now = datetime.now(UTC).replace(microsecond=0)
    policy = TaskPolicy(max_attempts=1, lease_seconds=10, base_backoff_seconds=1, max_backoff_seconds=2)
    with engine.connect() as connection:
        with Session(bind=connection) as db:
            task, replayed = enqueue_task(
                db,
                task_kind="PAYMENT_RECONCILIATION_REMINDER",
                handler_key="r13.test.handler",
                deduplication_key="dedup-r13-001",
                side_effect_key="effect-r13-001",
                aggregate_type="subscription",
                aggregate_id="synthetic-1",
                payload={"reason": "reconciliation"},
                protected_payload=b"encrypted-test-payload",
                payload_key_version=1,
                now=now,
                policy=policy,
            )
            assert replayed is False
            replay, replayed = enqueue_task(
                db,
                task_kind="PAYMENT_RECONCILIATION_REMINDER",
                handler_key="r13.test.handler",
                deduplication_key="dedup-r13-001",
                side_effect_key="effect-r13-001",
                aggregate_type="subscription",
                aggregate_id="synthetic-1",
                payload={"reason": "reconciliation"},
                now=now,
                policy=policy,
            )
            assert replay.id == task.id and replayed is True
            with pytest.raises(TaskConflict):
                enqueue_task(
                    db,
                    task_kind="PAYMENT_RECONCILIATION_REMINDER",
                    handler_key="r13.test.handler",
                    deduplication_key="dedup-r13-001",
                    side_effect_key="effect-r13-001",
                    aggregate_type="subscription",
                    aggregate_id="synthetic-1",
                    payload={"reason": "different"},
                    now=now,
                    policy=policy,
                )
            claimed = claim_task(db, owner="worker-r13", now=now, policy=policy)
            assert claimed is not None
            generation = claimed.lease_generation
            with pytest.raises(TaskLeaseConflict):
                assert_side_effect_lease(claimed, owner="other-worker", generation=generation, now=now)
            completed = complete_task(
                db,
                task_id=claimed.id,
                owner="worker-r13",
                generation=generation,
                outcome=TaskOutcome(TaskOutcomeKind.RETRYABLE, failure_class="OFFLINE_TEST"),
                now=now + timedelta(seconds=1),
                policy=policy,
            )
            assert completed.state == "FAILED_REVIEW"
            assert completed.payload_ciphertext is None
            assert completed.payload_key_version is None
            db.rollback()


def test_r131_claim_skip_locked_lease_recovery_and_owner_scope():
    from sqlalchemy.orm import Session

    now = datetime.now(UTC).replace(microsecond=0)
    with engine.connect() as first_connection, engine.connect() as second_connection:
        with Session(bind=first_connection) as first, Session(bind=second_connection) as second:
            with pytest.raises(ValueError, match="Task scope is invalid"):
                enqueue_task(
                    first,
                    task_kind="EMAIL_NOTIFICATION",
                    handler_key="r13.scope.handler",
                    deduplication_key="scope-r13-001",
                    side_effect_key="scope-effect-r13-001",
                    aggregate_type="user",
                    aggregate_id="missing-owner",
                    payload={"notice": "bounded"},
                    now=now,
                )
            task, _ = enqueue_task(
                first,
                task_kind="PAYMENT_RECONCILIATION_REMINDER",
                handler_key="r13.claim.handler",
                deduplication_key="claim-r13-001",
                side_effect_key="claim-effect-r13-001",
                aggregate_type="user",
                aggregate_id="synthetic-owner",
                payload={"notice": "bounded"},
                now=now,
            )
            first.commit()
            claimed = claim_task(first, owner="worker-one", now=now)
            assert claimed is not None
            blocked = claim_task(second, owner="worker-two", now=now)
            assert blocked is None
            second.rollback()
            first.commit()
            recovered = recover_expired_leases(first, now=now + timedelta(seconds=61))
            assert recovered == 1
            first.commit()
            refreshed = first.get(R13TaskIntent, task.id)
            assert refreshed is not None
            assert refreshed.state == "RETRY_WAIT"
            assert refreshed.lease_owner is None
            assert refreshed.lease_generation == 2
            first.rollback()
            second.rollback()


def test_r131_notification_read_isolated_to_recipient():
    from sqlalchemy import text
    from sqlalchemy.orm import Session

    from app.models.r13 import R13Notification
    from app.services.notification_service import list_notifications

    now = datetime.now(UTC).replace(microsecond=0)
    with engine.connect() as connection, Session(bind=connection) as db:
        ids = []
        for suffix in ("one", "two"):
            ids.append(int(db.execute(text(
                "INSERT INTO users (full_name,email,password_hash,role,is_active,created_at,updated_at) "
                "VALUES (:name,:email,'unused','USER',TRUE,:now,:now) RETURNING id"
            ), {"name": f"R13 {suffix}", "email": f"r13-{suffix}-{now.timestamp()}@example.test", "now": now}).scalar_one()))
        for user_id in ids:
            db.add(R13Notification(
                user_id=user_id,
                notification_kind="SYSTEM",
                template_code="SECURITY_NOTICE",
                parameters={"code": "bounded"},
                state="UNREAD",
                created_at=now,
            ))
        db.flush()
        rows, cursor = list_notifications(db, user_id=ids[0], limit=10, now=now)
        assert len(rows) == 1
        assert rows[0].user_id == ids[0]
        assert cursor is None
        db.rollback()


def test_r131_notification_route_is_owner_scoped_and_bounded():
    from app.api.notification_api import router

    routes = {(route.path, method) for route in router.routes for method in route.methods}
    assert ("/notifications", "GET") in routes
    assert ("/notifications/{public_id}/read", "POST") in routes
    assert ("/notifications/{public_id}/dismiss", "POST") in routes
    read_route = next(item for item in router.routes if item.path == "/notifications/{public_id}/read")
    assert any(dependency.call is not None for dependency in read_route.dependant.dependencies)
    assert all("raw" not in route.path for route in router.routes)
