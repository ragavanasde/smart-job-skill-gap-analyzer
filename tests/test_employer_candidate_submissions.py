from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import inspect, text
from sqlalchemy.exc import DBAPIError

from app.db.database import SessionLocal, engine
from app.db.migrations import MIGRATION_OWNED_TABLES
from app.db.migrations.runner import MIGRATIONS, downgrade_latest, upgrade_all
from app.db.migrations.runner_types import MigrationSafetyError
from app.db.migrations.versions import (
    v20261217_03_employer_candidate_submissions as migration,
    v20261218_01_employer_recruitment_workspace as recruitment_migration,
    v20261219_01_learning_catalog_credentials as catalog_credentials_migration,
)
from app.models.employer_job import (
    EmployerJobDraft,
    EmployerJobDraftRevision,
    EmployerJobPublication,
    EmployerJobSubmission,
    EmployerJobSubmissionDisclosure,
    EmployerJobSubmissionEvent,
    EmployerJobSubmissionIdempotency,
)
from app.models.job_application import JobApplication
from app.models.organization import Organization, OrganizationMembership
from app.models.resume_history import ResumeHistory
from app.models.user import Role, User
from app.services.employer_job_publication_service import close_publication, publish_draft
from app.services.employer_job_submission_service import (
    CONSENT_POLICY_VERSION,
    authorize_internal_disclosure,
    candidate_submission_receipt,
    submit_candidate,
    withdraw_candidate_submission,
)
from app.services.organization_lifecycle_service import transition_lifecycle
from tests.synthetic_identity import SYNTHETIC_PASSWORD_HASH


PREFIX = "r103-submission-"
NOW = datetime(2026, 12, 17, 12, tzinfo=UTC)
PREDECESSOR_HASHES = {
    "v20261128_01_active_schema_baseline.py": "043f4632e2eaf39480f1c344edfc35ebf297a5063b72f66c7238583f8fc1014d",
    "v20261129_01_resume_storage_metadata.py": "052cfda9a621a01f5b3d8a8ba98fccbbaacafbfeca0ba173d982283c54a3a4f7",
    "v20261130_01_identity_foundation.py": "179356a63e1d93c5080b059707252fe6a37314cddbc35ae3e57ff3bb6d86912c",
    "v20261201_01_verification_delivery_fencing.py": "2d9b9b7d66b103be3f8d66edcf9057a478bdb192c0ca867aaa517e1f22d266f1",
    "v20261201_02_authentication_session_security.py": "9881ae6c19449a3b00dbbe9a65b77eb0bf19264afc2f6129fbb6dcf3b24b960c",
    "v20261203_01_mfa_foundation.py": "3d7b7df21b0c3127ab7c6881a96ea5bb5d1c1e28d91acf6598ae3538be3cc4b2",
    "v20261203_02_mfa_privileged_recovery.py": "2d846d83891d9b0338c5042e1f6c2cb63da9c915776226bb8b32d51771c318dd",
    "v20261204_01_ownership_integrity.py": "a26ab5b593f816b018d8744ade5be47cb5be3a9836a41790c0828c5763a5d252",
    "v20261205_01_application_target_role_integrity.py": "adfe5aa0d2d489beb93be845ba3a51c9ef0dde6cd5a5ab2f51b6402dec5509f2",
    "v20261211_01_catalog_lifecycle_evidence_integrity.py": "23f73739da21fc57d66bc2f2b2ee1bf095b4106e13319d349dc95c7751424aea",
    "v20261213_01_job_source_provenance.py": "4411cb1a8d74969ba2628f7a8a41eea8a69f09838550f524d47b3ce4668786c1",
    "v20261214_01_employer_organization_foundation.py": "356622db70c5e790d3156aac9ca8afa5a0337e31fbd600b8e23a410cbd402509",
    "v20261217_01_employer_job_drafts.py": "44320905e17790c5c4e35092a13a86a69ebf2d7cf4fd9399c44b3e56ef724571",
    "v20261217_02_employer_job_publication_lifecycle.py": "a1dc5373d8cec79cb9e99f43b341d8d63914bdd3c56c013f844699e7e8673472",
}


