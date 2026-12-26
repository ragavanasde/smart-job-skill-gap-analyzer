"""Add the migration-owned Phase 03 identity foundation."""

from __future__ import annotations

import re
from collections import Counter

from sqlalchemy import Connection, inspect, text

from app.core.identity_normalization import (
    is_valid_identity_email,
    normalize_identity_email,
)
from app.db.migrations import MIGRATION_OWNED_TABLES
from app.db.migrations.runner_types import MigrationSafetyError


VERSION = "20261130_01_identity_foundation"
DESCRIPTION = "Add normalized identity, session, verification, MFA, and security structures"

_PASSWORD_HASH = re.compile(
    r"^\$2[aby]\$(?:0[4-9]|[12][0-9]|3[01])\$[./A-Za-z0-9]{53}$"
)
_TOKEN_DIGEST = re.compile(r"^[0-9a-f]{64}$")
_ALLOWED_ROLES = {"ADMIN", "USER"}
_CORE_TABLES = {
    "admin_activity_logs",
    "password_reset_tokens",
    "refresh_tokens",
    "system_settings",
    "users",
}
_KNOWN_LEGACY_TABLES = {"audit_logs", "email_verification_tokens"}
_KNOWN_LEGACY_USER_COLUMNS = {
    "avatar_url",
    "email_verified",
    "failed_login_attempts",
    "is_verified",
    "locked_until",
    "provider",
    "provider_id",
}
_OWNERSHIP_EDGES = (
    ("achievements", "user_id"),
    ("admin_activity_logs", "admin_user_id"),
    ("application_stage_history", "changed_by_user_id"),
    ("assessment_attempts", "user_id"),
    ("career_goals", "user_id"),
    ("career_progress", "user_id"),
    ("coding_attempts", "user_id"),
    ("gamification_events", "user_id"),
    ("job_applications", "user_id"),
    ("learning_progress", "user_id"),
    ("mock_interviews", "user_id"),
    ("password_reset_tokens", "user_id"),
    ("refresh_tokens", "user_id"),
    ("resume_history", "user_id"),
    ("system_settings", "updated_by"),
    ("user_badges", "user_id"),
    ("user_gamification", "user_id"),
    ("user_targets", "user_id"),
)
_WRITE_BARRIER_TABLES = {table for table, _ in _OWNERSHIP_EDGES} | {"users"}


def _empty_assessment() -> dict[str, int]:
    return {
        "missing_core_identity_tables": 0,
        "unreviewed_identity_schema_objects": 0,
        "legacy_identity_remnants": 0,
        "invalid_user_identifiers": 0,
        "invalid_email_identifiers": 0,
        "exact_email_duplicates": 0,
        "normalized_email_collisions": 0,
        "incompatible_password_hashes": 0,
        "unexpected_roles": 0,
        "malformed_token_digests": 0,
        "duplicate_token_digests": 0,
        "orphaned_ownership_relationships": 0,
    }


def _acquire_write_barrier(connection: Connection, tables: set[str]) -> None:
    connection.execute(text("SET LOCAL lock_timeout = '5s'"))
    names = sorted(_WRITE_BARRIER_TABLES & tables)
    if names:
        quoted = ", ".join(f'"{name}"' for name in names)
        connection.execute(text(f"LOCK TABLE {quoted} IN SHARE ROW EXCLUSIVE MODE"))


def _count_orphans(connection: Connection, tables: set[str]) -> int:
    count = 0
    inspector = inspect(connection)
    for table_name, column_name in _OWNERSHIP_EDGES:
        if table_name not in tables:
            continue
        columns = {column["name"] for column in inspector.get_columns(table_name)}
        if column_name not in columns:
            continue
        count += int(
            connection.execute(
                text(
                    f'SELECT COUNT(*) FROM "{table_name}" AS child '
                    f'LEFT JOIN users AS owner ON owner.id = child."{column_name}" '
                    f'WHERE child."{column_name}" IS NOT NULL AND owner.id IS NULL'
                )
            ).scalar_one()
        )
    return count


