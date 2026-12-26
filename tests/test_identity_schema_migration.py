from __future__ import annotations

import ast
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import inspect, text

from app.db.database import Base, engine
from app.db.init_db import create_schema
from app.db.migrations import MIGRATION_OWNED_TABLES
from app.db.migrations.runner import (
    MIGRATIONS,
    downgrade_latest,
    migration_preflight,
    migration_status,
)
from app.db.migrations.runner_types import MigrationSafetyError
from app.db.migrations.versions import v20261130_01_identity_foundation as migration
from app.db.migrations.versions import (
    v20261201_01_verification_delivery_fencing as delivery_migration,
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
from app.core.security import verify_password
from tests.synthetic_identity import SYNTHETIC_PASSWORD_HASH
from tests.migration_test_helpers import (
    reset_latest_disposable_schema,
    upgrade_catalog_history as upgrade_all,
)


# This suite deliberately stops at the catalog migration. Derive the
# historical ownership set from that explicit boundary and every later
# migration's declared table group, rather than manually copying a current
# registry and forgetting the next additive migration.
_catalog_index = next(
    index
    for index, item in enumerate(MIGRATIONS)
    if item.VERSION == catalog_migration.VERSION
)
_POST_CATALOG_MIGRATION_TABLES = frozenset(
    table
    for item in MIGRATIONS[_catalog_index + 1 :]
    for table in getattr(item, "_TABLES", ())
)
HISTORICAL_MIGRATION_OWNED_TABLES = frozenset(
    MIGRATION_OWNED_TABLES - _POST_CATALOG_MIGRATION_TABLES
)


PREFIX = "phase03-a3-"
VALID_PASSWORD_HASH = SYNTHETIC_PASSWORD_HASH


def test_synthetic_user_fixtures_preserve_password_hash_compatibility():
    assert migration._PASSWORD_HASH.fullmatch(SYNTHETIC_PASSWORD_HASH)
    assert verify_password("Phase03-A3-Test!1", SYNTHETIC_PASSWORD_HASH)

    invalid_fixture_files: set[str] = set()
    for path in Path(__file__).parent.glob("test_*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            function_name = (
                node.func.id
                if isinstance(node.func, ast.Name)
                else node.func.attr
                if isinstance(node.func, ast.Attribute)
                else None
            )
            if function_name != "User":
                continue
            for keyword in node.keywords:
                if (
                    keyword.arg == "password_hash"
                    and isinstance(keyword.value, ast.Constant)
                    and isinstance(keyword.value.value, str)
                    and migration._PASSWORD_HASH.fullmatch(keyword.value.value) is None
                ):
                    invalid_fixture_files.add(path.name)

    assert invalid_fixture_files == set()


def _identity_applied() -> bool:
    return any(
        item.version == migration.VERSION and item.applied
        for item in migration_status(engine)
    )


def _delivery_migration_applied() -> bool:
    return any(
        item.version == delivery_migration.VERSION and item.applied
        for item in migration_status(engine)
    )


def _session_migration_applied() -> bool:
    return any(
        item.version == session_migration.VERSION and item.applied
        for item in migration_status(engine)
    )


def _mfa_migration_applied() -> bool:
    return any(
        item.version == mfa_migration.VERSION and item.applied
        for item in migration_status(engine)
    )


def _recovery_migration_applied() -> bool:
    return any(
        item.version == recovery_migration.VERSION and item.applied
        for item in migration_status(engine)
    )


def _ownership_migration_applied() -> bool:
    return any(
        item.version == ownership_migration.VERSION and item.applied
        for item in migration_status(engine)
    )


def _integrity_migration_applied() -> bool:
    return any(
        item.version == integrity_migration.VERSION and item.applied
        for item in migration_status(engine)
    )


def _catalog_migration_applied() -> bool:
    return any(
        item.version == catalog_migration.VERSION and item.applied
        for item in migration_status(engine)
    )


def _delete_fixtures() -> None:
    tables = set(inspect(engine).get_table_names())
    with engine.begin() as connection:
        if "security_events" in tables:
            connection.execute(
                text(
                    "DELETE FROM security_events "
                    "WHERE target_identifier LIKE :prefix"
                ),
                {"prefix": f"{PREFIX}%"},
            )
        if "system_settings" in tables:
            connection.execute(
                text("DELETE FROM system_settings WHERE key LIKE :prefix"),
                {"prefix": f"{PREFIX}%"},
            )
        if "admin_activity_logs" in tables:
            connection.execute(
                text("DELETE FROM admin_activity_logs WHERE resource = :resource"),
                {"resource": PREFIX.rstrip("-")},
            )
        if "users" in tables:
            from tests.session_helpers import remove_default_r13_subject_states_by_email

            remove_default_r13_subject_states_by_email(connection, f"{PREFIX}%")
            connection.execute(
                text("DELETE FROM users WHERE email LIKE :prefix"),
                {"prefix": f"{PREFIX}%"},
            )


def _restore_latest() -> None:
    # This suite rehearses the R8.1 identity boundary. A populated schema
    # inherited from another module can contain account security versions or
    # provenance history that the immutable downgrade must correctly protect.
    # Start from an authorized disposable rebuild so each rehearsal tests its
    # own fixtures only.
    reset_latest_disposable_schema(engine)
    upgrade_all(engine)


@pytest.fixture(autouse=True)
def restore_identity_schema():
    _restore_latest()
    try:
        yield
    finally:
        reset_latest_disposable_schema(engine)


def _downgrade_identity() -> None:
    _delete_fixtures()
    if _catalog_migration_applied():
        assert downgrade_latest(engine) == catalog_migration.VERSION
    if _integrity_migration_applied():
        assert downgrade_latest(engine) == integrity_migration.VERSION
    if _ownership_migration_applied():
        assert downgrade_latest(engine) == ownership_migration.VERSION
    if _recovery_migration_applied():
        assert downgrade_latest(engine) == recovery_migration.VERSION
    if _mfa_migration_applied():
        assert downgrade_latest(engine) == mfa_migration.VERSION
    if _session_migration_applied():
        assert downgrade_latest(engine) == session_migration.VERSION
    if _delivery_migration_applied():
        assert downgrade_latest(engine) == delivery_migration.VERSION
    if _identity_applied():
        assert downgrade_latest(engine) == migration.VERSION
    assert not _identity_applied()


def _insert_user(
    connection,
    email: str,
    *,
    password_hash: str = VALID_PASSWORD_HASH,
    role: str = "USER",
    user_id: int | None = None,
) -> int:
    values = {
        "full_name": "Phase 03 A3 Synthetic",
        "email": email,
        "password_hash": password_hash,
        "role": role,
        "created_at": datetime.now(UTC),
        "updated_at": datetime.now(UTC),
    }
    id_column = "id, " if user_id is not None else ""
    id_value = ":user_id, " if user_id is not None else ""
    if user_id is not None:
        values["user_id"] = user_id
    return int(
        connection.execute(
            text(
                f"""
                INSERT INTO users
                    ({id_column}full_name, email, password_hash, role,
                     is_active, created_at, updated_at)
                VALUES
                    ({id_value}:full_name, :email, :password_hash, :role,
                     TRUE, :created_at, :updated_at)
                RETURNING id
                """
            ),
            values,
        ).scalar_one()
    )


def _ownership_signature(connection) -> set[tuple[str, str, str, str]]:
    inspector = inspect(connection)
    signature: set[tuple[str, str, str, str]] = set()
    for table_name in inspector.get_table_names():
        if table_name in MIGRATION_OWNED_TABLES:
            continue
        for foreign_key in inspector.get_foreign_keys(table_name):
            if foreign_key.get("referred_table") != "users":
                continue
            for local, remote in zip(
                foreign_key.get("constrained_columns") or (),
                foreign_key.get("referred_columns") or (),
                strict=True,
            ):
                signature.add(
                    (
                        table_name,
                        local,
                        remote,
                        str((foreign_key.get("options") or {}).get("ondelete", "")),
                    )
                )
    return signature


def test_clean_upgrade_is_ordered_idempotent_and_schema_is_migration_owned():
    _downgrade_identity()
    before = set(inspect(engine).get_table_names())
    assert HISTORICAL_MIGRATION_OWNED_TABLES.isdisjoint(before)

    assert upgrade_all(engine) == [
        migration.VERSION,
        delivery_migration.VERSION,
        session_migration.VERSION,
        mfa_migration.VERSION,
        recovery_migration.VERSION,
        ownership_migration.VERSION,
        integrity_migration.VERSION,
        catalog_migration.VERSION,
    ]
    assert upgrade_all(engine) == []
    after = set(inspect(engine).get_table_names())
    assert HISTORICAL_MIGRATION_OWNED_TABLES <= after
    assert "security_version" in {
        column["name"] for column in inspect(engine).get_columns("users")
    }


def test_legacy_create_all_cannot_create_migration_owned_identity_tables():
    probes = [
        table
        for table in Base.metadata.sorted_tables
        if table.name in MIGRATION_OWNED_TABLES
    ]
    assert "email_identities" in {probe.name for probe in probes}
    assert "verification_delivery_intents" in {probe.name for probe in probes}

    _downgrade_identity()
    upgrade_result: list[str] | None = None
    try:
        create_schema()
        assert HISTORICAL_MIGRATION_OWNED_TABLES.isdisjoint(
            inspect(engine).get_table_names()
        )
    finally:
        # Preserve the real ORM mapping. If the protection assertion ever
        # fails, remove only the unexpected disposable-database artifact so
        # the migration can still be restored for subsequent tests.
        for probe in reversed(probes):
            probe.drop(bind=engine, checkfirst=True)
        upgrade_result = upgrade_all(engine)
    assert upgrade_result == [
        migration.VERSION,
        delivery_migration.VERSION,
        session_migration.VERSION,
        mfa_migration.VERSION,
        recovery_migration.VERSION,
        ownership_migration.VERSION,
        integrity_migration.VERSION,
        catalog_migration.VERSION,
    ]


def test_populated_upgrade_preserves_account_tokens_ownership_and_nullable_audits():
    _downgrade_identity()
    email = f"{PREFIX}{uuid4().hex}@Example.Test"
    now = datetime.now(UTC)
    with engine.begin() as connection:
        user_id = _insert_user(connection, email)
        connection.execute(
            text(
                """
                INSERT INTO refresh_tokens
                    (user_id, token_hash, expires_at, created_at)
                VALUES (:user_id, :digest, :expires_at, :created_at)
                """
            ),
            {
                "user_id": user_id,
                "digest": "1" * 64,
                "expires_at": now + timedelta(days=1),
                "created_at": now,
            },
        )
        connection.execute(
            text(
                """
                INSERT INTO password_reset_tokens
                    (user_id, token_hash, expires_at, created_at)
                VALUES (:user_id, :digest, :expires_at, :created_at)
                """
            ),
            {
                "user_id": user_id,
                "digest": "2" * 64,
                "expires_at": now + timedelta(hours=1),
                "created_at": now,
            },
        )
        for suffix in range(2):
            connection.execute(
                text(
                    """
                    INSERT INTO admin_activity_logs
                        (admin_user_id, action, resource, detail, created_at)
                    VALUES (NULL, 'synthetic', :resource, :detail, :created_at)
                    """
                ),
                {
                    "resource": PREFIX.rstrip("-"),
                    "detail": f"nullable-{suffix}",
                    "created_at": now,
                },
            )
            connection.execute(
                text(
                    """
                    INSERT INTO system_settings (key, value, updated_by, updated_at)
                    VALUES (:key, 'synthetic', NULL, :updated_at)
                    """
                ),
                {"key": f"{PREFIX}nullable-{suffix}", "updated_at": now},
            )
        source = connection.execute(
            text(
                """
                SELECT id, email, password_hash, role::text, is_active,
                       created_at, updated_at, last_login
                FROM users WHERE id = :user_id
                """
            ),
            {"user_id": user_id},
        ).one()
        ownership_before = _ownership_signature(connection)
        assert len(ownership_before) == 18

    assert upgrade_all(engine) == [
        migration.VERSION,
        delivery_migration.VERSION,
        session_migration.VERSION,
        mfa_migration.VERSION,
        recovery_migration.VERSION,
        ownership_migration.VERSION,
        integrity_migration.VERSION,
        catalog_migration.VERSION,
    ]
    with engine.connect() as connection:
        target = connection.execute(
            text(
                """
                SELECT id, email, password_hash, role::text, is_active,
                       created_at, updated_at, last_login
                FROM users WHERE id = :user_id
                """
            ),
            {"user_id": user_id},
        ).one()
        identity = connection.execute(
            text(
                """
                SELECT user_id, email, normalized_email, is_primary, verified_at
                FROM email_identities WHERE user_id = :user_id
                """
            ),
            {"user_id": user_id},
        ).one()
        nullable_audits = connection.execute(
            text(
                """
                SELECT
                  (SELECT COUNT(*) FROM admin_activity_logs
                   WHERE resource = :resource AND admin_user_id IS NULL)
                  +
                  (SELECT COUNT(*) FROM system_settings
                   WHERE key LIKE :prefix AND updated_by IS NULL)
                """
            ),
            {"resource": PREFIX.rstrip("-"), "prefix": f"{PREFIX}%"},
        ).scalar_one()
        assert connection.execute(
            text("SELECT COUNT(*) FROM refresh_tokens WHERE user_id = :user_id"),
            {"user_id": user_id},
        ).scalar_one() == 1
        assert connection.execute(
            text(
                "SELECT COUNT(*) FROM password_reset_tokens "
                "WHERE user_id = :user_id"
            ),
            {"user_id": user_id},
        ).scalar_one() == 1
        ownership_after = _ownership_signature(connection)
    historical_actor_cascade = (
        "application_stage_history",
        "changed_by_user_id",
        "id",
        "CASCADE",
    )
    historical_actor_set_null = (
        "application_stage_history",
        "changed_by_user_id",
        "id",
        "SET NULL",
    )
    assert target == source
    assert verify_password("Phase03-A3-Test!1", target.password_hash)
    assert identity == (user_id, email, email.strip().lower(), True, None)
    assert nullable_audits == 4
    assert historical_actor_cascade in ownership_before
    assert historical_actor_set_null not in ownership_before
    assert historical_actor_set_null in ownership_after
    assert historical_actor_cascade not in ownership_after
    assert ownership_after - {historical_actor_set_null} == ownership_before - {
        historical_actor_cascade
    }


@pytest.mark.parametrize(
    "left,right",
    (
        ("Case@Test.example", "case@test.example"),
        ("trim@test.example", " trim@test.example "),
        ("K@test.example", "K@test.example"),
    ),
)
def test_normalized_email_collisions_block_without_modification(left: str, right: str):
    _downgrade_identity()
    connection = engine.connect()
    transaction = connection.begin()
    try:
        _insert_user(connection, left)
        _insert_user(connection, right)
        before = connection.execute(text("SELECT id, email FROM users ORDER BY id")).all()
        assessment = migration.preflight(connection)
        assert assessment["normalized_email_collisions"] == 1
        assert connection.execute(text("SELECT id, email FROM users ORDER BY id")).all() == before
    finally:
        transaction.rollback()
        connection.close()


def test_exact_duplicate_email_preflight_is_fail_closed():
    _downgrade_identity()
    connection = engine.connect()
    transaction = connection.begin()
    try:
        connection.execute(text("DROP INDEX ix_users_email"))
        email = "duplicate@test.example"
        _insert_user(connection, email)
        _insert_user(connection, email)
        assessment = migration.preflight(connection)
        assert assessment["exact_email_duplicates"] == 1
        assert assessment["normalized_email_collisions"] == 1
    finally:
        transaction.rollback()
        connection.close()


@pytest.mark.parametrize(
    "category,setup_sql,parameters",
    (
        (
            "invalid_user_identifiers",
            """
            INSERT INTO users
                (id, full_name, email, password_hash, role, is_active,
                 created_at, updated_at)
            VALUES
                (0, 'Synthetic', 'zero@test.example', :hash, 'USER', TRUE,
                 CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            """,
            {"hash": VALID_PASSWORD_HASH},
        ),
        (
            "invalid_email_identifiers",
            """
            INSERT INTO users
                (full_name, email, password_hash, role, is_active,
                 created_at, updated_at)
            VALUES
                ('Synthetic', 'invalid-email', :hash, 'USER', TRUE,
                 CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            """,
            {"hash": VALID_PASSWORD_HASH},
        ),
        (
            "incompatible_password_hashes",
            """
            INSERT INTO users
                (full_name, email, password_hash, role, is_active,
                 created_at, updated_at)
            VALUES
                ('Synthetic', 'bad-hash@test.example', 'plaintext', 'USER', TRUE,
                 CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            """,
            {},
        ),
    ),
)
def test_invalid_legacy_records_block_migration(category, setup_sql, parameters):
    _downgrade_identity()
    connection = engine.connect()
    transaction = connection.begin()
    try:
        connection.execute(text(setup_sql), parameters)
        assert migration.preflight(connection)[category] == 1
    finally:
        transaction.rollback()
        connection.close()


def test_unexpected_privilege_malformed_and_duplicate_digests_are_blocked():
    _downgrade_identity()
    connection = engine.connect()
    transaction = connection.begin()
    try:
        connection.execute(
            text(
                "ALTER TABLE users ALTER COLUMN role TYPE VARCHAR(20) "
                "USING role::text"
            )
        )
        user_id = _insert_user(connection, "signals@test.example", role="OWNER")
        now = datetime.now(UTC)
        connection.execute(
            text(
                """
                INSERT INTO refresh_tokens
                    (user_id, token_hash, expires_at, created_at)
                VALUES
                    (:user_id, 'malformed', :expires_at, :created_at)
                """
            ),
            {
                "user_id": user_id,
                "expires_at": now + timedelta(days=1),
                "created_at": now,
            },
        )
        digest = "f" * 64
        for table_name in ("refresh_tokens", "password_reset_tokens"):
            connection.execute(
                text(
                    f"""
                    INSERT INTO {table_name}
                        (user_id, token_hash, expires_at, created_at)
                    VALUES (:user_id, :digest, :expires_at, :created_at)
                    """
                ),
                {
                    "user_id": user_id,
                    "digest": digest,
                    "expires_at": now + timedelta(days=1),
                    "created_at": now,
                },
            )
        assessment = migration.preflight(connection)
        assert assessment["unexpected_roles"] == 1
        assert assessment["malformed_token_digests"] == 1
        assert assessment["duplicate_token_digests"] == 1
    finally:
        transaction.rollback()
        connection.close()


def test_orphan_legacy_and_unledgered_identity_objects_block_without_cleanup():
    _downgrade_identity()
    connection = engine.connect()
    transaction = connection.begin()
    try:
        fk_name = next(
            item["name"]
            for item in inspect(connection).get_foreign_keys("refresh_tokens")
            if item["referred_table"] == "users"
        )
        connection.execute(
            text(f'ALTER TABLE refresh_tokens DROP CONSTRAINT "{fk_name}"')
        )
        connection.execute(
            text(
                """
                INSERT INTO refresh_tokens
                    (user_id, token_hash, expires_at, created_at)
                VALUES
                    (2147483000, :digest, CURRENT_TIMESTAMP + INTERVAL '1 day',
                     CURRENT_TIMESTAMP)
                """
            ),
            {"digest": "e" * 64},
        )
        connection.execute(text("CREATE TABLE audit_logs (id INTEGER PRIMARY KEY)"))
        connection.execute(text("CREATE TABLE email_identities (id BIGINT PRIMARY KEY)"))
        assessment = migration.preflight(connection)
        assert assessment["orphaned_ownership_relationships"] == 1
        assert assessment["legacy_identity_remnants"] == 1
        assert assessment["unreviewed_identity_schema_objects"] == 1
        assert "audit_logs" in inspect(connection).get_table_names()
        assert "email_identities" in inspect(connection).get_table_names()
    finally:
        transaction.rollback()
        connection.close()


def test_interrupted_transaction_rolls_back_and_rehearsal_recovers():
    _downgrade_identity()
    connection = engine.connect()
    transaction = connection.begin()
    try:
        assert not any(migration.preflight(connection).values())
        migration.upgrade(connection)
        assert "email_identities" in inspect(connection).get_table_names()
    finally:
        transaction.rollback()
        connection.close()
    assert "email_identities" not in inspect(engine).get_table_names()
    assert not _identity_applied()
    assert upgrade_all(engine) == [
        migration.VERSION,
        delivery_migration.VERSION,
        session_migration.VERSION,
        mfa_migration.VERSION,
        recovery_migration.VERSION,
        ownership_migration.VERSION,
        integrity_migration.VERSION,
        catalog_migration.VERSION,
    ]


def test_concurrent_migration_runners_apply_version_exactly_once():
    _downgrade_identity()
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: upgrade_all(engine), range(2)))
    assert sorted(len(result) for result in results) == [0, 8]
    assert sum(migration.VERSION in result for result in results) == 1
    assert sum(delivery_migration.VERSION in result for result in results) == 1
    assert sum(session_migration.VERSION in result for result in results) == 1
    assert sum(mfa_migration.VERSION in result for result in results) == 1
    assert sum(recovery_migration.VERSION in result for result in results) == 1
    assert sum(ownership_migration.VERSION in result for result in results) == 1
    assert sum(integrity_migration.VERSION in result for result in results) == 1
    assert sum(catalog_migration.VERSION in result for result in results) == 1


