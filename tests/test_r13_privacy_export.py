"""R13.2 privacy export and deletion contracts.

Database cases are intentionally guarded by the repository disposable-PostgreSQL
bootstrap and restore the latest schema after each committed case.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import hashlib
import hmac
import json
from pathlib import Path

import pytest

from app.db.database import engine
from app.db.migrations import MIGRATION_OWNED_TABLES
from app.db.migrations.runner import MIGRATIONS
from app.db.migrations.versions import v20261222_01_r13_privacy_export_deletion as migration
from app.schemas.privacy import PrivacyRequestCreate
from app.services.privacy_service import _digest, _next_time
from tests.migration_test_helpers import reset_latest_disposable_schema


_DATABASE_TESTS = frozenset({
    "test_r132_postgres_export_reservation_and_private_artifact_integrity",
    "test_r132_postgres_deletion_revokes_access_and_finalizes_with_fenced_task",
    "test_r132_postgres_stale_generation_cannot_publish_export",
    "test_r132_postgres_new_user_subject_state_and_deleted_webhook_fence",
})


@pytest.fixture(autouse=True)
def _restore_latest_schema_after_database_test(request):
    yield
    if request.node.name in _DATABASE_TESTS:
        reset_latest_disposable_schema(engine)


def test_r132_migration_is_ordered_owned_and_protected():
    assert MIGRATIONS.index(migration) == 19
    # This contract is for the migration-20 boundary.  Migration 21 is now
    # registered after it, so an assertion against the registry's latest item
    # would silently turn a historical test into a current-schema test.
    assert MIGRATIONS[19] is migration
    assert MIGRATIONS[20].VERSION == "20261224_01_r13_reconciliation"
    assert set(migration._TABLES) == {
        "r13_privacy_subject_states",
        "r13_privacy_artifacts",
        "r13_privacy_disposition_events",
    }
    assert set(migration._TABLES) <= MIGRATION_OWNED_TABLES


def test_r132_contract_has_generation_fencing_artifact_reservation_and_downgrade_guards():
    source = Path(migration.__file__).read_text(encoding="utf-8")
    for marker in (
        "subject_access_generation",
        "DELETE_ACCOUNT",
        "PENDING_WRITE",
        "CLEANUP_PENDING",
        "DELETED_RESTRICTED",
        "fk_r13_artifact_request_subject",
        "fk_r13_artifact_task_subject",
        "subject state transition is invalid",
        "R13.2 downgrade blocked because privacy artifacts, states, receipts or task generations exist",
    ):
        assert marker in source


def test_r132_timestamp_and_digest_helpers_are_deterministic_and_monotonic():
    now = datetime(2026, 12, 22, tzinfo=UTC)
    assert _next_time(now, now) > now
    assert _next_time(now, now - timedelta(seconds=1)) > now
    assert _digest({"b": 2, "a": 1}) == _digest({"a": 1, "b": 2})


def test_r132_request_schema_is_bounded_and_route_is_candidate_scoped():
    payload = PrivacyRequestCreate(request_kind="EXPORT", idempotency_key="r132-export-001")
    assert payload.request_kind == "EXPORT"
    with pytest.raises(ValueError):
        PrivacyRequestCreate(request_kind="EXPORT", idempotency_key="short")
    from app.api.privacy_api import router

    paths = {(route.path, method) for route in router.routes for method in route.methods}
    assert ("/privacy/requests", "POST") in paths
    assert ("/privacy/requests", "GET") in paths
    assert ("/privacy/requests/{public_id}/receipt", "GET") in paths
    assert ("/privacy/artifacts/{public_id}/download", "GET") in paths
    assert all("raw" not in path and "token" not in path for path, _ in paths)


def test_r132_task_kind_requires_subject_generation_before_database_use():
    from app.services.durable_task_service import enqueue_task

    with pytest.raises(ValueError, match="Task subject generation is required"):
        enqueue_task(
            None,
            task_kind="DELETE_ACCOUNT",
            handler_key="r13.2.test",
            deduplication_key="r132-missing-generation",
            side_effect_key="r132-missing-generation-effect",
            aggregate_type="privacy_request",
            aggregate_id="request",
            payload={"request_public_id": "request"},
            user_id=1,
            now=datetime.now(UTC),
        )


def _insert_user(db, suffix: str, now: datetime) -> int:
    from sqlalchemy import text

    return int(db.execute(text(
        "INSERT INTO users (full_name,email,password_hash,role,is_active,created_at,updated_at) "
        "VALUES (:name,:email,'unused','USER',TRUE,:now,:now) RETURNING id"
    ), {"name": f"R13.2 {suffix}", "email": f"r132-{suffix}-{now.timestamp()}@example.test", "now": now}).scalar_one())


class _MemoryStorage:
    def __init__(self, *, fail_once: bool = False):
        self.objects: dict[str, bytes] = {}
        self.fail_once = fail_once

    def put(self, source, *, expected_sha256, expected_size_bytes, key):
        if self.fail_once:
            self.fail_once = False
            raise OSError("offline storage interruption")
        value = source.read()
        assert len(value) == expected_size_bytes
        import hashlib
        assert hashlib.sha256(value).hexdigest() == expected_sha256
        self.objects[key] = value

    def delete(self, key, *, expected_sha256=None, expected_size_bytes=None, version_id=None):
        self.objects.pop(key, None)
        return True


def test_r132_postgres_export_reservation_and_private_artifact_integrity():
    from sqlalchemy.orm import Session
    from app.models.r13 import R13PrivacyArtifact, R13PrivacyRequest, R13PrivacyRequestEvent, R13TaskIntent
    from app.services.privacy_service import create_request, process_export_task

    now = datetime.now(UTC).replace(microsecond=0)
    storage = _MemoryStorage()
    with engine.connect() as connection, Session(bind=connection) as db:
        user_id = _insert_user(db, "export", now)
        result = create_request(db, user_id=user_id, payload=PrivacyRequestCreate(request_kind="EXPORT", idempotency_key="r132-export-001"), now=now)
        db.commit()
        request = db.query(R13PrivacyRequest).filter(R13PrivacyRequest.public_id == result["public_id"]).one()
        task = db.get(R13TaskIntent, request.result_task_id)
        assert task is not None and task.subject_access_generation == 0
        events = db.query(R13PrivacyRequestEvent).filter(R13PrivacyRequestEvent.request_id == request.id).order_by(R13PrivacyRequestEvent.to_version).all()
        assert [(event.to_version, event.to_state) for event in events] == [(1, "REQUESTED")]
        completed = process_export_task(db, task_id=task.id, worker="r132-export-worker", now=now + timedelta(seconds=1), storage=storage)
        assert completed["state"] == "COMPLETED"
        artifact = db.query(R13PrivacyArtifact).filter(R13PrivacyArtifact.request_id == request.id).one()
        assert artifact.state == "READY"
        assert artifact.storage_key in storage.objects
        assert artifact.storage_key.endswith(".pdf")
        assert b"password" not in storage.objects[artifact.storage_key]
        db.rollback()


def test_r132_postgres_deletion_revokes_access_and_finalizes_with_fenced_task():
    from sqlalchemy.orm import Session
    from app.models.r13 import R13PrivacyRequest, R13PrivacyRequestEvent, R13PrivacySubjectState, R13TaskIntent
    from app.models.user import User
    from app.services.privacy_service import create_request, process_delete_account_task

    now = datetime.now(UTC).replace(microsecond=0)
    with engine.connect() as connection, Session(bind=connection) as db:
        user_id = _insert_user(db, "delete", now)
        result = create_request(db, user_id=user_id, payload=PrivacyRequestCreate(request_kind="DELETE_ACCOUNT", idempotency_key="r132-delete-001"), now=now)
        db.commit()
        request = db.query(R13PrivacyRequest).filter(R13PrivacyRequest.public_id == result["public_id"]).one()
        task = db.get(R13TaskIntent, request.result_task_id)
        assert request.state == "PROCESSING" and task is not None
        events = db.query(R13PrivacyRequestEvent).filter(R13PrivacyRequestEvent.request_id == request.id).order_by(R13PrivacyRequestEvent.to_version).all()
        assert [(event.to_version, event.to_state) for event in events] == [(1, "REQUESTED"), (2, "PROCESSING")]
        completed = process_delete_account_task(db, task_id=task.id, worker="r132-delete-worker", now=now + timedelta(seconds=1))
        subject = db.get(R13PrivacySubjectState, user_id)
        user = db.get(User, user_id)
        assert completed["state"] == "COMPLETED"
        assert subject.state == "DELETED_RESTRICTED"
        assert user.is_active is False
        db.rollback()


def test_r132_postgres_stale_generation_cannot_publish_export():
    from sqlalchemy.orm import Session
    from app.models.r13 import R13PrivacyRequest, R13PrivacySubjectState, R13TaskIntent
    from app.services.privacy_service import create_request, process_export_task
    from fastapi import HTTPException

    now = datetime.now(UTC).replace(microsecond=0)
    with engine.connect() as connection, Session(bind=connection) as db:
        user_id = _insert_user(db, "stale", now)
        result = create_request(db, user_id=user_id, payload=PrivacyRequestCreate(request_kind="EXPORT", idempotency_key="r132-stale-001"), now=now)
        db.commit()
        request = db.query(R13PrivacyRequest).filter(R13PrivacyRequest.public_id == result["public_id"]).one()
        task = db.get(R13TaskIntent, request.result_task_id)
        subject = db.query(R13PrivacySubjectState).filter(R13PrivacySubjectState.subject_user_id == user_id).with_for_update().one()
        subject.state = "DELETION_PROCESSING"
        subject.state_version += 1
        subject.access_generation += 1
        subject.updated_at = now + timedelta(seconds=1)
        db.commit()
        with pytest.raises(HTTPException, match="Privacy export was revoked"):
            process_export_task(db, task_id=task.id, worker="r132-stale-worker", now=now + timedelta(seconds=2), storage=_MemoryStorage())
        db.rollback()


def test_r132_postgres_new_user_subject_state_and_deleted_webhook_fence(monkeypatch):
    """New users are initialized atomically and delayed payment cannot restore access."""
    from sqlalchemy.orm import Session
    from app.core.config import settings
    from app.models.r13 import R13PrivacyRequest, R13PrivacySubjectState, R13TaskIntent
    from app.models.subscription import PaymentEventProcessing, PaymentReconciliation, Subscription, SubscriptionPlan
    from app.models.user import User
    from app.schemas.privacy import PrivacyRequestCreate
    from app.services.payment_webhook_service import WebhookKeyRing, process_webhook
    from app.services.privacy_service import create_request, process_delete_account_task

    monkeypatch.setattr(settings, "ENVIRONMENT", "test")
    monkeypatch.setattr(settings, "PAYMENT_WEBHOOK_OFFLINE_ENABLED", True)
    now = datetime.now(UTC).replace(microsecond=0)
    key = b"r132-deletion-webhook-key"
    with engine.connect() as connection, Session(bind=connection) as db:
        user_id = _insert_user(db, "webhook-fence", now)
        subject = db.get(R13PrivacySubjectState, user_id)
        assert subject is not None and subject.state == "ACTIVE" and subject.access_generation == 0
        plan = db.query(SubscriptionPlan).filter(SubscriptionPlan.audience == "CANDIDATE", SubscriptionPlan.tier == "PREMIUM").order_by(SubscriptionPlan.id).first()
        assert plan is not None
        subscription = Subscription(
            audience="CANDIDATE", user_id=user_id, plan_id=plan.id, plan_version=plan.version,
            currency="INR", amount_minor=plan.amount_minor, interval=plan.interval,
            status="EXPIRED", provider_key="test", provider_checkout_id=f"co-{user_id}",
            provider_subscription_id=f"ps-{user_id}", state_version=1, created_at=now,
            updated_at=now, period_start=now - timedelta(days=30), period_end=now - timedelta(seconds=1),
        )
        db.add(subscription)
        db.commit()
        db.refresh(subscription)
        deletion = create_request(
            db,
            user_id=user_id,
            payload=PrivacyRequestCreate(request_kind="DELETE_ACCOUNT", idempotency_key="r132-fence-delete-001"),
            now=now,
        )
        db.commit()
        request = db.query(R13PrivacyRequest).filter(R13PrivacyRequest.public_id == deletion["public_id"]).one()
        task = db.get(R13TaskIntent, request.result_task_id)
        assert task is not None and task.subject_access_generation == 1
        process_delete_account_task(db, task_id=task.id, worker="r132-fence-delete-worker", now=now + timedelta(seconds=1))
        db.refresh(subject)
        db.refresh(subscription)
        assert subject.state == "DELETED_RESTRICTED"
        assert db.get(User, user_id).is_active is False
        body = {
            "event_id": f"r132-fence-{user_id}", "kind": "CAPTURED",
            "checkout_id": subscription.provider_checkout_id,
            "subscription_id": subscription.provider_subscription_id,
            "payment_id": f"pay-r132-fence-{user_id}", "amount_minor": plan.amount_minor,
            "currency": "INR", "occurred_at": now.isoformat(), "revision": 1,
        }
        raw = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
        timestamp = int(now.timestamp())
        digest = hmac.new(key, str(timestamp).encode() + b"." + raw, hashlib.sha256).hexdigest()
        result = process_webhook(
            db, provider_key="test", raw_body=raw,
            signature_header=f"t={timestamp},v1={digest},kid=r132-fence",
            keyring=WebhookKeyRing(current_id="r132-fence", current_key=key), now=now,
        )
        assert result.processing_state == "RECONCILIATION_REQUIRED"
        assert result.reason_code == "ACCOUNT_ACCESS_REVOKED"
        assert db.query(PaymentReconciliation).count() == 0
        event = db.query(PaymentEventProcessing).order_by(PaymentEventProcessing.payment_event_id.desc()).first()
        assert event is not None and event.state == "RECONCILIATION_REQUIRED"
        db.rollback()
