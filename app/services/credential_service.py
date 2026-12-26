"""Candidate-owned credential lifecycle and immutable evidence services."""

from __future__ import annotations

import hashlib
import json
import unicodedata
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.content import LearningResource
from app.models.credential import (
    CandidateCredential,
    CandidateCredentialEvent,
    CandidateCredentialIdempotency,
)
from app.models.user import Role, User
from app.services.learning_resource_policy import canonical_learning_url
from app.services.skill_gap_service import skill_gap_service


TERMINAL_STATUSES = frozenset({"REJECTED", "EXPIRED", "REVOKED", "WITHDRAWN"})
ACTIVE_STATUSES = frozenset({"SELF_REPORTED", "PENDING_REVIEW", "VERIFIED_MANUAL"})
REVIEWABLE_STATUSES = frozenset({"SELF_REPORTED", "PENDING_REVIEW"})


def _now() -> datetime:
    return datetime.now(UTC)


def _normalize_text(value: str, *, field: str) -> tuple[str, str]:
    normalized = " ".join(unicodedata.normalize("NFKC", value).strip().split())
    if not normalized or len(normalized) > 200:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Invalid {field}")
    return normalized, normalized.casefold()


def _normalize_skills(values: list[str]) -> list[str]:
    result = sorted({skill_gap_service._key(value) for value in values if isinstance(value, str) and value.strip()})
    if len(result) > 20 or any(len(item) > 120 for item in result):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Invalid credential skills")
    return result


def _digest_url(value: str | None) -> str | None:
    return hashlib.sha256(value.encode("utf-8")).hexdigest() if value else None


