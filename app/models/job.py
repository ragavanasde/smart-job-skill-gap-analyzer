from datetime import UTC, datetime
from enum import Enum

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum as SqlEnum,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


class JobStatus(str, Enum):
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)

    greenhouse_job_id: Mapped[str] = mapped_column(
        String(100),
        index=True,
        nullable=False,
    )

    title: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        index=True,
    )

    company: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        index=True,
    )

    location: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    department: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    employment_type: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    description: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    url: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )

    status: Mapped[JobStatus] = mapped_column(
        SqlEnum(JobStatus, native_enum=False, length=8),
        default=JobStatus.ACTIVE,
        nullable=False,
        index=True,
    )

    inactive_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
        index=True,
    )

    applications: Mapped[list["JobApplication"]] = relationship(
        back_populates="job",
        passive_deletes=True,
    )

    skill_links: Mapped[list["JobSkill"]] = relationship(
        back_populates="job",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    source_records: Mapped[list["JobSourceRecord"]] = relationship(
        back_populates="job",
        passive_deletes=True,
    )


class JobSkill(Base):
    """Canonical skills detected in a job description, stored idempotently."""
    __tablename__ = "job_skills"
    __table_args__ = (UniqueConstraint("job_id", "skill_name", name="uq_job_skills_job_skill"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    skill_name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False)

    job: Mapped[Job] = relationship(back_populates="skill_links")


class JobSource(Base):
    __tablename__ = "job_sources"
    __table_args__ = (
        UniqueConstraint("source_key", name="uq_job_sources_key"),
        CheckConstraint(
            "source_key = lower(trim(source_key)) AND "
            "source_key ~ '^[a-z0-9][a-z0-9_-]{1,99}$'",
            name="ck_r81_job_sources_key",
        ).ddl_if(dialect="postgresql"),
        CheckConstraint(
            "trim(display_name) <> '' AND trim(adapter_kind) <> '' AND "
            "trim(allowed_host) <> '' AND trim(authorization_status) <> ''",
            name="ck_r81_job_sources_text",
        ),
        CheckConstraint(
            "updated_at >= created_at", name="ck_r81_job_sources_time"
        ),
        Index("ix_job_sources_enabled", "enabled", "source_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_key: Mapped[str] = mapped_column(String(100), nullable=False)
    display_name: Mapped[str] = mapped_column(String(150), nullable=False)
    adapter_kind: Mapped[str] = mapped_column(String(50), nullable=False)
    allowed_host: Mapped[str] = mapped_column(String(255), nullable=False)
    attribution_url: Mapped[str | None] = mapped_column(String(500))
    authorization_status: Mapped[str] = mapped_column(String(30), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )

    records: Mapped[list["JobSourceRecord"]] = relationship(back_populates="source")
    runs: Mapped[list["JobIngestionRun"]] = relationship(back_populates="source")


class JobIngestionRun(Base):
    __tablename__ = "job_ingestion_runs"
    __table_args__ = (
        CheckConstraint("trim(scope_key) <> ''", name="ck_r81_job_runs_scope"),
        CheckConstraint(
            "status IN ('RUNNING', 'COMPLETED', 'FAILED')",
            name="ck_r81_job_runs_status",
        ),
        CheckConstraint(
            "(status = 'RUNNING' AND completed_at IS NULL AND is_complete IS FALSE) OR "
            "(status = 'COMPLETED' AND completed_at IS NOT NULL) OR "
            "(status = 'FAILED' AND completed_at IS NOT NULL AND is_complete IS FALSE)",
            name="ck_r81_job_runs_lifecycle",
        ),
        CheckConstraint(
            "completed_at IS NULL OR completed_at >= started_at",
            name="ck_r81_job_runs_time",
        ),
        CheckConstraint(
            "observed_count >= 0 AND created_count >= 0 AND updated_count >= 0",
            name="ck_r81_job_runs_counts",
        ),
        Index("ix_job_runs_source_started", "source_id", "started_at"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    source_id: Mapped[int] = mapped_column(
        ForeignKey("job_sources.id", ondelete="RESTRICT"), nullable=False
    )
    scope_key: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    is_complete: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    observed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    source: Mapped[JobSource] = relationship(back_populates="runs")


class JobSourceRecord(Base):
    __tablename__ = "job_source_records"
    __table_args__ = (
        UniqueConstraint(
            "source_id", "external_job_id", name="uq_job_source_records_identity"
        ),
        CheckConstraint(
            "trim(external_job_id) <> '' AND external_job_id = trim(external_job_id)",
            name="ck_r81_job_source_records_external_id",
        ),
        CheckConstraint(
            "payload_hash ~ '^[0-9a-f]{64}$'",
            name="ck_r81_job_source_records_hash",
        ).ddl_if(dialect="postgresql"),
        CheckConstraint(
            "source_status IN ('ACTIVE', 'INACTIVE', 'CLOSED', 'EXPIRED', 'REMOVED')",
            name="ck_r81_job_source_records_status",
        ),
        CheckConstraint(
            "last_seen_at >= first_seen_at AND updated_at >= created_at AND "
            "(source_updated_at IS NULL OR source_posted_at IS NULL OR "
            "source_updated_at >= source_posted_at) AND "
            "(removed_at IS NULL OR removed_at >= first_seen_at)",
            name="ck_r81_job_source_records_time",
        ),
        Index("ix_job_source_records_job", "job_id"),
        Index("ix_job_source_records_source_seen", "source_id", "last_seen_at"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    source_id: Mapped[int] = mapped_column(
        ForeignKey("job_sources.id", ondelete="RESTRICT"), nullable=False
    )
    external_job_id: Mapped[str] = mapped_column(String(255), nullable=False)
    job_id: Mapped[int | None] = mapped_column(
        ForeignKey("jobs.id", ondelete="SET NULL")
    )
    canonical_url: Mapped[str | None] = mapped_column(String(500))
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    source_status: Mapped[str] = mapped_column(String(20), nullable=False)
    source_posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_legacy_backfill: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    source: Mapped[JobSource] = relationship(back_populates="records")
    job: Mapped[Job | None] = relationship(back_populates="source_records")
    versions: Mapped[list["JobVersion"]] = relationship(back_populates="source_record")


class JobVersion(Base):
    __tablename__ = "job_versions"
    __table_args__ = (
        UniqueConstraint(
            "source_record_id", "version_number", name="uq_job_versions_number"
        ),
        UniqueConstraint(
            "source_record_id", "content_hash", name="uq_job_versions_content"
        ),
        CheckConstraint("version_number >= 1", name="ck_r81_job_versions_number"),
        CheckConstraint(
            "content_hash ~ '^[0-9a-f]{64}$'", name="ck_r81_job_versions_hash"
        ).ddl_if(dialect="postgresql"),
        CheckConstraint(
            "jsonb_typeof(snapshot) = 'object'",
            name="ck_r81_job_versions_snapshot",
        ).ddl_if(dialect="postgresql"),
        Index("ix_job_versions_job_observed", "job_id", "observed_at"),
        Index(
            "ix_job_versions_record_observed", "source_record_id", "observed_at"
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    job_id: Mapped[int] = mapped_column(Integer, nullable=False)
    source_record_id: Mapped[int] = mapped_column(
        ForeignKey("job_source_records.id", ondelete="RESTRICT"), nullable=False
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    snapshot: Mapped[dict] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False
    )
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    is_legacy_backfill: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    source_record: Mapped[JobSourceRecord] = relationship(back_populates="versions")
