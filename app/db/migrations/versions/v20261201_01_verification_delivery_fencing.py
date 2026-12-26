"""Add the Phase 03-B3.2 verification-delivery lifecycle and fencing schema."""

from __future__ import annotations

import re

from sqlalchemy import Connection, inspect, text

from app.db.migrations.runner_types import MigrationSafetyError


VERSION = "20261201_01_verification_delivery_fencing"
DESCRIPTION = "Add verification delivery lifecycle states, lease ownership, and fencing"

_TABLE = "verification_delivery_intents"
_LEGACY_STATES = {"PENDING", "SENDING", "SENT", "RETRY", "FAILED", "CANCELLED"}
_APPROVED_STATES = {
    "PENDING",
    "LEASED",
    "RETRY_WAIT",
    "SENT",
    "FAILED_REVIEW",
    "CANCELLED",
}
_LEGACY_COLUMNS = {
    "id",
    "challenge_id",
    "deduplication_key",
    "status",
    "attempt_count",
    "lease_expires_at",
    "next_attempt_at",
    "protected_payload",
    "payload_key_version",
    "sanitized_failure_class",
    "sent_at",
    "created_at",
    "updated_at",
}
_B32_COLUMNS = _LEGACY_COLUMNS | {"lease_owner", "lease_generation"}
_LEGACY_CHECKS = {
    "ck_verification_delivery_status",
    "ck_verification_delivery_attempts",
    "ck_verification_delivery_payload_key",
}
_B32_CHECKS = _LEGACY_CHECKS | {
    "ck_verification_delivery_lease_generation",
    "ck_verification_delivery_lease_state",
    "ck_verification_delivery_lifecycle",
    "ck_verification_delivery_deduplication_key",
}
_B32_INDEXES = {
    "ix_verification_delivery_claim",
    "ix_verification_delivery_lease_expiry",
}


def _empty_assessment() -> dict[str, int]:
    return {
        "missing_delivery_table": 0,
        "incompatible_delivery_schema": 0,
        "conflicting_b32_schema_objects": 0,
        "unknown_status_rows": 0,
        "legacy_sending_rows": 0,
        "negative_attempt_rows": 0,
        "invalid_payload_key_rows": 0,
        "protected_payload_rows": 0,
        "unsafe_lifecycle_rows": 0,
        "orphaned_challenge_rows": 0,
    }


def _status_check_has_states(checks: dict[str, str], states: set[str]) -> bool:
    sql = str(checks.get("ck_verification_delivery_status") or "")
    found = {value.upper() for value in re.findall(r"'([^']+)'", sql)}
    return found == states


def _index_columns(inspector, table_name: str) -> dict[str, tuple[str, ...]]:
    return {
        str(item.get("name")): tuple(item.get("column_names") or ())
        for item in inspector.get_indexes(table_name)
    }


def _has_challenge_ownership_fk(inspector) -> bool:
    return any(
        tuple(item.get("constrained_columns") or ()) == ("challenge_id",)
        and item.get("referred_table") == "verification_challenges"
        and tuple(item.get("referred_columns") or ()) == ("id",)
        and str((item.get("options") or {}).get("ondelete", "")).upper()
        == "CASCADE"
        for item in inspector.get_foreign_keys(_TABLE)
    )


def _has_expected_uniques(inspector) -> bool:
    uniques = {
        str(item.get("name")): tuple(item.get("column_names") or ())
        for item in inspector.get_unique_constraints(_TABLE)
    }
    return (
        uniques.get("uq_verification_delivery_challenge") == ("challenge_id",)
        and uniques.get("verification_delivery_intents_deduplication_key_key")
        == ("deduplication_key",)
    )


def _legacy_shape_is_exact(connection: Connection) -> bool:
    inspector = inspect(connection)
    if _TABLE not in inspector.get_table_names():
        return False
    columns = {item["name"] for item in inspector.get_columns(_TABLE)}
    checks = {
        str(item.get("name")): str(item.get("sqltext") or "")
        for item in inspector.get_check_constraints(_TABLE)
    }
    indexes = _index_columns(inspector, _TABLE)
    return (
        columns == _LEGACY_COLUMNS
        and _LEGACY_CHECKS <= checks.keys()
        and _status_check_has_states(checks, _LEGACY_STATES)
        and indexes.get("ix_verification_delivery_status_next")
        == ("status", "next_attempt_at")
        and not (_B32_INDEXES & indexes.keys())
        and _has_challenge_ownership_fk(inspector)
        and _has_expected_uniques(inspector)
    )


