"""Deployment-owned durable-task registry.

This module is the only registry name approved for a production worker
configuration.  All side-effect adapters remain disabled until a separate
provider/operational approval supplies an explicitly enabled, task-kind-bound
adapter.  Keeping the mapping present makes configuration review deterministic
without turning the worker into a provider or notification delivery system.
"""

from app.services.durable_task_registry import disabled_production_registry


HANDLER_REGISTRY = disabled_production_registry()

