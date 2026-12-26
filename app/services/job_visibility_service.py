"""Single fail-closed candidate visibility boundary for employer-owned jobs."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, exists, or_
from sqlalchemy.orm import Query, Session

from app.core.config import settings
from app.models.employer_job import EmployerJobPublication
from app.models.job import Job, JobStatus
from app.models.organization import Organization


def _utc(value: datetime | None) -> datetime:
    instant = value or datetime.now(UTC)
    if instant.tzinfo is None:
        raise ValueError("Job visibility timestamps must be timezone-aware")
    return instant.astimezone(UTC)


def verification_cutoff(now: datetime | None = None) -> datetime:
    return _utc(now) - timedelta(days=settings.EMPLOYER_VERIFICATION_VALIDITY_DAYS)


def candidate_job_visibility_condition(now: datetime | None = None):
    """Keep imports compatible while requiring live eligibility for employer jobs."""
    instant = _utc(now)
    cutoff = verification_cutoff(instant)
    has_publication = exists().where(EmployerJobPublication.job_id == Job.id)
    eligible_publication = exists().where(
        and_(
            EmployerJobPublication.job_id == Job.id,
            EmployerJobPublication.organization_id == Organization.id,
            EmployerJobPublication.lifecycle_status == "PUBLISHED",
            EmployerJobPublication.eligibility_verified_at
            == Organization.verification_changed_at,
            Organization.lifecycle_status == "ACTIVE",
            Organization.verification_status == "VERIFIED",
            Organization.verification_changed_at > cutoff,
            Organization.verification_changed_at <= instant,
            Job.status == JobStatus.ACTIVE,
        )
    )
    return or_(~has_publication, eligible_publication)


def candidate_visible_jobs(query: Query, now: datetime | None = None) -> Query:
    return query.filter(candidate_job_visibility_condition(now))


def candidate_visible_job(
    db: Session, *, job_id: int, now: datetime | None = None
) -> Job | None:
    return (
        candidate_visible_jobs(db.query(Job), now)
        .filter(Job.id == job_id, Job.status == JobStatus.ACTIVE)
        .first()
    )
