from __future__ import annotations

from datetime import UTC, datetime, timedelta
import logging
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

import pytest

from app.models.r13 import R13TaskIntent
from app.services.durable_task_service import TaskOutcome, TaskOutcomeKind, TaskPolicy
from app.services.durable_task_worker import (
    DurableTaskWorker,
    DurableWorkerPolicy,
    TaskLease,
)
from app.services.durable_task_registry import (
    RegisteredTaskHandler,
    TaskHandlerRegistry,
    TaskHandlerRegistryError,
    disabled_production_registry,
    validate_registry,
)


ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.r14b_contract


class _Session:
    def __init__(self, events: list[str]):
        self.events = events

    def commit(self):
        self.events.append("commit")

    def rollback(self):
        self.events.append("rollback")

    def close(self):
        self.events.append("close")


def _task(task_id: int, handler: str = "handler") -> R13TaskIntent:
    return R13TaskIntent(
        id=task_id,
        task_kind="EMAIL_NOTIFICATION",
        handler_key=handler,
        lease_generation=1,
        lease_owner="worker-a",
        lease_expires_at=datetime.now(UTC) + timedelta(seconds=60),
    )


def test_worker_policy_bounds_concurrency_and_shutdown():
    policy = DurableWorkerPolicy(max_concurrency=2, max_batch_size=2)
    assert policy.max_concurrency == 2
    with pytest.raises(ValueError):
        DurableWorkerPolicy(max_concurrency=0)
    with pytest.raises(ValueError):
        DurableWorkerPolicy(max_concurrency=2, max_batch_size=3)


def test_worker_commits_claim_before_handler_and_completion_uses_new_session():
    events: list[str] = []
    sessions = iter([_Session(events), _Session(events), _Session(events)])
    claimed = [_task(1)]

    def factory():
        return next(sessions)

    def claim(session, owner, now, policy):
        events.append("claim")
        return claimed.pop() if claimed else None

    def recover(session, now, policy):
        events.append("recover")
        return 0

    def complete(session, task_id, owner, generation, outcome, now, policy):
        events.append("complete")

    def handler(lease: TaskLease):
        events.append("handler")
        assert "commit" in events
        return TaskOutcome(TaskOutcomeKind.ACCEPTED)

    worker = DurableTaskWorker(
        factory,
        {"handler": handler},
        owner="worker-a",
        policy=DurableWorkerPolicy(max_concurrency=1, max_batch_size=1),
        claim_operation=claim,
        complete_operation=complete,
        recovery_operation=recover,
    )
    assert worker.run_cycle() == 1
    assert events.index("commit") < events.index("handler")
    assert events.index("handler") < events.index("complete")
    assert worker.metrics.completed == 1


def test_worker_invokes_keyword_only_service_contracts():
    """The real durable-task APIs are keyword-only; process execution must match."""

    events: list[str] = []
    sessions = iter([_Session(events), _Session(events), _Session(events)])
    pending = [_task(101)]

    def factory():
        return next(sessions)

    def recover(_session, *, now, policy):
        assert now.tzinfo is not None and policy.max_attempts > 0
        return 0

    def claim(_session, *, owner, now, policy):
        assert owner == "worker-a" and now.tzinfo is not None and policy.max_attempts > 0
        return pending.pop() if pending else None

    def complete(_session, *, task_id, owner, generation, outcome, now, policy):
        assert (task_id, owner, generation) == (101, "worker-a", 1)
        assert outcome.kind is TaskOutcomeKind.ACCEPTED and now.tzinfo is not None
        assert policy.max_attempts > 0
        events.append("keyword_complete")

    worker = DurableTaskWorker(
        factory,
        {"handler": lambda _lease: TaskOutcome(TaskOutcomeKind.ACCEPTED)},
        owner="worker-a",
        policy=DurableWorkerPolicy(max_concurrency=1, max_batch_size=1),
        claim_operation=claim,
        complete_operation=complete,
        recovery_operation=recover,
    )
    assert worker.run_cycle() == 1
    assert "keyword_complete" in events


