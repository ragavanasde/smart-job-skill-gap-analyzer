"""Add the R5.4b privileged MFA recovery and bootstrap schema."""

from __future__ import annotations

from sqlalchemy import Connection, inspect, text

from app.db.migrations.runner_types import MigrationSafetyError


VERSION = "20261203_02_mfa_privileged_recovery"
DESCRIPTION = "Add MFA proof classification and privileged recovery lifecycle state"

_SESSION_TABLE = "authentication_sessions"
_FACTOR_TABLE = "mfa_factors"
_RECOVERY_TABLE = "mfa_recovery_codes"
_CHALLENGE_TABLE = "mfa_authentication_challenges"
_BOOTSTRAP_TABLE = "administrator_mfa_bootstrap_credentials"
_PRIOR_VERSIONS = {
    "20261129_01_resume_storage_metadata",
    "20261130_01_identity_foundation",
    "20261201_01_verification_delivery_fencing",
    "20261201_02_authentication_session_security",
    "20261203_01_mfa_foundation",
}


def _names(items) -> set[str]:
    return {str(item.get("name")) for item in items if item.get("name")}


def _empty_assessment() -> dict[str, int]:
    return {
        "missing_prior_migration_versions": 0,
        "missing_mfa_foundation_structures": 0,
        "incompatible_mfa_foundation_structures": 0,
        "conflicting_privileged_recovery_objects": 0,
        "live_mfa_challenges_require_drain": 0,
        "incompatible_session_history": 0,
        "incompatible_recovery_code_history": 0,
        "incompatible_challenge_history": 0,
    }


def _base_shape_is_compatible(connection: Connection) -> bool:
    inspector = inspect(connection)
    session_columns = {item["name"] for item in inspector.get_columns(_SESSION_TABLE)}
    factor_columns = {item["name"] for item in inspector.get_columns(_FACTOR_TABLE)}
    recovery_columns = {item["name"] for item in inspector.get_columns(_RECOVERY_TABLE)}
    challenge_columns = {item["name"] for item in inspector.get_columns(_CHALLENGE_TABLE)}
    session_constraints = _names(inspector.get_check_constraints(_SESSION_TABLE))
    factor_uniques = _names(inspector.get_unique_constraints(_FACTOR_TABLE))
    recovery_constraints = _names(inspector.get_check_constraints(_RECOVERY_TABLE))
    challenge_constraints = _names(inspector.get_check_constraints(_CHALLENGE_TABLE))
    challenge_fks = _names(inspector.get_foreign_keys(_CHALLENGE_TABLE))
    return (
        {"id", "user_id", "assurance_level", "mfa_verified_at", "created_at"}
        <= session_columns
        and {"id", "user_id", "confirmed_at", "disabled_at"} <= factor_columns
        and {"id", "user_id", "factor_id", "used_at", "created_at"}
        <= recovery_columns
        and {
            "id",
            "user_id",
            "factor_id",
            "authentication_session_id",
            "purpose",
            "consumed_at",
            "invalidated_at",
            "created_at",
        }
        <= challenge_columns
        and "ck_auth_sessions_mfa_assurance" in session_constraints
        and "uq_mfa_factors_id_user" in factor_uniques
        and "ck_mfa_recovery_timestamps" in recovery_constraints
        and {
            "ck_mfa_challenge_purpose",
            "ck_mfa_challenge_terminal",
            "ck_mfa_challenge_session_purpose",
        }
        <= challenge_constraints
        and {
            "fk_mfa_challenge_factor_owner",
            "fk_mfa_challenge_session_owner",
        }
        <= challenge_fks
    )


