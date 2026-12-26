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
from app.db.migrations.versions import (
    v20261203_02_mfa_privileged_recovery as migration,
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
from app.models.identity import (
    AdministratorMfaBootstrapCredential,
    AuthenticationSession,
    MfaAuthenticationChallenge,
    MfaRecoveryCode,
)
from tests.synthetic_identity import SYNTHETIC_PASSWORD_HASH
from tests.migration_test_helpers import upgrade_catalog_history as upgrade_all


PREFIX = "phase03-r54b-"


def _is_applied() -> bool:
    return any(
        item.version == migration.VERSION and item.applied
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
        if "administrator_mfa_bootstrap_credentials" in tables:
            connection.execute(
                text(
                    "DELETE FROM administrator_mfa_bootstrap_credentials "
                    "WHERE user_id IN (SELECT id FROM users WHERE email LIKE :prefix)"
                ),
                {"prefix": f"{PREFIX}%"},
            )
        if "mfa_authentication_challenges" in tables:
            connection.execute(
                text(
                    "DELETE FROM mfa_authentication_challenges "
                    "WHERE user_id IN (SELECT id FROM users WHERE email LIKE :prefix)"
                ),
                {"prefix": f"{PREFIX}%"},
            )
        if "mfa_recovery_codes" in tables:
            connection.execute(
                text(
                    "DELETE FROM mfa_recovery_codes "
                    "WHERE user_id IN (SELECT id FROM users WHERE email LIKE :prefix)"
                ),
                {"prefix": f"{PREFIX}%"},
            )
        if "mfa_factors" in tables:
            connection.execute(
                text(
                    "DELETE FROM mfa_factors "
                    "WHERE user_id IN (SELECT id FROM users WHERE email LIKE :prefix)"
                ),
                {"prefix": f"{PREFIX}%"},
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
def restore_latest_schema():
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
    if _is_applied():
        assert downgrade_latest(engine) == migration.VERSION
    assert not _is_applied()


def _insert_user(connection, suffix: str, *, security_version: int = 0) -> int:
    return int(
        connection.execute(
            text(
                """
                INSERT INTO users
                    (full_name, email, password_hash, role, is_active,
                     security_version, created_at, updated_at)
                VALUES
                    ('R5.4b Synthetic', :email, :password_hash, 'ADMIN', TRUE,
                     :security_version, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
                RETURNING id
                """
            ),
            {
                "email": f"{PREFIX}{suffix}-{uuid4().hex}@example.test",
                "password_hash": SYNTHETIC_PASSWORD_HASH,
                "security_version": security_version,
            },
        ).scalar_one()
    )


def _insert_factor(connection, user_id: int, suffix: str, *, disabled: bool = False) -> int:
    return int(
        connection.execute(
            text(
                """
                INSERT INTO mfa_factors
                    (user_id, factor_type, protected_secret, secret_key_version,
                     display_label, confirmed_at, disabled_at, created_at)
                VALUES
                    (:user_id, 'TOTP', CASE WHEN :disabled THEN NULL ELSE :secret END,
                     CASE WHEN :disabled THEN NULL ELSE 1 END, :label,
                     :confirmed_at, CASE WHEN :disabled THEN :disabled_at ELSE NULL END,
                     :created_at)
                RETURNING id
                """
            ),
            {
                "user_id": user_id,
                "disabled": disabled,
                "secret": f"synthetic-{suffix}".encode(),
                "label": suffix,
                "created_at": datetime(2026, 12, 3, 10, tzinfo=UTC),
                "confirmed_at": datetime(2026, 12, 3, 10, 1, tzinfo=UTC),
                "disabled_at": datetime(2026, 12, 3, 10, 2, tzinfo=UTC),
            },
        ).scalar_one()
    )


def _insert_code(connection, user_id: int, factor_id: int, digest_char: str) -> int:
    return int(
        connection.execute(
            text(
                """
                INSERT INTO mfa_recovery_codes
                    (user_id, factor_id, code_hash, created_at)
                VALUES (:user_id, :factor_id, :digest, :created_at)
                RETURNING id
                """
            ),
            {
                "user_id": user_id,
                "factor_id": factor_id,
                "digest": digest_char * 64,
                "created_at": datetime(2026, 12, 3, 10, 1, tzinfo=UTC),
            },
        ).scalar_one()
    )


def _insert_recovery_challenge(
    connection,
    *,
    user_id: int,
    factor_id: int,
    code_id: int,
    digest_char: str,
    terminal: bool = False,
) -> int:
    created = datetime(2026, 12, 3, 10, 3, tzinfo=UTC)
    return int(
        connection.execute(
            text(
                """
                INSERT INTO mfa_authentication_challenges
                    (user_id, factor_id, recovery_code_id, purpose, token_hash,
                     attempt_count, security_version, expires_at, invalidated_at,
                     created_at)
                VALUES
                    (:user_id, :factor_id, :code_id, 'RECOVERY', :digest,
                     0, 0, :expires_at, :invalidated_at, :created_at)
                RETURNING id
                """
            ),
            {
                "user_id": user_id,
                "factor_id": factor_id,
                "code_id": code_id,
                "digest": digest_char * 64,
                "created_at": created,
                "expires_at": created + timedelta(minutes=5),
                "invalidated_at": created if terminal else None,
            },
        ).scalar_one()
    )


def _insert_bootstrap(
    connection,
    *,
    user_id: int,
    digest_char: str,
    factor_id: int | None = None,
    expires_minutes: int = 10,
) -> int:
    created = datetime(2026, 12, 3, 10, tzinfo=UTC)
    return int(
        connection.execute(
            text(
                """
                INSERT INTO administrator_mfa_bootstrap_credentials
                    (user_id, factor_id, credential_hash,
                     issued_security_version, attempt_count, expires_at, created_at)
                VALUES
                    (:user_id, :factor_id, :digest, 0, 0, :expires_at, :created_at)
                RETURNING id
                """
            ),
            {
                "user_id": user_id,
                "factor_id": factor_id,
                "digest": digest_char * 64,
                "expires_at": created + timedelta(minutes=expires_minutes),
                "created_at": created,
            },
        ).scalar_one()
    )


def test_sixth_upgrade_backfills_only_terminal_history_and_repeats_cleanly():
    _downgrade()
    now = datetime(2026, 12, 3, 10, 3, tzinfo=UTC)
    with engine.begin() as connection:
        user_id = _insert_user(connection, "legacy", security_version=7)
        factor_id = _insert_factor(connection, user_id, "legacy", disabled=True)
        _insert_code(connection, user_id, factor_id, "1")
        connection.execute(
            text(
                """
                INSERT INTO authentication_sessions
                    (id, user_id, refresh_family_id, refresh_token_hash,
                     security_version, assurance_level, expires_at,
                     mfa_verified_at, created_at)
                VALUES
                    (:id, :user_id, :family, :digest, 7, 'MFA', :expires,
                     :verified, :created)
                """
            ),
            {
                "id": f"{PREFIX}legacy-session",
                "user_id": user_id,
                "family": f"{PREFIX}legacy-family",
                "digest": "2" * 64,
                "expires": now + timedelta(days=1),
                "verified": now,
                "created": now,
            },
        )
        connection.execute(
            text(
                """
                INSERT INTO mfa_authentication_challenges
                    (user_id, factor_id, purpose, token_hash, attempt_count,
                     expires_at, invalidated_at, created_at)
                VALUES
                    (:user_id, :factor_id, 'LOGIN', :digest, 0,
                     :expires, :invalidated, :created)
                """
            ),
            {
                "user_id": user_id,
                "factor_id": factor_id,
                "digest": "3" * 64,
                "expires": now + timedelta(minutes=5),
                "invalidated": now,
                "created": now,
            },
        )

    assert upgrade_all(engine) == [
        migration.VERSION,
        ownership_migration.VERSION,
        integrity_migration.VERSION,
        catalog_migration.VERSION,
    ]
    assert upgrade_all(engine) == []
    with engine.connect() as connection:
        assert connection.execute(
            text(
                "SELECT mfa_proof_type FROM authentication_sessions WHERE id = :id"
            ),
            {"id": f"{PREFIX}legacy-session"},
        ).scalar_one() == "LEGACY_UNKNOWN"
        assert connection.execute(
            text(
                "SELECT security_version FROM mfa_authentication_challenges "
                "WHERE token_hash = :digest"
            ),
            {"digest": "3" * 64},
        ).scalar_one() == 7
        confirmed_at, disabled_at = connection.execute(
            text("SELECT confirmed_at, disabled_at FROM mfa_factors WHERE id = :id"),
            {"id": factor_id},
        ).one()
        assert confirmed_at is not None and disabled_at is not None


def test_preflight_blocks_live_or_unrepresentable_historical_challenges():
    _downgrade()
    now = datetime(2026, 12, 3, 10, tzinfo=UTC)
    with engine.begin() as connection:
        user_id = _insert_user(connection, "preflight")
        factor_id = _insert_factor(connection, user_id, "preflight")
        connection.execute(
            text(
                """
                INSERT INTO mfa_authentication_challenges
                    (user_id, factor_id, purpose, token_hash, attempt_count,
                     expires_at, created_at)
                VALUES (:user_id, :factor_id, 'LOGIN', :digest, 0,
                        :expires, :created)
                """
            ),
            {
                "user_id": user_id,
                "factor_id": factor_id,
                "digest": "4" * 64,
                "expires": now + timedelta(minutes=5),
                "created": now,
            },
        )
    with engine.connect() as connection:
        assessment = migration.preflight(connection)
    assert assessment["live_mfa_challenges_require_drain"] == 1
    with pytest.raises(MigrationSafetyError, match="live_mfa_challenges_require_drain"):
        upgrade_all(engine)

    with engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE mfa_authentication_challenges "
                "SET invalidated_at = created_at, purpose = 'RECOVERY' "
                "WHERE token_hash = :digest"
            ),
            {"digest": "4" * 64},
        )
    with engine.connect() as connection:
        assessment = migration.preflight(connection)
    assert assessment["live_mfa_challenges_require_drain"] == 0
    assert assessment["incompatible_challenge_history"] == 1
    with pytest.raises(MigrationSafetyError, match="incompatible_challenge_history"):
        upgrade_all(engine)
    with engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE mfa_authentication_challenges SET purpose = 'LOGIN' "
                "WHERE token_hash = :digest"
            ),
            {"digest": "4" * 64},
        )
    assert upgrade_all(engine) == [
        migration.VERSION,
        ownership_migration.VERSION,
        integrity_migration.VERSION,
        catalog_migration.VERSION,
    ]


