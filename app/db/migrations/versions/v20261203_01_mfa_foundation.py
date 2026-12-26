"""Add the R5.1 MFA lifecycle, replay, and challenge foundation."""

from __future__ import annotations

from sqlalchemy import Connection, inspect, text

from app.db.migrations.runner_types import MigrationSafetyError


VERSION = "20261203_01_mfa_foundation"
DESCRIPTION = "Add constrained MFA factors, recovery codes, and authentication challenges"

_FACTOR_TABLE = "mfa_factors"
_RECOVERY_TABLE = "mfa_recovery_codes"
_SESSION_TABLE = "authentication_sessions"
_BUCKET_TABLE = "authentication_abuse_buckets"
_CHALLENGE_TABLE = "mfa_authentication_challenges"


def _names(items) -> set[str]:
    return {str(item.get("name")) for item in items if item.get("name")}


def _empty_assessment() -> dict[str, int]:
    return {
        "missing_identity_structures": 0,
        "incompatible_identity_structures": 0,
        "conflicting_mfa_foundation_objects": 0,
        "historical_mfa_records_require_review": 0,
        "historical_mfa_sessions_require_review": 0,
    }


def _base_shape_is_compatible(connection: Connection) -> bool:
    inspector = inspect(connection)
    factor_columns = {item["name"] for item in inspector.get_columns(_FACTOR_TABLE)}
    recovery_columns = {
        item["name"] for item in inspector.get_columns(_RECOVERY_TABLE)
    }
    session_columns = {
        item["name"] for item in inspector.get_columns(_SESSION_TABLE)
    }
    bucket_columns = {item["name"] for item in inspector.get_columns(_BUCKET_TABLE)}
    return (
        {
            "id",
            "user_id",
            "factor_type",
            "protected_secret",
            "secret_key_version",
            "confirmed_at",
            "disabled_at",
            "created_at",
        }
        <= factor_columns
        and {"id", "user_id", "factor_id", "code_hash", "used_at", "created_at"}
        <= recovery_columns
        and {"id", "user_id", "assurance_level", "created_at"} <= session_columns
        and {"scope", "action", "identifier_digest"} <= bucket_columns
    )


def preflight(connection: Connection) -> dict[str, int]:
    """Fail closed on partial schemas and unreviewed historical MFA state."""
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R5.1 MFA migration requires PostgreSQL")

    assessment = _empty_assessment()
    inspector = inspect(connection)
    tables = set(inspector.get_table_names())
    required = {_FACTOR_TABLE, _RECOVERY_TABLE, _SESSION_TABLE, _BUCKET_TABLE}
    if not required <= tables:
        assessment["missing_identity_structures"] = len(required - tables)
        return assessment

    factor_columns = {item["name"] for item in inspector.get_columns(_FACTOR_TABLE)}
    recovery_indexes = _names(inspector.get_indexes(_RECOVERY_TABLE))
    session_columns = {
        item["name"] for item in inspector.get_columns(_SESSION_TABLE)
    }
    factor_indexes = _names(inspector.get_indexes(_FACTOR_TABLE))
    assessment["conflicting_mfa_foundation_objects"] = int(
        _CHALLENGE_TABLE in tables
        or bool(
            {"enrollment_expires_at", "last_accepted_timestep"} & factor_columns
        )
        or "mfa_verified_at" in session_columns
        or "uq_mfa_factors_active_user" in factor_indexes
        or "ix_mfa_recovery_codes_factor_id" in recovery_indexes
    )
    assessment["incompatible_identity_structures"] = int(
        not _base_shape_is_compatible(connection)
    )
    if assessment["incompatible_identity_structures"]:
        return assessment

    # Prevent enrollment, recovery-code, session, and counter writers from
    # racing the safety assessment and the surrounding transactional DDL.
    for table_name in (
        _FACTOR_TABLE,
        _RECOVERY_TABLE,
        _SESSION_TABLE,
        _BUCKET_TABLE,
    ):
        connection.execute(
            text(f'LOCK TABLE "{table_name}" IN SHARE ROW EXCLUSIVE MODE')
        )

    assessment["historical_mfa_records_require_review"] = int(
        connection.execute(
            text(
                "SELECT (SELECT COUNT(*) FROM mfa_factors) + "
                "(SELECT COUNT(*) FROM mfa_recovery_codes)"
            )
        ).scalar_one()
    )
    assessment["historical_mfa_sessions_require_review"] = int(
        connection.execute(
            text(
                "SELECT COUNT(*) FROM authentication_sessions "
                "WHERE assurance_level = 'MFA'"
            )
        ).scalar_one()
    )
    return assessment


