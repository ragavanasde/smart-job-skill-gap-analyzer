"""Fail-closed access helpers for database-backed test utilities.

Production ``SessionLocal`` remains unchanged.  These helpers are only for
test support code that might otherwise be called directly outside pytest's
session-start guard.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from typing import Any

from sqlalchemy import text

from scripts.pytest_database_guard import validate_database_contract


def require_disposable_database_authority() -> str:
    """Validate disposable routing and reset authority without connecting."""

    raw_url = os.environ.get("TEST_DATABASE_URL", "").strip()
    expected_name = os.environ.get("SJSG_PYTEST_DATABASE_NAME", "sjsg_pytest_db").strip()
    if not raw_url:
        raise RuntimeError(
            "Database-backed test helper requires TEST_DATABASE_URL; connection blocked"
        )
    if not re.fullmatch(r"sjsg_pytest_[a-z0-9_]+", expected_name):
        raise RuntimeError("Database-backed test helper requires an isolated pytest database")
    try:
        validate_database_contract(raw_url, expected_name)
    except Exception as exc:
        raise RuntimeError(
            "Database-backed test helper requires the approved disposable database"
        ) from exc
    expected_reset = f"{expected_name}@127.0.0.1:55432"
    if os.environ.get("ALLOW_DISPOSABLE_DATABASE_RESET", "") != expected_reset:
        raise RuntimeError(
            "Database-backed test helper requires approved disposable reset authority"
        )
    return expected_name


def require_bound_disposable_connection(binding: Any) -> str:
    """Validate an already-bound Engine/Connection/Session before SQL runs.

    The host-mapped disposable endpoint is ``127.0.0.1:55432``.  PostgreSQL
    reports its *server-side* listening port (normally 5432), so the endpoint
    must be checked from the SQLAlchemy binding while the connected database
    and role are checked from the server.  Comparing ``inet_server_port()`` to
    the host port incorrectly rejected legitimate container-backed bindings.
    """

    expected_name = require_disposable_database_authority()
    engine = None
    if hasattr(binding, "engine"):
        engine = binding.engine
    elif hasattr(binding, "get_bind"):
        engine = binding.get_bind()
    elif hasattr(binding, "url"):
        engine = binding
    elif hasattr(binding, "bind"):
        engine = binding.bind
    bound_url = getattr(engine, "url", None)
    identity = (
        getattr(bound_url, "drivername", None),
        getattr(bound_url, "username", None),
        getattr(bound_url, "host", None),
        getattr(bound_url, "port", None),
        getattr(bound_url, "database", None),
    )
    if identity != (
        "postgresql+psycopg2",
        "sjsg_test",
        "127.0.0.1",
        55432,
        expected_name,
    ):
        raise RuntimeError(
            "Database-backed test helper is not bound to the approved disposable database"
        )
    if getattr(bound_url, "password", None) is not None or getattr(
        bound_url, "query", {}
    ):
        raise RuntimeError(
            "Database-backed test helper is not bound to the approved disposable database"
        )
    if hasattr(binding, "execute"):
        actual = tuple(
            binding.execute(text("SELECT current_database(), current_user")).one()
        )
        if actual != (expected_name, "sjsg_test"):
            raise RuntimeError(
                "Database-backed test helper is bound to an unexpected database identity"
            )
    elif hasattr(binding, "connection"):
        # A Session may already own a transaction; use its bound connection so
        # the caller's transaction remains authoritative and is never committed
        # or replaced by this guard.
        actual = tuple(
            binding.connection()
            .execute(text("SELECT current_database(), current_user"))
            .one()
        )
        if actual != (expected_name, "sjsg_test"):
            raise RuntimeError(
                "Database-backed test helper is bound to an unexpected database identity"
            )
    elif hasattr(engine, "connect"):
        with engine.connect() as connection:
            actual = tuple(
                connection.execute(
                    text("SELECT current_database(), current_user")
                ).one()
            )
        if actual != (expected_name, "sjsg_test"):
            raise RuntimeError(
                "Database-backed test helper is bound to an unexpected database identity"
            )
    else:
        raise RuntimeError(
            "Database-backed test helper requires a bound disposable connection"
        )
    return expected_name


def open_disposable_session(
    session_factory: Callable[[], Any] | None = None,
) -> Any:
    """Open a test session only after pre-connect identity checks.

    ``session_factory`` exists solely for database-independent guard tests.  A
    real factory is imported only after the environment and its bound engine
    are checked, so direct helper invocation cannot fall through to a developer
    or production database.
    """

    expected_name = require_disposable_database_authority()
    if session_factory is None:
        # Standalone catalog/worker processes do not have pytest's conftest
        # bootstrap to replace DATABASE_URL before importing app.db.database.
        # Bind the application setting explicitly, but reject an inherited
        # conflicting process value instead of silently routing around it.
        raw_url = os.environ.get("TEST_DATABASE_URL", "").strip()
        inherited_url = os.environ.get("DATABASE_URL", "").strip()
        if inherited_url and inherited_url != raw_url:
            raise RuntimeError(
                "Database-backed test helper rejected conflicting DATABASE_URL"
            )
        os.environ["DATABASE_URL"] = raw_url
        from app.db.database import SessionLocal

        session_factory = SessionLocal
    bound_engine = getattr(session_factory, "kw", {}).get("bind")
    bound_url = getattr(bound_engine, "url", None)
    identity = (
        getattr(bound_url, "drivername", None),
        getattr(bound_url, "username", None),
        getattr(bound_url, "host", None),
        getattr(bound_url, "port", None),
        getattr(bound_url, "database", None),
    )
    if identity != (
        "postgresql+psycopg2",
        "sjsg_test",
        "127.0.0.1",
        55432,
        expected_name,
    ):
        raise RuntimeError(
            "Database-backed test helper is not bound to the approved disposable database"
        )
    return session_factory()