def test_schema_and_orm_match_approved_columns_constraints_and_indexes():
    inspector = inspect(engine)
    assert "administrator_mfa_bootstrap_credentials" in inspector.get_table_names()
    assert "mfa_proof_type" in {
        item["name"] for item in inspector.get_columns("authentication_sessions")
    }
    assert "revoked_at" in {
        item["name"] for item in inspector.get_columns("mfa_recovery_codes")
    }
    assert {"security_version", "recovery_code_id"} <= {
        item["name"]
        for item in inspector.get_columns("mfa_authentication_challenges")
    }
    assert {
        "uq_mfa_challenges_live_recovery_user",
        "uq_mfa_challenges_live_recovery_code",
    } <= {
        item["name"]
        for item in inspector.get_indexes("mfa_authentication_challenges")
    }
    assert {
        "uq_admin_mfa_bootstrap_live_user",
        "uq_admin_mfa_bootstrap_factor",
        "ix_admin_mfa_bootstrap_user_expiration",
        "ix_admin_mfa_bootstrap_replacement",
    } <= {
        item["name"]
        for item in inspector.get_indexes("administrator_mfa_bootstrap_credentials")
    }
    assert AuthenticationSession.__table__.c.mfa_proof_type.type.length == 24
    assert MfaRecoveryCode.__table__.c.revoked_at.nullable
    assert not MfaAuthenticationChallenge.__table__.c.security_version.nullable
    assert AdministratorMfaBootstrapCredential.__table__.c.credential_hash.type.length == 64