def preflight(connection: Connection) -> dict[str, int]:
    """Reject partial schemas and history that cannot be migrated safely."""
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R5.4b MFA recovery migration requires PostgreSQL")

    assessment = _empty_assessment()
    inspector = inspect(connection)
    tables = set(inspector.get_table_names())
    required = {
        "schema_migrations",
        "users",
        _SESSION_TABLE,
        _FACTOR_TABLE,
        _RECOVERY_TABLE,
        _CHALLENGE_TABLE,
    }
    if not required <= tables:
        assessment["missing_mfa_foundation_structures"] = len(required - tables)
        return assessment

    applied = set(
        connection.execute(text("SELECT version FROM schema_migrations")).scalars()
    )
    assessment["missing_prior_migration_versions"] = len(_PRIOR_VERSIONS - applied)

    session_columns = {item["name"] for item in inspector.get_columns(_SESSION_TABLE)}
    recovery_columns = {item["name"] for item in inspector.get_columns(_RECOVERY_TABLE)}
    challenge_columns = {item["name"] for item in inspector.get_columns(_CHALLENGE_TABLE)}
    recovery_indexes = _names(inspector.get_indexes(_RECOVERY_TABLE))
    challenge_indexes = _names(inspector.get_indexes(_CHALLENGE_TABLE))
    assessment["conflicting_privileged_recovery_objects"] = int(
        _BOOTSTRAP_TABLE in tables
        or "mfa_proof_type" in session_columns
        or "revoked_at" in recovery_columns
        or bool({"security_version", "recovery_code_id"} & challenge_columns)
        or "ix_mfa_recovery_codes_usable_factor" in recovery_indexes
        or bool(
            {
                "uq_mfa_challenges_live_recovery_user",
                "uq_mfa_challenges_live_recovery_code",
            }
            & challenge_indexes
        )
    )
    assessment["incompatible_mfa_foundation_structures"] = int(
        not _base_shape_is_compatible(connection)
    )
    if any(
        assessment[key]
        for key in (
            "missing_prior_migration_versions",
            "conflicting_privileged_recovery_objects",
            "incompatible_mfa_foundation_structures",
        )
    ):
        return assessment

    for table_name in (
        "users",
        _SESSION_TABLE,
        _FACTOR_TABLE,
        _RECOVERY_TABLE,
        _CHALLENGE_TABLE,
    ):
        connection.execute(text(f'LOCK TABLE "{table_name}" IN SHARE ROW EXCLUSIVE MODE'))

    assessment["live_mfa_challenges_require_drain"] = int(
        connection.execute(
            text(
                "SELECT COUNT(*) FROM mfa_authentication_challenges "
                "WHERE consumed_at IS NULL AND invalidated_at IS NULL"
            )
        ).scalar_one()
    )
    assessment["incompatible_session_history"] = int(
        connection.execute(
            text(
                "SELECT COUNT(*) FROM authentication_sessions WHERE "
                "(assurance_level = 'MFA') <> (mfa_verified_at IS NOT NULL) "
                "OR (mfa_verified_at IS NOT NULL AND mfa_verified_at < created_at)"
            )
        ).scalar_one()
    )
    assessment["incompatible_recovery_code_history"] = int(
        connection.execute(
            text(
                "SELECT COUNT(*) FROM mfa_recovery_codes AS recovery "
                "LEFT JOIN mfa_factors AS factor "
                "ON factor.id = recovery.factor_id AND factor.user_id = recovery.user_id "
                "WHERE factor.id IS NULL OR "
                "(recovery.used_at IS NOT NULL AND recovery.used_at < recovery.created_at)"
            )
        ).scalar_one()
    )
    assessment["incompatible_challenge_history"] = int(
        connection.execute(
            text(
                "SELECT COUNT(*) FROM mfa_authentication_challenges AS challenge "
                "LEFT JOIN users ON users.id = challenge.user_id "
                "WHERE users.id IS NULL OR challenge.purpose = 'RECOVERY'"
            )
        ).scalar_one()
    )
    return assessment