def _cleanup() -> None:
    tables = set(inspect(engine).get_table_names())
    if "organizations" not in tables:
        return
    with engine.begin() as connection:
        organization_ids = list(
            connection.execute(
                text("SELECT id FROM organizations WHERE legal_name LIKE :prefix"),
                {"prefix": f"{PREFIX}%"},
            ).scalars()
        )
        user_ids = list(
            connection.execute(
                text("SELECT id FROM users WHERE email LIKE :prefix"),
                {"prefix": f"{PREFIX}%"},
            ).scalars()
        )
        job_ids = []
        if organization_ids and "employer_job_publications" in tables:
            job_ids = list(
                connection.execute(
                    text(
                        "SELECT job_id FROM employer_job_publications "
                        "WHERE organization_id = ANY(:ids)"
                    ),
                    {"ids": organization_ids},
                ).scalars()
            )
        if "employer_job_submissions" in tables and organization_ids:
            recruitment_tables = (
                "employer_recruitment_access_events",
                "employer_recruitment_idempotency",
                "employer_recruitment_events",
                "employer_recruitment_cases",
            )
            if set(recruitment_tables) <= tables:
                for table_name in recruitment_tables:
                    connection.execute(text(f"ALTER TABLE {table_name} DISABLE TRIGGER USER"))
                for table_name in recruitment_tables:
                    connection.execute(
                        text(f"DELETE FROM {table_name} WHERE organization_id = ANY(:ids)"),
                        {"ids": organization_ids},
                    )
                for table_name in reversed(recruitment_tables):
                    connection.execute(text(f"ALTER TABLE {table_name} ENABLE TRIGGER USER"))
            submission_tables = (
                "employer_job_submission_idempotency",
                "employer_job_submission_events",
                "employer_job_submission_disclosures",
                "employer_job_submissions",
            )
            for table_name in submission_tables:
                connection.execute(text(f"ALTER TABLE {table_name} DISABLE TRIGGER USER"))
            for table_name in submission_tables:
                connection.execute(
                    text(f"DELETE FROM {table_name} WHERE organization_id = ANY(:ids)"),
                    {"ids": organization_ids},
                )
            for table_name in reversed(submission_tables):
                connection.execute(text(f"ALTER TABLE {table_name} ENABLE TRIGGER USER"))
        if organization_ids:
            publication_tables = (
                "employer_job_publication_idempotency",
                "employer_job_publication_events",
                "employer_job_publications",
            )
            for table_name in publication_tables:
                connection.execute(text(f"ALTER TABLE {table_name} DISABLE TRIGGER USER"))
            for table_name in publication_tables:
                connection.execute(
                    text(f"DELETE FROM {table_name} WHERE organization_id = ANY(:ids)"),
                    {"ids": organization_ids},
                )
            for table_name in reversed(publication_tables):
                connection.execute(text(f"ALTER TABLE {table_name} ENABLE TRIGGER USER"))
            draft_tables = (
                "employer_job_draft_idempotency",
                "employer_job_draft_revisions",
                "employer_job_drafts",
            )
            for table_name in draft_tables:
                connection.execute(text(f"ALTER TABLE {table_name} DISABLE TRIGGER USER"))
            for table_name in draft_tables:
                connection.execute(
                    text(f"DELETE FROM {table_name} WHERE organization_id = ANY(:ids)"),
                    {"ids": organization_ids},
                )
            for table_name in reversed(draft_tables):
                connection.execute(text(f"ALTER TABLE {table_name} ENABLE TRIGGER USER"))
        if user_ids:
            from tests.session_helpers import remove_default_r13_subject_states

            remove_default_r13_subject_states(connection, user_ids)
            connection.execute(
                text("DELETE FROM job_applications WHERE user_id = ANY(:ids)"),
                {"ids": user_ids},
            )
            connection.execute(
                text("DELETE FROM resume_history WHERE user_id = ANY(:ids)"),
                {"ids": user_ids},
            )
        if job_ids:
            connection.execute(text("ALTER TABLE job_versions DISABLE TRIGGER trg_job_versions_immutable"))
            connection.execute(
                text("DELETE FROM job_versions WHERE job_id = ANY(:ids)"),
                {"ids": job_ids},
            )
            connection.execute(
                text("DELETE FROM job_source_records WHERE job_id = ANY(:ids)"),
                {"ids": job_ids},
            )
            connection.execute(text("ALTER TABLE job_versions ENABLE TRIGGER trg_job_versions_immutable"))
            connection.execute(
                text("DELETE FROM jobs WHERE id = ANY(:ids)"), {"ids": job_ids}
            )
        if organization_ids:
            organization_tables = (
                "organization_verification_events",
                "organization_audit_events",
                "organization_invitations",
                "organization_legal_identifiers",
                "organization_memberships",
                "organizations",
            )
            for table_name in organization_tables:
                connection.execute(text(f"ALTER TABLE {table_name} DISABLE TRIGGER USER"))
            for table_name in organization_tables[:-1]:
                connection.execute(
                    text(f"DELETE FROM {table_name} WHERE organization_id = ANY(:ids)"),
                    {"ids": organization_ids},
                )
            connection.execute(
                text("DELETE FROM organizations WHERE id = ANY(:ids)"),
                {"ids": organization_ids},
            )
            for table_name in reversed(organization_tables):
                connection.execute(text(f"ALTER TABLE {table_name} ENABLE TRIGGER USER"))
        if user_ids:
            connection.execute(
                text("DELETE FROM users WHERE id = ANY(:ids)"), {"ids": user_ids}
            )


