from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import inspect, text

from app.db.database import engine
from app.db.migrations.runner import MIGRATIONS
from app.db.migrations.runner_types import MigrationSafetyError
from app.db.migrations.versions import v20261128_01_active_schema_baseline as migration


@pytest.fixture
def isolated_schema():
    schema = f"r61_{uuid4().hex}"
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    connection = engine.connect()
    transaction = connection.begin()
    connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))
    try:
        yield connection
    finally:
        transaction.rollback()
        connection.close()
        with engine.begin() as cleanup:
            cleanup.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))


def _tables(connection) -> set[str]:
    inspector = inspect(connection)
    inspector.clear_cache()
    return set(inspector.get_table_names())


def _create_legacy_users(connection) -> None:
    connection.execute(text("CREATE TYPE role AS ENUM ('ADMIN', 'USER')"))
    statement = next(
        item for item in migration._CREATE_TABLES if "CREATE TABLE users" in item
    )
    connection.execute(text(statement))


def test_baseline_is_first_and_manifest_covers_all_active_tables():
    assert MIGRATIONS[0] is migration
    assert len(migration.BASELINE_TABLES) == 40
    assert len(set(migration.BASELINE_TABLES)) == 40
    assert set(migration._MANIFEST) == set(migration.BASELINE_TABLES)
    assert all(columns and primary_key for columns, _, primary_key in migration._MANIFEST.values())


def test_fresh_upgrade_creates_only_the_pre_identity_baseline(isolated_schema):
    assert migration.preflight(isolated_schema) == {
        "incompatible_legacy_schema_shapes": 0,
        "orphan_records": 0,
        "null_ownership": 0,
        "duplicate_records": 0,
        "inconsistent_references": 0,
    }

    migration.upgrade(isolated_schema)
    tables = _tables(isolated_schema)
    assert set(migration.BASELINE_TABLES) <= tables
    assert "active_schema_baseline_state" in tables
    assert not ({"email_identities", "mfa_factors"} & tables)
    assert "security_version" not in {
        column["name"] for column in inspect(isolated_schema).get_columns("users")
    }
    state = isolated_schema.execute(
        text(
            "SELECT adopted_existing_schema, preexisting_table_count "
            "FROM active_schema_baseline_state"
        )
    ).one()
    assert state == (False, 0)


def test_compatible_existing_schema_is_adopted_without_rewriting_rows(isolated_schema):
    _create_legacy_users(isolated_schema)
    isolated_schema.execute(
        text(
            "INSERT INTO users "
            "(full_name, email, password_hash, role, is_active, created_at, updated_at) "
            "VALUES ('Existing User', 'existing@example.test', 'preserved', "
            "'USER', TRUE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        )
    )

    assert not any(migration.preflight(isolated_schema).values())
    migration.upgrade(isolated_schema)
    assert isolated_schema.execute(
        text("SELECT password_hash FROM users WHERE email = 'existing@example.test'")
    ).scalar_one() == "preserved"
    assert isolated_schema.execute(
        text("SELECT adopted_existing_schema FROM active_schema_baseline_state")
    ).scalar_one() is True
    with pytest.raises(MigrationSafetyError, match="adopted an existing schema"):
        migration.downgrade(isolated_schema)


def test_incompatible_legacy_shape_fails_read_only_preflight(isolated_schema):
    isolated_schema.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY)"))
    before = inspect(isolated_schema).get_columns("users")

    assessment = migration.preflight(isolated_schema)

    assert assessment["incompatible_legacy_schema_shapes"] > 0
    assert all(
        assessment[name] == 0
        for name in assessment
        if name != "incompatible_legacy_schema_shapes"
    )
    after = inspect(isolated_schema).get_columns("users")
    assert [(item["name"], str(item["type"])) for item in after] == [
        (item["name"], str(item["type"])) for item in before
    ]


