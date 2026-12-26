from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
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
    migration_preflight,
    migration_status,
    upgrade_all as upgrade_all_latest,
)
from app.db.migrations.runner_types import MigrationSafetyError
from app.db.migrations.versions import v20261217_01_employer_job_drafts as migration
from app.models.employer_job import (
    EmployerJobDraft,
    EmployerJobDraftIdempotency,
    EmployerJobDraftRevision,
)
from app.models.job import Job
from app.models.job_application import JobApplication
from app.models.organization import (
    Organization,
    OrganizationAuditEvent,
    OrganizationMembership,
)
from app.models.user import User
from app.services.employer_job_draft_service import (
    create_draft,
    get_draft_revisions,
    list_drafts,
    update_draft,
)
from tests.synthetic_identity import SYNTHETIC_PASSWORD_HASH
from tests.migration_test_helpers import restore_history_through


PREFIX = "r101-migration-"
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
}


def upgrade_all(_engine):
    """Exercise the explicit R10.1 boundary, independent of newer migrations."""
    return restore_history_through(_engine, migration.VERSION)


def _applied() -> bool:
    return any(
        item.version == migration.VERSION and item.applied
        for item in migration_status(engine)
    )


def _cleanup() -> None:
    tables = set(inspect(engine).get_table_names())
    with engine.begin() as connection:
        if "employer_job_drafts" in tables:
            for table_name in migration._TABLES:
                connection.execute(text(f"ALTER TABLE {table_name} DISABLE TRIGGER USER"))
            connection.execute(
                text(
                    "DELETE FROM employer_job_draft_idempotency WHERE draft_id IN "
                    "(SELECT id FROM employer_job_drafts WHERE organization_id IN "
                    "(SELECT id FROM organizations WHERE legal_name LIKE :prefix))"
                ),
                {"prefix": f"{PREFIX}%"},
            )
            connection.execute(
                text(
                    "DELETE FROM employer_job_draft_revisions WHERE draft_id IN "
                    "(SELECT id FROM employer_job_drafts WHERE organization_id IN "
                    "(SELECT id FROM organizations WHERE legal_name LIKE :prefix))"
                ),
                {"prefix": f"{PREFIX}%"},
            )
            connection.execute(
                text(
                    "DELETE FROM employer_job_drafts WHERE organization_id IN "
                    "(SELECT id FROM organizations WHERE legal_name LIKE :prefix)"
                ),
                {"prefix": f"{PREFIX}%"},
            )
            for table_name in reversed(migration._TABLES):
                connection.execute(text(f"ALTER TABLE {table_name} ENABLE TRIGGER USER"))
        organization_ids = list(
            connection.execute(
                text("SELECT id FROM organizations WHERE legal_name LIKE :prefix"),
                {"prefix": f"{PREFIX}%"},
            ).scalars()
        )
        if organization_ids:
            for table_name in (
                "organization_audit_events",
                "organization_verification_events",
                "organization_invitations",
                "organization_legal_identifiers",
                "organization_memberships",
                "organizations",
            ):
                connection.execute(text(f"ALTER TABLE {table_name} DISABLE TRIGGER USER"))
            for table_name in (
                "organization_audit_events",
                "organization_verification_events",
                "organization_invitations",
                "organization_legal_identifiers",
                "organization_memberships",
            ):
                connection.execute(
                    text(f"DELETE FROM {table_name} WHERE organization_id = ANY(:ids)"),
                    {"ids": organization_ids},
                )
            connection.execute(
                text("DELETE FROM organizations WHERE id = ANY(:ids)"),
                {"ids": organization_ids},
            )
            for table_name in reversed(
                (
                    "organization_audit_events",
                    "organization_verification_events",
                    "organization_invitations",
                    "organization_legal_identifiers",
                    "organization_memberships",
                    "organizations",
                )
            ):
                connection.execute(text(f"ALTER TABLE {table_name} ENABLE TRIGGER USER"))
        connection.execute(
            text("DELETE FROM job_applications WHERE notes LIKE :prefix"),
            {"prefix": f"{PREFIX}%"},
        )
        connection.execute(
            text("DELETE FROM jobs WHERE greenhouse_job_id LIKE :prefix"),
            {"prefix": f"{PREFIX}%"},
        )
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


def _downgrade() -> None:
    from tests.migration_test_helpers import restore_history_through

    _cleanup()
    restore_history_through(engine, migration.VERSION)
    if _applied():
        assert downgrade_latest(engine) == migration.VERSION
    assert not _applied()