@pytest.fixture(autouse=True)
def latest_schema():
    upgrade_all(engine)
    _cleanup()
    try:
        yield
    finally:
        _cleanup()
        upgrade_all(engine)


def _user(db, label: str, *, role: Role = Role.USER) -> User:
    user = User(
        full_name=f"Synthetic {label.title()}",
        email=f"{PREFIX}{label}-{uuid4().hex}@example.test",
        password_hash=SYNTHETIC_PASSWORD_HASH,
        role=role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    return user


def _setup(db):
    verified_at = NOW - timedelta(days=1)
    owner = _user(db, "owner")
    candidate = _user(db, "candidate")
    outsider = _user(db, "outsider")
    organization = Organization(
        legal_name=f"{PREFIX}{uuid4().hex}",
        display_name="Synthetic Submission Organization",
        jurisdiction="IN",
        entity_type="PRIVATE_LIMITED",
        lifecycle_status="ACTIVE",
        verification_status="VERIFIED",
        created_by_user_id=owner.id,
        lifecycle_changed_at=verified_at,
        verification_changed_at=verified_at,
        created_at=verified_at,
        updated_at=verified_at,
    )
    db.add(organization)
    db.flush()
    db.add(
        OrganizationMembership(
            organization_id=organization.id,
            user_id=owner.id,
            role="OWNER",
            status="ACTIVE",
            created_by_user_id=owner.id,
            joined_at=verified_at,
            created_at=verified_at,
            updated_at=verified_at,
        )
    )
    draft = EmployerJobDraft(
        organization_id=organization.id,
        created_by_user_id=owner.id,
        current_version=1,
        created_at=verified_at,
        updated_at=verified_at,
    )
    db.add(draft)
    db.flush()
    snapshot = {
        "title": "Consent Boundary Engineer",
        "location": "Remote - India",
        "description": "Build privacy-preserving recruitment workflows.",
        "department": "Engineering",
        "employment_type": "FULL_TIME",
        "application_url": "https://jobs.example.test/apply/consent-boundary",
    }
    encoded = json.dumps(snapshot, sort_keys=True, separators=(",", ":"))
    db.add(
        EmployerJobDraftRevision(
            organization_id=organization.id,
            draft_id=draft.id,
            version_number=1,
            content_hash=sha256(encoded.encode()).hexdigest(),
            snapshot=snapshot,
            created_by_user_id=owner.id,
            created_at=verified_at,
        )
    )
    db.commit()
    publication = publish_draft(
        db,
        actor=owner,
        organization_public_id=organization.public_id,
        draft_public_id=draft.public_id,
        expected_draft_version=1,
        idempotency_key="r103-publish-001",
        now=NOW,
    ).publication
    db.commit()
    resume = ResumeHistory(
        user_id=candidate.id,
        content_hash=sha256(b"synthetic candidate resume").hexdigest(),
        filename="synthetic-resume.pdf",
        extracted_skills="Python, PostgreSQL",
        recommended_jobs=0,
        storage_backend="local",
        storage_key=f"synthetic/{uuid4()}.pdf",
        storage_state="AVAILABLE",
        storage_size_bytes=64,
        uploaded_at=NOW,
        storage_updated_at=NOW,
    )
    db.add(resume)
    db.commit()
    return owner, candidate, outsider, organization, publication, resume


def _submit(db, candidate, publication, resume, *, key="r103-submit-001"):
    return submit_candidate(
        db,
        actor=candidate,
        publication_public_id=publication.public_id,
        consent_policy_version=CONSENT_POLICY_VERSION,
        consent_scopes=["identity_contact", "selected_resume"],
        material_kind="SELECTED_RESUME",
        resume_history_id=resume.id,
        candidate_application_id=None,
        idempotency_key=key,
        now=NOW + timedelta(minutes=1),
    )


def test_fifteenth_manifest_schema_and_predecessor_hashes_are_exact():
    assert len(MIGRATIONS) >= 18
    assert MIGRATIONS[14] is migration
    assert MIGRATIONS[15] is recruitment_migration
    assert MIGRATIONS[16] is catalog_credentials_migration
    assert set(migration._TABLES) <= MIGRATION_OWNED_TABLES
    assert set(migration._TABLES) <= set(inspect(engine).get_table_names())
    versions = Path(__file__).resolve().parents[1] / "app/db/migrations/versions"
    assert {
        name: sha256((versions / name).read_bytes()).hexdigest()
        for name in PREDECESSOR_HASHES
    } == PREDECESSOR_HASHES
    constraints = {
        item["name"] for item in inspect(engine).get_unique_constraints("resume_history")
    }
    assert "uq_r103_resume_history_owner_digest" in constraints


def test_empty_downgrade_roundtrip_and_evidence_protection(monkeypatch):
    from tests.migration_test_helpers import restore_history_through, upgrade_through

    restore_history_through(engine, migration.VERSION)
    assert downgrade_latest(engine) == migration.VERSION
    assert upgrade_through(engine, migration.VERSION) == [migration.VERSION]
    import app.services.employer_recruitment_service as recruitment_service

    monkeypatch.setattr(
        recruitment_service,
        "create_case_for_submission",
        lambda *_args, **_kwargs: None,
    )
    with SessionLocal() as db:
        _, candidate, _, _, publication, resume = _setup(db)
        _submit(db, candidate, publication, resume)
        db.commit()
    with pytest.raises(MigrationSafetyError, match="submission evidence exists"):
        downgrade_latest(engine)


def test_fifteenth_migration_is_transactional_and_concurrent_start_safe(monkeypatch):
    from tests.migration_test_helpers import restore_history_through, upgrade_through

    restore_history_through(engine, migration.VERSION)
    assert downgrade_latest(engine) == migration.VERSION
    original_upgrade = migration.upgrade

    def fail_after_ddl(connection):
        original_upgrade(connection)
        raise RuntimeError("synthetic migration interruption")

    with monkeypatch.context() as scoped:
        scoped.setattr(migration, "upgrade", fail_after_ddl)
        with pytest.raises(RuntimeError, match="synthetic migration interruption"):
            upgrade_through(engine, migration.VERSION)
    assert not set(migration._TABLES) & set(inspect(engine).get_table_names())
    with engine.connect() as connection:
        assert migration.VERSION not in {
            row[0]
            for row in connection.execute(
                text("SELECT version FROM schema_migrations")
            )
        }

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(lambda _: upgrade_through(engine, migration.VERSION), range(2))
        )
    assert sorted(version for result in results for version in result) == [
        migration.VERSION
    ]


