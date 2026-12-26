from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from threading import Barrier
from uuid import UUID, uuid4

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
from app.resume.resume_parser import ResumeParseError, ResumeParser
from app.resume.skill_extractor import SkillExtractor
from app.repositories.resume_history_repository import ResumeHistoryRepository
from app.services.job_recommendation_service import JobRecommendationService
from app.services import resume_upload_service
from app.services.resume_upload_service import (
    DuplicateResumeUpload,
    ResumeUploadPersistenceError,
    StagedResume,
    persist_processed_resume,
)
from app.storage import LocalResumeStorage, ResumeStorageError, ResumeStorageMetadata
from tests.synthetic_identity import SYNTHETIC_PASSWORD_HASH


def _headers(user_id: int) -> dict[str, str]:
    token = create_access_token(user_id)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def resume_users():
    suffix = uuid4().hex
    with SessionLocal() as db:
        owner = User(
            full_name="Phase 02-A3 Owner",
            email=f"phase02-a3-owner-{suffix}@example.test",
            password_hash=SYNTHETIC_PASSWORD_HASH,
            role=Role.USER,
        )
        other = User(
            full_name="Phase 02-A3 Other",
            email=f"phase02-a3-other-{suffix}@example.test",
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


@pytest.fixture
def upload_dependencies(tmp_path, monkeypatch):
    storage = LocalResumeStorage(tmp_path / "objects", max_object_size_bytes=4096)
    staged_paths: list[Path] = []

    def parse(_self, path: str) -> str:
        staged_paths.append(Path(path))
        assert Path(path).is_file()
        return "Python SQL"

    monkeypatch.setattr(ResumeParser, "extract_text", parse)
    monkeypatch.setattr(
        SkillExtractor,
        "extract_skills",
        lambda _self, _text, db=None: ["Python", "SQL"],
    )
    monkeypatch.setattr(
        resume_api.ats_resume_service,
        "analyze",
        lambda *_args, **_kwargs: {"overall_score": 80},
    )
    monkeypatch.setattr(
        JobRecommendationService,
        "recommend_jobs",
        lambda _self, _db, _skills, ats_score=0: [],
    )
    app.dependency_overrides[resume_api.get_resume_storage] = lambda: storage
    try:
        yield storage, staged_paths
    finally:
        app.dependency_overrides.pop(resume_api.get_resume_storage, None)


def test_upload_uses_managed_storage_and_cleans_private_staging_file(
    resume_users,
    upload_dependencies,
):
    owner_id, _ = resume_users
    storage, staged_paths = upload_dependencies
    payload = b"%PDF-1.7\nprivate synthetic resume"

    with TestClient(app) as client:
        response = client.post(
            "/resume/upload",
            headers=_headers(owner_id),
            files={"file": ("candidate.pdf", payload, "application/pdf")},
        )

    assert response.status_code == 200
    assert len(staged_paths) == 1
    assert not staged_paths[0].exists()
    with SessionLocal() as db:
        row = db.get(ResumeHistory, response.json()["resume_id"])
        assert row is not None
        assert row.user_id == owner_id
        assert row.storage_state == "AVAILABLE"
        assert row.storage_backend == "local"
        assert row.storage_path is None
        assert row.storage_size_bytes == len(payload)
        assert row.content_hash == sha256(payload).hexdigest()
        assert UUID(hex=row.storage_key.removesuffix(".pdf")).version == 4
        key = row.storage_key
    with storage.open(key) as stored:
        assert stored.read() == payload


def test_parse_failure_removes_staging_file_and_creates_no_object_or_row(
    resume_users,
    upload_dependencies,
    monkeypatch,
):
    owner_id, _ = resume_users
    storage, staged_paths = upload_dependencies

    def fail_parse(_self, path: str) -> str:
        staged_paths.append(Path(path))
        raise ResumeParseError("synthetic parse failure")

    monkeypatch.setattr(ResumeParser, "extract_text", fail_parse)
    with TestClient(app) as client:
        response = client.post(
            "/resume/upload",
            headers=_headers(owner_id),
            files={"file": ("candidate.pdf", b"%PDF-invalid", "application/pdf")},
        )

    assert response.status_code == 422
    assert len(staged_paths) == 1
    assert not staged_paths[0].exists()
    assert list(storage.root.iterdir()) == []
    with SessionLocal() as db:
        assert db.query(ResumeHistory).filter_by(user_id=owner_id).count() == 0


@pytest.mark.parametrize(
    ("payload", "size_limit", "expected_status"),
    [
        (b"not-a-pdf", 4096, 415),
        (b"%PDF-" + b"x" * 32, 16, 413),
    ],
)
def test_rejected_uploads_leave_no_temporary_or_stored_file(
    resume_users,
    upload_dependencies,
    tmp_path,
    monkeypatch,
    payload,
    size_limit,
    expected_status,
):
    owner_id, _ = resume_users
    storage, _ = upload_dependencies
    temporary_root = tmp_path / "temporary"
    temporary_root.mkdir()
    monkeypatch.setattr(resume_upload_service.tempfile, "tempdir", str(temporary_root))
    monkeypatch.setattr(resume_api.settings, "MAX_RESUME_SIZE_BYTES", size_limit)

    with TestClient(app) as client:
        response = client.post(
            "/resume/upload",
            headers=_headers(owner_id),
            files={"file": ("candidate.pdf", payload, "application/pdf")},
        )

    assert response.status_code == expected_status
    assert list(temporary_root.iterdir()) == []
    assert list(storage.root.iterdir()) == []


def test_duplicate_upload_is_rejected_by_database_and_extra_object_is_removed(
    resume_users,
    upload_dependencies,
):
    owner_id, _ = resume_users
    storage, _ = upload_dependencies
    payload = b"%PDF-1.7\nduplicate synthetic resume"

    with TestClient(app) as client:
        first = client.post(
            "/resume/upload",
            headers=_headers(owner_id),
            files={"file": ("first.pdf", payload, "application/pdf")},
        )
        second = client.post(
            "/resume/upload",
            headers=_headers(owner_id),
            files={"file": ("second.pdf", payload, "application/pdf")},
        )

    assert first.status_code == 200
    assert second.status_code == 409
    with SessionLocal() as db:
        assert db.query(ResumeHistory).filter_by(user_id=owner_id).count() == 1
    assert len(list(storage.root.glob("*.pdf"))) == 1


def test_concurrent_duplicate_uploads_create_one_available_row_and_object(
    resume_users,
    tmp_path,
):
    owner_id, _ = resume_users
    payload = b"%PDF-1.7\nconcurrent synthetic resume"
    staged_path = tmp_path / "staged.pdf"
    staged_path.write_bytes(payload)
    staged = StagedResume(
        path=staged_path,
        sha256=sha256(payload).hexdigest(),
        size_bytes=len(payload),
    )
    storage = LocalResumeStorage(tmp_path / "objects", max_object_size_bytes=4096)
    start = Barrier(2)

    def upload_once() -> str:
        with SessionLocal() as db:
            start.wait(timeout=5)
            try:
                persist_processed_resume(
                    db,
                    storage,
                    storage_backend="local",
                    staged=staged,
                    filename="concurrent.pdf",
                    skills=["Python"],
                    recommended_jobs=[],
                    user_id=owner_id,
                    ats_analysis={"overall_score": 70},
                )
                return "created"
            except DuplicateResumeUpload:
                return "duplicate"

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _index: upload_once(), range(2)))

    assert sorted(results) == ["created", "duplicate"]
    with SessionLocal() as db:
        rows = db.query(ResumeHistory).filter_by(user_id=owner_id).all()
        assert len(rows) == 1
        assert rows[0].storage_state == "AVAILABLE"
    assert len(list(storage.root.glob("*.pdf"))) == 1


