from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Event
from uuid import uuid4

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.db.database import engine
from app.db.migrations.runner import (
    downgrade_latest,
    migration_status,
    upgrade_all as upgrade_latest,
)
from app.db.migrations.runner_types import MigrationSafetyError
from app.db.migrations.versions import (
    v20261201_02_authentication_session_security as migration,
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
from app.services.authentication_abuse_service import (
    cleanup_expired_buckets,
    digest_identifier,
    record_attempt,
)
from tests.synthetic_identity import SYNTHETIC_PASSWORD_HASH
from tests.migration_test_helpers import upgrade_catalog_history as upgrade_all


PREFIX = "phase03-r41-"
SECRET = "synthetic-r41-abuse-key-material-32-bytes-minimum"


def _is_applied() -> bool:
    return any(item.version == migration.VERSION and item.applied for item in migration_status(engine))


def _mfa_is_applied() -> bool:
    return any(
        item.version == mfa_migration.VERSION and item.applied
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
        if "authentication_abuse_buckets" in tables:
            connection.execute(text("DELETE FROM authentication_abuse_buckets"))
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
def restore_r41_schema():
    _cleanup()
    upgrade_all(engine)
    try:
        yield
    finally:
        _cleanup()
        upgrade_latest(engine)


def _downgrade_r41() -> None:
    _cleanup()
    if _catalog_is_applied():
        assert downgrade_latest(engine) == catalog_migration.VERSION
    if _integrity_is_applied():
        assert downgrade_latest(engine) == integrity_migration.VERSION
    if _ownership_is_applied():
        assert downgrade_latest(engine) == ownership_migration.VERSION
    if _recovery_is_applied():
        assert downgrade_latest(engine) == recovery_migration.VERSION
    if _mfa_is_applied():
        assert downgrade_latest(engine) == mfa_migration.VERSION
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
                    ('R4.1 Synthetic', :email, :password_hash, 'USER', TRUE,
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


def _insert_session(connection, user_id: int, suffix: str, digest: str) -> None:
    connection.execute(
        text(
            """
            INSERT INTO authentication_sessions
                (id, user_id, refresh_family_id, refresh_token_hash,
                 security_version, assurance_level, expires_at)
            VALUES
                (:id, :user_id, :family, :digest, 0, 'PASSWORD',
                 CURRENT_TIMESTAMP + INTERVAL '1 day')
            """
        ),
        {
            "id": f"{PREFIX}{suffix}",
            "user_id": user_id,
            "family": f"family-{suffix}",
            "digest": digest,
        },
    )


def test_upgrade_preserves_historical_sessions_and_is_idempotent():
    _downgrade_r41()
    with engine.begin() as connection:
        user_id = _insert_user(connection, "preserve")
        _insert_session(connection, user_id, "preserve", "a" * 64)

    assert upgrade_all(engine) == [
        migration.VERSION,
        mfa_migration.VERSION,
        recovery_migration.VERSION,
        ownership_migration.VERSION,
        integrity_migration.VERSION,
        catalog_migration.VERSION,
    ]
    assert upgrade_all(engine) == []
    with engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT refresh_token_hash, previous_refresh_token_hash, previous_rotated_at "
                "FROM authentication_sessions WHERE id = :id"
            ),
            {"id": f"{PREFIX}preserve"},
        ).one()
    assert row == ("a" * 64, None, None)


def test_migration_creates_expected_constraints_indexes_and_private_bucket_shape():
    inspector = inspect(engine)
    columns = {item["name"] for item in inspector.get_columns("authentication_abuse_buckets")}
    assert columns == {
        "id", "scope", "action", "identifier_digest", "window_started_at",
        "window_expires_at", "attempt_count", "blocked_until", "created_at", "updated_at",
    }
    assert {"email", "ip", "token", "credential", "recipient"}.isdisjoint(columns)
    indexes = {item["name"] for item in inspector.get_indexes("authentication_abuse_buckets")}
    assert "ix_auth_abuse_buckets_expiration" in indexes
    checks = {item["name"] for item in inspector.get_check_constraints("authentication_sessions")}
    assert {
        "ck_auth_sessions_previous_refresh_pair",
        "ck_auth_sessions_previous_refresh_hash",
        "ck_auth_sessions_refresh_hash_distinct",
    } <= checks


@pytest.mark.parametrize(
    "previous, rotated",
    [("b" * 64, None), (None, datetime.now(UTC)), ("not-a-digest", datetime.now(UTC))],
)
def test_predecessor_pair_and_digest_constraints(previous, rotated):
    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            user_id = _insert_user(connection)
            _insert_session(connection, user_id, uuid4().hex, "a" * 64)
            connection.execute(
                text(
                    "UPDATE authentication_sessions SET previous_refresh_token_hash=:previous, "
                    "previous_rotated_at=:rotated WHERE user_id=:user_id"
                ),
                {"previous": previous, "rotated": rotated, "user_id": user_id},
            )


def test_current_and_previous_digests_cannot_collide_within_or_across_sessions():
    with engine.begin() as connection:
        user_id = _insert_user(connection, "collisions")
        _insert_session(connection, user_id, "collision-a", "a" * 64)
        _insert_session(connection, user_id, "collision-b", "b" * 64)
    with pytest.raises(DBAPIError):
        with engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE authentication_sessions SET previous_refresh_token_hash=:digest, "
                    "previous_rotated_at=CURRENT_TIMESTAMP WHERE id=:id"
                ),
                {"digest": "a" * 64, "id": f"{PREFIX}collision-b"},
            )
    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE authentication_sessions SET previous_refresh_token_hash=refresh_token_hash, "
                    "previous_rotated_at=CURRENT_TIMESTAMP WHERE id=:id"
                ),
                {"id": f"{PREFIX}collision-a"},
            )

    with engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE authentication_sessions "
                "SET previous_refresh_token_hash=:digest, "
                "previous_rotated_at=CURRENT_TIMESTAMP WHERE id=:id"
            ),
            {"digest": "c" * 64, "id": f"{PREFIX}collision-a"},
        )
    with pytest.raises(DBAPIError):
        with engine.begin() as connection:
            user_id = _insert_user(connection)
            _insert_session(connection, user_id, uuid4().hex, "c" * 64)


