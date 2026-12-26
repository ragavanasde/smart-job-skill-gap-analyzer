from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import DBAPIError, IntegrityError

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
from app.db.migrations.versions import (
    v20261214_01_employer_organization_foundation as migration,
    v20261217_01_employer_job_drafts as draft_migration,
    v20261217_02_employer_job_publication_lifecycle as publication_migration,
)
from app.models.company import Company
from app.models.job import Job
from app.models.job_application import JobApplication
from app.models.organization import (
    Organization,
    OrganizationAuditEvent,
    OrganizationInvitation,
    OrganizationLegalIdentifier,
    OrganizationMembership,
    OrganizationRole,
    OrganizationVerificationEvent,
)
from app.models.user import Role, User
from tests.synthetic_identity import SYNTHETIC_PASSWORD_HASH
from tests.migration_test_helpers import restore_history_through, upgrade_through


PREFIX = "r91-organization-"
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
}


def upgrade_all(_engine):
    """Exercise the explicit R9.1 boundary, independent of newer migrations."""
    return restore_history_through(_engine, migration.VERSION)


def _is_applied() -> bool:
    return any(
        item.version == migration.VERSION and item.applied
        for item in migration_status(engine)
    )


def _cleanup() -> None:
    tables = set(inspect(engine).get_table_names())
    with engine.begin() as connection:
        if "organizations" in tables:
            organization_ids = list(
                connection.execute(
                    text(
                        "SELECT id FROM organizations WHERE legal_name LIKE :prefix"
                    ),
                    {"prefix": f"{PREFIX}%"},
                ).scalars()
            )
            if organization_ids:
                protected_tables = (
                    "organization_verification_events",
                    "organization_audit_events",
                    "organization_invitations",
                    "organization_legal_identifiers",
                    "organization_memberships",
                    "organizations",
                )
                for table_name in protected_tables:
                    connection.execute(
                        text(f"ALTER TABLE {table_name} DISABLE TRIGGER USER")
                    )
                for table_name in (
                    "organization_verification_events",
                    "organization_audit_events",
                ):
                    connection.execute(
                        text(
                            f"DELETE FROM {table_name} "
                            "WHERE organization_id = ANY(:identifiers)"
                        ),
                        {"identifiers": organization_ids},
                    )
                for table_name in (
                    "organization_invitations",
                    "organization_legal_identifiers",
                    "organization_memberships",
                ):
                    connection.execute(
                        text(
                            f"DELETE FROM {table_name} "
                            "WHERE organization_id = ANY(:identifiers)"
                        ),
                        {"identifiers": organization_ids},
                    )
                connection.execute(
                    text("DELETE FROM organizations WHERE id = ANY(:identifiers)"),
                    {"identifiers": organization_ids},
                )
                for table_name in reversed(protected_tables):
                    connection.execute(
                        text(f"ALTER TABLE {table_name} ENABLE TRIGGER USER")
                    )
        connection.execute(
            text("DELETE FROM jobs WHERE greenhouse_job_id LIKE :prefix"),
            {"prefix": f"{PREFIX}%"},
        )
        connection.execute(
            text("DELETE FROM companies WHERE greenhouse_token LIKE :prefix"),
            {"prefix": f"{PREFIX}%"},
        )
        from tests.session_helpers import remove_default_r13_subject_states_by_email

        remove_default_r13_subject_states_by_email(connection, f"{PREFIX}%")
        connection.execute(
            text("DELETE FROM users WHERE email LIKE :prefix"),
            {"prefix": f"{PREFIX}%"},
        )


@pytest.fixture(autouse=True)
def restore_latest_schema():
    upgrade_all(engine)
    _cleanup()
    try:
        yield
    finally:
        _cleanup()
        upgrade_all_latest(engine)


def _downgrade_r91() -> None:
    _cleanup()
    if any(
        item.version == publication_migration.VERSION and item.applied
        for item in migration_status(engine)
    ):
        assert downgrade_latest(engine) == publication_migration.VERSION
    if any(
        item.version == draft_migration.VERSION and item.applied
        for item in migration_status(engine)
    ):
        assert downgrade_latest(engine) == draft_migration.VERSION
    if _is_applied():
        assert downgrade_latest(engine) == migration.VERSION
    assert not _is_applied()


