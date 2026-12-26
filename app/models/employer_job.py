from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


class EmployerJobDraft(Base):
    __tablename__ = "employer_job_drafts"
    __table_args__ = (
        UniqueConstraint("public_id", name="uq_employer_job_drafts_public_id"),
        UniqueConstraint(
            "organization_id", "id", name="uq_employer_job_drafts_org_id"
        ),
        CheckConstraint(
            "current_version >= 1", name="ck_r101_employer_job_drafts_version"
        ),
        CheckConstraint(
            "updated_at >= created_at", name="ck_r101_employer_job_drafts_time"
        ),
        Index("ix_employer_job_drafts_org_updated", "organization_id", "updated_at"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    public_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), nullable=False, default=uuid4
    )
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    created_by_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    current_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )

    organization: Mapped["Organization"] = relationship(back_populates="job_drafts")
    revisions: Mapped[list["EmployerJobDraftRevision"]] = relationship(
        back_populates="draft", passive_deletes=True
    )
    idempotency_records: Mapped[list["EmployerJobDraftIdempotency"]] = relationship(
        back_populates="draft", passive_deletes=True
    )


class EmployerJobDraftRevision(Base):
    __tablename__ = "employer_job_draft_revisions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "draft_id"],
            ["employer_job_drafts.organization_id", "employer_job_drafts.id"],
            name="fk_employer_job_draft_revisions_draft",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "draft_id",
            "version_number",
            name="uq_employer_job_draft_revisions_version",
        ),
        UniqueConstraint(
            "organization_id",
            "id",
            name="uq_employer_job_draft_revisions_org_id",
        ),
        UniqueConstraint(
            "organization_id",
            "draft_id",
            "id",
            name="uq_r102_draft_revisions_tenant_draft_id",
        ),
        CheckConstraint(
            "version_number >= 1",
            name="ck_r101_employer_job_draft_revisions_version",
        ),
        CheckConstraint(
            "content_hash ~ '^[0-9a-f]{64}$'",
            name="ck_r101_employer_job_draft_revisions_hash",
        ).ddl_if(dialect="postgresql"),
        CheckConstraint(
            "jsonb_typeof(snapshot) = 'object' AND "
            "octet_length(snapshot::text) <= 131072",
            name="ck_r101_employer_job_draft_revisions_snapshot",
        ).ddl_if(dialect="postgresql"),
        Index(
            "ix_employer_job_draft_revisions_draft_created",
            "draft_id",
            "created_at",
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    organization_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    draft_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    snapshot: Mapped[dict] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False
    )
    created_by_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )

    draft: Mapped[EmployerJobDraft] = relationship(back_populates="revisions")


