"""Add R4.1 refresh-predecessor fencing and durable abuse buckets."""

from __future__ import annotations

from sqlalchemy import Connection, inspect, text

from app.db.migrations.runner_types import MigrationSafetyError


VERSION = "20261201_02_authentication_session_security"
DESCRIPTION = "Add refresh predecessor fencing and privacy-preserving abuse buckets"

_SESSION_TABLE = "authentication_sessions"
_BUCKET_TABLE = "authentication_abuse_buckets"
_PREVIOUS_COLUMNS = {"previous_refresh_token_hash", "previous_rotated_at"}
_R41_CONSTRAINTS = {
    "ck_auth_sessions_previous_refresh_pair",
    "ck_auth_sessions_previous_refresh_hash",
    "ck_auth_sessions_refresh_hash_distinct",
}
_R41_INDEX = "uq_auth_sessions_previous_refresh_hash"
_R41_TRIGGER = "trg_auth_sessions_refresh_digest_collision"
_R41_FUNCTION = "enforce_auth_session_refresh_digest_collision"


def _empty_assessment() -> dict[str, int]:
    return {
        "missing_authentication_sessions": 0,
        "incompatible_authentication_sessions": 0,
        "conflicting_r41_schema_objects": 0,
        "invalid_current_refresh_hashes": 0,
        "orphaned_session_owners": 0,
    }


def _names(items) -> set[str]:
    return {str(item.get("name")) for item in items if item.get("name")}


def _base_session_shape_is_compatible(connection: Connection) -> bool:
    inspector = inspect(connection)
    columns = {item["name"] for item in inspector.get_columns(_SESSION_TABLE)}
    required = {
        "id",
        "user_id",
        "refresh_family_id",
        "refresh_token_hash",
        "security_version",
        "assurance_level",
        "expires_at",
        "revoked_at",
        "reuse_detected_at",
        "last_used_at",
        "created_at",
    }
    foreign_keys = inspector.get_foreign_keys(_SESSION_TABLE)
    owns_user = any(
        tuple(item.get("constrained_columns") or ()) == ("user_id",)
        and item.get("referred_table") == "users"
        and tuple(item.get("referred_columns") or ()) == ("id",)
        and str((item.get("options") or {}).get("ondelete", "")).upper() == "CASCADE"
        for item in foreign_keys
    )
    return required <= columns and owns_user


def preflight(connection: Connection) -> dict[str, int]:
    """Reject partial schemas and unsafe session history before any R4.1 DDL."""
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R4.1 session migration requires PostgreSQL")

    assessment = _empty_assessment()
    inspector = inspect(connection)
    tables = set(inspector.get_table_names())
    if _SESSION_TABLE not in tables:
        assessment["missing_authentication_sessions"] = 1
        return assessment

    columns = {item["name"] for item in inspector.get_columns(_SESSION_TABLE)}
    checks = _names(inspector.get_check_constraints(_SESSION_TABLE))
    indexes = _names(inspector.get_indexes(_SESSION_TABLE))
    trigger_or_function_exists = bool(
        connection.execute(
            text(
                """
                SELECT
                    EXISTS (
                        SELECT 1
                        FROM pg_catalog.pg_trigger AS trigger
                        JOIN pg_catalog.pg_class AS relation
                          ON relation.oid = trigger.tgrelid
                        JOIN pg_catalog.pg_namespace AS namespace
                          ON namespace.oid = relation.relnamespace
                        WHERE namespace.nspname = current_schema()
                          AND relation.relname = :table_name
                          AND trigger.tgname = :trigger_name
                          AND NOT trigger.tgisinternal
                    )
                    OR EXISTS (
                        SELECT 1
                        FROM pg_catalog.pg_proc AS procedure
                        JOIN pg_catalog.pg_namespace AS namespace
                          ON namespace.oid = procedure.pronamespace
                        WHERE namespace.nspname = current_schema()
                          AND procedure.proname = :function_name
                    )
                """
            ),
            {
                "table_name": _SESSION_TABLE,
                "trigger_name": _R41_TRIGGER,
                "function_name": _R41_FUNCTION,
            },
        ).scalar_one()
    )
    assessment["conflicting_r41_schema_objects"] = int(
        bool(_PREVIOUS_COLUMNS & columns)
        or bool(_R41_CONSTRAINTS & checks)
        or _R41_INDEX in indexes
        or _BUCKET_TABLE in tables
        or trigger_or_function_exists
    )
    assessment["incompatible_authentication_sessions"] = int(
        not _base_session_shape_is_compatible(connection)
    )
    if not _base_session_shape_is_compatible(connection):
        return assessment

    # This lock is part of preflight: session creation cannot race the safety
    # queries and DDL inside the runner's surrounding transaction.
    connection.execute(text("LOCK TABLE authentication_sessions IN SHARE ROW EXCLUSIVE MODE"))
    assessment["invalid_current_refresh_hashes"] = int(
        connection.execute(
            text(
                "SELECT COUNT(*) FROM authentication_sessions "
                "WHERE refresh_token_hash !~ '^[0-9a-f]{64}$'"
            )
        ).scalar_one()
    )
    assessment["orphaned_session_owners"] = int(
        connection.execute(
            text(
                "SELECT COUNT(*) FROM authentication_sessions AS session "
                "LEFT JOIN users ON users.id = session.user_id "
                "WHERE users.id IS NULL"
            )
        ).scalar_one()
    )
    return assessment


