from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import uuid4

import pytest
from sqlalchemy import event, inspect, text
from sqlalchemy.exc import IntegrityError

from app.db.database import engine
from app.db.migrations.runner import (
    downgrade_latest,
    migration_preflight,
    migration_status,
    upgrade_all as upgrade_latest,
)
from app.db.migrations.runner_types import MigrationSafetyError
from app.db.migrations.versions import (
    v20261201_01_verification_delivery_fencing as migration,
)
from app.db.migrations.versions import (
    v20261201_02_authentication_session_security as session_migration,
)
from app.db.migrations.versions import v20261203_01_mfa_foundation as mfa_migration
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


PREFIX = "phase03-b32-"


def _is_applied() -> bool:
    return any(
        item.version == migration.VERSION and item.applied
        for item in migration_status(engine)
    )


def _session_migration_is_applied() -> bool:
    return any(
        item.version == session_migration.VERSION and item.applied
        for item in migration_status(engine)
    )


def _mfa_migration_is_applied() -> bool:
    return any(
        item.version == mfa_migration.VERSION and item.applied
        for item in migration_status(engine)
    )


def _recovery_migration_is_applied() -> bool:
    return any(
        item.version == recovery_migration.VERSION and item.applied
        for item in migration_status(engine)
    )


def _ownership_migration_is_applied() -> bool:
    return any(
        item.version == ownership_migration.VERSION and item.applied
        for item in migration_status(engine)
    )


def _integrity_migration_is_applied() -> bool:
    return any(
        item.version == integrity_migration.VERSION and item.applied
        for item in migration_status(engine)
    )


def _catalog_migration_is_applied() -> bool:
    return any(
        item.version == catalog_migration.VERSION and item.applied
        for item in migration_status(engine)
    )


def _cleanup() -> None:
    tables = set(inspect(engine).get_table_names())
    if "users" not in tables:
        return
    with engine.begin() as connection:
        from tests.session_helpers import remove_default_r13_subject_states_by_email

        remove_default_r13_subject_states_by_email(connection, f"{PREFIX}%")
        connection.execute(
            text("DELETE FROM users WHERE email LIKE :prefix"),
            {"prefix": f"{PREFIX}%"},
        )


def _restore_latest() -> None:
    _cleanup()
    upgrade_all(engine)


@pytest.fixture(autouse=True)
def restore_delivery_schema():
    _restore_latest()
    try:
        yield
    finally:
        _cleanup()
        upgrade_latest(engine)


def _downgrade_b32() -> None:
    _cleanup()
    if _catalog_migration_is_applied():
        assert downgrade_latest(engine) == catalog_migration.VERSION
    if _integrity_migration_is_applied():
        assert downgrade_latest(engine) == integrity_migration.VERSION
    if _ownership_migration_is_applied():
        assert downgrade_latest(engine) == ownership_migration.VERSION
    if _recovery_migration_is_applied():
        assert downgrade_latest(engine) == recovery_migration.VERSION
    if _mfa_migration_is_applied():
        assert downgrade_latest(engine) == mfa_migration.VERSION
    if _session_migration_is_applied():
        assert downgrade_latest(engine) == session_migration.VERSION
    if _is_applied():
        assert downgrade_latest(engine) == migration.VERSION
    assert not _is_applied()


def _create_challenge(connection, suffix: str | None = None) -> tuple[int, int, int]:
    unique = suffix or uuid4().hex
    email = f"{PREFIX}{unique}@example.test"
    user_id = int(
        connection.execute(
            text(
                """
                INSERT INTO users
                    (full_name, email, password_hash, role, is_active,
                     created_at, updated_at)
                VALUES
                    ('Phase 03 B3.2 Synthetic', :email, :password_hash, 'USER',
                     TRUE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
                RETURNING id
                """
            ),
            {"email": email, "password_hash": SYNTHETIC_PASSWORD_HASH},
        ).scalar_one()
    )
    identity_id = int(
        connection.execute(
            text(
                """
                INSERT INTO email_identities
                    (user_id, email, normalized_email, is_primary)
                VALUES (:user_id, :email, :email, TRUE)
                RETURNING id
                """
            ),
            {"user_id": user_id, "email": email},
        ).scalar_one()
    )
    digest = sha256(f"synthetic-{unique}".encode()).hexdigest()
    challenge_id = int(
        connection.execute(
            text(
                """
                INSERT INTO verification_challenges
                    (user_id, email_identity_id, purpose, token_hash, expires_at)
                VALUES
                    (:user_id, :identity_id, 'verify_email', :digest,
                     CURRENT_TIMESTAMP + INTERVAL '15 minutes')
                RETURNING id
                """
            ),
            {
                "user_id": user_id,
                "identity_id": identity_id,
                "digest": digest,
            },
        ).scalar_one()
    )
    return user_id, identity_id, challenge_id