def upgrade(connection: Connection) -> None:
    statements = (
        "ALTER TABLE mfa_factors ALTER COLUMN protected_secret DROP NOT NULL",
        "ALTER TABLE mfa_factors ALTER COLUMN secret_key_version DROP NOT NULL",
        "ALTER TABLE mfa_factors ADD COLUMN enrollment_expires_at TIMESTAMP WITH TIME ZONE",
        "ALTER TABLE mfa_factors ADD COLUMN last_accepted_timestep BIGINT",
        """
        ALTER TABLE mfa_factors
        ADD CONSTRAINT ck_mfa_factor_secret_pair CHECK (
            (protected_secret IS NULL AND secret_key_version IS NULL)
            OR (protected_secret IS NOT NULL AND secret_key_version IS NOT NULL
                AND secret_key_version > 0)
        )
        """,
        """
        ALTER TABLE mfa_factors
        ADD CONSTRAINT ck_mfa_factor_lifecycle CHECK (
            (confirmed_at IS NULL AND disabled_at IS NULL
             AND enrollment_expires_at IS NOT NULL
             AND protected_secret IS NOT NULL AND secret_key_version IS NOT NULL)
            OR
            (confirmed_at IS NOT NULL AND enrollment_expires_at IS NULL
             AND (
                (disabled_at IS NULL AND protected_secret IS NOT NULL
                 AND secret_key_version IS NOT NULL)
                OR
                (disabled_at IS NOT NULL AND protected_secret IS NULL
                 AND secret_key_version IS NULL)
             ))
        )
        """,
        """
        ALTER TABLE mfa_factors
        ADD CONSTRAINT ck_mfa_factor_timestamps CHECK (
            (enrollment_expires_at IS NULL OR enrollment_expires_at > created_at)
            AND (confirmed_at IS NULL OR confirmed_at >= created_at)
            AND (disabled_at IS NULL OR disabled_at >= confirmed_at)
        )
        """,
        """
        ALTER TABLE mfa_factors
        ADD CONSTRAINT ck_mfa_factor_last_timestep CHECK (
            last_accepted_timestep IS NULL
            OR (last_accepted_timestep >= 0 AND confirmed_at IS NOT NULL)
        )
        """,
        """
        CREATE UNIQUE INDEX uq_mfa_factors_active_user
        ON mfa_factors (user_id)
        WHERE confirmed_at IS NOT NULL AND disabled_at IS NULL
        """,
        """
        ALTER TABLE mfa_recovery_codes
        ADD CONSTRAINT ck_mfa_recovery_timestamps CHECK (
            used_at IS NULL OR used_at >= created_at
        )
        """,
        """
        CREATE INDEX ix_mfa_recovery_codes_factor_id
        ON mfa_recovery_codes (factor_id, id)
        """,
        """
        ALTER TABLE authentication_sessions
        ADD CONSTRAINT uq_auth_sessions_id_user UNIQUE (id, user_id)
        """,
        """
        ALTER TABLE authentication_sessions
        ADD COLUMN mfa_verified_at TIMESTAMP WITH TIME ZONE
        """,
        """
        ALTER TABLE authentication_sessions
        ADD CONSTRAINT ck_auth_sessions_mfa_assurance CHECK (
            (assurance_level = 'MFA' AND mfa_verified_at IS NOT NULL)
            OR (assurance_level <> 'MFA' AND mfa_verified_at IS NULL)
        )
        """,
        """
        ALTER TABLE authentication_sessions
        ADD CONSTRAINT ck_auth_sessions_mfa_verified_timestamp CHECK (
            mfa_verified_at IS NULL OR mfa_verified_at >= created_at
        )
        """,
        """
        CREATE TABLE mfa_authentication_challenges (
            id BIGSERIAL PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            factor_id BIGINT,
            authentication_session_id VARCHAR(64),
            purpose VARCHAR(24) NOT NULL,
            token_hash VARCHAR(64) NOT NULL UNIQUE,
            attempt_count INTEGER NOT NULL DEFAULT 0,
            expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
            consumed_at TIMESTAMP WITH TIME ZONE,
            invalidated_at TIMESTAMP WITH TIME ZONE,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT fk_mfa_challenge_factor_owner
                FOREIGN KEY (factor_id, user_id)
                REFERENCES mfa_factors(id, user_id) ON DELETE CASCADE,
            CONSTRAINT fk_mfa_challenge_session_owner
                FOREIGN KEY (authentication_session_id, user_id)
                REFERENCES authentication_sessions(id, user_id) ON DELETE CASCADE,
            CONSTRAINT ck_mfa_challenge_purpose
                CHECK (purpose IN ('LOGIN', 'STEP_UP', 'BOOTSTRAP', 'RECOVERY')),
            CONSTRAINT ck_mfa_challenge_digest
                CHECK (token_hash ~ '^[0-9a-f]{64}$'),
            CONSTRAINT ck_mfa_challenge_attempts
                CHECK (attempt_count >= 0 AND attempt_count <= 5),
            CONSTRAINT ck_mfa_challenge_expiry
                CHECK (expires_at > created_at
                       AND expires_at <= created_at + INTERVAL '5 minutes'),
            CONSTRAINT ck_mfa_challenge_terminal CHECK (
                NOT (consumed_at IS NOT NULL AND invalidated_at IS NOT NULL)
                AND (consumed_at IS NULL OR
                     (consumed_at >= created_at AND consumed_at <= expires_at))
                AND (invalidated_at IS NULL OR invalidated_at >= created_at)
            ),
            CONSTRAINT ck_mfa_challenge_session_purpose CHECK (
                (purpose = 'STEP_UP' AND authentication_session_id IS NOT NULL)
                OR (purpose <> 'STEP_UP' AND authentication_session_id IS NULL)
            )
        )
        """,
        """
        CREATE INDEX ix_mfa_challenges_user_expiration
        ON mfa_authentication_challenges (user_id, expires_at, id)
        """,
        """
        CREATE INDEX ix_mfa_challenges_session
        ON mfa_authentication_challenges (authentication_session_id, id)
        WHERE authentication_session_id IS NOT NULL
        """,
        "ALTER TABLE authentication_abuse_buckets DROP CONSTRAINT ck_auth_abuse_bucket_scope_action",
        "ALTER TABLE authentication_abuse_buckets DROP CONSTRAINT ck_auth_abuse_bucket_action",
        "ALTER TABLE authentication_abuse_buckets DROP CONSTRAINT ck_auth_abuse_bucket_scope",
        """
        ALTER TABLE authentication_abuse_buckets
        ADD CONSTRAINT ck_auth_abuse_bucket_scope
            CHECK (scope IN ('ACCOUNT', 'NETWORK', 'SESSION', 'CHALLENGE'))
        """,
        """
        ALTER TABLE authentication_abuse_buckets
        ADD CONSTRAINT ck_auth_abuse_bucket_action
            CHECK (action IN ('LOGIN', 'RECOVERY', 'REFRESH', 'MFA'))
        """,
        """
        ALTER TABLE authentication_abuse_buckets
        ADD CONSTRAINT ck_auth_abuse_bucket_scope_action CHECK (
            (action IN ('LOGIN', 'RECOVERY') AND scope IN ('ACCOUNT', 'NETWORK'))
            OR (action = 'REFRESH' AND scope IN ('SESSION', 'NETWORK'))
            OR (action = 'MFA' AND scope IN ('ACCOUNT', 'NETWORK', 'CHALLENGE'))
        )
        """,
    )
    for statement in statements:
        connection.execute(text(statement))