def test_pending_intent_precedes_remote_io_and_version_metadata_is_persisted(
    resume_users,
    tmp_path,
):
    owner_id, _ = resume_users
    payload = b"%PDF-1.7\ndurable intent"
    staged_path = tmp_path / "staged.pdf"
    staged_path.write_bytes(payload)
    staged = StagedResume(
        path=staged_path,
        sha256=sha256(payload).hexdigest(),
        size_bytes=len(payload),
    )

    class ObservingVersionedStorage:
        def put(
            self,
            source,
            *,
            expected_sha256,
            key=None,
            expected_size_bytes=None,
        ):
            assert key is not None
            with SessionLocal() as observer:
                pending = observer.query(ResumeHistory).filter_by(storage_key=key).one()
                assert pending.storage_state == "PENDING"
                assert pending.content_hash == expected_sha256
                assert pending.storage_size_bytes == expected_size_bytes
            assert source.read() == payload
            return ResumeStorageMetadata(
                key=key,
                size_bytes=len(payload),
                sha256=expected_sha256,
                modified_at=datetime.now(UTC),
                etag='"opaque-etag"',
                version_id="version-1",
            )

        def delete(self, _key, **_kwargs):
            return True

    with SessionLocal() as db:
        history = persist_processed_resume(
            db,
            ObservingVersionedStorage(),
            storage_backend="s3",
            staged=staged,
            filename="durable.pdf",
            skills=["Python"],
            recommended_jobs=[],
            user_id=owner_id,
            ats_analysis={"overall_score": 70},
        )
        history_id = history.id

    with SessionLocal() as db:
        stored = db.get(ResumeHistory, history_id)
        assert stored is not None
        assert stored.storage_state == "AVAILABLE"
        assert stored.storage_etag == '"opaque-etag"'
        assert stored.storage_version_id == "version-1"


