"""R10.2 verified employer publication and lifecycle operations."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import hashlib
import ipaddress
import json
import re
from urllib.parse import parse_qsl, urlsplit, urlunsplit
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.employer_job import (
    EmployerJobDraft,
    EmployerJobDraftRevision,
    EmployerJobPublication,
    EmployerJobPublicationEvent,
    EmployerJobPublicationIdempotency,
)
from app.models.job import Job, JobSourceRecord, JobStatus, JobVersion
from app.models.organization import Organization, OrganizationAuditEvent
from app.models.user import User
from app.repositories.employer_job_draft_repository import EmployerJobDraftRepository
from app.repositories.employer_job_publication_repository import (
    EmployerJobPublicationRepository,
)
from app.services.job_service import job_content_hash
from app.services.organization_authorization_service import (
    OrganizationPermission,
    authorize_organization,
)
from app.services.organization_lifecycle_service import recruitment_capability_eligible


_IDEMPOTENCY_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,99}$")
_REASON_CODE = re.compile(r"^[A-Z][A-Z0-9_]{1,79}$")
_HOSTNAME = re.compile(
    r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"
    r"[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?$"
)
_SENSITIVE_QUERY_MARKERS = ("token", "secret", "password", "otp", "authorization")


@dataclass(frozen=True)
class PublicationResult:
    publication: EmployerJobPublication
    revision: EmployerJobDraftRevision
    event: EmployerJobPublicationEvent
    created: bool


def list_publications(
    db: Session, *, actor: User, organization_public_id: UUID
) -> list[PublicationResult]:
    """Return current tenant publication state without weakening mutation locks."""
    access = authorize_organization(
        db,
        user_id=actor.id,
        organization_public_id=organization_public_id,
        permission=OrganizationPermission.READ_JOB_PUBLICATIONS,
    )
    results: list[PublicationResult] = []
    for publication in EmployerJobPublicationRepository.publications_for_organization(
        db, organization_id=access.organization.id
    ):
        event = EmployerJobPublicationRepository.event_for_version(
            db,
            publication_id=publication.id,
            version=publication.state_version,
        )
        revision = EmployerJobPublicationRepository.revision_by_id(
            db, publication.current_revision_id
        )
        results.append(
            PublicationResult(
                publication=publication,
                revision=revision,
                event=event,
                created=False,
            )
        )
    return results


def _utc(value: datetime | None) -> datetime:
    instant = value or datetime.now(UTC)
    if instant.tzinfo is None:
        raise ValueError("Employer publication timestamps must be timezone-aware")
    return instant.astimezone(UTC)


def _key(value: str) -> str:
    if not isinstance(value, str) or _IDEMPOTENCY_KEY.fullmatch(value) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid idempotency key")
    return value


def _reason(value: str) -> str:
    normalized = value.strip().upper()
    if _REASON_CODE.fullmatch(normalized) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid reason code")
    return normalized


def _safe_url(value: object) -> str:
    raw = value.strip() if isinstance(value, str) else ""
    if not raw or len(raw) > 500 or any(ord(character) < 32 for character in raw):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid application URL")
    parsed = urlsplit(raw)
    host = (parsed.hostname or "").casefold().rstrip(".")
    if (
        parsed.scheme.casefold() != "https"
        or not host
        or parsed.username is not None
        or parsed.password is not None
        or parsed.fragment
        or host == "localhost"
        or host.endswith((".localhost", ".local", ".internal", ".invalid"))
    ):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid application URL")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        address_literal = False
    else:
        address_literal = True
    query_keys = {key.casefold() for key, _ in parse_qsl(parsed.query)}
    if (
        address_literal
        or _HOSTNAME.fullmatch(host) is None
        or any(
            marker in key
            for key in query_keys
            for marker in _SENSITIVE_QUERY_MARKERS
        )
    ):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid application URL")
    try:
        port = parsed.port
    except ValueError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid application URL") from None
    netloc = host if port in (None, 443) else f"{host}:{port}"
    return urlunsplit(("https", netloc, parsed.path or "/", parsed.query, ""))


def _validated_snapshot(revision: EmployerJobDraftRevision) -> dict[str, str | None]:
    snapshot = revision.snapshot
    if not isinstance(snapshot, dict):
        raise HTTPException(status.HTTP_409_CONFLICT, "Job draft content is unavailable")
    title = str(snapshot.get("title") or "").strip()
    location = str(snapshot.get("location") or "").strip()
    description = str(snapshot.get("description") or "").strip()
    department = str(snapshot.get("department") or "").strip() or None
    employment_type = str(snapshot.get("employment_type") or "").strip() or None
    if (
        not title
        or len(title) > 255
        or not location
        or len(location) > 255
        or not description
        or len(description) > 50_000
        or len(department or "") > 255
        or len(employment_type or "") > 100
    ):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid job content")
    return {
        "title": title,
        "location": location,
        "description": description,
        "department": department,
        "employment_type": employment_type,
        "application_url": _safe_url(snapshot.get("application_url")),
    }


def _payload_hash(**values: object) -> str:
    encoded = json.dumps(values, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _require_eligible(organization: Organization, *, now: datetime) -> None:
    if not recruitment_capability_eligible(organization, now=now):
        raise HTTPException(status.HTTP_409_CONFLICT, "Organization is not publication eligible")


def _compatibility_values(
    *,
    snapshot: dict[str, str | None],
    organization: Organization,
    job_status: JobStatus,
    source_status: str,
    inactive_at: datetime | None,
    observed_at: datetime,
) -> tuple[dict[str, object], dict, str]:
    values: dict[str, object] = {
        "title": snapshot["title"],
        "company": organization.display_name,
        "location": snapshot["location"],
        "department": snapshot["department"],
        "employment_type": snapshot["employment_type"],
        "description": snapshot["description"],
        "url": snapshot["application_url"],
        "status": job_status,
        "inactive_at": inactive_at,
        "source_status": source_status,
    }
    evidence, content_hash = job_content_hash(values)
    evidence["lifecycle_observed_at"] = observed_at.isoformat()
    encoded = json.dumps(evidence, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return values, evidence, hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _update_compatibility(
    db: Session,
    *,
    publication: EmployerJobPublication,
    revision: EmployerJobDraftRevision,
    organization: Organization,
    source_status: str,
    now: datetime,
) -> None:
    job = db.query(Job).filter(Job.id == publication.job_id).with_for_update().one()
    record = EmployerJobPublicationRepository.source_record_for_update(
        db, publication=publication
    )
    snapshot = _validated_snapshot(revision)
    active = source_status == "ACTIVE"
    values, evidence, content_hash = _compatibility_values(
        snapshot=snapshot,
        organization=organization,
        job_status=JobStatus.ACTIVE if active else JobStatus.INACTIVE,
        source_status=source_status,
        inactive_at=None if active else now,
        observed_at=now,
    )
    for field, value in values.items():
        if field != "source_status":
            setattr(job, field, value)
    record.canonical_url = str(values["url"])
    record.payload_hash = content_hash
    record.source_status = source_status
    record.source_updated_at = now
    record.last_seen_at = max(_utc(record.last_seen_at), now)
    record.updated_at = max(_utc(record.updated_at), now)
    next_version = int(
        db.query(func.max(JobVersion.version_number))
        .filter(JobVersion.source_record_id == record.id)
        .scalar()
        or 0
    ) + 1
    db.add(
        JobVersion(
            job_id=job.id,
            source_record_id=record.id,
            version_number=next_version,
            content_hash=content_hash,
            snapshot=evidence,
            observed_at=now,
            is_legacy_backfill=False,
        )
    )


def _event(
    db: Session,
    *,
    publication: EmployerJobPublication,
    revision: EmployerJobDraftRevision,
    actor_user_id: int | None,
    event_type: str,
    from_status: str | None,
    from_version: int | None,
    reason_code: str | None,
    payload_hash: str,
    now: datetime,
) -> EmployerJobPublicationEvent:
    event = EmployerJobPublicationEvent(
        organization_id=publication.organization_id,
        publication_id=publication.id,
        draft_id=publication.draft_id,
        job_id=publication.job_id,
        revision_id=revision.id,
        actor_user_id=actor_user_id,
        event_type=event_type,
        from_status=from_status,
        to_status=publication.lifecycle_status,
        from_version=from_version,
        to_version=publication.state_version,
        reason_code=reason_code,
        payload_hash=payload_hash,
        occurred_at=now,
    )
    db.add(event)
    db.flush()
    return event


def _audit(
    db: Session,
    *,
    publication: EmployerJobPublication,
    actor_user_id: int | None,
    event_type: str,
    revision: EmployerJobDraftRevision,
    now: datetime,
) -> None:
    db.add(
        OrganizationAuditEvent(
            organization_id=publication.organization_id,
            actor_user_id=actor_user_id,
            event_type=f"JOB_PUBLICATION_{event_type}",
            outcome="SUCCESS",
            redacted_metadata={
                "publication_public_id": str(publication.public_id),
                "job_id": publication.job_id,
                "draft_version": revision.version_number,
                "state_version": publication.state_version,
                "state": publication.lifecycle_status,
            },
            occurred_at=now,
        )
    )


def _replay(
    db: Session,
    *,
    organization_id: int,
    actor_user_id: int,
    operation: str,
    idempotency_key: str,
    payload_hash: str,
) -> PublicationResult | None:
    record = EmployerJobPublicationRepository.idempotency_for_update(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        operation=operation,
        idempotency_key=idempotency_key,
    )
    if record is None:
        return None
    if record.payload_hash != payload_hash:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Idempotency key was already used for different content",
        )
    publication = db.get(EmployerJobPublication, record.publication_id)
    event = EmployerJobPublicationRepository.event_for_version(
        db,
        publication_id=record.publication_id,
        version=record.result_state_version,
    )
    revision = EmployerJobPublicationRepository.revision_by_id(db, event.revision_id)
    return PublicationResult(
        publication=publication, revision=revision, event=event, created=False
    )


def _record_idempotency(
    db: Session,
    *,
    publication: EmployerJobPublication,
    actor_user_id: int,
    operation: str,
    idempotency_key: str,
    payload_hash: str,
    now: datetime,
) -> None:
    db.add(
        EmployerJobPublicationIdempotency(
            organization_id=publication.organization_id,
            actor_user_id=actor_user_id,
            operation=operation,
            idempotency_key=idempotency_key,
            payload_hash=payload_hash,
            publication_id=publication.id,
            result_state_version=publication.state_version,
            created_at=now,
        )
    )


def publish_draft(
    db: Session,
    *,
    actor: User,
    organization_public_id: UUID,
    draft_public_id: UUID,
    expected_draft_version: int,
    idempotency_key: str,
    now: datetime | None = None,
) -> PublicationResult:
    instant = _utc(now)
    key = _key(idempotency_key)
    access = authorize_organization(
        db,
        user_id=actor.id,
        organization_public_id=organization_public_id,
        permission=OrganizationPermission.MANAGE_JOB_PUBLICATIONS,
        for_update=True,
    )
    _require_eligible(access.organization, now=instant)
    draft = EmployerJobDraftRepository.draft_for_update(
        db, organization_id=access.organization.id, public_id=draft_public_id
    )
    if draft is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job draft is unavailable")
    publication = EmployerJobPublicationRepository.publication_by_draft_for_update(
        db, organization_id=access.organization.id, draft_id=draft.id
    )
    request_hash = _payload_hash(
        operation="PUBLISH",
        draft_public_id=draft_public_id,
        expected_draft_version=expected_draft_version,
    )
    repeated = _replay(
        db,
        organization_id=access.organization.id,
        actor_user_id=actor.id,
        operation="PUBLISH",
        idempotency_key=key,
        payload_hash=request_hash,
    )
    if repeated is not None:
        return repeated
    if draft.current_version != expected_draft_version:
        raise HTTPException(status.HTTP_409_CONFLICT, "Job draft version is stale")
    if publication is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Job draft is already published")
    revision = EmployerJobPublicationRepository.current_revision(db, draft=draft)
    snapshot = _validated_snapshot(revision)
    source = EmployerJobPublicationRepository.source_for_update(db)
    if (
        source is None
        or not source.enabled
        or source.adapter_kind != "first_party_employer"
        or source.authorization_status != "FIRST_PARTY"
    ):
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Employer publication source is unavailable")
    public_id = uuid4()
    external_id = f"employer:{public_id}"
    values, evidence, content_hash = _compatibility_values(
        snapshot=snapshot,
        organization=access.organization,
        job_status=JobStatus.ACTIVE,
        source_status="ACTIVE",
        inactive_at=None,
        observed_at=instant,
    )
    job_values = {key: value for key, value in values.items() if key != "source_status"}
    job = Job(greenhouse_job_id=external_id, created_at=instant, **job_values)
    db.add(job)
    db.flush()
    record = JobSourceRecord(
        source_id=source.id,
        external_job_id=external_id,
        job_id=job.id,
        canonical_url=str(snapshot["application_url"]),
        payload_hash=content_hash,
        source_status="ACTIVE",
        source_posted_at=instant,
        source_updated_at=instant,
        first_seen_at=instant,
        last_seen_at=instant,
        removed_at=None,
        is_legacy_backfill=False,
        created_at=instant,
        updated_at=instant,
    )
    db.add(record)
    db.flush()
    db.add(
        JobVersion(
            job_id=job.id,
            source_record_id=record.id,
            version_number=1,
            content_hash=content_hash,
            snapshot=evidence,
            observed_at=instant,
            is_legacy_backfill=False,
        )
    )
    publication = EmployerJobPublication(
        public_id=public_id,
        organization_id=access.organization.id,
        draft_id=draft.id,
        job_id=job.id,
        current_revision_id=revision.id,
        lifecycle_status="PUBLISHED",
        state_version=1,
        eligibility_verified_at=_utc(access.organization.verification_changed_at),
        created_by_user_id=actor.id,
        updated_by_user_id=actor.id,
        published_at=instant,
        created_at=instant,
        updated_at=instant,
    )
    db.add(publication)
    db.flush()
    event = _event(
        db,
        publication=publication,
        revision=revision,
        actor_user_id=actor.id,
        event_type="PUBLISHED",
        from_status=None,
        from_version=None,
        reason_code=None,
        payload_hash=request_hash,
        now=instant,
    )
    _record_idempotency(
        db,
        publication=publication,
        actor_user_id=actor.id,
        operation="PUBLISH",
        idempotency_key=key,
        payload_hash=request_hash,
        now=instant,
    )
    _audit(db, publication=publication, actor_user_id=actor.id, event_type="PUBLISHED", revision=revision, now=instant)
    db.flush()
    return PublicationResult(publication=publication, revision=revision, event=event, created=True)


def _locked_publication_context(
    db: Session,
    *,
    organization_id: int,
    publication_public_id: UUID,
):
    identity = (
        db.query(EmployerJobPublication.draft_id)
        .filter(
            EmployerJobPublication.organization_id == organization_id,
            EmployerJobPublication.public_id == publication_public_id,
        )
        .scalar()
    )
    if identity is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job publication is unavailable")
    draft = (
        db.query(EmployerJobDraft)
        .filter_by(id=identity, organization_id=organization_id)
        .with_for_update()
        .one()
    )
    publication = EmployerJobPublicationRepository.publication_for_update(
        db, organization_id=organization_id, public_id=publication_public_id
    )
    if publication is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job publication is unavailable")
    return draft, publication


def update_publication(
    db: Session,
    *,
    actor: User,
    organization_public_id: UUID,
    publication_public_id: UUID,
    expected_draft_version: int,
    expected_state_version: int,
    idempotency_key: str,
    now: datetime | None = None,
) -> PublicationResult:
    return _advance_publication(
        db,
        actor=actor,
        organization_public_id=organization_public_id,
        publication_public_id=publication_public_id,
        expected_draft_version=expected_draft_version,
        expected_state_version=expected_state_version,
        idempotency_key=idempotency_key,
        operation="CONTENT_UPDATE",
        reason_code="CONTENT_UPDATED",
        now=now,
    )


def close_publication(
    db: Session,
    *,
    actor: User,
    organization_public_id: UUID,
    publication_public_id: UUID,
    expected_draft_version: int,
    expected_state_version: int,
    idempotency_key: str,
    reason_code: str,
    now: datetime | None = None,
) -> PublicationResult:
    return _advance_publication(
        db,
        actor=actor,
        organization_public_id=organization_public_id,
        publication_public_id=publication_public_id,
        expected_draft_version=expected_draft_version,
        expected_state_version=expected_state_version,
        idempotency_key=idempotency_key,
        operation="CLOSE",
        reason_code=reason_code,
        now=now,
    )


def reactivate_publication(
    db: Session,
    *,
    actor: User,
    organization_public_id: UUID,
    publication_public_id: UUID,
    expected_draft_version: int,
    expected_state_version: int,
    idempotency_key: str,
    reason_code: str,
    now: datetime | None = None,
) -> PublicationResult:
    return _advance_publication(
        db,
        actor=actor,
        organization_public_id=organization_public_id,
        publication_public_id=publication_public_id,
        expected_draft_version=expected_draft_version,
        expected_state_version=expected_state_version,
        idempotency_key=idempotency_key,
        operation="REACTIVATE",
        reason_code=reason_code,
        now=now,
    )


def _advance_publication(
    db: Session,
    *,
    actor: User,
    organization_public_id: UUID,
    publication_public_id: UUID,
    expected_draft_version: int,
    expected_state_version: int,
    idempotency_key: str,
    operation: str,
    reason_code: str,
    now: datetime | None,
) -> PublicationResult:
    instant = _utc(now)
    key = _key(idempotency_key)
    reason = _reason(reason_code)
    access = authorize_organization(
        db,
        user_id=actor.id,
        organization_public_id=organization_public_id,
        permission=OrganizationPermission.MANAGE_JOB_PUBLICATIONS,
        for_update=True,
    )
    if operation != "CLOSE":
        _require_eligible(access.organization, now=instant)
    draft, publication = _locked_publication_context(
        db,
        organization_id=access.organization.id,
        publication_public_id=publication_public_id,
    )
    request_hash = _payload_hash(
        operation=operation,
        publication_public_id=publication_public_id,
        expected_draft_version=expected_draft_version,
        expected_state_version=expected_state_version,
        reason_code=reason,
    )
    repeated = _replay(
        db,
        organization_id=access.organization.id,
        actor_user_id=actor.id,
        operation=operation,
        idempotency_key=key,
        payload_hash=request_hash,
    )
    if repeated is not None:
        return repeated
    if draft.current_version != expected_draft_version:
        raise HTTPException(status.HTTP_409_CONFLICT, "Job draft version is stale")
    if publication.state_version != expected_state_version:
        raise HTTPException(status.HTTP_409_CONFLICT, "Job publication version is stale")
    if instant <= _utc(publication.updated_at):
        raise HTTPException(status.HTTP_409_CONFLICT, "Job publication timestamp is stale")
    revision = EmployerJobPublicationRepository.current_revision(db, draft=draft)
    _validated_snapshot(revision)
    prior_state = publication.lifecycle_status
    prior_version = publication.state_version
    if operation == "CONTENT_UPDATE":
        if (
            prior_state != "PUBLISHED"
            or _utc(publication.eligibility_verified_at)
            != _utc(access.organization.verification_changed_at)
        ):
            raise HTTPException(status.HTTP_409_CONFLICT, "Job publication requires reactivation")
        destination = "PUBLISHED"
        event_type = "CONTENT_UPDATED"
        source_status = "ACTIVE"
    elif operation == "CLOSE":
        if prior_state not in {"PUBLISHED", "ELIGIBILITY_WITHHELD"}:
            raise HTTPException(status.HTTP_409_CONFLICT, "Job publication is already closed")
        destination = "CLOSED"
        event_type = "CLOSED"
        source_status = "CLOSED"
    else:
        current_epoch = _utc(access.organization.verification_changed_at)
        if prior_state == "PUBLISHED" and _utc(publication.eligibility_verified_at) == current_epoch:
            raise HTTPException(status.HTTP_409_CONFLICT, "Job publication is already active")
        if prior_state not in {"PUBLISHED", "CLOSED", "ELIGIBILITY_WITHHELD"}:
            raise HTTPException(status.HTTP_409_CONFLICT, "Job publication cannot be reactivated")
        destination = "PUBLISHED"
        event_type = "REACTIVATED"
        source_status = "ACTIVE"
        publication.eligibility_verified_at = current_epoch
    publication.current_revision_id = revision.id
    publication.lifecycle_status = destination
    publication.state_version = prior_version + 1
    publication.updated_by_user_id = actor.id
    publication.updated_at = instant
    publication.closed_at = instant if destination == "CLOSED" else None
    publication.eligibility_withheld_at = None
    _update_compatibility(
        db,
        publication=publication,
        revision=revision,
        organization=access.organization,
        source_status=source_status,
        now=instant,
    )
    event = _event(
        db,
        publication=publication,
        revision=revision,
        actor_user_id=actor.id,
        event_type=event_type,
        from_status=prior_state,
        from_version=prior_version,
        reason_code=reason,
        payload_hash=request_hash,
        now=instant,
    )
    _record_idempotency(
        db,
        publication=publication,
        actor_user_id=actor.id,
        operation=operation,
        idempotency_key=key,
        payload_hash=request_hash,
        now=instant,
    )
    _audit(db, publication=publication, actor_user_id=actor.id, event_type=event_type, revision=revision, now=instant)
    db.flush()
    return PublicationResult(publication=publication, revision=revision, event=event, created=False)


def withhold_publications_for_organization(
    db: Session,
    *,
    organization: Organization,
    actor_user_id: int | None,
    reason_code: str,
    now: datetime,
) -> int:
    """Materialize explicit eligibility loss inside the organization transaction."""
    instant = _utc(now)
    reason = _reason(reason_code)
    publications = EmployerJobPublicationRepository.publications_for_organization_update(
        db, organization_id=organization.id
    )
    for publication in publications:
        event_time = max(
            instant,
            _utc(publication.updated_at) + timedelta(microseconds=1),
        )
        revision = EmployerJobPublicationRepository.revision_by_id(
            db, publication.current_revision_id
        )
        prior_version = publication.state_version
        publication.lifecycle_status = "ELIGIBILITY_WITHHELD"
        publication.state_version = prior_version + 1
        publication.updated_by_user_id = actor_user_id or publication.updated_by_user_id
        publication.updated_at = event_time
        publication.closed_at = None
        publication.eligibility_withheld_at = event_time
        evidence_hash = _payload_hash(
            operation="ELIGIBILITY_WITHHELD",
            publication_public_id=publication.public_id,
            prior_version=prior_version,
            reason_code=reason,
        )
        _update_compatibility(
            db,
            publication=publication,
            revision=revision,
            organization=organization,
            source_status="INACTIVE",
            now=event_time,
        )
        _event(
            db,
            publication=publication,
            revision=revision,
            actor_user_id=actor_user_id,
            event_type="ELIGIBILITY_WITHHELD",
            from_status="PUBLISHED",
            from_version=prior_version,
            reason_code=reason,
            payload_hash=evidence_hash,
            now=event_time,
        )
        _audit(
            db,
            publication=publication,
            actor_user_id=actor_user_id,
            event_type="ELIGIBILITY_WITHHELD",
            revision=revision,
            now=event_time,
        )
    db.flush()
    return len(publications)
