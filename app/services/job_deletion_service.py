"""Transactional preservation for administrator job deletion."""

from sqlalchemy.orm import Session

from app.models.job import Job
from app.models.job_application import JobApplication


def lock_job_for_deletion(db: Session, job_id: int) -> Job | None:
    return (
        db.query(Job)
        .filter(Job.id == job_id)
        .with_for_update()
        .first()
    )


def preserve_applications_before_job_deletion(db: Session, job: Job) -> int:
    """Detach owned applications after preserving immutable display evidence."""
    applications = (
        db.query(JobApplication)
        .filter(JobApplication.job_id == job.id)
        .order_by(JobApplication.id)
        .with_for_update()
        .all()
    )
    snapshots = {
        "custom_company_name": job.company,
        "custom_job_title": job.title,
        "custom_location": job.location,
        "custom_job_url": job.url,
    }
    for application in applications:
        for field, value in snapshots.items():
            if getattr(application, field) is None:
                setattr(application, field, value)
        application.job_id = None
    db.flush()
    return len(applications)
