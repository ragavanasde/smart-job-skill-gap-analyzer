from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class NotificationRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    public_id: UUID
    notification_kind: str = Field(max_length=32)
    template_code: str = Field(max_length=48)
    parameters: dict
    state: str
    created_at: datetime
    expires_at: datetime | None = None


class NotificationListRead(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[NotificationRead]
    next_cursor: str | None = None
