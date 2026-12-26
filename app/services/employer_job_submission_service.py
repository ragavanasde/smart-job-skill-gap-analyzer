"""R10.3 candidate-controlled consent, withdrawal and disclosure boundary."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import hashlib
import json
import re
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.employer_job import (
    EmployerJobPublication,
    EmployerJobSubmission,
    EmployerJobSubmissionDisclosure,
    EmployerJobSubmissionEvent,
    EmployerJobSubmissionIdempotency,
)
from app.models.job import Job, JobStatus
from app.models.job_application import JobApplication
from app.models.organization import Organization
from app.models.resume_history import ResumeHistory
from app.models.user import User
from app.repositories.employer_job_submission_repository import (
    EmployerJobSubmissionRepository,
)
from app.services.organization_authorization_service import (
    OrganizationPermission,
    authorize_organization,
)
from app.services.organization_lifecycle_service import recruitment_capability_eligible


CONSENT_POLICY_VERSION = "r10.3-v1"
SUPPORTED_CONSENT_POLICY_VERSIONS = frozenset({CONSENT_POLICY_VERSION})
_IDEMPOTENCY_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,99}$")
_DIGEST = re.compile(r"^[0-9a-f]{64}$")
_MATERIAL_SCOPES = {
    "SELECTED_RESUME": ("identity_contact", "selected_resume"),
    "BOUNDED_PROFILE": ("identity_contact", "bounded_profile"),
}
_CONCURRENT_CONSTRAINTS = frozenset(
    {
        "uq_r103_submissions_public_id",
        "uq_r103_submissions_identity",
        "uq_r103_submissions_job_candidate",
        "uq_r103_disclosures_submission",
        "uq_r103_events_version",
        "uq_r103_idempotency_key",
        "uq_r104_cases_submission",
        "uq_r104_events_version",
    }
)


@dataclass(frozen=True)
class SubmissionResult:
    submission: EmployerJobSubmission
    event: EmployerJobSubmissionEvent
    created: bool
    disclosure_available: bool


@dataclass(frozen=True)
class AuthorizedDisclosure:
    submission_public_id: UUID
    job_id: int
    material_kind: str
    payload: dict[str, object]
    resume_history_id: int | None
    resume_content_hash: str | None


def _utc(now: datetime | None) -> datetime:
    instant = now or datetime.now(UTC)
    if instant.tzinfo is None:
        raise ValueError("Submission timestamps must be timezone-aware")
    return instant.astimezone(UTC)


def _canonical_hash(value: object) -> str:
    encoded = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str
    )
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _concurrent_constraint(exc: IntegrityError) -> bool:
    diagnostic = getattr(exc.orig, "diag", None)
    return getattr(diagnostic, "constraint_name", None) in _CONCURRENT_CONSTRAINTS


def _key(value: str) -> str:
    if not isinstance(value, str) or _IDEMPOTENCY_KEY.fullmatch(value) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid idempotency key")
    return value


def _consent(policy_version: str, scopes: list[str], material_kind: str) -> tuple[str, list[str]]:
    policy = policy_version.strip() if isinstance(policy_version, str) else ""
    kind = material_kind.strip().upper() if isinstance(material_kind, str) else ""
    expected = _MATERIAL_SCOPES.get(kind)
    if policy not in SUPPORTED_CONSENT_POLICY_VERSIONS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Unsupported consent policy")
    if expected is None or not isinstance(scopes, list) or tuple(scopes) != expected:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid consent scopes")
    return kind, list(expected)


def _validated_disclosure_payload(value: object) -> dict[str, object]:
    if not isinstance(value, dict) or set(value) - {
        "display_name",
        "contact_email",
        "headline",
        "skills",
    }:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "Disclosure policy violation")
    display_name = value.get("display_name")
    contact_email = value.get("contact_email")
    headline = value.get("headline")
    skills = value.get("skills")
    if (
        not isinstance(display_name, str)
        or not 1 <= len(display_name) <= 120
        or not isinstance(contact_email, str)
        or not 3 <= len(contact_email) <= 254
        or (headline is not None and (not isinstance(headline, str) or not 1 <= len(headline) <= 160))
        or (
            skills is not None
            and (
                not isinstance(skills, list)
                or len(skills) > 50
                or any(
                    not isinstance(item, str)
                    or not 1 <= len(item) <= 80
                    or item != item.strip()
                    for item in skills
                )
            )
        )
    ):
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "Disclosure policy violation")
    return dict(value)


def _publication_identity(db: Session, public_id: UUID) -> tuple[int, int] | None:
    return (
        db.query(EmployerJobPublication.organization_id, EmployerJobPublication.id)
        .filter(EmployerJobPublication.public_id == public_id)
        .one_or_none()
    )


def _eligible_locked_publication(
    db: Session, *, public_id: UUID, now: datetime
) -> tuple[Organization, EmployerJobPublication, Job]:
    identity = _publication_identity(db, public_id)
    if identity is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job publication is unavailable")
    organization = (
        db.query(Organization)
        .filter(Organization.id == identity[0])
        .populate_existing()
        .with_for_update()
        .one()
    )
    publication = (
        db.query(EmployerJobPublication)
        .filter(
            EmployerJobPublication.id == identity[1],
            EmployerJobPublication.organization_id == organization.id,
            EmployerJobPublication.public_id == public_id,
        )
        .populate_existing()
        .with_for_update()
        .one_or_none()
    )
    if publication is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job publication is unavailable")
    job = (
        db.query(Job)
        .filter(Job.id == publication.job_id)
        .populate_existing()
        .with_for_update()
        .one()
    )
    if (
        publication.lifecycle_status != "PUBLISHED"
        or publication.eligibility_verified_at != organization.verification_changed_at
        or job.status != JobStatus.ACTIVE
        or not recruitment_capability_eligible(organization, now=now)
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job publication is unavailable")
    return organization, publication, job


def _event(
    submission: EmployerJobSubmission,
    *,
    actor_user_id: int,
    event_type: str,
    from_status: str | None,
    from_version: int | None,
    to_status: str,
    to_version: int,
    payload_hash: str,
    now: datetime,
) -> EmployerJobSubmissionEvent:
    return EmployerJobSubmissionEvent(
        organization_id=submission.organization_id,
        submission_id=submission.id,
        publication_id=submission.publication_id,
        job_id=submission.job_id,
        candidate_user_id=submission.candidate_user_id,
        actor_user_id=actor_user_id,
        event_type=event_type,
        from_status=from_status,
        to_status=to_status,
        from_version=from_version,
        to_version=to_version,
        consent_policy_version=submission.consent_policy_version,
        consent_scopes=submission.consent_scopes,
        material_kind=submission.material_kind,
        selected_resume_history_id_at_consent=(
            submission.selected_resume_history_id_at_consent
        ),
        material_digest=submission.material_digest,
        candidate_application_id_at_consent=(
            submission.candidate_application_id_at_consent
        ),
        payload_hash=payload_hash,
        occurred_at=now,
    )


def _result_from_idempotency(
    db: Session,
    *,
    organization_id: int,
    candidate_user_id: int,
    operation: str,
    idempotency_key: str,
    payload_hash: str,
) -> SubmissionResult | None:
    record = EmployerJobSubmissionRepository.idempotency_for_update(
        db,
        organization_id=organization_id,
        candidate_user_id=candidate_user_id,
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
    submission = (
        db.query(EmployerJobSubmission)
        .filter(EmployerJobSubmission.id == record.submission_id)
        .populate_existing()
        .one()
    )
    event = EmployerJobSubmissionRepository.event_for_version(
        db, submission_id=record.submission_id, version=record.result_state_version
    )
    return SubmissionResult(
        submission=submission,
        event=event,
        created=False,
        disclosure_available=_current_disclosure_available(
            db, submission=submission
        ),
    )


def _current_disclosure_available(
    db: Session,
    *,
    submission: EmployerJobSubmission,
    now: datetime | None = None,
    require_current_eligibility: bool = False,
) -> bool:
    if submission.status != "ACTIVE":
        return False
    disclosure = EmployerJobSubmissionRepository.disclosure(
        db, submission_id=submission.id
    )
    if disclosure is None:
        return False
    if disclosure.material_kind == "SELECTED_RESUME" and (
        db.query(ResumeHistory.id)
        .filter(
            ResumeHistory.id == disclosure.resume_history_id,
            ResumeHistory.user_id == submission.candidate_user_id,
            ResumeHistory.content_hash == disclosure.resume_content_hash,
            ResumeHistory.available(),
        )
        .scalar()
        is None
    ):
        return False
    if not require_current_eligibility:
        return True
    publication = db.get(EmployerJobPublication, submission.publication_id)
    organization = db.get(Organization, submission.organization_id)
    job = db.get(Job, submission.job_id)
    return bool(
        publication is not None
        and organization is not None
        and job is not None
        and publication.lifecycle_status == "PUBLISHED"
        and publication.eligibility_verified_at
        == organization.verification_changed_at
        and job.status == JobStatus.ACTIVE
        and recruitment_capability_eligible(organization, now=_utc(now))
    )


def submit_candidate(
    db: Session,
    *,
    actor: User,
    publication_public_id: UUID,
    consent_policy_version: str,
    consent_scopes: list[str],
    material_kind: str,
    resume_history_id: int | None,
    candidate_application_id: int | None,
    idempotency_key: str,
    now: datetime | None = None,
) -> SubmissionResult:
    instant = _utc(now)
    key = _key(idempotency_key)
    kind, scopes = _consent(consent_policy_version, consent_scopes, material_kind)
    if (kind == "SELECTED_RESUME") != (resume_history_id is not None):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid selected material")
    organization, publication, _job = _eligible_locked_publication(
        db, public_id=publication_public_id, now=instant
    )
    existing = EmployerJobSubmissionRepository.submission_for_update(
        db,
        organization_id=organization.id,
        publication_id=publication.id,
        candidate_user_id=actor.id,
    )
    request_hash = _canonical_hash(
        {
            "operation": "SUBMIT",
            "publication_public_id": str(publication_public_id),
            "consent_policy_version": consent_policy_version,
            "consent_scopes": scopes,
            "material_kind": kind,
            "resume_history_id": resume_history_id,
            "candidate_application_id": candidate_application_id,
        }
    )
    # An exact retry only rechecks current publication eligibility and candidate
    # authority. Candidate-owned tracker or resume metadata may legitimately
    # have been removed after the original atomic consent transaction.
    repeated = _result_from_idempotency(
        db,
        organization_id=organization.id,
        candidate_user_id=actor.id,
        operation="SUBMIT",
        idempotency_key=key,
        payload_hash=request_hash,
    )
    if repeated is not None:
        return repeated
    if existing is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "A submission already exists")
    tracker = None
    if candidate_application_id is not None:
        tracker = (
            db.query(JobApplication)
            .filter(
                JobApplication.id == candidate_application_id,
                JobApplication.user_id == actor.id,
                JobApplication.job_id == publication.job_id,
            )
            .with_for_update()
            .one_or_none()
        )
        if tracker is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Application is unavailable")
    resume = None
    if kind == "SELECTED_RESUME":
        resume = (
            db.query(ResumeHistory)
            .filter(
                ResumeHistory.id == resume_history_id,
                ResumeHistory.user_id == actor.id,
                ResumeHistory.available(),
            )
            .with_for_update()
            .one_or_none()
        )
        if resume is None or not resume.content_hash or _DIGEST.fullmatch(resume.content_hash) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Resume is unavailable")
    disclosure_payload = _validated_disclosure_payload(
        {
            "display_name": actor.full_name,
            "contact_email": actor.email,
        }
    )
    disclosure_hash = _canonical_hash(disclosure_payload)
    material_digest = resume.content_hash if resume is not None else disclosure_hash
    submission = EmployerJobSubmission(
        public_id=uuid4(),
        organization_id=organization.id,
        publication_id=publication.id,
        draft_id=publication.draft_id,
        job_id=publication.job_id,
        candidate_user_id=actor.id,
        status="ACTIVE",
        state_version=1,
        consent_policy_version=consent_policy_version,
        consent_scopes=scopes,
        material_kind=kind,
        selected_resume_history_id_at_consent=resume_history_id,
        material_digest=material_digest,
        candidate_application_id_at_consent=(tracker.id if tracker else None),
        consented_at=instant,
        created_at=instant,
        updated_at=instant,
    )
    try:
        with db.begin_nested():
            db.add(submission)
            db.flush()
            disclosure = EmployerJobSubmissionDisclosure(
                organization_id=organization.id,
                submission_id=submission.id,
                candidate_user_id=actor.id,
                disclosure_payload=disclosure_payload,
                material_kind=kind,
                resume_history_id=resume_history_id,
                resume_content_hash=resume.content_hash if resume else None,
                payload_hash=disclosure_hash,
                created_at=instant,
            )
            event = _event(
                submission,
                actor_user_id=actor.id,
                event_type="CONSENTED",
                from_status=None,
                from_version=None,
                to_status="ACTIVE",
                to_version=1,
                payload_hash=request_hash,
                now=instant,
            )
            db.add_all(
                [
                    disclosure,
                    event,
                    EmployerJobSubmissionIdempotency(
                        organization_id=organization.id,
                        candidate_user_id=actor.id,
                        operation="SUBMIT",
                        idempotency_key=key,
                        payload_hash=request_hash,
                        submission_id=submission.id,
                        result_state_version=1,
                        created_at=instant,
                    ),
                ]
            )
            from app.services.employer_recruitment_service import (
                create_case_for_submission,
            )

            create_case_for_submission(
                db,
                submission=submission,
                payload_hash=request_hash,
                now=instant,
            )
            db.flush()
    except IntegrityError as exc:
        if not _concurrent_constraint(exc):
            raise
        repeated = _result_from_idempotency(
            db,
            organization_id=organization.id,
            candidate_user_id=actor.id,
            operation="SUBMIT",
            idempotency_key=key,
            payload_hash=request_hash,
        )
        if repeated is not None:
            return repeated
        raise HTTPException(
            status.HTTP_409_CONFLICT, "A submission already exists"
        ) from exc
    return SubmissionResult(
        submission=submission,
        event=event,
        created=True,
        disclosure_available=True,
    )


def withdraw_candidate_submission(
    db: Session,
    *,
    actor: User,
    submission_public_id: UUID,
    expected_state_version: int,
    idempotency_key: str,
    now: datetime | None = None,
) -> SubmissionResult:
    instant = _utc(now)
    key = _key(idempotency_key)
    identity = (
        db.query(
            EmployerJobSubmission.organization_id,
            EmployerJobSubmission.publication_id,
            EmployerJobSubmission.job_id,
        )
        .filter(
            EmployerJobSubmission.public_id == submission_public_id,
            EmployerJobSubmission.candidate_user_id == actor.id,
        )
        .one_or_none()
    )
    if identity is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Submission is unavailable")
    publication = (
        db.query(EmployerJobPublication)
        .filter(
            EmployerJobPublication.id == identity.publication_id,
            EmployerJobPublication.organization_id == identity.organization_id,
        )
        .with_for_update()
        .one()
    )
    db.query(Job).filter(Job.id == identity.job_id).with_for_update().one()
    submission = EmployerJobSubmissionRepository.owned_public_submission_for_update(
        db, public_id=submission_public_id, candidate_user_id=actor.id
    )
    if submission is None or submission.publication_id != publication.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Submission is unavailable")
    request_hash = _canonical_hash(
        {
            "operation": "WITHDRAW",
            "submission_public_id": str(submission_public_id),
            "expected_state_version": expected_state_version,
        }
    )
    repeated = _result_from_idempotency(
        db,
        organization_id=submission.organization_id,
        candidate_user_id=actor.id,
        operation="WITHDRAW",
        idempotency_key=key,
        payload_hash=request_hash,
    )
    if repeated is not None:
        return repeated
    if submission.status != "ACTIVE" or submission.state_version != expected_state_version:
        raise HTTPException(status.HTTP_409_CONFLICT, "Submission state changed")
    if instant <= submission.updated_at:
        raise HTTPException(status.HTTP_409_CONFLICT, "Submission timestamp is stale")
    try:
        with db.begin_nested():
            disclosure = EmployerJobSubmissionRepository.disclosure(
                db, submission_id=submission.id
            )
            if disclosure is not None:
                db.delete(disclosure)
                db.flush()
            previous_version = submission.state_version
            submission.status = "WITHDRAWN"
            submission.state_version = previous_version + 1
            submission.withdrawn_at = instant
            submission.updated_at = instant
            event = _event(
                submission,
                actor_user_id=actor.id,
                event_type="WITHDRAWN",
                from_status="ACTIVE",
                from_version=previous_version,
                to_status="WITHDRAWN",
                to_version=submission.state_version,
                payload_hash=request_hash,
                now=instant,
            )
            db.add_all(
                [
                    event,
                    EmployerJobSubmissionIdempotency(
                        organization_id=submission.organization_id,
                        candidate_user_id=actor.id,
                        operation="WITHDRAW",
                        idempotency_key=key,
                        payload_hash=request_hash,
                        submission_id=submission.id,
                        result_state_version=submission.state_version,
                        created_at=instant,
                    ),
                ]
            )
            from app.services.employer_recruitment_service import (
                freeze_case_after_withdrawal,
            )

            freeze_case_after_withdrawal(
                db,
                submission=submission,
                actor_user_id=actor.id,
                payload_hash=request_hash,
                now=instant,
            )
            db.flush()
    except IntegrityError as exc:
        if not _concurrent_constraint(exc):
            raise
        repeated = _result_from_idempotency(
            db,
            organization_id=submission.organization_id,
            candidate_user_id=actor.id,
            operation="WITHDRAW",
            idempotency_key=key,
            payload_hash=request_hash,
        )
        if repeated is not None:
            return repeated
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Submission state changed"
        ) from exc
    return SubmissionResult(
        submission=submission,
        event=event,
        created=False,
        disclosure_available=False,
    )


def candidate_submission_receipt(
    db: Session,
    *,
    actor: User,
    submission_public_id: UUID,
    now: datetime | None = None,
) -> SubmissionResult:
    submission = EmployerJobSubmissionRepository.owned_public_submission(
        db, public_id=submission_public_id, candidate_user_id=actor.id
    )
    if submission is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Submission is unavailable")
    event = EmployerJobSubmissionRepository.event_for_version(
        db, submission_id=submission.id, version=submission.state_version
    )
    return SubmissionResult(
        submission=submission,
        event=event,
        created=False,
        disclosure_available=_current_disclosure_available(
            db,
            submission=submission,
            now=now,
            require_current_eligibility=True,
        ),
    )


def candidate_submission_receipts(
    db: Session, *, actor: User, now: datetime | None = None
) -> list[SubmissionResult]:
    """List only the authenticated candidate's minimal submission receipts."""
    return [
        SubmissionResult(
            submission=submission,
            event=EmployerJobSubmissionRepository.event_for_version(
                db,
                submission_id=submission.id,
                version=submission.state_version,
            ),
            created=False,
            disclosure_available=_current_disclosure_available(
                db,
                submission=submission,
                now=now,
                require_current_eligibility=True,
            ),
        )
        for submission in EmployerJobSubmissionRepository.owned_submissions(
            db, candidate_user_id=actor.id
        )
    ]