def test_worker_bounds_parallel_handlers_and_fences_handler_errors():
    events: list[str] = []
    sessions = iter([_Session(events) for _ in range(8)])
    pending = [_task(index) for index in range(1, 5)]
    outcomes: list[TaskOutcomeKind] = []
    active = 0
    maximum = 0
    lock = threading.Lock()

    def factory():
        return next(sessions)

    def recover(session, now, policy):
        return 0

    def claim(session, owner, now, policy):
        return pending.pop() if pending else None

    def complete(session, task_id, owner, generation, outcome, now, policy):
        outcomes.append(outcome.kind)

    def handler(lease: TaskLease):
        nonlocal active, maximum
        with lock:
            active += 1
            maximum = max(maximum, active)
        time.sleep(0.01)
        with lock:
            active -= 1
        if lease.task_id == 1:
            raise RuntimeError("synthetic handler failure")
        return TaskOutcome(TaskOutcomeKind.ACCEPTED)

    worker = DurableTaskWorker(
        factory,
        {"handler": handler},
        owner="worker-a",
        policy=DurableWorkerPolicy(max_concurrency=2, max_batch_size=2),
        claim_operation=claim,
        complete_operation=complete,
        recovery_operation=recover,
    )
    assert worker.run_cycle() == 2
    assert maximum <= 2
    assert outcomes.count(TaskOutcomeKind.ACCEPTED) == 2


def test_worker_unknown_handler_is_ambiguous_and_never_blindly_retries():
    events: list[str] = []
    sessions = iter([_Session(events) for _ in range(3)])
    completed: list[TaskOutcome] = []

    def claim(session, owner, now, policy):
        return _task(9, handler="missing")

    def complete(session, task_id, owner, generation, outcome, now, policy):
        completed.append(outcome)

    worker = DurableTaskWorker(
        lambda: next(sessions),
        {},
        owner="worker-a",
        policy=DurableWorkerPolicy(max_concurrency=1, max_batch_size=1),
        claim_operation=claim,
        complete_operation=complete,
        recovery_operation=lambda session, now, policy: 0,
    )
    worker.run_cycle()
    assert completed[0].kind is TaskOutcomeKind.AMBIGUOUS
    assert completed[0].failure_class == "handler_unavailable"


def test_worker_stop_is_explicit_and_does_not_start_new_cycles():
    events: list[str] = []
    stop = threading.Event()
    stop.set()
    worker = DurableTaskWorker(
        lambda: _Session(events),
        {},
        owner="worker-a",
        sleep=lambda _: pytest.fail("sleep must not run after stop"),
        claim_operation=lambda *args: None,
        complete_operation=lambda *args: None,
        recovery_operation=lambda *args: 0,
    )
    metrics = worker.run(stop, max_cycles=3)
    assert metrics.cycles == 0


def test_operational_logs_are_bounded_and_redacted(caplog):
    from app.core.operational_monitoring import emit_operational_event, evaluate_operational_alerts

    with caplog.at_level(logging.INFO):
        emit_operational_event(
            logging.getLogger("r14b-test"),
            "worker_test",
            worker_id="worker-a",
            payload="do-not-log",
            secret="do-not-log",
            failure_class="safe_failure",
        )
    rendered = " ".join(record.getMessage() for record in caplog.records)
    assert "do-not-log" not in rendered
    assert "worker-a" in rendered and "safe_failure" in rendered
    assert evaluate_operational_alerts({"failures": 1, "active_workers": 0, "max_concurrency": 1}) == ("WORKER_FAILURES_PRESENT",)


def test_worker_entrypoint_fails_closed_without_handler_registry():
    source = (ROOT / "scripts" / "durable_worker.py").read_text(encoding="utf-8")
    assert "R14_WORKER_HANDLER_MODULE is required" in source
    assert "SessionLocal" in source


def test_production_registry_is_explicit_task_kind_bound_and_disabled_by_default():
    registry = disabled_production_registry()
    assert set(registry) == {
        "r13.2.privacy_export",
        "r13.2.account_deletion",
        "r13.3.organization_closure",
    }
    assert all(not item.enabled for item in registry.values())
    assert registry.resolve(_task(10, handler="r13.2.privacy_export")) is None
    mismatched = TaskLease(
        task_id=10,
        task_kind="DELETE_ACCOUNT",
        handler_key="r13.2.privacy_export",
        generation=1,
        lease_owner="worker-a",
        lease_expires_at=datetime.now(UTC) + timedelta(seconds=60),
    )
    assert registry.resolve(mismatched) is None


def test_registry_rejects_untyped_or_external_enabled_handlers():
    with pytest.raises(TaskHandlerRegistryError):
        validate_registry({"unsafe": lambda lease: TaskOutcome(TaskOutcomeKind.ACCEPTED)})
    with pytest.raises(TaskHandlerRegistryError):
        RegisteredTaskHandler(
            "provider.mail", "EMAIL_NOTIFICATION", lambda lease: TaskOutcome(TaskOutcomeKind.ACCEPTED),
            enabled=True, external_io=True,
        )


def test_registry_does_not_allow_duplicate_or_mismatched_keys():
    handler = RegisteredTaskHandler(
        "internal.task", "EMAIL_NOTIFICATION", lambda lease: TaskOutcome(TaskOutcomeKind.ACCEPTED)
    )
    with pytest.raises(TaskHandlerRegistryError):
        TaskHandlerRegistry({"other": handler})
    registry = TaskHandlerRegistry({"internal.task": handler})
    with pytest.raises(TaskHandlerRegistryError):
        registry.add(handler)


