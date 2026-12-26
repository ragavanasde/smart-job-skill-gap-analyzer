from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app.db.database import engine
from app.db.migrations.runner import (
    downgrade_latest,
    migration_status,
    upgrade_all as upgrade_latest,
)
from app.db.migrations.runner_types import MigrationSafetyError
from app.db.migrations.versions import v20261203_01_mfa_foundation as migration
from app.db.migrations.versions import (
    v20261203_02_mfa_privileged_recovery as recovery_migration,
)
from app.db.migrations.versions import (
    v20261204_01_ownership_integrity as ownership_migration,
)
from app.db.migrations.versions import (
    v20261205_01_application_target_role_integrity as integrity_migration,
)
from app.db.migrations.versions import (
    v20261211_01_catalog_lifecycle_evidence_integrity as catalog_migration,
)
from tests.synthetic_identity import SYNTHETIC_PASSWORD_HASH
from tests.migration_test_helpers import upgrade_catalog_history as upgrade_all


PREFIX = "phase03-r51-"


def _is_applied() -> bool:
    return any(
        item.version == migration.VERSION and item.applied
        for item in migration_status(engine)
    )


def _recovery_is_applied() -> bool:
    return any(
        item.version == recovery_migration.VERSION and item.applied
        for item in migration_status(engine)
    )


def _ownership_is_applied() -> bool:
    return any(
        item.version == ownership_migration.VERSION and item.applied
        for item in migration_status(engine)
    )


def _integrity_is_applied() -> bool:
    return any(
        item.version == integrity_migration.VERSION and item.applied
        for item in migration_status(engine)
    )


def _catalog_is_applied() -> bool:
    return any(
        item.version == catalog_migration.VERSION and item.applied
        for item in migration_status(engine)
    )


def _cleanup() -> None:
    tables = set(inspect(engine).get_table_names())
    with engine.begin() as connection:
        if "mfa_authentication_challenges" in tables:
            connection.execute(text("DELETE FROM mfa_authentication_challenges"))
        if "mfa_recovery_codes" in tables:
            connection.execute(text("DELETE FROM mfa_recovery_codes"))
        if "mfa_factors" in tables:
            connection.execute(text("DELETE FROM mfa_factors"))
        if "authentication_abuse_buckets" in tables:
            connection.execute(
                text("DELETE FROM authentication_abuse_buckets WHERE action = 'MFA'")
            )
        if "authentication_sessions" in tables:
            connection.execute(
                text("DELETE FROM authentication_sessions WHERE id LIKE :prefix"),
                {"prefix": f"{PREFIX}%"},
            )
        if "users" in tables:
            from tests.session_helpers import remove_default_r13_subject_states_by_email

            remove_default_r13_subject_states_by_email(connection, f"{PREFIX}%")
            connection.execute(
                text("DELETE FROM users WHERE email LIKE :prefix"),
                {"prefix": f"{PREFIX}%"},
            )


@pytest.fixture(autouse=True)
def restore_mfa_foundation():
    _cleanup()
    upgrade_all(engine)
    try:
        yield
    finally:
        _cleanup()
        upgrade_latest(engine)


def _downgrade() -> None:
    _cleanup()
    if _catalog_is_applied():
        assert downgrade_latest(engine) == catalog_migration.VERSION
    if _integrity_is_applied():
        assert downgrade_latest(engine) == integrity_migration.VERSION
    if _ownership_is_applied():
        assert downgrade_latest(engine) == ownership_migration.VERSION
    if _recovery_is_applied():
        assert downgrade_latest(engine) == recovery_migration.VERSION
    if _is_applied():
        assert downgrade_latest(engine) == migration.VERSION
    assert not _is_applied()