def upgrade(connection: Connection) -> None:
    statements = (
        "ALTER TABLE authentication_sessions ADD COLUMN mfa_proof_type VARCHAR(24)",
        "UPDATE authentication_sessions SET mfa_proof_type = 'LEGACY_UNKNOWN' "
        "WHERE assurance_level = 'MFA'",
        "ALTER TABLE authentication_sessions DROP CONSTRAINT ck_auth_sessions_mfa_assurance",
        """
        ALTER TABLE authentication_sessions
        ADD CONSTRAINT ck_auth_sessions_mfa_assurance CHECK (
            (assurance_level = 'MFA' AND mfa_verified_at IS NOT NULL
             AND mfa_proof_type IS NOT NULL)
            OR (assurance_level <> 'MFA' AND mfa_verified_at IS NULL
                AND mfa_proof_type IS NULL)
        )
        """,
        """
        ALTER TABLE authentication_sessions
        ADD CONSTRAINT ck_auth_sessions_mfa_proof_type CHECK (
            mfa_proof_type IS NULL
            OR mfa_proof_type IN ('TOTP', 'RECOVERY_CODE', 'LEGACY_UNKNOWN')
        )
        """,
        "ALTER TABLE mfa_recovery_codes ADD COLUMN revoked_at TIMESTAMP WITH TIME ZONE",
        "ALTER TABLE mfa_recovery_codes ADD CONSTRAINT "
        "uq_mfa_recovery_codes_id_user UNIQUE (id, user_id)",
        """
        ALTER TABLE mfa_recovery_codes
        ADD CONSTRAINT ck_mfa_recovery_terminal CHECK (
            NOT (used_at IS NOT NULL AND revoked_at IS NOT NULL)
            AND (used_at IS NULL OR used_at >= created_at)
            AND (revoked_at IS NULL OR revoked_at >= created_at)
        )
        """,
        """
        CREATE INDEX ix_mfa_recovery_codes_usable_factor
        ON mfa_recovery_codes (factor_id, id)
        WHERE used_at IS NULL AND revoked_at IS NULL
        """,
        "ALTER TABLE mfa_authentication_challenges ADD COLUMN security_version INTEGER",
        """
        UPDATE mfa_authentication_challenges AS challenge
        SET security_version = users.security_version
        FROM users
        WHERE users.id = challenge.user_id
        """,
        "ALTER TABLE mfa_authentication_challenges ALTER COLUMN security_version SET NOT NULL",
        """
        ALTER TABLE mfa_authentication_challenges
        ADD CONSTRAINT ck_mfa_challenge_security_version
        CHECK (security_version >= 0)
        """,
        "ALTER TABLE mfa_authentication_challenges ADD COLUMN recovery_code_id BIGINT",
        """
        ALTER TABLE mfa_authentication_challenges
        ADD CONSTRAINT fk_mfa_challenge_recovery_code_owner
        FOREIGN KEY (recovery_code_id, user_id)
        REFERENCES mfa_recovery_codes(id, user_id) ON DELETE RESTRICT
        """,
        """
        ALTER TABLE mfa_authentication_challenges
        ADD CONSTRAINT ck_mfa_challenge_recovery_purpose CHECK (
            (purpose = 'RECOVERY' AND factor_id IS NOT NULL
             AND recovery_code_id IS NOT NULL)
            OR (purpose <> 'RECOVERY' AND recovery_code_id IS NULL)
        )
        """,
        """
        CREATE UNIQUE INDEX uq_mfa_challenges_live_recovery_user
        ON mfa_authentication_challenges (user_id)
        WHERE purpose = 'RECOVERY'
          AND consumed_at IS NULL AND invalidated_at IS NULL
        """,
        """
        CREATE UNIQUE INDEX uq_mfa_challenges_live_recovery_code
        ON mfa_authentication_challenges (recovery_code_id)
        WHERE purpose = 'RECOVERY'
          AND consumed_at IS NULL AND invalidated_at IS NULL
        """,
        """
        CREATE TABLE administrator_mfa_bootstrap_credentials (
            id BIGSERIAL PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            factor_id BIGINT,
            credential_hash VARCHAR(64) NOT NULL,
            issued_security_version INTEGER NOT NULL,
            attempt_count INTEGER NOT NULL DEFAULT 0,
            expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
            consumed_at TIMESTAMP WITH TIME ZONE,
            revoked_at TIMESTAMP WITH TIME ZONE,
            revocation_reason VARCHAR(32),
            replaced_by_id BIGINT,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT uq_admin_mfa_bootstrap_credential_hash UNIQUE (credential_hash),
            CONSTRAINT uq_admin_mfa_bootstrap_id_user UNIQUE (id, user_id),
            CONSTRAINT fk_admin_mfa_bootstrap_factor_owner
                FOREIGN KEY (factor_id, user_id)
                REFERENCES mfa_factors(id, user_id) ON DELETE RESTRICT,
            CONSTRAINT fk_admin_mfa_bootstrap_replacement
                FOREIGN KEY (replaced_by_id)
                REFERENCES administrator_mfa_bootstrap_credentials(id)
                ON DELETE RESTRICT,
            CONSTRAINT ck_admin_mfa_bootstrap_digest
                CHECK (credential_hash ~ '^[0-9a-f]{64}$'),
            CONSTRAINT ck_admin_mfa_bootstrap_security_version
                CHECK (issued_security_version >= 0),
            CONSTRAINT ck_admin_mfa_bootstrap_attempts
                CHECK (attempt_count >= 0 AND attempt_count <= 5),
            CONSTRAINT ck_admin_mfa_bootstrap_expiry
                CHECK (expires_at > created_at
                       AND expires_at <= created_at + INTERVAL '10 minutes'),
            CONSTRAINT ck_admin_mfa_bootstrap_terminal CHECK (
                NOT (consumed_at IS NOT NULL AND revoked_at IS NOT NULL)
                AND (consumed_at IS NULL OR
                     (consumed_at >= created_at AND consumed_at <= expires_at))
                AND (revoked_at IS NULL OR revoked_at >= created_at)
            ),
            CONSTRAINT ck_admin_mfa_bootstrap_revocation CHECK (
                (revoked_at IS NULL AND revocation_reason IS NULL)
                OR (revoked_at IS NOT NULL AND revocation_reason IN (
                    'OPERATOR_REVOKED', 'REPLACED',
                    'SECURITY_VERSION_CHANGED', 'ACCOUNT_INELIGIBLE',
                    'ATTEMPTS_EXHAUSTED'
                ))
            ),
            CONSTRAINT ck_admin_mfa_bootstrap_replacement CHECK (
                replaced_by_id IS NULL
                OR (revoked_at IS NOT NULL AND revocation_reason = 'REPLACED'
                    AND replaced_by_id <> id)
            )
        )
        """,
        """
        CREATE UNIQUE INDEX uq_admin_mfa_bootstrap_live_user
        ON administrator_mfa_bootstrap_credentials (user_id)
        WHERE consumed_at IS NULL AND revoked_at IS NULL
        """,
        """
        CREATE UNIQUE INDEX uq_admin_mfa_bootstrap_factor
        ON administrator_mfa_bootstrap_credentials (factor_id)
        WHERE factor_id IS NOT NULL
        """,
        """
        CREATE INDEX ix_admin_mfa_bootstrap_user_expiration
        ON administrator_mfa_bootstrap_credentials (user_id, expires_at, id)
        """,
        """
        CREATE INDEX ix_admin_mfa_bootstrap_replacement
        ON administrator_mfa_bootstrap_credentials (replaced_by_id)
        WHERE replaced_by_id IS NOT NULL
        """,
    )
    for statement in statements:
        connection.execute(text(statement))