def test_submit_uses_server_identity_and_minimal_immutable_evidence():
    with SessionLocal() as db:
        _, candidate, _, _, publication, resume = _setup(db)
        result = _submit(db, candidate, publication, resume)
        db.commit()
        assert result.created is True
        assert result.submission.candidate_user_id == candidate.id
        assert result.submission.material_digest == resume.content_hash
        disclosure = db.query(EmployerJobSubmissionDisclosure).one()
        assert disclosure.disclosure_payload == {
            "display_name": candidate.full_name,
            "contact_email": candidate.email,
        }
        event = db.query(EmployerJobSubmissionEvent).one()
        assert event.event_type == "CONSENTED"
        serialized = json.dumps(event.__dict__, default=str)
        assert candidate.email not in serialized
        assert "synthetic candidate resume" not in serialized


def test_bounded_profile_snapshot_is_server_derived_and_strictly_allowlisted():
    with SessionLocal() as db:
        _, candidate, _, _, publication, _ = _setup(db)
        result = submit_candidate(
            db,
            actor=candidate,
            publication_public_id=publication.public_id,
            consent_policy_version=CONSENT_POLICY_VERSION,
            consent_scopes=["identity_contact", "bounded_profile"],
            material_kind="BOUNDED_PROFILE",
            resume_history_id=None,
            candidate_application_id=None,
            idempotency_key="r103-profile-001",
            now=NOW + timedelta(minutes=1),
        )
        db.commit()
        disclosure = db.query(EmployerJobSubmissionDisclosure).one()
        assert result.submission.material_digest == disclosure.payload_hash
        assert set(disclosure.disclosure_payload) == {
            "display_name",
            "contact_email",
        }


