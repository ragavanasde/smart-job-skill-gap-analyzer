"""Provider-neutral offline payment adapter used by R12.2.

The adapter deliberately has no network client and carries no payment
instrument or candidate data.  A later provider integration must implement the
same small protocol behind an explicit release gate; production never selects
the deterministic adapter.
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from typing import Protocol

from fastapi import HTTPException, status

from app.core.config import settings


class DefinitiveProviderFailure(Exception):
    """The provider deterministically rejected the command."""


class AmbiguousProviderFailure(Exception):
    """The provider outcome cannot safely be determined locally."""


@dataclass(frozen=True)
class AdapterResult:
    provider_reference: str
    outcome: str  # SUCCEEDED, FAILED or UNKNOWN
    reason_code: str | None = None
    # Provider metadata is deliberately small and server-controlled.  Existing
    # offline callers keep their defaults; Razorpay uses these fields to bind
    # the returned subscription identity without changing the migration-18
    # schema.
    provider_key: str = "offline"
    reference_kind: str = "checkout"


class PaymentAdapter(Protocol):
    def create_checkout_intent(
        self,
        *,
        owner_reference: str,
        amount_minor: int,
        currency: str,
        interval: str,
        idempotency_reference: str,
    ) -> AdapterResult: ...

    def cancel_subscription(
        self,
        *,
        provider_reference: str,
        idempotency_reference: str,
    ) -> AdapterResult: ...

    def lookup(self, *, provider_reference: str) -> AdapterResult: ...


def ensure_offline_payment_context() -> None:
    """Fail closed unless the application is in a disposable/offline context."""
    if settings.ENVIRONMENT.strip().lower() not in {"test", "development"}:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Offline payment adapter is unavailable in this environment",
        )


class DeterministicOfflinePaymentAdapter:
    """Pure deterministic fake; it never performs external I/O.

    The normal path succeeds.  Tests may use keys containing ``reject`` or
    ``unknown`` to exercise definitive and ambiguous outcomes without a live
    provider.  The tokens are not persisted or returned to clients.
    """

    @staticmethod
    def _reference(prefix: str, value: str) -> str:
        digest = sha256(value.encode("utf-8")).hexdigest()[:40]
        return f"offline-{prefix}-{digest}"

    @staticmethod
    def _outcome(idempotency_reference: str, reference: str) -> AdapterResult:
        marker = idempotency_reference.casefold()
        if "reject" in marker or "decline" in marker:
            return AdapterResult(reference, "FAILED", "OFFLINE_DECLINED")
        if "unknown" in marker or "timeout" in marker or "transport" in marker:
            return AdapterResult(reference, "UNKNOWN", "OFFLINE_AMBIGUOUS")
        return AdapterResult(reference, "SUCCEEDED")

    def create_checkout_intent(
        self,
        *,
        owner_reference: str,
        amount_minor: int,
        currency: str,
        interval: str,
        idempotency_reference: str,
    ) -> AdapterResult:
        reference = self._reference(
            "checkout",
            f"{owner_reference}|{amount_minor}|{currency}|{interval}|{idempotency_reference}",
        )
        return self._outcome(idempotency_reference, reference)

    def cancel_subscription(
        self,
        *,
        provider_reference: str,
        idempotency_reference: str,
    ) -> AdapterResult:
        reference = self._reference(
            "cancel", f"{provider_reference}|{idempotency_reference}"
        )
        return self._outcome(idempotency_reference, reference)

    def lookup(self, *, provider_reference: str) -> AdapterResult:
        # The default fake cannot assert an external outcome.  It therefore
        # remains safely ambiguous instead of inventing payment confirmation.
        return AdapterResult(provider_reference, "UNKNOWN", "OFFLINE_LOOKUP_UNAVAILABLE")


def default_payment_adapter() -> PaymentAdapter:
    ensure_offline_payment_context()
    if settings.PAYMENT_PROVIDER == "razorpay_test":
        from app.services.razorpay_adapter import RazorpaySandboxPaymentAdapter

        return RazorpaySandboxPaymentAdapter.from_settings()
    return DeterministicOfflinePaymentAdapter()
