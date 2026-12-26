from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Callable
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy.exc import IntegrityError

from app.models.job import Job, JobSourceRecord, JobStatus, JobVersion
from app.repositories.job_repository import JobRepository
from app.services.job_provider import (
    JobProviderPayloadError,
    NormalizedJobObservation,
    weak_job_fingerprint,
)


SOURCE_LIFECYCLE_STATES = frozenset(
    {"ACTIVE", "INACTIVE", "CLOSED", "EXPIRED", "REMOVED"}
)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def normalize_job_url(value: str | None) -> str:
    """Remove tracking-only URL data without changing meaningful parameters."""
    raw = (value or "").strip()
    if not raw:
        return ""
    parsed = urlsplit(raw)
    if not parsed.scheme or not parsed.netloc:
        return raw
    query = [
        (key, item)
        for key, item in parse_qsl(parsed.query, keep_blank_values=True)
        if not (key.casefold().startswith("utm_") or key.casefold() in {"gclid", "fbclid", "mc_cid", "mc_eid"})
    ]
    return urlunsplit((parsed.scheme.casefold(), parsed.netloc.casefold(), parsed.path or "/", urlencode(query, doseq=True), ""))


def job_identity(job_data: dict, company_name: str) -> str:
    """Provider ID is authoritative; URL fallback keeps incomplete feeds idempotent."""
    provider_id = job_data.get("id")
    if provider_id not in (None, ""):
        return str(provider_id)
    normalized_url = normalize_job_url(job_data.get("absolute_url"))
    digest_source = "|".join((company_name.casefold().strip(), normalized_url, str(job_data.get("title") or "").casefold().strip()))
    return f"fallback:{hashlib.sha256(digest_source.encode()).hexdigest()[:48]}"


def job_snapshot(values: dict) -> dict:
    inactive_at = values.get("inactive_at")
    status = values.get("status")
    return {
        "title": values["title"],
        "company": values["company"],
        "location": values["location"],
        "department": values.get("department"),
        "employment_type": values.get("employment_type"),
        "description": values["description"],
        "url": values["url"],
        "status": status.value if hasattr(status, "value") else str(status),
        "inactive_at": inactive_at.isoformat() if hasattr(inactive_at, "isoformat") else None,
        "source_status": values.get("source_status", "ACTIVE"),
    }