@pytest.mark.parametrize(
    ("policy", "scopes", "kind", "resume_id", "expected"),
    [
        ("unknown-v1", ["identity_contact", "selected_resume"], "SELECTED_RESUME", 1, "Unsupported"),
        (CONSENT_POLICY_VERSION, ["identity_contact", "private_notes"], "SELECTED_RESUME", 1, "Invalid consent"),
        (CONSENT_POLICY_VERSION, ["identity_contact", "bounded_profile"], "BOUNDED_PROFILE", 1, "Invalid selected"),
    ],
)
def test_malformed_or_expanded_consent_fails_closed(policy, scopes, kind, resume_id, expected):
    with SessionLocal() as db:
        _, candidate, _, _, publication, resume = _setup(db)
        selected_id = resume.id if resume_id else None
        with pytest.raises(HTTPException, match=expected):
            submit_candidate(
                db,
                actor=candidate,
                publication_public_id=publication.public_id,
                consent_policy_version=policy,
                consent_scopes=scopes,
                material_kind=kind,
                resume_history_id=selected_id,
                candidate_application_id=None,
                idempotency_key="r103-invalid-001",
                now=NOW + timedelta(minutes=1),
            )
        assert db.query(EmployerJobSubmission).count() == 0


def test_resume_and_tracker_ownership_are_rechecked_without_converting_private_history():
    with SessionLocal() as db:
        _, candidate, outsider, _, publication, resume = _setup(db)
        private_tracker = JobApplication(
            user_id=candidate.id,
            job_id=publication.job_id,
            status="Applied",
            source_type="scraped",
            notes=f"{PREFIX}private notes must never be disclosed",
            applied_at=NOW,
            updated_at=NOW,
        )
        db.add(private_tracker)
        db.commit()
        with pytest.raises(HTTPException, match="Resume is unavailable"):
            submit_candidate(
                db,
                actor=outsider,
                publication_public_id=publication.public_id,
                consent_policy_version=CONSENT_POLICY_VERSION,
                consent_scopes=["identity_contact", "selected_resume"],
                material_kind="SELECTED_RESUME",
                resume_history_id=resume.id,
                candidate_application_id=None,
                idempotency_key="r103-unowned-001",
                now=NOW + timedelta(minutes=1),
            )
        result = submit_candidate(
            db,
            actor=candidate,
            publication_public_id=publication.public_id,
            consent_policy_version=CONSENT_POLICY_VERSION,
            consent_scopes=["identity_contact", "selected_resume"],
            material_kind="SELECTED_RESUME",
            resume_history_id=resume.id,
            candidate_application_id=private_tracker.id,
            idempotency_key="r103-tracker-001",
            now=NOW + timedelta(minutes=1),
        )
        db.commit()
        assert result.submission.candidate_application_id_at_consent == private_tracker.id
        db.delete(private_tracker)
        db.commit()
        assert db.get(EmployerJobSubmission, result.submission.id) is not None