def test_storage_failure_retains_failed_durable_intent_for_reconciliation(
    resume_users, tmp_path
):
    owner_id, _ = resume_users
    payload = b"%PDF-1.7\nstorage failure"
    staged_path = tmp_path / "staged.pdf"
    staged_path.write_bytes(payload)
    staged = StagedResume(
        path=staged_path,
        sha256=sha256(payload).hexdigest(),
        size_bytes=len(payload),
    )

    class FailingStorage:
        def put(
            self,
            _source,
            *,
            expected_sha256,
            key=None,
            expected_size_bytes=None,
        ):
            assert key is not None
            assert expected_size_bytes == len(payload)
            raise ResumeStorageError("synthetic storage failure")

        def delete(self, _key, **_kwargs):
            return False

    with SessionLocal() as db:
        with pytest.raises(ResumeUploadPersistenceError):
            persist_processed_resume(
                db,
                FailingStorage(),
                storage_backend="local",
                staged=staged,
                filename="storage-failed.pdf",
                skills=["Python"],
                recommended_jobs=[],
                user_id=owner_id,
                ats_analysis={"overall_score": 70},
            )
        row = db.query(ResumeHistory).filter_by(user_id=owner_id).one()
        assert row.storage_state == "FAILED"
        assert row.storage_key is not None
        assert row.content_hash == staged.sha256


