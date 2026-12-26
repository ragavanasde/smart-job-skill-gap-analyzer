from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from io import BytesIO
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.api import resume_api
from app.core.security import create_token
from tests.session_helpers import create_access_token
from app.db.database import SessionLocal
from app.main import app
from app.models.resume_history import ResumeHistory
from app.models.user import Role, User
from app.services.resume_file_service import (
    ResumeDeletionError,
    delete_managed_resume,
    reconcile_managed_resume_operations,
)
from app.storage import LocalResumeStorage, ResumeStorageError
from tests.synthetic_identity import SYNTHETIC_PASSWORD_HASH


def _headers(user_id: int) -> dict[str, str]:
    token = create_access_token(user_id)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def deletion_users():
    suffix = uuid4().hex
    with SessionLocal() as db:
        owner = User(
            full_name="Managed Deletion Owner",
            email=f"managed-delete-owner-{suffix}@example.test",
            password_hash=SYNTHETIC_PASSWORD_HASH,
            role=Role.USER,
        )
        other = User(
            full_name="Managed Deletion Other",
            email=f"managed-delete-other-{suffix}@example.test",
            password_hash=SYNTHETIC_PASSWORD_HASH,
            role=Role.USER,
        )
        db.add_all([owner, other])
        db.commit()
        result = owner.id, other.id

    yield result

    with SessionLocal() as db:
        from tests.session_helpers import remove_default_r13_subject_states

        remove_default_r13_subject_states(db.connection(), result)
        db.query(User).filter(User.id.in_(result)).delete(synchronize_session=False)
        db.commit()


def _create_managed_resume(
    user_id: int,
    storage: LocalResumeStorage,
    *,
    state: str = "AVAILABLE",
    payload: bytes | None = None,
    storage_updated_at: datetime | None = None,
) -> tuple[int, str]:
    content = payload or f"managed-{uuid4().hex}".encode()
    metadata = storage.put(
        BytesIO(content),
        expected_sha256=sha256(content).hexdigest(),
    )
    with SessionLocal() as db:
        row = ResumeHistory(
            user_id=user_id,
            filename=f"managed-{uuid4().hex}.pdf",
            extracted_skills="python",
            recommended_jobs=0,
            content_hash=metadata.sha256,
            storage_backend="local",
            storage_key=metadata.key,
            storage_state=state,
            storage_size_bytes=metadata.size_bytes,
            storage_updated_at=storage_updated_at or metadata.modified_at,
            deletion_requested_at=(
                datetime.now(UTC) if state == "DELETE_PENDING" else None
            ),
        )
        db.add(row)
        db.commit()
        return row.id, metadata.key


def test_owned_deletion_persists_delete_pending_before_object_removal(
    deletion_users,
    tmp_path,
    monkeypatch,
):
    owner_id, _ = deletion_users
    storage = LocalResumeStorage(tmp_path / "objects", max_object_size_bytes=4096)
    row_id, key = _create_managed_resume(owner_id, storage)

    class ObservingStorage:
        def delete(self, object_key: str, **kwargs) -> bool:
            with SessionLocal() as db:
                row = db.get(ResumeHistory, row_id)
                assert row is not None
                assert row.storage_state == "DELETE_PENDING"
                assert row.deletion_requested_at is not None
            return storage.delete(object_key, **kwargs)

    monkeypatch.setattr(resume_api, "get_resume_storage", ObservingStorage)
    with TestClient(app) as client:
        response = client.delete(
            f"/resume/history/{row_id}", headers=_headers(owner_id)
        )

    assert response.status_code == 200
    assert storage.delete(key) is False
    with SessionLocal() as db:
        assert db.get(ResumeHistory, row_id) is None


def test_managed_deletion_enforces_ownership_without_touching_object(
    deletion_users,
    tmp_path,
    monkeypatch,
):
    owner_id, other_id = deletion_users
    storage = LocalResumeStorage(tmp_path / "objects", max_object_size_bytes=4096)
    row_id, key = _create_managed_resume(owner_id, storage)
    monkeypatch.setattr(
        resume_api,
        "get_resume_storage",
        lambda: pytest.fail("storage must not be called for an unowned record"),
    )

    with TestClient(app) as client:
        response = client.delete(
            f"/resume/history/{row_id}", headers=_headers(other_id)
        )

    assert response.status_code == 404
    assert storage.head(key).key == key
    with SessionLocal() as db:
        assert db.get(ResumeHistory, row_id) is not None