def _token_digests(connection: Connection, tables: set[str]) -> list[str]:
    digests: list[str] = []
    for table_name in ("refresh_tokens", "password_reset_tokens"):
        if table_name in tables:
            digests.extend(
                str(value)
                for value in connection.execute(
                    text(f"SELECT token_hash FROM {table_name}")
                ).scalars()
            )
    return digests


def preflight(connection: Connection) -> dict[str, int]:
    """Recheck source integrity while blocking concurrent identity writes."""
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("Identity migration requires PostgreSQL")
    inspector = inspect(connection)
    tables = set(inspector.get_table_names())
    assessment = _empty_assessment()
    assessment["missing_core_identity_tables"] = len(_CORE_TABLES - tables)
    assessment["unreviewed_identity_schema_objects"] = len(
        MIGRATION_OWNED_TABLES & tables
    )
    assessment["legacy_identity_remnants"] = len(_KNOWN_LEGACY_TABLES & tables)
    if "users" not in tables:
        return assessment

    _acquire_write_barrier(connection, tables)
    user_columns = {column["name"] for column in inspector.get_columns("users")}
    assessment["legacy_identity_remnants"] += len(
        _KNOWN_LEGACY_USER_COLUMNS & user_columns
    )
    users = connection.execute(
        text("SELECT id, email, password_hash, role::text FROM users ORDER BY id")
    ).all()
    emails = [str(row.email) if row.email is not None else "" for row in users]
    normalized = [normalize_identity_email(email) for email in emails]
    exact_counts = Counter(emails)
    normalized_counts = Counter(normalized)
    assessment["invalid_user_identifiers"] = sum(
        1 for row in users if row.id is None or int(row.id) <= 0
    )
    assessment["invalid_email_identifiers"] = sum(
        1 for email in emails if not is_valid_identity_email(email)
    )
    assessment["exact_email_duplicates"] = sum(
        1 for count in exact_counts.values() if count > 1
    )
    assessment["normalized_email_collisions"] = sum(
        1 for count in normalized_counts.values() if count > 1
    )
    assessment["incompatible_password_hashes"] = sum(
        1
        for row in users
        if row.password_hash is None
        or _PASSWORD_HASH.fullmatch(str(row.password_hash)) is None
    )
    assessment["unexpected_roles"] = sum(
        1 for row in users if str(row.role) not in _ALLOWED_ROLES
    )
    digests = _token_digests(connection, tables)
    assessment["malformed_token_digests"] = sum(
        1 for digest in digests if _TOKEN_DIGEST.fullmatch(digest) is None
    )
    assessment["duplicate_token_digests"] = sum(
        1 for count in Counter(digests).values() if count > 1
    )
    assessment["orphaned_ownership_relationships"] = _count_orphans(
        connection, tables
    )
    return assessment