def test_concurrent_current_and_previous_digest_writes_allow_exactly_one():
    with engine.begin() as connection:
        user_id = _insert_user(connection, "concurrent-collision")
        _insert_session(connection, user_id, "concurrent-collision", "d" * 64)

    def set_previous() -> bool:
        try:
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "UPDATE authentication_sessions "
                        "SET previous_refresh_token_hash=:digest, "
                        "previous_rotated_at=CURRENT_TIMESTAMP WHERE id=:id"
                    ),
                    {"digest": "e" * 64, "id": f"{PREFIX}concurrent-collision"},
                )
            return True
        except DBAPIError:
            return False

    def insert_current() -> bool:
        try:
            with engine.begin() as connection:
                user_id = _insert_user(connection)
                _insert_session(connection, user_id, uuid4().hex, "e" * 64)
            return True
        except DBAPIError:
            return False

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = [
            executor.submit(set_previous),
            executor.submit(insert_current),
        ]
    assert sorted(future.result() for future in outcomes) == [False, True]
    with engine.connect() as connection:
        digest_uses = connection.execute(
            text(
                "SELECT COUNT(*) FROM authentication_sessions "
                "WHERE refresh_token_hash=:digest "
                "OR previous_refresh_token_hash=:digest"
            ),
            {"digest": "e" * 64},
        ).scalar_one()
    assert digest_uses == 1


def test_partial_or_unsafe_schema_is_rejected_and_transaction_rolls_back():
    _downgrade_r41()
    connection = engine.connect()
    transaction = connection.begin()
    try:
        connection.execute(
            text("ALTER TABLE authentication_sessions ADD COLUMN previous_refresh_token_hash VARCHAR(64)")
        )
        assessment = migration.preflight(connection)
        assert assessment["conflicting_r41_schema_objects"] == 1
    finally:
        transaction.rollback()
        connection.close()
    assert "previous_refresh_token_hash" not in {
        item["name"] for item in inspect(engine).get_columns("authentication_sessions")
    }