def test_missing_known_object_is_idempotently_confirmed_and_row_is_deleted(
    deletion_users,
    tmp_path,
    monkeypatch,
):
    owner_id, _ = deletion_users
    storage = LocalResumeStorage(tmp_path / "objects", max_object_size_bytes=4096)
    missing_key = f"{uuid4().hex}.pdf"
    with SessionLocal() as db:
        row = ResumeHistory(
            user_id=owner_id,
            filename="missing.pdf",
            extracted_skills="python",
            recommended_jobs=0,
            content_hash=sha256(missing_key.encode()).hexdigest(),
            storage_backend="local",
            storage_key=missing_key,
            storage_state="AVAILABLE",
        )
        db.add(row)
        db.commit()
        row_id = row.id
    monkeypatch.setattr(resume_api, "get_resume_storage", lambda: storage)

    with TestClient(app) as client:
        response = client.delete(
            f"/resume/history/{row_id}", headers=_headers(owner_id)
        )

    assert response.status_code == 200
    with SessionLocal() as db:
        assert db.get(ResumeHistory, row_id) is None


def test_storage_failure_leaves_delete_pending_and_retry_completes(
    deletion_users,
    tmp_path,
    monkeypatch,
):
    owner_id, _ = deletion_users
    storage = LocalResumeStorage(tmp_path / "objects", max_object_size_bytes=4096)
    row_id, key = _create_managed_resume(owner_id, storage)

    class FailingStorage:
        def delete(self, _key: str, **_kwargs) -> bool:
            raise ResumeStorageError("synthetic storage failure")

    monkeypatch.setattr(resume_api, "get_resume_storage", FailingStorage)
    with TestClient(app) as client:
        failed = client.delete(
            f"/resume/history/{row_id}", headers=_headers(owner_id)
        )
    assert failed.status_code == 503
    with SessionLocal() as db:
        pending = db.get(ResumeHistory, row_id)
        assert pending is not None
        assert pending.storage_state == "DELETE_PENDING"
    assert storage.head(key).key == key

    monkeypatch.setattr(resume_api, "get_resume_storage", lambda: storage)
    with TestClient(app) as client:
        retried = client.delete(
            f"/resume/history/{row_id}", headers=_headers(owner_id)
        )
    assert retried.status_code == 200
    assert storage.delete(key) is False
    with SessionLocal() as db:
        assert db.get(ResumeHistory, row_id) is None


def test_database_failure_before_delete_pending_never_touches_object(
    deletion_users,
    tmp_path,
    monkeypatch,
):
    owner_id, _ = deletion_users
    storage = LocalResumeStorage(tmp_path / "objects", max_object_size_bytes=4096)
    row_id, key = _create_managed_resume(owner_id, storage)
    delete_calls = 0

    class ObservingStorage:
        def delete(self, object_key: str, **kwargs) -> bool:
            nonlocal delete_calls
            delete_calls += 1
            return storage.delete(object_key, **kwargs)

    with SessionLocal() as db:
        monkeypatch.setattr(
            db,
            "commit",
            lambda: (_ for _ in ()).throw(SQLAlchemyError("synthetic commit failure")),
        )
        with pytest.raises(ResumeDeletionError):
            delete_managed_resume(
                db,
                ObservingStorage(),
                history_id=row_id,
                user_id=owner_id,
                configured_backend="local",
            )

    assert delete_calls == 0
    assert storage.head(key).key == key
    with SessionLocal() as db:
        row = db.get(ResumeHistory, row_id)
        assert row is not None
        assert row.storage_state == "AVAILABLE"


def test_database_failure_after_object_deletion_is_retryable(
    deletion_users,
    tmp_path,
    monkeypatch,
):
    owner_id, _ = deletion_users
    storage = LocalResumeStorage(tmp_path / "objects", max_object_size_bytes=4096)
    row_id, key = _create_managed_resume(owner_id, storage)

    with SessionLocal() as db:
        real_commit = db.commit
        commits = 0

        def fail_second_commit() -> None:
            nonlocal commits
            commits += 1
            if commits == 2:
                raise SQLAlchemyError("synthetic metadata cleanup failure")
            real_commit()

        monkeypatch.setattr(db, "commit", fail_second_commit)
        with pytest.raises(ResumeDeletionError):
            delete_managed_resume(
                db,
                storage,
                history_id=row_id,
                user_id=owner_id,
                configured_backend="local",
            )

    assert storage.delete(key) is False
    with SessionLocal() as db:
        row = db.get(ResumeHistory, row_id)
        assert row is not None
        assert row.storage_state == "DELETE_PENDING"
        delete_managed_resume(
            db,
            storage,
            history_id=row_id,
            user_id=owner_id,
            configured_backend="local",
        )
    with SessionLocal() as db:
        assert db.get(ResumeHistory, row_id) is None