def upgrade(connection: Connection) -> None:
    statements = (
        "ALTER TABLE authentication_sessions ADD COLUMN previous_refresh_token_hash VARCHAR(64)",
        "ALTER TABLE authentication_sessions ADD COLUMN previous_rotated_at TIMESTAMP WITH TIME ZONE",
        """
        ALTER TABLE authentication_sessions
        ADD CONSTRAINT ck_auth_sessions_previous_refresh_pair CHECK (
            (previous_refresh_token_hash IS NULL AND previous_rotated_at IS NULL)
            OR
            (previous_refresh_token_hash IS NOT NULL AND previous_rotated_at IS NOT NULL)
        )
        """,
        """
        ALTER TABLE authentication_sessions
        ADD CONSTRAINT ck_auth_sessions_previous_refresh_hash CHECK (
            previous_refresh_token_hash IS NULL
            OR previous_refresh_token_hash ~ '^[0-9a-f]{64}$'
        )
        """,
        """
        ALTER TABLE authentication_sessions
        ADD CONSTRAINT ck_auth_sessions_refresh_hash_distinct CHECK (
            previous_refresh_token_hash IS NULL
            OR previous_refresh_token_hash <> refresh_token_hash
        )
        """,
        """
        CREATE UNIQUE INDEX uq_auth_sessions_previous_refresh_hash
        ON authentication_sessions (previous_refresh_token_hash)
        WHERE previous_refresh_token_hash IS NOT NULL
        """,
        f"""
        CREATE FUNCTION public.{_R41_FUNCTION}() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            -- Serialize the small refresh-digest namespace so two transactions
            -- cannot race a current/previous cross-column collision check.
            PERFORM pg_advisory_xact_lock(2026120102);
            IF EXISTS (
                SELECT 1
                FROM public.authentication_sessions AS existing
                WHERE existing.id <> NEW.id
                  AND (
                    existing.refresh_token_hash = NEW.refresh_token_hash
                    OR existing.previous_refresh_token_hash = NEW.refresh_token_hash
                    OR (
                        NEW.previous_refresh_token_hash IS NOT NULL
                        AND (
                            existing.refresh_token_hash = NEW.previous_refresh_token_hash
                            OR existing.previous_refresh_token_hash = NEW.previous_refresh_token_hash
                        )
                    )
                  )
            ) THEN
                RAISE EXCEPTION 'authentication session refresh digest collision'
                    USING ERRCODE = '23505';
            END IF;
            RETURN NEW;
        END;
        $$
        SET search_path = pg_catalog, public
        """,
        f"""
        CREATE TRIGGER {_R41_TRIGGER}
        BEFORE INSERT OR UPDATE OF refresh_token_hash, previous_refresh_token_hash
        ON public.authentication_sessions
        FOR EACH ROW EXECUTE FUNCTION public.{_R41_FUNCTION}()
        """,
        """
        CREATE TABLE authentication_abuse_buckets (
            id BIGSERIAL PRIMARY KEY,
            scope VARCHAR(16) NOT NULL,
            action VARCHAR(16) NOT NULL,
            identifier_digest VARCHAR(64) NOT NULL,
            window_started_at TIMESTAMP WITH TIME ZONE NOT NULL,
            window_expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
            attempt_count INTEGER NOT NULL,
            blocked_until TIMESTAMP WITH TIME ZONE,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT uq_auth_abuse_bucket_identity
                UNIQUE (scope, action, identifier_digest),
            CONSTRAINT ck_auth_abuse_bucket_scope
                CHECK (scope IN ('ACCOUNT', 'NETWORK', 'SESSION')),
            CONSTRAINT ck_auth_abuse_bucket_action
                CHECK (action IN ('LOGIN', 'RECOVERY', 'REFRESH')),
            CONSTRAINT ck_auth_abuse_bucket_scope_action CHECK (
                (action IN ('LOGIN', 'RECOVERY') AND scope IN ('ACCOUNT', 'NETWORK'))
                OR (action = 'REFRESH' AND scope IN ('SESSION', 'NETWORK'))
            ),
            CONSTRAINT ck_auth_abuse_bucket_digest
                CHECK (identifier_digest ~ '^[0-9a-f]{64}$'),
            CONSTRAINT ck_auth_abuse_bucket_attempts CHECK (attempt_count >= 1),
            CONSTRAINT ck_auth_abuse_bucket_window
                CHECK (window_expires_at > window_started_at),
            CONSTRAINT ck_auth_abuse_bucket_blocked_until CHECK (
                blocked_until IS NULL
                OR (blocked_until > window_started_at AND blocked_until <= window_expires_at)
            ),
            CONSTRAINT ck_auth_abuse_bucket_timestamps CHECK (
                updated_at >= created_at
            )
        )
        """,
        """
        CREATE INDEX ix_auth_abuse_buckets_expiration
        ON authentication_abuse_buckets (window_expires_at, id)
        """,
    )
    for statement in statements:
        connection.execute(text(statement))


