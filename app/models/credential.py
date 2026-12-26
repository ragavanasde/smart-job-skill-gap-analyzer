"""Candidate-owned credential evidence models for the R11 catalog boundary.

The models intentionally expose no API behavior.  R11.3 will add the service
and route layer after the migration and transition policy are reviewed.
"""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    String,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class CandidateCredential(Base):
    __tablename__ = "candidate_credentials"
    __table_args__ = (
        UniqueConstraint("public_id", name="uq_r111_credentials_public_id"),
        UniqueConstraint("id", "user_id", name="uq_r111_credentials_id_user"),
        ForeignKeyConstraint(
            ["supersedes_id", "user_id"],
            ["candidate_credentials.id", "candidate_credentials.user_id"],
            name="fk_r111_credentials_supersedes_owner",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "supersedes_id IS NULL OR supersedes_id <> id",
            name="ck_r111_credentials_supersedes_not_self",
        ),
        CheckConstraint(
            "credential_kind IN ('COURSE_CERTIFICATE', 'PROFESSIONAL_CERTIFICATION', "
            "'PRACTICAL_PROJECT', 'ACADEMIC_CREDENTIAL')",
            name="ck_r111_credentials_kind",
        ),
        CheckConstraint(
            "btrim(title) = title AND btrim(title) <> '' AND btrim(issuer) = issuer AND btrim(issuer) <> '' AND "
            "btrim(title_normalized) = title_normalized AND btrim(title_normalized) <> '' AND "
            "btrim(issuer_normalized) = issuer_normalized AND btrim(issuer_normalized) <> ''",
            name="ck_r111_credentials_texts",
        ).ddl_if(dialect="postgresql"),
        CheckConstraint(
            "status IN ('SELF_REPORTED', 'PENDING_REVIEW', 'VERIFIED_MANUAL', "
            "'REJECTED', 'EXPIRED', 'REVOKED', 'WITHDRAWN')",
            name="ck_r111_credentials_status",
        ),
        CheckConstraint(
            "verification_mode IN ('SELF_REPORTED', 'MANUAL_EVIDENCE_REVIEW')",
            name="ck_r111_credentials_verification_mode",
        ),
        CheckConstraint(
            "((status = 'SELF_REPORTED' AND verification_mode = 'SELF_REPORTED') OR "
            "(status = 'PENDING_REVIEW' AND verification_mode = 'SELF_REPORTED') OR "
            "(status = 'VERIFIED_MANUAL' AND verification_mode = 'MANUAL_EVIDENCE_REVIEW') OR "
            "(status IN ('REJECTED', 'EXPIRED', 'REVOKED', 'WITHDRAWN') AND "
            "verification_mode IN ('SELF_REPORTED', 'MANUAL_EVIDENCE_REVIEW')))" ,
            name="ck_r111_credentials_status_mode",
        ),
        CheckConstraint("state_version >= 1", name="ck_r111_credentials_version"),
        CheckConstraint(
            "(earned_at IS NULL OR expires_at IS NULL OR expires_at >= earned_at)",
            name="ck_r111_credentials_dates",
        ),
        CheckConstraint(
            "(evidence_url IS NULL AND evidence_url_digest IS NULL) OR "
            "(evidence_url IS NOT NULL AND evidence_url_digest ~ '^[0-9a-f]{64}$')",
            name="ck_r111_credentials_evidence_digest",
        ).ddl_if(dialect="postgresql"),
        CheckConstraint(
            "jsonb_typeof(skill_keys) = 'array' AND jsonb_array_length(skill_keys) <= 20",
            name="ck_r111_credentials_skills",
        ).ddl_if(dialect="postgresql"),
        Index(
            "ix_r111_credentials_owner_status",
            "user_id",
            "status",
            "updated_at",
        ),
        Index(
            "uq_r111_credentials_active_identity",
            "user_id",
            "issuer_normalized",
            "title_normalized",
            "credential_kind",
            unique=True,
            postgresql_where=text(
                "status NOT IN ('WITHDRAWN', 'REJECTED', 'REVOKED', 'EXPIRED')"
            ),
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    public_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, default=uuid4)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    learning_resource_id: Mapped[int | None] = mapped_column(
        ForeignKey("learning_resources.id", ondelete="RESTRICT")
    )
    credential_kind: Mapped[str] = mapped_column(String(28), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    issuer: Mapped[str] = mapped_column(String(200), nullable=False)
    title_normalized: Mapped[str] = mapped_column(String(200), nullable=False)
    issuer_normalized: Mapped[str] = mapped_column(String(200), nullable=False)
    skill_keys: Mapped[list[str]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False, default=list
    )
    evidence_url: Mapped[str | None] = mapped_column(String(500))
    evidence_url_digest: Mapped[str | None] = mapped_column(String(64))
    earned_at: Mapped[date | None] = mapped_column(Date)
    expires_at: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="SELF_REPORTED")
    verification_mode: Mapped[str] = mapped_column(
        String(24), nullable=False, default="SELF_REPORTED"
    )
    review_code: Mapped[str | None] = mapped_column(String(40))
    state_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    supersedes_id: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CandidateCredentialEvent(Base):
    __tablename__ = "candidate_credential_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["credential_id", "user_id"],
            ["candidate_credentials.id", "candidate_credentials.user_id"],
            name="fk_r111_credential_events_owner",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["actor_user_id"], ["users.id"], name="fk_r111_credential_events_actor", ondelete="RESTRICT"
        ),
        UniqueConstraint("credential_id", "to_version", name="uq_r111_credential_events_version"),
        CheckConstraint("to_version >= 1", name="ck_r111_credential_events_to_version"),
        CheckConstraint(
            "from_version IS NULL OR (from_version >= 1 AND to_version = from_version + 1)",
            name="ck_r111_credential_events_continuity",
        ),
        CheckConstraint(
            "event_type IN ('CREATED', 'CORRECTED', 'REVIEW_REQUESTED', 'MANUAL_VERIFIED', "
            "'REJECTED', 'WITHDRAWN', 'EXPIRED', 'REVOKED', 'RESUBMITTED')",
            name="ck_r111_credential_events_type",
        ),
        CheckConstraint(
            "to_status IN ('SELF_REPORTED', 'PENDING_REVIEW', 'VERIFIED_MANUAL', 'REJECTED', 'EXPIRED', 'REVOKED', 'WITHDRAWN') AND "
            "(from_status IS NULL OR from_status IN ('SELF_REPORTED', 'PENDING_REVIEW', 'VERIFIED_MANUAL', 'REJECTED', 'EXPIRED', 'REVOKED', 'WITHDRAWN'))",
            name="ck_r111_credential_events_status",
        ),
        CheckConstraint(
            "((from_version IS NULL AND from_status IS NULL AND event_type = 'CREATED' AND to_version = 1) OR "
            "(from_version IS NOT NULL AND from_status IS NOT NULL))",
            name="ck_r111_credential_events_initial",
        ),
        CheckConstraint(
            "evidence_digest IS NULL OR evidence_digest ~ '^[0-9a-f]{64}$'",
            name="ck_r111_credential_events_digest",
        ).ddl_if(dialect="postgresql"),
        Index("ix_r111_credential_events_owner_time", "user_id", "occurred_at"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    credential_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    actor_user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(28), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(20))
    to_status: Mapped[str] = mapped_column(String(20), nullable=False)
    from_version: Mapped[int | None] = mapped_column(Integer)
    to_version: Mapped[int] = mapped_column(Integer, nullable=False)
    reason_code: Mapped[str | None] = mapped_column(String(40))
    evidence_digest: Mapped[str | None] = mapped_column(String(64))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CandidateCredentialIdempotency(Base):
    __tablename__ = "candidate_credential_idempotency"
    __table_args__ = (
        ForeignKeyConstraint(
            ["credential_id", "user_id"],
            ["candidate_credentials.id", "candidate_credentials.user_id"],
            name="fk_r111_credential_idempotency_owner",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["actor_user_id"], ["users.id"], name="fk_r111_credential_idempotency_actor", ondelete="RESTRICT"
        ),
        UniqueConstraint(
            "user_id", "actor_user_id", "operation", "idempotency_key",
            name="uq_r111_credential_idempotency_actor_key",
        ),
        CheckConstraint(
            "operation IN ('CREATE', 'CORRECT', 'REQUEST_REVIEW', 'REVIEW', 'WITHDRAW', 'RESUBMIT')",
            name="ck_r111_credential_idempotency_operation",
        ),
        CheckConstraint(
            "idempotency_key = btrim(idempotency_key) AND "
            "idempotency_key ~ '^[A-Za-z0-9][A-Za-z0-9._:-]{7,119}$'",
            name="ck_r111_credential_idempotency_key",
        ).ddl_if(dialect="postgresql"),
        CheckConstraint(
            "payload_hash ~ '^[0-9a-f]{64}$' AND result_state_version >= 1",
            name="ck_r111_credential_idempotency_result",
        ).ddl_if(dialect="postgresql"),
        Index("ix_r111_credential_idempotency_credential", "credential_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    actor_user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    operation: Mapped[str] = mapped_column(String(20), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(120), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    credential_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    result_state_version: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
