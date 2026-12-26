import logging
from datetime import UTC, datetime
from time import monotonic
from typing import Callable

from sqlalchemy.orm import Session

from app.clients.greenhouse_client import GreenhouseBoardUnavailableError
from app.db.init_db import ensure_skill_tables
from app.models.job import Job
from app.repositories.job_repository import JobRepository
from app.services.company_service import CompanyService
from app.services.job_fetch_service import JobFetchService
from app.services.job_provider import JobProviderError, safe_log_value
from app.services.job_service import JobService

logger = logging.getLogger(__name__)


class JobSyncService:
    """Synchronize companies with one recoverable transaction per company."""

    def __init__(
        self,
        db: Session,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        self.db = db
        self.clock = clock
        self.company_service = CompanyService(db)
        self.job_fetch_service = JobFetchService(db, clock=clock)
        self.job_repository = JobRepository(db)
        self.job_service = JobService(self.job_repository, clock=clock)

    def sync_all_jobs(self) -> dict[str, int | float | str]:
        started = monotonic()
        sync_time = self.clock()
        logger.info("Job synchronization started")
        # Fail closed when the deployment migration was not completed. Workers
        # never create or alter schema during a synchronization request.
        ensure_skill_tables()
        companies = self.company_service.get_all_active_companies()
        counts: dict[str, int | float | str] = {
            "companies": len(companies), "new_jobs": 0, "updated_jobs": 0,
            "skipped_duplicates": 0, "inactive_jobs": 0, "failed_companies": 0,
            "unavailable_boards": 0, "possible_duplicates": 0,
            "stale_observations": 0,
        }
        existing_jobs = {
            job.greenhouse_job_id: job for job in self.db.query(Job).all()
        }

        try:
            for company in companies:
                company_label = safe_log_value(company.name)
                run_id = None
                logger.info("Synchronizing company: %s", company_label)
                try:
                    source = self.job_repository.get_source(
                        self.job_fetch_service.adapter.source_key
                    )
                    if source is None or not source.enabled:
                        raise ValueError("Job source is unavailable or disabled")
                    run_started_at = self.clock()
                    run = self.job_repository.create_ingestion_run(
                        source_id=source.id,
                        scope_key=company.name,
                        started_at=run_started_at,
                    )
                    run_id = run.id
                    # Persist RUNNING before provider I/O. A later failure can
                    # then be recorded without retaining unrelated writes.
                    self.db.commit()
                    result = self.job_fetch_service.fetch_jobs(company, existing_jobs)
                    fetched_job_ids = result.pop("job_ids")
                    is_complete = result.pop("is_complete", True)
                    duplicate_candidates = result.pop("duplicate_candidates", 0)
                    result.pop("scope_key", None)
                    result.pop("source_id", None)
                    completed_at = self.clock()
                    run = self.job_repository.get_ingestion_run(
                        run_id, for_update=True
                    )
                    if run is None or run.status != "RUNNING":
                        raise RuntimeError("Ingestion run evidence is unavailable")
                    marked_inactive = 0
                    if is_complete:
                        marked_inactive = self.job_service.mark_absent_removed(
                            source_id=source.id,
                            company=company.name,
                            observed_external_ids=fetched_job_ids,
                            run_started_at=run.started_at,
                            completed_at=completed_at,
                        )
                    run.status = "COMPLETED"
                    run.is_complete = is_complete
                    run.completed_at = completed_at
                    run.observed_count = len(fetched_job_ids)
                    run.created_count = result["created"]
                    run.updated_count = result["updated"]
                    company.last_scraped_at = completed_at
                    self.db.commit()
                    counts["inactive_jobs"] += marked_inactive
                    counts["possible_duplicates"] += duplicate_candidates
                    for key in ("created", "updated", "skipped", "stale"):
                        counts[{"created": "new_jobs", "updated": "updated_jobs", "skipped": "skipped_duplicates", "stale": "stale_observations"}[key]] += result.get(key, 0)
                    logger.info("Company %s synchronized: %s new, %s updated, %s duplicate jobs skipped", company_label, result["created"], result["updated"], result["skipped"])
                except GreenhouseBoardUnavailableError:
                    self.db.rollback()
                    self._fail_run(run_id)
                    existing_jobs = {job.greenhouse_job_id: job for job in self.db.query(Job).all()}
                    counts["failed_companies"] += 1
                    counts["unavailable_boards"] += 1
                    logger.warning("Greenhouse board unavailable for %s; skipped without deactivating historical jobs.", company_label)
                except JobProviderError as error:
                    self.db.rollback()
                    self._fail_run(run_id)
                    existing_jobs = {job.greenhouse_job_id: job for job in self.db.query(Job).all()}
                    counts["failed_companies"] += 1
                    logger.warning(
                        "Provider synchronization failed for %s: code=%s retryable=%s",
                        company_label,
                        error.code,
                        error.retryable,
                    )
                except Exception:
                    # Mandatory after any database exception: keep subsequent
                    # companies from inheriting PostgreSQL's aborted state.
                    self.db.rollback()
                    self._fail_run(run_id)
                    existing_jobs = {job.greenhouse_job_id: job for job in self.db.query(Job).all()}
                    counts["failed_companies"] += 1
                    logger.exception("Company synchronization failed: %s", company_label)
        finally:
            self.job_fetch_service.close()

        counts["completed_at"] = sync_time.isoformat()
        counts["duration_seconds"] = round(monotonic() - started, 2)
        logger.info(
            "Job synchronization completed: %s new, %s updated, %s inactive, %s duplicate jobs skipped, duration=%ss",
            counts["new_jobs"], counts["updated_jobs"], counts["inactive_jobs"], counts["skipped_duplicates"], counts["duration_seconds"],
        )
        return counts

    def _fail_run(self, run_id: int | None) -> None:
        if run_id is None:
            return
        try:
            run = self.job_repository.get_ingestion_run(run_id, for_update=True)
            if run is not None and run.status == "RUNNING":
                run.status = "FAILED"
                run.is_complete = False
                run.completed_at = self.clock()
                self.db.commit()
        except Exception:
            self.db.rollback()
            logger.exception("Failed to finalize ingestion-run evidence")