def _user(db: SessionLocal, suffix: str) -> User:
    user = User(
        full_name="R10.1 Migration Synthetic",
        email=f"{PREFIX}{suffix}-{uuid4().hex}@example.test",
        password_hash=SYNTHETIC_PASSWORD_HASH,
        is_active=True,
    )
    db.add(user)
    db.flush()
    return user


def _organization(db, owner: User) -> Organization:
    now = datetime.now(UTC)
    organization = Organization(
        legal_name=f"{PREFIX}{uuid4().hex}",
        display_name="R10.1 Migration Organization",
        jurisdiction="IN",
        entity_type="PRIVATE_LIMITED",
        lifecycle_status="ACTIVE",
        verification_status="VERIFIED",
        created_by_user_id=owner.id,
        lifecycle_changed_at=now,
        verification_changed_at=now,
        created_at=now,
        updated_at=now,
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
            joined_at=now,
            created_at=now,
            updated_at=now,
        )
    )
    db.flush()
    return organization


def _membership(db, organization: Organization, user: User, role: str) -> None:
    now = datetime.now(UTC)
    db.add(
        OrganizationMembership(
            organization_id=organization.id,
            user_id=user.id,
            role=role,
            status="ACTIVE",
            created_by_user_id=organization.created_by_user_id,
            joined_at=now,
            created_at=now,
            updated_at=now,
        )
    )
    db.flush()


def _content(suffix: str = "") -> dict[str, str | None]:
    return {
        "title": f"Platform Engineer{suffix}",
        "location": "Remote - India",
        "description": f"Build tenant-safe systems{suffix}",
        "department": "Engineering",
        "employment_type": "FULL_TIME",
    }


def test_thirteenth_migration_schema_manifest_and_predecessor_hashes():
    assert MIGRATIONS[12] is migration
    assert tuple(item.VERSION for item in MIGRATIONS[:13])[-1] == migration.VERSION
    assert set(migration._TABLES) <= MIGRATION_OWNED_TABLES
    assert set(migration._TABLES) <= set(inspect(engine).get_table_names())
    versions = Path(__file__).resolve().parents[1] / "app/db/migrations/versions"
    assert {
        name: sha256((versions / name).read_bytes()).hexdigest()
        for name in PREDECESSOR_HASHES
    } == PREDECESSOR_HASHES


def test_upgrade_preserves_imported_job_application_and_organization_rows():
    _downgrade()
    with SessionLocal() as db:
        candidate = _user(db, "candidate")
        owner = _user(db, "owner")
        organization = _organization(db, owner)
        job = Job(
            greenhouse_job_id=f"{PREFIX}{uuid4().hex}",
            title="Imported Engineer",
            company="Imported Catalog Company",
            location="Remote",
            description="Preserved provenance",
            url="https://example.test/imported",
        )
        db.add(job)
        db.flush()
        application = JobApplication(
            user_id=candidate.id,
            job_id=job.id,
            source_type="scraped",
            status="Applied",
            notes=f"{PREFIX}preserved",
        )
        db.add(application)
        db.commit()
        identifiers = organization.id, job.id, application.id
    assert upgrade_all(engine) == [migration.VERSION]
    with SessionLocal() as db:
        assert db.get(Organization, identifiers[0]).id == identifiers[0]
        assert db.get(Job, identifiers[1]).greenhouse_job_id.startswith(PREFIX)
        assert db.get(JobApplication, identifiers[2]).job_id == identifiers[1]
        assert db.query(EmployerJobDraft).count() == 0


def test_preflight_and_transactional_rollback_leave_no_partial_schema():
    _downgrade()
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
    assert upgrade_all(engine) == [migration.VERSION]


def test_conflicting_table_blocks_upgrade_without_partial_objects():
    _downgrade()
    try:
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE employer_job_drafts (id BIGINT PRIMARY KEY)"))
        assert migration_preflight(engine)[migration.VERSION]["existing_r101_objects"] == 1
        with pytest.raises(MigrationSafetyError, match="existing_r101_objects"):
            upgrade_all(engine)
        assert "employer_job_draft_revisions" not in inspect(engine).get_table_names()
    finally:
        with engine.begin() as connection:
            connection.execute(text("DROP TABLE IF EXISTS employer_job_drafts"))
        upgrade_all(engine)