def _b32_shape_is_exact(connection: Connection) -> bool:
    inspector = inspect(connection)
    if _TABLE not in inspector.get_table_names():
        return False
    columns = {item["name"] for item in inspector.get_columns(_TABLE)}
    checks = {
        str(item.get("name")): str(item.get("sqltext") or "")
        for item in inspector.get_check_constraints(_TABLE)
    }
    indexes = _index_columns(inspector, _TABLE)
    return (
        columns == _B32_COLUMNS
        and _B32_CHECKS <= checks.keys()
        and _status_check_has_states(checks, _APPROVED_STATES)
        and indexes.get("ix_verification_delivery_status_next")
        == ("status", "next_attempt_at")
        and indexes.get("ix_verification_delivery_claim")
        == ("status", "next_attempt_at", "id")
        and indexes.get("ix_verification_delivery_lease_expiry")
        == ("lease_expires_at", "id")
        and _has_challenge_ownership_fk(inspector)
        and _has_expected_uniques(inspector)
    )


def preflight(connection: Connection) -> dict[str, int]:
    """Block ambiguous delivery history before any B3.2 DDL or mapping."""
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("Verification delivery migration requires PostgreSQL")

    assessment = _empty_assessment()
    inspector = inspect(connection)
    if _TABLE not in inspector.get_table_names():
        assessment["missing_delivery_table"] = 1
        return assessment

    columns = {item["name"] for item in inspector.get_columns(_TABLE)}
    indexes = _index_columns(inspector, _TABLE)
    checks = {
        str(item.get("name")): str(item.get("sqltext") or "")
        for item in inspector.get_check_constraints(_TABLE)
    }
    assessment["conflicting_b32_schema_objects"] = int(
        bool({"lease_owner", "lease_generation"} & columns)
        or bool(_B32_INDEXES & indexes.keys())
        or bool((_B32_CHECKS - _LEGACY_CHECKS) & checks.keys())
    )
    assessment["incompatible_delivery_schema"] = int(
        not _legacy_shape_is_exact(connection)
    )

    if not _LEGACY_COLUMNS <= columns:
        return assessment

    connection.execute(text(f'LOCK TABLE "{_TABLE}" IN SHARE ROW EXCLUSIVE MODE'))
    assessment["unknown_status_rows"] = int(
        connection.execute(
            text(
                "SELECT COUNT(*) FROM verification_delivery_intents "
                "WHERE status NOT IN ('PENDING', 'SENDING', 'SENT', 'RETRY', "
                "'FAILED', 'CANCELLED')"
            )
        ).scalar_one()
    )
    assessment["legacy_sending_rows"] = int(
        connection.execute(
            text(
                "SELECT COUNT(*) FROM verification_delivery_intents "
                "WHERE status = 'SENDING'"
            )
        ).scalar_one()
    )
    assessment["negative_attempt_rows"] = int(
        connection.execute(
            text(
                "SELECT COUNT(*) FROM verification_delivery_intents "
                "WHERE attempt_count < 0"
            )
        ).scalar_one()
    )
    assessment["invalid_payload_key_rows"] = int(
        connection.execute(
            text(
                """
                SELECT COUNT(*) FROM verification_delivery_intents
                WHERE (protected_payload IS NULL) <> (payload_key_version IS NULL)
                   OR payload_key_version <= 0
                """
            )
        ).scalar_one()
    )
    assessment["protected_payload_rows"] = int(
        connection.execute(
            text(
                "SELECT COUNT(*) FROM verification_delivery_intents "
                "WHERE protected_payload IS NOT NULL"
            )
        ).scalar_one()
    )
    assessment["unsafe_lifecycle_rows"] = int(
        connection.execute(
            text(
                """
                SELECT COUNT(*) FROM verification_delivery_intents
                WHERE status IN ('PENDING', 'RETRY')
                   OR lease_expires_at IS NOT NULL
                   OR btrim(deduplication_key) = ''
                   OR (status = 'SENT' AND (sent_at IS NULL OR next_attempt_at IS NOT NULL))
                   OR (status IN ('FAILED', 'CANCELLED')
                       AND (sent_at IS NOT NULL OR next_attempt_at IS NOT NULL))
                """
            )
        ).scalar_one()
    )
    assessment["orphaned_challenge_rows"] = int(
        connection.execute(
            text(
                """
                SELECT COUNT(*)
                FROM verification_delivery_intents AS intent
                LEFT JOIN verification_challenges AS challenge
                  ON challenge.id = intent.challenge_id
                WHERE challenge.id IS NULL
                """
            )
        ).scalar_one()
    )
    return assessment


