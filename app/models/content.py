from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class CodingQuestion(Base):
    __tablename__ = "coding_questions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    title: Mapped[str] = mapped_column(String(200), unique=True)
    description: Mapped[str] = mapped_column(Text)
    difficulty: Mapped[str] = mapped_column(String(20), index=True)
    category: Mapped[str] = mapped_column(String(80), index=True)
    topic: Mapped[str] = mapped_column(String(120), index=True)
    skills: Mapped[list] = mapped_column(JSON, default=list)
    input_format: Mapped[str] = mapped_column(Text)
    output_format: Mapped[str] = mapped_column(Text)
    constraints: Mapped[str] = mapped_column(Text)
    examples: Mapped[list] = mapped_column(JSON, default=list)
    explanation: Mapped[str] = mapped_column(Text)
    expected_complexity: Mapped[str] = mapped_column(String(100))
    expected_answer_keywords: Mapped[list] = mapped_column(JSON, default=list)
    expected_space_complexity: Mapped[str] = mapped_column(String(100), default="Not specified")
    tags: Mapped[list] = mapped_column(JSON, default=list)
    starter_code: Mapped[str] = mapped_column(Text, default="# Complete the function below\n")
    function_signature: Mapped[str] = mapped_column(String(250), default="")
    execution_mode: Mapped[str] = mapped_column(String(30), default="FUNCTION_MODE")
    test_cases: Mapped[list] = mapped_column(JSON, default=list)
    hidden_test_cases: Mapped[list] = mapped_column(JSON, default=list)
    hints: Mapped[list] = mapped_column(JSON, default=list)
    source_type: Mapped[str] = mapped_column(String(40), default="TARGET_RECOMMENDATION")
    source: Mapped[str] = mapped_column(String(250), default="Curated educational content")
    verified: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC))


class InterviewQuestion(Base):
    __tablename__ = "interview_questions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    question: Mapped[str] = mapped_column(Text, unique=True)
    category: Mapped[str] = mapped_column(String(50), index=True)
    topic: Mapped[str] = mapped_column(String(120), index=True)
    skill: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    difficulty: Mapped[str] = mapped_column(String(20), default="medium")
    sample_answer_guidance: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(250), default="Curated educational content")
    verified: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC))


class LearningResource(Base):
    __tablename__ = "learning_resources"
    __table_args__ = (
        CheckConstraint(
            "resource_kind IN ('COURSE', 'DOCUMENTATION', 'CREDENTIAL_PREP', "
            "'PRACTICE', 'PROJECT', 'UNKNOWN')",
            name="ck_r111_learning_resources_kind",
        ),
        CheckConstraint(
            "difficulty IN ('BEGINNER', 'INTERMEDIATE', 'ADVANCED', 'UNKNOWN')",
            name="ck_r111_learning_resources_difficulty",
        ),
        CheckConstraint(
            "learning_cost IN ('FREE', 'PAID', 'UNKNOWN') AND "
            "certificate_cost IN ('FREE', 'PAID', 'UNKNOWN')",
            name="ck_r111_learning_resources_cost",
        ),
        CheckConstraint(
            "review_status IN ('UNREVIEWED', 'APPROVED', 'QUARANTINED', 'RETIRED')",
            name="ck_r111_learning_resources_review",
        ),
        CheckConstraint(
            "estimated_hours IS NULL OR estimated_hours > 0",
            name="ck_r111_learning_resources_hours",
        ),
        CheckConstraint(
            "(review_status = 'APPROVED' AND canonical_url IS NOT NULL AND "
            "last_reviewed_at IS NOT NULL) OR "
            "(review_status IN ('UNREVIEWED', 'QUARANTINED', 'RETIRED') AND "
            "canonical_url IS NULL AND last_reviewed_at IS NULL)",
            name="ck_r111_learning_resources_review_state",
        ),
        CheckConstraint(
            "(provider_key IS NULL AND provider_external_key IS NULL) OR "
            "(provider_key IS NOT NULL AND provider_external_key IS NOT NULL)",
            name="ck_r111_learning_resources_provider_pair",
        ),
        CheckConstraint(
            "provider_key IS NULL OR provider_key ~ '^[a-z0-9][a-z0-9._-]{0,79}$'",
            name="ck_r111_learning_resources_provider_key",
        ).ddl_if(dialect="postgresql"),
        CheckConstraint(
            "provider_external_key IS NULL OR (btrim(provider_external_key) = provider_external_key AND provider_external_key <> '')",
            name="ck_r111_learning_resources_provider_external_key",
        ).ddl_if(dialect="postgresql"),
        Index("ix_learning_resources_r11_skill_kind", "skill", "resource_kind", "review_status"),
        Index("ix_learning_resources_r11_review", "review_status", "difficulty", "id"),
        Index(
            "uq_learning_resources_r11_provider_identity",
            "provider_key",
            "provider_external_key",
            unique=True,
            postgresql_where=text(
                "provider_key IS NOT NULL AND provider_external_key IS NOT NULL"
            ),
        ),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    title: Mapped[str] = mapped_column(String(200), unique=True)
    description: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(80), index=True)
    topic: Mapped[str] = mapped_column(String(120), index=True)
    skill: Mapped[str] = mapped_column(String(120), index=True)
    resource_type: Mapped[str] = mapped_column(String(50))
    url: Mapped[str] = mapped_column(String(500))
    source: Mapped[str] = mapped_column(String(250))
    verified: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    resource_kind: Mapped[str] = mapped_column(String(24), nullable=False, default="UNKNOWN")
    difficulty: Mapped[str] = mapped_column(String(16), nullable=False, default="UNKNOWN")
    learning_cost: Mapped[str] = mapped_column(String(12), nullable=False, default="UNKNOWN")
    certificate_cost: Mapped[str] = mapped_column(String(12), nullable=False, default="UNKNOWN")
    provider_key: Mapped[str | None] = mapped_column(String(80))
    provider_external_key: Mapped[str | None] = mapped_column(String(180))
    canonical_url: Mapped[str | None] = mapped_column(String(500))
    estimated_hours: Mapped[float | None] = mapped_column(Numeric(6, 2))
    credential_outcome: Mapped[str | None] = mapped_column(String(120))
    review_status: Mapped[str] = mapped_column(String(16), nullable=False, default="UNREVIEWED")
    last_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
