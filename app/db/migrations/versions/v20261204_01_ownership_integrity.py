"""Enforce active ownership and preserve applications when jobs are deleted."""

from __future__ import annotations

from sqlalchemy import Connection, inspect, text

from app.db.migrations.runner_types import MigrationSafetyError


VERSION = "20261204_01_ownership_integrity"
DESCRIPTION = "Enforce application/resume ownership and preserve job history"

_REQUIRED_COLUMNS = {
    "users": {"id"},
    "jobs": {"id"},
    "job_applications": {"id", "user_id", "job_id"},
    "resume_history": {"id", "user_id"},
    "application_timeline": {"application_id"},
    "application_stage_history": {
        "application_id",
        "changed_by_user_id",
    },
}
_LOCKED_TABLES = (
    "application_stage_history",
    "application_timeline",
    "job_applications",
    "jobs",
    "resume_history",
    "users",
)
_PRESERVING_JOB_FK = "fk_job_applications_job_preserve"
_LEGACY_JOB_FK = "job_applications_job_id_fkey"


def _empty_assessment() -> dict[str, int]:
    return {
        "incompatible_schema": 0,
        "null_owners": 0,
        "orphan_records": 0,
        "inconsistent_ownership": 0,
    }


def _foreign_key(
    connection: Connection,
    table_name: str,
    columns: tuple[str, ...],
) -> dict | None:
    matches = [
        item
        for item in inspect(connection).get_foreign_keys(table_name)
        if tuple(item.get("constrained_columns") or ()) == columns
    ]
    return matches[0] if len(matches) == 1 else None


def _ondelete(foreign_key: dict | None) -> str:
    if foreign_key is None:
        return ""
    return str((foreign_key.get("options") or {}).get("ondelete", "")).upper()


def _count_incompatible_schema(connection: Connection) -> int:
    inspector = inspect(connection)
    tables = set(inspector.get_table_names())
    count = 0
    for table_name, expected_columns in _REQUIRED_COLUMNS.items():
        if table_name not in tables:
            count += 1
            continue
        actual_columns = {
            item["name"] for item in inspector.get_columns(table_name)
        }
        count += int(not expected_columns <= actual_columns)

    if count:
        return count

    owner_fks = (
        _foreign_key(connection, "job_applications", ("user_id",)),
        _foreign_key(connection, "resume_history", ("user_id",)),
    )
    count += sum(
        int(
            item is None
            or item.get("referred_table") != "users"
            or tuple(item.get("referred_columns") or ()) != ("id",)
            or _ondelete(item) != "CASCADE"
        )
        for item in owner_fks
    )
    job_fk = _foreign_key(connection, "job_applications", ("job_id",))
    count += int(
        job_fk is None
        or job_fk.get("referred_table") != "jobs"
        or tuple(job_fk.get("referred_columns") or ()) != ("id",)
        or _ondelete(job_fk) not in {"CASCADE", "SET NULL"}
    )
    return count


def _required_shape_available(connection: Connection) -> bool:
    inspector = inspect(connection)
    tables = set(inspector.get_table_names())
    return all(
        table_name in tables
        and expected_columns
        <= {item["name"] for item in inspector.get_columns(table_name)}
        for table_name, expected_columns in _REQUIRED_COLUMNS.items()
    )


def _scalar_count(connection: Connection, statement: str) -> int:
    return int(connection.execute(text(statement)).scalar_one())