def downgrade(connection: Connection) -> None:
    tables = set(inspect(connection).get_table_names())
    if _SESSION_TABLE not in tables or _BUCKET_TABLE not in tables:
        raise MigrationSafetyError("R4.1 schema is incomplete; downgrade refused")
    session_columns = {
        item["name"] for item in inspect(connection).get_columns(_SESSION_TABLE)
    }
    if not _PREVIOUS_COLUMNS <= session_columns:
        raise MigrationSafetyError("R4.1 predecessor columns are incomplete")
    if connection.execute(text("SELECT COUNT(*) FROM authentication_abuse_buckets")).scalar_one():
        raise MigrationSafetyError("Downgrade blocked because abuse buckets exist")
    if connection.execute(
        text(
            "SELECT COUNT(*) FROM authentication_sessions "
            "WHERE previous_refresh_token_hash IS NOT NULL "
            "OR previous_rotated_at IS NOT NULL"
        )
    ).scalar_one():
        raise MigrationSafetyError(
            "Downgrade blocked because predecessor refresh history exists"
        )

    statements = (
        "DROP TABLE authentication_abuse_buckets",
        f"DROP TRIGGER {_R41_TRIGGER} ON public.authentication_sessions",
        f"DROP FUNCTION public.{_R41_FUNCTION}()",
        "DROP INDEX uq_auth_sessions_previous_refresh_hash",
        "ALTER TABLE authentication_sessions DROP CONSTRAINT ck_auth_sessions_refresh_hash_distinct",
        "ALTER TABLE authentication_sessions DROP CONSTRAINT ck_auth_sessions_previous_refresh_hash",
        "ALTER TABLE authentication_sessions DROP CONSTRAINT ck_auth_sessions_previous_refresh_pair",
        "ALTER TABLE authentication_sessions DROP COLUMN previous_rotated_at",
        "ALTER TABLE authentication_sessions DROP COLUMN previous_refresh_token_hash",
    )
    for statement in statements:
        connection.execute(text(statement))
