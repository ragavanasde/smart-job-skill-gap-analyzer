from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class MockInterview(Base):
    __tablename__ = "mock_interviews"
    __table_args__ = (
        CheckConstraint(
            "company_role_id IS NULL OR company_id IS NOT NULL",
            name="ck_mock_interviews_role_requires_company",
        ),
        ForeignKeyConstraint(
            ("company_role_id", "company_id"),
            ("company_roles.id", "company_roles.company_id"),
            name="fk_mock_interviews_company_role_pair",
            ondelete="SET NULL (company_role_id)",
        ),
        CheckConstraint(
            "(status = 'in_progress' AND completed_at IS NULL) OR "
            "(status = 'completed' AND completed_at IS NOT NULL "
            "AND completed_at >= started_at)",
            name="ck_r64_mock_interviews_lifecycle",
        ),
        CheckConstraint(
            "duration_seconds IS NULL OR duration_seconds >= 0",
            name="ck_r64_mock_interviews_duration",
        ),
        CheckConstraint(
            "(overall_score IS NULL OR overall_score BETWEEN 0 AND 100) AND "
            "(technical_score IS NULL OR technical_score BETWEEN 0 AND 100) AND "
            "(communication_score IS NULL OR communication_score BETWEEN 0 AND 100) AND "
            "(problem_solving_score IS NULL OR problem_solving_score BETWEEN 0 AND 100) AND "
            "(confidence_score IS NULL OR confidence_score BETWEEN 0 AND 100) AND "
            "(hr_score IS NULL OR hr_score BETWEEN 0 AND 100)",
            name="ck_r64_mock_interviews_scores",
        ),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"), nullable=True, index=True)
    company_role_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    company_name: Mapped[str | None] = mapped_column(String(150))
    role_title: Mapped[str | None] = mapped_column(String(150))
    interview_type: Mapped[str] = mapped_column(String(40), index=True)
    experience_level: Mapped[str] = mapped_column(String(30), default="mid")
    status: Mapped[str] = mapped_column(String(20), default="in_progress", index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    overall_score: Mapped[int | None] = mapped_column(Integer)
    technical_score: Mapped[int | None] = mapped_column(Integer)
    communication_score: Mapped[int | None] = mapped_column(Integer)
    problem_solving_score: Mapped[int | None] = mapped_column(Integer)
    confidence_score: Mapped[int | None] = mapped_column(Integer)
    hr_score: Mapped[int | None] = mapped_column(Integer)
    strengths: Mapped[list | None] = mapped_column(JSON)
    weaknesses: Mapped[list | None] = mapped_column(JSON)
    recommended_skills: Mapped[list | None] = mapped_column(JSON)
    next_steps: Mapped[list | None] = mapped_column(JSON)
    feedback: Mapped[str | None] = mapped_column(Text)


class MockInterviewQuestion(Base):
    __tablename__ = "mock_interview_questions"
    __table_args__ = (
        CheckConstraint(
            "sequence >= 1",
            name="ck_r64_mock_questions_sequence",
        ),
        CheckConstraint(
            "score IS NULL OR score BETWEEN 0 AND 100",
            name="ck_r64_mock_questions_score",
        ),
        Index(
            "uq_mock_interview_questions_interview_sequence",
            "interview_id",
            "sequence",
            unique=True,
        ),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    interview_id: Mapped[int] = mapped_column(ForeignKey("mock_interviews.id", ondelete="CASCADE"), index=True)
    source_question_id: Mapped[int | None] = mapped_column(ForeignKey("company_interview_questions.id", ondelete="SET NULL"), nullable=True)
    sequence: Mapped[int] = mapped_column(Integer)
    category: Mapped[str] = mapped_column(String(50))
    topic: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    difficulty: Mapped[str | None] = mapped_column(String(20), nullable=True)
    skill: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    question: Mapped[str] = mapped_column(Text)
    source_type: Mapped[str] = mapped_column(String(30), default="CURATED")
    recommendation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    answer: Mapped[str | None] = mapped_column(Text)
    score: Mapped[int | None] = mapped_column(Integer)
    feedback: Mapped[str | None] = mapped_column(Text)


class CodingAssessment(Base):
    __tablename__ = "coding_assessments"
    __table_args__ = (
        CheckConstraint(
            "time_limit_minutes > 0 AND question_count > 0 "
            "AND pass_percentage BETWEEN 0 AND 100",
            name="ck_r64_coding_assessments_limits",
        ),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    title: Mapped[str] = mapped_column(String(150))
    difficulty: Mapped[str] = mapped_column(String(20), index=True)
    time_limit_minutes: Mapped[int] = mapped_column(Integer)
    question_count: Mapped[int] = mapped_column(Integer)
    pass_percentage: Mapped[int] = mapped_column(Integer, default=60)
    topics: Mapped[list] = mapped_column(JSON, default=list)


class AssessmentAttempt(Base):
    __tablename__ = "assessment_attempts"
    __table_args__ = (
        CheckConstraint(
            "company_role_id IS NULL OR company_id IS NOT NULL",
            name="ck_assessment_attempts_role_requires_company",
        ),
        ForeignKeyConstraint(
            ("company_role_id", "company_id"),
            ("company_roles.id", "company_roles.company_id"),
            name="fk_assessment_attempts_company_role_pair",
            ondelete="SET NULL (company_role_id)",
        ),
        CheckConstraint(
            "(status = 'in_progress' AND completed_at IS NULL AND score IS NULL "
            "AND passed IS NULL AND percentage IS NULL) OR "
            "(status = 'expired' AND completed_at IS NOT NULL AND score IS NULL "
            "AND passed IS NULL AND percentage IS NULL "
            "AND completed_at >= started_at) OR "
            "(status = 'completed' AND completed_at IS NOT NULL AND score IS NOT NULL "
            "AND passed IS NOT NULL AND percentage IS NOT NULL "
            "AND completed_at >= started_at)",
            name="ck_r64_assessment_attempts_lifecycle",
        ),
        CheckConstraint(
            "(score IS NULL OR score >= 0) AND "
            "(percentage IS NULL OR percentage BETWEEN 0 AND 100)",
            name="ck_r64_assessment_attempts_results",
        ),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    assessment_id: Mapped[int | None] = mapped_column(ForeignKey("coding_assessments.id", ondelete="SET NULL"), nullable=True, index=True)
    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"), nullable=True)
    company_role_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="in_progress")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    answers: Mapped[dict | None] = mapped_column(JSON)
    score: Mapped[int | None] = mapped_column(Integer)
    passed: Mapped[bool | None] = mapped_column(Boolean)
    percentage: Mapped[int | None] = mapped_column(Integer)


class CodingAttempt(Base):
    """Immutable-ish audit record for IDE executions and submissions."""
    __tablename__ = "coding_attempts"
    __table_args__ = (
        CheckConstraint(
            "status IN ('ACCEPTED', 'WRONG_ANSWER', 'TIME_LIMIT_EXCEEDED', "
            "'COMPILATION_ERROR', 'RUNTIME_ERROR', 'INVALID_REQUEST')",
            name="ck_r64_coding_attempts_status",
        ),
        CheckConstraint(
            "(runtime_ms IS NULL OR runtime_ms >= 0) AND passed_tests >= 0 "
            "AND failed_tests >= 0 AND total_tests >= 0 "
            "AND passed_tests + failed_tests = total_tests",
            name="ck_r64_coding_attempts_counters",
        ),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    question_id: Mapped[int | None] = mapped_column(ForeignKey("coding_questions.id", ondelete="SET NULL"), nullable=True, index=True)
    language: Mapped[str] = mapped_column(String(20))
    code: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(30), index=True)
    runtime_ms: Mapped[int | None] = mapped_column(Integer)
    passed_tests: Mapped[int] = mapped_column(Integer, default=0)
    failed_tests: Mapped[int] = mapped_column(Integer, default=0)
    total_tests: Mapped[int] = mapped_column(Integer, default=0)
    output: Mapped[str | None] = mapped_column(Text)
    error_message: Mapped[str | None] = mapped_column(Text)
    is_submission: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC), index=True)


Index(
    "ix_mock_interviews_user_started",
    MockInterview.user_id,
    MockInterview.started_at.desc(),
)
Index(
    "ix_assessment_attempts_user_started",
    AssessmentAttempt.user_id,
    AssessmentAttempt.started_at.desc(),
)
Index(
    "ix_coding_attempts_user_submitted",
    CodingAttempt.user_id,
    CodingAttempt.submitted_at.desc(),
)
