from datetime import UTC, datetime
from typing import Callable

from sqlalchemy.orm import Session

from app.clients.greenhouse_client import GreenhouseClient
from app.repositories.job_repository import JobRepository
from app.models.job import Job, JobSkill
from app.services.job_service import JobService
from app.services.job_provider import (
    GreenhouseJobAdapter,
    JobProviderAdapter,
    JobProviderPayloadError,
)
from app.jobs.job_skill_extractor import JobSkillExtractor


class JobFetchService:

    def __init__(
        self,
        db: Session,
        adapter: JobProviderAdapter | None = None,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        self.client = GreenhouseClient() if adapter is None else None
        self.adapter = adapter or GreenhouseJobAdapter(self.client)
        self.job_repository = JobRepository(db)
        self.clock = clock
        self.job_service = JobService(self.job_repository, clock=clock)
        self.skill_extractor = JobSkillExtractor()

    def fetch_jobs(self, company, existing_jobs: dict | None = None):
        if existing_jobs is None:
            existing_jobs = {
                job.greenhouse_job_id: job
                for job in self.job_repository.get_all()
            }
        source = self.job_repository.get_source(self.adapter.source_key)
        if source is None:
            raise ValueError("Job source is unavailable or disabled")
        batch = self.adapter.fetch(company, source)
        if batch.source_key != source.source_key:
            raise JobProviderPayloadError(
                "source_mismatch", "Provider returned a mismatched source identity"
            )
        if batch.scope_key != company.name:
            raise JobProviderPayloadError(
                "scope_mismatch", "Provider returned a mismatched ingestion scope"
            )
        if batch.is_complete and batch.next_cursor is not None:
            raise JobProviderPayloadError(
                "pagination_mismatch", "Provider pagination state is invalid"
            )
        counts = {
            "created": 0,
            "updated": 0,
            "skipped": 0,
            "stale": 0,
            "duplicate_candidates": 0,
            "job_ids": set(),
            "is_complete": batch.is_complete,
            "scope_key": batch.scope_key,
            "source_id": source.id,
        }
        observed_at = self.clock()
        for observation in batch.observations:
            if observation.source_key != batch.source_key:
                raise JobProviderPayloadError(
                    "source_mismatch", "Provider returned a mismatched source identity"
                )
            identity = observation.external_job_id
            counts["job_ids"].add(identity)
            if self.job_repository.has_weak_cross_source_match(
                source_id=source.id,
                company=observation.company,
                title=observation.title,
                location=observation.location,
            ):
                counts["duplicate_candidates"] += 1
            result = self.job_service.save_observation(
                observation, existing_jobs, observed_at=observed_at
            )
            cache_key = self.job_service.cache_key(batch.source_key, identity)
            saved_job = existing_jobs[cache_key]
            self._store_skills(
                saved_job,
                self.skill_extractor.extract_skills(
                    observation.description, db=self.job_repository.db
                ),
            )
            counts[result] += 1
        return counts

    def _store_skills(self, job: Job, skills: list[str]) -> int:
        """Persist extracted canonical skills without duplicate join rows."""
        existing = {
            row.skill_name.casefold()
            for row in self.job_repository.db.query(JobSkill)
            .filter(JobSkill.job_id == job.id)
            .all()
        }
        added = 0
        for skill in skills:
            if skill.casefold() not in existing:
                self.job_repository.db.add(JobSkill(job_id=job.id, skill_name=skill))
                existing.add(skill.casefold())
                added += 1
        return added

    def close(self):
        self.adapter.close()