def _insert_user(connection, suffix: str | None = None) -> int:
    unique = suffix or uuid4().hex
    return int(
        connection.execute(
            text(
                """
                INSERT INTO users
                    (full_name, email, password_hash, role, is_active,
                     created_at, updated_at)
                VALUES
                    ('R5.1 Synthetic', :email, :password_hash, 'USER', TRUE,
                     CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
                RETURNING id
                """
            ),
            {
                "email": f"{PREFIX}{unique}@example.test",
                "password_hash": SYNTHETIC_PASSWORD_HASH,
            },
        ).scalar_one()
    )


def _insert_factor(
    connection,
    user_id: int,
    *,
    confirmed: bool,
    suffix: str,
) -> int:
    return int(
        connection.execute(
            text(
                """
                INSERT INTO mfa_factors
                    (user_id, factor_type, protected_secret, secret_key_version,
                     display_label, enrollment_expires_at, confirmed_at)
                VALUES
                    (:user_id, 'TOTP', :secret, 1, :label,
                     CASE WHEN :confirmed THEN NULL
                          ELSE CURRENT_TIMESTAMP + INTERVAL '10 minutes' END,
                     CASE WHEN :confirmed THEN CURRENT_TIMESTAMP ELSE NULL END)
                RETURNING id
                """
            ),
            {
                "user_id": user_id,
                "secret": f"synthetic-ciphertext-{suffix}".encode(),
                "label": suffix,
                "confirmed": confirmed,
            },
        ).scalar_one()
    )


def test_fifth_upgrade_is_ordered_idempotent_and_migration_owned():
    _downgrade()
    assert "mfa_authentication_challenges" not in inspect(engine).get_table_names()
    assert upgrade_all(engine) == [
        migration.VERSION,
        recovery_migration.VERSION,
        ownership_migration.VERSION,
        integrity_migration.VERSION,
        catalog_migration.VERSION,
    ]
    assert upgrade_all(engine) == []
    assert "mfa_authentication_challenges" in inspect(engine).get_table_names()

    from app.db.init_db import create_schema

    assert downgrade_latest(engine) == catalog_migration.VERSION
    assert downgrade_latest(engine) == integrity_migration.VERSION
    assert downgrade_latest(engine) == ownership_migration.VERSION
    assert downgrade_latest(engine) == recovery_migration.VERSION
    assert downgrade_latest(engine) == migration.VERSION
    create_schema()
    assert "mfa_authentication_challenges" not in inspect(engine).get_table_names()


def test_schema_contains_replay_lifecycle_challenge_and_mfa_abuse_controls():
    inspector = inspect(engine)
    factor_columns = {item["name"] for item in inspector.get_columns("mfa_factors")}
    session_columns = {
        item["name"] for item in inspector.get_columns("authentication_sessions")
    }
    factor_checks = {
        item["name"] for item in inspector.get_check_constraints("mfa_factors")
    }
    challenge_checks = {
        item["name"]
        for item in inspector.get_check_constraints("mfa_authentication_challenges")
    }
    factor_indexes = {
        item["name"] for item in inspector.get_indexes("mfa_factors")
    }
    recovery_indexes = {
        item["name"] for item in inspector.get_indexes("mfa_recovery_codes")
    }
    assert {"enrollment_expires_at", "last_accepted_timestep"} <= factor_columns
    assert "mfa_verified_at" in session_columns
    assert {
        "ck_mfa_factor_secret_pair",
        "ck_mfa_factor_lifecycle",
        "ck_mfa_factor_timestamps",
        "ck_mfa_factor_last_timestep",
    } <= factor_checks
    assert {
        "ck_mfa_challenge_digest",
        "ck_mfa_challenge_attempts",
        "ck_mfa_challenge_expiry",
        "ck_mfa_challenge_terminal",
        "ck_mfa_challenge_session_purpose",
    } <= challenge_checks
    assert "uq_mfa_factors_active_user" in factor_indexes
    assert "ix_mfa_recovery_codes_factor_id" in recovery_indexes


