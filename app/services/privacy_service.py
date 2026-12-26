"""R13.2 owner-scoped privacy requests, export artifacts and deletion fencing."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from io import BytesIO
import hashlib
import json
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.auth import PasswordResetToken, RefreshToken
from app.models.credential import CandidateCredential, CandidateCredentialEvent
from app.models.employer_job import EmployerJobSubmissionDisclosure
from app.models.identity import AuthenticationSession, EmailIdentity, MfaAuthenticationChallenge, MfaFactor, MfaRecoveryCode
from app.models.job_application import JobApplication
from app.models.learning_progress import LearningProgress
from app.models.organization import OrganizationMembership
from app.models.r13 import (
    R13PrivacyArtifact,
    R13PrivacyDispositionEvent,
    R13Notification,
    R13PrivacyRequest,
    R13PrivacyRequestEvent,
    R13PrivacySubjectState,
    R13TaskIntent,
)
from app.models.resume_history import ResumeHistory
from app.models.subscription import PaymentEvent, Subscription, SubscriptionCommand
from app.models.user import User
from app.schemas.privacy import PrivacyRequestCreate
from app.services.authentication_session_service import revoke_all_user_sessions
from app.services.durable_task_service import assert_side_effect_lease, enqueue_task
from app.services.notification_service import create_notification
from app.storage import create_resume_storage, new_resume_storage_key


MAX_EXPORT_BYTES = 10 * 1024 * 1024
EXPORT_TTL = timedelta(hours=24)
EXPORT_VERSION = 1
_TERMINAL_REQUESTS = frozenset({"COMPLETED", "REJECTED", "FAILED_REVIEW", "CANCELLED"})
_ACTIVE_TASK_STATES = frozenset({"QUEUED", "LEASED", "RETRY_WAIT"})
_DISPOSITION_COMPONENTS = frozenset({
    "USERS", "EMAIL_IDENTITIES", "SESSIONS_RECOVERY", "SUBMISSIONS_DISCLOSURES",
    "RESUMES_OBJECTS", "LEARNING_PROGRESS", "APPLICATIONS", "CREDENTIALS",
    "NOTIFICATIONS_TASKS", "PRIVACY_REQUESTS", "SUBSCRIPTIONS_PAYMENTS",
    "SECURITY_EVIDENCE",
})


def _now(value: datetime | None = None) -> datetime:
    instant = value or datetime.now(UTC)
    return instant if instant.tzinfo is not None else instant.replace(tzinfo=UTC)


def _next_time(previous: datetime | None, now: datetime) -> datetime:
    moment = _now(now)
    if previous is None or moment > previous:
        return moment
    return previous + timedelta(microseconds=1)


def _digest(payload: object) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str).encode()
    ).hexdigest()


def _request_payload(payload: PrivacyRequestCreate) -> dict[str, Any]:
    return {"request_kind": payload.request_kind, "expected_version": payload.expected_version}


def _event(db: Session, row: R13PrivacyRequest, *, actor_id: int, from_state: str | None, now: datetime, reason: str) -> None:
    db.add(
        R13PrivacyRequestEvent(
            request_id=row.id,
            subject_user_id=row.subject_user_id,
            organization_id=row.organization_id,
            requested_by_user_id=row.requested_by_user_id,
            actor_user_id=actor_id,
            event_type=row.state,
            from_state=from_state,
            to_state=row.state,
            from_version=row.state_version - 1 if from_state is not None else None,
            to_version=row.state_version,
            reason_code=reason,
            occurred_at=now,
        )
    )


def _subject(db: Session, user_id: int, *, lock: bool = True) -> R13PrivacySubjectState:
    query = db.query(R13PrivacySubjectState).filter(R13PrivacySubjectState.subject_user_id == user_id)
    if lock:
        query = query.with_for_update()
    row = query.one_or_none()
    if row is None or row.state != "ACTIVE":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account privacy state is unavailable")
    return row


def _read_row(db: Session, user_id: int, public_id: UUID, *, lock: bool = False) -> R13PrivacyRequest:
    query = db.query(R13PrivacyRequest).filter(
        R13PrivacyRequest.public_id == public_id,
        R13PrivacyRequest.subject_user_id == user_id,
        R13PrivacyRequest.organization_id.is_(None),
    )
    if lock:
        query = query.with_for_update()
    row = query.one_or_none()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Privacy request not found")
    return row


def _artifact_for(db: Session, request_id: int) -> R13PrivacyArtifact | None:
    return db.query(R13PrivacyArtifact).filter(R13PrivacyArtifact.request_id == request_id).order_by(R13PrivacyArtifact.artifact_version.desc()).first()


def serialize_request(db: Session, row: R13PrivacyRequest) -> dict[str, Any]:
    artifact = _artifact_for(db, row.id)
    return {
        "public_id": str(row.public_id),
        "request_kind": row.request_kind,
        "state": row.state,
        "state_version": row.state_version,
        "created_at": row.created_at.isoformat(),
        "updated_at": row.updated_at.isoformat(),
        "completed_at": row.completed_at.isoformat() if row.completed_at else None,
        "artifact_public_id": str(artifact.public_id) if artifact else None,
        "artifact_state": artifact.state if artifact else None,
        "artifact_expires_at": artifact.expires_at.isoformat() if artifact else None,
        "receipt_digest": row.receipt_digest,
    }


def create_request(db: Session, *, user_id: int, payload: PrivacyRequestCreate, now: datetime | None = None) -> dict[str, Any]:
    instant = _now(now)
    db.query(User).filter(User.id == user_id).with_for_update().one()
    subject = _subject(db, user_id)
    canonical = _request_payload(payload)
    payload_digest = _digest(canonical)
    existing = (
        db.query(R13PrivacyRequest)
        .filter(
            R13PrivacyRequest.requested_by_user_id == user_id,
            R13PrivacyRequest.request_kind == payload.request_kind,
            R13PrivacyRequest.idempotency_key == payload.idempotency_key,
        )
        .with_for_update()
        .first()
    )
    if existing is not None:
        if existing.payload_digest != payload_digest:
            raise HTTPException(status.HTTP_409_CONFLICT, "Privacy request idempotency conflict")
        return serialize_request(db, existing)
    if payload.expected_version is not None and payload.expected_version != subject.state_version:
        raise HTTPException(status.HTTP_409_CONFLICT, "Privacy request version is stale")
    row = R13PrivacyRequest(
        public_id=uuid4(),
        subject_user_id=user_id,
        request_kind=payload.request_kind,
        state="REQUESTED",
        requested_by_user_id=user_id,
        idempotency_key=payload.idempotency_key,
        payload_digest=payload_digest,
        state_version=1,
        created_at=instant,
        updated_at=instant,
    )
    try:
        if payload.request_kind == "EXPORT":
            # Create the durable task before inserting the request so the
            # immutable request row is born with its task linkage.  Updating
            # result_task_id after the initial request event would violate the
            # migration-19 version trigger without a corresponding state
            # transition.
            task, _ = enqueue_task(
                db,
                task_kind="PRIVACY_EXPORT",
                handler_key="r13.2.privacy_export",
                deduplication_key=f"privacy-export:{row.public_id}",
                side_effect_key=f"privacy-export-artifact:{row.public_id}",
                aggregate_type="privacy_request",
                aggregate_id=str(row.public_id),
                payload={"request_public_id": str(row.public_id), "export_version": EXPORT_VERSION},
                user_id=user_id,
                subject_access_generation=subject.access_generation,
                now=instant,
            )
            row.result_task_id = task.id
            db.add(row)
            db.flush()
            _event(db, row, actor_id=user_id, from_state=None, now=instant, reason="REQUESTED")
        else:
            # Deletion owns insertion because its task must be linked in the
            # initial row and its subject generation must fence the worker.
            _accept_deletion(db, row=row, subject=subject, user_id=user_id, now=instant)
        db.flush()
    except IntegrityError:
        db.rollback()
        existing = (
            db.query(R13PrivacyRequest)
            .filter(
                R13PrivacyRequest.requested_by_user_id == user_id,
                R13PrivacyRequest.request_kind == payload.request_kind,
                R13PrivacyRequest.idempotency_key == payload.idempotency_key,
            )
            .first()
        )
        if existing is not None and existing.payload_digest == payload_digest:
            return serialize_request(db, existing)
        raise HTTPException(status.HTTP_409_CONFLICT, "Privacy request conflicts with current state") from None
    return serialize_request(db, row)


def _cancel_sensitive_tasks(db: Session, *, user_id: int, now: datetime) -> int:
    rows = db.query(R13TaskIntent).filter(R13TaskIntent.user_id == user_id, R13TaskIntent.state.in_(_ACTIVE_TASK_STATES)).with_for_update().all()
    count = 0
    for task in rows:
        task.state = "CANCELLED"
        task.lease_owner = None
        task.lease_expires_at = None
        task.payload_ciphertext = None
        task.payload_key_version = None
        task.outcome_code = "ACCOUNT_DELETION"
        task.failure_class = "ACCOUNT_DELETION"
        task.terminal_at = _next_time(task.updated_at, now)
        task.updated_at = task.terminal_at
        count += 1
    return count


def _record_disposition(db: Session, *, request_id: int, user_id: int, version: int, component: str, disposition: str, now: datetime, row_count: int | None = None) -> None:
    db.add(R13PrivacyDispositionEvent(
        request_id=request_id,
        subject_user_id=user_id,
        event_version=version,
        component_code=component,
        disposition=disposition,
        row_count=row_count,
        occurred_at=now,
    ))


def _accept_deletion(db: Session, *, row: R13PrivacyRequest, subject: R13PrivacySubjectState, user_id: int, now: datetime) -> None:
    user = db.query(User).filter(User.id == user_id).with_for_update().one()
    active_owner = db.query(OrganizationMembership).filter(
        OrganizationMembership.user_id == user_id,
        OrganizationMembership.role == "OWNER",
        OrganizationMembership.status == "ACTIVE",
    ).first()
    unresolved_subscription = db.query(Subscription).filter(
        Subscription.user_id == user_id,
        Subscription.status.in_(("PENDING", "ACTIVE", "PAST_DUE", "CANCEL_AT_PERIOD_END", "RECONCILIATION_REQUIRED")),
    ).first()
    if active_owner is not None or unresolved_subscription is not None:
        reason = "ACTIVE_ORGANIZATION_OWNER" if active_owner is not None else "UNRESOLVED_FINANCIAL_STATE"
        db.add(row)
        db.flush()
        _event(db, row, actor_id=user_id, from_state=None, now=now, reason="REQUESTED")
        previous = row.state
        row.state = "FAILED_REVIEW"
        row.reason_code = reason
        row.state_version += 1
        row.updated_at = _next_time(row.updated_at, now)
        _event(db, row, actor_id=user_id, from_state=previous, now=row.updated_at, reason=reason)
        _record_disposition(
            db,
            request_id=row.id,
            user_id=user_id,
            version=1,
            component="SUBSCRIPTIONS_PAYMENTS" if unresolved_subscription is not None else "SECURITY_EVIDENCE",
            disposition="BLOCKED_REVIEW",
            now=row.updated_at,
            row_count=1,
        )
        return

    # Cancel existing sensitive work before creating the deletion task.  The
    # new task is then inserted with the next access generation and is never
    # accidentally cancelled by the broad active-task query.
    cancelled = _cancel_sensitive_tasks(db, user_id=user_id, now=now)
    next_generation = subject.access_generation + 1
    task, _ = enqueue_task(
        db,
        task_kind="DELETE_ACCOUNT",
        handler_key="r13.2.account_deletion",
        deduplication_key=f"account-deletion:{row.public_id}",
        side_effect_key=f"account-deletion-receipt:{row.public_id}",
        aggregate_type="privacy_request",
        aggregate_id=str(row.public_id),
        payload={"request_public_id": str(row.public_id), "disposition_version": 1},
        user_id=user_id,
        subject_access_generation=next_generation,
        now=now,
    )
    row.result_task_id = task.id
    db.add(row)
    db.flush()
    _event(db, row, actor_id=user_id, from_state=None, now=now, reason="REQUESTED")

    previous = row.state
    row.state = "PROCESSING"
    row.state_version += 1
    row.updated_at = _next_time(row.updated_at, now)
    _event(db, row, actor_id=user_id, from_state=previous, now=row.updated_at, reason="DELETION_ACCEPTED")
    subject.state = "DELETION_PROCESSING"
    subject.state_version += 1
    subject.access_generation += 1
    subject.current_request_id = row.id
    subject.requested_at = now
    subject.updated_at = _next_time(subject.updated_at, now)
    user.is_active = False
    revoke_all_user_sessions(db, user, now=now, increment_version=True)
    disclosures = db.query(EmployerJobSubmissionDisclosure).filter(EmployerJobSubmissionDisclosure.candidate_user_id == user_id).with_for_update().all()
    for disclosure in disclosures:
        db.delete(disclosure)
    resumes = db.query(ResumeHistory).filter(ResumeHistory.user_id == user_id).with_for_update().all()
    for resume in resumes:
        if resume.storage_state in {"AVAILABLE", "PENDING", "FAILED"}:
            resume.storage_state = "DELETE_PENDING"
            resume.deletion_requested_at = now
    credentials = db.query(CandidateCredential).filter(CandidateCredential.user_id == user_id).with_for_update().all()
    for credential in credentials:
        if not credential.evidence_url:
            continue
        previous_status = credential.status
        previous_version = credential.state_version
        evidence_digest = credential.evidence_url_digest
        credential.evidence_url = None
        credential.evidence_url_digest = None
        credential.state_version += 1
        credential.updated_at = _next_time(credential.updated_at, now)
        event_type = "CORRECTED" if previous_status == "SELF_REPORTED" else "WITHDRAWN"
        if event_type == "WITHDRAWN":
            credential.status = "WITHDRAWN"
            credential.withdrawn_at = credential.updated_at
        db.add(CandidateCredentialEvent(
            credential_id=credential.id,
            user_id=user_id,
            actor_user_id=user_id,
            event_type=event_type,
            from_status=previous_status if event_type != "CORRECTED" else previous_status,
            to_status=credential.status,
            from_version=previous_version,
            to_version=credential.state_version,
            reason_code="ACCOUNT_DELETION",
            evidence_digest=evidence_digest,
            occurred_at=credential.updated_at,
        ))
    session_count = db.query(AuthenticationSession).filter(AuthenticationSession.user_id == user_id).count()
    refresh_count = db.query(RefreshToken).filter(RefreshToken.user_id == user_id).count()
    reset_count = db.query(PasswordResetToken).filter(PasswordResetToken.user_id == user_id).count()
    challenge_count = db.query(MfaAuthenticationChallenge).filter(MfaAuthenticationChallenge.user_id == user_id).count()
    recovery_code_count = db.query(MfaRecoveryCode).filter(MfaRecoveryCode.user_id == user_id).count()
    factor_count = db.query(MfaFactor).filter(MfaFactor.user_id == user_id).count()
    db.query(MfaAuthenticationChallenge).filter(MfaAuthenticationChallenge.user_id == user_id).delete(synchronize_session=False)
    db.query(MfaRecoveryCode).filter(MfaRecoveryCode.user_id == user_id).delete(synchronize_session=False)
    db.query(MfaFactor).filter(MfaFactor.user_id == user_id).delete(synchronize_session=False)
    db.query(RefreshToken).filter(RefreshToken.user_id == user_id).delete(synchronize_session=False)
    db.query(PasswordResetToken).filter(PasswordResetToken.user_id == user_id).delete(synchronize_session=False)
    email_identity_count = db.query(EmailIdentity).filter(EmailIdentity.user_id == user_id).count()
    progress_count = db.query(LearningProgress).filter(LearningProgress.user_id == user_id).count()
    application_count = db.query(JobApplication).filter(JobApplication.user_id == user_id).count()
    credential_count = len(credentials)
    notification_count = db.query(R13Notification).filter(R13Notification.user_id == user_id).count()
    request_count = db.query(R13PrivacyRequest).filter(R13PrivacyRequest.subject_user_id == user_id).count()
    # The disposition registry is explicit and complete.  In particular, the
    # user and email identity rows remain linkable under the approved offline
    # retention boundary, so they are retained minimally rather than falsely
    # labelled anonymized.
    dispositions = (
        ("USERS", "RETAINED_MINIMAL", 1),
        ("EMAIL_IDENTITIES", "RETAINED_MINIMAL", email_identity_count),
        ("SESSIONS_RECOVERY", "REVOKED", session_count + refresh_count + reset_count + challenge_count + recovery_code_count + factor_count),
        ("SUBMISSIONS_DISCLOSURES", "REVOKED", len(disclosures)),
        ("RESUMES_OBJECTS", "REVOKED", len(resumes)),
        ("LEARNING_PROGRESS", "RETAINED_MINIMAL", progress_count),
        ("APPLICATIONS", "RETAINED_MINIMAL", application_count),
        ("CREDENTIALS", "RETAINED_MINIMAL", credential_count),
        ("NOTIFICATIONS_TASKS", "REVOKED", notification_count + cancelled),
        ("PRIVACY_REQUESTS", "RETAINED_MINIMAL", request_count),
        ("SUBSCRIPTIONS_PAYMENTS", "RETAINED_MINIMAL", None),
        ("SECURITY_EVIDENCE", "RETAINED_MINIMAL", None),
    )
    for version, (component, disposition, count) in enumerate(dispositions, start=1):
        _record_disposition(
            db,
            request_id=row.id,
            user_id=user_id,
            version=version,
            component=component,
            disposition=disposition,
            row_count=count,
            now=now,
        )


def list_requests(db: Session, *, user_id: int, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
    _subject(db, user_id, lock=False)
    rows = db.query(R13PrivacyRequest).filter(R13PrivacyRequest.subject_user_id == user_id).order_by(R13PrivacyRequest.created_at.desc(), R13PrivacyRequest.id.desc()).offset(offset).limit(limit).all()
    return [serialize_request(db, row) for row in rows]


def get_request(db: Session, *, user_id: int, public_id: UUID) -> dict[str, Any]:
    _subject(db, user_id, lock=False)
    return serialize_request(db, _read_row(db, user_id, public_id))


def receipt(db: Session, *, user_id: int, public_id: UUID) -> dict[str, Any]:
    _subject(db, user_id, lock=False)
    row = _read_row(db, user_id, public_id)
    events = {
        item[0]
        for item in db.query(R13PrivacyDispositionEvent.component_code)
        .filter(R13PrivacyDispositionEvent.request_id == row.id)
        .all()
    }
    return {"public_id": str(row.public_id), "request_kind": row.request_kind, "state": row.state, "state_version": row.state_version, "receipt_version": row.receipt_version, "receipt_digest": row.receipt_digest, "disposition_complete": row.state == "COMPLETED" and events == _DISPOSITION_COMPONENTS}


def build_export(db: Session, *, user_id: int, now: datetime) -> bytes:
    user = db.query(User).filter(User.id == user_id).one()
    target_rows = db.execute(text("SELECT company, role_title, location, matched_skills, missing_skills, roadmap_id, is_active FROM user_targets WHERE user_id=:user_id"), {"user_id": user_id}).mappings().all()
    progress = db.query(LearningProgress).filter(LearningProgress.user_id == user_id).all()
    credentials = db.query(CandidateCredential).filter(CandidateCredential.user_id == user_id).all()
    payload = {
        "export_version": EXPORT_VERSION,
        "generated_at": now.isoformat(),
        "profile": {"full_name": user.full_name, "email": user.email, "role": user.role.value if hasattr(user.role, "value") else str(user.role)},
        "targets": [dict(item) for item in target_rows],
        "learning_progress": [{"roadmap_id": p.roadmap_id, "skill_key": p.skill_key, "item_type": p.item_type, "item_key": p.item_key, "status": p.status, "xp_earned": p.xp_earned, "updated_at": p.updated_at.isoformat() if p.updated_at else None} for p in progress],
        "credentials": [{"public_id": str(c.public_id), "credential_kind": c.credential_kind, "title": c.title, "issuer": c.issuer, "skill_keys": list(c.skill_keys or []), "status": c.status, "verification_mode": c.verification_mode, "earned_at": c.earned_at.isoformat() if c.earned_at else None, "expires_at": c.expires_at.isoformat() if c.expires_at else None, "evidence_present": c.evidence_url is not None} for c in credentials],
    }
    rendered = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
    if len(rendered) > MAX_EXPORT_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Privacy export exceeds the maximum size")
    return rendered


def _mark_task_terminal(task: R13TaskIntent, *, now: datetime, outcome: str, failure: str | None = None) -> None:
    task.state = "SUCCEEDED" if outcome == "SUCCEEDED" else "FAILED_REVIEW"
    task.lease_owner = None
    task.lease_expires_at = None
    task.outcome_code = outcome
    task.failure_class = failure
    task.payload_ciphertext = None
    task.payload_key_version = None
    task.terminal_at = _next_time(task.updated_at, now)
    task.updated_at = task.terminal_at


def process_export_task(
    db: Session,
    *,
    task_id: int,
    worker: str,
    now: datetime | None = None,
    storage: Any | None = None,
) -> dict[str, Any]:
    """Run a reserved export with commit-separated storage I/O.

    The reservation is committed before ``storage.put``. Re-running a pending
    artifact reuses its opaque key and digest, making crashes before or after
    the storage write recoverable without duplicate publication.
    """
    instant = _now(now)
    task = db.query(R13TaskIntent).filter(R13TaskIntent.id == task_id).with_for_update().one()
    if task.state in {"SUCCEEDED", "FAILED_REVIEW", "CANCELLED", "RECONCILIATION_REQUIRED"}:
        request = db.query(R13PrivacyRequest).filter(R13PrivacyRequest.result_task_id == task.id).one_or_none()
        if task.state == "SUCCEEDED" and request is not None:
            return serialize_request(db, request)
        raise HTTPException(status.HTTP_409_CONFLICT, "Privacy export task is no longer runnable")
    if task.state == "QUEUED":
        task.state = "LEASED"
        task.attempt_count += 1
        task.lease_generation += 1
        task.lease_owner = worker
        task.lease_expires_at = _next_time(task.updated_at, instant) + timedelta(minutes=5)
        task.updated_at = _next_time(task.updated_at, instant)
        db.flush()
    if task.state != "LEASED":
        raise HTTPException(status.HTTP_409_CONFLICT, "Privacy export task is not leased")
    try:
        assert_side_effect_lease(task, owner=worker, generation=task.lease_generation, now=instant)
    except Exception:
        raise HTTPException(status.HTTP_409_CONFLICT, "Privacy export lease is no longer valid") from None
    if task.task_kind != "PRIVACY_EXPORT" or task.user_id is None or task.subject_access_generation is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Privacy export task is invalid")
    subject = db.query(R13PrivacySubjectState).filter(R13PrivacySubjectState.subject_user_id == task.user_id).with_for_update().one_or_none()
    request = db.query(R13PrivacyRequest).filter(R13PrivacyRequest.result_task_id == task.id).with_for_update().one_or_none()
    if subject is None or request is None or subject.state != "ACTIVE" or subject.access_generation != task.subject_access_generation:
        _mark_task_terminal(task, now=instant, outcome="FAILED_REVIEW", failure="STALE_SUBJECT_GENERATION")
        db.commit()
        raise HTTPException(status.HTTP_409_CONFLICT, "Privacy export was revoked")
    artifact = db.query(R13PrivacyArtifact).filter(R13PrivacyArtifact.request_id == request.id).with_for_update().first()
    rendered = build_export(db, user_id=task.user_id, now=instant)
    content_digest = hashlib.sha256(rendered).hexdigest()
    if artifact is None:
        artifact = R13PrivacyArtifact(
            public_id=uuid4(), request_id=request.id, subject_user_id=task.user_id,
            task_id=task.id, artifact_version=EXPORT_VERSION, format="JSON",
            storage_backend="PRIVATE_S3" if str(getattr(settings, "RESUME_STORAGE_BACKEND", "local")).casefold() == "s3" else "PRIVATE_LOCAL",
            storage_key=new_resume_storage_key(), content_digest=content_digest,
            byte_size=len(rendered), state="PENDING_WRITE", created_at=instant,
            updated_at=instant, expires_at=instant + EXPORT_TTL,
        )
        db.add(artifact)
    elif artifact.content_digest != content_digest or artifact.byte_size != len(rendered):
        raise HTTPException(status.HTTP_409_CONFLICT, "Privacy export payload changed")
    elif artifact.state in {"CLEANED", "EXPIRED", "CLEANUP_PENDING"}:
        raise HTTPException(status.HTTP_409_CONFLICT, "Privacy export artifact is no longer publishable")
    elif artifact.state == "FAILED":
        artifact.state = "PENDING_WRITE"
        artifact.updated_at = _next_time(artifact.updated_at, instant)
    previous_request_state = request.state
    request.state = "PROCESSING"
    request.state_version += 1
    request.updated_at = _next_time(request.updated_at, instant)
    _event(db, request, actor_id=task.user_id, from_state=previous_request_state, now=request.updated_at, reason="EXPORT_PROCESSING")
    db.flush()
    artifact_id = artifact.id
    task_id_value = task.id
    request_id_value = request.id
    subject_user_id = task.user_id
    task_generation = task.subject_access_generation
    storage_key = artifact.storage_key
    artifact_digest = artifact.content_digest
    artifact_size = artifact.byte_size
    db.commit()

    storage = storage or create_resume_storage(settings)
    try:
        storage.put(BytesIO(rendered), expected_sha256=artifact_digest, expected_size_bytes=artifact_size, key=storage_key)
    except Exception:
        failed = db.query(R13PrivacyArtifact).filter(R13PrivacyArtifact.id == artifact_id).with_for_update().one()
        failed.state = "FAILED"
        failed.updated_at = _next_time(failed.updated_at, instant)
        db.commit()
        raise

    subject = db.query(R13PrivacySubjectState).filter(R13PrivacySubjectState.subject_user_id == subject_user_id).with_for_update().one()
    artifact = db.query(R13PrivacyArtifact).filter(R13PrivacyArtifact.id == artifact_id).with_for_update().one()
    request = db.query(R13PrivacyRequest).filter(R13PrivacyRequest.id == request_id_value).with_for_update().one()
    task = db.query(R13TaskIntent).filter(R13TaskIntent.id == task_id_value).with_for_update().one()
    if subject.state != "ACTIVE" or subject.access_generation != task_generation:
        artifact.state = "CLEANUP_PENDING"
        artifact.updated_at = _next_time(artifact.updated_at, instant)
        db.commit()
        storage.delete(storage_key, expected_sha256=artifact_digest, expected_size_bytes=artifact_size)
        artifact = db.query(R13PrivacyArtifact).filter(R13PrivacyArtifact.id == artifact_id).with_for_update().one()
        artifact.state = "CLEANED"
        artifact.cleaned_at = _next_time(artifact.updated_at, instant)
        artifact.updated_at = artifact.cleaned_at
        _mark_task_terminal(task, now=instant, outcome="FAILED_REVIEW", failure="STALE_SUBJECT_GENERATION")
        db.commit()
        raise HTTPException(status.HTTP_409_CONFLICT, "Privacy export was revoked")
    artifact.state = "READY"
    artifact.updated_at = _next_time(artifact.updated_at, instant)
    request.state = "COMPLETED"
    request.state_version += 1
    request.updated_at = _next_time(request.updated_at, artifact.updated_at)
    request.completed_at = request.updated_at
    receipt_payload = {"request_id": str(request.public_id), "artifact_digest": artifact.content_digest, "artifact_version": artifact.artifact_version, "state": request.state}
    request.receipt_version = 1
    request.receipt_digest = _digest(receipt_payload)
    _event(db, request, actor_id=task.user_id, from_state="PROCESSING", now=request.updated_at, reason="EXPORT_COMPLETED")
    create_notification(
        db,
        user_id=task.user_id,
        template_code="PRIVACY_EXPORT_READY",
        parameters={"request_version": request.state_version},
        notification_kind="ACCOUNT",
        now=request.updated_at,
        source_task_id=task.id,
    )
    task.result_digest = artifact.content_digest
    _mark_task_terminal(task, now=request.updated_at, outcome="SUCCEEDED")
    db.commit()
    return serialize_request(db, request)


def process_delete_account_task(
    db: Session,
    *,
    task_id: int,
    worker: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Finalize an already-fenced deletion after its immediate revocation phase."""
    instant = _now(now)
    task = db.query(R13TaskIntent).filter(R13TaskIntent.id == task_id).with_for_update().one()
    if task.state == "SUCCEEDED":
        request = db.query(R13PrivacyRequest).filter(R13PrivacyRequest.result_task_id == task.id).one_or_none()
        if request is not None:
            return serialize_request(db, request)
        raise HTTPException(status.HTTP_409_CONFLICT, "Account deletion receipt is unavailable")
    if task.state in {"FAILED_REVIEW", "CANCELLED", "RECONCILIATION_REQUIRED"}:
        raise HTTPException(status.HTTP_409_CONFLICT, "Account deletion task is no longer runnable")
    if task.state == "QUEUED":
        task.state = "LEASED"
        task.attempt_count += 1
        task.lease_generation += 1
        task.lease_owner = worker
        task.lease_expires_at = _next_time(task.updated_at, instant) + timedelta(minutes=5)
        task.updated_at = _next_time(task.updated_at, instant)
        db.flush()
    if task.state != "LEASED" or task.task_kind != "DELETE_ACCOUNT" or task.user_id is None or task.subject_access_generation is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Account deletion task is invalid")
    try:
        assert_side_effect_lease(task, owner=worker, generation=task.lease_generation, now=instant)
    except Exception:
        raise HTTPException(status.HTTP_409_CONFLICT, "Account deletion lease is no longer valid") from None
    subject = db.query(R13PrivacySubjectState).filter(R13PrivacySubjectState.subject_user_id == task.user_id).with_for_update().one_or_none()
    request = db.query(R13PrivacyRequest).filter(R13PrivacyRequest.result_task_id == task.id).with_for_update().one_or_none()
    if subject is None or request is None or subject.state != "DELETION_PROCESSING" or subject.access_generation != task.subject_access_generation:
        _mark_task_terminal(task, now=instant, outcome="FAILED_REVIEW", failure="STALE_SUBJECT_GENERATION")
        db.commit()
        raise HTTPException(status.HTTP_409_CONFLICT, "Account deletion was revoked")
    disposition_components = {
        item[0]
        for item in db.query(R13PrivacyDispositionEvent.component_code)
        .filter(R13PrivacyDispositionEvent.request_id == request.id)
        .all()
    }
    if disposition_components != _DISPOSITION_COMPONENTS:
        previous = request.state
        request.state = "FAILED_REVIEW"
        request.reason_code = "INCOMPLETE_DISPOSITION"
        request.state_version += 1
        request.updated_at = _next_time(request.updated_at, instant)
        _event(db, request, actor_id=task.user_id, from_state=previous, now=request.updated_at, reason="INCOMPLETE_DISPOSITION")
        subject.state = "DELETION_FAILED_REVIEW"
        subject.state_version += 1
        subject.updated_at = _next_time(subject.updated_at, request.updated_at)
        _mark_task_terminal(task, now=request.updated_at, outcome="FAILED_REVIEW", failure="INCOMPLETE_DISPOSITION")
        db.commit()
        raise HTTPException(status.HTTP_409_CONFLICT, "Account deletion requires privacy review")
    previous = request.state
    request.state = "COMPLETED"
    request.state_version += 1
    request.updated_at = _next_time(request.updated_at, instant)
    request.completed_at = request.updated_at
    receipt_payload = {"request_id": str(request.public_id), "request_kind": request.request_kind, "state": "DELETED_RESTRICTED", "dispositions": 12, "version": 1}
    request.receipt_version = 1
    request.receipt_digest = _digest(receipt_payload)
    _event(db, request, actor_id=task.user_id, from_state=previous, now=request.updated_at, reason="DELETION_COMPLETED")
    create_notification(
        db,
        user_id=task.user_id,
        template_code="PRIVACY_REQUEST_COMPLETED",
        parameters={"request_kind": "DELETE_ACCOUNT", "request_version": request.state_version},
        notification_kind="ACCOUNT",
        now=request.updated_at,
        source_task_id=task.id,
    )
    subject.state = "DELETED_RESTRICTED"
    subject.state_version += 1
    subject.updated_at = _next_time(subject.updated_at, request.updated_at)
    subject.completed_at = subject.updated_at
    _mark_task_terminal(task, now=request.updated_at, outcome="SUCCEEDED")
    db.commit()
    return serialize_request(db, request)


def cleanup_expired_artifacts(db: Session, *, now: datetime | None = None, storage: Any | None = None) -> int:
    instant = _now(now)
    rows = db.query(R13PrivacyArtifact).filter(R13PrivacyArtifact.state.in_(("READY", "EXPIRED", "FAILED", "CLEANUP_PENDING")), R13PrivacyArtifact.expires_at <= instant).with_for_update().all()
    if not rows:
        return 0
    storage = storage or create_resume_storage(settings)
    count = 0
    for artifact in rows:
        if artifact.state == "READY":
            artifact.state = "EXPIRED"
        artifact.state = "CLEANUP_PENDING"
        artifact.updated_at = _next_time(artifact.updated_at, instant)
    db.commit()
    for artifact in rows:
        try:
            storage.delete(artifact.storage_key, expected_sha256=artifact.content_digest, expected_size_bytes=artifact.byte_size)
            row = db.query(R13PrivacyArtifact).filter(R13PrivacyArtifact.id == artifact.id).with_for_update().one()
            row.state = "CLEANED"
            row.cleaned_at = _next_time(row.updated_at, instant)
            row.updated_at = row.cleaned_at
            count += 1
            db.commit()
        except Exception:
            db.rollback()
    return count