def _insert_legacy_intent(
    connection,
    challenge_id: int,
    status: str,
    *,
    attempt_count: int = 0,
    protected_payload: bytes | None = None,
    payload_key_version: int | None = None,
    next_attempt_at: datetime | None = None,
    sent_at: datetime | None = None,
) -> int:
    return int(
        connection.execute(
            text(
                """
                INSERT INTO verification_delivery_intents
                    (challenge_id, deduplication_key, status, attempt_count,
                     next_attempt_at, protected_payload, payload_key_version,
                     sent_at)
                VALUES
                    (:challenge_id, :deduplication_key, :status, :attempt_count,
                     :next_attempt_at, :protected_payload, :payload_key_version,
                     :sent_at)
                RETURNING id
                """
            ),
            {
                "challenge_id": challenge_id,
                "deduplication_key": f"delivery-{uuid4().hex}",
                "status": status,
                "attempt_count": attempt_count,
                "next_attempt_at": next_attempt_at,
                "protected_payload": protected_payload,
                "payload_key_version": payload_key_version,
                "sent_at": sent_at,
            },
        ).scalar_one()
    )


def _insert_b32_intent(connection, challenge_id: int, **overrides) -> int:
    values = {
        "challenge_id": challenge_id,
        "deduplication_key": f"delivery-{uuid4().hex}",
        "status": "CANCELLED",
        "attempt_count": 0,
        "lease_owner": None,
        "lease_generation": 0,
        "lease_expires_at": None,
        "next_attempt_at": None,
        "protected_payload": None,
        "payload_key_version": None,
        "sent_at": None,
    }
    values.update(overrides)
    return int(
        connection.execute(
            text(
                """
                INSERT INTO verification_delivery_intents
                    (challenge_id, deduplication_key, status, attempt_count,
                     lease_owner, lease_generation, lease_expires_at,
                     next_attempt_at, protected_payload, payload_key_version,
                     sent_at)
                VALUES
                    (:challenge_id, :deduplication_key, :status, :attempt_count,
                     :lease_owner, :lease_generation, :lease_expires_at,
                     :next_attempt_at, :protected_payload, :payload_key_version,
                     :sent_at)
                RETURNING id
                """
            ),
            values,
        ).scalar_one()
    )


def test_clean_upgrade_schema_ledger_and_repeat_upgrade_are_idempotent():
    _downgrade_b32()

    assert upgrade_all(engine) == [
        migration.VERSION,
        session_migration.VERSION,
        mfa_migration.VERSION,
        recovery_migration.VERSION,
        ownership_migration.VERSION,
        integrity_migration.VERSION,
        catalog_migration.VERSION,
    ]
    assert upgrade_all(engine) == []
    assert _is_applied()

    inspector = inspect(engine)
    columns = {item["name"]: item for item in inspector.get_columns(
        "verification_delivery_intents"
    )}
    checks = {item["name"] for item in inspector.get_check_constraints(
        "verification_delivery_intents"
    )}
    indexes = {
        item["name"]: tuple(item.get("column_names") or ())
        for item in inspector.get_indexes("verification_delivery_intents")
    }
    assert columns["lease_owner"]["nullable"] is True
    assert columns["lease_generation"]["nullable"] is False
    assert {
        "ck_verification_delivery_status",
        "ck_verification_delivery_lease_generation",
        "ck_verification_delivery_lease_state",
        "ck_verification_delivery_lifecycle",
        "ck_verification_delivery_deduplication_key",
    } <= checks
    assert indexes["ix_verification_delivery_claim"] == (
        "status",
        "next_attempt_at",
        "id",
    )
    assert indexes["ix_verification_delivery_lease_expiry"] == (
        "lease_expires_at",
        "id",
    )