def _payload_hash(payload: dict[str, Any]) -> str:
    # Idempotency binds the canonical semantic payload, not presentation-only
    # casing.  ``_field_payload`` retains the normalized display values for
    # responses and stores their case-folded identities separately; exclude
    # the display copies whenever those identities are present so harmless
    # whitespace/case changes replay the same command while real field
    # changes still conflict.
    canonical = dict(payload)
    if "title_normalized" in canonical:
        canonical.pop("title", None)
    if "issuer_normalized" in canonical:
        canonical.pop("issuer", None)
    return hashlib.sha256(
        json.dumps(canonical, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    ).hexdigest()


def _normalize_review_scope(values: list[str]) -> list[str]:
    allowed = {"ISSUER_PAGE", "CERTIFICATE_METADATA", "CANDIDATE_ATTESTATION"}
    scope = sorted({value for value in values if isinstance(value, str)})
    if not scope or len(scope) > 3 or any(value not in allowed for value in scope):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Invalid evidence scope")
    return scope


def _effective_status(row: CandidateCredential, *, today: date | None = None) -> str:
    today = today or datetime.now(UTC).date()
    if row.status in ACTIVE_STATUSES and row.expires_at is not None and row.expires_at < today:
        return "EXPIRED"
    return row.status


def _public_credential(
    db: Session,
    row: CandidateCredential,
    *,
    include_evidence: bool,
    state_version: int | None = None,
) -> dict[str, Any]:
    supersedes = db.get(CandidateCredential, row.supersedes_id) if row.supersedes_id else None
    payload = {
        "public_id": str(row.public_id),
        "learning_resource_id": row.learning_resource_id,
        "credential_kind": row.credential_kind,
        "title": row.title,
        "issuer": row.issuer,
        "skill_keys": list(row.skill_keys or []),
        "earned_at": row.earned_at.isoformat() if row.earned_at else None,
        "expires_at": row.expires_at.isoformat() if row.expires_at else None,
        "status": _effective_status(row),
        "verification_mode": row.verification_mode,
        "state_version": state_version if state_version is not None else row.state_version,
        "supersedes_public_id": str(supersedes.public_id) if supersedes else None,
        "created_at": row.created_at.isoformat(),
        "updated_at": row.updated_at.isoformat(),
    }
    if include_evidence:
        payload["evidence_url"] = row.evidence_url if _effective_status(row) not in TERMINAL_STATUSES else None
    else:
        payload["evidence_present"] = row.evidence_url is not None and _effective_status(row) not in TERMINAL_STATUSES
    return payload


class CredentialService:
    def __init__(self, db: Session):
        self.db = db

    def list_owned(self, user_id: int, *, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        rows = (
            self.db.query(CandidateCredential)
            .filter(CandidateCredential.user_id == user_id)
            .order_by(CandidateCredential.updated_at.desc(), CandidateCredential.id.desc())
            .offset(offset)
            .limit(limit)
            .all()
        )
        return [_public_credential(self.db, row, include_evidence=True) for row in rows]

    def get_owned(self, user_id: int, public_id: UUID) -> dict[str, Any]:
        row = self._owned_row(user_id, public_id, lock=False)
        return _public_credential(self.db, row, include_evidence=True)

    def create(
        self,
        user_id: int,
        payload: Any,
        *,
        actor_user_id: int | None = None,
        supersedes_id: int | None = None,
        operation: str = "CREATE",
    ) -> dict[str, Any]:
        actor_id = actor_user_id or user_id
        data = self._field_payload(payload)
        payload_hash = _payload_hash({"operation": operation, **data, "supersedes_id": supersedes_id})
        self._lock_user(user_id)
        replay = self._replay(user_id, actor_id, operation, payload.idempotency_key, payload_hash)
        if replay:
            replay_row, replay_version = replay
            return _public_credential(self.db, replay_row, include_evidence=(actor_id == user_id), state_version=replay_version)
        if operation == "CREATE":
            terminal_duplicate = (
                self.db.query(CandidateCredential.id)
                .filter(
                    CandidateCredential.user_id == user_id,
                    CandidateCredential.issuer_normalized == data["issuer_normalized"],
                    CandidateCredential.title_normalized == data["title_normalized"],
                    CandidateCredential.credential_kind == data["credential_kind"],
                    CandidateCredential.status.in_(TERMINAL_STATUSES),
                )
                .first()
            )
            if terminal_duplicate:
                raise HTTPException(status.HTTP_409_CONFLICT, "Use resubmission for a terminal credential")
        created = _now()
        row = CandidateCredential(
            public_id=uuid4(),
            user_id=user_id,
            learning_resource_id=data["learning_resource_id"],
            credential_kind=data["credential_kind"],
            title=data["title"],
            issuer=data["issuer"],
            title_normalized=data["title_normalized"],
            issuer_normalized=data["issuer_normalized"],
            skill_keys=data["skill_keys"],
            evidence_url=data["evidence_url"],
            evidence_url_digest=_digest_url(data["evidence_url"]),
            earned_at=data["earned_at"],
            expires_at=data["expires_at"],
            status="SELF_REPORTED",
            verification_mode="SELF_REPORTED",
            state_version=1,
            supersedes_id=supersedes_id,
            created_at=created,
            updated_at=created,
        )
        try:
            with self.db.begin_nested():
                self.db.add(row)
                self.db.flush()
                self._event(row, actor_id, "CREATED", None, None, row.evidence_url_digest, "CREATED")
                self._idempotency(user_id, actor_id, operation, payload.idempotency_key, payload_hash, row)
                self.db.flush()
        except IntegrityError:
            replay = self._replay(user_id, actor_id, operation, payload.idempotency_key, payload_hash)
            if replay:
                replay_row, replay_version = replay
                return _public_credential(self.db, replay_row, include_evidence=(actor_id == user_id), state_version=replay_version)
            raise HTTPException(status.HTTP_409_CONFLICT, "Credential already exists or conflicts") from None
        return _public_credential(self.db, row, include_evidence=(actor_id == user_id))

    def correct(self, user_id: int, public_id: UUID, payload: Any) -> dict[str, Any]:
        self._lock_user(user_id)
        row = self._owned_row(user_id, public_id, lock=True)
        data = self._correction_payload(payload, row)
        payload_hash = _payload_hash({"operation": "CORRECT", "public_id": str(public_id), **data, "expected_version": payload.expected_version})
        replay = self._replay(user_id, user_id, "CORRECT", payload.idempotency_key, payload_hash)
        if replay:
            replay_row, replay_version = replay
            return _public_credential(self.db, replay_row, include_evidence=True, state_version=replay_version)
        self._expect_version(row, payload.expected_version)
        if _effective_status(row) != row.status or row.status != "SELF_REPORTED":
            raise HTTPException(status.HTTP_409_CONFLICT, "Only self-reported credentials can be corrected")
        self._apply_fields(row, data)
        self._advance(row)
        self.db.flush()
        self._event(row, user_id, "CORRECTED", "SELF_REPORTED", row.state_version - 1, row.evidence_url_digest, "CORRECTED")
        self._idempotency(user_id, user_id, "CORRECT", payload.idempotency_key, payload_hash, row)
        self.db.flush()
        return _public_credential(self.db, row, include_evidence=True)

    def request_review(self, user_id: int, public_id: UUID, payload: Any) -> dict[str, Any]:
        self._lock_user(user_id)
        row = self._owned_row(user_id, public_id, lock=True)
        evidence_scope = _normalize_review_scope(payload.evidence_scope)
        payload_hash = _payload_hash({"operation": "REQUEST_REVIEW", "public_id": str(public_id), "expected_version": payload.expected_version, "evidence_scope": evidence_scope})
        replay = self._replay(user_id, user_id, "REQUEST_REVIEW", payload.idempotency_key, payload_hash)
        if replay:
            replay_row, replay_version = replay
            return _public_credential(self.db, replay_row, include_evidence=True, state_version=replay_version)
        self._expect_version(row, payload.expected_version)
        if _effective_status(row) != row.status or row.status != "SELF_REPORTED" or not row.evidence_url:
            raise HTTPException(status.HTTP_409_CONFLICT, "Credential is not eligible for review")
        previous = row.status
        self._advance(row)
        row.status = "PENDING_REVIEW"
        scope_digest = hashlib.sha256("|".join(evidence_scope).encode("utf-8")).hexdigest()[:32]
        row.review_code = "SCOPE_" + scope_digest
        self.db.flush()
        self._event(row, user_id, "REVIEW_REQUESTED", previous, row.state_version - 1, row.evidence_url_digest, row.review_code)
        self._idempotency(user_id, user_id, "REQUEST_REVIEW", payload.idempotency_key, payload_hash, row)
        self.db.flush()
        return _public_credential(self.db, row, include_evidence=True)

    def review(self, admin_id: int, public_id: UUID, payload: Any) -> dict[str, Any]:
        self._lock_admin(admin_id)
        row = self._row_by_public(public_id, lock=False)
        self._lock_user(row.user_id)
        row = self._owned_row(row.user_id, public_id, lock=True)
        payload_hash = _payload_hash({"operation": "REVIEW", "public_id": str(public_id), "expected_version": payload.expected_version, "decision": payload.decision, "reason_code": payload.reason_code})
        replay = self._replay(row.user_id, admin_id, "REVIEW", payload.idempotency_key, payload_hash)
        if replay:
            replay_row, replay_version = replay
            return _public_credential(self.db, replay_row, include_evidence=False, state_version=replay_version)
        self._expect_version(row, payload.expected_version)
        if _effective_status(row) != row.status or row.status != "PENDING_REVIEW":
            raise HTTPException(status.HTTP_409_CONFLICT, "Credential is not awaiting review")
        previous = row.status
        digest = row.evidence_url_digest
        self._advance(row)
        row.status = payload.decision
        row.verification_mode = "MANUAL_EVIDENCE_REVIEW" if payload.decision == "VERIFIED_MANUAL" else "SELF_REPORTED"
        row.review_code = payload.reason_code
        if payload.decision == "REJECTED":
            row.evidence_url = None
            row.evidence_url_digest = None
        self.db.flush()
        self._event(row, admin_id, "MANUAL_VERIFIED" if payload.decision == "VERIFIED_MANUAL" else "REJECTED", previous, row.state_version - 1, digest, payload.reason_code)
        self._idempotency(row.user_id, admin_id, "REVIEW", payload.idempotency_key, payload_hash, row)
        self.db.flush()
        return _public_credential(self.db, row, include_evidence=False)

    def withdraw(self, user_id: int, public_id: UUID, payload: Any) -> dict[str, Any]:
        self._lock_user(user_id)
        row = self._owned_row(user_id, public_id, lock=True)
        payload_hash = _payload_hash({"operation": "WITHDRAW", "public_id": str(public_id), "expected_version": payload.expected_version})
        replay = self._replay(user_id, user_id, "WITHDRAW", payload.idempotency_key, payload_hash)
        if replay:
            replay_row, replay_version = replay
            return _public_credential(self.db, replay_row, include_evidence=True, state_version=replay_version)
        self._expect_version(row, payload.expected_version)
        if row.status in TERMINAL_STATUSES and row.status != "WITHDRAWN":
            raise HTTPException(status.HTTP_409_CONFLICT, "Credential is already terminal")
        previous = row.status
        digest = row.evidence_url_digest
        self._advance(row)
        row.status = "WITHDRAWN"
        row.withdrawn_at = row.updated_at
        row.evidence_url = None
        row.evidence_url_digest = None
        self.db.flush()
        self._event(row, user_id, "WITHDRAWN", previous, row.state_version - 1, digest, "CANDIDATE_WITHDRAWAL")
        self._idempotency(user_id, user_id, "WITHDRAW", payload.idempotency_key, payload_hash, row)
        self.db.flush()
        return _public_credential(self.db, row, include_evidence=True)

    def resubmit(self, user_id: int, superseded_public_id: UUID, payload: Any) -> dict[str, Any]:
        self._lock_user(user_id)
        previous = self._owned_row(user_id, superseded_public_id, lock=True)
        if previous.status == "VERIFIED_MANUAL" and _effective_status(previous) == "EXPIRED":
            prior_status = previous.status
            prior_version = previous.state_version
            digest = previous.evidence_url_digest
            self._advance(previous)
            previous.status = "EXPIRED"
            previous.review_code = "DATE_EXPIRED"
            previous.evidence_url = None
            previous.evidence_url_digest = None
            self.db.flush()
            self._event(
                previous,
                user_id,
                "EXPIRED",
                prior_status,
                prior_version,
                digest,
                "DATE_EXPIRED",
            )
            self.db.flush()
        if _effective_status(previous) not in TERMINAL_STATUSES:
            raise HTTPException(status.HTTP_409_CONFLICT, "Only terminal credentials can be resubmitted")
        return self.create(user_id, payload, supersedes_id=previous.id, operation="RESUBMIT")

    def lifecycle(self, admin_id: int, public_id: UUID, payload: Any) -> dict[str, Any]:
        self._lock_admin(admin_id)
        row = self._row_by_public(public_id, lock=False)
        self._lock_user(row.user_id)
        row = self._owned_row(row.user_id, public_id, lock=True)
        payload_hash = _payload_hash({"operation": payload.decision, "public_id": str(public_id), "expected_version": payload.expected_version, "reason_code": payload.reason_code})
        # Migration 17 intentionally allows only REVIEW as the idempotency
        # operation for administrator state decisions; the payload binds the
        # explicit EXPIRED/REVOKED decision.
        replay = self._replay(row.user_id, admin_id, "REVIEW", payload.idempotency_key, payload_hash)
        if replay:
            replay_row, replay_version = replay
            return _public_credential(self.db, replay_row, include_evidence=False, state_version=replay_version)
        self._expect_version(row, payload.expected_version)
        if row.status != "VERIFIED_MANUAL":
            raise HTTPException(status.HTTP_409_CONFLICT, "Only manually verified credentials can be expired or revoked")
        previous = row.status
        digest = row.evidence_url_digest
        self._advance(row)
        row.status = payload.decision
        row.review_code = payload.reason_code
        row.evidence_url = None
        row.evidence_url_digest = None
        self.db.flush()
        self._event(row, admin_id, payload.decision, previous, row.state_version - 1, digest, payload.reason_code)
        self._idempotency(row.user_id, admin_id, "REVIEW", payload.idempotency_key, payload_hash, row)
        self.db.flush()
        return _public_credential(self.db, row, include_evidence=False)

    def _lock_user(self, user_id: int) -> User:
        user = self.db.query(User).filter(User.id == user_id).with_for_update().first()
        if user is None or not user.is_active:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account is unavailable")
        return user

    def _lock_admin(self, user_id: int) -> User:
        user = self._lock_user(user_id)
        if user.role != Role.ADMIN:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions")
        return user

    def _row_by_public(self, public_id: UUID, *, lock: bool) -> CandidateCredential:
        query = self.db.query(CandidateCredential).filter(CandidateCredential.public_id == public_id)
        if lock:
            query = query.with_for_update()
        row = query.first()
        if row is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Credential not found")
        return row

    def _owned_row(self, user_id: int, public_id: UUID, *, lock: bool) -> CandidateCredential:
        row = self._row_by_public(public_id, lock=lock)
        if row.user_id != user_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Credential not found")
        return row

    def _replay(
        self,
        user_id: int,
        actor_id: int,
        operation: str,
        key: str,
        payload_hash: str,
    ) -> tuple[CandidateCredential, int] | None:
        row = (
            self.db.query(CandidateCredentialIdempotency)
            .filter(
                CandidateCredentialIdempotency.user_id == user_id,
                CandidateCredentialIdempotency.actor_user_id == actor_id,
                CandidateCredentialIdempotency.operation == operation,
                CandidateCredentialIdempotency.idempotency_key == key,
            )
            .with_for_update()
            .first()
        )
        if row is None:
            return None
        if row.payload_hash != payload_hash:
            raise HTTPException(status.HTTP_409_CONFLICT, "Idempotency key payload conflict")
        credential = self.db.get(CandidateCredential, row.credential_id)
        if credential is None or credential.user_id != user_id:
            raise HTTPException(status.HTTP_409_CONFLICT, "Credential replay is unavailable")
        return credential, row.result_state_version

    def _idempotency(self, user_id: int, actor_id: int, operation: str, key: str, payload_hash: str, row: CandidateCredential) -> None:
        self.db.add(CandidateCredentialIdempotency(
            user_id=user_id,
            actor_user_id=actor_id,
            operation=operation,
            idempotency_key=key,
            payload_hash=payload_hash,
            credential_id=row.id,
            result_state_version=row.state_version,
            created_at=row.updated_at,
        ))

    def _event(self, row: CandidateCredential, actor_id: int, event_type: str, previous_status: str | None, previous_version: int | None, digest: str | None, reason: str) -> None:
        self.db.add(CandidateCredentialEvent(
            credential_id=row.id,
            user_id=row.user_id,
            actor_user_id=actor_id,
            event_type=event_type,
            from_status=previous_status,
            to_status=row.status,
            from_version=previous_version,
            to_version=row.state_version,
            reason_code=reason,
            evidence_digest=digest,
            occurred_at=row.updated_at,
        ))

    @staticmethod
    def _advance(row: CandidateCredential) -> None:
        row.state_version += 1
        instant = _now()
        previous = row.updated_at
        if previous.tzinfo is None:
            previous = previous.replace(tzinfo=UTC)
        row.updated_at = max(instant, previous + timedelta(microseconds=1))

    @staticmethod
    def _expect_version(row: CandidateCredential, expected: int) -> None:
        if row.state_version != expected:
            raise HTTPException(status.HTTP_409_CONFLICT, "Credential version is stale")

    def _field_payload(self, payload: Any) -> dict[str, Any]:
        title, title_normalized = _normalize_text(payload.title, field="title")
        issuer, issuer_normalized = _normalize_text(payload.issuer, field="issuer")
        evidence_url = canonical_learning_url(payload.evidence_url) if payload.evidence_url else None
        if payload.evidence_url and evidence_url is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Evidence URL is not an approved HTTPS destination")
        if payload.earned_at and payload.expires_at and payload.expires_at < payload.earned_at:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Credential expiry precedes earned date")
        resource_id = payload.learning_resource_id
        if resource_id is not None:
            resource = self.db.get(LearningResource, resource_id)
            if resource is None or not resource.active or not resource.verified or resource.review_status != "APPROVED":
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Learning resource is unavailable")
        return {
            "credential_kind": payload.credential_kind,
            "title": title,
            "issuer": issuer,
            "title_normalized": title_normalized,
            "issuer_normalized": issuer_normalized,
            "skill_keys": _normalize_skills(payload.skill_keys),
            "learning_resource_id": resource_id,
            "evidence_url": evidence_url,
            "earned_at": payload.earned_at,
            "expires_at": payload.expires_at,
        }

    def _correction_payload(self, payload: Any, row: CandidateCredential) -> dict[str, Any]:
        values = {
            "credential_kind": row.credential_kind,
            "title": payload.title if payload.title is not None else row.title,
            "issuer": payload.issuer if payload.issuer is not None else row.issuer,
            "skill_keys": payload.skill_keys if payload.skill_keys is not None else list(row.skill_keys or []),
            "learning_resource_id": payload.learning_resource_id if payload.learning_resource_id is not None else row.learning_resource_id,
            "evidence_url": payload.evidence_url if payload.evidence_url is not None else row.evidence_url,
            "earned_at": payload.earned_at if payload.earned_at is not None else row.earned_at,
            "expires_at": payload.expires_at if payload.expires_at is not None else row.expires_at,
        }
        return self._field_payload(type("CredentialFields", (), values)())

    @staticmethod
    def _apply_fields(row: CandidateCredential, data: dict[str, Any]) -> None:
        for key in ("title", "issuer", "title_normalized", "issuer_normalized", "skill_keys", "learning_resource_id", "evidence_url", "earned_at", "expires_at"):
            setattr(row, key, data[key])
        row.evidence_url_digest = _digest_url(data["evidence_url"])
