"""Enforce application, active-target, and company-role integrity."""

from __future__ import annotations

from sqlalchemy import Connection, inspect, text

from app.db.migrations.runner_types import MigrationSafetyError


VERSION = "20261205_01_application_target_role_integrity"
DESCRIPTION = "Enforce application, target, and company-role integrity"

_CHILD_TABLES = (
    "assessment_attempts",
    "job_applications",
    "mock_interviews",
    "user_targets",
)
_REQUIRED_COLUMNS = {
    "company_roles": {"id", "company_id"},
    "assessment_attempts": {"id", "company_id", "company_role_id"},
    "job_applications": {
        "id",
        "user_id",
        "job_id",
        "source_type",
        "company_id",
        "company_role_id",
    },
    "mock_interviews": {"id", "company_id", "company_role_id"},
    "user_targets": {
        "id",
        "user_id",
        "is_active",
        "company_id",
        "company_role_id",
    },
}
_ROLE_PAIR_UNIQUE = "uq_company_roles_id_company"
_SCRAPED_APPLICATION_UNIQUE = "uq_job_applications_scraped_identity"
_ACTIVE_TARGET_UNIQUE = "uq_user_targets_one_active"


def _empty_assessment() -> dict[str, int]:
    return {
        "incompatible_schema": 0,
        "duplicate_scraped_applications": 0,
        "multiple_active_targets": 0,
        "inconsistent_company_role_references": 0,
    }


def _foreign_keys(connection: Connection, table_name: str) -> list[dict]:
    return inspect(connection).get_foreign_keys(table_name)


def _foreign_key(
    connection: Connection,
    table_name: str,
    columns: tuple[str, ...],
) -> dict | None:
    matches = [
        item
        for item in _foreign_keys(connection, table_name)
        if tuple(item.get("constrained_columns") or ()) == columns
    ]
    return matches[0] if len(matches) == 1 else None


def _ondelete(foreign_key: dict | None) -> str:
    if foreign_key is None:
        return ""
    return str((foreign_key.get("options") or {}).get("ondelete", "")).upper()


def _constraint_definition(
    connection: Connection,
    table_name: str,
    constraint_name: str,
) -> str:
    return str(
        connection.execute(
            text(
                "SELECT pg_get_constraintdef(constraint_record.oid) "
                "FROM pg_constraint constraint_record "
                "JOIN pg_class table_record "
                "ON table_record.oid = constraint_record.conrelid "
                "JOIN pg_namespace namespace_record "
                "ON namespace_record.oid = table_record.relnamespace "
                "WHERE namespace_record.nspname = current_schema() "
                "AND table_record.relname = :table_name "
                "AND constraint_record.conname = :constraint_name"
            ),
            {
                "table_name": table_name,
                "constraint_name": constraint_name,
            },
        ).scalar_one_or_none()
        or ""
    )


def _index(
    connection: Connection,
    table_name: str,
    index_name: str,
) -> dict | None:
    matches = [
        item
        for item in inspect(connection).get_indexes(table_name)
        if item.get("name") == index_name
    ]
    return matches[0] if len(matches) == 1 else None


def _index_predicate(index: dict | None) -> str:
    if index is None:
        return ""
    return " ".join(
        str((index.get("dialect_options") or {}).get("postgresql_where", ""))
        .lower()
        .replace("(", " ")
        .replace(")", " ")
        .split()
    )


def _quote(connection: Connection, identifier: str) -> str:
    return connection.dialect.identifier_preparer.quote(identifier)


def _required_shape_available(connection: Connection) -> bool:
    inspector = inspect(connection)
    tables = set(inspector.get_table_names())
    return all(
        table_name in tables
        and columns
        <= {item["name"] for item in inspector.get_columns(table_name)}
        for table_name, columns in _REQUIRED_COLUMNS.items()
    )


