from __future__ import annotations

from sqlalchemy import Connection, inspect, text

from app.db.migrations.runner_types import MigrationSafetyError


VERSION = "20261129_01_resume_storage_metadata"
DESCRIPTION = "Add versioned resume object metadata and lifecycle constraints"


def preflight(connection: Connection) -> dict[str, int]:
    tables = set(inspect(connection).get_table_names())
    if "resume_history" not in tables:
        return {
            "duplicate_user_content_hash": 0,
            "duplicate_legacy_storage_path": 0,
        }
    duplicate_user_content_hash = connection.execute(
        text(
            """
            SELECT COUNT(*) FROM (
                SELECT user_id, content_hash
                FROM resume_history
                WHERE user_id IS NOT NULL AND content_hash IS NOT NULL
                GROUP BY user_id, content_hash
                HAVING COUNT(*) > 1
            ) AS duplicates
            """
        )
    ).scalar_one()
    duplicate_legacy_storage_path = connection.execute(
        text(
            """
            SELECT COUNT(*) FROM (
                SELECT storage_path
                FROM resume_history
                WHERE storage_path IS NOT NULL
                GROUP BY storage_path
                HAVING COUNT(*) > 1
            ) AS duplicates
            """
        )
    ).scalar_one()
    return {
        "duplicate_user_content_hash": int(duplicate_user_content_hash),
        "duplicate_legacy_storage_path": int(duplicate_legacy_storage_path),
    }


def _constraint_exists(connection: Connection, name: str) -> bool:
    return any(
        constraint.get("name") == name
        for constraint in inspect(connection).get_check_constraints("resume_history")
    )


def upgrade(connection: Connection) -> None:
    if "resume_history" not in inspect(connection).get_table_names():
        raise MigrationSafetyError("resume_history table does not exist")

    statements = (
        "ALTER TABLE resume_history ADD COLUMN IF NOT EXISTS storage_backend VARCHAR(32)",
        "ALTER TABLE resume_history ADD COLUMN IF NOT EXISTS storage_key VARCHAR(255)",
        "ALTER TABLE resume_history ADD COLUMN IF NOT EXISTS storage_state VARCHAR(20) NOT NULL DEFAULT 'LEGACY'",
        "ALTER TABLE resume_history ADD COLUMN IF NOT EXISTS storage_size_bytes BIGINT",
        "ALTER TABLE resume_history ADD COLUMN IF NOT EXISTS storage_etag VARCHAR(255)",
        "ALTER TABLE resume_history ADD COLUMN IF NOT EXISTS storage_version_id VARCHAR(255)",
        "ALTER TABLE resume_history ADD COLUMN IF NOT EXISTS storage_updated_at TIMESTAMP WITH TIME ZONE",
        "ALTER TABLE resume_history ADD COLUMN IF NOT EXISTS deletion_requested_at TIMESTAMP WITH TIME ZONE",
    )
    for statement in statements:
        connection.execute(text(statement))

    constraints = {
        "ck_resume_history_storage_state": (
            "storage_state IN ('LEGACY', 'PENDING', 'AVAILABLE', "
            "'DELETE_PENDING', 'MISSING', 'FAILED')"
        ),
        "ck_resume_history_storage_size_nonnegative": (
            "storage_size_bytes IS NULL OR storage_size_bytes >= 0"
        ),
        "ck_resume_history_storage_identity": (
            "storage_state = 'LEGACY' OR "
            "(storage_backend IS NOT NULL AND storage_key IS NOT NULL)"
        ),
    }
    for name, expression in constraints.items():
        if not _constraint_exists(connection, name):
            connection.execute(
                text(
                    f"ALTER TABLE resume_history ADD CONSTRAINT {name} "
                    f"CHECK ({expression})"
                )
            )

    connection.execute(
        text(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS uq_resume_history_user_content_hash
            ON resume_history (user_id, content_hash)
            WHERE user_id IS NOT NULL AND content_hash IS NOT NULL
            """
        )
    )
    connection.execute(
        text(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS uq_resume_history_storage_object
            ON resume_history (storage_backend, storage_key)
            WHERE storage_backend IS NOT NULL AND storage_key IS NOT NULL
            """
        )
    )


def downgrade(connection: Connection) -> None:
    columns = {column["name"] for column in inspect(connection).get_columns("resume_history")}
    if "storage_state" not in columns:
        return
    metadata_count = connection.execute(
        text(
            """
            SELECT COUNT(*) FROM resume_history
            WHERE storage_backend IS NOT NULL
               OR storage_key IS NOT NULL
               OR storage_state <> 'LEGACY'
               OR storage_size_bytes IS NOT NULL
               OR storage_etag IS NOT NULL
               OR storage_version_id IS NOT NULL
               OR storage_updated_at IS NOT NULL
               OR deletion_requested_at IS NOT NULL
            """
        )
    ).scalar_one()
    if metadata_count:
        raise MigrationSafetyError(
            "Rollback blocked because resume storage metadata is in use"
        )

    connection.execute(text("DROP INDEX IF EXISTS uq_resume_history_storage_object"))
    connection.execute(text("DROP INDEX IF EXISTS uq_resume_history_user_content_hash"))
    for name in (
        "ck_resume_history_storage_identity",
        "ck_resume_history_storage_size_nonnegative",
        "ck_resume_history_storage_state",
    ):
        connection.execute(
            text(f"ALTER TABLE resume_history DROP CONSTRAINT IF EXISTS {name}")
        )
    for name in (
        "deletion_requested_at",
        "storage_updated_at",
        "storage_version_id",
        "storage_etag",
        "storage_size_bytes",
        "storage_state",
        "storage_key",
        "storage_backend",
    ):
        connection.execute(
            text(f"ALTER TABLE resume_history DROP COLUMN IF EXISTS {name}")
        )