def test_atomic_counter_enforces_approved_limit_and_persists_only_hmac_digest():
    now = datetime(2026, 12, 1, 10, tzinfo=UTC)
    decisions = []
    with Session(engine) as db, db.begin():
        for _ in range(6):
            decisions.append(
                record_attempt(
                    db,
                    secret=SECRET,
                    scope="ACCOUNT",
                    action="LOGIN",
                    canonical_identifier="synthetic.user@example.test",
                    now=now,
                )
            )
    assert [decision.allowed for decision in decisions] == [True] * 5 + [False]
    assert decisions[-1].attempt_count == 6
    with engine.connect() as connection:
        row = connection.execute(
            text("SELECT identifier_digest, attempt_count FROM authentication_abuse_buckets")
        ).one()
    assert row.attempt_count == 6
    assert row.identifier_digest == digest_identifier(
        secret=SECRET,
        scope="ACCOUNT",
        action="LOGIN",
        canonical_identifier="synthetic.user@example.test",
    )
    assert "synthetic.user" not in row.identifier_digest


def test_concurrent_attempts_share_one_atomic_counter():
    now = datetime(2026, 12, 1, 11, tzinfo=UTC)

    def attempt(_: int) -> int:
        with Session(engine) as db, db.begin():
            return record_attempt(
                db,
                secret=SECRET,
                scope="NETWORK",
                action="LOGIN",
                canonical_identifier="198.51.100.9",
                now=now,
            ).attempt_count

    with ThreadPoolExecutor(max_workers=8) as executor:
        counts = list(executor.map(attempt, range(20)))
    assert sorted(counts) == list(range(1, 21))
    with engine.connect() as connection:
        assert connection.execute(
            text("SELECT attempt_count FROM authentication_abuse_buckets")
        ).scalar_one() == 20


def test_out_of_order_concurrent_request_timestamps_remain_monotonic():
    older = datetime(2026, 12, 1, 11, 29, 59, tzinfo=UTC)
    newer = older + timedelta(seconds=1)
    newer_committed = Event()

    def delayed_older_request() -> int:
        assert newer_committed.wait(timeout=5)
        with Session(engine) as db, db.begin():
            return record_attempt(
                db,
                secret=SECRET,
                scope="NETWORK",
                action="LOGIN",
                canonical_identifier="198.51.100.10",
                now=older,
            ).attempt_count

    def newer_request() -> int:
        with Session(engine) as db, db.begin():
            count = record_attempt(
                db,
                secret=SECRET,
                scope="NETWORK",
                action="LOGIN",
                canonical_identifier="198.51.100.10",
                now=newer,
            ).attempt_count
        newer_committed.set()
        return count

    with ThreadPoolExecutor(max_workers=2) as executor:
        old_future = executor.submit(delayed_older_request)
        new_future = executor.submit(newer_request)
        assert [new_future.result(), old_future.result()] == [1, 2]

    with engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT window_started_at, window_expires_at, attempt_count, "
                "created_at, updated_at FROM authentication_abuse_buckets"
            )
        ).one()
    assert row.attempt_count == 2
    assert row.created_at == row.updated_at == newer
    assert row.window_started_at == newer
    assert row.window_expires_at == newer + timedelta(minutes=15)


def test_expiration_resets_counter_and_cleanup_is_bounded():
    start = datetime(2026, 12, 1, 12, tzinfo=UTC)
    with Session(engine) as db, db.begin():
        record_attempt(
            db, secret=SECRET, scope="ACCOUNT", action="RECOVERY",
            canonical_identifier="first@example.test", now=start,
        )
        record_attempt(
            db, secret=SECRET, scope="ACCOUNT", action="RECOVERY",
            canonical_identifier="second@example.test", now=start,
        )
    later = start + timedelta(minutes=16)
    with Session(engine) as db, db.begin():
        assert cleanup_expired_buckets(db, now=later, batch_size=1) == 1
    with engine.connect() as connection:
        assert connection.execute(text("SELECT COUNT(*) FROM authentication_abuse_buckets")).scalar_one() == 1
    with Session(engine) as db, db.begin():
        decision = record_attempt(
            db, secret=SECRET, scope="ACCOUNT", action="RECOVERY",
            canonical_identifier="second@example.test", now=later,
        )
    assert decision.attempt_count == 1


