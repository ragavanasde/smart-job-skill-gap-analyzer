from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class SubscriptionPlanRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    public_id: UUID
    audience: Literal["CANDIDATE", "EMPLOYER"]
    tier: Literal["FREE", "PREMIUM"]
    interval: Literal["MONTH", "YEAR"]
    currency: Literal["INR"]
    amount_minor: int = Field(ge=0)
    version: int = Field(ge=1)
    feature_keys: list[str]
    active: bool


class SubscriptionEntitlementRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    audience: Literal["CANDIDATE", "EMPLOYER"]
    tier: Literal["FREE", "PREMIUM"]
    state: Literal["FREE_BASELINE", "ACTIVE", "PAST_DUE", "CANCEL_AT_PERIOD_END", "EXPIRED", "REVOKED", "RECONCILIATION_REQUIRED"]
    features: list[str]
    period_start: datetime | None = None
    period_end: datetime | None = None
    cancel_at_period_end: bool = False
    # Read-only command context.  These values are server-derived and are
    # intentionally absent for the free baseline; clients never use them as
    # authorization or ownership proof.
    subscription_public_id: UUID | None = None
    state_version: int | None = Field(default=None, ge=1)


class OrganizationSubscriptionRead(SubscriptionEntitlementRead):
    organization_public_id: UUID


class SubscriptionCheckoutCreate(BaseModel):
    """Client may select only a server-owned plan identity and command key."""

    model_config = ConfigDict(extra="forbid")

    plan_public_id: UUID
    idempotency_key: str = Field(
        min_length=8,
        max_length=120,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,119}$",
    )
    expected_version: int | None = Field(default=None, ge=1)


class RazorpayCheckoutVerificationCreate(BaseModel):
    """Server-bound Standard Checkout callback; never an entitlement grant."""

    model_config = ConfigDict(extra="forbid")

    razorpay_payment_id: str = Field(min_length=1, max_length=180, pattern=r"^pay_[A-Za-z0-9]+$")
    razorpay_subscription_id: str = Field(min_length=1, max_length=180, pattern=r"^sub_[A-Za-z0-9]+$")
    razorpay_signature: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-fA-F]{64}$")


class RazorpayCheckoutVerificationRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verified: bool = True
    awaiting_capture: bool = True
    message: Literal["Authorization verified; premium remains unavailable until capture webhook"]


class SubscriptionCancellationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_state_version: int = Field(ge=1)
    idempotency_key: str = Field(
        min_length=8,
        max_length=120,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,119}$",
    )


class SubscriptionReconciliationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idempotency_key: str = Field(
        min_length=8,
        max_length=120,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,119}$",
    )


class SubscriptionCommandRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    command_public_id: UUID
    operation: Literal["CHECKOUT", "CANCEL"]
    command_state: Literal["CREATED", "PROVIDER_REQUESTED", "SUCCEEDED", "FAILED", "UNKNOWN"]
    subscription_public_id: UUID
    subscription_state: Literal[
        "PENDING",
        "ACTIVE",
        "PAST_DUE",
        "CANCEL_AT_PERIOD_END",
        "EXPIRED",
        "REVOKED",
        "RECONCILIATION_REQUIRED",
    ]
    subscription_state_version: int = Field(ge=1)
    provider_reference: str | None = Field(default=None, max_length=180)
    replayed: bool = False


class PaymentWebhookReceipt(BaseModel):
    """Sanitized webhook result; provider payloads and secrets never echo."""

    model_config = ConfigDict(extra="forbid")

    accepted: bool = True
    processing_state: Literal[
        "APPLIED",
        "NOOP_STALE",
        "RECONCILIATION_REQUIRED",
        "REJECTED",
    ]
    replayed: bool = False
    event_recorded: bool = False
    subscription_state: Literal[
        "PENDING",
        "ACTIVE",
        "PAST_DUE",
        "CANCEL_AT_PERIOD_END",
        "EXPIRED",
        "REVOKED",
        "RECONCILIATION_REQUIRED",
    ] | None = None
    reason_code: str | None = Field(default=None, max_length=80)
