from __future__ import annotations

from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.db.database import Base, SessionLocal, engine
from app.models.resume_history import ResumeHistory
from app.models.user import Role, User
from app.services.resume_file_service import (
    ResumeDeletionConflict,
    delete_managed_resume,
    reconcile_managed_resume_operations,
)
from app.services.resume_storage_migration_service import (
    inventory_historical_resumes,
    run_historical_resume_migration,
)
from app.storage import (
    LocalResumeStorage,
    ResumeStorageError,
    new_resume_storage_key,
)
from tests.synthetic_identity import SYNTHETIC_PASSWORD_HASH


@pytest.fixture
def migration_owner():
    suffix = uuid4().hex
    prefix = f"phase02-a6-{suffix}-"
    with SessionLocal() as db:
        owner = User(
            full_name="Historical Migration Owner",
            email=f"{prefix}owner@example.test",
            password_hash=SYNTHETIC_PASSWORD_HASH,
            role=Role.USER,
        )
        db.add(owner)
        db.commit()
        owner_id = owner.id

    yield owner_id, prefix

    with SessionLocal() as db:
        db.query(ResumeHistory).filter(
            ResumeHistory.filename.like(f"{prefix}%")
        ).delete(synchronize_session=False)
        from tests.session_helpers import remove_default_r13_subject_states

        remove_default_r13_subject_states(db.connection(), [owner_id])
        db.query(User).filter(User.id == owner_id).delete(synchronize_session=False)
        db.commit()


@pytest.fixture
def pre_r62_resume_schema():
    """Isolate nullable historical ownership from the active R6.2 schema."""
    schema = f"r62_resume_history_{uuid4().hex}"
    isolated_engine = None
    try:
        with engine.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        isolated_engine = create_engine(
            engine.url,
            connect_args={"options": f"-csearch_path={schema}"},
            pool_pre_ping=True,
        )
        Base.metadata.create_all(
            isolated_engine,
            tables=(User.__table__, ResumeHistory.__table__),
        )
        with isolated_engine.begin() as connection:
            assert (
                connection.execute(text("SELECT current_schema()")).scalar_one()
                == schema
            )
            connection.execute(
                text(
                    "ALTER TABLE users ADD COLUMN security_version "
                    "INTEGER NOT NULL DEFAULT 0"
                )
            )
            connection.execute(
                text("ALTER TABLE resume_history ALTER COLUMN user_id DROP NOT NULL")
            )
            assert connection.execute(
                text(
                    "SELECT COUNT(*) FROM pg_proc AS procedure "
                    "JOIN pg_namespace AS namespace "
                    "ON namespace.oid = procedure.pronamespace "
                    "WHERE namespace.nspname = :schema"
                ),
                {"schema": schema},
            ).scalar_one() == 0
        isolated_session = sessionmaker(
            autoflush=False,
            autocommit=False,
            bind=isolated_engine,
        )
        suffix = uuid4().hex
        prefix = f"phase02-a6-{suffix}-"
        with isolated_session() as db:
            owner = User(
                full_name="Historical Migration Owner",
                email=f"{prefix}owner@example.test",
                password_hash=SYNTHETIC_PASSWORD_HASH,
                role=Role.USER,
            )
            db.add(owner)
            db.commit()
            owner_id = owner.id
        yield owner_id, prefix, isolated_session
    finally:
        if isolated_engine is not None:
            isolated_engine.dispose()
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
            assert connection.execute(
                text("SELECT to_regnamespace(:schema)"), {"schema": schema}
            ).scalar_one() is None


def _legacy_row(
    owner_id: int | None,
    prefix: str,
    path: Path,
    *,
    content_hash: str | None = None,
    session_factory=SessionLocal,
) -> int:
    with session_factory() as db:
        row = ResumeHistory(
            user_id=owner_id,
            filename=f"{prefix}{uuid4().hex}.pdf",
            extracted_skills="python",
            recommended_jobs=0,
            content_hash=content_hash,
            storage_path=str(path),
            storage_state="LEGACY",
        )
        db.add(row)
        db.commit()
        return row.id