def authorize_internal_disclosure(
    db: Session,
    *,
    actor: User,
    organization_public_id: UUID,
    submission_public_id: UUID,
    now: datetime | None = None,
) -> AuthorizedDisclosure:
    """Authorize one uncached allowlisted disclosure; no public route calls this yet."""
    instant = _utc(now)
    access = authorize_organization(
        db,
        user_id=actor.id,
        organization_public_id=organization_public_id,
        permission=OrganizationPermission.MANAGE_JOB_PUBLICATIONS,
        for_update=True,
    )
    if not recruitment_capability_eligible(access.organization, now=instant):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Submission is unavailable")
    identity = (
        db.query(
            EmployerJobSubmission.publication_id,
            EmployerJobSubmission.job_id,
            EmployerJobSubmission.id,
        )
        .filter(
            EmployerJobSubmission.public_id == submission_public_id,
            EmployerJobSubmission.organization_id == access.organization.id,
        )
        .one_or_none()
    )
    if identity is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Submission is unavailable")
    publication = (
        db.query(EmployerJobPublication)
        .filter(
            EmployerJobPublication.id == identity.publication_id,
            EmployerJobPublication.organization_id == access.organization.id,
        )
        .populate_existing()
        .with_for_update()
        .one_or_none()
    )
    if publication is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Submission is unavailable")
    db.query(Job).filter(Job.id == identity.job_id).with_for_update().one()
    submission = (
        db.query(EmployerJobSubmission)
        .filter(
            EmployerJobSubmission.id == identity.id,
            EmployerJobSubmission.organization_id == access.organization.id,
            EmployerJobSubmission.status == "ACTIVE",
        )
        .populate_existing()
        .with_for_update()
        .one_or_none()
    )
    if (
        submission is None
        or publication.lifecycle_status != "PUBLISHED"
        or publication.eligibility_verified_at
        != access.organization.verification_changed_at
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Submission is unavailable")
    disclosure = (
        db.query(EmployerJobSubmissionDisclosure)
        .filter(EmployerJobSubmissionDisclosure.submission_id == submission.id)
        .with_for_update()
        .one_or_none()
    )
    if disclosure is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Submission is unavailable")
    if disclosure.material_kind == "SELECTED_RESUME":
        resume = (
            db.query(ResumeHistory)
            .filter(
                ResumeHistory.id == disclosure.resume_history_id,
                ResumeHistory.user_id == submission.candidate_user_id,
                ResumeHistory.content_hash == disclosure.resume_content_hash,
                ResumeHistory.available(),
            )
            .with_for_update()
            .one_or_none()
        )
        if resume is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Submission is unavailable")
    payload = _validated_disclosure_payload(disclosure.disclosure_payload)
    return AuthorizedDisclosure(
        submission_public_id=submission.public_id,
        job_id=submission.job_id,
        material_kind=disclosure.material_kind,
        payload=payload,
        resume_history_id=disclosure.resume_history_id,
        resume_content_hash=disclosure.resume_content_hash,
    )
