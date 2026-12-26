from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app.db.database import SessionLocal, engine
from app.db.migrations.runner import (
    downgrade_latest,
    migration_preflight,
    migration_status,
    upgrade_all as upgrade_latest,
)
from app.db.migrations.runner_types import MigrationSafetyError
from app.db.migrations.versions.v20261129_01_resume_storage_metadata import VERSION
from app.db.migrations.versions.v20261130_01_identity_foundation import (
    VERSION as IDENTITY_VERSION,
)
from app.db.migrations.versions.v20261201_01_verification_delivery_fencing import (
    VERSION as DELIVERY_FENCING_VERSION,
)
from app.db.migrations.versions.v20261201_02_authentication_session_security import (
    VERSION as SESSION_SECURITY_VERSION,
)
from app.db.migrations.versions.v20261203_01_mfa_foundation import (
    VERSION as MFA_FOUNDATION_VERSION,
)
from app.db.migrations.versions.v20261203_02_mfa_privileged_recovery import (
    VERSION as MFA_RECOVERY_VERSION,
)
from app.db.migrations.versions.v20261204_01_ownership_integrity import (
    VERSION as OWNERSHIP_INTEGRITY_VERSION,
)
from app.db.migrations.versions.v20261205_01_application_target_role_integrity import (
    VERSION as APPLICATION_TARGET_ROLE_INTEGRITY_VERSION,
)
from app.db.migrations.versions.v20261211_01_catalog_lifecycle_evidence_integrity import (
    VERSION as CATALOG_LIFECYCLE_EVIDENCE_INTEGRITY_VERSION,
)
from app.models.resume_history import ResumeHistory
from app.models.user import Role, User
from tests.synthetic_identity import SYNTHETIC_PASSWORD_HASH
from tests.migration_test_helpers import upgrade_catalog_history as upgrade_all


TEST_FILENAME_PREFIX = "phase02-a2-migration-"
TEST_EMAIL_PREFIX = "phase02-a2-migration-"
VALID_PASSWORD_HASH = SYNTHETIC_PASSWORD_HASH


def _column_names() -> set[str]:
    return {
        column["name"]
        for column in inspect(engine).get_columns("resume_history")
    }


def _cleanup_test_records() -> None:
    with engine.begin() as connection:
        connection.execute(
            text("DELETE FROM resume_history WHERE filename LIKE :prefix"),
            {"prefix": f"{TEST_FILENAME_PREFIX}%"},
        )
        from tests.session_helpers import remove_default_r13_subject_states_by_email

        remove_default_r13_subject_states_by_email(connection, f"{TEST_EMAIL_PREFIX}%")
        connection.execute(
            text("DELETE FROM users WHERE email LIKE :prefix"),
            {"prefix": f"{TEST_EMAIL_PREFIX}%"},
        )


def _restore_latest_schema() -> None:
    try:
        _cleanup_test_records()
    finally:
        upgrade_all(engine)


@pytest.fixture(autouse=True)
def restore_latest_migration():
    _restore_latest_schema()
    try:
        yield
    finally:
        _cleanup_test_records()
        upgrade_latest(engine)


def _create_user() -> int:
    suffix = uuid4().hex
    with SessionLocal() as db:
        user = User(
            full_name="Phase 02-A2 Migration",
            email=f"{TEST_EMAIL_PREFIX}{suffix}@example.test",
            password_hash=VALID_PASSWORD_HASH,
            role=Role.USER,
        )
        db.add(user)
        db.commit()
        return user.id


def _downgrade_resume_schema() -> None:
    applied = {item.version for item in migration_status(engine) if item.applied}
    if CATALOG_LIFECYCLE_EVIDENCE_INTEGRITY_VERSION in applied:
        assert (
            downgrade_latest(engine)
            == CATALOG_LIFECYCLE_EVIDENCE_INTEGRITY_VERSION
        )
    if APPLICATION_TARGET_ROLE_INTEGRITY_VERSION in applied:
        assert downgrade_latest(engine) == APPLICATION_TARGET_ROLE_INTEGRITY_VERSION
    if OWNERSHIP_INTEGRITY_VERSION in applied:
        assert downgrade_latest(engine) == OWNERSHIP_INTEGRITY_VERSION
    if MFA_RECOVERY_VERSION in applied:
        assert downgrade_latest(engine) == MFA_RECOVERY_VERSION
    if MFA_FOUNDATION_VERSION in applied:
        assert downgrade_latest(engine) == MFA_FOUNDATION_VERSION
    if SESSION_SECURITY_VERSION in applied:
        assert downgrade_latest(engine) == SESSION_SECURITY_VERSION
    if DELIVERY_FENCING_VERSION in applied:
        assert downgrade_latest(engine) == DELIVERY_FENCING_VERSION
    if IDENTITY_VERSION in applied:
        assert downgrade_latest(engine) == IDENTITY_VERSION
    assert downgrade_latest(engine) == VERSION


