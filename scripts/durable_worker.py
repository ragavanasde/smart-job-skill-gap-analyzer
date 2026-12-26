"""Process entry point for the single operator-owned durable task worker.

The handler registry is intentionally injected.  Starting this process without
an approved registry exits before opening PostgreSQL, which keeps deployments
fail-closed until each task kind has an audited handler.
"""

from __future__ import annotations

import argparse
from functools import partial
import importlib
import os
import signal
import threading

from app.services.durable_task_registry import TaskHandlerRegistryError, validate_registry


def _load_handlers() -> dict:
    location = os.environ.get("R14_WORKER_HANDLER_MODULE", "").strip()
    if not location or ":" not in location:
        raise RuntimeError("R14_WORKER_HANDLER_MODULE is required; worker remains disabled")
    module_name, attribute = location.split(":", 1)
    module = importlib.import_module(module_name)
    handlers = getattr(module, attribute, None)
    try:
        registry = validate_registry(handlers)
    except TaskHandlerRegistryError as exc:
        raise RuntimeError(f"R14_WORKER_HANDLER_MODULE is invalid: {exc}") from None
    if not registry:
        raise RuntimeError("R14_WORKER_HANDLER_MODULE must expose a non-empty handler registry")
    return registry


def _load_probe_task_id() -> int | None:
    """Parse the acceptance-only task binding before opening PostgreSQL."""

    raw = os.environ.get("R14_WORKER_PROBE_TASK_ID", "").strip()
    if not raw:
        return None
    try:
        task_id = int(raw)
    except ValueError:
        raise RuntimeError("R14_WORKER_PROBE_TASK_ID is invalid") from None
    if task_id < 1:
        raise RuntimeError("R14_WORKER_PROBE_TASK_ID is invalid")
    return task_id


def main() -> int:
    parser = argparse.ArgumentParser(description="Smart Job Skill Gap durable worker")
    parser.add_argument("--once", action="store_true", help="run one bounded cycle")
    parser.add_argument("--max-cycles", type=int, default=None)
    args = parser.parse_args()
    if args.max_cycles is not None and args.max_cycles < 1:
        raise SystemExit("--max-cycles must be positive")
    handlers = _load_handlers()
    probe_task_id = _load_probe_task_id()
    # Importing the engine/session only follows successful registry validation;
    # an unapproved worker configuration therefore cannot open PostgreSQL.
    from app.db.database import SessionLocal
    from app.services.durable_task_worker import DurableTaskWorker
    from app.services.durable_task_service import claim_task

    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    claim_operation = partial(claim_task, task_id=probe_task_id) if probe_task_id is not None else claim_task
    worker = DurableTaskWorker(
        SessionLocal,
        handlers,
        owner=os.environ.get("R14_WORKER_OWNER", "r14-worker"),
        claim_operation=claim_operation,
    )
    worker.run(stop, max_cycles=1 if args.once else args.max_cycles)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
