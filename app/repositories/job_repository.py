from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.job import (
    Job,
    JobIngestionRun,
    JobSource,
    JobSourceRecord,
    JobVersion,
)


class JobRepository:

    def __init__(self, db: Session):
        self.db = db

    def get_by_greenhouse_job_id(self, greenhouse_job_id: str):
        return (
            self.db.query(Job)
            .join(JobSourceRecord, JobSourceRecord.job_id == Job.id)
            .join(JobSource, JobSource.id == JobSourceRecord.source_id)
            .filter(
                JobSource.source_key == "greenhouse",
                JobSourceRecord.external_job_id == greenhouse_job_id,
            )
            .first()
        )

    def get_source(self, source_key: str) -> JobSource | None:
        return (
            self.db.query(JobSource)
            .filter(JobSource.source_key == source_key)
            .one_or_none()
        )

    def get_source_record(
        self,
        source_id: int,
        external_job_id: str,
        *,
        for_update: bool = False,
    ) -> JobSourceRecord | None:
        query = self.db.query(JobSourceRecord).filter(
            JobSourceRecord.source_id == source_id,
            JobSourceRecord.external_job_id == external_job_id,
        )
        if for_update:
            query = query.with_for_update()
        return query.one_or_none()

    def next_version_number(self, source_record_id: int) -> int:
        current = (
            self.db.query(func.max(JobVersion.version_number))
            .filter(JobVersion.source_record_id == source_record_id)
            .scalar()
        )
        return int(current or 0) + 1

    def source_records_for_scope(
        self, source_id: int, company: str
    ) -> list[JobSourceRecord]:
        return (
            self.db.query(JobSourceRecord)
            .join(Job, Job.id == JobSourceRecord.job_id)
            .filter(
                JobSourceRecord.source_id == source_id,
                Job.company == company,
            )
            .with_for_update()
            .all()
        )

    def create_ingestion_run(
        self, *, source_id: int, scope_key: str, started_at
    ) -> JobIngestionRun:
        run = JobIngestionRun(
            source_id=source_id,
            scope_key=scope_key,
            status="RUNNING",
            is_complete=False,
            started_at=started_at,
            observed_count=0,
            created_count=0,
            updated_count=0,
        )
        self.db.add(run)
        self.db.flush()
        return run

    def get_ingestion_run(
        self, run_id: int, *, for_update: bool = False
    ) -> JobIngestionRun | None:
        query = self.db.query(JobIngestionRun).filter(JobIngestionRun.id == run_id)
        if for_update:
            query = query.with_for_update()
        return query.one_or_none()

    def has_weak_cross_source_match(
        self,
        *,
        source_id: int,
        company: str,
        title: str,
        location: str,
    ) -> bool:
        """Report an exact weak fingerprint match without granting merge authority."""
        return (
            self.db.query(Job.id)
            .join(JobSourceRecord, JobSourceRecord.job_id == Job.id)
            .filter(
                JobSourceRecord.source_id != source_id,
                func.lower(func.trim(Job.company)) == company.casefold().strip(),
                func.lower(func.trim(Job.title)) == title.casefold().strip(),
                func.lower(func.trim(Job.location)) == location.casefold().strip(),
            )
            .first()
            is not None
        )

    def get_by_id(self, job_id: int):
        """
        Returns a single job by its database ID.
        """
        return (
            self.db.query(Job)
            .filter(Job.id == job_id)
            .first()
        )

    def get_all(self):
        return (
            self.db.query(Job)
            .order_by(Job.created_at.desc())
            .all()
        )

    def create(self, job: Job):
        self.db.add(job)
        self.db.commit()
        self.db.refresh(job)
        return job

    def add(self, job: Job):
        """Stage a job for the caller's batch transaction."""
        self.db.add(job)

    def add_idempotently(self, *entities: object) -> None:
        """Insert related identity rows atomically without aborting outer work."""
        try:
            with self.db.begin_nested():
                self.db.add_all(entities)
                self.db.flush()
        except IntegrityError:
            # The outer transaction remains usable; the caller resolves the
            # now-existing record by its provider identity.
            raise

    def update(self):
        self.db.commit()

    def delete(self, job: Job):
        self.db.delete(job)
        self.db.commit()

    def search_by_title(self, keyword: str):
        return (
            self.db.query(Job)
            .filter(Job.title.ilike(f"%{keyword}%"))
            .all()
        )

    def search_by_company(self, company: str):
        return (
            self.db.query(Job)
            .filter(Job.company.ilike(f"%{company}%"))
            .all()
        )

    def count(self):
        return self.db.query(Job).count()
