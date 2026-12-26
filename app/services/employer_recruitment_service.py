"""R10.4 tenant recruitment access and human-review transitions."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import hashlib
import ipaddress
import json
import re
from urllib.parse import urlsplit, urlunsplit
from uuid import UUID, uuid4

from fastapi import HTTPException, Request, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.employer_job import (
    EmployerJobPublication,
    EmployerJobSubmission,
    EmployerJobSubmissionDisclosure,
    EmployerRecruitmentAccessEvent,
    EmployerRecruitmentCase,
    EmployerRecruitmentEvent,
    EmployerRecruitmentIdempotency,
)
from app.models.job import Job, JobStatus
from app.models.organization import Organization, OrganizationAuditEvent
from app.models.resume_history import ResumeHistory
from app.models.user import User
from app.repositories.employer_recruitment_repository import (
    EmployerRecruitmentRepository,
)
from app.services.mfa_step_up_service import (
    lock_authentication_context,
    require_recent_totp_context,
)
from app.services.organization_authorization_service import (
    OrganizationAccess,
    OrganizationPermission,
    authorize_organization,
)
from app.services.organization_lifecycle_service import recruitment_capability_eligible


ACCESS_ALLOWLIST_VERSION = "r10.4-v1"
MAX_APPLICANT_PAGE_SIZE = 50
_IDEMPOTENCY_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{7,99}$")
_HOSTNAME = re.compile(
    r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"
    r"[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?$"
)
_STAGES = frozenset(
    {"SUBMITTED", "UNDER_REVIEW", "SHORTLISTED", "INTERVIEW", "OFFER", "HIRED", "REJECTED"}
)
_CONCURRENT_CONSTRAINTS = frozenset(
    {"uq_r104_events_version", "uq_r104_idempotency_key", "uq_r104_access_request_case"}
)


@dataclass(frozen=True)
class ApplicantRelease:
    case_cursor: int
    submission_public_id: UUID
    job_id: int
    job_title: str
    candidate_display_name: str
    contact_email: str | None
    submitted_at: datetime
    submission_state: str
    stage: str
    stage_version: int
    interview_at: datetime | None
    interview_url: str | None
    resume_available: bool
    history: tuple[tuple[str, datetime], ...]


@dataclass(frozen=True)
class ApplicantPageRelease:
    items: tuple[ApplicantRelease, ...]
    next_after_case_id: int | None


@dataclass(frozen=True)
class RecruitmentTransitionResult:
    case: EmployerRecruitmentCase
    result_stage: str
    result_version: int
    created: bool


@dataclass(frozen=True)
class CandidateRecruitmentStatus:
    submission_public_id: UUID
    job_title: str
    submission_state: str
    withdrawn_at: datetime | None
    stage: str
    stage_version: int
    interview_at: datetime | None
    interview_url: str | None
    history: tuple[tuple[str, datetime], ...]


@dataclass(frozen=True)
class ResumeAccessRelease:
    filename: str
    storage_backend: str | None
    storage_key: str | None
    storage_version_id: str | None
    storage_path: str | None
    content_hash: str
    size_bytes: int | None


@dataclass(frozen=True)
class _Boundary:
    access: OrganizationAccess
    publication: EmployerJobPublication
    job: Job
    submission: EmployerJobSubmission
    disclosure: EmployerJobSubmissionDisclosure
    case: EmployerRecruitmentCase
    resume: ResumeHistory | None


def _utc(value: datetime | None) -> datetime:
    instant = value or datetime.now(UTC)
    if instant.tzinfo is None:
        raise ValueError("Recruitment timestamps must be timezone-aware")
    return instant.astimezone(UTC)


def _hash(value: object) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _key(value: str) -> str:
    if not isinstance(value, str) or _IDEMPOTENCY_KEY.fullmatch(value) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid idempotency key")
    return value


def _safe_interview_url(value: str | None) -> str | None:
    if value is None:
        return None
    raw = value.strip() if isinstance(value, str) else ""
    if not raw or len(raw) > 1000 or any(ord(character) < 32 for character in raw):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid interview URL")
    try:
        parsed = urlsplit(raw)
        port = parsed.port
    except ValueError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid interview URL") from None
    host = (parsed.hostname or "").casefold().rstrip(".")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        address_literal = False
    else:
        address_literal = True
    if (
        parsed.scheme.casefold() != "https"
        or not host
        or address_literal
        or _HOSTNAME.fullmatch(host) is None
        or parsed.username is not None
        or parsed.password is not None
        or parsed.fragment
        or port not in (None, 443)
        or host == "localhost"
        or host.endswith((".localhost", ".local", ".internal", ".invalid"))
    ):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid interview URL")
    return urlunsplit(("https", host, parsed.path or "/", parsed.query, ""))


def _current_totp_context(
    db: Session,
    request: Request,
    *,
    actor_id: int,
    now: datetime,
) -> User:
    context = lock_authentication_context(
        db,
        request,
        expected_user_id=actor_id,
        now=now,
        require_browser_csrf=False,
    )
    if (
        context.factor is None
        or context.session.assurance_level != "MFA"
        or context.session.mfa_proof_type != "TOTP"
        or context.session.mfa_verified_at is None
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "TOTP-authenticated session is required")
    return context.user


def _authorize(
    db: Session,
    *,
    request: Request,
    actor: User,
    organization_public_id: UUID,
    permission: OrganizationPermission,
    recent: bool,
    now: datetime,
) -> OrganizationAccess:
    # Tenant rows are locked before identity/session rows. Membership changes
    # use the same prefix; session revocation never acquires tenant locks.
    access = authorize_organization(
        db,
        user_id=actor.id,
        organization_public_id=organization_public_id,
        permission=permission,
        for_update=True,
    )
    if recent:
        locked = require_recent_totp_context(
            db, request, expected_user_id=actor.id, now=now
        ).user
    else:
        locked = _current_totp_context(db, request, actor_id=actor.id, now=now)
    if locked.id != access.membership.user_id or not recruitment_capability_eligible(
        access.organization, now=now
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Recruitment resource is unavailable")
    return access


def _disclosure_payload(value: object) -> dict[str, object]:
    if not isinstance(value, dict) or set(value) - {
        "display_name", "contact_email", "headline", "skills"
    }:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "Disclosure policy violation")
    if not isinstance(value.get("display_name"), str) or not isinstance(
        value.get("contact_email"), str
    ):
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "Disclosure policy violation")
    return dict(value)


def _locked_boundary(
    db: Session,
    *,
    access: OrganizationAccess,
    submission_public_id: UUID,
    now: datetime,
) -> _Boundary:
    identity = (
        db.query(
            EmployerJobSubmission.id,
            EmployerJobSubmission.publication_id,
            EmployerJobSubmission.job_id,
        )
        .filter(
            EmployerJobSubmission.public_id == submission_public_id,
            EmployerJobSubmission.organization_id == access.organization.id,
        )
        .one_or_none()
    )
    if identity is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Recruitment resource is unavailable")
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
    job = db.query(Job).filter(Job.id == identity.job_id).populate_existing().with_for_update().one()
    submission = (
        db.query(EmployerJobSubmission)
        .filter(
            EmployerJobSubmission.id == identity.id,
            EmployerJobSubmission.organization_id == access.organization.id,
        )
        .populate_existing()
        .with_for_update()
        .one()
    )
    disclosure = (
        db.query(EmployerJobSubmissionDisclosure)
        .filter(EmployerJobSubmissionDisclosure.submission_id == submission.id)
        .with_for_update()
        .one_or_none()
    )
    if (
        publication is None
        or publication.lifecycle_status != "PUBLISHED"
        or publication.eligibility_verified_at != access.organization.verification_changed_at
        or job.status != JobStatus.ACTIVE
        or submission.status != "ACTIVE"
        or disclosure is None
        or not recruitment_capability_eligible(access.organization, now=now)
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Recruitment resource is unavailable")
    resume = None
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
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Recruitment resource is unavailable")
    case = EmployerRecruitmentRepository.case_for_update(
        db, organization_id=access.organization.id, submission_id=submission.id
    )
    if case is None or case.frozen_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Recruitment resource is unavailable")
    return _Boundary(access, publication, job, submission, disclosure, case, resume)


def _visible_interview(boundary: _Boundary) -> tuple[datetime | None, str | None]:
    case = boundary.case
    if (
        case.current_stage != "INTERVIEW"
        or case.interview_at is None
        or case.interview_eligibility_verified_at
        != boundary.access.organization.verification_changed_at
        or case.interview_publication_state_version
        != boundary.publication.state_version
    ):
        return None, None
    return case.interview_at, case.interview_url


def _access_event(
    boundary: _Boundary,
    *,
    actor_user_id: int,
    access_kind: str,
    request_id: UUID,
    fields: tuple[str, ...],
    now: datetime,
) -> EmployerRecruitmentAccessEvent:
    return EmployerRecruitmentAccessEvent(
        organization_id=boundary.access.organization.id,
        case_id=boundary.case.id,
        submission_id=boundary.submission.id,
        actor_user_id=actor_user_id,
        actor_membership_id=boundary.access.membership.id,
        access_kind=access_kind,
        request_id=request_id,
        allowlist_version=ACCESS_ALLOWLIST_VERSION,
        field_set_digest=_hash(fields),
        disclosure_payload_hash=boundary.disclosure.payload_hash,
        released_at=now,
    )


def _release(
    boundary: _Boundary,
    *,
    detail: bool,
    history: tuple[tuple[str, datetime], ...] = (),
) -> ApplicantRelease:
    payload = _disclosure_payload(boundary.disclosure.disclosure_payload)
    interview_at, interview_url = _visible_interview(boundary)
    return ApplicantRelease(
        case_cursor=boundary.case.id,
        submission_public_id=boundary.submission.public_id,
        job_id=boundary.job.id,
        job_title=boundary.job.title,
        candidate_display_name=str(payload["display_name"]),
        contact_email=str(payload["contact_email"]) if detail else None,
        submitted_at=boundary.submission.consented_at,
        submission_state=boundary.submission.status,
        stage=boundary.case.current_stage,
        stage_version=boundary.case.state_version,
        interview_at=interview_at if detail else None,
        interview_url=interview_url if detail else None,
        resume_available=(
            boundary.disclosure.material_kind == "SELECTED_RESUME"
            and boundary.resume is not None
        ),
        history=history if detail else (),
    )


def list_applicants(
    db: Session,
    *,
    request: Request,
    actor: User,
    organization_public_id: UUID,
    after_case_id: int | None,
    page_size: int,
    now: datetime | None = None,
) -> ApplicantPageRelease:
    instant = _utc(now)
    if not 1 <= page_size <= MAX_APPLICANT_PAGE_SIZE or (after_case_id or 0) < 0:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid applicant page")
    access = _authorize(
        db,
        request=request,
        actor=actor,
        organization_public_id=organization_public_id,
        permission=OrganizationPermission.READ_RECRUITMENT,
        recent=False,
        now=instant,
    )
    rows = (
        db.query(EmployerRecruitmentCase.id, EmployerJobSubmission.public_id)
        .join(EmployerJobSubmission, EmployerJobSubmission.id == EmployerRecruitmentCase.submission_id)
        .filter(
            EmployerRecruitmentCase.organization_id == access.organization.id,
            EmployerRecruitmentCase.id > (after_case_id or 0),
            EmployerRecruitmentCase.frozen_at.is_(None),
            EmployerJobSubmission.status == "ACTIVE",
        )
        .order_by(EmployerRecruitmentCase.id)
        .limit(page_size)
        .all()
    )
    request_id = uuid4()
    released: list[ApplicantRelease] = []
    for _, public_id in rows:
        try:
            boundary = _locked_boundary(
                db, access=access, submission_public_id=public_id, now=instant
            )
        except HTTPException as exc:
            if exc.status_code == status.HTTP_404_NOT_FOUND:
                continue
            raise
        released.append(_release(boundary, detail=False))
        db.add(
            _access_event(
                boundary,
                actor_user_id=actor.id,
                access_kind="LIST_SUMMARY",
                request_id=request_id,
                fields=("submission_public_id", "job_id", "job_title", "candidate_display_name", "submitted_at", "stage", "resume_available"),
                now=instant,
            )
        )
    db.flush()
    next_cursor = rows[-1][0] if len(rows) == page_size else None
    return ApplicantPageRelease(tuple(released), next_cursor)


def applicant_detail(
    db: Session,
    *,
    request: Request,
    actor: User,
    organization_public_id: UUID,
    submission_public_id: UUID,
    now: datetime | None = None,
) -> ApplicantRelease:
    instant = _utc(now)
    access = _authorize(
        db,
        request=request,
        actor=actor,
        organization_public_id=organization_public_id,
        permission=OrganizationPermission.READ_RECRUITMENT,
        recent=False,
        now=instant,
    )
    boundary = _locked_boundary(
        db, access=access, submission_public_id=submission_public_id, now=instant
    )
    history = tuple(
        (event.to_stage, event.occurred_at)
        for event in EmployerRecruitmentRepository.events(db, case_id=boundary.case.id)
    )
    released = _release(boundary, detail=True, history=history)
    db.add(
        _access_event(
            boundary,
            actor_user_id=actor.id,
            access_kind="DETAIL",
            request_id=uuid4(),
            fields=("submission_public_id", "job_id", "job_title", "candidate_display_name", "contact_email", "submitted_at", "stage", "interview_at", "interview_url", "resume_available"),
            now=instant,
        )
    )
    db.flush()
    return released


def authorize_resume_access(
    db: Session,
    *,
    request: Request,
    actor: User,
    organization_public_id: UUID,
    submission_public_id: UUID,
    now: datetime | None = None,
) -> ResumeAccessRelease:
    """Authorize one current resume release and append evidence before delivery."""
    instant = _utc(now)
    access = _authorize(
        db,
        request=request,
        actor=actor,
        organization_public_id=organization_public_id,
        permission=OrganizationPermission.READ_RECRUITMENT_RESUME,
        recent=False,
        now=instant,
    )
    boundary = _locked_boundary(
        db, access=access, submission_public_id=submission_public_id, now=instant
    )
    resume = boundary.resume
    if boundary.disclosure.material_kind != "SELECTED_RESUME" or resume is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Recruitment resource is unavailable")
    db.add(
        _access_event(
            boundary,
            actor_user_id=actor.id,
            access_kind="RESUME",
            request_id=uuid4(),
            fields=("resume_file",),
            now=instant,
        )
    )
    db.flush()
    return ResumeAccessRelease(
        filename=resume.filename,
        storage_backend=resume.storage_backend,
        storage_key=resume.storage_key,
        storage_version_id=resume.storage_version_id,
        storage_path=resume.storage_path,
        content_hash=resume.content_hash or "",
        size_bytes=resume.storage_size_bytes,
    )


def _event(
    case: EmployerRecruitmentCase,
    *,
    actor_user_id: int,
    actor_membership_id: int | None,
    actor_kind: str,
    event_type: str,
    from_stage: str | None,
    from_version: int | None,
    from_interview_at: datetime | None,
    from_url_digest: str | None,
    payload_hash: str,
    now: datetime,
) -> EmployerRecruitmentEvent:
    return EmployerRecruitmentEvent(
        organization_id=case.organization_id,
        case_id=case.id,
        submission_id=case.submission_id,
        publication_id=case.publication_id,
        job_id=case.job_id,
        candidate_user_id=case.candidate_user_id,
        actor_kind=actor_kind,
        actor_user_id=actor_user_id,
        actor_membership_id=actor_membership_id,
        event_type=event_type,
        from_stage=from_stage,
        to_stage=case.current_stage,
        from_version=from_version,
        to_version=case.state_version,
        from_interview_at=from_interview_at,
        to_interview_at=case.interview_at,
        from_interview_url_digest=from_url_digest,
        to_interview_url_digest=case.interview_url_digest,
        frozen_at=case.frozen_at,
        payload_hash=payload_hash,
        occurred_at=now,
    )


def create_case_for_submission(
    db: Session,
    *,
    submission: EmployerJobSubmission,
    payload_hash: str,
    now: datetime,
) -> EmployerRecruitmentCase:
    case = EmployerRecruitmentCase(
        public_id=uuid4(),
        organization_id=submission.organization_id,
        submission_id=submission.id,
        publication_id=submission.publication_id,
        job_id=submission.job_id,
        candidate_user_id=submission.candidate_user_id,
        current_stage="SUBMITTED",
        state_version=1,
        created_at=now,
        updated_at=now,
    )
    db.add(case)
    db.flush()
    db.add(
        _event(
            case,
            actor_user_id=submission.candidate_user_id,
            actor_membership_id=None,
            actor_kind="CANDIDATE",
            event_type="SUBMITTED",
            from_stage=None,
            from_version=None,
            from_interview_at=None,
            from_url_digest=None,
            payload_hash=payload_hash,
            now=now,
        )
    )
    db.flush()
    return case


def freeze_case_after_withdrawal(
    db: Session,
    *,
    submission: EmployerJobSubmission,
    actor_user_id: int,
    payload_hash: str,
    now: datetime,
) -> None:
    case = EmployerRecruitmentRepository.case_for_update(
        db, organization_id=submission.organization_id, submission_id=submission.id
    )
    if case is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Recruitment state is unavailable")
    prior_stage = case.current_stage
    prior_version = case.state_version
    prior_interview = case.interview_at
    prior_digest = case.interview_url_digest
    case.state_version += 1
    case.interview_at = None
    case.interview_url = None
    case.interview_url_digest = None
    case.interview_eligibility_verified_at = None
    case.interview_publication_state_version = None
    case.frozen_at = now
    case.updated_at = now
    db.add(
        _event(
            case,
            actor_user_id=actor_user_id,
            actor_membership_id=None,
            actor_kind="CANDIDATE",
            event_type="DISCLOSURE_REVOKED",
            from_stage=prior_stage,
            from_version=prior_version,
            from_interview_at=prior_interview,
            from_url_digest=prior_digest,
            payload_hash=payload_hash,
            now=now,
        )
    )
    db.flush()


def transition_case(
    db: Session,
    *,
    request: Request,
    actor: User,
    organization_public_id: UUID,
    submission_public_id: UUID,
    expected_stage: str,
    expected_state_version: int,
    target_stage: str,
    interview_at: datetime | None,
    interview_url: str | None,
    idempotency_key: str,
    now: datetime | None = None,
) -> RecruitmentTransitionResult:
    instant = _utc(now)
    key = _key(idempotency_key)
    source = expected_stage.strip().upper()
    target = target_stage.strip().upper()
    if source not in _STAGES or target not in _STAGES or expected_state_version < 1:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Invalid recruitment transition")
    normalized_time = _utc(interview_at) if interview_at is not None else None
    normalized_url = _safe_interview_url(interview_url)
    if normalized_url is not None and normalized_time is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Interview URL requires a time")
    if target != "INTERVIEW" and (normalized_time is not None or normalized_url is not None):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Interview fields require interview stage")
    if normalized_time is not None and normalized_time <= instant:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Interview time must be in the future")
    operation = "TRANSITION"
    if source == target == "INTERVIEW":
        operation = "CLEAR_INTERVIEW" if normalized_time is None else "SET_INTERVIEW"
    url_digest = hashlib.sha256(normalized_url.encode()).hexdigest() if normalized_url else None
    request_hash = _hash(
        {
            "operation": operation,
            "submission_public_id": str(submission_public_id),
            "expected_stage": source,
            "expected_state_version": expected_state_version,
            "target_stage": target,
            "interview_at": normalized_time,
            "interview_url_digest": url_digest,
        }
    )
    access = _authorize(
        db,
        request=request,
        actor=actor,
        organization_public_id=organization_public_id,
        permission=OrganizationPermission.MANAGE_RECRUITMENT,
        recent=True,
        now=instant,
    )
    boundary = _locked_boundary(
        db, access=access, submission_public_id=submission_public_id, now=instant
    )
    record = EmployerRecruitmentRepository.idempotency_for_update(
        db,
        organization_id=access.organization.id,
        actor_user_id=actor.id,
        operation=operation,
        idempotency_key=key,
    )
    if record is not None:
        if record.payload_hash != request_hash or record.case_id != boundary.case.id:
            raise HTTPException(status.HTTP_409_CONFLICT, "Idempotency key was already used for different content")
        return RecruitmentTransitionResult(
            boundary.case, record.result_stage, record.result_state_version, False
        )
    case = boundary.case
    if case.current_stage != source or case.state_version != expected_state_version:
        raise HTTPException(status.HTTP_409_CONFLICT, "Recruitment state changed")
    prior_stage = case.current_stage
    prior_version = case.state_version
    prior_interview = case.interview_at
    prior_digest = case.interview_url_digest
    case.current_stage = target
    case.state_version += 1
    case.updated_at = instant
    if target == "INTERVIEW" and normalized_time is not None:
        case.interview_at = normalized_time
        case.interview_url = normalized_url
        case.interview_url_digest = url_digest
        case.interview_eligibility_verified_at = access.organization.verification_changed_at
        case.interview_publication_state_version = boundary.publication.state_version
    else:
        case.interview_at = None
        case.interview_url = None
        case.interview_url_digest = None
        case.interview_eligibility_verified_at = None
        case.interview_publication_state_version = None
    event_type = "INTERVIEW_UPDATED" if source == target else "STAGE_CHANGED"
    try:
        with db.begin_nested():
            db.add(
                _event(
                    case,
                    actor_user_id=actor.id,
                    actor_membership_id=access.membership.id,
                    actor_kind="EMPLOYER",
                    event_type=event_type,
                    from_stage=prior_stage,
                    from_version=prior_version,
                    from_interview_at=prior_interview,
                    from_url_digest=prior_digest,
                    payload_hash=request_hash,
                    now=instant,
                )
            )
            db.add(
                EmployerRecruitmentIdempotency(
                    organization_id=access.organization.id,
                    actor_user_id=actor.id,
                    actor_membership_id=access.membership.id,
                    operation=operation,
                    idempotency_key=key,
                    payload_hash=request_hash,
                    case_id=case.id,
                    result_stage=case.current_stage,
                    result_state_version=case.state_version,
                    created_at=instant,
                )
            )
            db.add(
                OrganizationAuditEvent(
                    organization_id=access.organization.id,
                    actor_user_id=actor.id,
                    event_type="RECRUITMENT_TRANSITION",
                    outcome="SUCCESS",
                    redacted_metadata={
                        "from_stage": prior_stage,
                        "to_stage": case.current_stage,
                        "result_version": case.state_version,
                    },
                    occurred_at=instant,
                )
            )
            db.flush()
    except IntegrityError as exc:
        diagnostic = getattr(exc.orig, "diag", None)
        if getattr(diagnostic, "constraint_name", None) not in _CONCURRENT_CONSTRAINTS:
            raise
        raise HTTPException(status.HTTP_409_CONFLICT, "Recruitment state changed") from exc
    return RecruitmentTransitionResult(case, case.current_stage, case.state_version, True)


def candidate_recruitment_status(
    db: Session,
    *,
    actor: User,
    submission_public_id: UUID,
    now: datetime | None = None,
) -> CandidateRecruitmentStatus:
    row = EmployerRecruitmentRepository.owned_case(
        db, candidate_user_id=actor.id, submission_public_id=submission_public_id
    )
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Submission is unavailable")
    case, submission = row
    job = db.get(Job, submission.job_id)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Submission is unavailable")
    interview_at = interview_url = None
    if submission.status == "ACTIVE" and case.frozen_at is None:
        publication = db.get(EmployerJobPublication, submission.publication_id)
        organization = db.get(Organization, submission.organization_id)
        disclosure = (
            db.query(EmployerJobSubmissionDisclosure)
            .filter(EmployerJobSubmissionDisclosure.submission_id == submission.id)
            .one_or_none()
        )
        resume_available = True
        if disclosure is not None and disclosure.material_kind == "SELECTED_RESUME":
            resume_available = (
                db.query(ResumeHistory.id)
                .filter(
                    ResumeHistory.id == disclosure.resume_history_id,
                    ResumeHistory.user_id == submission.candidate_user_id,
                    ResumeHistory.content_hash == disclosure.resume_content_hash,
                    ResumeHistory.available(),
                )
                .scalar()
                is not None
            )
        if (
            publication is not None
            and organization is not None
            and disclosure is not None
            and resume_available
            and job.status == JobStatus.ACTIVE
            and publication.lifecycle_status == "PUBLISHED"
            and publication.eligibility_verified_at == organization.verification_changed_at
            and recruitment_capability_eligible(organization, now=_utc(now))
            and case.interview_eligibility_verified_at == organization.verification_changed_at
            and case.interview_publication_state_version == publication.state_version
        ):
            interview_at, interview_url = case.interview_at, case.interview_url
    events = EmployerRecruitmentRepository.events(db, case_id=case.id)
    return CandidateRecruitmentStatus(
        submission_public_id=submission.public_id,
        job_title=job.title,
        submission_state=submission.status,
        withdrawn_at=submission.withdrawn_at,
        stage=case.current_stage,
        stage_version=case.state_version,
        interview_at=interview_at,
        interview_url=interview_url,
        history=tuple((event.to_stage, event.occurred_at) for event in events),
    )