def test_safe_terminal_legacy_states_map_without_changing_ownership():
    _downgrade_b32()
    now = datetime.now(UTC)
    with engine.begin() as connection:
        records = []
        for status in ("FAILED", "SENT", "CANCELLED"):
            user_id, identity_id, challenge_id = _create_challenge(connection)
            intent_id = _insert_legacy_intent(
                connection,
                challenge_id,
                status,
                attempt_count=1,
                sent_at=now if status == "SENT" else None,
            )
            records.append((user_id, identity_id, challenge_id, intent_id))

    assert upgrade_all(engine) == [
        migration.VERSION,
        session_migration.VERSION,
        mfa_migration.VERSION,
        recovery_migration.VERSION,
        ownership_migration.VERSION,
        integrity_migration.VERSION,
        catalog_migration.VERSION,
    ]
    with engine.connect() as connection:
        statuses = connection.execute(
            text(
                "SELECT id, status FROM verification_delivery_intents "
                "ORDER BY id"
            )
        ).all()
        ownership = connection.execute(
            text(
                """
                SELECT intent.id, challenge.user_id, challenge.email_identity_id
                FROM verification_delivery_intents AS intent
                JOIN verification_challenges AS challenge
                  ON challenge.id = intent.challenge_id
                ORDER BY intent.id
                """
            )
        ).all()

    expected_status = {
        records[0][3]: "FAILED_REVIEW",
        records[1][3]: "SENT",
        records[2][3]: "CANCELLED",
    }
    assert {row.id: row.status for row in statuses} == expected_status
    assert [tuple(row) for row in ownership] == [
        (intent_id, user_id, identity_id)
        for user_id, identity_id, _challenge_id, intent_id in records
    ]


@pytest.mark.parametrize(
    "status,extra,category",
    (
        ("SENDING", {}, "legacy_sending_rows"),
        ("PENDING", {}, "unsafe_lifecycle_rows"),
        ("RETRY", {"next_attempt_at": datetime.now(UTC)}, "unsafe_lifecycle_rows"),
        (
            "FAILED",
            {"protected_payload": b"synthetic-ciphertext", "payload_key_version": 1},
            "protected_payload_rows",
        ),
    ),
)
def test_unsafe_legacy_rows_block_before_schema_or_ledger_mutation(
    status: str, extra: dict, category: str
):
    _downgrade_b32()
    with engine.begin() as connection:
        _user_id, _identity_id, challenge_id = _create_challenge(connection)
        _insert_legacy_intent(connection, challenge_id, status, **extra)

    assessment = migration_preflight(engine)[migration.VERSION]
    assert assessment[category] == 1
    with pytest.raises(MigrationSafetyError, match=category):
        upgrade_all(engine)
    assert not _is_applied()
    assert "lease_owner" not in {
        item["name"]
        for item in inspect(engine).get_columns("verification_delivery_intents")
    }


def test_unknown_status_and_mismatched_constraint_are_reported_without_mutation():
    _downgrade_b32()
    connection = engine.connect()
    transaction = connection.begin()
    try:
        connection.execute(
            text(
                "ALTER TABLE verification_delivery_intents "
                "DROP CONSTRAINT ck_verification_delivery_status"
            )
        )
        connection.execute(
            text(
                """
                ALTER TABLE verification_delivery_intents
                ADD CONSTRAINT ck_verification_delivery_status
                CHECK (status IN ('PENDING', 'SENDING', 'SENT', 'RETRY',
                                  'FAILED', 'CANCELLED', 'UNKNOWN'))
                """
            )
        )
        _user_id, _identity_id, challenge_id = _create_challenge(connection)
        _insert_legacy_intent(connection, challenge_id, "UNKNOWN")
        assessment = migration.preflight(connection)
        assert assessment["unknown_status_rows"] == 1
        assert assessment["incompatible_delivery_schema"] == 1
        assert "lease_owner" not in {
            item["name"]
            for item in inspect(connection).get_columns(
                "verification_delivery_intents"
            )
        }
    finally:
        transaction.rollback()
        connection.close()


def test_lifecycle_and_fencing_constraints_reject_invalid_rows():
    with engine.begin() as connection:
        _user_id, _identity_id, challenge_id = _create_challenge(connection)

    invalid_rows = (
        {"status": "UNKNOWN"},
        {
            "status": "PENDING",
            "next_attempt_at": datetime.now(UTC),
        },
        {
            "status": "LEASED",
            "attempt_count": 1,
            "lease_generation": 1,
            "lease_expires_at": datetime.now(UTC) + timedelta(minutes=1),
            "protected_payload": b"synthetic-ciphertext",
            "payload_key_version": 1,
        },
        {
            "status": "LEASED",
            "attempt_count": 1,
            "lease_owner": "worker-a",
            "lease_generation": 0,
            "lease_expires_at": datetime.now(UTC) + timedelta(minutes=1),
            "protected_payload": b"synthetic-ciphertext",
            "payload_key_version": 1,
        },
        {"status": "FAILED_REVIEW", "sent_at": datetime.now(UTC)},
        {"status": "CANCELLED", "lease_generation": -1},
    )
    for values in invalid_rows:
        with pytest.raises(IntegrityError), engine.begin() as connection:
            _insert_b32_intent(connection, challenge_id, **values)

    with engine.begin() as connection:
        intent_id = _insert_b32_intent(
            connection,
            challenge_id,
            status="LEASED",
            attempt_count=1,
            lease_owner="worker-a",
            lease_generation=1,
            lease_expires_at=datetime.now(UTC) + timedelta(minutes=1),
            protected_payload=b"synthetic-ciphertext",
            payload_key_version=1,
        )

    for statement in (
        "UPDATE verification_delivery_intents SET lease_owner = '   ' WHERE id = :id",
        "UPDATE verification_delivery_intents SET lease_generation = 0 WHERE id = :id",
    ):
        with pytest.raises(IntegrityError), engine.begin() as connection:
            connection.execute(text(statement), {"id": intent_id})

    with engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT lease_owner, lease_generation "
                "FROM verification_delivery_intents WHERE id = :id"
            ),
            {"id": intent_id},
        ).one()
    assert tuple(row) == ("worker-a", 1)