def test_idempotency_is_payload_bound_and_duplicate_submission_is_rejected():
    with SessionLocal() as db:
        _, candidate, _, _, publication, resume = _setup(db)
        first = _submit(db, candidate, publication, resume)
        db.commit()
        repeated = _submit(db, candidate, publication, resume)
        assert repeated.created is False
        assert repeated.submission.id == first.submission.id
        with pytest.raises(HTTPException, match="different content"):
            submit_candidate(
                db,
                actor=candidate,
                publication_public_id=publication.public_id,
                consent_policy_version=CONSENT_POLICY_VERSION,
                consent_scopes=["identity_contact", "bounded_profile"],
                material_kind="BOUNDED_PROFILE",
                resume_history_id=None,
                candidate_application_id=None,
                idempotency_key="r103-submit-001",
                now=NOW + timedelta(minutes=2),
            )
        with pytest.raises(HTTPException, match="already exists"):
            _submit(db, candidate, publication, resume, key="r103-submit-002")


def test_withdrawal_is_terminal_private_and_removes_disclosure_atomically():
    with SessionLocal() as db:
        _, candidate, outsider, organization, publication, resume = _setup(db)
        submitted = _submit(db, candidate, publication, resume)
        db.commit()
        with pytest.raises(HTTPException, match="unavailable"):
            candidate_submission_receipt(
                db, actor=outsider, submission_public_id=submitted.submission.public_id
            )
        withdrawn = withdraw_candidate_submission(
            db,
            actor=candidate,
            submission_public_id=submitted.submission.public_id,
            expected_state_version=1,
            idempotency_key="r103-withdraw-001",
            now=NOW + timedelta(minutes=2),
        )
        db.commit()
        assert withdrawn.submission.status == "WITHDRAWN"
        assert db.query(EmployerJobSubmissionDisclosure).count() == 0
        assert db.query(EmployerJobSubmissionEvent).count() == 2
        organization.verification_status = "REVOKED"
        organization.verification_changed_at = NOW + timedelta(minutes=3)
        organization.updated_at = NOW + timedelta(minutes=3)
        db.commit()
        replay = withdraw_candidate_submission(
            db,
            actor=candidate,
            submission_public_id=withdrawn.submission.public_id,
            expected_state_version=1,
            idempotency_key="r103-withdraw-001",
            now=NOW + timedelta(minutes=4),
        )
        assert replay.submission.status == "WITHDRAWN"
        with pytest.raises(HTTPException, match="state changed"):
            withdraw_candidate_submission(
                db,
                actor=candidate,
                submission_public_id=withdrawn.submission.public_id,
                expected_state_version=2,
                idempotency_key="r103-withdraw-002",
                now=NOW + timedelta(minutes=5),
            )


def test_disclosure_reauthorizes_tenant_eligibility_and_resume_state_each_time():
    with SessionLocal() as db:
        owner, candidate, outsider, organization, publication, resume = _setup(db)
        submitted = _submit(db, candidate, publication, resume)
        db.commit()
        allowed = authorize_internal_disclosure(
            db,
            actor=owner,
            organization_public_id=organization.public_id,
            submission_public_id=submitted.submission.public_id,
            now=NOW + timedelta(minutes=2),
        )
        assert allowed.payload == {
            "display_name": candidate.full_name,
            "contact_email": candidate.email,
        }
        assert not hasattr(allowed, "resume_url")
        db.rollback()
        with pytest.raises(HTTPException, match="unavailable"):
            authorize_internal_disclosure(
                db,
                actor=outsider,
                organization_public_id=organization.public_id,
                submission_public_id=submitted.submission.public_id,
                now=NOW + timedelta(minutes=2),
            )
        resume.storage_state = "DELETE_PENDING"
        resume.deletion_requested_at = NOW + timedelta(minutes=3)
        resume.storage_updated_at = NOW + timedelta(minutes=3)
        db.commit()
        with pytest.raises(HTTPException, match="unavailable"):
            authorize_internal_disclosure(
                db,
                actor=owner,
                organization_public_id=organization.public_id,
                submission_public_id=submitted.submission.public_id,
                now=NOW + timedelta(minutes=4),
            )
        db.delete(resume)
        db.commit()
        assert db.query(EmployerJobSubmissionDisclosure).count() == 0
        assert db.query(EmployerJobSubmissionEvent).count() == 1
        assert db.query(EmployerJobSubmission).one().status == "ACTIVE"