def _count_incompatible_schema(connection: Connection) -> int:
    if not _required_shape_available(connection):
        inspector = inspect(connection)
        tables = set(inspector.get_table_names())
        return sum(
            1
            for table_name, columns in _REQUIRED_COLUMNS.items()
            if table_name not in tables
            or not columns
            <= {item["name"] for item in inspector.get_columns(table_name)}
        )

    count = 0
    for table_name in _CHILD_TABLES:
        company_fk = _foreign_key(connection, table_name, ("company_id",))
        role_fk = _foreign_key(connection, table_name, ("company_role_id",))
        count += int(
            company_fk is None
            or company_fk.get("referred_table") != "companies"
            or tuple(company_fk.get("referred_columns") or ()) != ("id",)
            or _ondelete(company_fk) != "SET NULL"
        )
        count += int(
            role_fk is None
            or role_fk.get("referred_table") != "company_roles"
            or tuple(role_fk.get("referred_columns") or ()) != ("id",)
            or _ondelete(role_fk) != "SET NULL"
        )
        count += int(
            f"ck_{table_name}_role_requires_company"
            in {
                item["name"]
                for item in inspect(connection).get_check_constraints(table_name)
            }
        )
        count += int(
            f"fk_{table_name}_company_role_pair"
            in {
                item["name"]
                for item in _foreign_keys(connection, table_name)
            }
        )
    role_company_fk = _foreign_key(connection, "company_roles", ("company_id",))
    count += int(
        role_company_fk is None
        or role_company_fk.get("referred_table") != "companies"
        or tuple(role_company_fk.get("referred_columns") or ()) != ("id",)
        or _ondelete(role_company_fk) != "CASCADE"
    )
    count += int(
        _ROLE_PAIR_UNIQUE
        in {
            item["name"]
            for item in inspect(connection).get_unique_constraints("company_roles")
        }
    )
    count += int(
        _SCRAPED_APPLICATION_UNIQUE
        in {
            item["name"]
            for item in inspect(connection).get_indexes("job_applications")
        }
    )
    count += int(
        _ACTIVE_TARGET_UNIQUE
        in {
            item["name"]
            for item in inspect(connection).get_indexes("user_targets")
        }
    )
    return count


def _scalar_count(connection: Connection, statement: str) -> int:
    return int(connection.execute(text(statement)).scalar_one())


def preflight(connection: Connection) -> dict[str, int]:
    """Return read-only blocking counts without repairing historical rows."""
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R6.3 integrity migration requires PostgreSQL")
    assessment = _empty_assessment()
    assessment["incompatible_schema"] = _count_incompatible_schema(connection)
    if not _required_shape_available(connection):
        return assessment

    assessment["duplicate_scraped_applications"] = _scalar_count(
        connection,
        "SELECT COUNT(*) FROM ("
        "SELECT user_id, job_id FROM job_applications "
        "WHERE lower(source_type) = 'scraped' AND job_id IS NOT NULL "
        "GROUP BY user_id, job_id HAVING COUNT(*) > 1"
        ") duplicates",
    )
    assessment["multiple_active_targets"] = _scalar_count(
        connection,
        "SELECT COUNT(*) FROM ("
        "SELECT user_id FROM user_targets WHERE is_active IS TRUE "
        "GROUP BY user_id HAVING COUNT(*) > 1"
        ") duplicates",
    )
    assessment["inconsistent_company_role_references"] = _scalar_count(
        connection,
        "SELECT "
        + " + ".join(
            "(SELECT COUNT(*) FROM "
            f"{table_name} child LEFT JOIN company_roles role "
            "ON role.id = child.company_role_id "
            "AND role.company_id = child.company_id "
            "WHERE child.company_role_id IS NOT NULL "
            "AND role.id IS NULL)"
            for table_name in _CHILD_TABLES
        ),
    )
    return assessment


