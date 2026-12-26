"""Test-only helpers for guarded disposable database sessions and cleanup."""

from datetime import timedelta
import os

from sqlalchemy import text

from app.core.security import create_token
from app.models.user import User
from app.services.authentication_session_service import issue_session
from tests.disposable_db_guard import (
    open_disposable_session,
    require_bound_disposable_connection,
)


def create_access_token(user_id: int) -> str:
    with open_disposable_session() as db:
        user = db.query(User).filter(User.id == user_id).with_for_update().one()
        issued = issue_session(db, user)
        db.commit()
        return issued.access_token


def create_unbound_access_token(user_id: int) -> str:
    return create_token(
        user_id,
        "access",
        timedelta(minutes=5),
        session_id="missing-session",
        security_version=0,
    )


def remove_default_r13_subject_states(connection, user_ids) -> None:
    """Remove only untouched R13 subject rows before synthetic-user cleanup.

    Migration 20 deliberately keeps ``r13_privacy_subject_states`` restrictive:
    production deletion must go through the privacy workflow and may not erase
    identity evidence.  Older tests create disposable users and then delete
    them directly; once migration 20 is present their automatically-created
    ACTIVE subject row correctly blocks that teardown.  This test-only helper
    removes a row only when it is still the untouched default state and raises
    instead of bypassing any meaningful privacy evidence.  It is intentionally
    no-op on historical schemas and never changes production application code.
    """
    ids = sorted({int(value) for value in user_ids if value is not None})
    if not ids:
        return
    if getattr(connection.dialect, "name", None) != "postgresql":
        return
    if not os.environ.get("TEST_DATABASE_URL"):
        return
    # Validate the SQLAlchemy binding and server database/user before touching
    # privacy rows.  The binding carries the host-mapped 55432 endpoint; the
    # PostgreSQL server itself may report its internal 5432 port.
    require_bound_disposable_connection(connection)
    table_exists = connection.execute(
        text("SELECT to_regclass('public.r13_privacy_subject_states')")
    ).scalar_one()
    if table_exists is None:
        return
    rows = connection.execute(
        text(
            """
            SELECT subject_user_id, state, state_version, access_generation,
                   current_request_id, requested_at, completed_at
            FROM r13_privacy_subject_states
            WHERE subject_user_id = ANY(:user_ids)
            """
        ),
        {"user_ids": ids},
    ).mappings().all()
    if not rows:
        return
    non_default = [
        row for row in rows
        if row["state"] != "ACTIVE"
        or row["state_version"] != 1
        or row["access_generation"] != 0
        or row["current_request_id"] is not None
        or row["requested_at"] is not None
        or row["completed_at"] is not None
    ]
    if non_default:
        raise RuntimeError(
            "synthetic-user cleanup cannot erase non-default R13 privacy evidence; "
            "restore the guarded disposable schema instead"
        )
    connection.execute(text("ALTER TABLE r13_privacy_subject_states DISABLE TRIGGER USER"))
    try:
        connection.execute(
            text(
                "DELETE FROM r13_privacy_subject_states "
                "WHERE subject_user_id = ANY(:user_ids)"
            ),
            {"user_ids": ids},
        )
    finally:
        connection.execute(text("ALTER TABLE r13_privacy_subject_states ENABLE TRIGGER USER"))


def remove_default_r13_subject_states_by_email(connection, pattern: str) -> None:
    """Apply the guarded subject cleanup to synthetic users selected by email."""
    if getattr(connection.dialect, "name", None) != "postgresql":
        return
    if not os.environ.get("TEST_DATABASE_URL"):
        return
    # Do not issue even the user lookup until the binding, endpoint and reset
    # authority have passed the same fail-closed checks as the row cleanup.
    require_bound_disposable_connection(connection)
    ids = connection.execute(
        text("SELECT id FROM users WHERE email LIKE :pattern"),
        {"pattern": pattern},
    ).scalars().all()
    remove_default_r13_subject_states(connection, ids)
