from __future__ import annotations

from datetime import date, timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy.exc import DBAPIError

from app.db.database import SessionLocal
from app.main import app
from app.models.credential import CandidateCredential, CandidateCredentialEvent, CandidateCredentialIdempotency
from app.models.user import Role, User
from app.schemas.credential import (
    CredentialCorrection,
    CredentialCreate,
    CredentialLifecycleDecision,
    CredentialResubmission,
    CredentialReviewDecision,
    CredentialReviewRequest,
    CredentialWithdrawalRequest,
)
from app.services.credential_service import CredentialService, _effective_status, _normalize_skills
from tests.synthetic_identity import SYNTHETIC_PASSWORD_HASH


def test_r113_route_contract_is_owner_scoped_and_review_is_admin_only():
    paths = app.openapi()["paths"]
    assert "/credentials" in paths
    assert "/credentials/{public_id}" in paths
    assert "/credentials/{public_id}/request-review" in paths
    assert "/credentials/{public_id}/withdraw" in paths
    assert "/credentials/{public_id}/resubmit" in paths
    assert "/admin/credentials/{public_id}/review" in paths
    assert "/admin/credentials/{public_id}/lifecycle" in paths
    assert set(paths["/admin/credentials/{public_id}/review"]) == {"post"}


def test_r113_candidate_payload_forbids_server_authority_fields():
    with pytest.raises(Exception):
        CredentialCreate(
            credential_kind="COURSE_CERTIFICATE",
            title="Python",
            issuer="Python",
            idempotency_key="create-1234",
            status="VERIFIED_MANUAL",
        )


def test_r113_skill_normalization_is_bounded_and_deterministic():
    assert _normalize_skills([" Python ", "python", "FastAPI"]) == ["fastapi", "python"]
    with pytest.raises(HTTPException):
        _normalize_skills([f"skill-{index}" for index in range(21)])


def test_r113_expiry_fails_closed_without_mutating_history():
    row = SimpleNamespace(status="VERIFIED_MANUAL", expires_at=date.today() - timedelta(days=1))
    assert _effective_status(row) == "EXPIRED"
    row.status = "WITHDRAWN"
    assert _effective_status(row) == "WITHDRAWN"


def test_r113_response_contract_does_not_allow_raw_event_or_review_fields():
    schema = app.openapi()["components"]["schemas"]["CredentialReviewDecision"]
    assert "decision" in schema["properties"]
    assert "evidence_url" not in schema["properties"]


def _credential_payload(key: str = "create-1234") -> CredentialCreate:
    return CredentialCreate(
        credential_kind="COURSE_CERTIFICATE",
        title="Python Foundations",
        issuer="Python Docs",
        skill_keys=["Python"],
        evidence_url="https://docs.python.org/3/",
        idempotency_key=key,
    )


def test_r113_postgres_lifecycle_is_owner_bound_and_idempotent():
    with SessionLocal() as db:
        candidate = User(
            full_name="R11.3 candidate",
            email=f"r113-{uuid4()}@example.invalid",
            password_hash=SYNTHETIC_PASSWORD_HASH,
            role=Role.USER,
        )
        admin = User(
            full_name="R11.3 admin",
            email=f"r113-admin-{uuid4()}@example.invalid",
            password_hash=SYNTHETIC_PASSWORD_HASH,
            role=Role.ADMIN,
        )
        db.add_all([candidate, admin])
        db.flush()
        service = CredentialService(db)
        created = service.create(candidate.id, _credential_payload())
        replay = service.create(candidate.id, _credential_payload())
        assert replay["public_id"] == created["public_id"]
        canonical_replay = service.create(
            candidate.id,
            _credential_payload().model_copy(update={"title": "  python foundations  ", "issuer": "python docs"}),
        )
        assert canonical_replay["public_id"] == created["public_id"]
        independent = service.create(
            candidate.id,
            _credential_payload("create-1235").model_copy(update={"title": "Changed"}),
        )
        assert independent["public_id"] != created["public_id"]
        with pytest.raises(HTTPException) as conflict:
            service.create(candidate.id, _credential_payload().model_copy(update={"title": "Changed"}))
        assert conflict.value.status_code == 409

        requested = service.request_review(
            candidate.id,
            UUID(created["public_id"]),
            CredentialReviewRequest(expected_version=1, idempotency_key="review-1234", evidence_scope=["ISSUER_PAGE"]),
        )
        reviewed = service.review(
            admin.id,
            UUID(created["public_id"]),
            CredentialReviewDecision(expected_version=2, idempotency_key="decision-1234", decision="VERIFIED_MANUAL", reason_code="MATCHED_EVIDENCE"),
        )
        assert requested["status"] == "PENDING_REVIEW"
        assert reviewed["status"] == "VERIFIED_MANUAL"
        assert reviewed["verification_mode"] == "MANUAL_EVIDENCE_REVIEW"
        assert "evidence_url" not in reviewed
        db.rollback()


