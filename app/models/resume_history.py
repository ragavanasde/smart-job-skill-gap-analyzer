from datetime import UTC, datetime
from typing import ClassVar

from sqlalchemy import BigInteger, CheckConstraint, JSON, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class ResumeHistory(Base):
    __tablename__ = "resume_history"
    AVAILABLE_STORAGE_STATES: ClassVar[tuple[str, str]] = ("LEGACY", "AVAILABLE")
    __table_args__ = (
        UniqueConstraint(
            "id", "user_id", "content_hash",
            name="uq_r103_resume_history_owner_digest",
        ),
        CheckConstraint(
            "storage_state IN ('LEGACY', 'PENDING', 'AVAILABLE', "
            "'DELETE_PENDING', 'MISSING', 'FAILED')",
            name="ck_resume_history_storage_state",
        ),
        CheckConstraint(
            "storage_size_bytes IS NULL OR storage_size_bytes >= 0",
            name="ck_resume_history_storage_size_nonnegative",
        ),
        CheckConstraint(
            "storage_state = 'LEGACY' OR "
            "(storage_backend IS NOT NULL AND storage_key IS NOT NULL)",
            name="ck_resume_history_storage_identity",
        ),
        CheckConstraint(
            "recommended_jobs >= 0",
            name="ck_r64_resume_history_recommended_jobs",
        ),
        Index(
            "uq_resume_history_user_content_hash",
            "user_id",
            "content_hash",
            unique=True,
            postgresql_where=text(
                "user_id IS NOT NULL AND content_hash IS NOT NULL"
            ),
        ),
        Index(
            "uq_resume_history_storage_object",
            "storage_backend",
            "storage_key",
            unique=True,
            postgresql_where=text(
                "storage_backend IS NOT NULL AND storage_key IS NOT NULL"
            ),
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        index=True
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    content_hash: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    ats_analysis: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    storage_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    storage_backend: Mapped[str | None] = mapped_column(String(32), nullable=True)
    storage_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    storage_state: Mapped[str] = mapped_column(
        String(20), nullable=False, default="LEGACY", server_default="LEGACY"
    )
    storage_size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    storage_etag: Mapped[str | None] = mapped_column(String(255), nullable=True)
    storage_version_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    storage_updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    deletion_requested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    filename: Mapped[str] = mapped_column(
        String(255),
        nullable=False
    )

    # Store skills as a comma-separated string or JSON string
    extracted_skills: Mapped[str] = mapped_column(
        String(2000),
        nullable=False
    )

    # Number of recommended jobs
    recommended_jobs: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0
    )

    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False
    )

    def __repr__(self):
        return (
            f"<ResumeHistory("
            f"id={self.id}, "
            f"filename='{self.filename}', "
            f"recommended_jobs={self.recommended_jobs})>"
        )

    @classmethod
    def available(cls):
        """SQL predicate for rows safe to expose to normal user workflows."""
        return cls.storage_state.in_(cls.AVAILABLE_STORAGE_STATES)


Index(
    "ix_resume_history_user_state_uploaded",
    ResumeHistory.user_id,
    ResumeHistory.storage_state,
    ResumeHistory.uploaded_at.desc(),
)
