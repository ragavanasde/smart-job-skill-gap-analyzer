"""Database-independent R12.2 command and adapter contracts.

PostgreSQL lifecycle/concurrency cases belong in the guarded owner run; these
tests keep the no-network and route/state contracts executable during normal
collection as well.
"""

from __future__ import annotations

import ast
import inspect
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
import socket
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.core.config import settings
from app.schemas.subscription import SubscriptionCancellationCreate, SubscriptionCheckoutCreate
from app.services.payment_adapter import (
    AdapterResult,
    DeterministicOfflinePaymentAdapter,
    default_payment_adapter,
    ensure_offline_payment_context,
)
from app.services.subscription_command_service import (
    CommandResult,
    _COMMAND_TRANSITIONS,
    _transition,
)


def test_r122_offline_adapter_is_deterministic_and_has_no_network_surface(monkeypatch):
    def fail_socket(*args, **kwargs):
        raise AssertionError("offline adapter attempted network I/O")

    monkeypatch.setattr(socket, "socket", fail_socket)
    adapter = DeterministicOfflinePaymentAdapter()
    first = adapter.create_checkout_intent(
        owner_reference="subscription:synthetic",
        amount_minor=19900,
        currency="INR",
        interval="MONTH",
        idempotency_reference="r122-checkout-001",
    )
    second = adapter.create_checkout_intent(
        owner_reference="subscription:synthetic",
        amount_minor=19900,
        currency="INR",
        interval="MONTH",
        idempotency_reference="r122-checkout-001",
    )
    assert first == second
    assert first.outcome == "SUCCEEDED"
    assert first.provider_reference.startswith("offline-checkout-")
    assert "requests" not in Path("app/services/payment_adapter.py").read_text(encoding="utf-8")
    assert "httpx" not in Path("app/services/payment_adapter.py").read_text(encoding="utf-8")


def test_r122_adapter_distinguishes_definitive_and_ambiguous_offline_outcomes():
    adapter = DeterministicOfflinePaymentAdapter()
    rejected = adapter.create_checkout_intent(
        owner_reference="subscription:synthetic",
        amount_minor=99900,
        currency="INR",
        interval="MONTH",
        idempotency_reference="r122-reject-001",
    )
    ambiguous = adapter.create_checkout_intent(
        owner_reference="subscription:synthetic",
        amount_minor=99900,
        currency="INR",
        interval="MONTH",
        idempotency_reference="r122-timeout-001",
    )
    assert rejected.outcome == "FAILED"
    assert ambiguous.outcome == "UNKNOWN"
    assert rejected.reason_code != ambiguous.reason_code


