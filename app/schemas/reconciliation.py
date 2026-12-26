from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


ReconciliationAction = Literal[
    "ACKNOWLEDGE",
    "MARK_REVIEWED",
    "KEEP_RECONCILIATION_REQUIRED",
    "REJECT_EVIDENCE",
]


class ReconciliationItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    payment_event_id: int = Field(ge=1)
    subscription_public_id: str
    event_kind: str = Field(max_length=28)
    processing_state: str = Field(max_length=28)
    processing_version: int = Field(ge=1)
    reason_code: str | None = Field(default=None, max_length=80)
    amount_minor: int | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, max_length=3)
    occurred_at: datetime
    received_at: datetime


class ReconciliationListRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ReconciliationItem]
    next_cursor: str | None = None


class ReconciliationActionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action_code: ReconciliationAction
    reason_code: str = Field(min_length=2, max_length=48, pattern=r"^[A-Z][A-Z0-9_]{1,47}$")
    expected_processing_state: str = Field(min_length=1, max_length=28)
    expected_processing_version: int = Field(ge=1)
    idempotency_key: str = Field(
        min_length=8,
        max_length=120,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,119}$",
    )


class ReconciliationActionRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    command_public_id: str
    action_code: ReconciliationAction
    command_state: Literal["PENDING", "APPLIED", "REJECTED", "RECONCILIATION_REQUIRED"]
    payment_event_id: int = Field(ge=1)
    processing_state: str = Field(max_length=28)
    processing_version: int = Field(ge=1)
    replayed: bool = False