def test_preflight_write_barrier_blocks_registration_until_transaction_finishes():
    _downgrade_identity()
    blocker = engine.connect()
    transaction = blocker.begin()
    migration.preflight(blocker)
    email = f"{PREFIX}concurrent-{uuid4().hex}@test.example"

    def register() -> int:
        with engine.begin() as connection:
            return _insert_user(connection, email)

    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(register)
        time.sleep(0.2)
        assert not future.done()
        transaction.rollback()
        blocker.close()
        user_id = future.result(timeout=5)
    with engine.connect() as connection:
        assert connection.execute(
            text("SELECT email FROM users WHERE id = :user_id"),
            {"user_id": user_id},
        ).scalar_one() == email
    assert upgrade_all(engine) == [
        migration.VERSION,
        delivery_migration.VERSION,
        session_migration.VERSION,
        mfa_migration.VERSION,
        recovery_migration.VERSION,
        ownership_migration.VERSION,
        integrity_migration.VERSION,
        catalog_migration.VERSION,
    ]


def test_guarded_downgrade_allows_unused_schema_and_refuses_backfilled_identity():
    _downgrade_identity()
    assert upgrade_all(engine) == [
        migration.VERSION,
        delivery_migration.VERSION,
        session_migration.VERSION,
        mfa_migration.VERSION,
        recovery_migration.VERSION,
        ownership_migration.VERSION,
        integrity_migration.VERSION,
        catalog_migration.VERSION,
    ]
    assert downgrade_latest(engine) == catalog_migration.VERSION
    assert downgrade_latest(engine) == integrity_migration.VERSION
    assert downgrade_latest(engine) == ownership_migration.VERSION
    assert downgrade_latest(engine) == recovery_migration.VERSION
    assert downgrade_latest(engine) == mfa_migration.VERSION
    assert downgrade_latest(engine) == session_migration.VERSION
    assert downgrade_latest(engine) == delivery_migration.VERSION
    assert downgrade_latest(engine) == migration.VERSION

    email = f"{PREFIX}rollback-{uuid4().hex}@test.example"
    with engine.begin() as connection:
        _insert_user(connection, email)
    assert upgrade_all(engine) == [
        migration.VERSION,
        delivery_migration.VERSION,
        session_migration.VERSION,
        mfa_migration.VERSION,
        recovery_migration.VERSION,
        ownership_migration.VERSION,
        integrity_migration.VERSION,
        catalog_migration.VERSION,
    ]
    assert downgrade_latest(engine) == catalog_migration.VERSION
    assert downgrade_latest(engine) == integrity_migration.VERSION
    assert downgrade_latest(engine) == ownership_migration.VERSION
    assert downgrade_latest(engine) == recovery_migration.VERSION
    assert downgrade_latest(engine) == mfa_migration.VERSION
    assert downgrade_latest(engine) == session_migration.VERSION
    assert downgrade_latest(engine) == delivery_migration.VERSION
    with pytest.raises(MigrationSafetyError, match="identity structures are in use"):
        downgrade_latest(engine)
    assert _identity_applied()