def test_metadata_is_backward_compatible_and_constraints_are_enforced():
    user_id = _create_user()
    filename = f"{TEST_FILENAME_PREFIX}{uuid4().hex}.pdf"
    legacy_path = f"uploads/{uuid4().hex}.pdf"
    with SessionLocal() as db:
        row = ResumeHistory(
            user_id=user_id,
            filename=filename,
            extracted_skills="python",
            recommended_jobs=0,
            content_hash="b" * 64,
            storage_path=legacy_path,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        assert row.storage_path == legacy_path
        assert row.storage_state == "LEGACY"
        assert row.storage_backend is None
        assert row.storage_key is None

    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO resume_history
                    (user_id, content_hash, filename, extracted_skills,
                     recommended_jobs, uploaded_at)
                VALUES
                    (:user_id, :content_hash, :filename, 'python', 0,
                     CURRENT_TIMESTAMP)
                """
            ),
            {
                "user_id": user_id,
                "content_hash": "b" * 64,
                "filename": f"{TEST_FILENAME_PREFIX}duplicate-content.pdf",
            },
        )

    expected_columns = {
        "storage_backend",
        "storage_key",
        "storage_state",
        "storage_size_bytes",
        "storage_etag",
        "storage_version_id",
        "storage_updated_at",
        "deletion_requested_at",
    }
    assert expected_columns.issubset(_column_names())

    invalid_rows = (
        {"storage_state": "INVALID"},
        {"storage_state": "LEGACY", "storage_size_bytes": -1},
        {"storage_state": "AVAILABLE"},
    )
    for index, values in enumerate(invalid_rows):
        columns = ", ".join(values)
        parameters = ", ".join(f":{name}" for name in values)
        with pytest.raises(IntegrityError), engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO resume_history "
                    f"(filename, extracted_skills, recommended_jobs, uploaded_at, {columns}) "
                    f"VALUES (:filename, 'python', 0, CURRENT_TIMESTAMP, {parameters})"
                ),
                {
                    "filename": f"{TEST_FILENAME_PREFIX}invalid-{index}.pdf",
                    **values,
                },
            )


def test_migration_upgrade_and_downgrade_are_idempotent_and_preserve_legacy_data():
    user_id = _create_user()
    filename = f"{TEST_FILENAME_PREFIX}{uuid4().hex}.pdf"
    legacy_path = f"uploads/{uuid4().hex}.pdf"
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO resume_history
                    (user_id, filename, extracted_skills, recommended_jobs,
                     storage_path, uploaded_at)
                VALUES
                    (:user_id, :filename, 'python', 0, :storage_path,
                     CURRENT_TIMESTAMP)
                """
            ),
            {
                "user_id": user_id,
                "filename": filename,
                "storage_path": legacy_path,
            },
        )

    assert upgrade_all(engine) == []
    assert any(item.version == VERSION and item.applied for item in migration_status(engine))
    _downgrade_resume_schema()
    assert "storage_backend" not in _column_names()

    with engine.connect() as connection:
        preserved = connection.execute(
            text(
                "SELECT storage_path FROM resume_history WHERE filename = :filename"
            ),
            {"filename": filename},
        ).scalar_one()
    assert preserved == legacy_path

    assert upgrade_all(engine) == [
        VERSION,
        IDENTITY_VERSION,
        DELIVERY_FENCING_VERSION,
        SESSION_SECURITY_VERSION,
        MFA_FOUNDATION_VERSION,
        MFA_RECOVERY_VERSION,
        OWNERSHIP_INTEGRITY_VERSION,
        APPLICATION_TARGET_ROLE_INTEGRITY_VERSION,
        CATALOG_LIFECYCLE_EVIDENCE_INTEGRITY_VERSION,
    ]
    assert upgrade_all(engine) == []
    with engine.connect() as connection:
        state = connection.execute(
            text(
                "SELECT storage_state FROM resume_history WHERE filename = :filename"
            ),
            {"filename": filename},
        ).scalar_one()
    assert state == "LEGACY"