def downgrade(connection: Connection) -> None:
    tables = set(inspect(connection).get_table_names())
    required = {
        _FACTOR_TABLE,
        _RECOVERY_TABLE,
        _SESSION_TABLE,
        _BUCKET_TABLE,
        _CHALLENGE_TABLE,
    }
    if not required <= tables:
        raise MigrationSafetyError("R5.1 MFA schema is incomplete; downgrade refused")

    in_use = connection.execute(
        text(
            "SELECT "
            "(SELECT COUNT(*) FROM mfa_factors) + "
            "(SELECT COUNT(*) FROM mfa_recovery_codes) + "
            "(SELECT COUNT(*) FROM mfa_authentication_challenges) + "
            "(SELECT COUNT(*) FROM authentication_abuse_buckets WHERE action = 'MFA') + "
            "(SELECT COUNT(*) FROM authentication_sessions "
            " WHERE assurance_level = 'MFA' OR mfa_verified_at IS NOT NULL)"
        )
    ).scalar_one()
    if in_use:
        raise MigrationSafetyError("Downgrade blocked because MFA structures are in use")

    statements = (
        "ALTER TABLE authentication_abuse_buckets DROP CONSTRAINT ck_auth_abuse_bucket_scope_action",
        "ALTER TABLE authentication_abuse_buckets DROP CONSTRAINT ck_auth_abuse_bucket_action",
        "ALTER TABLE authentication_abuse_buckets DROP CONSTRAINT ck_auth_abuse_bucket_scope",
        """
        ALTER TABLE authentication_abuse_buckets
        ADD CONSTRAINT ck_auth_abuse_bucket_scope
            CHECK (scope IN ('ACCOUNT', 'NETWORK', 'SESSION'))
        """,
        """
        ALTER TABLE authentication_abuse_buckets
        ADD CONSTRAINT ck_auth_abuse_bucket_action
            CHECK (action IN ('LOGIN', 'RECOVERY', 'REFRESH'))
        """,
        """
        ALTER TABLE authentication_abuse_buckets
        ADD CONSTRAINT ck_auth_abuse_bucket_scope_action CHECK (
            (action IN ('LOGIN', 'RECOVERY') AND scope IN ('ACCOUNT', 'NETWORK'))
            OR (action = 'REFRESH' AND scope IN ('SESSION', 'NETWORK'))
        )
        """,
        "DROP TABLE mfa_authentication_challenges",
        "ALTER TABLE authentication_sessions DROP CONSTRAINT ck_auth_sessions_mfa_verified_timestamp",
        "ALTER TABLE authentication_sessions DROP CONSTRAINT ck_auth_sessions_mfa_assurance",
        "ALTER TABLE authentication_sessions DROP COLUMN mfa_verified_at",
        "ALTER TABLE authentication_sessions DROP CONSTRAINT uq_auth_sessions_id_user",
        "DROP INDEX ix_mfa_recovery_codes_factor_id",
        "ALTER TABLE mfa_recovery_codes DROP CONSTRAINT ck_mfa_recovery_timestamps",
        "DROP INDEX uq_mfa_factors_active_user",
        "ALTER TABLE mfa_factors DROP CONSTRAINT ck_mfa_factor_last_timestep",
        "ALTER TABLE mfa_factors DROP CONSTRAINT ck_mfa_factor_timestamps",
        "ALTER TABLE mfa_factors DROP CONSTRAINT ck_mfa_factor_lifecycle",
        "ALTER TABLE mfa_factors DROP CONSTRAINT ck_mfa_factor_secret_pair",
        "ALTER TABLE mfa_factors DROP COLUMN last_accepted_timestep",
        "ALTER TABLE mfa_factors DROP COLUMN enrollment_expires_at",
        "ALTER TABLE mfa_factors ALTER COLUMN secret_key_version SET NOT NULL",
        "ALTER TABLE mfa_factors ALTER COLUMN protected_secret SET NOT NULL",
    )
    for statement in statements:
        connection.execute(text(statement))