def _user(db, suffix: str, *, role: Role = Role.USER) -> User:
    row = User(
        full_name="R9.1 Synthetic",
        email=f"{PREFIX}{suffix}-{uuid4().hex}@example.test",
        password_hash=SYNTHETIC_PASSWORD_HASH,
        role=role,
        is_active=True,
    )
    db.add(row)
    db.flush()
    return row


def _organization(db, owner: User, suffix: str) -> tuple[Organization, OrganizationMembership]:
    now = datetime.now(UTC)
    organization = Organization(
        legal_name=f"{PREFIX}{suffix}-{uuid4().hex}",
        display_name=f"R9.1 {suffix}",
        jurisdiction="IN",
        entity_type="PRIVATE_LIMITED",
        created_by_user_id=owner.id,
        lifecycle_changed_at=now,
        verification_changed_at=now,
        created_at=now,
        updated_at=now,
    )
    db.add(organization)
    db.flush()
    membership = OrganizationMembership(
        organization_id=organization.id,
        user_id=owner.id,
        role=OrganizationRole.OWNER.value,
        status="ACTIVE",
        created_by_user_id=owner.id,
        joined_at=now,
        created_at=now,
        updated_at=now,
    )
    db.add(membership)
    db.flush()
    return organization, membership


def test_twelfth_migration_schema_matches_tenant_contract_without_catalog_authority():
    assert MIGRATIONS[11] is migration
    assert tuple(item.VERSION for item in MIGRATIONS[:12])[-1] == migration.VERSION
    assert set(migration._TABLES) <= MIGRATION_OWNED_TABLES
    inspector = inspect(engine)
    assert set(migration._TABLES) <= set(inspector.get_table_names())

    organization_columns = {
        item["name"] for item in inspector.get_columns("organizations")
    }
    assert "company_id" not in organization_columns
    assert "catalog_company_id" not in organization_columns
    assert "organization_id" not in {
        item["name"] for item in inspector.get_columns("users")
    }
    assert {role.value for role in Role} == {"admin", "user"}

    membership_constraints = {
        item["name"]
        for item in inspector.get_unique_constraints("organization_memberships")
    }
    assert "uq_org_memberships_org_user" in membership_constraints
    invitation_indexes = {
        item["name"]: item
        for item in inspector.get_indexes("organization_invitations")
    }
    assert invitation_indexes["uq_org_invitations_live_email"]["unique"] is True


def test_all_eleven_predecessor_migration_hashes_are_immutable():
    versions = Path(__file__).resolve().parents[1] / "app/db/migrations/versions"
    assert {
        name: sha256((versions / name).read_bytes()).hexdigest()
        for name in PREDECESSOR_HASHES
    } == PREDECESSOR_HASHES


def test_populated_upgrade_preserves_candidate_catalog_and_job_rows():
    _downgrade_r91()
    protected_schema = {
        table_name: [
            (column["name"], str(column["type"]), column["nullable"])
            for column in inspect(engine).get_columns(table_name)
        ]
        for table_name in ("users", "authentication_sessions", "mfa_factors")
    }
    with SessionLocal() as db:
        candidate = _user(db, "preserved")
        company = Company(
            name=f"{PREFIX}catalog-{uuid4().hex}",
            greenhouse_token=f"{PREFIX}catalog-{uuid4().hex}",
            career_url="https://example.test/careers",
            platform="greenhouse",
        )
        job = Job(
            greenhouse_job_id=f"{PREFIX}job-{uuid4().hex}",
            title="Platform Engineer",
            company=company.name,
            location="Chennai",
            description="Python PostgreSQL",
            url="https://example.test/jobs/1",
        )
        db.add_all((company, job))
        db.flush()
        application = JobApplication(
            user_id=candidate.id,
            job_id=job.id,
            source_type="scraped",
            status="Applied",
        )
        db.add(application)
        db.commit()
        identifiers = candidate.id, company.id, job.id, application.id

    assert upgrade_through(engine, migration.VERSION) == [migration.VERSION]
    with SessionLocal() as db:
        assert db.get(User, identifiers[0]).role == Role.USER
        assert db.get(Company, identifiers[1]).id == identifiers[1]
        assert db.get(Job, identifiers[2]).id == identifiers[2]
        assert db.get(JobApplication, identifiers[3]).job_id == identifiers[2]
        assert db.query(Organization).count() == 0
    assert protected_schema == {
        table_name: [
            (column["name"], str(column["type"]), column["nullable"])
            for column in inspect(engine).get_columns(table_name)
        ]
        for table_name in ("users", "authentication_sessions", "mfa_factors")
    }


