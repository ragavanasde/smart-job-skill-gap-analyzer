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
from app.db.migrations.runner import (
    MIGRATIONS,
    downgrade_latest,
    upgrade_all as upgrade_all_latest,
)
from app.db.migrations.runner_types import MigrationSafetyError
from app.db.migrations.versions import (
    v20261217_02_employer_job_publication_lifecycle as migration,
)
from app.models.employer_job import (
    EmployerJobDraft,
    EmployerJobDraftRevision,
    EmployerJobPublication,
    EmployerJobPublicationEvent,
)
from app.models.job import Job, JobSource, JobSourceRecord
from app.models.job_application import JobApplication
from app.models.organization import Organization, OrganizationMembership
from app.models.user import Role, User
from app.schemas.employer_job import EmployerJobPublicationView
from app.services.employer_job_publication_service import (
    close_publication,
    publish_draft,
    reactivate_publication,
)
from app.services.job_application_service import job_application_service
from app.services.job_visibility_service import candidate_visible_job
from app.services.organization_lifecycle_service import transition_lifecycle
from tests.synthetic_identity import SYNTHETIC_PASSWORD_HASH
from tests.migration_test_helpers import restore_history_through


PREFIX = "r102-publication-"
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
}


def upgrade_all(_engine):
    """Exercise the explicit R10.2 boundary, independent of newer migrations."""
    return restore_history_through(_engine, migration.VERSION)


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
        job_ids: list[int] = []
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
            protected = (
                "employer_job_publication_idempotency",
                "employer_job_publication_events",
                "employer_job_publications",
            )
            for table_name in protected:
                connection.execute(text(f"ALTER TABLE {table_name} DISABLE TRIGGER USER"))
            connection.execute(
                text(
                    "DELETE FROM employer_job_publication_idempotency "
                    "WHERE organization_id = ANY(:ids)"
                ),
                {"ids": organization_ids},
            )
            connection.execute(
                text(
                    "DELETE FROM employer_job_publication_events "
                    "WHERE organization_id = ANY(:ids)"
                ),
                {"ids": organization_ids},
            )
            connection.execute(
                text(
                    "DELETE FROM employer_job_publications "
                    "WHERE organization_id = ANY(:ids)"
                ),
                {"ids": organization_ids},
            )
            for table_name in reversed(protected):
                connection.execute(text(f"ALTER TABLE {table_name} ENABLE TRIGGER USER"))
        if organization_ids:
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
        if job_ids:
            # The guarded disposable-database fixture must remove its own
            # append-only evidence before exercising historical downgrades.
            connection.execute(
                text(
                    "ALTER TABLE job_versions DISABLE TRIGGER "
                    "trg_job_versions_immutable"
                )
            )
            connection.execute(
                text("DELETE FROM job_versions WHERE job_id = ANY(:ids)"),
                {"ids": job_ids},
            )
            connection.execute(
                text("DELETE FROM job_source_records WHERE job_id = ANY(:ids)"),
                {"ids": job_ids},
            )
            connection.execute(
                text(
                    "ALTER TABLE job_versions ENABLE TRIGGER "
                    "trg_job_versions_immutable"
                )
            )
            connection.execute(
                text("DELETE FROM jobs WHERE id = ANY(:ids)"),
                {"ids": job_ids},
            )
        connection.execute(
            text("DELETE FROM job_applications WHERE notes LIKE :prefix"),
            {"prefix": f"{PREFIX}%"},
        )
        connection.execute(
            text("DELETE FROM jobs WHERE greenhouse_job_id LIKE :prefix"),
            {"prefix": f"{PREFIX}%"},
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
            connection.execute(text("DELETE FROM organizations WHERE id = ANY(:ids)"), {"ids": organization_ids})
            for table_name in reversed(organization_tables):
                connection.execute(text(f"ALTER TABLE {table_name} ENABLE TRIGGER USER"))
        from tests.session_helpers import remove_default_r13_subject_states_by_email

        remove_default_r13_subject_states_by_email(connection, f"{PREFIX}%")
        connection.execute(
            text("DELETE FROM users WHERE email LIKE :prefix"),
            {"prefix": f"{PREFIX}%"},
        )


@pytest.fixture(autouse=True)
def latest_schema():
    upgrade_all(engine)
    _cleanup()
    try:
        yield
    finally:
        _cleanup()
        upgrade_all_latest(engine)


def _user(db, suffix: str, *, role: Role = Role.USER) -> User:
    user = User(
        full_name="R10.2 Synthetic",
        email=f"{PREFIX}{suffix}-{uuid4().hex}@example.test",
        password_hash=SYNTHETIC_PASSWORD_HASH,
        role=role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    return user


def _setup(
    db,
    *,
    member_role: str = "OWNER",
    application_url: str = "https://jobs.example.test/apply/platform",
):
    verified_at = datetime(2026, 1, 1, tzinfo=UTC)
    owner = _user(db, "owner")
    organization = Organization(
        legal_name=f"{PREFIX}{uuid4().hex}",
        display_name="Synthetic Publication Organization",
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
    actor = owner
    if member_role != "OWNER":
        actor = _user(db, member_role.lower())
        db.add(
            OrganizationMembership(
                organization_id=organization.id,
                user_id=actor.id,
                role=member_role,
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
        "title": "Platform Engineer",
        "location": "Remote - India",
        "description": "Build tenant-safe systems.",
        "department": "Engineering",
        "employment_type": "FULL_TIME",
        "application_url": application_url,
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
    return actor.id, organization.public_id, draft.public_id, verified_at


def _publish(db, owner_id, organization_id, draft_id, now):
    return publish_draft(
        db,
        actor=db.get(User, owner_id),
        organization_public_id=organization_id,
        draft_public_id=draft_id,
        expected_draft_version=1,
        idempotency_key="publish-exact-001",
        now=now,
    )


def test_fourteenth_manifest_schema_and_all_predecessor_hashes():
    assert MIGRATIONS[13] is migration
    assert len(MIGRATIONS) >= 14
    assert set(migration._TABLES) <= MIGRATION_OWNED_TABLES
    assert set(migration._TABLES) <= set(inspect(engine).get_table_names())
    versions = Path(__file__).resolve().parents[1] / "app/db/migrations/versions"
    assert {
        name: sha256((versions / name).read_bytes()).hexdigest()
        for name in PREDECESSOR_HASHES
    } == PREDECESSOR_HASHES
    with SessionLocal() as db:
        source = db.query(JobSource).filter_by(source_key="employer_portal").one()
        assert (source.adapter_kind, source.authorization_status, source.enabled) == (
            "first_party_employer",
            "FIRST_PARTY",
            True,
        )


def test_publication_api_is_tenant_scoped_and_recent_totp_guarded():
    from app.main import app

    paths = app.openapi()["paths"]
    publication_paths = {
        path
        for path in paths
        if "job-publications" in path or path.endswith("/job-drafts/{draft_id}/publish")
    }
    assert publication_paths == {
        "/organizations/{organization_id}/job-drafts/{draft_id}/publish",
        "/organizations/{organization_id}/job-publications",
        "/organizations/{organization_id}/job-publications/{publication_id}",
        "/organizations/{organization_id}/job-publications/{publication_id}/close",
        "/organizations/{organization_id}/job-publications/{publication_id}/reactivate",
    }
    assert set(paths["/organizations/{organization_id}/job-publications"]) == {"get"}
    source = (
        Path(__file__).resolve().parents[1] / "app/api/employer_job_api.py"
    ).read_text(encoding="utf-8")
    assert source.count("Depends(require_recent_totp_organization_user)") >= 6
    assert (
        "def organization_job_publications("
        in source
        and "actor: User = Depends(require_totp_tenant_user)"
        in source[source.index("def organization_job_publications(") :]
    )
    publication_service = (
        Path(__file__).resolve().parents[1]
        / "app/services/employer_job_publication_service.py"
    ).read_text(encoding="utf-8")
    list_service = publication_service[publication_service.index("def list_publications(") :]
    assert "OrganizationPermission.READ_JOB_PUBLICATIONS" in list_service
    assert set(EmployerJobPublicationView.model_fields) == {
        "public_id",
        "draft_public_id",
        "job_id",
        "draft_version",
        "state",
        "state_version",
        "published_at",
        "updated_at",
        "title",
        "location",
        "description",
        "department",
        "employment_type",
        "application_url",
    }
    assert not set(EmployerJobPublicationView.model_fields).intersection(
        {"candidate_id", "resume_body", "private_notes", "contact_email", "mfa"}
    )


def test_upgrade_is_transactional_repeat_safe_and_concurrent_start_safe():
    from tests.migration_test_helpers import restore_history_through

    restore_history_through(engine, migration.VERSION)
    assert downgrade_latest(engine) == migration.VERSION
    connection = engine.connect()
    transaction = connection.begin()
    try:
        assert not any(migration.preflight(connection).values())
        migration.upgrade(connection)
        assert set(migration._TABLES) <= set(inspect(connection).get_table_names())
    finally:
        transaction.rollback()
        connection.close()
    assert set(migration._TABLES).isdisjoint(inspect(engine).get_table_names())
    barrier = Barrier(2)

    def attempt_upgrade():
        barrier.wait()
        return upgrade_all(engine)

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = list(executor.map(lambda _: attempt_upgrade(), range(2)))
    assert sum(migration.VERSION in outcome for outcome in outcomes) == 1
    assert upgrade_all(engine) == []


def test_publish_is_payload_bound_and_creates_first_party_provenance_once():
    with SessionLocal() as db:
        owner_id, organization_id, draft_id, verified_at = _setup(db)
        imported = Job(
            greenhouse_job_id=f"{PREFIX}imported-{uuid4().hex}",
            title="Imported Engineer",
            company="Catalog Company",
            location="Remote",
            description="Preserved imported provenance.",
            url="https://boards.example.test/imported",
        )
        db.add(imported)
        db.flush()
        application = JobApplication(
            user_id=owner_id,
            job_id=imported.id,
            source_type="scraped",
            status="Applied",
            notes=f"{PREFIX}preserve",
        )
        db.add(application)
        db.commit()
        imported_ids = imported.id, application.id
        result = _publish(db, owner_id, organization_id, draft_id, verified_at + timedelta(hours=1))
        db.commit()
        job_id = result.publication.job_id
        publication_id = result.publication.id
    with SessionLocal() as db:
        repeated = _publish(db, owner_id, organization_id, draft_id, verified_at + timedelta(hours=2))
        assert repeated.created is False
        assert repeated.publication.id == publication_id
        assert db.query(Job).filter_by(id=job_id).one().status.value == "ACTIVE"
        record = db.query(JobSourceRecord).filter_by(job_id=job_id).one()
        assert record.source.source_key == "employer_portal"
        assert db.get(Job, imported_ids[0]).company == "Catalog Company"
        assert db.get(JobApplication, imported_ids[1]).job_id == imported_ids[0]
        assert db.query(EmployerJobPublicationEvent).filter_by(publication_id=publication_id).count() == 1
        with pytest.raises(HTTPException, match="different content"):
            publish_draft(
                db,
                actor=db.get(User, owner_id),
                organization_public_id=organization_id,
                draft_public_id=draft_id,
                expected_draft_version=2,
                idempotency_key="publish-exact-001",
                now=verified_at + timedelta(hours=2),
            )


def test_tenant_role_and_unsafe_destination_boundaries_fail_closed():
    with SessionLocal() as db:
        viewer_id, viewer_org, viewer_draft, verified_at = _setup(
            db, member_role="VIEWER"
        )
        with pytest.raises(HTTPException) as denied:
            _publish(db, viewer_id, viewer_org, viewer_draft, verified_at + timedelta(hours=1))
        assert denied.value.status_code == 404
    with SessionLocal() as db:
        owner_id, organization_id, draft_id, verified_at = _setup(
            db, application_url="https://127.0.0.1/private"
        )
        with pytest.raises(HTTPException, match="Invalid application URL") as unsafe:
            _publish(db, owner_id, organization_id, draft_id, verified_at + timedelta(hours=1))
        assert unsafe.value.status_code == 422
        other_id, _, _, _ = _setup(db)
        with pytest.raises(HTTPException) as cross_tenant:
            _publish(db, other_id, organization_id, draft_id, verified_at + timedelta(hours=1))
        assert cross_tenant.value.status_code == 404


def test_expiry_and_renewal_remain_invisible_until_explicit_reactivation():
    with SessionLocal() as db:
        owner_id, organization_id, draft_id, verified_at = _setup(db)
        published = _publish(db, owner_id, organization_id, draft_id, verified_at + timedelta(hours=1))
        db.commit()
        job_id = published.publication.job_id
        publication_id = published.publication.public_id
    expired_at = verified_at + timedelta(days=366)
    with SessionLocal() as db:
        assert candidate_visible_job(db, job_id=job_id, now=expired_at) is None
        organization = db.query(Organization).filter_by(public_id=organization_id).one()
        organization.verification_status = "EXPIRED"
        organization.verification_changed_at = expired_at
        organization.updated_at = expired_at
        db.commit()
        with pytest.raises(HTTPException, match="Job not found"):
            job_application_service.apply_for_job(db, owner_id, job_id)
        organization = db.query(Organization).filter_by(public_id=organization_id).one()
        organization.verification_status = "VERIFIED"
        organization.verification_changed_at = expired_at
        organization.updated_at = expired_at
        db.commit()
    with SessionLocal() as db:
        assert candidate_visible_job(db, job_id=job_id, now=expired_at) is None
        result = reactivate_publication(
            db,
            actor=db.get(User, owner_id),
            organization_public_id=organization_id,
            publication_public_id=publication_id,
            expected_draft_version=1,
            expected_state_version=1,
            idempotency_key="reactivate-expiry-001",
            reason_code="VERIFICATION_RENEWED",
            now=expired_at + timedelta(seconds=1),
        )
        db.commit()
        assert result.event.event_type == "REACTIVATED"
        assert candidate_visible_job(db, job_id=job_id, now=expired_at + timedelta(seconds=2)) is not None


def test_suspension_withholds_atomically_and_restoration_never_republishes():
    with SessionLocal() as db:
        owner_id, organization_id, draft_id, verified_at = _setup(db)
        published = _publish(db, owner_id, organization_id, draft_id, verified_at + timedelta(hours=1))
        administrator = _user(db, "admin", role=Role.ADMIN)
        db.commit()
        administrator_id = administrator.id
        job_id = published.publication.job_id
    with SessionLocal() as db:
        transition_lifecycle(
            db,
            actor=db.get(User, administrator_id),
            organization_public_id=organization_id,
            expected_status="ACTIVE",
            target_status="SUSPENDED",
            reason_code="SECURITY_REVIEW",
            now=verified_at + timedelta(days=1),
        )
        db.commit()
        publication = db.query(EmployerJobPublication).filter_by(job_id=job_id).one()
        assert (publication.lifecycle_status, publication.state_version) == ("ELIGIBILITY_WITHHELD", 2)
        assert db.get(Job, job_id).status.value == "INACTIVE"
    with SessionLocal() as db:
        transition_lifecycle(
            db,
            actor=db.get(User, administrator_id),
            organization_public_id=organization_id,
            expected_status="SUSPENDED",
            target_status="ACTIVE",
            reason_code="SECURITY_REVIEW_COMPLETE",
            now=verified_at + timedelta(days=2),
        )
        db.commit()
        assert db.query(EmployerJobPublication).filter_by(job_id=job_id).one().lifecycle_status == "ELIGIBILITY_WITHHELD"
        assert candidate_visible_job(db, job_id=job_id, now=verified_at + timedelta(days=2)) is None


def test_stale_close_and_immutable_evidence_fail_without_poisoning_transaction():
    with SessionLocal() as db:
        owner_id, organization_id, draft_id, verified_at = _setup(db)
        published = _publish(db, owner_id, organization_id, draft_id, verified_at + timedelta(hours=1))
        db.commit()
        publication_id = published.publication.public_id
    with SessionLocal() as db:
        closed = close_publication(
            db,
            actor=db.get(User, owner_id),
            organization_public_id=organization_id,
            publication_public_id=publication_id,
            expected_draft_version=1,
            expected_state_version=1,
            idempotency_key="close-publication-001",
            reason_code="ROLE_FILLED",
            now=verified_at + timedelta(hours=2),
        )
        db.commit()
        event_id = closed.event.id
    with SessionLocal() as db:
        with pytest.raises(HTTPException, match="version is stale"):
            close_publication(
                db,
                actor=db.get(User, owner_id),
                organization_public_id=organization_id,
                publication_public_id=publication_id,
                expected_draft_version=1,
                expected_state_version=1,
                idempotency_key="close-publication-002",
                reason_code="ROLE_FILLED",
                now=verified_at + timedelta(hours=3),
            )
        assert db.query(EmployerJobPublication).filter_by(public_id=publication_id).one().state_version == 2
    with engine.begin() as connection:
        with pytest.raises(DBAPIError, match="immutable"):
            connection.execute(
                text("UPDATE employer_job_publication_events SET reason_code = 'CHANGED' WHERE id = :id"),
                {"id": event_id},
            )


def test_concurrent_exact_publish_has_one_job_and_one_canonical_result():
    with SessionLocal() as db:
        owner_id, organization_id, draft_id, verified_at = _setup(db)
    barrier = Barrier(2)

    def attempt():
        with SessionLocal() as db:
            barrier.wait()
            result = _publish(db, owner_id, organization_id, draft_id, verified_at + timedelta(hours=1))
            db.commit()
            return result.publication.id, result.publication.job_id, result.created

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = list(executor.map(lambda _: attempt(), range(2)))
    assert len({item[0] for item in outcomes}) == 1
    assert len({item[1] for item in outcomes}) == 1
    assert sorted(item[2] for item in outcomes) == [False, True]
    with SessionLocal() as db:
        assert db.query(EmployerJobPublication).count() == 1


def test_downgrade_is_protected_after_publication_evidence_exists():
    with SessionLocal() as db:
        owner_id, organization_id, draft_id, verified_at = _setup(db)
        _publish(db, owner_id, organization_id, draft_id, verified_at + timedelta(hours=1))
        db.commit()
    with pytest.raises(MigrationSafetyError, match="publication evidence exists"):
        downgrade_latest(engine)