def test_duplicate_assessment_blocks_uniqueness_without_modifying_records():
    user_id = _create_user()
    _downgrade_resume_schema()
    digest = "a" * 64
    legacy_path = f"uploads/{uuid4().hex}.pdf"
    filenames = [
        f"{TEST_FILENAME_PREFIX}duplicate-{uuid4().hex}.pdf",
        f"{TEST_FILENAME_PREFIX}duplicate-{uuid4().hex}.pdf",
    ]
    with engine.begin() as connection:
        for filename in filenames:
            connection.execute(
                text(
                    """
                    INSERT INTO resume_history
                        (user_id, content_hash, filename, extracted_skills,
                         recommended_jobs, storage_path, uploaded_at)
                    VALUES
                        (:user_id, :content_hash, :filename, 'python', 0,
                         :storage_path, CURRENT_TIMESTAMP)
                    """
                ),
                {
                    "user_id": user_id,
                    "content_hash": digest,
                    "filename": filename,
                    "storage_path": legacy_path,
                },
            )

    assessment = migration_preflight(engine)[VERSION]
    assert assessment == {
        "duplicate_user_content_hash": 1,
        "duplicate_legacy_storage_path": 1,
    }
    with pytest.raises(MigrationSafetyError):
        upgrade_all(engine)
    assert "storage_backend" not in _column_names()
    with engine.connect() as connection:
        assert connection.execute(
            text(
                "SELECT COUNT(*) FROM resume_history WHERE filename = ANY(:filenames)"
            ),
            {"filenames": filenames},
        ).scalar_one() == 2

    with engine.begin() as connection:
        connection.execute(
            text("DELETE FROM resume_history WHERE filename = :filename"),
            {"filename": filenames[1]},
        )
    assert upgrade_all(engine) == [
        VERSION,
        IDENTITY_VERSION,
        DELIVERY_FENCING_VERSION,
        SESSION_SECURITY_VERSION,
        MFA_FOUNDATION_VERSION,
        MFA_RECOVERY_VERSION,
        OWNERSHIP_INTEGRITY_VERSION,
        APPLICATION_TARGET_ROLE_INTEGRITY_VERSION,
        CATALOG_LIFECYCLE_EVIDENCE_INTEGRITY_VERSION,
    ]


def test_rollback_refuses_to_discard_storage_metadata_in_use():
    assert (
        downgrade_latest(engine)
        == CATALOG_LIFECYCLE_EVIDENCE_INTEGRITY_VERSION
    )
    assert downgrade_latest(engine) == APPLICATION_TARGET_ROLE_INTEGRITY_VERSION
    assert downgrade_latest(engine) == OWNERSHIP_INTEGRITY_VERSION
    assert downgrade_latest(engine) == MFA_RECOVERY_VERSION
    assert downgrade_latest(engine) == MFA_FOUNDATION_VERSION
    assert downgrade_latest(engine) == SESSION_SECURITY_VERSION
    assert downgrade_latest(engine) == DELIVERY_FENCING_VERSION
    assert downgrade_latest(engine) == IDENTITY_VERSION
    filename = f"{TEST_FILENAME_PREFIX}{uuid4().hex}.pdf"
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO resume_history
                    (filename, extracted_skills, recommended_jobs, storage_backend,
                     storage_key, storage_state, storage_size_bytes, uploaded_at)
                VALUES
                    (:filename, 'python', 0, 'local', :storage_key, 'AVAILABLE',
                     10, CURRENT_TIMESTAMP)
                """
            ),
            {"filename": filename, "storage_key": f"{uuid4().hex}.pdf"},
        )

    with pytest.raises(MigrationSafetyError):
        downgrade_latest(engine)
    assert "storage_backend" in _column_names()
    assert any(item.version == VERSION and item.applied for item in migration_status(engine))