def test_worker_entrypoint_loads_only_the_explicit_registry(monkeypatch):
    from scripts.durable_worker import _load_handlers

    monkeypatch.setenv("R14_WORKER_HANDLER_MODULE", "app.services.r14_task_handlers:HANDLER_REGISTRY")
    loaded = _load_handlers()
    assert set(loaded) == {
        "r13.2.privacy_export",
        "r13.2.account_deletion",
        "r13.3.organization_closure",
    }
    monkeypatch.setenv("R14_WORKER_HANDLER_MODULE", "tests.test_r14b_production_readiness:ROOT")
    with pytest.raises(RuntimeError, match="invalid"):
        _load_handlers()


@pytest.mark.database_guard_contract
def test_worker_process_probe_refuses_non_disposable_identity_before_import(monkeypatch):
    from scripts.r14b_worker_probe import _require_guarded_environment

    monkeypatch.setenv("TEST_DATABASE_URL", "postgresql://sjsg_test@127.0.0.1:5432/main")
    monkeypatch.setenv("SJSG_PYTEST_DATABASE_NAME", "sjsg_pytest_db")
    monkeypatch.setenv("ALLOW_DISPOSABLE_DATABASE_RESET", "sjsg_pytest_db@127.0.0.1:55432")
    with pytest.raises(RuntimeError, match="approved disposable database"):
        _require_guarded_environment()


@pytest.mark.database_guard_contract
def test_worker_process_probe_requires_reset_authority(monkeypatch):
    from scripts.r14b_worker_probe import _require_guarded_environment

    monkeypatch.setenv("TEST_DATABASE_URL", "postgresql://sjsg_test@127.0.0.1:55432/sjsg_pytest_db")
    monkeypatch.setenv("SJSG_PYTEST_DATABASE_NAME", "sjsg_pytest_db")
    monkeypatch.delenv("ALLOW_DISPOSABLE_DATABASE_RESET", raising=False)
    with pytest.raises(RuntimeError, match="reset authority"):
        _require_guarded_environment()


@pytest.mark.database_guard_contract
def test_worker_process_probe_rejects_conflicting_application_database_before_import(monkeypatch):
    """An inherited application URL cannot redirect the probe to another DB."""
    from scripts.r14b_worker_probe import _require_guarded_environment

    monkeypatch.setenv(
        "TEST_DATABASE_URL",
        "postgresql+psycopg2://sjsg_test@127.0.0.1:55432/sjsg_pytest_db",
    )
    monkeypatch.setenv("SJSG_PYTEST_DATABASE_NAME", "sjsg_pytest_db")
    monkeypatch.setenv("ALLOW_DISPOSABLE_DATABASE_RESET", "sjsg_pytest_db@127.0.0.1:55432")
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+psycopg2://sjsg_test@127.0.0.1:55432/another_disposable_db",
    )
    with pytest.raises(RuntimeError, match="conflicts with the approved disposable database"):
        _require_guarded_environment()


@pytest.mark.database_guard_contract
def test_worker_process_probe_rejects_mismatched_stored_pytest_url_before_import(monkeypatch):
    """The process-local URL must remain bound to the independently guarded URL."""
    from scripts.r14b_worker_probe import _require_guarded_environment

    monkeypatch.setenv(
        "TEST_DATABASE_URL",
        "postgresql+psycopg2://sjsg_test@127.0.0.1:55432/sjsg_pytest_db",
    )
    monkeypatch.setenv("SJSG_PYTEST_DATABASE_NAME", "sjsg_pytest_db")
    monkeypatch.setenv("ALLOW_DISPOSABLE_DATABASE_RESET", "sjsg_pytest_db@127.0.0.1:55432")
    monkeypatch.setenv(
        "SJSG_PYTEST_DATABASE_URL",
        "postgresql+psycopg2://sjsg_test@127.0.0.1:55432/other_pytest_db",
    )
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="conflicts with the approved disposable database"):
        _require_guarded_environment()


def test_worker_probe_task_binding_is_positive_and_fail_closed(monkeypatch):
    from scripts.durable_worker import _load_probe_task_id

    monkeypatch.delenv("R14_WORKER_PROBE_TASK_ID", raising=False)
    assert _load_probe_task_id() is None
    monkeypatch.setenv("R14_WORKER_PROBE_TASK_ID", "42")
    assert _load_probe_task_id() == 42
    for value in ("0", "-1", "not-an-id"):
        monkeypatch.setenv("R14_WORKER_PROBE_TASK_ID", value)
        with pytest.raises(RuntimeError, match="R14_WORKER_PROBE_TASK_ID is invalid"):
            _load_probe_task_id()


