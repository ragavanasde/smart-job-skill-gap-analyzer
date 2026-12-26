from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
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
from app.services import resume_file_service
from app.services.resume_file_service import (
    ResumeDeletionError,
    delete_resume_with_file,
)
from tests.synthetic_identity import SYNTHETIC_PASSWORD_HASH


def _headers(user_id: int) -> dict[str, str]:
    token = create_access_token(user_id)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def resume_owner():
    suffix = uuid4().hex
    with SessionLocal() as db:
        user = User(
            full_name="Resume Privacy Owner",
            email=f"resume-privacy-{suffix}@example.test",
            password_hash=SYNTHETIC_PASSWORD_HASH,
            role=Role.USER,
        )
        db.add(user)
        db.commit()
        user_id = user.id

    yield user_id

    with SessionLocal() as db:
        from tests.session_helpers import remove_default_r13_subject_states

        remove_default_r13_subject_states(db.connection(), [user_id])
        db.query(User).filter(User.id == user_id).delete(synchronize_session=False)
        db.commit()


def _resume(user_id: int, storage_path: str | None, filename: str = "display.pdf") -> int:
    with SessionLocal() as db:
        row = ResumeHistory(
            user_id=user_id,
            filename=filename,
            extracted_skills="python",
            recommended_jobs=0,
            storage_path=storage_path,
        )
        db.add(row)
        db.commit()
        return row.id


def test_delete_uses_stored_path_and_never_the_display_filename(
    resume_owner, tmp_path, monkeypatch
):
    monkeypatch.setattr(resume_api, "UPLOAD_DIR", tmp_path)
    stored_file = tmp_path / f"{uuid4().hex}.pdf"
    display_file = tmp_path / "display.pdf"
    stored_file.write_bytes(b"private resume")
    display_file.write_bytes(b"unrelated file")
    resume_id = _resume(resume_owner, str(stored_file))

    with TestClient(app) as client:
        response = client.delete(
            f"/resume/history/{resume_id}", headers=_headers(resume_owner)
        )

    assert response.status_code == 200
    assert response.json() == {"status": "deleted"}
    assert not stored_file.exists()
    assert display_file.read_bytes() == b"unrelated file"
    with SessionLocal() as db:
        assert db.get(ResumeHistory, resume_id) is None


def test_traversal_path_is_rejected_without_deleting_file_or_record(
    resume_owner, tmp_path, monkeypatch
):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    outside_file = tmp_path / "outside.pdf"
    outside_file.write_bytes(b"must remain")
    monkeypatch.setattr(resume_api, "UPLOAD_DIR", upload_dir)
    resume_id = _resume(resume_owner, str(upload_dir / ".." / "outside.pdf"))

    with TestClient(app) as client:
        response = client.delete(
            f"/resume/history/{resume_id}", headers=_headers(resume_owner)
        )

    assert response.status_code == 409
    assert response.json() == {"detail": "Resume file cannot be safely deleted"}
    assert outside_file.read_bytes() == b"must remain"
    with SessionLocal() as db:
        assert db.get(ResumeHistory, resume_id) is not None


def test_symlink_storage_path_is_rejected_without_deleting_record(
    resume_owner, tmp_path, monkeypatch
):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    candidate = upload_dir / "linked.pdf"
    candidate.write_bytes(b"placeholder")
    monkeypatch.setattr(resume_api, "UPLOAD_DIR", upload_dir)
    monkeypatch.setattr(
        resume_file_service,
        "_is_symlink",
        lambda path: path == candidate,
    )
    resume_id = _resume(resume_owner, str(candidate))

    with TestClient(app) as client:
        response = client.delete(
            f"/resume/history/{resume_id}", headers=_headers(resume_owner)
        )

    assert response.status_code == 409
    assert candidate.read_bytes() == b"placeholder"
    with SessionLocal() as db:
        assert db.get(ResumeHistory, resume_id) is not None


def test_missing_owned_file_allows_safe_record_deletion(
    resume_owner, tmp_path, monkeypatch
):
    monkeypatch.setattr(resume_api, "UPLOAD_DIR", tmp_path)
    missing_file = tmp_path / f"{uuid4().hex}.pdf"
    resume_id = _resume(resume_owner, str(missing_file))

    with TestClient(app) as client:
        response = client.delete(
            f"/resume/history/{resume_id}", headers=_headers(resume_owner)
        )

    assert response.status_code == 200
    with SessionLocal() as db:
        assert db.get(ResumeHistory, resume_id) is None


class _FailingCommitSession:
    def __init__(self):
        self.deleted = False
        self.rolled_back = False

    def delete(self, _history) -> None:
        self.deleted = True

    def commit(self) -> None:
        raise SQLAlchemyError("synthetic commit failure")

    def rollback(self) -> None:
        self.rolled_back = True


def test_database_failure_restores_staged_file(tmp_path):
    original = tmp_path / "stored.pdf"
    original.write_bytes(b"recoverable")
    history = SimpleNamespace(id=123, storage_path=str(original))
    db = _FailingCommitSession()

    with pytest.raises(ResumeDeletionError):
        delete_resume_with_file(db, history, tmp_path)

    assert db.deleted is True
    assert db.rolled_back is True
    assert original.read_bytes() == b"recoverable"
    assert list(tmp_path.glob(".delete-*.tmp")) == []


class _SuccessfulSession:
    def delete(self, _history) -> None:
        pass

    def commit(self) -> None:
        pass

    def rollback(self) -> None:
        raise AssertionError("rollback is not expected")


def test_post_commit_cleanup_failure_leaves_only_quarantined_file(
    tmp_path, monkeypatch
):
    original = tmp_path / "stored.pdf"
    original.write_bytes(b"quarantined")
    history = SimpleNamespace(id=456, storage_path=str(original))

    def fail_cleanup(_path: Path) -> None:
        raise OSError("synthetic cleanup failure")

    monkeypatch.setattr(resume_file_service, "_remove_staged_file", fail_cleanup)
    result = delete_resume_with_file(_SuccessfulSession(), history, tmp_path)

    assert result.cleanup_pending is True
    assert not original.exists()
    staged = list(tmp_path.glob(".delete-*.tmp"))
    assert len(staged) == 1
    assert staged[0].read_bytes() == b"quarantined"
