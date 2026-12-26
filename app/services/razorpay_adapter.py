"""Razorpay test-mode adapter for the existing subscription command boundary.

This module is intentionally provider-facing but activation-gated.  It sends
only server-owned plan snapshots to Razorpay, never accepts provider data from
the browser, never stores payment instruments, and translates network
ambiguity into the existing ``UNKNOWN`` command state.  Production and live
mode are rejected by configuration before an HTTP client is created.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import re
from typing import Any

import httpx

from app.core.config import settings
from app.services.payment_adapter import (
    AdapterResult,
    AmbiguousProviderFailure,
    DefinitiveProviderFailure,
    PaymentAdapter,
)


_PROVIDER_ID = re.compile(r"^(?:sub|plan)_[A-Za-z0-9]+$")
_PLAN_KEY = re.compile(r"^INR:(?:MONTH|YEAR):[0-9]+$")
_MAX_RESPONSE_BYTES = 256 * 1024
# Razorpay currently limits a subscription horizon to ten years.  Keep the
# bound server-owned and finite; local entitlement is still granted only by a
# confirmed captured-payment webhook.
_TOTAL_COUNT = {"MONTH": 120, "YEAR": 10}


@dataclass(frozen=True)
class RazorpaySandboxConfig:
    key_id: str
    key_secret: str
    webhook_secret: str
    api_base_url: str
    plan_map: dict[str, str]
    connect_timeout_seconds: float
    read_timeout_seconds: float

    @classmethod
    def from_settings(cls) -> "RazorpaySandboxConfig":
        if settings.ENVIRONMENT.strip().casefold() == "production":
            raise RuntimeError("Razorpay live activation is not approved")
        if settings.PAYMENT_PROVIDER != "razorpay_test" or not settings.RAZORPAY_TEST_MODE_ENABLED:
            raise RuntimeError("Razorpay test mode is disabled")
        try:
            raw = json.loads(settings.RAZORPAY_PLAN_MAP)
        except (TypeError, ValueError) as exc:
            raise RuntimeError("Razorpay plan mapping is invalid") from exc
        if not isinstance(raw, dict) or not raw:
            raise RuntimeError("Razorpay plan mapping is required")
        plan_map: dict[str, str] = {}
        for key, provider_id in raw.items():
            if not isinstance(key, str) or not _PLAN_KEY.fullmatch(key):
                raise RuntimeError("Razorpay plan mapping contains an invalid local plan key")
            if not isinstance(provider_id, str) or not _PROVIDER_ID.fullmatch(provider_id) or not provider_id.startswith("plan_"):
                raise RuntimeError("Razorpay plan mapping contains an invalid provider plan ID")
            if key in plan_map or provider_id in plan_map.values():
                raise RuntimeError("Razorpay plan mapping contains a duplicate identity")
            plan_map[key] = provider_id
        return cls(
            key_id=settings.RAZORPAY_KEY_ID.get_secret_value().strip(),
            key_secret=settings.RAZORPAY_KEY_SECRET.get_secret_value(),
            webhook_secret=settings.RAZORPAY_WEBHOOK_SECRET.get_secret_value(),
            api_base_url=settings.RAZORPAY_API_BASE_URL.rstrip("/"),
            plan_map=plan_map,
            connect_timeout_seconds=settings.RAZORPAY_CONNECT_TIMEOUT_SECONDS,
            read_timeout_seconds=settings.RAZORPAY_READ_TIMEOUT_SECONDS,
        )


@dataclass(frozen=True)
class RazorpayPaymentSnapshot:
    """Allowlisted provider payment facts for reconciliation only."""

    payment_id: str
    subscription_id: str | None
    amount_minor: int
    currency: str
    status: str


class RazorpaySandboxPaymentAdapter(PaymentAdapter):
    """HTTP adapter using only Razorpay Test Mode and the R12 command ledger."""

    provider_key = "razorpay"

    def __init__(
        self,
        config: RazorpaySandboxConfig,
        *,
        client: httpx.Client | None = None,
    ) -> None:
        if not config.key_id or not config.key_secret or not config.webhook_secret:
            raise RuntimeError("Razorpay test credentials are incomplete")
        self.config = config
        self._owns_client = client is None
        self._client = client or httpx.Client(
            base_url=config.api_base_url,
            auth=(config.key_id, config.key_secret),
            timeout=httpx.Timeout(
                config.read_timeout_seconds,
                connect=config.connect_timeout_seconds,
            ),
            headers={"Accept": "application/json", "Content-Type": "application/json"},
            follow_redirects=False,
        )

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    @classmethod
    def from_settings(cls) -> "RazorpaySandboxPaymentAdapter":
        return cls(RazorpaySandboxConfig.from_settings())

    @staticmethod
    def _owner_digest(owner_reference: str) -> str:
        return hashlib.sha256(owner_reference.encode("utf-8")).hexdigest()[:32]

    def _request(self, method: str, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            response = self._client.request(
                method,
                path,
                json=payload,
                auth=(self.config.key_id, self.config.key_secret),
            )
        except httpx.TimeoutException as exc:
            raise AmbiguousProviderFailure from exc
        except httpx.RequestError as exc:
            raise AmbiguousProviderFailure from exc
        if len(response.content) > _MAX_RESPONSE_BYTES:
            raise AmbiguousProviderFailure
        if response.status_code in {408, 409, 425, 429} or response.status_code >= 500:
            raise AmbiguousProviderFailure
        if response.status_code < 200 or response.status_code >= 300:
            raise DefinitiveProviderFailure
        try:
            parsed = response.json()
        except ValueError as exc:
            raise AmbiguousProviderFailure from exc
        if not isinstance(parsed, dict):
            raise AmbiguousProviderFailure
        return parsed

    def _plan_id(self, *, amount_minor: int, currency: str, interval: str) -> str:
        key = f"{currency.strip().upper()}:{interval.strip().upper()}:{amount_minor}"
        provider_id = self.config.plan_map.get(key)
        if provider_id is None:
            raise DefinitiveProviderFailure
        return provider_id

    def create_checkout_intent(
        self,
        *,
        owner_reference: str,
        amount_minor: int,
        currency: str,
        interval: str,
        idempotency_reference: str,
    ) -> AdapterResult:
        if currency.strip().upper() != "INR" or amount_minor < 0 or interval not in {"MONTH", "YEAR"}:
            raise DefinitiveProviderFailure
        plan_id = self._plan_id(amount_minor=amount_minor, currency=currency, interval=interval)
        # Razorpay receives a one-way digest rather than a user identifier or
        # local idempotency key.  The local command ledger remains authoritative
        # for idempotency; provider retries are reconciled before re-execution.
        payload = {
            "plan_id": plan_id,
            # Razorpay requires a bounded subscription (total_count or
            # end_at). Ten years is the documented maximum horizon used for
            # the two supported intervals; local cancellation remains
            # available before the next cycle.
            "total_count": _TOTAL_COUNT[interval],
            "customer_notify": 1,
            "notes": {
                "owner_ref": self._owner_digest(owner_reference),
                "command_ref": self._owner_digest(idempotency_reference),
            },
        }
        parsed = self._request("POST", "/v1/subscriptions", payload)
        provider_reference = parsed.get("id")
        if not isinstance(provider_reference, str) or not provider_reference.startswith("sub_") or not _PROVIDER_ID.fullmatch(provider_reference):
            raise AmbiguousProviderFailure
        return AdapterResult(
            provider_reference=provider_reference,
            outcome="SUCCEEDED",
            provider_key=self.provider_key,
            reference_kind="subscription",
        )

    def cancel_subscription(
        self,
        *,
        provider_reference: str,
        idempotency_reference: str,
    ) -> AdapterResult:
        if not isinstance(provider_reference, str) or not provider_reference.startswith("sub_") or not _PROVIDER_ID.fullmatch(provider_reference):
            raise DefinitiveProviderFailure
        parsed = self._request(
            "POST",
            f"/v1/subscriptions/{provider_reference}/cancel",
            {"cancel_at_cycle_end": 1, "notes": {"command_ref": self._owner_digest(idempotency_reference)}},
        )
        returned = parsed.get("id", provider_reference)
        if not isinstance(returned, str) or returned != provider_reference:
            raise AmbiguousProviderFailure
        return AdapterResult(
            provider_reference=provider_reference,
            outcome="SUCCEEDED",
            provider_key=self.provider_key,
            reference_kind="subscription",
        )

    def lookup(self, *, provider_reference: str) -> AdapterResult:
        if not isinstance(provider_reference, str) or not provider_reference.startswith("sub_") or not _PROVIDER_ID.fullmatch(provider_reference):
            raise DefinitiveProviderFailure
        parsed = self._request("GET", f"/v1/subscriptions/{provider_reference}", {})
        returned = parsed.get("id")
        if not isinstance(returned, str) or returned != provider_reference:
            raise AmbiguousProviderFailure
        # Provider state is intentionally not converted to entitlement here.
        # A signed webhook with a captured payment or an explicit reconciliation
        # decision must still advance the local immutable ledger.
        return AdapterResult(
            provider_reference=provider_reference,
            outcome="UNKNOWN",
            reason_code="PROVIDER_STATE_REQUIRES_WEBHOOK_RECONCILIATION",
            provider_key=self.provider_key,
            reference_kind="subscription",
        )

    def retrieve_payment(self, *, payment_id: str) -> RazorpayPaymentSnapshot:
        """Retrieve only bounded, allowlisted payment facts for reconciliation.

        This method never changes local entitlement and deliberately does not
        expose the raw provider response.  A signed webhook remains the only
        path that applies financial effects.
        """
        if not isinstance(payment_id, str) or not re.fullmatch(r"^pay_[A-Za-z0-9]+$", payment_id):
            raise DefinitiveProviderFailure
        parsed = self._request("GET", f"/v1/payments/{payment_id}", {})
        returned = parsed.get("id")
        amount = parsed.get("amount")
        currency = parsed.get("currency")
        status = parsed.get("status")
        subscription_id = parsed.get("subscription_id")
        if (
            returned != payment_id
            or isinstance(amount, bool)
            or not isinstance(amount, int)
            or amount <= 0
            or currency != "INR"
            or not isinstance(status, str)
            or len(status) > 32
            or (subscription_id is not None and (not isinstance(subscription_id, str) or not re.fullmatch(r"^sub_[A-Za-z0-9]+$", subscription_id)))
        ):
            raise AmbiguousProviderFailure
        return RazorpayPaymentSnapshot(
            payment_id=payment_id,
            subscription_id=subscription_id,
            amount_minor=amount,
            currency=currency,
            status=status,
        )