def test_worker_probe_never_deletes_immutable_task_evidence():
    source = (ROOT / "scripts" / "r14b_worker_probe.py").read_text(encoding="utf-8")
    assert "cancel_task" in source
    assert ".delete(" not in source
    assert "immutable_probe_evidence=RETAINED" in source
    assert 'aggregate_type == "r14_probe"' in source
    assert "ACTIVE_TASK_STATES" in source


def test_worker_probe_cleanup_does_not_mask_primary_failure(capsys):
    from scripts.r14b_worker_probe import _retire_probe_task

    class _Session:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def commit(self):
            raise RuntimeError("cleanup database unavailable")

    def factory():
        return _Session()

    def cancel(_db, **_kwargs):
        return None

    _retire_probe_task(
        factory,
        cancel,
        task_id=1,
        now=datetime.now(UTC),
        primary_error=RuntimeError("primary child failure"),
    )
    assert "worker probe cleanup diagnostic=" in capsys.readouterr().err

    with pytest.raises(RuntimeError, match="evidence retirement failed"):
        _retire_probe_task(
            factory,
            cancel,
            task_id=1,
            now=datetime.now(UTC),
            primary_error=None,
        )


def test_worker_acceptance_uses_repository_root_module_invocation_without_database():
    """The Windows acceptance path must not regress to direct script execution.

    The synthetic environment deliberately supplies a conflicting application
    URL, so the subprocess must reject it before application import or any
    PostgreSQL connection. The source assertion protects the repository-root
    module invocation independently of the no-database negative path.
    """
    source = (ROOT / "scripts" / "r14b_worker_acceptance.ps1").read_text(encoding="utf-8")
    assert "-m scripts.r14b_worker_probe" in source
    assert "scripts\\r14b_worker_probe.py" not in source

    env = os.environ.copy()
    env.update(
        {
            "TEST_DATABASE_URL": "postgresql+psycopg2://sjsg_test@127.0.0.1:55432/sjsg_pytest_db",
            "SJSG_PYTEST_DATABASE_NAME": "sjsg_pytest_db",
            "ALLOW_DISPOSABLE_DATABASE_RESET": "sjsg_pytest_db@127.0.0.1:55432",
            "DATABASE_URL": "postgresql+psycopg2://sjsg_test@127.0.0.1:1/r14_import_only",
            "JWT_SECRET_KEY": "r14-import-only-secret-0123456789",
            "FRONTEND_URL": "http://127.0.0.1:5174",
            "BACKEND_URL": "http://127.0.0.1:8000",
            "CORS_ORIGINS": "http://127.0.0.1:5174",
        }
    )
    completed = subprocess.run(
        [sys.executable, "-m", "scripts.r14b_worker_probe"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    combined = f"{completed.stdout}\n{completed.stderr}"
    assert completed.returncode != 0
    assert "conflicts with the approved disposable database" in combined
    assert "No module named 'app'" not in combined


def test_dependency_inventory_is_offline_and_manifests_are_pinned():
    from scripts.dependency_audit import audit

    python_count, npm_count = audit(ROOT)
    assert python_count > 20
    assert npm_count > 0
    source = (ROOT / "scripts" / "dependency_audit.py").read_text(encoding="utf-8")
    assert "license_inventory=DEFERRED" in source
    assert "vulnerability_scan=DEFERRED" in source


def test_ci_workflow_is_least_privilege_and_runs_release_gates():
    workflow = ROOT / ".github" / "workflows" / "r14-ci.yml"
    assert workflow.is_file()
    source = workflow.read_text(encoding="utf-8")
    assert "contents: read" in source
    assert "git rev-parse HEAD" in source
    for gate in ("verify_migration_hashes.py", "dependency_audit.py", "r14c_release_gate.py", "npm run lint", "npm run build"):
        assert gate in source


def test_compose_worker_is_not_published_or_privileged():
    compose = (ROOT / "docker-compose.r14.yml").read_text(encoding="utf-8")
    worker = compose.split("  worker:", 1)[1].split("  frontend:", 1)[0]
    assert "read_only: true" in worker
    assert "cap_drop:" in worker and "ALL" in worker
    assert "no-new-privileges:true" in worker
    assert "ports:" not in worker


def test_r14b_documentation_keeps_external_activation_blocked():
    docs = (ROOT / "docs" / "R14_PRODUCTION_READINESS_PREFLIGHT.md").read_text(encoding="utf-8")
    assert "R14-B" in docs
    assert "live payment" in docs.lower()
    assert "external" in docs.lower()
