from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


CredentialKind = Literal[
    "COURSE_CERTIFICATE",
    "PROFESSIONAL_CERTIFICATION",
    "PRACTICAL_PROJECT",
    "ACADEMIC_CREDENTIAL",
]


class CredentialFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    credential_kind: CredentialKind
    title: str = Field(min_length=1, max_length=200)
    issuer: str = Field(min_length=1, max_length=200)
    skill_keys: list[str] = Field(default_factory=list, max_length=20)
    learning_resource_id: int | None = Field(default=None, ge=1)
    evidence_url: str | None = Field(default=None, max_length=500)
    earned_at: date | None = None
    expires_at: date | None = None


class CredentialCreate(CredentialFields):
    idempotency_key: str = Field(min_length=8, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,119}$")


class CredentialCorrection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    idempotency_key: str = Field(min_length=8, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,119}$")
    title: str | None = Field(default=None, min_length=1, max_length=200)
    issuer: str | None = Field(default=None, min_length=1, max_length=200)
    skill_keys: list[str] | None = Field(default=None, max_length=20)
    learning_resource_id: int | None = Field(default=None, ge=1)
    evidence_url: str | None = Field(default=None, max_length=500)
    earned_at: date | None = None
    expires_at: date | None = None


class CredentialReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    idempotency_key: str = Field(min_length=8, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,119}$")
    evidence_scope: list[Literal["ISSUER_PAGE", "CERTIFICATE_METADATA", "CANDIDATE_ATTESTATION"]] = Field(
        min_length=1, max_length=3
    )


class CredentialWithdrawalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    idempotency_key: str = Field(min_length=8, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,119}$")


class CredentialResubmission(CredentialFields):
    idempotency_key: str = Field(min_length=8, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,119}$")


class CredentialReviewDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    idempotency_key: str = Field(min_length=8, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,119}$")
    decision: Literal["VERIFIED_MANUAL", "REJECTED"]
    reason_code: str = Field(min_length=2, max_length=40, pattern=r"^[A-Z][A-Z0-9_:-]{1,39}$")


class CredentialLifecycleDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    idempotency_key: str = Field(min_length=8, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,119}$")
    decision: Literal["EXPIRED", "REVOKED"]
    reason_code: str = Field(min_length=2, max_length=40, pattern=r"^[A-Z][A-Z0-9_:-]{1,39}$")