def preflight(connection: Connection) -> dict[str, int]:
    """Read-only stop checks; no owner or historical record is inferred."""
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("Ownership integrity migration requires PostgreSQL")
    assessment = _empty_assessment()
    assessment["incompatible_schema"] = _count_incompatible_schema(connection)
    if not _required_shape_available(connection):
        return assessment

    assessment["null_owners"] = _scalar_count(
        connection,
        "SELECT "
        "(SELECT COUNT(*) FROM job_applications WHERE user_id IS NULL) + "
        "(SELECT COUNT(*) FROM resume_history WHERE user_id IS NULL)",
    )
    assessment["orphan_records"] = _scalar_count(
        connection,
        "SELECT "
        "(SELECT COUNT(*) FROM job_applications child LEFT JOIN users parent "
        " ON parent.id = child.user_id WHERE child.user_id IS NOT NULL "
        " AND parent.id IS NULL) + "
        "(SELECT COUNT(*) FROM resume_history child LEFT JOIN users parent "
        " ON parent.id = child.user_id WHERE child.user_id IS NOT NULL "
        " AND parent.id IS NULL) + "
        "(SELECT COUNT(*) FROM job_applications child LEFT JOIN jobs parent "
        " ON parent.id = child.job_id WHERE child.job_id IS NOT NULL "
        " AND parent.id IS NULL) + "
        "(SELECT COUNT(*) FROM application_timeline child "
        " LEFT JOIN job_applications parent ON parent.id = child.application_id "
        " WHERE parent.id IS NULL) + "
        "(SELECT COUNT(*) FROM application_stage_history child "
        " LEFT JOIN job_applications parent ON parent.id = child.application_id "
        " WHERE parent.id IS NULL) + "
        "(SELECT COUNT(*) FROM application_stage_history child "
        " LEFT JOIN users parent ON parent.id = child.changed_by_user_id "
        " WHERE parent.id IS NULL)",
    )
    assessment["inconsistent_ownership"] = _scalar_count(
        connection,
        "SELECT COUNT(*) FROM application_stage_history history "
        "JOIN job_applications application "
        "ON application.id = history.application_id "
        "WHERE history.changed_by_user_id <> application.user_id",
    )
    return assessment


def _lock_integrity_tables(connection: Connection) -> None:
    connection.execute(text("SET LOCAL lock_timeout = '5s'"))
    connection.execute(
        text(
            "LOCK TABLE "
            + ", ".join(_LOCKED_TABLES)
            + " IN SHARE MODE"
        )
    )


def _assert_clean_after_lock(connection: Connection) -> None:
    assessment = preflight(connection)
    if any(assessment.values()):
        categories = ", ".join(
            name for name, count in assessment.items() if count
        )
        raise MigrationSafetyError(
            "Ownership integrity migration blocked after table locking: "
            f"{categories}"
        )


def upgrade(connection: Connection) -> None:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("Ownership integrity migration requires PostgreSQL")
    _lock_integrity_tables(connection)
    _assert_clean_after_lock(connection)

    job_fk = _foreign_key(connection, "job_applications", ("job_id",))
    if job_fk is None or not job_fk.get("name"):
        raise MigrationSafetyError("Job application job ownership constraint is missing")
    connection.execute(
        text(
            'ALTER TABLE job_applications DROP CONSTRAINT "'
            + str(job_fk["name"])
            + '"'
        )
    )
    connection.execute(
        text(
            "ALTER TABLE job_applications ADD CONSTRAINT "
            f"{_PRESERVING_JOB_FK} FOREIGN KEY (job_id) REFERENCES jobs(id) "
            "ON DELETE SET NULL"
        )
    )
    connection.execute(
        text("ALTER TABLE job_applications ALTER COLUMN user_id SET NOT NULL")
    )
    connection.execute(
        text("ALTER TABLE resume_history ALTER COLUMN user_id SET NOT NULL")
    )


def downgrade(connection: Connection) -> None:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("Ownership integrity migration requires PostgreSQL")
    _lock_integrity_tables(connection)
    preserved = _scalar_count(
        connection,
        "SELECT COUNT(*) FROM job_applications "
        "WHERE lower(source_type) = 'scraped' AND job_id IS NULL",
    )
    if preserved:
        raise MigrationSafetyError(
            "Ownership downgrade blocked because applications rely on preserved "
            "deleted-job history"
        )

    job_fk = _foreign_key(connection, "job_applications", ("job_id",))
    if (
        job_fk is None
        or not job_fk.get("name")
        or _ondelete(job_fk) != "SET NULL"
    ):
        raise MigrationSafetyError(
            "Ownership downgrade blocked by incompatible job foreign key"
        )
    connection.execute(
        text(
            'ALTER TABLE job_applications DROP CONSTRAINT "'
            + str(job_fk["name"])
            + '"'
        )
    )
    connection.execute(
        text(
            "ALTER TABLE job_applications ADD CONSTRAINT "
            f"{_LEGACY_JOB_FK} FOREIGN KEY (job_id) REFERENCES jobs(id) "
            "ON DELETE CASCADE"
        )
    )
    connection.execute(
        text("ALTER TABLE job_applications ALTER COLUMN user_id DROP NOT NULL")
    )
    connection.execute(
        text("ALTER TABLE resume_history ALTER COLUMN user_id DROP NOT NULL")
    )