def test_revision_evidence_is_immutable_and_populated_downgrade_is_blocked():
    with SessionLocal() as db:
        owner = _user(db, "immutable")
        organization = _organization(db, owner)
        now = datetime.now(UTC)
        draft = EmployerJobDraft(
            organization_id=organization.id,
            created_by_user_id=owner.id,
            current_version=1,
            created_at=now,
            updated_at=now,
        )
        db.add(draft)
        db.flush()
        revision = EmployerJobDraftRevision(
            organization_id=organization.id,
            draft_id=draft.id,
            version_number=1,
            content_hash="a" * 64,
            snapshot={"title": "Immutable"},
            created_by_user_id=owner.id,
            created_at=now,
        )
        db.add(revision)
        db.commit()
        revision_id = revision.id
    with engine.begin() as connection:
        with pytest.raises(DBAPIError, match="immutable"):
            connection.execute(
                text("UPDATE employer_job_draft_revisions SET content_hash = :hash WHERE id = :id"),
                {"hash": "b" * 64, "id": revision_id},
            )
    with pytest.raises(MigrationSafetyError, match="draft evidence exists"):
        downgrade_latest(engine)
    assert _applied()


def test_create_is_payload_bound_idempotent_and_never_creates_public_job():
    instant = datetime(2026, 12, 17, 10, 0, tzinfo=UTC)
    with SessionLocal() as db:
        owner = _user(db, "idempotent")
        organization = _organization(db, owner)
        imported_before = db.query(Job).count()
        first = create_draft(
            db,
            actor=owner,
            organization_public_id=organization.public_id,
            idempotency_key="create-draft-0001",
            now=instant,
            **_content(),
        )
        db.commit()
        repeated = create_draft(
            db,
            actor=owner,
            organization_public_id=organization.public_id,
            idempotency_key="create-draft-0001",
            now=instant,
            **_content(),
        )
        assert first.created is True
        assert repeated.created is False
        assert repeated.draft.id == first.draft.id
        assert repeated.revision.id == first.revision.id
        with pytest.raises(HTTPException) as mismatch:
            create_draft(
                db,
                actor=owner,
                organization_public_id=organization.public_id,
                idempotency_key="create-draft-0001",
                now=instant,
                **_content(" changed"),
            )
        assert mismatch.value.status_code == 409
        assert db.query(EmployerJobDraft).count() == 1
        assert db.query(EmployerJobDraftRevision).count() == 1
        assert db.query(EmployerJobDraftIdempotency).count() == 1
        assert db.query(Job).count() == imported_before
        assert db.query(OrganizationAuditEvent).filter_by(
            organization_id=organization.id, event_type="JOB_DRAFT_CREATED"
        ).count() == 1


def test_least_privilege_and_cross_tenant_boundaries_fail_closed():
    with SessionLocal() as db:
        owner = _user(db, "roles-owner")
        recruiter = _user(db, "roles-recruiter")
        viewer = _user(db, "roles-viewer")
        outsider = _user(db, "roles-outsider")
        organization = _organization(db, owner)
        foreign_organization = _organization(db, outsider)
        _membership(db, organization, recruiter, "RECRUITER")
        _membership(db, organization, viewer, "VIEWER")
        db.commit()

        created = create_draft(
            db,
            actor=recruiter,
            organization_public_id=organization.public_id,
            idempotency_key="recruiter-create-01",
            **_content(),
        )
        db.commit()
        assert len(list_drafts(db, actor=viewer, organization_public_id=organization.public_id)) == 1
        with pytest.raises(HTTPException) as viewer_denied:
            create_draft(
                db,
                actor=viewer,
                organization_public_id=organization.public_id,
                idempotency_key="viewer-create-0001",
                **_content(" viewer"),
            )
        assert viewer_denied.value.status_code == 404
        with pytest.raises(HTTPException) as cross_tenant:
            get_draft_revisions(
                db,
                actor=outsider,
                organization_public_id=foreign_organization.public_id,
                draft_public_id=created.draft.public_id,
            )
        assert cross_tenant.value.status_code == 404