def test_data_preflight_reports_without_repairing_unsafe_records(isolated_schema):
    migration.upgrade(isolated_schema)
    isolated_schema.execute(text("DROP TABLE active_schema_baseline_state"))
    resume_fk = next(
        item["name"]
        for item in inspect(isolated_schema).get_foreign_keys("resume_history")
        if item["constrained_columns"] == ["user_id"]
    )
    isolated_schema.execute(
        text(f'ALTER TABLE resume_history DROP CONSTRAINT "{resume_fk}"')
    )
    user_id = isolated_schema.execute(
        text(
            "INSERT INTO users "
            "(full_name, email, password_hash, role, is_active, created_at, updated_at) "
            "VALUES ('Owner', 'owner@example.test', 'hash', 'USER', TRUE, "
            "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP) RETURNING id"
        )
    ).scalar_one()
    job_id = isolated_schema.execute(
        text(
            "INSERT INTO jobs "
            "(greenhouse_job_id, title, company, location, description, url, status, created_at) "
            "VALUES ('provider-1', 'Engineer', 'Example', 'Remote', '', '', "
            "'ACTIVE', CURRENT_TIMESTAMP) RETURNING id"
        )
    ).scalar_one()
    for _ in range(2):
        isolated_schema.execute(
            text(
                "INSERT INTO job_applications "
                "(user_id, job_id, status, source_type, applied_at, updated_at) "
                "VALUES (:user_id, :job_id, 'applied', 'scraped', "
                "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ),
            {"user_id": user_id, "job_id": job_id},
        )
    isolated_schema.execute(
        text(
            "INSERT INTO job_applications "
            "(user_id, status, source_type, custom_company_name, custom_job_title, "
            "applied_at, updated_at) VALUES "
            "(NULL, 'applied', 'custom', 'Example', 'Engineer', "
            "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP), "
            "(:user_id, 'applied', 'scraped', NULL, NULL, "
            "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ),
        {"user_id": user_id},
    )
    isolated_schema.execute(
        text(
            "INSERT INTO resume_history "
            "(user_id, filename, extracted_skills, recommended_jobs, uploaded_at) "
            "VALUES (999999, 'orphan.pdf', '', 0, CURRENT_TIMESTAMP)"
        )
    )

    before = isolated_schema.execute(
        text("SELECT COUNT(*) FROM job_applications")
    ).scalar_one()
    assessment = migration.preflight(isolated_schema)
    assert assessment["orphan_records"] >= 1
    assert assessment["null_ownership"] >= 1
    assert assessment["duplicate_records"] >= 1
    assert assessment["inconsistent_references"] >= 1
    assert isolated_schema.execute(
        text("SELECT COUNT(*) FROM job_applications")
    ).scalar_one() == before


def test_fresh_empty_downgrade_removes_only_baseline_objects(isolated_schema):
    migration.upgrade(isolated_schema)
    migration.downgrade(isolated_schema)
    assert not (set(migration.BASELINE_TABLES) & _tables(isolated_schema))
    assert "active_schema_baseline_state" not in _tables(isolated_schema)


def test_downgrade_refuses_to_discard_active_data(isolated_schema):
    migration.upgrade(isolated_schema)
    isolated_schema.execute(
        text(
            "INSERT INTO users "
            "(full_name, email, password_hash, role, is_active, created_at, updated_at) "
            "VALUES ('Owner', 'owner@example.test', 'hash', 'USER', TRUE, "
            "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        )
    )
    with pytest.raises(MigrationSafetyError, match="contain data"):
        migration.downgrade(isolated_schema)
    assert "users" in _tables(isolated_schema)


def test_upgrade_ddl_rolls_back_with_its_transaction(isolated_schema):
    savepoint = isolated_schema.begin_nested()
    migration.upgrade(isolated_schema)
    assert "users" in _tables(isolated_schema)
    savepoint.rollback()
    assert not (set(migration.BASELINE_TABLES) & _tables(isolated_schema))