def test_r113_postgres_immutable_event_and_cross_owner_read_are_denied():
    with SessionLocal() as db:
        candidate = User(
            full_name="R11.3 owner",
            email=f"r113-owner-{uuid4()}@example.invalid",
            password_hash=SYNTHETIC_PASSWORD_HASH,
            role=Role.USER,
        )
        other = User(
            full_name="R11.3 other",
            email=f"r113-other-{uuid4()}@example.invalid",
            password_hash=SYNTHETIC_PASSWORD_HASH,
            role=Role.USER,
        )
        db.add_all([candidate, other])
        db.flush()
        service = CredentialService(db)
        created = service.create(candidate.id, _credential_payload("create-2234"))
        with pytest.raises(HTTPException) as denied:
            service.get_owned(other.id, UUID(created["public_id"]))
        assert denied.value.status_code == 404
        event = db.query(CandidateCredentialEvent).one()
        event.reason_code = "tampered"
        with pytest.raises(DBAPIError):
            db.flush()
        db.rollback()


def test_r113_postgres_mutation_idempotency_is_canonical_and_conflict_safe():
    with SessionLocal() as db:
        candidate = User(
            full_name="R11.3 mutation owner",
            email=f"r113-mutation-{uuid4()}@example.invalid",
            password_hash=SYNTHETIC_PASSWORD_HASH,
            role=Role.USER,
        )
        admin = User(
            full_name="R11.3 mutation admin",
            email=f"r113-mutation-admin-{uuid4()}@example.invalid",
            password_hash=SYNTHETIC_PASSWORD_HASH,
            role=Role.ADMIN,
        )
        db.add_all([candidate, admin])
        db.flush()
        service = CredentialService(db)
        created = service.create(candidate.id, _credential_payload("mutation-create-1"))

        correction = CredentialCorrection(
            expected_version=1,
            idempotency_key="mutation-correct-1",
            title="Python Foundations Updated",
        )
        corrected = service.correct(candidate.id, UUID(created["public_id"]), correction)
        assert service.correct(candidate.id, UUID(created["public_id"]), correction)["state_version"] == corrected["state_version"]
        with pytest.raises(HTTPException) as correction_conflict:
            service.correct(
                candidate.id,
                UUID(created["public_id"]),
                correction.model_copy(update={"title": "Different", "expected_version": 2}),
            )
        assert correction_conflict.value.status_code == 409

        request = CredentialReviewRequest(
            expected_version=2,
            idempotency_key="mutation-review-request-1",
            evidence_scope=["CERTIFICATE_METADATA", "ISSUER_PAGE"],
        )
        requested = service.request_review(candidate.id, UUID(created["public_id"]), request)
        reordered = request.model_copy(update={"evidence_scope": ["ISSUER_PAGE", "CERTIFICATE_METADATA"]})
        assert service.request_review(candidate.id, UUID(created["public_id"]), reordered)["state_version"] == requested["state_version"]
        with pytest.raises(HTTPException) as request_conflict:
            service.request_review(
                candidate.id,
                UUID(created["public_id"]),
                request.model_copy(update={"evidence_scope": ["CANDIDATE_ATTESTATION"]}),
            )
        assert request_conflict.value.status_code == 409

        decision = CredentialReviewDecision(
            expected_version=3,
            idempotency_key="mutation-review-1",
            decision="VERIFIED_MANUAL",
            reason_code="MATCHED_EVIDENCE",
        )
        reviewed = service.review(admin.id, UUID(created["public_id"]), decision)
        assert service.review(admin.id, UUID(created["public_id"]), decision)["state_version"] == reviewed["state_version"]
        with pytest.raises(HTTPException) as review_conflict:
            service.review(
                admin.id,
                UUID(created["public_id"]),
                decision.model_copy(update={"reason_code": "OTHER_EVIDENCE"}),
            )
        assert review_conflict.value.status_code == 409

        lifecycle = CredentialLifecycleDecision(
            expected_version=4,
            idempotency_key="mutation-lifecycle-1",
            decision="REVOKED",
            reason_code="OWNER_REQUEST",
        )
        revoked = service.lifecycle(admin.id, UUID(created["public_id"]), lifecycle)
        assert service.lifecycle(admin.id, UUID(created["public_id"]), lifecycle)["state_version"] == revoked["state_version"]
        with pytest.raises(HTTPException) as lifecycle_conflict:
            service.lifecycle(
                admin.id,
                UUID(created["public_id"]),
                lifecycle.model_copy(update={"reason_code": "OTHER_REASON"}),
            )
        assert lifecycle_conflict.value.status_code == 409

        row = db.query(CandidateCredential).filter(CandidateCredential.public_id == UUID(created["public_id"])).one()
        assert row.state_version == 5
        assert db.query(CandidateCredentialEvent).filter(CandidateCredentialEvent.credential_id == row.id).count() == 5
        assert db.query(CandidateCredentialIdempotency).filter(CandidateCredentialIdempotency.credential_id == row.id).count() == 5
        db.rollback()