def test_updates_require_fresh_version_and_append_immutable_creator_attribution():
    created_at = datetime(2026, 12, 17, 11, 0, tzinfo=UTC)
    revised_at = created_at + timedelta(minutes=1)
    with SessionLocal() as db:
        owner = _user(db, "revision-owner")
        recruiter = _user(db, "revision-recruiter")
        organization = _organization(db, owner)
        _membership(db, organization, recruiter, "RECRUITER")
        db.commit()
        created = create_draft(
            db,
            actor=owner,
            organization_public_id=organization.public_id,
            idempotency_key="revision-create-01",
            now=created_at,
            **_content(),
        )
        db.commit()
        revised = update_draft(
            db,
            actor=recruiter,
            organization_public_id=organization.public_id,
            draft_public_id=created.draft.public_id,
            expected_version=1,
            idempotency_key="revision-update-01",
            now=revised_at,
            **_content(" v2"),
        )
        db.commit()
        assert revised.draft.created_by_user_id == owner.id
        assert revised.revision.created_by_user_id == recruiter.id
        assert revised.draft.current_version == 2
        revisions = get_draft_revisions(
            db,
            actor=owner,
            organization_public_id=organization.public_id,
            draft_public_id=created.draft.public_id,
        )
        assert [row.version_number for row in revisions] == [1, 2]
        assert [row.created_by_user_id for row in revisions] == [owner.id, recruiter.id]
        with pytest.raises(HTTPException) as stale:
            update_draft(
                db,
                actor=owner,
                organization_public_id=organization.public_id,
                draft_public_id=created.draft.public_id,
                expected_version=1,
                idempotency_key="revision-update-02",
                now=revised_at + timedelta(minutes=1),
                **_content(" stale"),
            )
        assert stale.value.status_code == 409
        assert db.query(EmployerJobDraftRevision).filter_by(
            draft_id=created.draft.id
        ).count() == 2


def test_concurrent_exact_create_has_one_draft_and_one_exact_retry():
    with SessionLocal() as db:
        owner = _user(db, "concurrent-create")
        organization = _organization(db, owner)
        db.commit()
        owner_id = owner.id
        organization_public_id = organization.public_id

    def attempt(_: int) -> tuple[int, bool]:
        with SessionLocal() as db:
            actor = db.get(User, owner_id)
            result = create_draft(
                db,
                actor=actor,
                organization_public_id=organization_public_id,
                idempotency_key="concurrent-create-01",
                now=datetime(2026, 12, 17, 12, 0, tzinfo=UTC),
                **_content(),
            )
            db.commit()
            return result.draft.id, result.created

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(attempt, range(2)))
    assert len({draft_id for draft_id, _ in results}) == 1
    assert sorted(created for _, created in results) == [False, True]
    with SessionLocal() as db:
        assert db.query(EmployerJobDraft).count() == 1
        assert db.query(EmployerJobDraftRevision).count() == 1


def test_concurrent_stale_updates_have_one_winner_without_poisoning_history():
    base = datetime(2026, 12, 17, 13, 0, tzinfo=UTC)
    with SessionLocal() as db:
        owner = _user(db, "concurrent-update")
        organization = _organization(db, owner)
        db.commit()
        created = create_draft(
            db,
            actor=owner,
            organization_public_id=organization.public_id,
            idempotency_key="concurrent-base-001",
            now=base,
            **_content(),
        )
        db.commit()
        owner_id = owner.id
        organization_public_id = organization.public_id
        draft_public_id = created.draft.public_id
        draft_id = created.draft.id

    def attempt(index: int) -> int:
        with SessionLocal() as db:
            actor = db.get(User, owner_id)
            try:
                result = update_draft(
                    db,
                    actor=actor,
                    organization_public_id=organization_public_id,
                    draft_public_id=draft_public_id,
                    expected_version=1,
                    idempotency_key=f"concurrent-update-{index:02d}",
                    now=base + timedelta(minutes=index + 1),
                    **_content(f" contender-{index}"),
                )
                db.commit()
                return result.revision.version_number
            except HTTPException as exc:
                db.rollback()
                return exc.status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(attempt, range(2)))
    assert sorted(results) == [2, 409]
    with SessionLocal() as db:
        assert db.get(EmployerJobDraft, draft_id).current_version == 2
        assert db.query(EmployerJobDraftRevision).filter_by(draft_id=draft_id).count() == 2


def test_api_contract_exposes_only_tenant_scoped_draft_routes():
    from app.main import app

    paths = app.openapi()["paths"]
    draft_paths = {
        path
        for path in paths
        if "job-drafts" in path and not path.endswith("/publish")
    }
    assert draft_paths == {
        "/organizations/{organization_id}/job-drafts",
        "/organizations/{organization_id}/job-drafts/{draft_id}",
        "/organizations/{organization_id}/job-drafts/{draft_id}/revisions",
    }
    assert all(path.startswith("/organizations/") for path in draft_paths)