def _pdf(marker: str) -> bytes:
    return f"%PDF-1.7\nsynthetic-{marker}".encode()


def _run_migration_cli(
    *,
    source_root: Path,
    managed_root: Path,
    apply: bool = False,
) -> tuple[dict, str]:
    test_database_url = os.environ["TEST_DATABASE_URL"]
    environment = os.environ.copy()
    environment.update(
        {
            "DATABASE_URL": test_database_url,
            "RESUME_MIGRATION_DATABASE_URL": test_database_url,
            "ENVIRONMENT": "test",
            "RESUME_STORAGE_BACKEND": "local",
            "RESUME_LOCAL_STORAGE_ROOT": str(managed_root),
            "MAX_RESUME_SIZE_BYTES": "4096",
            "AWS_EC2_METADATA_DISABLED": "true",
        }
    )
    for credential_name in (
        "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY",
        "AWS_SESSION_TOKEN",
        "AWS_PROFILE",
        "AWS_SHARED_CREDENTIALS_FILE",
    ):
        environment.pop(credential_name, None)
    command = [
        sys.executable,
        "-m",
        "app.scripts.migrate_resume_storage",
        "--source-root",
        str(source_root),
        "--stale-after-seconds",
        "60",
    ]
    if apply:
        command.extend(
            ["--apply", "--confirm", "MIGRATE-HISTORICAL-RESUMES"]
        )
    completed = subprocess.run(
        command,
        cwd=Path(__file__).resolve().parents[1],
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert completed.returncode == 0, "Synthetic migration CLI command failed"
    return json.loads(completed.stdout), completed.stdout


def test_dry_run_is_read_only_and_reports_redacted_validation_results(
    pre_r62_resume_schema,
    tmp_path,
):
    owner_id, prefix, isolated_session = pre_r62_resume_schema
    source_root = tmp_path / "legacy"
    source_root.mkdir()
    valid = source_root / "private-candidate-name.pdf"
    valid.write_bytes(_pdf("valid"))
    missing = source_root / "missing-private-name.pdf"
    outside = tmp_path / "outside-private-name.pdf"
    outside.write_bytes(_pdf("outside"))
    unowned = source_root / "unowned-private-name.pdf"
    unowned.write_bytes(_pdf("unowned"))

    valid_id = _legacy_row(
        owner_id, prefix, valid, session_factory=isolated_session
    )
    missing_id = _legacy_row(
        owner_id, prefix, missing, session_factory=isolated_session
    )
    outside_id = _legacy_row(
        owner_id, prefix, outside, session_factory=isolated_session
    )
    unowned_id = _legacy_row(
        None, prefix, unowned, session_factory=isolated_session
    )

    with isolated_session() as db:
        report = run_historical_resume_migration(
            db,
            None,
            upload_root=source_root,
            storage_backend="local",
            max_size_bytes=4096,
            dry_run=True,
        )

    by_id = {item.history_id: item for item in report.inventory.items}
    assert by_id[valid_id].status == "READY"
    assert by_id[missing_id].reason == "missing_file"
    assert by_id[outside_id].reason == "invalid_path"
    assert by_id[unowned_id].reason == "invalid_owner"
    serialized = json.dumps(asdict(report), sort_keys=True)
    assert "private-candidate-name" not in serialized
    assert str(tmp_path) not in serialized

    with isolated_session() as db:
        rows = db.query(ResumeHistory).filter(
            ResumeHistory.id.in_((valid_id, missing_id, outside_id, unowned_id))
        ).all()
        assert {row.storage_state for row in rows} == {"LEGACY"}
        assert all(row.storage_key is None for row in rows)


def test_inventory_rejects_symlink_and_duplicate_legacy_records(
    migration_owner,
    tmp_path,
):
    owner_id, prefix = migration_owner
    source_root = tmp_path / "legacy"
    source_root.mkdir()
    target = source_root / "target.pdf"
    target.write_bytes(_pdf("target"))
    link = source_root / "linked-private-name.pdf"
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("symbolic links are unavailable in this environment")

    linked_id = _legacy_row(owner_id, prefix, link)
    duplicate_path_id = _legacy_row(owner_id, prefix, target)
    second_duplicate_path_id = _legacy_row(owner_id, prefix, target)
    same_content = source_root / "same-content.pdf"
    same_content_peer = source_root / "same-content-peer.pdf"
    same_content.write_bytes(_pdf("same-content"))
    same_content_peer.write_bytes(same_content.read_bytes())
    duplicate_content_id = _legacy_row(owner_id, prefix, same_content)
    duplicate_content_peer_id = _legacy_row(owner_id, prefix, same_content_peer)

    with SessionLocal() as db:
        report = inventory_historical_resumes(
            db,
            upload_root=source_root,
            max_size_bytes=4096,
        )

    by_id = {item.history_id: item for item in report.items}
    assert by_id[linked_id].reason == "symlink_file"
    assert by_id[duplicate_path_id].reason == "duplicate_path"
    assert by_id[second_duplicate_path_id].reason == "duplicate_path"
    assert by_id[duplicate_content_id].reason == "duplicate_content"
    assert by_id[duplicate_content_peer_id].reason == "duplicate_content"


def test_verified_migration_preserves_source_and_is_idempotent(
    migration_owner,
    tmp_path,
):
    owner_id, prefix = migration_owner
    source_root = tmp_path / "legacy"
    source_root.mkdir()
    source = source_root / "private-original.pdf"
    payload = _pdf("migrated")
    source.write_bytes(payload)
    history_id = _legacy_row(owner_id, prefix, source)
    storage = LocalResumeStorage(tmp_path / "managed", max_object_size_bytes=4096)

    with SessionLocal() as db:
        first = run_historical_resume_migration(
            db,
            storage,
            upload_root=source_root,
            storage_backend="local",
            max_size_bytes=4096,
            dry_run=False,
        )
    assert first.migrated == 1
    assert first.failed == 0

    with SessionLocal() as db:
        row = db.get(ResumeHistory, history_id)
        assert row is not None
        assert row.storage_state == "AVAILABLE"
        assert row.storage_path == str(source)
        assert row.content_hash == sha256(payload).hexdigest()
        assert row.storage_size_bytes == len(payload)
        storage_key = row.storage_key
    assert source.read_bytes() == payload
    assert storage.head(storage_key).sha256 == sha256(payload).hexdigest()

    with SessionLocal() as db:
        second = run_historical_resume_migration(
            db,
            storage,
            upload_root=source_root,
            storage_backend="local",
            max_size_bytes=4096,
            dry_run=False,
        )
    assert second.migrated == 0
    assert second.already_migrated == 1
    assert len(list(storage.root.glob("*.pdf"))) == 1
    assert source.read_bytes() == payload


def test_ambiguous_remote_write_is_recovered_without_a_second_copy(
    migration_owner,
    tmp_path,
):
    owner_id, prefix = migration_owner
    source_root = tmp_path / "legacy"
    source_root.mkdir()
    source = source_root / "private-ambiguous.pdf"
    source.write_bytes(_pdf("ambiguous"))
    history_id = _legacy_row(owner_id, prefix, source)
    backing = LocalResumeStorage(tmp_path / "managed", max_object_size_bytes=4096)

    class AmbiguousWriteStorage:
        def __init__(self):
            self.put_calls = 0

        def put(self, source_file, **kwargs):
            self.put_calls += 1
            metadata = backing.put(source_file, **kwargs)
            if self.put_calls == 1:
                raise ResumeStorageError("sensitive provider failure")
            return metadata

        def head(self, key, **kwargs):
            return backing.head(key, **kwargs)

        def open(self, key, **kwargs):
            return backing.open(key, **kwargs)

        def delete(self, key, **kwargs):
            return backing.delete(key, **kwargs)

    storage = AmbiguousWriteStorage()
    started = datetime.now(UTC)
    with SessionLocal() as db:
        failed = run_historical_resume_migration(
            db,
            storage,
            upload_root=source_root,
            storage_backend="local",
            max_size_bytes=4096,
            dry_run=False,
            now=started,
        )
    assert failed.failed == 1
    assert "sensitive provider failure" not in json.dumps(asdict(failed))
    with SessionLocal() as db:
        pending = db.get(ResumeHistory, history_id)
        assert pending is not None
        assert pending.storage_state == "PENDING"

    with SessionLocal() as db:
        recovered = run_historical_resume_migration(
            db,
            storage,
            upload_root=source_root,
            storage_backend="local",
            max_size_bytes=4096,
            dry_run=False,
            now=started + timedelta(minutes=16),
        )
    assert recovered.migrated == 1
    assert recovered.failed == 0
    assert storage.put_calls == 1
    assert source.exists()


def test_durable_intent_blocks_concurrent_deletion_and_migration(
    migration_owner,
    tmp_path,
):
    owner_id, prefix = migration_owner
    source_root = tmp_path / "legacy"
    source_root.mkdir()
    source = source_root / "private-concurrent.pdf"
    source.write_bytes(_pdf("concurrent"))
    history_id = _legacy_row(owner_id, prefix, source)
    storage = LocalResumeStorage(tmp_path / "managed", max_object_size_bytes=4096)
    started = datetime.now(UTC)
    observations: list[str] = []

    def inspect_concurrent_operations():
        with SessionLocal() as other_db:
            with pytest.raises(ResumeDeletionConflict):
                delete_managed_resume(
                    other_db,
                    storage,
                    history_id=history_id,
                    user_id=owner_id,
                    configured_backend="local",
                )
        with SessionLocal() as other_db:
            concurrent = run_historical_resume_migration(
                other_db,
                storage,
                upload_root=source_root,
                storage_backend="local",
                max_size_bytes=4096,
                dry_run=False,
                now=started,
            )
        assert concurrent.in_progress == 1
        assert concurrent.migrated == 0
        observations.append("protected")

    with SessionLocal() as db:
        result = run_historical_resume_migration(
            db,
            storage,
            upload_root=source_root,
            storage_backend="local",
            max_size_bytes=4096,
            dry_run=False,
            now=started,
            after_intent=inspect_concurrent_operations,
        )
    assert result.migrated == 1
    assert observations == ["protected"]


def test_interrupted_migration_intent_is_not_consumed_by_deletion_reconciliation(
    migration_owner,
    tmp_path,
):
    owner_id, prefix = migration_owner
    source_root = tmp_path / "legacy"
    source_root.mkdir()
    source = source_root / "private-interrupted.pdf"
    source.write_bytes(_pdf("interrupted"))
    history_id = _legacy_row(owner_id, prefix, source)
    storage = LocalResumeStorage(tmp_path / "managed", max_object_size_bytes=4096)
    started = datetime.now(UTC)

    def interrupt():
        raise RuntimeError("synthetic interruption")

    with SessionLocal() as db:
        with pytest.raises(RuntimeError, match="synthetic interruption"):
            run_historical_resume_migration(
                db,
                storage,
                upload_root=source_root,
                storage_backend="local",
                max_size_bytes=4096,
                dry_run=False,
                now=started,
                after_intent=interrupt,
            )

    with SessionLocal() as db:
        reconciliation = reconcile_managed_resume_operations(
            db,
            storage,
            configured_backend="local",
            now=started + timedelta(minutes=16),
        )
    assert reconciliation.deleted == 0
    assert reconciliation.failed == 0
    with SessionLocal() as db:
        pending = db.get(ResumeHistory, history_id)
        assert pending is not None
        assert pending.storage_state == "PENDING"
        assert pending.storage_path == str(source)


def test_integrity_mismatch_blocks_copy_and_preserves_original(
    migration_owner,
    tmp_path,
):
    owner_id, prefix = migration_owner
    source_root = tmp_path / "legacy"
    source_root.mkdir()
    source = source_root / "private-integrity.pdf"
    payload = _pdf("integrity")
    source.write_bytes(payload)
    history_id = _legacy_row(owner_id, prefix, source, content_hash="0" * 64)
    storage = LocalResumeStorage(tmp_path / "managed", max_object_size_bytes=4096)

    with SessionLocal() as db:
        report = run_historical_resume_migration(
            db,
            storage,
            upload_root=source_root,
            storage_backend="local",
            max_size_bytes=4096,
            dry_run=False,
        )
    assert report.blocked == 1
    assert report.migrated == 0
    assert list(storage.root.iterdir()) == []
    assert source.read_bytes() == payload
    with SessionLocal() as db:
        row = db.get(ResumeHistory, history_id)
        assert row is not None
        assert row.storage_state == "LEGACY"
        assert row.storage_key is None


def test_cli_synthetic_rehearsal_is_safe_resumable_and_idempotent(
    migration_owner,
    tmp_path,
):
    owner_id, prefix = migration_owner
    source_root = tmp_path / "isolated-legacy"
    managed_root = tmp_path / "isolated-managed"
    source_root.mkdir()
    sentinel_file = tmp_path / "unrelated-synthetic-sentinel.txt"
    sentinel_file.write_text("unrelated", encoding="utf-8")

    first_source = source_root / "synthetic-valid.pdf"
    first_payload = _pdf("cli-valid")
    first_source.write_bytes(first_payload)
    first_id = _legacy_row(owner_id, prefix, first_source)
    rehearsal_ids = [first_id]

    with SessionLocal() as db:
        sentinel_user = User(
            full_name="Unrelated Synthetic Sentinel",
            email=f"unrelated-{uuid4().hex}@example.test",
            password_hash=SYNTHETIC_PASSWORD_HASH,
            role=Role.USER,
        )
        db.add(sentinel_user)
        db.commit()
        sentinel_user_id = sentinel_user.id

    try:
        with SessionLocal() as db:
            before = db.get(ResumeHistory, first_id)
            assert before is not None
            original_storage_path = before.storage_path
            assert before.storage_state == "LEGACY"
            assert before.storage_key is None

        dry_run, dry_output = _run_migration_cli(
            source_root=source_root,
            managed_root=managed_root,
        )
        assert dry_run["dry_run"] is True
        assert dry_run["inventory"]["ready"] == 1
        assert dry_run["migrated"] == 0
        assert str(source_root) not in dry_output
        assert first_source.name not in dry_output
        assert not managed_root.exists()
        assert first_source.read_bytes() == first_payload
        with SessionLocal() as db:
            unchanged = db.get(ResumeHistory, first_id)
            assert unchanged is not None
            assert unchanged.storage_state == "LEGACY"
            assert unchanged.storage_key is None
            assert unchanged.storage_path == original_storage_path
            assert unchanged.content_hash is None
            assert unchanged.storage_size_bytes is None

        applied, applied_output = _run_migration_cli(
            source_root=source_root,
            managed_root=managed_root,
            apply=True,
        )
        assert applied["migrated"] == 1
        assert applied["failed"] == 0
        assert str(source_root) not in applied_output
        assert first_source.name not in applied_output
        expected_first_hash = sha256(first_payload).hexdigest()
        with SessionLocal() as db:
            migrated = db.get(ResumeHistory, first_id)
            assert migrated is not None
            assert migrated.storage_state == "AVAILABLE"
            assert migrated.content_hash == expected_first_hash
            assert migrated.storage_size_bytes == len(first_payload)
            assert migrated.storage_path == original_storage_path
            first_key = migrated.storage_key
        assert first_key is not None
        storage = LocalResumeStorage(managed_root, max_object_size_bytes=4096)
        first_metadata = storage.head(first_key)
        assert first_metadata.sha256 == expected_first_hash
        assert first_metadata.size_bytes == len(first_payload)
        assert first_source.read_bytes() == first_payload
        object_paths = sorted(managed_root.rglob("*.pdf"))
        assert len(object_paths) == 1

        repeated, _ = _run_migration_cli(
            source_root=source_root,
            managed_root=managed_root,
            apply=True,
        )
        assert repeated["migrated"] == 0
        assert repeated["already_migrated"] == 1
        assert sorted(managed_root.rglob("*.pdf")) == object_paths

        interrupted_source = source_root / "synthetic-interrupted.pdf"
        interrupted_payload = _pdf("cli-interrupted")
        interrupted_source.write_bytes(interrupted_payload)
        interrupted_id = _legacy_row(owner_id, prefix, interrupted_source)
        rehearsal_ids.append(interrupted_id)
        interrupted_hash = sha256(interrupted_payload).hexdigest()
        interrupted_key = new_resume_storage_key()
        with SessionLocal() as db:
            interrupted = db.get(ResumeHistory, interrupted_id)
            assert interrupted is not None
            interrupted.storage_backend = "local"
            interrupted.storage_key = interrupted_key
            interrupted.storage_state = "PENDING"
            interrupted.storage_size_bytes = len(interrupted_payload)
            interrupted.content_hash = interrupted_hash
            interrupted.storage_updated_at = datetime.now(UTC) - timedelta(minutes=2)
            interrupted_path = interrupted.storage_path
            db.commit()

        recovered, _ = _run_migration_cli(
            source_root=source_root,
            managed_root=managed_root,
            apply=True,
        )
        assert recovered["migrated"] == 1
        assert recovered["failed"] == 0
        with SessionLocal() as db:
            recovered_row = db.get(ResumeHistory, interrupted_id)
            assert recovered_row is not None
            assert recovered_row.storage_state == "AVAILABLE"
            assert recovered_row.storage_key == interrupted_key
            assert recovered_row.content_hash == interrupted_hash
            assert recovered_row.storage_size_bytes == len(interrupted_payload)
            assert recovered_row.storage_path == interrupted_path
        recovered_metadata = storage.head(interrupted_key)
        assert recovered_metadata.sha256 == interrupted_hash
        assert recovered_metadata.size_bytes == len(interrupted_payload)
        assert interrupted_source.read_bytes() == interrupted_payload
        assert len(list(managed_root.rglob("*.pdf"))) == 2

        recovered_repeat, _ = _run_migration_cli(
            source_root=source_root,
            managed_root=managed_root,
            apply=True,
        )
        assert recovered_repeat["migrated"] == 0
        assert recovered_repeat["already_migrated"] == 2
        assert len(list(managed_root.rglob("*.pdf"))) == 2
    finally:
        with SessionLocal() as db:
            db.query(ResumeHistory).filter(
                ResumeHistory.id.in_(rehearsal_ids)
            ).delete(synchronize_session=False)
            from tests.session_helpers import remove_default_r13_subject_states

            remove_default_r13_subject_states(db.connection(), [owner_id, sentinel_user_id])
            db.query(User).filter(User.id == owner_id).delete(
                synchronize_session=False
            )
            db.commit()
            assert db.get(User, sentinel_user_id) is not None
            db.query(User).filter(User.id == sentinel_user_id).delete(
                synchronize_session=False
            )
            db.commit()
        assert sentinel_file.read_text(encoding="utf-8") == "unrelated"