def test_session_proof_shape_rejects_unclassified_or_invalid_assurance():
    now = datetime(2026, 12, 3, 10, tzinfo=UTC)
    with engine.begin() as connection:
        user_id = _insert_user(connection, "session-proof")

    def insert_session(suffix: str, assurance: str, verified, proof):
        with engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO authentication_sessions
                        (id, user_id, refresh_family_id, refresh_token_hash,
                         security_version, assurance_level, expires_at,
                         mfa_verified_at, mfa_proof_type, created_at)
                    VALUES
                        (:id, :user_id, :family, :digest, 0, :assurance,
                         :expires, :verified, :proof, :created)
                    """
                ),
                {
                    "id": f"{PREFIX}{suffix}",
                    "user_id": user_id,
                    "family": f"{PREFIX}family-{suffix}",
                    "digest": suffix[0] * 64,
                    "assurance": assurance,
                    "expires": now + timedelta(days=1),
                    "verified": verified,
                    "proof": proof,
                    "created": now,
                },
            )

    with pytest.raises(IntegrityError):
        insert_session("aaaa", "MFA", now, None)
    with pytest.raises(IntegrityError):
        insert_session("bbbb", "PASSWORD", None, "TOTP")
    with pytest.raises(IntegrityError):
        insert_session("cccc", "MFA", now, "EMAIL")
    insert_session("dddd", "MFA", now, "LEGACY_UNKNOWN")
    insert_session("eeee", "MFA", now, "RECOVERY_CODE")
    insert_session("ffff", "MFA", now, "TOTP")


def test_recovery_code_terminal_state_and_ownership_are_database_enforced():
    with engine.begin() as connection:
        first_user = _insert_user(connection, "recovery-owner-a")
        second_user = _insert_user(connection, "recovery-owner-b")
        first_factor = _insert_factor(connection, first_user, "owner-a")
        second_factor = _insert_factor(connection, second_user, "owner-b")
        code_id = _insert_code(connection, first_user, first_factor, "5")

    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE mfa_recovery_codes SET used_at = created_at, "
                    "revoked_at = created_at WHERE id = :id"
                ),
                {"id": code_id},
            )
    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO mfa_recovery_codes "
                    "(user_id, factor_id, code_hash, created_at) "
                    "VALUES (:user_id, :factor_id, :digest, CURRENT_TIMESTAMP)"
                ),
                {
                    "user_id": first_user,
                    "factor_id": second_factor,
                    "digest": "6" * 64,
                },
            )


def test_recovery_challenge_shape_ownership_and_live_uniqueness_are_enforced():
    with engine.begin() as connection:
        first_user = _insert_user(connection, "challenge-a")
        second_user = _insert_user(connection, "challenge-b")
        first_factor = _insert_factor(connection, first_user, "challenge-a")
        second_factor = _insert_factor(connection, second_user, "challenge-b")
        first_code = _insert_code(connection, first_user, first_factor, "7")
        second_code = _insert_code(connection, second_user, second_factor, "8")
        _insert_recovery_challenge(
            connection,
            user_id=first_user,
            factor_id=first_factor,
            code_id=first_code,
            digest_char="9",
        )

    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            _insert_recovery_challenge(
                connection,
                user_id=first_user,
                factor_id=first_factor,
                code_id=first_code,
                digest_char="a",
            )
    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            _insert_recovery_challenge(
                connection,
                user_id=first_user,
                factor_id=first_factor,
                code_id=second_code,
                digest_char="b",
            )
    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO mfa_authentication_challenges
                        (user_id, factor_id, purpose, token_hash, attempt_count,
                         security_version, expires_at, created_at)
                    VALUES (:user_id, :factor_id, 'RECOVERY', :digest, 0, 0,
                            CURRENT_TIMESTAMP + INTERVAL '5 minutes',
                            CURRENT_TIMESTAMP)
                    """
                ),
                {
                    "user_id": second_user,
                    "factor_id": second_factor,
                    "digest": "c" * 64,
                },
            )