def test_factor_lifecycle_active_uniqueness_erasure_and_replay_constraints():
    with engine.begin() as connection:
        user_id = _insert_user(connection, "factor")
        pending_id = _insert_factor(
            connection, user_id, confirmed=False, suffix="pending"
        )
        active_id = _insert_factor(
            connection, user_id, confirmed=True, suffix="active"
        )
        connection.execute(
            text(
                "UPDATE mfa_factors SET last_accepted_timestep = 123456 "
                "WHERE id = :id"
            ),
            {"id": active_id},
        )
        connection.execute(
            text(
                "UPDATE mfa_factors SET disabled_at = CURRENT_TIMESTAMP, "
                "protected_secret = NULL, secret_key_version = NULL WHERE id = :id"
            ),
            {"id": active_id},
        )
        assert connection.execute(
            text(
                "SELECT protected_secret IS NULL AND secret_key_version IS NULL "
                "FROM mfa_factors WHERE id = :id"
            ),
            {"id": active_id},
        ).scalar_one()
        connection.execute(
            text("DELETE FROM mfa_factors WHERE id = :id"), {"id": pending_id}
        )

    with engine.begin() as connection:
        user_id = connection.execute(
            text("SELECT id FROM users WHERE email = :email"),
            {"email": f"{PREFIX}factor@example.test"},
        ).scalar_one()
        _insert_factor(connection, int(user_id), confirmed=True, suffix="replacement")

    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            user_id = connection.execute(
                text("SELECT id FROM users WHERE email = :email"),
                {"email": f"{PREFIX}factor@example.test"},
            ).scalar_one()
            _insert_factor(connection, int(user_id), confirmed=True, suffix="duplicate")

    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            factor_id = connection.execute(
                text(
                    "SELECT id FROM mfa_factors WHERE user_id = "
                    "(SELECT id FROM users WHERE email = :email) AND disabled_at IS NULL"
                ),
                {"email": f"{PREFIX}factor@example.test"},
            ).scalar_one()
            connection.execute(
                text(
                    "UPDATE mfa_factors SET last_accepted_timestep = -1 WHERE id = :id"
                ),
                {"id": factor_id},
            )


