"""R13.4 reconciliation and notification contracts that do not require PostgreSQL."""

from datetime import UTC, datetime
import inspect
from pathlib import Path

import pytest

from app.db.migrations.versions import v20261224_01_r13_reconciliation as migration
from app.models.r13 import R13ReconciliationCommand, R13ReconciliationEvent
from app.models.subscription import PaymentEventProcessing
from app.schemas.reconciliation import ReconciliationActionCreate
from app.services.notification_service import create_notification
from app.services.payment_webhook_service import _advance_processing
from app.services.reconciliation_service import _decode_cursor, _encode_cursor


ROOT = Path(__file__).resolve().parents[1]


def test_r134_migration_is_ordered_and_owns_only_additive_tables() -> None:
    assert migration.VERSION == "20261224_01_r13_reconciliation"
    assert migration._TABLES == ("r13_reconciliation_commands", "r13_reconciliation_events")
    assert "state_version INTEGER NOT NULL DEFAULT 1" in inspect.getsource(migration.upgrade)
    assert "R13.4 downgrade blocked because reconciliation evidence" in inspect.getsource(migration.downgrade)


def test_r134_orm_has_composite_owner_and_event_identity_constraints() -> None:
    command_constraints = {constraint.name for constraint in R13ReconciliationCommand.__table__.constraints}
    event_constraints = {constraint.name for constraint in R13ReconciliationEvent.__table__.constraints}
    event_indexes = {index.name for index in R13ReconciliationEvent.__table__.indexes}
    assert {
        "fk_r134_command_subscription_user",
        "fk_r134_command_subscription_org",
        "fk_r134_command_event_subscription",
        "uq_r134_command_payment_identity",
        "uq_r134_command_subscription_identity",
    } <= command_constraints
    assert {
        "fk_r134_event_command_payment",
        "fk_r134_event_command_subscription",
    } <= event_constraints
    assert "uq_r134_event_command_version" in event_indexes


def test_r134_processing_advancement_is_monotonic_and_fenced() -> None:
    previous = datetime(2026, 12, 24, 10, 0, tzinfo=UTC)
    row = PaymentEventProcessing(
        payment_event_id=1,
        state="PROCESSING",
        state_version=4,
        created_at=previous,
        updated_at=previous,
    )
    _advance_processing(row, state="RECONCILIATION_REQUIRED", now=previous, reason="CAUSAL_GAP")
    assert row.state == "RECONCILIATION_REQUIRED"
    assert row.state_version == 5
    assert row.updated_at > previous
    assert row.last_error_code == "CAUSAL_GAP"


def test_r134_notification_parameters_are_allowlisted_before_database_write() -> None:
    class NeverUsed:
        def query(self, *_args, **_kwargs):
            raise AssertionError("invalid notification reached persistence")

    with pytest.raises(ValueError, match="Notification parameters are invalid"):
        create_notification(
            NeverUsed(),
            user_id=1,
            template_code="SUBSCRIPTION_STATUS_UPDATED",
            parameters={"subscription_state": "ACTIVE", "raw_payload": "secret"},
            notification_kind="BILLING",
        )


def test_r134_reconciliation_cursor_is_bounded_and_round_trips() -> None:
    encoded = _encode_cursor(42)
    assert _decode_cursor(encoded) == 42
    with pytest.raises(ValueError):
        _decode_cursor("not-a-cursor")
    with pytest.raises(ValueError):
        _decode_cursor(_encode_cursor(0))


def test_r134_action_contract_is_closed_and_payload_bound() -> None:
    payload = ReconciliationActionCreate(
        action_code="MARK_REVIEWED",
        reason_code="MANUAL_REVIEW",
        expected_processing_state="RECONCILIATION_REQUIRED",
        expected_processing_version=3,
        idempotency_key="r134-key-0001",
    )
    assert payload.action_code == "MARK_REVIEWED"
    with pytest.raises(ValueError):
        ReconciliationActionCreate(
            action_code="CAPTURE",
            reason_code="MANUAL_REVIEW",
            expected_processing_state="RECONCILIATION_REQUIRED",
            expected_processing_version=3,
            idempotency_key="r134-key-0002",
        )


def test_r134_frontend_controls_are_typed_and_sensitive_state_scoped() -> None:
    api = (ROOT / "frontend/src/api/reconciliationApi.ts").read_text(encoding="utf-8")
    panel = (ROOT / "frontend/src/components/ReconciliationPanel.tsx").read_text(encoding="utf-8")
    notification = (ROOT / "frontend/src/components/NotificationCenter.tsx").read_text(encoding="utf-8")
    assert "ReconciliationAction" in api and "expected_processing_version" in api
    assert "useSensitiveRequestScope" in panel and "Premium entitlement remains server-derived" in panel
    assert "useSensitiveRequestScope" in notification and "Mark notification as read" in notification