def downgrade(connection: Connection) -> None:
    tables = set(inspect(connection).get_table_names())
    required = {
        _SESSION_TABLE,
        _RECOVERY_TABLE,
        _CHALLENGE_TABLE,
        _BOOTSTRAP_TABLE,
    }
    if not required <= tables:
        raise MigrationSafetyError(
            "R5.4b privileged recovery schema is incomplete; downgrade refused"
        )

    for table_name in (
        _SESSION_TABLE,
        _RECOVERY_TABLE,
        _CHALLENGE_TABLE,
        _BOOTSTRAP_TABLE,
    ):
        connection.execute(text(f'LOCK TABLE "{table_name}" IN SHARE ROW EXCLUSIVE MODE'))

    in_use = connection.execute(
        text(
            "SELECT "
            "(SELECT COUNT(*) FROM administrator_mfa_bootstrap_credentials) + "
            "(SELECT COUNT(*) FROM mfa_recovery_codes WHERE revoked_at IS NOT NULL) + "
            "(SELECT COUNT(*) FROM mfa_authentication_challenges) + "
            "(SELECT COUNT(*) FROM authentication_sessions "
            " WHERE mfa_proof_type IS NOT NULL "
            " AND mfa_proof_type <> 'LEGACY_UNKNOWN')"
        )
    ).scalar_one()
    if in_use:
        raise MigrationSafetyError(
            "Downgrade blocked because privileged MFA recovery state is in use"
        )

    statements = (
        "DROP TABLE administrator_mfa_bootstrap_credentials",
        "DROP INDEX uq_mfa_challenges_live_recovery_code",
        "DROP INDEX uq_mfa_challenges_live_recovery_user",
        "ALTER TABLE mfa_authentication_challenges DROP CONSTRAINT "
        "ck_mfa_challenge_recovery_purpose",
        "ALTER TABLE mfa_authentication_challenges DROP CONSTRAINT "
        "fk_mfa_challenge_recovery_code_owner",
        "ALTER TABLE mfa_authentication_challenges DROP COLUMN recovery_code_id",
        "ALTER TABLE mfa_authentication_challenges DROP CONSTRAINT "
        "ck_mfa_challenge_security_version",
        "ALTER TABLE mfa_authentication_challenges DROP COLUMN security_version",
        "DROP INDEX ix_mfa_recovery_codes_usable_factor",
        "ALTER TABLE mfa_recovery_codes DROP CONSTRAINT ck_mfa_recovery_terminal",
        "ALTER TABLE mfa_recovery_codes DROP CONSTRAINT uq_mfa_recovery_codes_id_user",
        "ALTER TABLE mfa_recovery_codes DROP COLUMN revoked_at",
        "ALTER TABLE authentication_sessions DROP CONSTRAINT "
        "ck_auth_sessions_mfa_proof_type",
        "ALTER TABLE authentication_sessions DROP CONSTRAINT "
        "ck_auth_sessions_mfa_assurance",
        "ALTER TABLE authentication_sessions DROP COLUMN mfa_proof_type",
        """
        ALTER TABLE authentication_sessions
        ADD CONSTRAINT ck_auth_sessions_mfa_assurance CHECK (
            (assurance_level = 'MFA' AND mfa_verified_at IS NOT NULL)
            OR (assurance_level <> 'MFA' AND mfa_verified_at IS NULL)
        )
        """,
    )
    for statement in statements:
        connection.execute(text(statement))
