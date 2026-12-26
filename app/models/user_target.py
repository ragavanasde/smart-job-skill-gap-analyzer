from datetime import UTC, datetime
from enum import Enum

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Enum as SqlEnum,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class TargetSourceType(str, Enum):
    SCRAPED = "scraped"
    CUSTOM = "custom"


class UserTarget(Base):
    __tablename__ = "user_targets"
    __table_args__ = (
        CheckConstraint(
            "company_role_id IS NULL OR company_id IS NOT NULL",
            name="ck_user_targets_role_requires_company",
        ),
        ForeignKeyConstraint(
            ("company_role_id", "company_id"),
            ("company_roles.id", "company_roles.company_id"),
            name="fk_user_targets_company_role_pair",
            ondelete="SET NULL (company_role_id)",
        ),
        Index(
            "uq_user_targets_one_active",
            "user_id",
            unique=True,
            postgresql_where=text("is_active IS TRUE"),
        ),
        CheckConstraint(
            "source_type <> 'CUSTOM' OR job_id IS NULL",
            name="ck_r64_user_targets_source_shape",
        ),
        CheckConstraint(
            "match_percentage BETWEEN 0 AND 100",
            name="ck_r64_user_targets_match_percentage",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    source_type: Mapped[TargetSourceType] = mapped_column(
        SqlEnum(TargetSourceType, name="target_source_type"),
        nullable=False,
    )
    job_id: Mapped[int | None] = mapped_column(
        ForeignKey("jobs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"), nullable=True, index=True)
    company_role_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    company: Mapped[str] = mapped_column(String(255), nullable=False)
    role_title: Mapped[str] = mapped_column(String(255), nullable=False)
    location: Mapped[str | None] = mapped_column(String(255), nullable=True)
    job_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    match_percentage: Mapped[float] = mapped_column(Float, default=0, nullable=False)
    matched_skills: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    missing_skills: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    roadmap_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
        nullable=False,
    )