def _create_tables(connection: Connection) -> None:
    statements = (
        """
        CREATE TABLE email_identities (
            id BIGSERIAL PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            email VARCHAR(254) NOT NULL,
            normalized_email VARCHAR(254) NOT NULL,
            is_primary BOOLEAN NOT NULL DEFAULT FALSE,
            verified_at TIMESTAMP WITH TIME ZONE,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT uq_email_identities_normalized UNIQUE (normalized_email),
            CONSTRAINT uq_email_identities_id_user UNIQUE (id, user_id)
        )
        """,
        "CREATE INDEX ix_email_identities_user_id ON email_identities (user_id)",
        """
        CREATE UNIQUE INDEX uq_email_identities_primary_user
        ON email_identities (user_id) WHERE is_primary
        """,
        """
        CREATE TABLE authentication_sessions (
            id VARCHAR(64) PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            refresh_family_id VARCHAR(64) NOT NULL UNIQUE,
            refresh_token_hash VARCHAR(64) NOT NULL UNIQUE,
            security_version INTEGER NOT NULL,
            assurance_level VARCHAR(20) NOT NULL,
            expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
            revoked_at TIMESTAMP WITH TIME ZONE,
            reuse_detected_at TIMESTAMP WITH TIME ZONE,
            last_used_at TIMESTAMP WITH TIME ZONE,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT ck_auth_sessions_security_version CHECK (security_version >= 0),
            CONSTRAINT ck_auth_sessions_assurance CHECK (assurance_level IN ('PASSWORD', 'OAUTH', 'MFA')),
            CONSTRAINT ck_auth_sessions_refresh_hash CHECK (refresh_token_hash ~ '^[0-9a-f]{64}$')
        )
        """,
        "CREATE INDEX ix_authentication_sessions_user_id ON authentication_sessions (user_id)",
        """
        CREATE TABLE oauth_identities (
            id BIGSERIAL PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            issuer VARCHAR(255) NOT NULL,
            subject VARCHAR(255) NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
            last_login_at TIMESTAMP WITH TIME ZONE,
            CONSTRAINT uq_oauth_identities_issuer_subject UNIQUE (issuer, subject)
        )
        """,
        "CREATE INDEX ix_oauth_identities_user_id ON oauth_identities (user_id)",
        """
        CREATE TABLE verification_challenges (
            id BIGSERIAL PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            email_identity_id BIGINT NOT NULL,
            purpose VARCHAR(40) NOT NULL,
            token_hash VARCHAR(64) NOT NULL UNIQUE,
            expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
            used_at TIMESTAMP WITH TIME ZONE,
            replaced_at TIMESTAMP WITH TIME ZONE,
            cancelled_at TIMESTAMP WITH TIME ZONE,
            attempt_count INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT fk_verification_challenge_identity_owner
                FOREIGN KEY (email_identity_id, user_id)
                REFERENCES email_identities(id, user_id) ON DELETE CASCADE,
            CONSTRAINT ck_verification_challenge_hash CHECK (token_hash ~ '^[0-9a-f]{64}$'),
            CONSTRAINT ck_verification_challenge_attempts CHECK (attempt_count >= 0)
        )
        """,
        "CREATE INDEX ix_verification_challenges_user_id ON verification_challenges (user_id)",
        "CREATE INDEX ix_verification_challenges_email_id ON verification_challenges (email_identity_id)",
        """
        CREATE TABLE verification_delivery_intents (
            id BIGSERIAL PRIMARY KEY,
            challenge_id BIGINT NOT NULL REFERENCES verification_challenges(id) ON DELETE CASCADE,
            deduplication_key VARCHAR(100) NOT NULL UNIQUE,
            status VARCHAR(20) NOT NULL,
            attempt_count INTEGER NOT NULL DEFAULT 0,
            lease_expires_at TIMESTAMP WITH TIME ZONE,
            next_attempt_at TIMESTAMP WITH TIME ZONE,
            protected_payload BYTEA,
            payload_key_version INTEGER,
            sanitized_failure_class VARCHAR(80),
            sent_at TIMESTAMP WITH TIME ZONE,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT uq_verification_delivery_challenge UNIQUE (challenge_id),
            CONSTRAINT ck_verification_delivery_status CHECK (status IN ('PENDING', 'SENDING', 'SENT', 'RETRY', 'FAILED', 'CANCELLED')),
            CONSTRAINT ck_verification_delivery_attempts CHECK (attempt_count >= 0),
            CONSTRAINT ck_verification_delivery_payload_key CHECK (
                (protected_payload IS NULL AND payload_key_version IS NULL)
                OR (protected_payload IS NOT NULL AND payload_key_version IS NOT NULL AND payload_key_version > 0)
            )
        )
        """,
        "CREATE INDEX ix_verification_delivery_status_next ON verification_delivery_intents (status, next_attempt_at)",
        """
        CREATE TABLE mfa_factors (
            id BIGSERIAL PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            factor_type VARCHAR(20) NOT NULL,
            protected_secret BYTEA NOT NULL,
            secret_key_version INTEGER NOT NULL,
            display_label VARCHAR(80),
            confirmed_at TIMESTAMP WITH TIME ZONE,
            disabled_at TIMESTAMP WITH TIME ZONE,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT uq_mfa_factors_id_user UNIQUE (id, user_id),
            CONSTRAINT ck_mfa_factor_type CHECK (factor_type IN ('TOTP')),
            CONSTRAINT ck_mfa_secret_key_version CHECK (secret_key_version > 0)
        )
        """,
        "CREATE INDEX ix_mfa_factors_user_id ON mfa_factors (user_id)",
        """
        CREATE TABLE mfa_recovery_codes (
            id BIGSERIAL PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            factor_id BIGINT NOT NULL,
            code_hash VARCHAR(64) NOT NULL UNIQUE,
            used_at TIMESTAMP WITH TIME ZONE,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT fk_mfa_recovery_factor_owner
                FOREIGN KEY (factor_id, user_id)
                REFERENCES mfa_factors(id, user_id) ON DELETE CASCADE,
            CONSTRAINT ck_mfa_recovery_hash CHECK (code_hash ~ '^[0-9a-f]{64}$')
        )
        """,
        "CREATE INDEX ix_mfa_recovery_codes_user_id ON mfa_recovery_codes (user_id)",
        """
        CREATE TABLE security_events (
            id BIGSERIAL PRIMARY KEY,
            user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            actor_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            event_type VARCHAR(80) NOT NULL,
            outcome VARCHAR(20) NOT NULL,
            target_type VARCHAR(40),
            target_identifier VARCHAR(100),
            redacted_metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT ck_security_event_outcome CHECK (outcome IN ('SUCCESS', 'DENIED', 'FAILURE'))
        )
        """,
        "CREATE INDEX ix_security_events_user_created ON security_events (user_id, created_at)",
        "CREATE INDEX ix_security_events_actor_created ON security_events (actor_user_id, created_at)",
    )
    for statement in statements:
        connection.execute(text(statement))


