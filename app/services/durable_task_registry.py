"""Explicit, fail-closed registry for production durable-task handlers.

The worker never discovers handlers by convention.  Every handler must be
registered with its durable task kind and an explicit activation flag.  This
keeps provider-backed work disabled until its adapter has had a separate
operational review, while still giving the worker a typed production boundary.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
import re
from typing import TYPE_CHECKING

from app.models.r13 import R13TaskIntent
from app.services.durable_task_service import TASK_KINDS, TaskOutcome, TaskOutcomeKind

if TYPE_CHECKING:
    from app.services.durable_task_worker import TaskLease


HandlerCallback = Callable[[object], TaskOutcome]
_KEY = re.compile(r"^[A-Za-z0-9_.:-]{1,80}$")


class TaskHandlerRegistryError(ValueError):
    """Raised when an unapproved task handler is supplied."""


@dataclass(frozen=True)
class RegisteredTaskHandler:
    """A task callback bound to one durable task kind."""

    handler_key: str
    task_kind: str
    callback: HandlerCallback
    enabled: bool = False
    external_io: bool = False

    def __post_init__(self) -> None:
        if _KEY.fullmatch(self.handler_key) is None:
            raise TaskHandlerRegistryError("Handler key is invalid")
        if self.task_kind not in TASK_KINDS:
            raise TaskHandlerRegistryError("Handler task kind is invalid")
        if not callable(self.callback):
            raise TaskHandlerRegistryError("Handler callback is invalid")
        # Provider-backed work cannot be enabled by the generic registry.
        # Such adapters need an explicit, separately reviewed process boundary.
        if self.external_io and self.enabled:
            raise TaskHandlerRegistryError("External handlers require a separate activation boundary")


class TaskHandlerRegistry(Mapping[str, RegisteredTaskHandler]):
    """Immutable-after-build allowlist consumed by ``DurableTaskWorker``."""

    def __init__(self, handlers: Mapping[str, RegisteredTaskHandler] | None = None) -> None:
        self._handlers: dict[str, RegisteredTaskHandler] = {}
        for key, handler in (handlers or {}).items():
            self.add(handler)
            if key != handler.handler_key:
                raise TaskHandlerRegistryError("Handler registry key mismatch")

    def add(self, handler: RegisteredTaskHandler) -> None:
        if handler.handler_key in self._handlers:
            raise TaskHandlerRegistryError("Duplicate handler key")
        self._handlers[handler.handler_key] = handler

    def resolve(self, task: TaskLease | R13TaskIntent) -> RegisteredTaskHandler | None:
        handler = self._handlers.get(task.handler_key)
        if handler is None or not handler.enabled or handler.task_kind != task.task_kind:
            return None
        return handler

    def __getitem__(self, key: str) -> RegisteredTaskHandler:
        return self._handlers[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._handlers)

    def __len__(self) -> int:
        return len(self._handlers)


def disabled_production_registry() -> TaskHandlerRegistry:
    """Return the reviewed allowlist with all side-effect adapters disabled.

    The keys are explicit so an unexpected task cannot be silently treated as
    a supported operation.  Activation is intentionally a separate deployment
    decision; external delivery and live providers are never enabled here.
    """

    return TaskHandlerRegistry(
        {
            "r13.2.privacy_export": RegisteredTaskHandler(
                "r13.2.privacy_export", "PRIVACY_EXPORT", _disabled_handler
            ),
            "r13.2.account_deletion": RegisteredTaskHandler(
                "r13.2.account_deletion", "DELETE_ACCOUNT", _disabled_handler
            ),
            "r13.3.organization_closure": RegisteredTaskHandler(
                "r13.3.organization_closure", "ORGANIZATION_CLOSURE", _disabled_handler
            ),
        }
    )


def _disabled_handler(_: TaskLease) -> TaskOutcome:
    # The worker records this as reconciliation-required, never as success.
    return TaskOutcome(kind=TaskOutcomeKind.AMBIGUOUS, failure_class="handler_disabled")


def validate_registry(value: object) -> TaskHandlerRegistry:
    """Validate an injected registry before opening a database session."""

    if isinstance(value, TaskHandlerRegistry):
        return value
    if isinstance(value, Mapping):
        converted: dict[str, RegisteredTaskHandler] = {}
        for key, item in value.items():
            if not isinstance(item, RegisteredTaskHandler):
                raise TaskHandlerRegistryError("Worker registry contains an untyped handler")
            converted[str(key)] = item
        return TaskHandlerRegistry(converted)
    raise TaskHandlerRegistryError("Worker registry must be an explicit TaskHandlerRegistry")