def job_content_hash(values: dict) -> tuple[dict, str]:
    snapshot = job_snapshot(values)
    payload = json.dumps(
        snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return snapshot, hashlib.sha256(payload.encode("utf-8")).hexdigest()


class JobService:

    def __init__(
        self,
        repository: JobRepository,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        self.repository = repository
        self.clock = clock

    def save_job(
        self,
        job_data: dict,
        company_name: str,
        existing_jobs: dict,
        *,
        source_key: str = "greenhouse",
    ):
        external_job_id = job_identity(job_data, company_name)
        if not external_job_id or external_job_id != external_job_id.strip():
            raise ValueError("Job source identity is blank or non-canonical")
        source = self.repository.get_source(source_key)
        if source is None or not source.enabled:
            raise ValueError("Job source is unavailable or disabled")
        location_data = job_data.get("location") or {}
        location = location_data.get("name", "Unknown") if isinstance(location_data, dict) else str(location_data)
        departments = job_data.get("departments") or []
        department_names = [
            department.get("name", "")
            for department in departments
            if isinstance(department, dict)
        ]
        metadata = job_data.get("metadata") or []
        employment_type = "Unknown"
        if isinstance(metadata, list):
            for item in metadata:
                if isinstance(item, dict) and "employment" in item.get("name", "").lower():
                    employment_type = str(item.get("value") or "Unknown")
                    break
        elif isinstance(metadata, dict):
            employment_value = metadata.get("Employment Type")
            if isinstance(employment_value, list) and employment_value:
                employment_type = str(employment_value[0].get("value") or "Unknown") if isinstance(employment_value[0], dict) else str(employment_value[0])
            elif employment_value:
                employment_type = str(employment_value)

        values = {
            "title": job_data.get("title") or "Untitled job",
            "company": company_name,
            "location": location or "Unknown",
            "department": ", ".join(name for name in department_names if name) or "Unknown",
            "employment_type": employment_type,
            "description": job_data.get("content") or "",
            "url": normalize_job_url(job_data.get("absolute_url")),
            "status": JobStatus.ACTIVE,
            "inactive_at": None,
        }

        observation = NormalizedJobObservation(
            source_key=source_key,
            external_job_id=external_job_id,
            title=values["title"],
            company=values["company"],
            location=values["location"],
            department=values["department"],
            employment_type=values["employment_type"],
            description=values["description"],
            canonical_url=values["url"],
            source_posted_at=None,
            source_updated_at=None,
            weak_fingerprint=weak_job_fingerprint(
                company=values["company"],
                title=values["title"],
                location=values["location"],
            ),
        )
        return self.save_observation(observation, existing_jobs)

    def save_observation(
        self,
        observation: NormalizedJobObservation,
        existing_jobs: dict,
        *,
        observed_at: datetime | None = None,
    ) -> str:
        source_key = observation.source_key
        external_job_id = observation.external_job_id
        if not isinstance(observation.source_status, str):
            raise JobProviderPayloadError(
                "invalid_lifecycle", "Provider lifecycle state is invalid"
            )
        source_status = observation.source_status.upper()
        if source_status not in SOURCE_LIFECYCLE_STATES:
            raise JobProviderPayloadError(
                "invalid_lifecycle", "Provider lifecycle state is invalid"
            )
        source = self.repository.get_source(source_key)
        if source is None or not source.enabled:
            raise ValueError("Job source is unavailable or disabled")
        observed_at = _as_utc(observed_at or self.clock())
        record = self.repository.get_source_record(
            source.id, external_job_id, for_update=True
        )
        existing = record.job if record is not None else None
        inactive_at = None
        if source_status != "ACTIVE":
            inactive_at = (
                existing.inactive_at
                if existing is not None
                and existing.status == JobStatus.INACTIVE
                and record.source_status == source_status
                else observed_at
            )
        values = {
            "title": observation.title,
            "company": observation.company,
            "location": observation.location,
            "department": observation.department,
            "employment_type": observation.employment_type,
            "description": observation.description,
            "url": observation.canonical_url,
            "status": (
                JobStatus.ACTIVE
                if source_status == "ACTIVE"
                else JobStatus.INACTIVE
            ),
            "inactive_at": inactive_at,
            "source_status": source_status,
        }
        snapshot_values = dict(values)
        values.pop("source_status")
        snapshot, content_hash = job_content_hash(
            snapshot_values | {"source_status": source_status}
        )

        if existing is None:
            if record is not None:
                raise ValueError("Job source identity points to deleted historical evidence")
            job = Job(
                greenhouse_job_id=external_job_id,
                created_at=observed_at,
                **values,
            )
            try:
                with self.repository.db.begin_nested():
                    self.repository.db.add(job)
                    self.repository.db.flush()
                    record = JobSourceRecord(
                        source_id=source.id,
                        external_job_id=external_job_id,
                        job_id=job.id,
                        canonical_url=values["url"] or None,
                        payload_hash=content_hash,
                        source_status=source_status,
                        source_posted_at=observation.source_posted_at,
                        source_updated_at=observation.source_updated_at,
                        first_seen_at=observed_at,
                        last_seen_at=observed_at,
                        removed_at=(
                            observed_at if source_status == "REMOVED" else None
                        ),
                        is_legacy_backfill=False,
                        created_at=observed_at,
                        updated_at=observed_at,
                    )
                    self.repository.db.add(record)
                    self.repository.db.flush()
                    self.repository.db.add(
                        JobVersion(
                            job_id=job.id,
                            source_record_id=record.id,
                            version_number=1,
                            content_hash=content_hash,
                            snapshot=snapshot,
                            observed_at=observed_at,
                            is_legacy_backfill=False,
                        )
                    )
                    self.repository.db.flush()
            except IntegrityError:
                # The source-scoped unique identity, rather than a global
                # provider ID, selects the concurrent winner.
                record = self.repository.get_source_record(
                    source.id, external_job_id, for_update=True
                )
                if record is None or record.job is None:
                    raise
                existing = record.job
                return self._update_existing(
                    existing,
                    record,
                    values,
                    snapshot,
                    content_hash,
                    observed_at,
                    existing_jobs,
                    source_key,
                    external_job_id,
                    observation,
                )
            existing_jobs[self.cache_key(source_key, external_job_id)] = job
            return "created"

        return self._update_existing(
            existing,
            record,
            values,
            snapshot,
            content_hash,
            observed_at,
            existing_jobs,
            source_key,
            external_job_id,
            observation,
        )

    @staticmethod
    def cache_key(source_key: str, external_job_id: str):
        return external_job_id if source_key == "greenhouse" else (source_key, external_job_id)

    def _update_existing(
        self,
        existing: Job,
        record: JobSourceRecord,
        values: dict,
        snapshot: dict,
        content_hash: str,
        observed_at: datetime,
        existing_jobs: dict,
        source_key: str,
        external_job_id: str,
        observation: NormalizedJobObservation,
    ) -> str:
        existing_jobs[self.cache_key(source_key, external_job_id)] = existing
        changed = any(
            getattr(existing, field) != value for field, value in values.items()
        ) or record.source_status != observation.source_status.upper()
        incoming_updated = observation.source_updated_at
        current_updated = record.source_updated_at
        if incoming_updated is not None:
            incoming_updated = _as_utc(incoming_updated)
        if current_updated is not None:
            current_updated = _as_utc(current_updated)
        if current_updated is not None and incoming_updated is not None:
            if incoming_updated < current_updated:
                return "stale"
            if incoming_updated == current_updated and changed:
                raise JobProviderPayloadError(
                    "conflicting_update",
                    "Provider returned conflicting evidence for one update timestamp",
                )
        elif current_updated is not None and incoming_updated is None and changed:
            return "stale"
        elif (
            current_updated is None
            and incoming_updated is None
            and observed_at < _as_utc(record.last_seen_at)
        ):
            return "stale"

        latest_seen = max(_as_utc(record.last_seen_at), observed_at)
        record.last_seen_at = latest_seen
        record.updated_at = max(_as_utc(record.updated_at), observed_at)
        record.canonical_url = values["url"] or None
        prior_source_status = record.source_status
        record.source_status = observation.source_status.upper()
        record.removed_at = (
            observed_at if record.source_status == "REMOVED" else None
        )
        if observation.source_posted_at is not None:
            record.source_posted_at = observation.source_posted_at
        if observation.source_updated_at is not None:
            record.source_updated_at = observation.source_updated_at
        if not changed:
            return "skipped"

        for field, value in values.items():
            setattr(existing, field, value)
        if prior_source_status != record.source_status:
            snapshot = dict(snapshot)
            snapshot["lifecycle_observed_at"] = observed_at.isoformat()
            payload = json.dumps(
                snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False
            )
            content_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        record.payload_hash = content_hash
        if not self.repository.db.query(JobVersion.id).filter(
            JobVersion.source_record_id == record.id,
            JobVersion.content_hash == content_hash,
        ).first():
            self.repository.db.add(
                JobVersion(
                    job_id=existing.id,
                    source_record_id=record.id,
                    version_number=self.repository.next_version_number(record.id),
                    content_hash=content_hash,
                    snapshot=snapshot,
                    observed_at=observed_at,
                    is_legacy_backfill=False,
                )
            )
        self.repository.db.flush()
        return "updated"

    def mark_absent_removed(
        self,
        *,
        source_id: int,
        company: str,
        observed_external_ids: set[str],
        run_started_at: datetime,
        completed_at: datetime,
    ) -> int:
        """Apply authoritative absence without regressing a newer concurrent run."""
        removed = 0
        run_started_at = _as_utc(run_started_at)
        completed_at = _as_utc(completed_at)
        for record in self.repository.source_records_for_scope(source_id, company):
            if (
                record.external_job_id in observed_external_ids
                or record.job is None
                or _as_utc(record.last_seen_at) > run_started_at
                or record.source_status == "REMOVED"
            ):
                continue
            job = record.job
            job.status = JobStatus.INACTIVE
            job.inactive_at = completed_at
            record.source_status = "REMOVED"
            record.removed_at = completed_at
            record.updated_at = max(_as_utc(record.updated_at), completed_at)
            snapshot, content_hash = job_content_hash(
                {
                    "title": job.title,
                    "company": job.company,
                    "location": job.location,
                    "department": job.department,
                    "employment_type": job.employment_type,
                    "description": job.description,
                    "url": job.url,
                    "status": job.status,
                    "inactive_at": job.inactive_at,
                    "source_status": "REMOVED",
                }
            )
            snapshot["lifecycle_observed_at"] = completed_at.isoformat()
            payload = json.dumps(
                snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False
            )
            content_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()
            record.payload_hash = content_hash
            if not self.repository.db.query(JobVersion.id).filter(
                JobVersion.source_record_id == record.id,
                JobVersion.content_hash == content_hash,
            ).first():
                self.repository.db.add(
                    JobVersion(
                        job_id=job.id,
                        source_record_id=record.id,
                        version_number=self.repository.next_version_number(record.id),
                        content_hash=content_hash,
                        snapshot=snapshot,
                        observed_at=completed_at,
                        is_legacy_backfill=False,
                    )
                )
            removed += 1
        self.repository.db.flush()
        return removed