def test_preflight_rejects_conflicting_objects_without_partial_upgrade():
    _downgrade_r91()
    try:
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE organizations (id BIGINT PRIMARY KEY)"))
        assessment = migration_preflight(engine)[migration.VERSION]
        assert assessment["existing_r9_objects"] == 1
        with pytest.raises(MigrationSafetyError, match="existing_r9_objects"):
            upgrade_all(engine)
        assert "organization_memberships" not in inspect(engine).get_table_names()
        assert not _is_applied()
    finally:
        with engine.begin() as connection:
            connection.execute(text("DROP TABLE IF EXISTS organizations"))
        upgrade_all(engine)


def test_legal_identity_is_exact_unique_without_catalog_name_inference():
    shared_identifier = f"GSTIN{uuid4().hex[:12].upper()}"
    with SessionLocal() as db:
        first_owner = _user(db, "legal-a")
        second_owner = _user(db, "legal-b")
        first, _ = _organization(db, first_owner, "Same Display")
        second, _ = _organization(db, second_owner, "Same Display")
        db.add(
            Company(
                name=f"{PREFIX}Same Display Catalog {uuid4().hex}",
                greenhouse_token=f"{PREFIX}same-display-{uuid4().hex}",
                career_url="https://example.test/careers",
                platform="greenhouse",
            )
        )
        db.add(
            OrganizationLegalIdentifier(
                organization_id=first.id,
                jurisdiction="IN",
                identifier_type="GSTIN",
                normalized_value=shared_identifier,
                masked_value=f"***{shared_identifier[-4:]}",
                is_primary=True,
                created_by_user_id=first_owner.id,
                created_at=datetime.now(UTC),
            )
        )
        db.commit()
        with pytest.raises(IntegrityError):
            with db.begin_nested():
                db.add(
                    OrganizationLegalIdentifier(
                        organization_id=second.id,
                        jurisdiction="IN",
                        identifier_type="GSTIN",
                        normalized_value=shared_identifier,
                        masked_value=f"***{shared_identifier[-4:]}",
                        is_primary=True,
                        created_by_user_id=second_owner.id,
                        created_at=datetime.now(UTC),
                    )
                )
                db.flush()
        assert first.id != second.id
        assert first_owner.role == Role.USER and second_owner.role == Role.USER


def test_concurrent_exact_legal_identity_has_one_winner():
    shared_identifier = f"CIN{uuid4().hex[:14].upper()}"
    with SessionLocal() as db:
        owner_ids = [_user(db, f"concurrent-{index}").id for index in range(2)]
        db.commit()
    barrier = Barrier(2)

    def create(values: tuple[int, int]) -> bool:
        owner_id, index = values
        with SessionLocal() as db:
            owner = db.get(User, owner_id)
            organization, _ = _organization(db, owner, f"concurrent-{index}")
            db.add(
                OrganizationLegalIdentifier(
                    organization_id=organization.id,
                    jurisdiction="IN",
                    identifier_type="CIN",
                    normalized_value=shared_identifier,
                    masked_value=f"***{shared_identifier[-4:]}",
                    is_primary=True,
                    created_by_user_id=owner.id,
                    created_at=datetime.now(UTC),
                )
            )
            barrier.wait(timeout=10)
            try:
                db.commit()
                return True
            except IntegrityError:
                db.rollback()
                return False

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(create, zip(owner_ids, range(2), strict=True)))
    assert sorted(results) == [False, True]
    with SessionLocal() as db:
        assert db.query(OrganizationLegalIdentifier).filter_by(
            normalized_value=shared_identifier
        ).count() == 1