def test_sessions_challenges_recovery_codes_and_abuse_buckets_enforce_contracts():
    now = datetime(2026, 12, 3, 12, tzinfo=UTC)
    with engine.begin() as connection:
        user_id = _insert_user(connection, "contracts")
        factor_id = _insert_factor(
            connection, user_id, confirmed=True, suffix="contracts"
        )
        connection.execute(
            text(
                """
                INSERT INTO authentication_sessions
                    (id, user_id, refresh_family_id, refresh_token_hash,
                     security_version, assurance_level, expires_at,
                     mfa_verified_at, mfa_proof_type, created_at)
                VALUES
                    (:id, :user_id, :family, :digest, 0, 'MFA', :expires,
                     :now, 'LEGACY_UNKNOWN', :now)
                """
            ),
            {
                "id": f"{PREFIX}session",
                "user_id": user_id,
                "family": f"{PREFIX}family",
                "digest": "9" * 64,
                "expires": now + timedelta(days=1),
                "now": now,
            },
        )
        connection.execute(
            text(
                """
                INSERT INTO mfa_authentication_challenges
                    (user_id, factor_id, authentication_session_id, purpose,
                     token_hash, attempt_count, security_version,
                     expires_at, created_at)
                VALUES
                    (:user_id, :factor_id, :session_id, 'STEP_UP',
                     :digest, 0, 0, :expires, :created)
                """
            ),
            {
                "user_id": user_id,
                "factor_id": factor_id,
                "session_id": f"{PREFIX}session",
                "digest": "a" * 64,
                "expires": now + timedelta(minutes=5),
                "created": now,
            },
        )
        connection.execute(
            text(
                """
                INSERT INTO mfa_recovery_codes
                    (user_id, factor_id, code_hash, created_at, used_at)
                VALUES (:user_id, :factor_id, :digest, :created, :used)
                """
            ),
            {
                "user_id": user_id,
                "factor_id": factor_id,
                "digest": "b" * 64,
                "created": now,
                "used": now + timedelta(seconds=1),
            },
        )
        for scope, digest_character in (
            ("ACCOUNT", "c"),
            ("NETWORK", "d"),
            ("CHALLENGE", "e"),
        ):
            connection.execute(
                text(
                    """
                    INSERT INTO authentication_abuse_buckets
                        (scope, action, identifier_digest, window_started_at,
                         window_expires_at, attempt_count, created_at, updated_at)
                    VALUES (:scope, 'MFA', :digest, :started, :expires, 1,
                            :started, :started)
                    """
                ),
                {
                    "scope": scope,
                    "digest": digest_character * 64,
                    "started": now,
                    "expires": now + timedelta(minutes=15),
                },
            )

    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO authentication_abuse_buckets
                        (scope, action, identifier_digest, window_started_at,
                         window_expires_at, attempt_count)
                    VALUES ('SESSION', 'MFA', :digest, CURRENT_TIMESTAMP,
                            CURRENT_TIMESTAMP + INTERVAL '15 minutes', 1)
                    """
                ),
                {"digest": "f" * 64},
            )


def test_historical_rows_block_upgrade_without_conversion_or_data_loss():
    _downgrade()
    with engine.begin() as connection:
        user_id = _insert_user(connection, "historical")
        connection.execute(
            text(
                """
                INSERT INTO mfa_factors
                    (user_id, factor_type, protected_secret, secret_key_version)
                VALUES (:user_id, 'TOTP', :secret, 1)
                """
            ),
            {"user_id": user_id, "secret": b"synthetic-legacy-ciphertext"},
        )
    with engine.connect() as connection:
        assessment = migration.preflight(connection)
    assert assessment["historical_mfa_records_require_review"] == 1
    with pytest.raises(
        MigrationSafetyError, match="historical_mfa_records_require_review"
    ):
        upgrade_all(engine)
    with engine.connect() as connection:
        assert connection.execute(text("SELECT COUNT(*) FROM mfa_factors")).scalar_one() == 1
    _cleanup()
    assert upgrade_all(engine) == [
        migration.VERSION,
        recovery_migration.VERSION,
        ownership_migration.VERSION,
        integrity_migration.VERSION,
        catalog_migration.VERSION,
    ]


def test_upgrade_rollback_and_guarded_downgrade_restore_schema_state():
    _downgrade()
    connection = engine.connect()
    transaction = connection.begin()
    try:
        assert not any(migration.preflight(connection).values())
        migration.upgrade(connection)
        assert "mfa_verified_at" in {
            item["name"] for item in inspect(connection).get_columns("authentication_sessions")
        }
    finally:
        transaction.rollback()
        connection.close()
    assert "mfa_verified_at" not in {
        item["name"] for item in inspect(engine).get_columns("authentication_sessions")
    }
    assert upgrade_all(engine) == [
        migration.VERSION,
        recovery_migration.VERSION,
        ownership_migration.VERSION,
        integrity_migration.VERSION,
        catalog_migration.VERSION,
    ]

    with engine.begin() as connection:
        user_id = _insert_user(connection, "downgrade")
        _insert_factor(connection, user_id, confirmed=False, suffix="downgrade")
    assert downgrade_latest(engine) == catalog_migration.VERSION
    assert downgrade_latest(engine) == integrity_migration.VERSION
    assert downgrade_latest(engine) == ownership_migration.VERSION
    assert downgrade_latest(engine) == recovery_migration.VERSION
    with pytest.raises(MigrationSafetyError, match="MFA structures are in use"):
        downgrade_latest(engine)
    assert _is_applied()
    _cleanup()
    assert downgrade_latest(engine) == migration.VERSION
