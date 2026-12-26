from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class EmployerJobDraftContent(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    location: str = Field(min_length=1, max_length=255)
    description: str = Field(min_length=1, max_length=50_000)
    department: str | None = Field(default=None, max_length=255)
    employment_type: str | None = Field(default=None, max_length=100)
    application_url: str | None = Field(default=None, max_length=500)
    catalog_occupation_key: str | None = Field(default=None, max_length=180)
    catalog_source_key: str | None = Field(default=None, max_length=40)
    catalog_source_version: str | None = Field(default=None, max_length=40)
    required_skill_keys: list[str] = Field(default_factory=list, max_length=32)
    preferred_skill_keys: list[str] = Field(default_factory=list, max_length=32)
    custom_skills: list[str] = Field(default_factory=list, max_length=16)


class EmployerJobDraftSuggestionRequest(BaseModel):
    occupation_key: str = Field(min_length=3, max_length=180)
    required_skill_keys: list[str] = Field(default_factory=list, max_length=32)
    preferred_skill_keys: list[str] = Field(default_factory=list, max_length=32)
    custom_skills: list[str] = Field(default_factory=list, max_length=16)


class EmployerJobDraftSuggestion(EmployerJobDraftContent):
    """Deterministic, editable server suggestion; it never publishes a job."""

    suggested_required_skill_keys: list[str] = Field(default_factory=list)
    suggested_preferred_skill_keys: list[str] = Field(default_factory=list)
    suggested_required_skill_labels: list[str] = Field(default_factory=list)
    suggested_preferred_skill_labels: list[str] = Field(default_factory=list)


class EmployerJobPublish(BaseModel):
    expected_draft_version: int = Field(ge=1)
    idempotency_key: str = Field(min_length=8, max_length=100)


class EmployerJobPublicationUpdate(EmployerJobPublish):
    expected_state_version: int = Field(ge=1)


class EmployerJobPublicationTransition(BaseModel):
    expected_draft_version: int = Field(ge=1)
    expected_state_version: int = Field(ge=1)
    idempotency_key: str = Field(min_length=8, max_length=100)
    reason_code: str = Field(min_length=2, max_length=80)


class EmployerJobDraftCreate(EmployerJobDraftContent):
    idempotency_key: str = Field(min_length=8, max_length=100)


class EmployerJobDraftUpdate(EmployerJobDraftContent):
    expected_version: int = Field(ge=1)
    idempotency_key: str = Field(min_length=8, max_length=100)


class EmployerJobDraftView(EmployerJobDraftContent):
    public_id: UUID
    version: int
    content_hash: str
    created_by_user_id: int
    revision_created_by_user_id: int
    created_at: datetime
    updated_at: datetime


class EmployerJobDraftRevisionView(EmployerJobDraftContent):
    version: int
    content_hash: str
    created_by_user_id: int
    created_at: datetime


class EmployerJobPublicationView(BaseModel):
    public_id: UUID
    draft_public_id: UUID
    job_id: int
    draft_version: int
    state: str
    state_version: int
    published_at: datetime
    updated_at: datetime
    title: str
    location: str
    description: str
    department: str | None
    employment_type: str | None
    application_url: str


class CandidateJobSubmissionCreate(BaseModel):
    publication_id: UUID
    consent_policy_version: str = Field(min_length=3, max_length=40)
    consent_scopes: list[str] = Field(min_length=2, max_length=2)
    material_kind: str = Field(min_length=10, max_length=24)
    resume_history_id: int | None = Field(default=None, ge=1)
    candidate_application_id: int | None = Field(default=None, ge=1)
    idempotency_key: str = Field(min_length=8, max_length=100)


class CandidateJobSubmissionWithdraw(BaseModel):
    expected_state_version: int = Field(ge=1)
    idempotency_key: str = Field(min_length=8, max_length=100)


class CandidateJobSubmissionReceipt(BaseModel):
    public_id: UUID
    job_id: int
    state: str
    state_version: int
    consent_policy_version: str
    consent_scopes: list[str]
    material_kind: str
    consented_at: datetime
    withdrawn_at: datetime | None
    disclosure_available: bool


class RecruitmentStageHistoryView(BaseModel):
    stage: str
    occurred_at: datetime


class CandidateRecruitmentStatusView(BaseModel):
    submission_public_id: UUID
    job_title: str
    submission_state: str
    withdrawn_at: datetime | None
    stage: str
    stage_version: int
    interview_at: datetime | None
    interview_url: str | None
    history: list[RecruitmentStageHistoryView]


class EmployerApplicantView(BaseModel):
    submission_public_id: UUID
    job_id: int
    job_title: str
    candidate_display_name: str
    contact_email: str | None
    submitted_at: datetime
    submission_state: str
    stage: str
    stage_version: int
    interview_at: datetime | None
    interview_url: str | None
    resume_available: bool
    history: list[RecruitmentStageHistoryView]


class EmployerApplicantPage(BaseModel):
    items: list[EmployerApplicantView]
    next_after_case_id: int | None = None


class EmployerRecruitmentTransition(BaseModel):
    expected_stage: str = Field(min_length=5, max_length=24)
    expected_state_version: int = Field(ge=1)
    target_stage: str = Field(min_length=5, max_length=24)
    interview_at: datetime | None = None
    interview_url: str | None = Field(default=None, max_length=1000)
    idempotency_key: str = Field(min_length=8, max_length=100)


class EmployerRecruitmentTransitionView(BaseModel):
    stage: str
    stage_version: int
    created: bool
