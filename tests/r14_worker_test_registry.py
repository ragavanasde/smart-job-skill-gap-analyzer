"""Synthetic no-I/O registry used only by the guarded worker process probe."""

from app.services.durable_task_registry import RegisteredTaskHandler, TaskHandlerRegistry
from app.services.durable_task_service import TaskOutcome, TaskOutcomeKind


def _probe_handler(_lease):
    return TaskOutcome(TaskOutcomeKind.ACCEPTED)


HANDLER_REGISTRY = TaskHandlerRegistry(
    {
        "r14.synthetic.success": RegisteredTaskHandler(
            "r14.synthetic.success",
            "PAYMENT_RECONCILIATION_REMINDER",
            _probe_handler,
            enabled=True,
            external_io=False,
        )
    }
)