def test_final_database_failure_marks_row_failed_and_removes_object(
    resume_users,
    tmp_path,
    monkeypatch,
):
    owner_id, _ = resume_users
    payload = b"%PDF-1.7\nfinalization failure"
    staged_path = tmp_path / "staged.pdf"
    staged_path.write_bytes(payload)
    staged = StagedResume(
        path=staged_path,
        sha256=sha256(payload).hexdigest(),
        size_bytes=len(payload),
    )
    storage = LocalResumeStorage(tmp_path / "objects", max_object_size_bytes=4096)

    with SessionLocal() as db:
        real_commit = db.commit
        commits = 0
        lifecycle_states: list[str] = []

        def fail_available_commit() -> None:
            nonlocal commits
            commits += 1
            changed = [
                item
                for item in [*db.new, *db.dirty]
                if isinstance(item, ResumeHistory)
            ]
            assert len(changed) == 1
            lifecycle_states.append(changed[0].storage_state)
            if commits == 3:
                raise SQLAlchemyError("synthetic final commit failure")
            real_commit()

        monkeypatch.setattr(db, "commit", fail_available_commit)
        with pytest.raises(ResumeUploadPersistenceError):
            persist_processed_resume(
                db,
                storage,
                storage_backend="local",
                staged=staged,
                filename="failed.pdf",
                skills=["Python"],
                recommended_jobs=[],
                user_id=owner_id,
                ats_analysis={"overall_score": 70},
            )
        assert lifecycle_states == ["PENDING", "PENDING", "AVAILABLE", "FAILED"]

    with SessionLocal() as db:
        row = db.query(ResumeHistory).filter_by(user_id=owner_id).one()
        assert row.storage_state == "FAILED"
        assert ResumeHistoryRepository(db).get_all_for_user(owner_id) == []
    assert list(storage.root.iterdir()) == []


def test_normal_owned_reads_exclude_pending_failed_and_other_users(
    resume_users,
):
    owner_id, other_id = resume_users
    with SessionLocal() as db:
        rows = [
            ResumeHistory(user_id=owner_id, filename="legacy.pdf", extracted_skills="legacy", recommended_jobs=0),
            ResumeHistory(user_id=owner_id, filename="available.pdf", extracted_skills="available", recommended_jobs=0, storage_backend="local", storage_key=f"{uuid4().hex}.pdf", storage_state="AVAILABLE"),
            ResumeHistory(user_id=owner_id, filename="pending.pdf", extracted_skills="pending-secret", recommended_jobs=0, storage_backend="local", storage_key=f"{uuid4().hex}.pdf", storage_state="PENDING"),
            ResumeHistory(user_id=owner_id, filename="failed.pdf", extracted_skills="failed-secret", recommended_jobs=0, storage_backend="local", storage_key=f"{uuid4().hex}.pdf", storage_state="FAILED"),
            ResumeHistory(user_id=other_id, filename="other.pdf", extracted_skills="other-secret", recommended_jobs=0),
        ]
        db.add_all(rows)
        db.commit()
        legacy_id = rows[0].id
        available_id = rows[1].id
        pending_id = rows[2].id

    with TestClient(app) as client:
        history = client.get("/resume/history", headers=_headers(owner_id))
        pending_report = client.get(
            f"/resume/ats-report/{pending_id}", headers=_headers(owner_id)
        )
        other_history = client.get("/resume/history", headers=_headers(other_id))

    assert history.status_code == 200
    assert {item["id"] for item in history.json()} == {legacy_id, available_id}
    assert "pending-secret" not in history.text
    assert "failed-secret" not in history.text
    assert "other-secret" not in history.text
    assert pending_report.status_code == 404
    assert [item["filename"] for item in other_history.json()] == ["other.pdf"]


def test_managed_object_deletion_removes_known_object_and_owned_row(
    resume_users,
    tmp_path,
    monkeypatch,
):
    owner_id, _ = resume_users
    payload = b"managed object"
    storage = LocalResumeStorage(tmp_path / "objects", max_object_size_bytes=4096)
    metadata = storage.put(
        source=BytesIO(payload),
        expected_sha256=sha256(payload).hexdigest(),
    )
    with SessionLocal() as db:
        row = ResumeHistory(
            user_id=owner_id,
            filename="managed.pdf",
            extracted_skills="python",
            recommended_jobs=0,
            content_hash=metadata.sha256,
            storage_backend="local",
            storage_key=metadata.key,
            storage_state="AVAILABLE",
            storage_size_bytes=metadata.size_bytes,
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
    assert storage.delete(metadata.key) is False
    with SessionLocal() as db:
        assert db.get(ResumeHistory, row_id) is None