class EmployerJobPublication(Base):
    __tablename__ = "employer_job_publications"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "draft_id"],
            ["employer_job_drafts.organization_id", "employer_job_drafts.id"],
            name="fk_r102_publications_draft",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "draft_id", "current_revision_id"],
            [
                "employer_job_draft_revisions.organization_id",
                "employer_job_draft_revisions.draft_id",
                "employer_job_draft_revisions.id",
            ],
            name="fk_r102_publications_revision",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("public_id", name="uq_r102_publications_public_id"),
        UniqueConstraint("job_id", name="uq_r102_publications_job"),
        UniqueConstraint(
            "organization_id", "draft_id", name="uq_r102_publications_org_draft"
        ),
        UniqueConstraint(
            "organization_id", "id", name="uq_r102_publications_org_id"
        ),
        UniqueConstraint(
            "organization_id",
            "id",
            "draft_id",
            "job_id",
            name="uq_r102_publications_event_identity",
        ),
        CheckConstraint(
            "lifecycle_status IN ('PUBLISHED', 'CLOSED', 'ELIGIBILITY_WITHHELD')",
            name="ck_r102_publications_status",
        ),
        CheckConstraint(
            "state_version >= 1", name="ck_r102_publications_version"
        ),
        CheckConstraint(
            "updated_at >= created_at AND published_at >= created_at AND "
            "eligibility_verified_at <= updated_at AND "
            "(closed_at IS NULL OR closed_at >= published_at) AND "
            "(eligibility_withheld_at IS NULL OR "
            "eligibility_withheld_at >= published_at)",
            name="ck_r102_publications_time",
        ),
        CheckConstraint(
            "(lifecycle_status = 'PUBLISHED' AND closed_at IS NULL AND "
            "eligibility_withheld_at IS NULL) OR "
            "(lifecycle_status = 'CLOSED' AND closed_at IS NOT NULL AND "
            "eligibility_withheld_at IS NULL) OR "
            "(lifecycle_status = 'ELIGIBILITY_WITHHELD' AND closed_at IS NULL AND "
            "eligibility_withheld_at IS NOT NULL)",
            name="ck_r102_publications_state_time",
        ),
        Index(
            "ix_r102_publications_org_status",
            "organization_id",
            "lifecycle_status",
            "id",
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    public_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), nullable=False, default=uuid4
    )
    organization_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    draft_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    job_id: Mapped[int] = mapped_column(
        ForeignKey("jobs.id", ondelete="RESTRICT"), nullable=False
    )
    current_revision_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    lifecycle_status: Mapped[str] = mapped_column(String(32), nullable=False)
    state_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    eligibility_verified_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    created_by_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    updated_by_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    eligibility_withheld_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class EmployerJobPublicationEvent(Base):
    __tablename__ = "employer_job_publication_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "publication_id", "draft_id", "job_id"],
            [
                "employer_job_publications.organization_id",
                "employer_job_publications.id",
                "employer_job_publications.draft_id",
                "employer_job_publications.job_id",
            ],
            name="fk_r102_events_publication",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "draft_id", "revision_id"],
            [
                "employer_job_draft_revisions.organization_id",
                "employer_job_draft_revisions.draft_id",
                "employer_job_draft_revisions.id",
            ],
            name="fk_r102_events_revision",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "publication_id", "to_version", name="uq_r102_events_version"
        ),
        CheckConstraint(
            "event_type IN ('PUBLISHED', 'CONTENT_UPDATED', 'CLOSED', "
            "'ELIGIBILITY_WITHHELD', 'REACTIVATED')",
            name="ck_r102_events_type",
        ),
        CheckConstraint(
            "to_status IN ('PUBLISHED', 'CLOSED', 'ELIGIBILITY_WITHHELD') AND "
            "(from_status IS NULL OR from_status IN "
            "('PUBLISHED', 'CLOSED', 'ELIGIBILITY_WITHHELD'))",
            name="ck_r102_events_status",
        ),
        CheckConstraint(
            "(from_version IS NULL AND to_version = 1 AND from_status IS NULL "
            "AND event_type = 'PUBLISHED') OR "
            "(from_version IS NOT NULL AND from_version >= 1 AND "
            "to_version = from_version + 1 AND from_status IS NOT NULL)",
            name="ck_r102_events_version",
        ),
        CheckConstraint(
            "reason_code IS NULL OR (reason_code = btrim(reason_code) AND "
            "reason_code ~ '^[A-Z][A-Z0-9_]{1,79}$')",
            name="ck_r102_events_reason",
        ).ddl_if(dialect="postgresql"),
        CheckConstraint(
            "payload_hash ~ '^[0-9a-f]{64}$'",
            name="ck_r102_events_hash",
        ).ddl_if(dialect="postgresql"),
        Index("ix_r102_publication_events_time", "publication_id", "occurred_at"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    organization_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    publication_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    draft_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    job_id: Mapped[int] = mapped_column(
        ForeignKey("jobs.id", ondelete="RESTRICT"), nullable=False
    )
    revision_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    actor_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT")
    )
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(32))
    to_status: Mapped[str] = mapped_column(String(32), nullable=False)
    from_version: Mapped[int | None] = mapped_column(Integer)
    to_version: Mapped[int] = mapped_column(Integer, nullable=False)
    reason_code: Mapped[str | None] = mapped_column(String(80))
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class EmployerJobPublicationIdempotency(Base):
    __tablename__ = "employer_job_publication_idempotency"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "publication_id"],
            ["employer_job_publications.organization_id", "employer_job_publications.id"],
            name="fk_r102_idempotency_publication",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "organization_id",
            "actor_user_id",
            "operation",
            "idempotency_key",
            name="uq_r102_idempotency_key",
        ),
        CheckConstraint(
            "operation IN ('PUBLISH', 'CONTENT_UPDATE', 'CLOSE', 'REACTIVATE')",
            name="ck_r102_idempotency_operation",
        ),
        CheckConstraint(
            "idempotency_key = btrim(idempotency_key) AND "
            "idempotency_key ~ '^[A-Za-z0-9][A-Za-z0-9._:-]{7,99}$'",
            name="ck_r102_idempotency_key",
        ).ddl_if(dialect="postgresql"),
        CheckConstraint(
            "payload_hash ~ '^[0-9a-f]{64}$'",
            name="ck_r102_idempotency_hash",
        ).ddl_if(dialect="postgresql"),
        CheckConstraint(
            "result_state_version >= 1", name="ck_r102_idempotency_version"
        ),
        Index(
            "ix_r102_publication_idempotency_publication",
            "publication_id",
            "created_at",
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    organization_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    actor_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    operation: Mapped[str] = mapped_column(String(20), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(100), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    publication_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    result_state_version: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class EmployerJobSubmission(Base):
    __tablename__ = "employer_job_submissions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "publication_id", "draft_id", "job_id"],
            [
                "employer_job_publications.organization_id",
                "employer_job_publications.id",
                "employer_job_publications.draft_id",
                "employer_job_publications.job_id",
            ],
            name="fk_r103_submissions_publication",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("public_id", name="uq_r103_submissions_public_id"),
        UniqueConstraint(
            "organization_id",
            "publication_id",
            "candidate_user_id",
            name="uq_r103_submissions_identity",
        ),
        UniqueConstraint(
            "organization_id",
            "job_id",
            "candidate_user_id",
            name="uq_r103_submissions_job_candidate",
        ),
        UniqueConstraint(
            "organization_id",
            "id",
            "candidate_user_id",
            name="uq_r103_submissions_org_id_candidate",
        ),
        UniqueConstraint(
            "organization_id",
            "id",
            "publication_id",
            "job_id",
            "candidate_user_id",
            name="uq_r103_submissions_event_identity",
        ),
        CheckConstraint(
            "status IN ('ACTIVE', 'WITHDRAWN')",
            name="ck_r103_submissions_status",
        ),
        CheckConstraint(
            "state_version >= 1", name="ck_r103_submissions_version"
        ),
        CheckConstraint(
            "material_kind IN ('SELECTED_RESUME', 'BOUNDED_PROFILE')",
            name="ck_r103_submissions_material_kind",
        ),
        Index(
            "ix_r103_submissions_candidate_time",
            "candidate_user_id",
            "created_at",
        ),
        Index(
            "ix_r103_submissions_org_status", "organization_id", "status", "id"
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    public_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), nullable=False, default=uuid4
    )
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    publication_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    draft_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    job_id: Mapped[int] = mapped_column(
        ForeignKey("jobs.id", ondelete="RESTRICT"), nullable=False
    )
    candidate_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    state_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    consent_policy_version: Mapped[str] = mapped_column(String(40), nullable=False)
    consent_scopes: Mapped[list[str]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False
    )
    material_kind: Mapped[str] = mapped_column(String(24), nullable=False)
    selected_resume_history_id_at_consent: Mapped[int | None] = mapped_column(
        Integer
    )
    material_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    candidate_application_id_at_consent: Mapped[int | None] = mapped_column(Integer)
    consented_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class EmployerJobSubmissionDisclosure(Base):
    __tablename__ = "employer_job_submission_disclosures"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "submission_id", "candidate_user_id"],
            [
                "employer_job_submissions.organization_id",
                "employer_job_submissions.id",
                "employer_job_submissions.candidate_user_id",
            ],
            name="fk_r103_disclosures_submission",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["resume_history_id", "candidate_user_id", "resume_content_hash"],
            ["resume_history.id", "resume_history.user_id", "resume_history.content_hash"],
            name="fk_r103_disclosures_resume",
            ondelete="CASCADE",
        ),
        UniqueConstraint(
            "submission_id", name="uq_r103_disclosures_submission"
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    organization_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    submission_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    candidate_user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    disclosure_payload: Mapped[dict] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False
    )
    material_kind: Mapped[str] = mapped_column(String(24), nullable=False)
    resume_history_id: Mapped[int | None] = mapped_column(Integer)
    resume_content_hash: Mapped[str | None] = mapped_column(String(64))
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class EmployerJobSubmissionEvent(Base):
    __tablename__ = "employer_job_submission_events"
    __table_args__ = (
        ForeignKeyConstraint(
            [
                "organization_id",
                "submission_id",
                "publication_id",
                "job_id",
                "candidate_user_id",
            ],
            [
                "employer_job_submissions.organization_id",
                "employer_job_submissions.id",
                "employer_job_submissions.publication_id",
                "employer_job_submissions.job_id",
                "employer_job_submissions.candidate_user_id",
            ],
            name="fk_r103_events_submission",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "submission_id", "to_version", name="uq_r103_events_version"
        ),
        Index(
            "ix_r103_events_submission_time", "submission_id", "occurred_at"
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    organization_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    submission_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    publication_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    job_id: Mapped[int] = mapped_column(Integer, nullable=False)
    candidate_user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    actor_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(20), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(20))
    to_status: Mapped[str] = mapped_column(String(20), nullable=False)
    from_version: Mapped[int | None] = mapped_column(Integer)
    to_version: Mapped[int] = mapped_column(Integer, nullable=False)
    consent_policy_version: Mapped[str] = mapped_column(String(40), nullable=False)
    consent_scopes: Mapped[list[str]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False
    )
    material_kind: Mapped[str] = mapped_column(String(24), nullable=False)
    selected_resume_history_id_at_consent: Mapped[int | None] = mapped_column(
        Integer
    )
    material_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    candidate_application_id_at_consent: Mapped[int | None] = mapped_column(Integer)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class EmployerJobSubmissionIdempotency(Base):
    __tablename__ = "employer_job_submission_idempotency"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "submission_id", "candidate_user_id"],
            [
                "employer_job_submissions.organization_id",
                "employer_job_submissions.id",
                "employer_job_submissions.candidate_user_id",
            ],
            name="fk_r103_idempotency_submission",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "organization_id",
            "candidate_user_id",
            "operation",
            "idempotency_key",
            name="uq_r103_idempotency_key",
        ),
        Index(
            "ix_r103_idempotency_submission", "submission_id", "created_at"
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    organization_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    candidate_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    operation: Mapped[str] = mapped_column(String(20), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(100), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    submission_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    result_state_version: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class EmployerRecruitmentCase(Base):
    __tablename__ = "employer_recruitment_cases"
    __table_args__ = (
        ForeignKeyConstraint(
            [
                "organization_id",
                "submission_id",
                "publication_id",
                "job_id",
                "candidate_user_id",
            ],
            [
                "employer_job_submissions.organization_id",
                "employer_job_submissions.id",
                "employer_job_submissions.publication_id",
                "employer_job_submissions.job_id",
                "employer_job_submissions.candidate_user_id",
            ],
            name="fk_r104_cases_submission",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("public_id", name="uq_r104_cases_public_id"),
        UniqueConstraint("submission_id", name="uq_r104_cases_submission"),
        UniqueConstraint("organization_id", "id", name="uq_r104_cases_org_id"),
        UniqueConstraint(
            "organization_id",
            "id",
            "submission_id",
            name="uq_r104_cases_org_id_submission",
        ),
        UniqueConstraint(
            "organization_id",
            "id",
            "submission_id",
            "publication_id",
            "job_id",
            "candidate_user_id",
            name="uq_r104_cases_event_identity",
        ),
        CheckConstraint(
            "current_stage IN ('SUBMITTED', 'UNDER_REVIEW', 'SHORTLISTED', "
            "'INTERVIEW', 'OFFER', 'HIRED', 'REJECTED')",
            name="ck_r104_cases_stage",
        ),
        CheckConstraint("state_version >= 1", name="ck_r104_cases_version"),
        CheckConstraint(
            "(interview_at IS NULL AND interview_url IS NULL AND "
            "interview_url_digest IS NULL AND "
            "interview_eligibility_verified_at IS NULL AND "
            "interview_publication_state_version IS NULL) OR "
            "(current_stage = 'INTERVIEW' AND interview_at IS NOT NULL AND "
            "interview_eligibility_verified_at IS NOT NULL AND "
            "interview_publication_state_version >= 1 AND "
            "((interview_url IS NULL AND interview_url_digest IS NULL) OR "
            "(interview_url IS NOT NULL AND "
            "interview_url_digest ~ '^[0-9a-f]{64}$')))",
            name="ck_r104_cases_interview",
        ).ddl_if(dialect="postgresql"),
        CheckConstraint(
            "updated_at >= created_at AND (frozen_at IS NULL OR "
            "(frozen_at >= created_at AND updated_at = frozen_at AND "
            "interview_at IS NULL AND interview_url IS NULL AND "
            "interview_url_digest IS NULL AND "
            "interview_eligibility_verified_at IS NULL AND "
            "interview_publication_state_version IS NULL))",
            name="ck_r104_cases_time",
        ),
        Index(
            "ix_r104_cases_org_stage", "organization_id", "current_stage", "id"
        ),
        Index(
            "ix_r104_cases_candidate_time", "candidate_user_id", "created_at"
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    public_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    organization_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    submission_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    publication_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    job_id: Mapped[int] = mapped_column(Integer, nullable=False)
    candidate_user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    current_stage: Mapped[str] = mapped_column(String(24), nullable=False)
    state_version: Mapped[int] = mapped_column(Integer, nullable=False)
    interview_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    interview_url: Mapped[str | None] = mapped_column(String(1000))
    interview_url_digest: Mapped[str | None] = mapped_column(String(64))
    interview_eligibility_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    interview_publication_state_version: Mapped[int | None] = mapped_column(Integer)
    frozen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class EmployerRecruitmentEvent(Base):
    __tablename__ = "employer_recruitment_events"
    __table_args__ = (
        ForeignKeyConstraint(
            [
                "organization_id",
                "case_id",
                "submission_id",
                "publication_id",
                "job_id",
                "candidate_user_id",
            ],
            [
                "employer_recruitment_cases.organization_id",
                "employer_recruitment_cases.id",
                "employer_recruitment_cases.submission_id",
                "employer_recruitment_cases.publication_id",
                "employer_recruitment_cases.job_id",
                "employer_recruitment_cases.candidate_user_id",
            ],
            name="fk_r104_events_case",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "actor_membership_id", "actor_user_id"],
            [
                "organization_memberships.organization_id",
                "organization_memberships.id",
                "organization_memberships.user_id",
            ],
            name="fk_r104_events_actor_membership",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("case_id", "to_version", name="uq_r104_events_version"),
        CheckConstraint(
            "event_type IN ('SUBMITTED', 'STAGE_CHANGED', "
            "'INTERVIEW_UPDATED', 'DISCLOSURE_REVOKED')",
            name="ck_r104_events_type",
        ),
        CheckConstraint(
            "to_stage IN ('SUBMITTED', 'UNDER_REVIEW', 'SHORTLISTED', "
            "'INTERVIEW', 'OFFER', 'HIRED', 'REJECTED') AND "
            "(from_stage IS NULL OR from_stage IN ('SUBMITTED', "
            "'UNDER_REVIEW', 'SHORTLISTED', 'INTERVIEW', 'OFFER', "
            "'HIRED', 'REJECTED'))",
            name="ck_r104_events_stage",
        ),
        CheckConstraint(
            "(event_type IN ('SUBMITTED', 'DISCLOSURE_REVOKED') AND "
            "actor_kind = 'CANDIDATE' AND actor_membership_id IS NULL AND "
            "actor_user_id = candidate_user_id) OR "
            "(event_type IN ('STAGE_CHANGED', 'INTERVIEW_UPDATED') AND "
            "actor_kind = 'EMPLOYER' AND actor_membership_id IS NOT NULL)",
            name="ck_r104_events_actor",
        ),
        CheckConstraint(
            "(event_type = 'SUBMITTED' AND from_stage IS NULL AND "
            "from_version IS NULL AND to_stage = 'SUBMITTED' AND "
            "to_version = 1) OR (event_type <> 'SUBMITTED' AND "
            "from_stage IS NOT NULL AND from_version >= 1 AND "
            "to_version = from_version + 1)",
            name="ck_r104_events_version",
        ),
        CheckConstraint(
            "payload_hash ~ '^[0-9a-f]{64}$' AND "
            "(from_interview_url_digest IS NULL OR "
            "from_interview_url_digest ~ '^[0-9a-f]{64}$') AND "
            "(to_interview_url_digest IS NULL OR "
            "to_interview_url_digest ~ '^[0-9a-f]{64}$')",
            name="ck_r104_events_hash",
        ).ddl_if(dialect="postgresql"),
        Index("ix_r104_events_case_time", "case_id", "occurred_at"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    organization_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    case_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    submission_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    publication_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    job_id: Mapped[int] = mapped_column(Integer, nullable=False)
    candidate_user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    actor_kind: Mapped[str] = mapped_column(String(20), nullable=False)
    actor_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    actor_membership_id: Mapped[int | None] = mapped_column(BigInteger)
    event_type: Mapped[str] = mapped_column(String(24), nullable=False)
    from_stage: Mapped[str | None] = mapped_column(String(24))
    to_stage: Mapped[str] = mapped_column(String(24), nullable=False)
    from_version: Mapped[int | None] = mapped_column(Integer)
    to_version: Mapped[int] = mapped_column(Integer, nullable=False)
    from_interview_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    to_interview_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    from_interview_url_digest: Mapped[str | None] = mapped_column(String(64))
    to_interview_url_digest: Mapped[str | None] = mapped_column(String(64))
    frozen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class EmployerRecruitmentIdempotency(Base):
    __tablename__ = "employer_recruitment_idempotency"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "actor_membership_id", "actor_user_id"],
            [
                "organization_memberships.organization_id",
                "organization_memberships.id",
                "organization_memberships.user_id",
            ],
            name="fk_r104_idempotency_membership",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "case_id"],
            [
                "employer_recruitment_cases.organization_id",
                "employer_recruitment_cases.id",
            ],
            name="fk_r104_idempotency_case",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "organization_id",
            "actor_user_id",
            "operation",
            "idempotency_key",
            name="uq_r104_idempotency_key",
        ),
        CheckConstraint(
            "operation IN ('TRANSITION', 'SET_INTERVIEW', 'CLEAR_INTERVIEW')",
            name="ck_r104_idempotency_operation",
        ),
        CheckConstraint(
            "idempotency_key = btrim(idempotency_key) AND "
            "idempotency_key ~ '^[A-Za-z0-9][A-Za-z0-9._:-]{7,99}$'",
            name="ck_r104_idempotency_key",
        ).ddl_if(dialect="postgresql"),
        CheckConstraint(
            "payload_hash ~ '^[0-9a-f]{64}$'",
            name="ck_r104_idempotency_hash",
        ).ddl_if(dialect="postgresql"),
        CheckConstraint(
            "result_state_version >= 1", name="ck_r104_idempotency_version"
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    organization_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    actor_user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    actor_membership_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    operation: Mapped[str] = mapped_column(String(24), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(100), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    case_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    result_stage: Mapped[str] = mapped_column(String(24), nullable=False)
    result_state_version: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class EmployerRecruitmentAccessEvent(Base):
    __tablename__ = "employer_recruitment_access_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "case_id", "submission_id"],
            [
                "employer_recruitment_cases.organization_id",
                "employer_recruitment_cases.id",
                "employer_recruitment_cases.submission_id",
            ],
            name="fk_r104_access_case",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["organization_id", "actor_membership_id", "actor_user_id"],
            [
                "organization_memberships.organization_id",
                "organization_memberships.id",
                "organization_memberships.user_id",
            ],
            name="fk_r104_access_membership",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "request_id",
            "case_id",
            "access_kind",
            name="uq_r104_access_request_case",
        ),
        CheckConstraint(
            "access_kind IN ('LIST_SUMMARY', 'DETAIL', 'RESUME')",
            name="ck_r104_access_kind",
        ),
        CheckConstraint(
            "allowlist_version = btrim(allowlist_version) AND "
            "allowlist_version ~ '^[A-Za-z0-9][A-Za-z0-9._-]{2,39}$'",
            name="ck_r104_access_allowlist",
        ).ddl_if(dialect="postgresql"),
        CheckConstraint(
            "field_set_digest ~ '^[0-9a-f]{64}$' AND "
            "disclosure_payload_hash ~ '^[0-9a-f]{64}$'",
            name="ck_r104_access_hashes",
        ).ddl_if(dialect="postgresql"),
        Index("ix_r104_access_org_time", "organization_id", "released_at"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    organization_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    case_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    submission_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    actor_user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    actor_membership_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    access_kind: Mapped[str] = mapped_column(String(24), nullable=False)
    request_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    allowlist_version: Mapped[str] = mapped_column(String(40), nullable=False)
    field_set_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    disclosure_payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    released_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class EmployerJobDraftIdempotency(Base):
    __tablename__ = "employer_job_draft_idempotency"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "draft_id"],
            ["employer_job_drafts.organization_id", "employer_job_drafts.id"],
            name="fk_employer_job_draft_idempotency_draft",
            ondelete="RESTRICT",
        ),
        UniqueConstraint(
            "organization_id",
            "actor_user_id",
            "operation",
            "idempotency_key",
            name="uq_employer_job_draft_idempotency_key",
        ),
        CheckConstraint(
            "operation IN ('CREATE', 'UPDATE')",
            name="ck_r101_employer_job_draft_idempotency_operation",
        ),
        CheckConstraint(
            "idempotency_key = btrim(idempotency_key) AND "
            "idempotency_key ~ '^[A-Za-z0-9][A-Za-z0-9._:-]{7,99}$'",
            name="ck_r101_employer_job_draft_idempotency_key",
        ).ddl_if(dialect="postgresql"),
        CheckConstraint(
            "payload_hash ~ '^[0-9a-f]{64}$'",
            name="ck_r101_employer_job_draft_idempotency_hash",
        ).ddl_if(dialect="postgresql"),
        CheckConstraint(
            "result_version >= 1",
            name="ck_r101_employer_job_draft_idempotency_version",
        ),
        Index(
            "ix_employer_job_draft_idempotency_draft", "draft_id", "created_at"
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    organization_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    actor_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    operation: Mapped[str] = mapped_column(String(20), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(100), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    draft_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    result_version: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )

    draft: Mapped[EmployerJobDraft] = relationship(
        back_populates="idempotency_records"
    )