def _lock_integrity_tables(connection: Connection) -> None:
    connection.execute(text("SET LOCAL lock_timeout = '5s'"))
    connection.execute(
        text(
            "LOCK TABLE "
            + ", ".join((*_CHILD_TABLES, "company_roles"))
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
            "R6.3 integrity migration blocked after table locking: "
            f"{categories}"
        )


def upgrade(connection: Connection) -> None:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R6.3 integrity migration requires PostgreSQL")
    _lock_integrity_tables(connection)
    _assert_clean_after_lock(connection)

    connection.execute(
        text(
            "ALTER TABLE company_roles ADD CONSTRAINT "
            f"{_ROLE_PAIR_UNIQUE} UNIQUE (id, company_id)"
        )
    )
    for table_name in _CHILD_TABLES:
        role_fk = _foreign_key(connection, table_name, ("company_role_id",))
        if role_fk is None or not role_fk.get("name"):
            raise MigrationSafetyError(
                f"R6.3 role constraint missing for {table_name}"
            )
        connection.execute(
            text(
                f"ALTER TABLE {table_name} DROP CONSTRAINT "
                + _quote(connection, str(role_fk["name"]))
            )
        )
        connection.execute(
            text(
                f"ALTER TABLE {table_name} ADD CONSTRAINT "
                f"ck_{table_name}_role_requires_company CHECK "
                "(company_role_id IS NULL OR company_id IS NOT NULL)"
            )
        )
        connection.execute(
            text(
                f"ALTER TABLE {table_name} ADD CONSTRAINT "
                f"fk_{table_name}_company_role_pair FOREIGN KEY "
                "(company_role_id, company_id) REFERENCES "
                "company_roles(id, company_id) "
                "ON DELETE SET NULL (company_role_id)"
            )
        )

    connection.execute(
        text(
            f"CREATE UNIQUE INDEX {_SCRAPED_APPLICATION_UNIQUE} "
            "ON job_applications (user_id, job_id) "
            "WHERE lower(source_type) = 'scraped' AND job_id IS NOT NULL"
        )
    )
    connection.execute(
        text(
            f"CREATE UNIQUE INDEX {_ACTIVE_TARGET_UNIQUE} "
            "ON user_targets (user_id) WHERE is_active IS TRUE"
        )
    )


def downgrade(connection: Connection) -> None:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R6.3 integrity migration requires PostgreSQL")
    _lock_integrity_tables(connection)

    application_index = _index(
        connection,
        "job_applications",
        _SCRAPED_APPLICATION_UNIQUE,
    )
    target_index = _index(connection, "user_targets", _ACTIVE_TARGET_UNIQUE)
    application_predicate = _index_predicate(application_index)
    target_predicate = _index_predicate(target_index)
    if (
        application_index is None
        or application_index.get("unique") is not True
        or tuple(application_index.get("column_names") or ())
        != ("user_id", "job_id")
        or "lower" not in application_predicate
        or "source_type" not in application_predicate
        or "scraped" not in application_predicate
        or "job_id is not null" not in application_predicate
        or target_index is None
        or target_index.get("unique") is not True
        or tuple(target_index.get("column_names") or ()) != ("user_id",)
        or "is_active is true" not in target_predicate
    ):
        raise MigrationSafetyError(
            "R6.3 downgrade blocked by missing or incompatible uniqueness"
        )
    role_identity = next(
        (
            item
            for item in inspect(connection).get_unique_constraints("company_roles")
            if item.get("name") == _ROLE_PAIR_UNIQUE
        ),
        None,
    )
    if role_identity is None or tuple(role_identity.get("column_names") or ()) != (
        "id",
        "company_id",
    ):
        raise MigrationSafetyError("R6.3 downgrade blocked by missing role identity")

    for table_name in _CHILD_TABLES:
        pair_fk = _foreign_key(
            connection,
            table_name,
            ("company_role_id", "company_id"),
        )
        if (
            pair_fk is None
            or not pair_fk.get("name")
            or pair_fk.get("referred_table") != "company_roles"
            or tuple(pair_fk.get("referred_columns") or ())
            != ("id", "company_id")
            or not _ondelete(pair_fk).startswith("SET NULL")
            or "ON DELETE SET NULL (company_role_id)"
            not in _constraint_definition(
                connection,
                table_name,
                str(pair_fk.get("name") or ""),
            )
        ):
            raise MigrationSafetyError(
                f"R6.3 downgrade blocked by incompatible {table_name} role pair"
            )
        check = next(
            (
                item
                for item in inspect(connection).get_check_constraints(table_name)
                if item.get("name")
                == f"ck_{table_name}_role_requires_company"
            ),
            None,
        )
        check_sql = " ".join(
            str((check or {}).get("sqltext", ""))
            .lower()
            .replace("(", " ")
            .replace(")", " ")
            .split()
        )
        if (
            check is None
            or "company_role_id is null" not in check_sql
            or "company_id is not null" not in check_sql
        ):
            raise MigrationSafetyError(
                f"R6.3 downgrade blocked by missing {table_name} role check"
            )

    connection.execute(text(f"DROP INDEX {_ACTIVE_TARGET_UNIQUE}"))
    connection.execute(text(f"DROP INDEX {_SCRAPED_APPLICATION_UNIQUE}"))
    for table_name in _CHILD_TABLES:
        pair_fk = _foreign_key(
            connection,
            table_name,
            ("company_role_id", "company_id"),
        )
        connection.execute(
            text(
                f"ALTER TABLE {table_name} DROP CONSTRAINT "
                + _quote(connection, str(pair_fk["name"]))
            )
        )
        connection.execute(
            text(
                f"ALTER TABLE {table_name} DROP CONSTRAINT "
                f"ck_{table_name}_role_requires_company"
            )
        )
        connection.execute(
            text(
                f"ALTER TABLE {table_name} ADD CONSTRAINT "
                f"fk_{table_name}_company_role FOREIGN KEY (company_role_id) "
                "REFERENCES company_roles(id) ON DELETE SET NULL"
            )
        )
    connection.execute(
        text(
            "ALTER TABLE company_roles DROP CONSTRAINT "
            f"{_ROLE_PAIR_UNIQUE}"
        )
    )