def test_bootstrap_lifecycle_ownership_replacement_and_uniqueness_are_enforced():
    with engine.begin() as connection:
        first_user = _insert_user(connection, "bootstrap-a")
        second_user = _insert_user(connection, "bootstrap-b")
        first_factor = _insert_factor(connection, first_user, "bootstrap-a")
        second_factor = _insert_factor(connection, second_user, "bootstrap-b")
        first_id = _insert_bootstrap(
            connection, user_id=first_user, digest_char="d"
        )

    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            _insert_bootstrap(connection, user_id=first_user, digest_char="e")
    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            _insert_bootstrap(
                connection,
                user_id=second_user,
                factor_id=first_factor,
                digest_char="f",
            )
    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            _insert_bootstrap(
                connection,
                user_id=second_user,
                factor_id=second_factor,
                digest_char="0",
                expires_minutes=11,
            )
    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE administrator_mfa_bootstrap_credentials "
                    "SET consumed_at = created_at, revoked_at = created_at, "
                    "revocation_reason = 'OPERATOR_REVOKED' WHERE id = :id"
                ),
                {"id": first_id},
            )
    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE administrator_mfa_bootstrap_credentials "
                    "SET revoked_at = created_at, revocation_reason = 'INVALID' "
                    "WHERE id = :id"
                ),
                {"id": first_id},
            )
    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE administrator_mfa_bootstrap_credentials "
                    "SET replaced_by_id = id WHERE id = :id"
                ),
                {"id": first_id},
            )