def test_expired_or_closed_publication_cannot_receive_submission():
    with SessionLocal() as db:
        owner, candidate, _, organization, publication, resume = _setup(db)
        with pytest.raises(HTTPException) as expired:
            submit_candidate(
                db,
                actor=candidate,
                publication_public_id=publication.public_id,
                consent_policy_version=CONSENT_POLICY_VERSION,
                consent_scopes=["identity_contact", "selected_resume"],
                material_kind="SELECTED_RESUME",
                resume_history_id=resume.id,
                candidate_application_id=None,
                idempotency_key="r103-expired-001",
                now=NOW + timedelta(days=800),
            )
        assert expired.value.status_code == 404
        close_publication(
            db,
            actor=owner,
            organization_public_id=organization.public_id,
            publication_public_id=publication.public_id,
            expected_draft_version=1,
            expected_state_version=1,
            idempotency_key="r103-close-001",
            reason_code="POSITION_FILLED",
            now=NOW + timedelta(minutes=2),
        )
        db.commit()
        with pytest.raises(HTTPException) as closed:
            _submit(db, candidate, publication, resume)
        assert closed.value.status_code == 404


def test_concurrent_exact_submission_has_one_canonical_winner():
    with SessionLocal() as db:
        _, candidate, _, _, publication, resume = _setup(db)
        ids = (candidate.id, publication.public_id, resume.id)

    def submit_once() -> tuple[int, bool]:
        with SessionLocal() as db:
            result = _submit(
                db,
                db.get(User, ids[0]),
                db.query(EmployerJobPublication).filter_by(public_id=ids[1]).one(),
                db.get(ResumeHistory, ids[2]),
                key="r103-concurrent-001",
            )
            db.commit()
            return result.submission.id, result.created

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: submit_once(), range(2)))
    assert len({item[0] for item in results}) == 1
    assert sorted(item[1] for item in results) == [False, True]
    with SessionLocal() as db:
        assert db.query(EmployerJobSubmission).count() == 1
        assert db.query(EmployerJobSubmissionIdempotency).count() == 1


def test_concurrent_exact_withdrawal_has_one_terminal_transition():
    with SessionLocal() as db:
        _, candidate, _, _, publication, resume = _setup(db)
        submitted = _submit(db, candidate, publication, resume)
        db.commit()
        ids = (candidate.id, submitted.submission.public_id)

    def withdraw_once() -> tuple[int, str]:
        with SessionLocal() as db:
            result = withdraw_candidate_submission(
                db,
                actor=db.get(User, ids[0]),
                submission_public_id=ids[1],
                expected_state_version=1,
                idempotency_key="r103-concurrent-withdraw-001",
                now=NOW + timedelta(minutes=2),
            )
            db.commit()
            return result.submission.state_version, result.submission.status

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: withdraw_once(), range(2)))
    assert results == [(2, "WITHDRAWN"), (2, "WITHDRAWN")]
    with SessionLocal() as db:
        assert db.query(EmployerJobSubmissionDisclosure).count() == 0
        assert db.query(EmployerJobSubmissionEvent).count() == 2
        assert (
            db.query(EmployerJobSubmissionIdempotency)
            .filter_by(operation="WITHDRAW")
            .count()
            == 1
        )


def test_submission_racing_eligibility_loss_is_fail_closed():
    with SessionLocal() as db:
        owner, candidate, _, organization, publication, resume = _setup(db)
        admin = _user(db, "platform-admin", role=Role.ADMIN)
        db.commit()
        ids = (
            candidate.id,
            admin.id,
            organization.public_id,
            publication.public_id,
            resume.id,
        )
    barrier = Barrier(2)

    def attempt_submission() -> int:
        with SessionLocal() as db:
            barrier.wait()
            try:
                result = _submit(
                    db,
                    db.get(User, ids[0]),
                    db.query(EmployerJobPublication).filter_by(public_id=ids[3]).one(),
                    db.get(ResumeHistory, ids[4]),
                    key="r103-eligibility-race-001",
                )
                db.commit()
                return result.submission.id
            except HTTPException as exc:
                db.rollback()
                assert exc.status_code == 404
                return 0

    def suspend_organization() -> None:
        with SessionLocal() as db:
            barrier.wait()
            transition_lifecycle(
                db,
                actor=db.get(User, ids[1]),
                organization_public_id=ids[2],
                expected_status="ACTIVE",
                target_status="SUSPENDED",
                reason_code="SECURITY_REVIEW",
                now=NOW + timedelta(minutes=2),
            )
            db.commit()

    with ThreadPoolExecutor(max_workers=2) as executor:
        submit_future = executor.submit(attempt_submission)
        suspend_future = executor.submit(suspend_organization)
        submission_id = submit_future.result()
        suspend_future.result()
    with SessionLocal() as db:
        assert db.query(Organization).filter_by(public_id=ids[2]).one().lifecycle_status == "SUSPENDED"
        assert db.query(EmployerJobSubmission).count() in {0, 1}
        if submission_id:
            assert db.get(EmployerJobSubmission, submission_id) is not None
            assert db.query(EmployerJobSubmissionDisclosure).count() == 1