def upgrade(connection: Connection) -> None:
    connection.execute(
        text(
            "ALTER TABLE verification_delivery_intents "
            "ADD COLUMN lease_owner VARCHAR(100)"
        )
    )
    connection.execute(
        text(
            "ALTER TABLE verification_delivery_intents "
            "ADD COLUMN lease_generation BIGINT NOT NULL DEFAULT 0"
        )
    )
    connection.execute(
        text(
            "ALTER TABLE verification_delivery_intents "
            "DROP CONSTRAINT ck_verification_delivery_status"
        )
    )
    connection.execute(
        text(
            "UPDATE verification_delivery_intents "
            "SET status = CASE status "
            "WHEN 'RETRY' THEN 'RETRY_WAIT' "
            "WHEN 'FAILED' THEN 'FAILED_REVIEW' "
            "ELSE status END"
        )
    )
    statements = (
        """
        ALTER TABLE verification_delivery_intents
        ADD CONSTRAINT ck_verification_delivery_status
        CHECK (status IN ('PENDING', 'LEASED', 'RETRY_WAIT', 'SENT',
                          'FAILED_REVIEW', 'CANCELLED'))
        """,
        """
        ALTER TABLE verification_delivery_intents
        ADD CONSTRAINT ck_verification_delivery_lease_generation
        CHECK (lease_generation >= 0)
        """,
        """
        ALTER TABLE verification_delivery_intents
        ADD CONSTRAINT ck_verification_delivery_lease_state CHECK (
            (status = 'LEASED'
             AND lease_owner IS NOT NULL
             AND btrim(lease_owner) <> ''
             AND lease_generation > 0
             AND lease_expires_at IS NOT NULL)
            OR
            (status <> 'LEASED'
             AND lease_owner IS NULL
             AND lease_expires_at IS NULL)
        )
        """,
        """
        ALTER TABLE verification_delivery_intents
        ADD CONSTRAINT ck_verification_delivery_lifecycle CHECK (
            (status = 'PENDING'
             AND attempt_count = 0
             AND lease_generation = 0
             AND protected_payload IS NOT NULL
             AND payload_key_version > 0
             AND next_attempt_at IS NOT NULL
             AND sent_at IS NULL)
            OR
            (status = 'LEASED'
             AND attempt_count > 0
             AND protected_payload IS NOT NULL
             AND payload_key_version > 0
             AND next_attempt_at IS NULL
             AND sent_at IS NULL)
            OR
            (status = 'RETRY_WAIT'
             AND attempt_count > 0
             AND lease_generation > 0
             AND protected_payload IS NOT NULL
             AND payload_key_version > 0
             AND next_attempt_at IS NOT NULL
             AND sent_at IS NULL)
            OR
            (status = 'SENT'
             AND protected_payload IS NULL
             AND payload_key_version IS NULL
             AND next_attempt_at IS NULL
             AND sent_at IS NOT NULL)
            OR
            (status IN ('FAILED_REVIEW', 'CANCELLED')
             AND protected_payload IS NULL
             AND payload_key_version IS NULL
             AND next_attempt_at IS NULL
             AND sent_at IS NULL)
        )
        """,
        """
        ALTER TABLE verification_delivery_intents
        ADD CONSTRAINT ck_verification_delivery_deduplication_key
        CHECK (btrim(deduplication_key) <> '')
        """,
        """
        CREATE INDEX ix_verification_delivery_claim
        ON verification_delivery_intents (status, next_attempt_at, id)
        """,
        """
        CREATE INDEX ix_verification_delivery_lease_expiry
        ON verification_delivery_intents (lease_expires_at, id)
        WHERE status = 'LEASED'
        """,
    )
    for statement in statements:
        connection.execute(text(statement))


def downgrade(connection: Connection) -> None:
    if _TABLE not in inspect(connection).get_table_names():
        raise MigrationSafetyError("Verification delivery table is missing")
    if not _b32_shape_is_exact(connection):
        raise MigrationSafetyError("Verification delivery schema does not match B3.2")
    if connection.execute(text(f'SELECT COUNT(*) FROM "{_TABLE}"')).scalar_one():
        raise MigrationSafetyError(
            "Downgrade blocked because verification delivery intents exist"
        )

    statements = (
        "DROP INDEX ix_verification_delivery_lease_expiry",
        "DROP INDEX ix_verification_delivery_claim",
        "ALTER TABLE verification_delivery_intents DROP CONSTRAINT ck_verification_delivery_deduplication_key",
        "ALTER TABLE verification_delivery_intents DROP CONSTRAINT ck_verification_delivery_lifecycle",
        "ALTER TABLE verification_delivery_intents DROP CONSTRAINT ck_verification_delivery_lease_state",
        "ALTER TABLE verification_delivery_intents DROP CONSTRAINT ck_verification_delivery_lease_generation",
        "ALTER TABLE verification_delivery_intents DROP CONSTRAINT ck_verification_delivery_status",
        "ALTER TABLE verification_delivery_intents DROP COLUMN lease_generation",
        "ALTER TABLE verification_delivery_intents DROP COLUMN lease_owner",
        """
        ALTER TABLE verification_delivery_intents
        ADD CONSTRAINT ck_verification_delivery_status
        CHECK (status IN ('PENDING', 'SENDING', 'SENT', 'RETRY', 'FAILED', 'CANCELLED'))
        """,
    )
    for statement in statements:
        connection.execute(text(statement))
