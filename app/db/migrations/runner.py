from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

from sqlalchemy import Connection, Engine, inspect, text

from app.db.database import engine as application_engine
from app.db.migrations.runner_types import MigrationError, MigrationSafetyError
from app.db.migrations.versions import v20261128_01_active_schema_baseline
from app.db.migrations.versions import v20261129_01_resume_storage_metadata
from app.db.migrations.versions import v20261130_01_identity_foundation
from app.db.migrations.versions import v20261201_01_verification_delivery_fencing
from app.db.migrations.versions import v20261201_02_authentication_session_security
from app.db.migrations.versions import v20261203_01_mfa_foundation
from app.db.migrations.versions import v20261203_02_mfa_privileged_recovery
from app.db.migrations.versions import v20261204_01_ownership_integrity
from app.db.migrations.versions import v20261205_01_application_target_role_integrity
from app.db.migrations.versions import v20261211_01_catalog_lifecycle_evidence_integrity
from app.db.migrations.versions import v20261213_01_job_source_provenance
from app.db.migrations.versions import v20261214_01_employer_organization_foundation
from app.db.migrations.versions import v20261217_01_employer_job_drafts
from app.db.migrations.versions import v20261217_02_employer_job_publication_lifecycle
from app.db.migrations.versions import v20261217_03_employer_candidate_submissions
from app.db.migrations.versions import v20261218_01_employer_recruitment_workspace
from app.db.migrations.versions import v20261219_01_learning_catalog_credentials
from app.db.migrations.versions import v20261220_01_subscription_payment_foundation
from app.db.migrations.versions import v20261221_01_r13_durable_tasks_notifications
from app.db.migrations.versions import v20261222_01_r13_privacy_export_deletion
from app.db.migrations.versions import v20261224_01_r13_reconciliation
from app.db.migrations.versions import v20261225_01_role_skill_catalog


class MigrationModule(Protocol):
    VERSION: str
    DESCRIPTION: str

    @staticmethod
    def preflight(connection: Connection) -> dict[str, int]: ...

    @staticmethod
    def upgrade(connection: Connection) -> None: ...

    @staticmethod
    def downgrade(connection: Connection) -> None: ...


MIGRATIONS: tuple[MigrationModule, ...] = (
    v20261128_01_active_schema_baseline,
    v20261129_01_resume_storage_metadata,
    v20261130_01_identity_foundation,
    v20261201_01_verification_delivery_fencing,
    v20261201_02_authentication_session_security,
    v20261203_01_mfa_foundation,
    v20261203_02_mfa_privileged_recovery,
    v20261204_01_ownership_integrity,
    v20261205_01_application_target_role_integrity,
    v20261211_01_catalog_lifecycle_evidence_integrity,
    v20261213_01_job_source_provenance,
    v20261214_01_employer_organization_foundation,
    v20261217_01_employer_job_drafts,
    v20261217_02_employer_job_publication_lifecycle,
    v20261217_03_employer_candidate_submissions,
    v20261218_01_employer_recruitment_workspace,
    v20261219_01_learning_catalog_credentials,
    v20261220_01_subscription_payment_foundation,
    v20261221_01_r13_durable_tasks_notifications,
    v20261222_01_r13_privacy_export_deletion,
    v20261224_01_r13_reconciliation,
    v20261225_01_role_skill_catalog,
)

_MIGRATION_ADVISORY_LOCK_ID = 2026113001


def _acquire_runner_lock(connection: Connection) -> None:
    """Serialize migration runners without an additional service."""
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("Versioned migrations require PostgreSQL")
    connection.execute(text("SET LOCAL lock_timeout = '5s'"))
    connection.execute(
        text("SELECT pg_advisory_xact_lock(:lock_id)"),
        {"lock_id": _MIGRATION_ADVISORY_LOCK_ID},
    )


@dataclass(frozen=True)
class MigrationStatus:
    version: str
    description: str
    applied: bool


def _ensure_ledger(connection: Connection) -> None:
    connection.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version VARCHAR(100) PRIMARY KEY,
                description VARCHAR(255) NOT NULL,
                applied_at TIMESTAMP WITH TIME ZONE NOT NULL
            )
            """
        )
    )


def _applied_versions(connection: Connection) -> set[str]:
    if "schema_migrations" not in inspect(connection).get_table_names():
        return set()
    return set(
        connection.execute(text("SELECT version FROM schema_migrations")).scalars()
    )


def migration_status(engine: Engine = application_engine) -> list[MigrationStatus]:
    with engine.begin() as connection:
        applied = _applied_versions(connection)
    return [
        MigrationStatus(
            version=migration.VERSION,
            description=migration.DESCRIPTION,
            applied=migration.VERSION in applied,
        )
        for migration in MIGRATIONS
    ]


def migration_preflight(engine: Engine = application_engine) -> dict[str, dict[str, int]]:
    results: dict[str, dict[str, int]] = {}
    with engine.begin() as connection:
        _acquire_runner_lock(connection)
        applied = _applied_versions(connection)
        for migration in MIGRATIONS:
            if migration.VERSION not in applied:
                results[migration.VERSION] = migration.preflight(connection)
    return results


def upgrade_all(engine: Engine = application_engine) -> list[str]:
    applied_now: list[str] = []
    with engine.begin() as connection:
        _acquire_runner_lock(connection)
        _ensure_ledger(connection)
        applied = _applied_versions(connection)
        for migration in MIGRATIONS:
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


def upgrade_active_baseline(engine: Engine = application_engine) -> bool:
    """Apply only the active baseline for legacy development initialization.

    Identity migrations remain an explicit operator action. The same ledger,
    lock, read-only preflight, and transaction semantics as ``upgrade_all``
    are retained.
    """
    migration = v20261128_01_active_schema_baseline
    with engine.begin() as connection:
        _acquire_runner_lock(connection)
        _ensure_ledger(connection)
        applied = _applied_versions(connection)
        if migration.VERSION in applied:
            return False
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
        return True


def downgrade_latest(engine: Engine = application_engine) -> str | None:
    with engine.begin() as connection:
        _acquire_runner_lock(connection)
        applied = _applied_versions(connection)
        migration = next(
            (
                candidate
                for candidate in reversed(MIGRATIONS)
                if candidate.VERSION in applied
            ),
            None,
        )
        if migration is None:
            return None
        migration.downgrade(connection)
        connection.execute(
            text("DELETE FROM schema_migrations WHERE version = :version"),
            {"version": migration.VERSION},
        )
        return migration.VERSION


def _main() -> int:
    parser = argparse.ArgumentParser(description="Run explicit database migrations")
    parser.add_argument("command", choices=("check", "status", "upgrade", "downgrade"))
    arguments = parser.parse_args()

    if arguments.command == "check":
        blocked = False
        for version, assessment in migration_preflight().items():
            summary = ", ".join(
                f"{name}={count}" for name, count in sorted(assessment.items())
            )
            print(f"{version}: {summary}")
            blocked = blocked or any(assessment.values())
        return 1 if blocked else 0
    if arguments.command == "status":
        for item in migration_status():
            print(f"{item.version}: {'applied' if item.applied else 'pending'}")
        return 0
    if arguments.command == "upgrade":
        applied = upgrade_all()
        print(f"Applied {len(applied)} migration(s).")
        return 0

    version = downgrade_latest()
    print(f"Downgraded {version}." if version else "No migration to downgrade.")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