def test_r122_production_context_fails_closed(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    with pytest.raises(HTTPException) as error:
        ensure_offline_payment_context()
    assert error.value.status_code == 503


def test_r122_command_routes_and_r123_webhook_boundary_are_explicit():
    from app.api.subscription_api import router

    paths = {route.path for route in router.routes}
    assert "/subscriptions/checkout" in paths
    assert "/organizations/{organization_id}/subscription/checkout" in paths
    assert "/subscriptions/{subscription_id}/cancel" in paths
    assert "/organizations/{organization_id}/subscription/{subscription_id}/cancel" in paths
    assert "/subscriptions/{subscription_id}/reconcile" in paths
    assert "/webhooks/payment/{provider_key}" in paths


def test_r122_request_contract_is_server_price_bound_and_version_named_consistently():
    checkout = SubscriptionCheckoutCreate(
        plan_public_id="00000000-0000-0000-0000-000000000122",
        expected_version=1,
        idempotency_key="checkout-contract-1",
    )
    cancellation = SubscriptionCancellationCreate(
        expected_state_version=1,
        idempotency_key="cancel-contract-1",
    )
    assert checkout.expected_version == 1
    assert cancellation.expected_state_version == 1
    with pytest.raises(ValidationError):
        SubscriptionCheckoutCreate(
            plan_public_id=checkout.plan_public_id,
            idempotency_key="checkout-contract-2",
            amount_minor=19900,
        )


def test_r122_service_enforces_durable_state_transition_and_lock_order_contract():
    from app.services import subscription_command_service as service

    assert _COMMAND_TRANSITIONS["CREATED"] == frozenset({"PROVIDER_REQUESTED", "UNKNOWN"})
    assert _COMMAND_TRANSITIONS["PROVIDER_REQUESTED"] == frozenset({"SUCCEEDED", "FAILED", "UNKNOWN"})
    assert _COMMAND_TRANSITIONS["UNKNOWN"] == frozenset({"SUCCEEDED", "FAILED"})

    # Keep the lock-order check structural rather than coupling it to local
    # formatting or variable names.  The checkout command must lock the
    # current owner subscription before the command idempotency row.
    checkout_tree = ast.parse(inspect.getsource(service._create_checkout_command))
    calls = [
        node.func.id if isinstance(node.func, ast.Name) else node.func.attr
        for node in ast.walk(checkout_tree)
        if isinstance(node, ast.Call) and (isinstance(node.func, ast.Name) or isinstance(node.func, ast.Attribute))
    ]
    assert calls.index("_current_for_update") < calls.index("_command_for_update")

    lock_tree = ast.parse(inspect.getsource(service._lock_for_command))
    query_models = [
        node.args[0].id
        for node in ast.walk(lock_tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "query"
        and node.args
        and isinstance(node.args[0], ast.Name)
    ]
    # The first command query is identity-only; the next two are the
    # subscription lock followed by the command-row lock.
    assert query_models[:3] == ["SubscriptionCommand", "Subscription", "SubscriptionCommand"]


@pytest.mark.parametrize("operation", ["CHECKOUT", "CANCEL"])
def test_r122_adapter_call_is_after_commit_and_uses_precommit_snapshot(monkeypatch, operation):
    """The adapter boundary must not reopen SQLAlchemy through expired ORM fields."""
    from app.services import subscription_command_service as service

    now = datetime.now(UTC)
    command = SimpleNamespace(
        id=122,
        operation=operation,
        command_state="CREATED",
        updated_at=now,
        idempotency_key="boundary-r122-001",
    )
    subscription = SimpleNamespace(
        id=122,
        public_id=uuid4(),
        amount_minor=19900,
        currency="INR",
        interval="MONTH",
        provider_subscription_id=None,
        provider_checkout_id="provider-existing" if operation == "CANCEL" else None,
    )
    initial = CommandResult(command=command, subscription=subscription)

    class BoundarySession:
        def __init__(self):
            self.active = True
            self.commit_count = 0

        def in_transaction(self):
            return self.active

        def commit(self):
            assert self.active
            self.commit_count += 1
            self.active = False

    class BoundaryAdapter:
        def __init__(self, db):
            self.db = db
            self.called = False
            self.arguments = None

        def create_checkout_intent(self, **kwargs):
            assert not self.db.in_transaction()
            self.called = True
            self.arguments = kwargs
            return AdapterResult("offline-boundary-checkout", "SUCCEEDED")

        def cancel_subscription(self, **kwargs):
            assert not self.db.in_transaction()
            self.called = True
            self.arguments = kwargs
            return AdapterResult("offline-boundary-cancel", "SUCCEEDED")

        def lookup(self, **kwargs):  # pragma: no cover - protocol completeness
            return AdapterResult(kwargs["provider_reference"], "UNKNOWN")

    db = BoundarySession()
    adapter = BoundaryAdapter(db)
    monkeypatch.setattr(service, "_lock_for_command", lambda *_args, **_kwargs: (command, subscription))
    monkeypatch.setattr(
        service,
        "_persist_adapter_result",
        lambda *_args, **_kwargs: CommandResult(command=command, subscription=subscription),
    )

    service._execute(
        db,
        initial=initial,
        actor_id=122,
        user_id=122,
        organization_id=None,
        adapter=adapter,
        now=now,
    )

    assert db.commit_count == 1
    assert adapter.called
    if operation == "CHECKOUT":
        assert adapter.arguments["owner_reference"] == f"subscription:{subscription.public_id}"
    else:
        assert adapter.arguments["provider_reference"] == "provider-existing"


def test_r122_adapter_success_before_local_persistence_leaves_command_reconcilable(monkeypatch):
    """A worker crash after adapter success cannot fabricate local success."""
    from app.services import subscription_command_service as service

    now = datetime.now(UTC)
    command = SimpleNamespace(
        id=123,
        operation="CHECKOUT",
        command_state="CREATED",
        updated_at=now,
        idempotency_key="boundary-r122-002",
    )
    subscription = SimpleNamespace(
        id=123,
        public_id=uuid4(),
        amount_minor=19900,
        currency="INR",
        interval="MONTH",
        provider_subscription_id=None,
        provider_checkout_id=None,
    )
    initial = CommandResult(command=command, subscription=subscription)

    class BoundarySession:
        def __init__(self):
            self.active = True

        def commit(self):
            self.active = False

    class Adapter:
        def create_checkout_intent(self, **_kwargs):
            return AdapterResult("offline-success-before-crash", "SUCCEEDED")

        def cancel_subscription(self, **_kwargs):  # pragma: no cover
            raise AssertionError("unexpected cancellation")

        def lookup(self, **_kwargs):  # pragma: no cover
            return AdapterResult("offline-success-before-crash", "SUCCEEDED")

    db = BoundarySession()
    monkeypatch.setattr(service, "_lock_for_command", lambda *_args, **_kwargs: (command, subscription))

    def crash_before_local_persistence(*_args, **_kwargs):
        raise RuntimeError("simulated persistence interruption")

    monkeypatch.setattr(service, "_persist_adapter_result", crash_before_local_persistence)
    with pytest.raises(RuntimeError, match="simulated persistence interruption"):
        service._execute(
            db,
            initial=initial,
            actor_id=123,
            user_id=123,
            organization_id=None,
            adapter=Adapter(),
            now=now,
        )
    assert command.command_state == "PROVIDER_REQUESTED"


@pytest.mark.parametrize("initial_state", ["CREATED", "UNKNOWN"])
def test_r122_reconcile_commits_unknown_before_lookup_and_never_retries_blindly(monkeypatch, initial_state):
    """Reconciliation owns a separate adapter boundary after UNKNOWN is durable."""
    from app.services import subscription_command_service as service

    now = datetime.now(UTC)
    class ExpiringRecord:
        """Small ORM stand-in that rejects implicit post-commit refreshes."""

        def __init__(self, **values):
            object.__setattr__(self, "_values", values)
            object.__setattr__(self, "_expired", False)

        def __getattr__(self, name):
            if object.__getattribute__(self, "_expired"):
                raise AssertionError(f"expired ORM attribute read after commit: {name}")
            return object.__getattribute__(self, "_values")[name]

        def __setattr__(self, name, value):
            if name.startswith("_"):
                object.__setattr__(self, name, value)
            else:
                self._values[name] = value

        def expire(self):
            object.__setattr__(self, "_expired", True)

    command = ExpiringRecord(
        id=124,
        operation="CHECKOUT",
        command_state=initial_state,
        updated_at=now,
        provider_reference=None,
    )
    subscription = ExpiringRecord(id=124, public_id=uuid4(), state_version=1)
    expected_reference = f"subscription:{subscription.public_id}"

    class Query:
        def filter(self, *_args, **_kwargs):
            return self

        def order_by(self, *_args, **_kwargs):
            return self

        def with_for_update(self):
            return self

        def first(self):
            return command

    class BoundarySession:
        def __init__(self):
            self.active = True
            self.commit_count = 0

        def query(self, *_args, **_kwargs):
            return Query()

        def commit(self):
            self.commit_count += 1
            self.active = False
            command.expire()
            subscription.expire()

        def in_transaction(self):
            return self.active

    class Adapter:
        def lookup(self, **kwargs):
            assert not db.in_transaction()
            assert kwargs["provider_reference"] == expected_reference
            return AdapterResult("offline-reconciled", "SUCCEEDED")

    db = BoundarySession()
    monkeypatch.setattr(service, "_lock_candidate", lambda *_args, **_kwargs: object())
    monkeypatch.setattr(service, "_subscription_by_public_id", lambda *_args, **_kwargs: subscription)
    monkeypatch.setattr(
        service,
        "_persist_adapter_result",
        lambda *_args, **_kwargs: CommandResult(command=command, subscription=subscription),
    )

    service.reconcile(
        db,
        actor_id=124,
        subscription_public_id=subscription.public_id,
        user_id=124,
        now=now,
        adapter=Adapter(),
    )

    assert db.commit_count == 1
    assert command._values["command_state"] == "UNKNOWN"


def test_r122_preexecution_interruption_can_be_marked_unknown_without_retry():
    now = datetime.now(UTC)
    command = SimpleNamespace(command_state="CREATED", updated_at=now)
    _transition(command, "UNKNOWN", now)
    assert command.command_state == "UNKNOWN"
    assert command.updated_at > now
    with pytest.raises(HTTPException):
        _transition(command, "PROVIDER_REQUESTED", now)