def test_forced_failure_rolls_back_first_ddl_mapping_and_ledger():
    _downgrade_b32()

    def fail_after_first_change(
        _connection, _cursor, statement, _parameters, _context, _executemany
    ):
        if "ADD COLUMN lease_generation" in statement:
            raise RuntimeError("synthetic B3.2 interruption")

    event.listen(engine, "before_cursor_execute", fail_after_first_change)
    try:
        with pytest.raises(RuntimeError, match="synthetic B3.2 interruption"):
            upgrade_all(engine)
    finally:
        event.remove(engine, "before_cursor_execute", fail_after_first_change)

    assert not _is_applied()
    columns = {
        item["name"]
        for item in inspect(engine).get_columns("verification_delivery_intents")
    }
    assert "lease_owner" not in columns
    assert "lease_generation" not in columns
    assert upgrade_all(engine) == [
        migration.VERSION,
        session_migration.VERSION,
        mfa_migration.VERSION,
        recovery_migration.VERSION,
        ownership_migration.VERSION,
        integrity_migration.VERSION,
        catalog_migration.VERSION,
    ]


def test_concurrent_runners_serialize_and_apply_b32_once():
    _downgrade_b32()
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: upgrade_all(engine), range(2)))
    assert sorted(len(result) for result in results) == [0, 7]
    assert sum(migration.VERSION in result for result in results) == 1
    assert sum(session_migration.VERSION in result for result in results) == 1
    assert sum(mfa_migration.VERSION in result for result in results) == 1
    assert sum(recovery_migration.VERSION in result for result in results) == 1
    assert sum(ownership_migration.VERSION in result for result in results) == 1
    assert sum(integrity_migration.VERSION in result for result in results) == 1
    assert sum(catalog_migration.VERSION in result for result in results) == 1


def test_downgrade_is_empty_table_only_and_restores_exact_legacy_shape():
    assert downgrade_latest(engine) == catalog_migration.VERSION
    assert downgrade_latest(engine) == integrity_migration.VERSION
    assert downgrade_latest(engine) == ownership_migration.VERSION
    assert downgrade_latest(engine) == recovery_migration.VERSION
    assert downgrade_latest(engine) == mfa_migration.VERSION
    assert downgrade_latest(engine) == session_migration.VERSION
    with engine.begin() as connection:
        user_id, _identity_id, challenge_id = _create_challenge(connection)
        _insert_b32_intent(connection, challenge_id, status="CANCELLED")

    with pytest.raises(
        MigrationSafetyError,
        match="verification delivery intents exist",
    ):
        downgrade_latest(engine)
    assert _is_applied()

    with engine.begin() as connection:
        from tests.session_helpers import remove_default_r13_subject_states

        remove_default_r13_subject_states(connection, [user_id])
        connection.execute(text("DELETE FROM users WHERE id = :id"), {"id": user_id})
    assert downgrade_latest(engine) == migration.VERSION
    inspector = inspect(engine)
    assert "verification_delivery_intents" in inspector.get_table_names()
    columns = {
        item["name"]
        for item in inspector.get_columns("verification_delivery_intents")
    }
    assert "lease_owner" not in columns
    assert "lease_generation" not in columns
    status_sql = next(
        item["sqltext"]
        for item in inspector.get_check_constraints(
            "verification_delivery_intents"
        )
        if item["name"] == "ck_verification_delivery_status"
    )
    assert "SENDING" in status_sql
    assert "FAILED_REVIEW" not in status_sql
    assert upgrade_all(engine) == [
        migration.VERSION,
        session_migration.VERSION,
        mfa_migration.VERSION,
        recovery_migration.VERSION,
        ownership_migration.VERSION,
        integrity_migration.VERSION,
        catalog_migration.VERSION,
    ]