def test_membership_invitation_constraints_block_duplicates_and_owner_escalation():
    with SessionLocal() as db:
        owner = _user(db, "membership-owner")
        member = _user(db, "membership-member")
        organization, _ = _organization(db, owner, "membership")
        now = datetime.now(UTC)
        db.add(
            OrganizationMembership(
                organization_id=organization.id,
                user_id=member.id,
                role="RECRUITER",
                status="ACTIVE",
                created_by_user_id=owner.id,
                joined_at=now,
                created_at=now,
                updated_at=now,
            )
        )
        db.commit()
        with pytest.raises(IntegrityError):
            with db.begin_nested():
                db.add(
                    OrganizationMembership(
                        organization_id=organization.id,
                        user_id=member.id,
                        role="VIEWER",
                        status="ACTIVE",
                        joined_at=now,
                        created_at=now,
                        updated_at=now,
                    )
                )
                db.flush()
        with pytest.raises(IntegrityError):
            with db.begin_nested():
                db.add(
                    OrganizationInvitation(
                        organization_id=organization.id,
                        normalized_email="invitee@example.test",
                        role="OWNER",
                        token_digest="a" * 64,
                        invited_by_user_id=owner.id,
                        expires_at=now + timedelta(days=1),
                        created_at=now,
                    )
                )
                db.flush()
        db.add(
            OrganizationInvitation(
                organization_id=organization.id,
                normalized_email="invitee@example.test",
                role="RECRUITER",
                token_digest="b" * 64,
                invited_by_user_id=owner.id,
                expires_at=now + timedelta(days=1),
                created_at=now,
            )
        )
        db.commit()
        with pytest.raises(IntegrityError):
            with db.begin_nested():
                db.add(
                    OrganizationInvitation(
                        organization_id=organization.id,
                        normalized_email="invitee@example.test",
                        role="VIEWER",
                        token_digest="c" * 64,
                        invited_by_user_id=owner.id,
                        expires_at=now + timedelta(days=1),
                        created_at=now,
                    )
                )
                db.flush()
        assert member.role == Role.USER


def test_concurrent_membership_and_live_invitation_have_one_winner_each():
    with SessionLocal() as db:
        owner = _user(db, "race-owner")
        member = _user(db, "race-member")
        organization, _ = _organization(db, owner, "race")
        db.commit()
        values = organization.id, owner.id, member.id

    membership_barrier = Barrier(2)

    def add_membership(role: str) -> bool:
        now = datetime.now(UTC)
        with SessionLocal() as db:
            membership_barrier.wait(timeout=10)
            db.add(
                OrganizationMembership(
                    organization_id=values[0],
                    user_id=values[2],
                    role=role,
                    status="ACTIVE",
                    created_by_user_id=values[1],
                    joined_at=now,
                    created_at=now,
                    updated_at=now,
                )
            )
            try:
                db.commit()
                return True
            except IntegrityError:
                db.rollback()
                return False

    with ThreadPoolExecutor(max_workers=2) as executor:
        membership_results = list(
            executor.map(add_membership, ("RECRUITER", "VIEWER"))
        )
    assert sorted(membership_results) == [False, True]

    invitation_barrier = Barrier(2)

    def add_invitation(digest_character: str) -> bool:
        now = datetime.now(UTC)
        with SessionLocal() as db:
            invitation_barrier.wait(timeout=10)
            db.add(
                OrganizationInvitation(
                    organization_id=values[0],
                    normalized_email="race-invitee@example.test",
                    role="RECRUITER",
                    token_digest=digest_character * 64,
                    invited_by_user_id=values[1],
                    expires_at=now + timedelta(days=1),
                    created_at=now,
                )
            )
            try:
                db.commit()
                return True
            except IntegrityError:
                db.rollback()
                return False

    with ThreadPoolExecutor(max_workers=2) as executor:
        invitation_results = list(executor.map(add_invitation, ("d", "e")))
    assert sorted(invitation_results) == [False, True]
    with SessionLocal() as db:
        assert db.query(OrganizationMembership).filter_by(
            organization_id=values[0], user_id=values[2]
        ).count() == 1
        assert db.query(OrganizationInvitation).filter_by(
            organization_id=values[0],
            normalized_email="race-invitee@example.test",
        ).count() == 1