def test_withdrawal_racing_eligibility_loss_always_revokes_disclosure():
    with SessionLocal() as db:
        _, candidate, _, organization, publication, resume = _setup(db)
        admin = _user(db, "withdraw-admin", role=Role.ADMIN)
        submitted = _submit(db, candidate, publication, resume)
        db.commit()
        ids = (
            candidate.id,
            admin.id,
            organization.public_id,
            submitted.submission.public_id,
        )
    barrier = Barrier(2)

    def withdraw() -> None:
        with SessionLocal() as db:
            barrier.wait()
            withdraw_candidate_submission(
                db,
                actor=db.get(User, ids[0]),
                submission_public_id=ids[3],
                expected_state_version=1,
                idempotency_key="r103-withdraw-race-001",
                now=NOW + timedelta(minutes=2),
            )
            db.commit()

    def suspend() -> None:
        with SessionLocal() as db:
            barrier.wait()
            transition_lifecycle(
                db,
                actor=db.get(User, ids[1]),
                organization_public_id=ids[2],
                expected_status="ACTIVE",
                target_status="SUSPENDED",
                reason_code="SECURITY_REVIEW",
                now=NOW + timedelta(minutes=3),
            )
            db.commit()

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = (executor.submit(withdraw), executor.submit(suspend))
        for future in futures:
            future.result()
    with SessionLocal() as db:
        assert db.query(EmployerJobSubmission).one().status == "WITHDRAWN"
        assert db.query(EmployerJobSubmissionDisclosure).count() == 0


def test_database_triggers_preserve_submission_and_event_evidence():
    with SessionLocal() as db:
        _, candidate, _, _, publication, resume = _setup(db)
        submitted = _submit(db, candidate, publication, resume)
        db.commit()
        submitted.submission.material_digest = "0" * 64
        with pytest.raises(DBAPIError, match="identity is immutable"):
            db.commit()
        db.rollback()
        event = db.query(EmployerJobSubmissionEvent).one()
        db.delete(event)
        with pytest.raises(DBAPIError, match="evidence is immutable"):
            db.commit()


def test_candidate_api_contract_excludes_client_identity_evidence_and_employer_reads():
    from app.main import app

    paths = app.openapi()["paths"]
    assert "/job-submissions" in paths
    assert "/job-submissions/{submission_id}" in paths
    assert "/job-submissions/{submission_id}/withdraw" in paths
    candidate_paths = {path for path in paths if path.startswith("/job-submissions")}
    assert not any("applicants" in path for path in candidate_paths)
    assert {path for path in paths if "applicants" in path} == {
        "/organizations/{organization_id}/recruitment/applicants",
        "/organizations/{organization_id}/recruitment/applicants/{submission_id}",
        "/organizations/{organization_id}/recruitment/applicants/{submission_id}/resume",
        "/organizations/{organization_id}/recruitment/applicants/{submission_id}/transition",
    }
    create_schema = app.openapi()["components"]["schemas"]["CandidateJobSubmissionCreate"]
    forbidden = {
        "candidate_user_id",
        "organization_id",
        "role",
        "snapshot",
        "material_digest",
        "consented_at",
        "subscription_status",
    }
    assert forbidden.isdisjoint(create_schema["properties"])
    receipt = app.openapi()["components"]["schemas"]["CandidateJobSubmissionReceipt"]
    assert "material_digest" not in receipt["properties"]
    assert "contact_email" not in receipt["properties"]
