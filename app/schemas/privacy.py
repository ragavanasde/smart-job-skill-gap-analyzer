from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class PrivacyRequestCreate(BaseModel):
    request_kind: Literal["EXPORT", "DELETE_ACCOUNT"]
    idempotency_key: str = Field(min_length=8, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,119}$")
    expected_version: int | None = Field(default=None, ge=1)


class PrivacyRequestRead(BaseModel):
    public_id: UUID
    request_kind: str
    state: str
    state_version: int
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None
    artifact_public_id: UUID | None = None
    artifact_state: str | None = None
    artifact_expires_at: datetime | None = None
    receipt_digest: str | None = None


class PrivacyReceiptRead(BaseModel):
    public_id: UUID
    request_kind: str
    state: str
    state_version: int
    receipt_version: int | None = None
    receipt_digest: str | None = None
    disposition_complete: bool
