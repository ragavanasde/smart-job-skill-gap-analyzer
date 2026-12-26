from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class OrganizationCreate(BaseModel):
    legal_name: str = Field(min_length=1, max_length=200)
    display_name: str = Field(min_length=1, max_length=200)
    jurisdiction: str = Field(min_length=2, max_length=2)
    entity_type: str = Field(min_length=2, max_length=50)
    identifier_type: str = Field(min_length=2, max_length=40)
    identifier_value: str = Field(min_length=2, max_length=100)
    masked_identifier: str = Field(min_length=1, max_length=100)


class OrganizationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    public_id: UUID
    display_name: str
    lifecycle_status: str
    verification_status: str
    role: str


class OrganizationInvitationCreate(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    role: str


class OrganizationInvitationIssued(BaseModel):
    expires_at: datetime


class OrganizationInvitationAccept(BaseModel):
    invitation_token: str = Field(min_length=32, max_length=256)


class OrganizationMembershipUpdate(BaseModel):
    role: str
    status: str


class OrganizationMembershipView(BaseModel):
    id: int
    user_id: int
    role: str
    status: str
    joined_at: datetime


class OrganizationMembershipCount(BaseModel):
    count: int


class OrganizationVerificationTransition(BaseModel):
    expected_status: str = Field(min_length=3, max_length=20)
    reason_code: str = Field(min_length=2, max_length=80)


class OrganizationLifecycleRequest(BaseModel):
    requested_status: str = Field(min_length=5, max_length=20)
    reason_code: str = Field(min_length=2, max_length=80)


class OrganizationLifecycleTransition(BaseModel):
    expected_status: str = Field(min_length=5, max_length=20)
    reason_code: str = Field(min_length=2, max_length=80)


class OrganizationStateView(BaseModel):
    public_id: UUID
    lifecycle_status: str
    verification_status: str


class OrganizationClosureRequest(BaseModel):
    """Owner-bound closure command using opaque server-issued version tokens."""

    idempotency_key: str = Field(
        min_length=8,
        max_length=120,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,119}$",
    )
    expected_organization_version: str = Field(min_length=64, max_length=64)
    expected_membership_version: str = Field(min_length=64, max_length=64)
    reason_code: str = Field(min_length=2, max_length=80)


class OrganizationClosureRead(BaseModel):
    public_id: UUID
    request_kind: str
    state: str
    state_version: int
    lifecycle_status: str
    financial_reconciliation_required: bool
    organization_version: str
    membership_version: str
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None


class OrganizationClosureStateRead(BaseModel):
    public_id: UUID
    lifecycle_status: str
    role: str
    can_request: bool
    organization_version: str
    membership_version: str
    active_request_state: str | None = None