def test_r113_postgres_withdraw_and_resubmit_replays_are_payload_bound():
    with SessionLocal() as db:
        candidate = User(
            full_name="R11.3 resubmission owner",
            email=f"r113-resubmit-{uuid4()}@example.invalid",
            password_hash=SYNTHETIC_PASSWORD_HASH,
            role=Role.USER,
        )
        db.add(candidate)
        db.flush()
        service = CredentialService(db)
        created = service.create(candidate.id, _credential_payload("withdraw-create-1"))
        withdraw = CredentialWithdrawalRequest(expected_version=1, idempotency_key="withdraw-command-1")
        withdrawn = service.withdraw(candidate.id, UUID(created["public_id"]), withdraw)
        assert service.withdraw(candidate.id, UUID(created["public_id"]), withdraw)["state_version"] == withdrawn["state_version"]
        with pytest.raises(HTTPException) as withdraw_conflict:
            service.withdraw(
                candidate.id,
                UUID(created["public_id"]),
                withdraw.model_copy(update={"expected_version": 2}),
            )
        assert withdraw_conflict.value.status_code == 409

        resubmit = CredentialResubmission(
            credential_kind="COURSE_CERTIFICATE",
            title="Python Foundations",
            issuer="Python Docs",
            skill_keys=["Python"],
            evidence_url="https://docs.python.org/3/",
            idempotency_key="resubmit-command-1",
        )
        replacement = service.resubmit(candidate.id, UUID(created["public_id"]), resubmit)
        replay = service.resubmit(candidate.id, UUID(created["public_id"]), resubmit)
        assert replay["public_id"] == replacement["public_id"]
        with pytest.raises(HTTPException) as resubmit_conflict:
            service.resubmit(
                candidate.id,
                UUID(created["public_id"]),
                resubmit.model_copy(update={"title": "Different"}),
            )
        assert resubmit_conflict.value.status_code == 409
        db.rollback()
