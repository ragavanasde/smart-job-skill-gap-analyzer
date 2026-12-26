from __future__ import annotations

from datetime import UTC, datetime
import os
import re

from sqlalchemy import Engine, text

from app.db.migrations import runner
from app.db.migrations.runner_types import MigrationSafetyError
from app.db.migrations.versions import (
    v20261211_01_catalog_lifecycle_evidence_integrity as catalog_migration,
)
from tests.disposable_db_guard import require_disposable_database_authority


def _require_disposable_engine(engine: Engine) -> str:
    """Validate authority and SQLAlchemy routing before any status query."""

    expected_database = require_disposable_database_authority()
    bound_url = getattr(engine, "url", None)
    if (
        getattr(bound_url, "drivername", None) != "postgresql+psycopg2"
        or
        getattr(bound_url, "host", None) != "127.0.0.1"
        or getattr(bound_url, "port", None) != 55432
        or getattr(bound_url, "database", None) != expected_database
        or getattr(bound_url, "username", None) != "sjsg_test"
        or getattr(bound_url, "password", None) is not None
        or bool(getattr(bound_url, "query", {}))
    ):
        raise RuntimeError(
            "disposable schema helper requires the approved disposable database"
        )
    return expected_database


def upgrade_through(engine: Engine, terminal_version: str) -> list[str]:
    """Apply the immutable migration history only through ``terminal_version``.

    Historical migration tests must exercise the schema boundary they were
    written for.  Using the production runner's current latest migration makes
    their downgrade assertions depend on migrations added years later.
    """
    _require_disposable_engine(engine)
    versions = [migration.VERSION for migration in runner.MIGRATIONS]
    if terminal_version not in versions:
        raise AssertionError(f"Unknown terminal migration: {terminal_version}")
    migrations = runner.MIGRATIONS[: versions.index(terminal_version) + 1]
    applied_now: list[str] = []
    with engine.begin() as connection:
        runner._acquire_runner_lock(connection)
        runner._ensure_ledger(connection)
        applied = runner._applied_versions(connection)
        newer_applied = applied - set(versions[: versions.index(terminal_version) + 1])
        if newer_applied:
            raise AssertionError(
                "Historical migration setup requires newer migrations to be "
                f"downgraded first: {sorted(newer_applied)}"
            )
        for migration in migrations:
            if migration.VERSION in applied:
                continue
            assessment = migration.preflight(connection)
            if any(assessment.values()):
                categories = ", ".join(
                    name for name, count in assessment.items() if count
                )
                raise MigrationSafetyError(
                    f"Migration {migration.VERSION} blocked by preflight categories: "
                    f"{categories}"
                )
            migration.upgrade(connection)
            connection.execute(
                text(
                    """
                    INSERT INTO schema_migrations (version, description, applied_at)
                    VALUES (:version, :description, :applied_at)
                    """
                ),
                {
                    "version": migration.VERSION,
                    "description": migration.DESCRIPTION,
                    "applied_at": datetime.now(UTC),
                },
            )
            applied_now.append(migration.VERSION)
    return applied_now


def restore_history_through(engine: Engine, terminal_version: str) -> list[str]:
    _require_disposable_engine(engine)
    versions = [migration.VERSION for migration in runner.MIGRATIONS]
    terminal_index = versions.index(terminal_version)
    applied = {
        item.version for item in runner.migration_status(engine) if item.applied
    }
    for migration in reversed(runner.MIGRATIONS[terminal_index + 1 :]):
        if migration.VERSION in applied:
            assert runner.downgrade_latest(engine) == migration.VERSION
    return upgrade_through(
        engine,
        terminal_version,
    )


def upgrade_catalog_history(engine: Engine) -> list[str]:
    return restore_history_through(engine, catalog_migration.VERSION)


def upgrade_provenance_history(engine: Engine) -> list[str]:
    from app.db.migrations.versions import v20261213_01_job_source_provenance

    return restore_history_through(
        engine, v20261213_01_job_source_provenance.VERSION
    )


def reset_latest_disposable_schema(engine: Engine) -> None:
    """Rebuild only the guarded pytest schema after immutable-evidence tests.

    Migration-18 evidence is protected from row deletion, so module isolation
    uses a disposable-schema rebuild instead of weakening production triggers.
    The identity check is a second fail-closed boundary beyond ``conftest``.
    """
    if not os.environ.get("TEST_DATABASE_URL"):
        return
    expected_database = _require_disposable_engine(engine)
    if not re.fullmatch(r"sjsg_pytest_[a-z0-9_]+", expected_database):
        raise RuntimeError("disposable schema reset requires an sjsg_pytest_* database name")
    with engine.begin() as connection:
        connection.execute(text("DROP SCHEMA public CASCADE"))
        connection.execute(text("CREATE SCHEMA public AUTHORIZATION sjsg_test"))
    engine.dispose()
    from app.db.init_db import create_schema

    create_schema()
    runner.upgrade_all(engine)


def ensure_latest_disposable_schema(engine: Engine) -> None:
    """Recover a disposable schema left at a historical boundary by a test.

    Historical migration tests are allowed to downgrade inside the test body,
    but a failed assertion or teardown must not expose that boundary to the
    next module.  This helper is deliberately a no-op outside the guarded
    pytest database and uses the existing identity/reset checks before any
    destructive operation.
    """
    if not os.environ.get("TEST_DATABASE_URL"):
        return
    _require_disposable_engine(engine)
    latest = runner.MIGRATIONS[-1].VERSION
    applied = {
        item.version for item in runner.migration_status(engine) if item.applied
    }
    if latest not in applied:
        reset_latest_disposable_schema(engine)