def test_cross_tenant_subject_references_fail_closed():
    with SessionLocal() as db:
        first_owner = _user(db, "tenant-a")
        second_owner = _user(db, "tenant-b")
        first, _ = _organization(db, first_owner, "tenant-a")
        _, second_membership = _organization(db, second_owner, "tenant-b")
        db.commit()
        with pytest.raises(IntegrityError):
            with db.begin_nested():
                db.add(
                    OrganizationAuditEvent(
                        organization_id=first.id,
                        actor_user_id=first_owner.id,
                        subject_membership_id=second_membership.id,
                        subject_user_id=second_owner.id,
                        event_type="MEMBERSHIP_REVIEWED",
                        outcome="DENIED",
                        redacted_metadata={},
                        occurred_at=datetime.now(UTC),
                    )
                )
                db.flush()


def test_deferred_owner_guard_rejects_ownerless_tenant():
    with SessionLocal() as db:
        owner = _user(db, "owner-guard")
        organization, membership = _organization(db, owner, "owner-guard")
        db.commit()
        membership.role = "ADMIN"
        with pytest.raises(DBAPIError, match="requires an active owner"):
            db.commit()
        db.rollback()
        assert db.get(OrganizationMembership, membership.id).role == "OWNER"

        second_owner = _user(db, "owner-guard-second")
        now = datetime.now(UTC)
        db.add(
            OrganizationMembership(
                organization_id=organization.id,
                user_id=second_owner.id,
                role="OWNER",
                status="ACTIVE",
                created_by_user_id=owner.id,
                joined_at=now,
                created_at=now,
                updated_at=now,
            )
        )
        db.commit()
        membership = db.get(OrganizationMembership, membership.id)
        membership.role = "ADMIN"
        db.commit()
        assert db.query(OrganizationMembership).filter_by(
            organization_id=organization.id, role="OWNER", status="ACTIVE"
        ).count() == 1
        with pytest.raises(DBAPIError, match="must be preserved"):
            db.delete(membership)
            db.commit()
        db.rollback()


def test_verification_and_audit_history_are_database_immutable():
    with SessionLocal() as db:
        owner = _user(db, "immutable")
        organization, membership = _organization(db, owner, "immutable")
        now = datetime.now(UTC)
        verification = OrganizationVerificationEvent(
            organization_id=organization.id,
            actor_user_id=owner.id,
            event_type="SUBMITTED",
            from_status="UNVERIFIED",
            to_status="PENDING",
            source_type="MANUAL",
            reason_code="OWNER_REQUEST",
            redacted_metadata={},
            occurred_at=now,
        )
        audit = OrganizationAuditEvent(
            organization_id=organization.id,
            actor_user_id=owner.id,
            subject_membership_id=membership.id,
            subject_user_id=owner.id,
            event_type="ORGANIZATION_CREATED",
            outcome="SUCCESS",
            redacted_metadata={},
            occurred_at=now,
        )
        db.add_all((verification, audit))
        db.commit()
        identifiers = verification.id, audit.id

    with engine.begin() as connection:
        with pytest.raises(DBAPIError, match="immutable"):
            connection.execute(
                text(
                    "UPDATE organization_verification_events "
                    "SET reason_code = 'CHANGED' WHERE id = :identifier"
                ),
                {"identifier": identifiers[0]},
            )
    with engine.begin() as connection:
        with pytest.raises(DBAPIError, match="immutable"):
            connection.execute(
                text("DELETE FROM organization_audit_events WHERE id = :identifier"),
                {"identifier": identifiers[1]},
            )


def test_upgrade_rollback_and_guarded_downgrade_preserve_boundaries():
    _downgrade_r91()
    connection = engine.connect()
    transaction = connection.begin()
    try:
        assert not any(migration.preflight(connection).values())
        migration.upgrade(connection)
        assert set(migration._TABLES) <= set(inspect(connection).get_table_names())
    finally:
        transaction.rollback()
        connection.close()
    assert not (set(migration._TABLES) & set(inspect(engine).get_table_names()))
    assert upgrade_through(engine, migration.VERSION) == [migration.VERSION]

    with SessionLocal() as db:
        owner = _user(db, "downgrade")
        _organization(db, owner, "downgrade")
        db.commit()
    with pytest.raises(MigrationSafetyError, match="organization tenant evidence"):
        downgrade_latest(engine)
    assert _is_applied()