def test_transaction_rollback_and_downgrade_guards_preserve_sensitive_state():
    _downgrade()
    connection = engine.connect()
    transaction = connection.begin()
    try:
        assert not any(migration.preflight(connection).values())
        migration.upgrade(connection)
        assert "administrator_mfa_bootstrap_credentials" in inspect(
            connection
        ).get_table_names()
    finally:
        transaction.rollback()
        connection.close()
    assert "administrator_mfa_bootstrap_credentials" not in inspect(
        engine
    ).get_table_names()
    assert upgrade_all(engine) == [
        migration.VERSION,
        ownership_migration.VERSION,
        integrity_migration.VERSION,
        catalog_migration.VERSION,
    ]
    assert downgrade_latest(engine) == catalog_migration.VERSION
    assert downgrade_latest(engine) == integrity_migration.VERSION
    assert downgrade_latest(engine) == ownership_migration.VERSION

    with engine.begin() as connection:
        user_id = _insert_user(connection, "downgrade")
        _insert_bootstrap(connection, user_id=user_id, digest_char="1")
    with pytest.raises(MigrationSafetyError, match="privileged MFA recovery state"):
        downgrade_latest(engine)
    assert _is_applied()

    _cleanup()
    with engine.begin() as connection:
        user_id = _insert_user(connection, "downgrade-revoked")
        factor_id = _insert_factor(connection, user_id, "downgrade-revoked")
        code_id = _insert_code(connection, user_id, factor_id, "3")
        connection.execute(
            text(
                "UPDATE mfa_recovery_codes SET revoked_at = created_at "
                "WHERE id = :id"
            ),
            {"id": code_id},
        )
    with pytest.raises(MigrationSafetyError, match="privileged MFA recovery state"):
        downgrade_latest(engine)

    _cleanup()
    with engine.begin() as connection:
        user_id = _insert_user(connection, "downgrade-challenge")
        factor_id = _insert_factor(connection, user_id, "downgrade-challenge")
        code_id = _insert_code(connection, user_id, factor_id, "4")
        _insert_recovery_challenge(
            connection,
            user_id=user_id,
            factor_id=factor_id,
            code_id=code_id,
            digest_char="5",
            terminal=True,
        )
    with pytest.raises(MigrationSafetyError, match="privileged MFA recovery state"):
        downgrade_latest(engine)

    _cleanup()
    with engine.begin() as connection:
        user_id = _insert_user(connection, "downgrade-proof")
        now = datetime(2026, 12, 3, 10, tzinfo=UTC)
        connection.execute(
            text(
                """
                INSERT INTO authentication_sessions
                    (id, user_id, refresh_family_id, refresh_token_hash,
                     security_version, assurance_level, expires_at,
                     mfa_verified_at, mfa_proof_type, created_at)
                VALUES (:id, :user_id, :family, :digest, 0, 'MFA', :expires,
                        :now, 'TOTP', :now)
                """
            ),
            {
                "id": f"{PREFIX}guarded-session",
                "user_id": user_id,
                "family": f"{PREFIX}guarded-family",
                "digest": "2" * 64,
                "expires": now + timedelta(days=1),
                "now": now,
            },
        )
    with pytest.raises(MigrationSafetyError, match="privileged MFA recovery state"):
        downgrade_latest(engine)