def test_cardinality_exhaustion_fails_closed_without_unbounded_insert():
    now = datetime(2026, 12, 1, 13, tzinfo=UTC)
    with Session(engine) as db, db.begin():
        first = record_attempt(
            db, secret=SECRET, scope="SESSION", action="REFRESH",
            canonical_identifier="session-one", now=now,
            max_active_buckets=1, max_namespace_buckets=1,
        )
        second = record_attempt(
            db, secret=SECRET, scope="SESSION", action="REFRESH",
            canonical_identifier="session-two", now=now,
            max_active_buckets=1, max_namespace_buckets=1,
        )
    assert first.allowed
    assert not second.allowed and second.capacity_exhausted
    with engine.connect() as connection:
        assert connection.execute(text("SELECT COUNT(*) FROM authentication_abuse_buckets")).scalar_one() == 1


def test_concurrent_new_identifiers_cannot_exceed_capacity():
    now = datetime(2026, 12, 1, 13, 30, tzinfo=UTC)

    def attempt(index: int):
        with Session(engine) as db, db.begin():
            return record_attempt(
                db,
                secret=SECRET,
                scope="NETWORK",
                action="RECOVERY",
                canonical_identifier=f"198.51.100.{index}",
                now=now,
                max_active_buckets=5,
                max_namespace_buckets=5,
            )

    with ThreadPoolExecutor(max_workers=8) as executor:
        decisions = list(executor.map(attempt, range(20)))
    assert sum(decision.allowed for decision in decisions) == 5
    assert sum(decision.capacity_exhausted for decision in decisions) == 15
    with engine.connect() as connection:
        assert connection.execute(
            text("SELECT COUNT(*) FROM authentication_abuse_buckets")
        ).scalar_one() == 5


def test_counter_participates_in_caller_transaction_rollback():
    connection = engine.connect()
    transaction = connection.begin()
    try:
        with Session(bind=connection) as db:
            record_attempt(
                db, secret=SECRET, scope="NETWORK", action="REFRESH",
                canonical_identifier="203.0.113.10",
            )
            db.flush()
        transaction.rollback()
    finally:
        connection.close()
    with engine.connect() as connection:
        assert connection.execute(text("SELECT COUNT(*) FROM authentication_abuse_buckets")).scalar_one() == 0


def test_dedicated_hmac_key_validation_rejects_short_or_reused_key():
    with pytest.raises(ValueError, match="32 bytes"):
        digest_identifier(
            secret="short", scope="ACCOUNT", action="LOGIN",
            canonical_identifier="account",
        )
    with pytest.raises(ValueError, match="independent"):
        digest_identifier(
            secret=SECRET, scope="ACCOUNT", action="LOGIN",
            canonical_identifier="account", forbidden_secrets=(SECRET,),
        )
    with pytest.raises(ValueError, match="diversity"):
        digest_identifier(
            secret="a" * 32,
            scope="ACCOUNT",
            action="LOGIN",
            canonical_identifier="account",
        )


def test_session_ownership_cascade_and_guarded_downgrade():
    with engine.begin() as connection:
        user_id = _insert_user(connection, "owner")
        _insert_session(connection, user_id, "owner", "c" * 64)
        from tests.session_helpers import remove_default_r13_subject_states

        remove_default_r13_subject_states(connection, [user_id])
        connection.execute(text("DELETE FROM users WHERE id=:user_id"), {"user_id": user_id})
        assert connection.execute(
            text("SELECT COUNT(*) FROM authentication_sessions WHERE id=:id"),
            {"id": f"{PREFIX}owner"},
        ).scalar_one() == 0

    with Session(engine) as db, db.begin():
        record_attempt(
            db, secret=SECRET, scope="ACCOUNT", action="LOGIN",
            canonical_identifier="downgrade@example.test",
        )
    assert downgrade_latest(engine) == catalog_migration.VERSION
    assert downgrade_latest(engine) == integrity_migration.VERSION
    assert downgrade_latest(engine) == ownership_migration.VERSION
    assert downgrade_latest(engine) == recovery_migration.VERSION
    assert downgrade_latest(engine) == mfa_migration.VERSION
    with pytest.raises(MigrationSafetyError, match="abuse buckets exist"):
        downgrade_latest(engine)
    _cleanup()
    assert downgrade_latest(engine) == migration.VERSION
    assert "authentication_abuse_buckets" not in inspect(engine).get_table_names()


def test_legacy_create_all_cannot_create_r41_migration_owned_table():
    _downgrade_r41()
    from app.db.init_db import create_schema

    create_schema()
    assert "authentication_abuse_buckets" not in inspect(engine).get_table_names()
