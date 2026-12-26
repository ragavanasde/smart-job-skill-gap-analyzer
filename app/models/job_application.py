from datetime import datetime, UTC

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.orm import relationship

from app.db.database import Base


class JobApplication(Base):
    __tablename__ = "job_applications"
    __table_args__ = (
        CheckConstraint(
            "company_role_id IS NULL OR company_id IS NOT NULL",
            name="ck_job_applications_role_requires_company",
        ),
        ForeignKeyConstraint(
            ("company_role_id", "company_id"),
            ("company_roles.id", "company_roles.company_id"),
            name="fk_job_applications_company_role_pair",
            ondelete="SET NULL (company_role_id)",
        ),
        Index(
            "uq_job_applications_scraped_identity",
            "user_id",
            "job_id",
            unique=True,
            postgresql_where=text(
                "lower(source_type) = 'scraped' AND job_id IS NOT NULL"
            ),
        ),
        CheckConstraint(
            "source_type IN ('scraped', 'custom') AND "
            "(source_type <> 'custom' OR "
            "(job_id IS NULL AND custom_company_name IS NOT NULL "
            "AND btrim(custom_company_name) <> '' "
            "AND custom_job_title IS NOT NULL "
            "AND btrim(custom_job_title) <> ''))",
            name="ck_r64_job_applications_source_shape",
        ),
        CheckConstraint(
            "status IN ('Applied', 'In Progress', 'Shortlisted', 'Interview', "
            "'Offer', 'Accepted', 'Rejected', 'Withdrawn', 'Resume Shortlisted', "
            "'Online Assessment', 'Assessment Passed', 'Technical Interview', "
            "'Technical Round 2', 'Managerial Interview', 'HR Interview', "
            "'Offer Received', 'Reviewing', 'Technical Round', 'HR Round')",
            name="ck_r64_job_applications_status",
        ),
        CheckConstraint(
            "current_round_number IS NULL OR current_round_number >= 1",
            name="ck_r64_job_applications_round",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)

    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    job_id = Column(
        Integer,
        ForeignKey("jobs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    status = Column(
        String(30),
        nullable=False,
        default="Applied",
        index=True,
    )
    source_type = Column(String(20), nullable=False, default="scraped")
    company_id = Column(Integer, ForeignKey("companies.id", ondelete="SET NULL"), nullable=True, index=True)
    company_role_id = Column(Integer, nullable=True, index=True)
    current_selection_round = Column(String(150), nullable=True)
    current_round_number = Column(Integer, nullable=True)
    interview_date = Column(DateTime(timezone=True), nullable=True)
    custom_company_name = Column(String(255), nullable=True)
    custom_job_title = Column(String(255), nullable=True)
    custom_location = Column(String(255), nullable=True)
    custom_job_url = Column(String(500), nullable=True)

    notes = Column(
        Text,
        nullable=True,
    )

    applied_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
        index=True,
    )

    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
        nullable=False,
    )

    user = relationship("User", back_populates="applications")

    job = relationship("Job", back_populates="applications")


class ApplicationTimeline(Base):
    __tablename__ = "application_timeline"
    __table_args__ = (
        CheckConstraint(
            "status IN ('Applied', 'In Progress', 'Shortlisted', 'Interview', "
            "'Offer', 'Accepted', 'Rejected', 'Withdrawn', 'Resume Shortlisted', "
            "'Online Assessment', 'Assessment Passed', 'Technical Interview', "
            "'Technical Round 2', 'Managerial Interview', 'HR Interview', "
            "'Offer Received', 'Reviewing', 'Technical Round', 'HR Round')",
            name="ck_r64_application_timeline_status",
        ),
        CheckConstraint(
            "progress_percentage BETWEEN 0 AND 100",
            name="ck_r64_application_timeline_progress",
        ),
    )
    id = Column(Integer, primary_key=True, index=True)
    application_id = Column(Integer, ForeignKey("job_applications.id", ondelete="CASCADE"), nullable=False, index=True)
    status = Column(String(30), nullable=False)
    notes = Column(Text, nullable=True)
    progress_percentage = Column(Integer, nullable=False, default=0)
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False)


class ApplicationStageHistory(Base):
    __tablename__ = "application_stage_history"
    __table_args__ = (
        CheckConstraint(
            "previous_stage IS NULL OR previous_stage IN "
            "('Applied', 'In Progress', 'Shortlisted', 'Interview', 'Offer', "
            "'Accepted', 'Rejected', 'Withdrawn', 'Resume Shortlisted', "
            "'Online Assessment', 'Assessment Passed', 'Technical Interview', "
            "'Technical Round 2', 'Managerial Interview', 'HR Interview', "
            "'Offer Received', 'Reviewing', 'Technical Round', 'HR Round')",
            name="ck_r64_application_history_previous_status",
        ),
        CheckConstraint(
            "new_stage IN ('Applied', 'In Progress', 'Shortlisted', 'Interview', "
            "'Offer', 'Accepted', 'Rejected', 'Withdrawn', 'Resume Shortlisted', "
            "'Online Assessment', 'Assessment Passed', 'Technical Interview', "
            "'Technical Round 2', 'Managerial Interview', 'HR Interview', "
            "'Offer Received', 'Reviewing', 'Technical Round', 'HR Round')",
            name="ck_r64_application_history_new_status",
        ),
    )
    id = Column(Integer, primary_key=True, index=True)
    application_id = Column(Integer, ForeignKey("job_applications.id", ondelete="CASCADE"), nullable=False, index=True)
    previous_stage = Column(String(30), nullable=True)
    new_stage = Column(String(30), nullable=False)
    changed_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    notes = Column(Text, nullable=True)
    changed_at = Column(DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False)


Index(
    "ix_job_applications_user_applied",
    JobApplication.user_id,
    JobApplication.applied_at.desc(),
)
Index(
    "ix_job_applications_user_status",
    JobApplication.user_id,
    JobApplication.status,
)
