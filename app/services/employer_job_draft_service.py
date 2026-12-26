"""Tenant-authorized R10.1 employer job draft operations."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import hashlib
import json
import re
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.employer_job import (
    EmployerJobDraft,
    EmployerJobDraftIdempotency,
    EmployerJobDraftRevision,
)
from app.models.organization import OrganizationAuditEvent
from app.models.user import User
from app.repositories.employer_job_draft_repository import EmployerJobDraftRepository
from app.services.organization_authorization_service import (
    OrganizationPermission,
    authorize_organization,
)
from app.services.catalog_service import CatalogService


_IDEMPOTENCY_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,99}$")


@dataclass(frozen=True)
class DraftResult:
    draft: EmployerJobDraft
    revision: EmployerJobDraftRevision
    created: bool


def _utc(now: datetime | None) -> datetime:
    instant = now or datetime.now(UTC)
    if instant.tzinfo is None:
        raise ValueError("Employer draft timestamps must be timezone-aware")
    return instant.astimezone(UTC)


def _validate_key(value: str) -> str:
    if not isinstance(value, str) or _IDEMPOTENCY_KEY.fullmatch(value) is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid idempotency key"
        )
    return value


def _snapshot(
    *,
    title: str,
    location: str,
    description: str,
    department: str | None,
    employment_type: str | None,
    application_url: str | None = None,
    catalog_occupation_key: str | None = None,
    catalog_source_key: str | None = None,
    catalog_source_version: str | None = None,
    required_skill_keys: list[str] | None = None,
    preferred_skill_keys: list[str] | None = None,
    custom_skills: list[str] | None = None,
) -> tuple[dict, str]:
    def clean_keys(values: list[str] | None, limit: int, message: str) -> list[str]:
        cleaned = sorted({value.strip() for value in (values or []) if value.strip()}, key=str.casefold)
        if len(cleaned) > limit or any(len(value) > 180 for value in cleaned):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, message)
        return cleaned

    custom_by_fold = {
        value.strip().casefold(): value.strip()
        for value in (custom_skills or [])
        if value.strip()
    }
    cleaned_custom = sorted(custom_by_fold.values(), key=lambda value: (value.casefold(), value))
    if len(cleaned_custom) > 16 or any(len(value) > 120 for value in cleaned_custom):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid custom skill selection")
    snapshot: dict = {
        "title": title.strip(),
        "location": location.strip(),
        "description": description.strip(),
        "department": department.strip() if department and department.strip() else None,
        "employment_type": (
            employment_type.strip()
            if employment_type and employment_type.strip()
            else None
        ),
        "application_url": application_url.strip() if application_url else None,
        "catalog_occupation_key": catalog_occupation_key.strip() if catalog_occupation_key else None,
        "catalog_source_key": catalog_source_key.strip() if catalog_source_key else None,
        "catalog_source_version": catalog_source_version.strip() if catalog_source_version else None,
        "required_skill_keys": clean_keys(required_skill_keys, 32, "Invalid required skill selection"),
        "preferred_skill_keys": clean_keys(preferred_skill_keys, 32, "Invalid preferred skill selection"),
        "custom_skills": cleaned_custom,
    }
    if (
        not snapshot["title"]
        or len(snapshot["title"] or "") > 255
        or not snapshot["location"]
        or len(snapshot["location"] or "") > 255
        or not snapshot["description"]
        or len(snapshot["description"] or "") > 50_000
        or len(snapshot["department"] or "") > 255
        or len(snapshot["employment_type"] or "") > 100
        or len(snapshot["application_url"] or "") > 500
    ):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid job draft")
    encoded = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return snapshot, hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def suggest_catalog_draft(
    db: Session,
    *,
    actor: User,
    organization_public_id: UUID,
    occupation_key: str,
    required_skill_keys: list[str] | None = None,
    preferred_skill_keys: list[str] | None = None,
    custom_skills: list[str] | None = None,
) -> dict:
    """Build a bounded source-attributed suggestion without persisting it."""
    authorize_organization(
        db,
        user_id=actor.id,
        organization_public_id=organization_public_id,
        permission=OrganizationPermission.READ_JOB_DRAFTS,
    )
    detail = CatalogService(db).occupation(occupation_key.strip())
    links = detail["skills"]
    by_key = {link["skill_key"]: link for link in links}

    def select(values: list[str] | None, relation: str) -> list[str]:
        requested = {value.strip() for value in (values or []) if value.strip()}
        if not requested:
            requested = {link["skill_key"] for link in links if link["relation_type"] == relation}
        if not requested.issubset(by_key) or any(by_key[key]["relation_type"] != relation for key in requested):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Catalog skill is not eligible for this role")
        return sorted(requested, key=lambda key: (by_key[key]["label"].casefold(), key))

    required = select(required_skill_keys, "REQUIRED")
    preferred = select(preferred_skill_keys, "PREFERRED")
    custom_by_fold = {
        value.strip().casefold(): value.strip()
        for value in (custom_skills or [])
        if value.strip()
    }
    custom = sorted(custom_by_fold.values(), key=lambda value: (value.casefold(), value))
    if len(custom) > 16 or any(len(value) > 120 for value in custom):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid custom skill selection")
    labels = lambda keys: [by_key[key]["label"] for key in keys]
    lines = [f"Role profile: {detail['label']}", "", "Required skills:"]
    lines.extend(f"- {label}" for label in labels(required))
    lines.extend(["", "Preferred skills:"])
    lines.extend(f"- {label}" for label in labels(preferred))
    if custom:
        lines.extend(["", "Additional employer skills:"])
        lines.extend(f"- {value}" for value in custom)
    lines.extend(["", "This editable draft is based on the approved catalog role and does not automate hiring decisions."])
    return {
        "title": detail["label"],
        "location": "Remote",
        "description": "\n".join(lines),
        "department": None,
        "employment_type": None,
        "application_url": None,
        "catalog_occupation_key": detail["occupation_key"],
        "catalog_source_key": detail["source_key"],
        "catalog_source_version": detail["source_version"],
        "required_skill_keys": required,
        "preferred_skill_keys": preferred,
        "custom_skills": custom,
        "suggested_required_skill_keys": required,
        "suggested_preferred_skill_keys": preferred,
        "suggested_required_skill_labels": labels(required),
        "suggested_preferred_skill_labels": labels(preferred),
    }


def _validate_catalog_metadata(
    db: Session,
    *,
    occupation_key: str | None,
    source_key: str | None,
    source_version: str | None,
    required_skill_keys: list[str] | None,
    preferred_skill_keys: list[str] | None,
) -> None:
    if not occupation_key:
        if source_key or source_version or required_skill_keys or preferred_skill_keys:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Catalog provenance is incomplete")
        return
    detail = CatalogService(db).occupation(occupation_key.strip())
    if source_key != detail["source_key"] or source_version != detail["source_version"]:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Catalog provenance does not match the selected role")
    links = {item["skill_key"]: item for item in detail["skills"]}
    required = {value.strip() for value in (required_skill_keys or []) if value.strip()}
    preferred = {value.strip() for value in (preferred_skill_keys or []) if value.strip()}
    if (required & preferred) or not required.issubset(links) or not preferred.issubset(links):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Catalog skills do not match the selected role")
    if any(links[key]["relation_type"] != "REQUIRED" for key in required) or any(links[key]["relation_type"] != "PREFERRED" for key in preferred):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Catalog skill relation does not match the selected role")


def _payload_hash(
    *,
    operation: str,
    snapshot_hash: str,
    draft_public_id: UUID | None = None,
    expected_version: int | None = None,
) -> str:
    payload = {
        "draft_public_id": str(draft_public_id) if draft_public_id else None,
        "expected_version": expected_version,
        "operation": operation,
        "snapshot_hash": snapshot_hash,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _audit(
    db: Session,
    *,
    organization_id: int,
    actor_user_id: int,
    event_type: str,
    draft: EmployerJobDraft,
    revision: EmployerJobDraftRevision,
    now: datetime,
) -> None:
    db.add(
        OrganizationAuditEvent(
            organization_id=organization_id,
            actor_user_id=actor_user_id,
            event_type=event_type,
            outcome="SUCCESS",
            redacted_metadata={
                "draft_public_id": str(draft.public_id),
                "version": revision.version_number,
                "content_hash": revision.content_hash,
            },
            occurred_at=now,
        )
    )


def _idempotent_result(
    db: Session,
    *,
    organization_id: int,
    actor_user_id: int,
    operation: str,
    idempotency_key: str,
    payload_hash: str,
) -> DraftResult | None:
    record = EmployerJobDraftRepository.idempotency_for_update(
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
    draft = db.get(EmployerJobDraft, record.draft_id)
    revision = EmployerJobDraftRepository.revision(
        db, draft_id=record.draft_id, version_number=record.result_version
    )
    return DraftResult(draft=draft, revision=revision, created=False)


def create_draft(
    db: Session,
    *,
    actor: User,
    organization_public_id: UUID,
    idempotency_key: str,
    title: str,
    location: str,
    description: str,
    department: str | None = None,
    employment_type: str | None = None,
    application_url: str | None = None,
    catalog_occupation_key: str | None = None,
    catalog_source_key: str | None = None,
    catalog_source_version: str | None = None,
    required_skill_keys: list[str] | None = None,
    preferred_skill_keys: list[str] | None = None,
    custom_skills: list[str] | None = None,
    now: datetime | None = None,
) -> DraftResult:
    instant = _utc(now)
    key = _validate_key(idempotency_key)
    access = authorize_organization(
        db,
        user_id=actor.id,
        organization_public_id=organization_public_id,
        permission=OrganizationPermission.MANAGE_JOB_DRAFTS,
        for_update=True,
    )
    _validate_catalog_metadata(
        db,
        occupation_key=catalog_occupation_key,
        source_key=catalog_source_key,
        source_version=catalog_source_version,
        required_skill_keys=required_skill_keys,
        preferred_skill_keys=preferred_skill_keys,
    )
    snapshot, content_hash = _snapshot(
        title=title,
        location=location,
        description=description,
        department=department,
        employment_type=employment_type,
        application_url=application_url,
        catalog_occupation_key=catalog_occupation_key,
        catalog_source_key=catalog_source_key,
        catalog_source_version=catalog_source_version,
        required_skill_keys=required_skill_keys,
        preferred_skill_keys=preferred_skill_keys,
        custom_skills=custom_skills,
    )
    request_hash = _payload_hash(operation="CREATE", snapshot_hash=content_hash)
    repeated = _idempotent_result(
        db,
        organization_id=access.organization.id,
        actor_user_id=actor.id,
        operation="CREATE",
        idempotency_key=key,
        payload_hash=request_hash,
    )
    if repeated is not None:
        return repeated

    draft = EmployerJobDraft(
        organization_id=access.organization.id,
        created_by_user_id=actor.id,
        current_version=1,
        created_at=instant,
        updated_at=instant,
    )
    db.add(draft)
    db.flush()
    revision = EmployerJobDraftRevision(
        organization_id=access.organization.id,
        draft_id=draft.id,
        version_number=1,
        content_hash=content_hash,
        snapshot=snapshot,
        created_by_user_id=actor.id,
        created_at=instant,
    )
    db.add(revision)
    db.flush()
    db.add(
        EmployerJobDraftIdempotency(
            organization_id=access.organization.id,
            actor_user_id=actor.id,
            operation="CREATE",
            idempotency_key=key,
            payload_hash=request_hash,
            draft_id=draft.id,
            result_version=1,
            created_at=instant,
        )
    )
    _audit(
        db,
        organization_id=access.organization.id,
        actor_user_id=actor.id,
        event_type="JOB_DRAFT_CREATED",
        draft=draft,
        revision=revision,
        now=instant,
    )
    db.flush()
    return DraftResult(draft=draft, revision=revision, created=True)


def update_draft(
    db: Session,
    *,
    actor: User,
    organization_public_id: UUID,
    draft_public_id: UUID,
    expected_version: int,
    idempotency_key: str,
    title: str,
    location: str,
    description: str,
    department: str | None = None,
    employment_type: str | None = None,
    application_url: str | None = None,
    catalog_occupation_key: str | None = None,
    catalog_source_key: str | None = None,
    catalog_source_version: str | None = None,
    required_skill_keys: list[str] | None = None,
    preferred_skill_keys: list[str] | None = None,
    custom_skills: list[str] | None = None,
    now: datetime | None = None,
) -> DraftResult:
    instant = _utc(now)
    key = _validate_key(idempotency_key)
    if expected_version < 1:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid expected version")
    access = authorize_organization(
        db,
        user_id=actor.id,
        organization_public_id=organization_public_id,
        permission=OrganizationPermission.MANAGE_JOB_DRAFTS,
        for_update=True,
    )
    _validate_catalog_metadata(
        db,
        occupation_key=catalog_occupation_key,
        source_key=catalog_source_key,
        source_version=catalog_source_version,
        required_skill_keys=required_skill_keys,
        preferred_skill_keys=preferred_skill_keys,
    )
    snapshot, content_hash = _snapshot(
        title=title,
        location=location,
        description=description,
        department=department,
        employment_type=employment_type,
        application_url=application_url,
        catalog_occupation_key=catalog_occupation_key,
        catalog_source_key=catalog_source_key,
        catalog_source_version=catalog_source_version,
        required_skill_keys=required_skill_keys,
        preferred_skill_keys=preferred_skill_keys,
        custom_skills=custom_skills,
    )
    request_hash = _payload_hash(
        operation="UPDATE",
        snapshot_hash=content_hash,
        draft_public_id=draft_public_id,
        expected_version=expected_version,
    )
    draft = EmployerJobDraftRepository.draft_for_update(
        db,
        organization_id=access.organization.id,
        public_id=draft_public_id,
    )
    if draft is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job draft is unavailable")
    repeated = _idempotent_result(
        db,
        organization_id=access.organization.id,
        actor_user_id=actor.id,
        operation="UPDATE",
        idempotency_key=key,
        payload_hash=request_hash,
    )
    if repeated is not None:
        return repeated
    if draft.current_version != expected_version:
        raise HTTPException(status.HTTP_409_CONFLICT, "Job draft version is stale")
    if instant <= draft.updated_at:
        raise HTTPException(status.HTTP_409_CONFLICT, "Job draft timestamp is stale")

    next_version = expected_version + 1
    draft.current_version = next_version
    draft.updated_at = instant
    revision = EmployerJobDraftRevision(
        organization_id=access.organization.id,
        draft_id=draft.id,
        version_number=next_version,
        content_hash=content_hash,
        snapshot=snapshot,
        created_by_user_id=actor.id,
        created_at=instant,
    )
    db.add(revision)
    db.flush()
    db.add(
        EmployerJobDraftIdempotency(
            organization_id=access.organization.id,
            actor_user_id=actor.id,
            operation="UPDATE",
            idempotency_key=key,
            payload_hash=request_hash,
            draft_id=draft.id,
            result_version=next_version,
            created_at=instant,
        )
    )
    _audit(
        db,
        organization_id=access.organization.id,
        actor_user_id=actor.id,
        event_type="JOB_DRAFT_REVISED",
        draft=draft,
        revision=revision,
        now=instant,
    )
    db.flush()
    return DraftResult(draft=draft, revision=revision, created=False)


def list_drafts(
    db: Session, *, actor: User, organization_public_id: UUID
) -> list[DraftResult]:
    access = authorize_organization(
        db,
        user_id=actor.id,
        organization_public_id=organization_public_id,
        permission=OrganizationPermission.READ_JOB_DRAFTS,
    )
    rows = EmployerJobDraftRepository.current_for_organization(
        db, organization_id=access.organization.id
    )
    return [DraftResult(draft=draft, revision=revision, created=False) for draft, revision in rows]


def get_draft_revisions(
    db: Session,
    *,
    actor: User,
    organization_public_id: UUID,
    draft_public_id: UUID,
) -> list[EmployerJobDraftRevision]:
    access = authorize_organization(
        db,
        user_id=actor.id,
        organization_public_id=organization_public_id,
        permission=OrganizationPermission.READ_JOB_DRAFTS,
    )
    revisions = EmployerJobDraftRepository.revisions_for_organization_draft(
        db,
        organization_id=access.organization.id,
        draft_public_id=draft_public_id,
    )
    if revisions is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job draft is unavailable")
    return revisions
