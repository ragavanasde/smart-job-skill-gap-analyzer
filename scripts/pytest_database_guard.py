"""Read-only guard for the dedicated full-regression PostgreSQL database."""

from __future__ import annotations

import os
import re
import sys
import traceback

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


class PytestDatabaseGuardError(RuntimeError):
    pass


def validate_database_contract(raw_url: str, expected_name: str):
    """Validate routing without connecting; return the normalized SQLAlchemy URL."""
    if not re.fullmatch(r"sjsg_pytest_[a-z0-9_]+", expected_name):
        raise PytestDatabaseGuardError(
            "SJSG_PYTEST_DATABASE_NAME must identify a dedicated sjsg_pytest_* database."
        )
    url = make_url(raw_url)
    identity = (url.drivername, url.username, url.host, url.port, url.database)
    expected = (
        "postgresql+psycopg2",
        "sjsg_test",
        "127.0.0.1",
        55432,
        expected_name,
    )
    if identity != expected or url.password is not None or url.query:
        raise PytestDatabaseGuardError(
            "Pytest URL does not identify the approved passwordless isolated database."
        )
    if expected_name == "sjsg_test_db":
        raise PytestDatabaseGuardError("The browser-fixture database is forbidden for test-all.")
    return url


def main() -> int:
    raw_url = os.environ.get("SJSG_PYTEST_DATABASE_URL", "").strip()
    expected_name = os.environ.get("SJSG_PYTEST_DATABASE_NAME", "").strip()
    validate_database_contract(raw_url, expected_name)

    engine = create_engine(raw_url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            try:
                connection.exec_driver_sql("SET TRANSACTION READ ONLY")
                actual = tuple(connection.execute(text(
                    "SELECT current_database(), current_user, inet_server_port(), "
                    "current_setting('server_version_num'), "
                    "current_setting('transaction_read_only')"
                )).one())
                expected_actual = (expected_name, "sjsg_test", 5432)
                if actual[:3] != expected_actual or int(actual[3]) // 10000 != 15 or actual[4] != "on":
                    raise PytestDatabaseGuardError(
                        "Connected PostgreSQL identity is not the isolated PostgreSQL 15 pytest database."
                    )
            finally:
                transaction.rollback()
    finally:
        engine.dispose()
    print("pytest_database_guard=PASS")
    return 0


def sanitized_traceback() -> str:
    rendered = traceback.format_exc()
    for name in ("PGPASSWORD", "SJSG_PYTEST_DATABASE_URL"):
        value = os.environ.get(name, "")
        if value:
            rendered = rendered.replace(value, "[REDACTED]")
    return re.sub(
        r"(postgresql(?:\+psycopg2)?://[^:/\s]+:)[^@\s]+(@)",
        r"\1[REDACTED]\2",
        rendered,
        flags=re.IGNORECASE,
    )


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except BaseException:
        print(sanitized_traceback(), file=sys.stderr)
        raise SystemExit(1) from None
