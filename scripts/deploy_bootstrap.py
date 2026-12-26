"""Ledger-first deployment bootstrap for the production application.

This entry point deliberately does not call SQLAlchemy ``create_all``.  A
database with any user tables must have the repository migration ledger before
an upgrade is attempted; an empty database is initialized only by the ordered
migration runner.  The module also exposes small pure validation helpers used
by the R14-A contract tests.
"""

from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import Engine, inspect, text
from sqlalchemy.orm import Session

from app.db.database import engine as application_engine
from app.db.migrations.runner import MIGRATIONS, upgrade_all
from app.db.migrations.runner_types import MigrationSafetyError


EXPECTED_VERSIONS: tuple[str, ...] = tuple(migration.VERSION for migration in MIGRATIONS)


def validate_applied_versions(applied: Iterable[str]) -> tuple[str, ...]:
    """Validate a migration ledger and return its normalized ordered values.

    Extra revisions, gaps and duplicate rows are rejected.  The database
    primary key normally prevents duplicates, but accepting an iterable here
    keeps the invariant explicit for offline contract tests.
    """

    values = tuple(applied)
    if len(values) != len(set(values)):
        raise MigrationSafetyError("Migration ledger contains duplicate revisions")
    unknown = sorted(set(values) - set(EXPECTED_VERSIONS))
    if unknown:
        raise MigrationSafetyError("Migration ledger contains unexpected revisions")
    positions = [EXPECTED_VERSIONS.index(value) for value in values]
    if positions != sorted(positions):
        raise MigrationSafetyError("Migration ledger revisions are out of order")
    expected_prefix = EXPECTED_VERSIONS[: len(values)]
    if values != expected_prefix:
        raise MigrationSafetyError("Migration ledger contains a missing predecessor")
    return values


def inspect_ledger(connection) -> tuple[str, ...]:
    """Read and validate the ledger without exposing database identity."""

    names = set(inspect(connection).get_table_names())
    if "schema_migrations" not in names:
        user_tables = sorted(name for name in names if not name.startswith("pg_"))
        if user_tables:
            raise MigrationSafetyError(
                "Migration ledger is missing from a populated database; refusing bootstrap"
            )
        return ()
    rows = connection.execute(
        text("SELECT version FROM schema_migrations ORDER BY version")
    ).scalars()
    applied = validate_applied_versions(rows)
    user_tables = sorted(
        name for name in names if name not in {"schema_migrations"} and not name.startswith("pg_")
    )
    if not applied and user_tables:
        raise MigrationSafetyError(
            "Populated database has an empty migration ledger; refusing bootstrap"
        )
    return applied


def bootstrap(engine: Engine = application_engine) -> tuple[str, ...]:
    """Apply only ordered migrations and verify the exact current ledger."""

    with engine.connect() as connection:
        inspect_ledger(connection)
    upgrade_all(engine)
    # Reference content remains an idempotent post-migration seed.  It runs
    # only after the ledger is current, so R11 review/quarantine columns and
    # their constraints are always the active schema boundary.
    from app.models.content_seed import seed_content

    with Session(engine) as session:
        seed_content(session)
    with engine.connect() as connection:
        applied = inspect_ledger(connection)
    if applied != EXPECTED_VERSIONS:
        raise MigrationSafetyError("Deployment bootstrap did not reach the expected migration ledger")
    return applied


def main() -> int:
    applied = bootstrap()
    print(f"deployment_bootstrap=PASS migration_count={len(applied)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
