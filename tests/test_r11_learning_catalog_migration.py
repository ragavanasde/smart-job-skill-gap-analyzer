from __future__ import annotations

from sqlalchemy import inspect, text
from sqlalchemy.orm import Session
import pytest

from app.db.database import engine
from app.db.init_db import create_schema
from app.models.content_seed import seed_content
from app.db.migrations import MIGRATION_OWNED_TABLES
from app.db.migrations.runner import MIGRATIONS, downgrade_latest
from app.db.migrations.versions import (
    v20261128_01_active_schema_baseline as baseline_migration,
    v20261218_01_employer_recruitment_workspace as predecessor_migration,
)
from app.db.migrations.versions import v20261219_01_learning_catalog_credentials as migration
from tests.migration_test_helpers import (
    reset_latest_disposable_schema,
    restore_history_through,
    upgrade_through,
)


@pytest.fixture(autouse=True)
def latest_schema():
    # Historical boundary tests must begin from a clean, authorized
    # disposable schema. Upgrading an inherited populated schema can leave
    # identity/security evidence that correctly blocks a protected downgrade.
    reset_latest_disposable_schema(engine)
    try:
        yield
    finally:
        # Rebuild rather than merely upgrading so an interrupted rehearsal
        # cannot contaminate the next module.
        reset_latest_disposable_schema(engine)


def test_r111_latest_manifest_ownership_and_catalog_columns():
    assert MIGRATIONS.index(migration) == 16
    assert set(migration._TABLES) <= MIGRATION_OWNED_TABLES
    inspector = inspect(engine)
    assert set(migration._TABLES) <= set(inspector.get_table_names())
    columns = {item["name"] for item in inspector.get_columns("learning_resources")}
    assert {
        "resource_kind", "difficulty", "learning_cost", "certificate_cost",
        "provider_key", "provider_external_key", "canonical_url",
        "estimated_hours", "credential_outcome", "review_status",
        "last_reviewed_at",
    } <= columns


def test_r111_empty_downgrade_roundtrip_preserves_predecessor_boundary():
    restore_history_through(engine, migration.VERSION)
    assert downgrade_latest(engine) == migration.VERSION
    assert upgrade_through(engine, migration.VERSION) == [migration.VERSION]


def test_r111_seed_supports_baseline_and_latest_schema_without_duplicates():
    """Exercise the real PostgreSQL seed path at both schema boundaries."""
    restore_history_through(engine, baseline_migration.VERSION)
    try:
        # Use the same migration-managed initialization entry point as
        # pytest_sessionstart; it seeds the historical baseline through the
        # compatibility branch without changing the migration boundary.
        create_schema()

        with engine.connect() as connection:
            baseline_counts = connection.execute(
                text(
                    """
                    SELECT COUNT(*) AS total,
                           COUNT(*) FILTER (WHERE created_at IS NULL) AS missing_created_at,
                           COUNT(DISTINCT title) AS distinct_titles
                    FROM learning_resources
                    """
                )
            ).one()
        assert baseline_counts.total > 0
        assert baseline_counts.missing_created_at == 0
        assert baseline_counts.distinct_titles == baseline_counts.total

        create_schema()
        with engine.connect() as connection:
            repeated_count = connection.execute(
                text("SELECT COUNT(*) FROM learning_resources")
            ).scalar_one()
        assert repeated_count == baseline_counts.total

        restore_history_through(engine, predecessor_migration.VERSION)
        assert upgrade_through(engine, migration.VERSION) == [migration.VERSION]
        with Session(engine) as db:
            latest = seed_content(db)
        assert latest["learning_resources"] == baseline_counts.total
        with engine.connect() as connection:
            latest_state = connection.execute(
                text(
                    """
                    SELECT COUNT(*) FILTER (WHERE review_status = 'APPROVED'
                                             OR canonical_url IS NOT NULL
                                             OR last_reviewed_at IS NOT NULL),
                           COUNT(*)
                    FROM learning_resources
                    """
                )
            ).one()
        assert latest_state[0] == 0
        assert latest_state[1] == baseline_counts.total
    finally:
        # Always restore through a disposable rebuild; a failed downgrade or
        # seed cannot leave the next module at a historical boundary.
        reset_latest_disposable_schema(engine)