def upgrade(connection: Connection) -> None:
    if "users" not in inspect(connection).get_table_names():
        raise MigrationSafetyError("users table does not exist")
    connection.execute(
        text(
            "ALTER TABLE users ADD COLUMN security_version INTEGER "
            "NOT NULL DEFAULT 0"
        )
    )
    connection.execute(
        text(
            "ALTER TABLE users ADD CONSTRAINT ck_users_security_version "
            "CHECK (security_version >= 0)"
        )
    )
    _create_tables(connection)

    users = connection.execute(
        text("SELECT id, email FROM users ORDER BY id")
    ).all()
    for user in users:
        connection.execute(
            text(
                """
                INSERT INTO email_identities
                    (user_id, email, normalized_email, is_primary)
                VALUES (:user_id, :email, :normalized_email, TRUE)
                """
            ),
            {
                "user_id": user.id,
                "email": user.email,
                "normalized_email": normalize_identity_email(user.email),
            },
        )
    source_count = len(users)
    target_count = int(
        connection.execute(text("SELECT COUNT(*) FROM email_identities")).scalar_one()
    )
    mapped_count = int(
        connection.execute(
            text(
                """
                SELECT COUNT(*)
                FROM users AS source
                JOIN email_identities AS target ON target.user_id = source.id
                WHERE target.is_primary
                  AND target.email = source.email
                  AND target.verified_at IS NULL
                """
            )
        ).scalar_one()
    )
    if source_count != target_count or source_count != mapped_count:
        raise MigrationSafetyError("Identity backfill validation failed")


def downgrade(connection: Connection) -> None:
    tables = set(inspect(connection).get_table_names())
    for table_name in MIGRATION_OWNED_TABLES & tables:
        if connection.execute(text(f'SELECT COUNT(*) FROM "{table_name}"')).scalar_one():
            raise MigrationSafetyError(
                "Rollback blocked because identity structures are in use"
            )
    if "users" in tables:
        columns = {column["name"] for column in inspect(connection).get_columns("users")}
        if "security_version" in columns:
            changed = connection.execute(
                text("SELECT COUNT(*) FROM users WHERE security_version <> 0")
            ).scalar_one()
            if changed:
                raise MigrationSafetyError(
                    "Rollback blocked because account security versions are in use"
                )
    for table_name in (
        "security_events",
        "mfa_recovery_codes",
        "mfa_factors",
        "verification_delivery_intents",
        "verification_challenges",
        "oauth_identities",
        "authentication_sessions",
        "email_identities",
    ):
        connection.execute(text(f'DROP TABLE IF EXISTS "{table_name}"'))
    if "users" in tables:
        connection.execute(
            text(
                "ALTER TABLE users DROP CONSTRAINT IF EXISTS "
                "ck_users_security_version"
            )
        )
        connection.execute(
            text("ALTER TABLE users DROP COLUMN IF EXISTS security_version")
        )