def test_managed_deletion_uses_persisted_exact_version_metadata(
    deletion_users,
):
    owner_id, _ = deletion_users
    payload = b"versioned private resume"
    key = f"{uuid4().hex}.pdf"
    digest = sha256(payload).hexdigest()
    with SessionLocal() as db:
        row = ResumeHistory(
            user_id=owner_id,
            filename="versioned.pdf",
            extracted_skills="python",
            recommended_jobs=0,
            content_hash=digest,
            storage_backend="s3",
            storage_key=key,
            storage_state="AVAILABLE",
            storage_size_bytes=len(payload),
            storage_etag='"opaque-etag"',
            storage_version_id="version-1",
            storage_updated_at=datetime.now(UTC),
        )
        db.add(row)
        db.commit()
        row_id = row.id

    calls: list[dict] = []

    class RecordingStorage:
        def delete(self, object_key: str, **kwargs) -> bool:
            calls.append({"key": object_key, **kwargs})
            return True

    with SessionLocal() as db:
        delete_managed_resume(
            db,
            RecordingStorage(),
            history_id=row_id,
            user_id=owner_id,
            configured_backend="s3",
        )

    assert calls == [
        {
            "key": key,
            "version_id": "version-1",
            "expected_sha256": digest,
            "expected_size_bytes": len(payload),
        }
    ]
    with SessionLocal() as db:
        assert db.get(ResumeHistory, row_id) is None


def test_concurrent_managed_deletion_requests_are_safe_and_idempotent(
    deletion_users,
    tmp_path,
):
    owner_id, _ = deletion_users
    storage = LocalResumeStorage(tmp_path / "objects", max_object_size_bytes=4096)
    row_id, key = _create_managed_resume(owner_id, storage)
    deleting = Barrier(2)

    class ConcurrentStorage:
        def delete(self, object_key: str, **kwargs) -> bool:
            deleting.wait(timeout=5)
            return storage.delete(object_key, **kwargs)

    concurrent_storage = ConcurrentStorage()

    def delete_once() -> str:
        with SessionLocal() as db:
            delete_managed_resume(
                db,
                concurrent_storage,
                history_id=row_id,
                user_id=owner_id,
                configured_backend="local",
            )
        return "deleted"

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _index: delete_once(), range(2)))

    assert results == ["deleted", "deleted"]
    assert storage.delete(key) is False
    with SessionLocal() as db:
        assert db.get(ResumeHistory, row_id) is None


def test_reconciliation_handles_interrupted_known_rows_and_ignores_unknown_objects(
    deletion_users,
    tmp_path,
):
    owner_id, _ = deletion_users
    storage = LocalResumeStorage(tmp_path / "objects", max_object_size_bytes=4096)
    now = datetime.now(UTC)
    delete_id, _ = _create_managed_resume(
        owner_id,
        storage,
        state="DELETE_PENDING",
        storage_updated_at=now - timedelta(minutes=1),
    )
    failed_id, _ = _create_managed_resume(
        owner_id,
        storage,
        state="FAILED",
        storage_updated_at=now - timedelta(minutes=1),
    )
    stale_id, _ = _create_managed_resume(
        owner_id,
        storage,
        state="PENDING",
        storage_updated_at=now - timedelta(minutes=30),
    )
    recent_id, recent_key = _create_managed_resume(
        owner_id,
        storage,
        state="PENDING",
        storage_updated_at=now,
    )
    unknown_payload = b"not referenced by the database"
    unknown = storage.put(
        BytesIO(unknown_payload),
        expected_sha256=sha256(unknown_payload).hexdigest(),
    )
    with SessionLocal() as db:
        invalid = ResumeHistory(
            user_id=owner_id,
            filename="invalid-key.pdf",
            extracted_skills="python",
            recommended_jobs=0,
            content_hash=sha256(b"invalid-key").hexdigest(),
            storage_backend="local",
            storage_key="not-a-managed-key.pdf",
            storage_state="FAILED",
            storage_updated_at=now - timedelta(minutes=30),
        )
        db.add(invalid)
        db.commit()
        invalid_id = invalid.id

        result = reconcile_managed_resume_operations(
            db,
            storage,
            configured_backend="local",
            stale_after=timedelta(minutes=15),
            now=now,
        )

    assert result.deleted == 3
    assert result.failed == 0
    assert result.skipped == 1
    with SessionLocal() as db:
        assert db.get(ResumeHistory, delete_id) is None
        assert db.get(ResumeHistory, failed_id) is None
        assert db.get(ResumeHistory, stale_id) is None
        assert db.get(ResumeHistory, recent_id) is not None
        assert db.get(ResumeHistory, invalid_id) is not None
    assert storage.head(recent_key).key == recent_key
    assert storage.head(unknown.key).sha256 == sha256(unknown_payload).hexdigest()
