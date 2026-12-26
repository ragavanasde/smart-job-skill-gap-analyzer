from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import logging
import os
from pathlib import Path
import stat
from uuid import UUID, uuid4

from sqlalchemy import and_, or_
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.resume_history import ResumeHistory
from app.storage import ResumeStorage, ResumeStorageError


logger = logging.getLogger(__name__)


class ResumeStoragePathError(ValueError):
    """The persisted path cannot be proven safe for deletion."""


class ResumeDeletionError(RuntimeError):
    """The database/file deletion could not be completed safely."""


class ResumeDeletionNotFound(ResumeDeletionError):
    """No owned resume record exists for the requested identifier."""


class ResumeDeletionConflict(ResumeDeletionError):
    """The resume lifecycle does not permit this deletion attempt."""


@dataclass(frozen=True)
class ResumeDeletionResult:
    cleanup_pending: bool = False


@dataclass(frozen=True)
class ResumeReconciliationResult:
    deleted: int = 0
    failed: int = 0
    skipped: int = 0


def _is_symlink(path: Path) -> bool:
    return path.is_symlink()


def _remove_staged_file(path: Path) -> None:
    path.unlink()


def _safe_storage_path(upload_dir: Path, storage_path: str | None) -> Path | None:
    if not storage_path:
        return None

    root = Path(os.path.abspath(upload_dir))
    candidate = Path(storage_path)
    if not candidate.is_absolute():
        candidate = Path(os.path.abspath(candidate))

    # Uploaded resumes are direct children with generated names. Requiring
    # lexical and resolved containment rejects traversal and parent-directory
    # symlink escapes without ever following a file symlink for deletion.
    if candidate.parent != root or _is_symlink(candidate):
        raise ResumeStoragePathError("Resume storage path is outside the upload root")

    resolved_root = root.resolve(strict=False)
    resolved_candidate = candidate.resolve(strict=False)
    if resolved_candidate.parent != resolved_root:
        raise ResumeStoragePathError("Resume storage path is outside the upload root")
    if candidate.exists() and not candidate.is_file():
        raise ResumeStoragePathError("Resume storage path is not a regular file")
    return candidate


def open_legacy_resume_for_read(upload_dir: Path, storage_path: str | None):
    """Open a reviewed legacy resume without following a replacement symlink."""
    path = _safe_storage_path(upload_dir, storage_path)
    if path is None:
        raise ResumeStoragePathError("Legacy resume path is unavailable")
    try:
        before = path.lstat()
        if stat.S_ISLNK(before.st_mode) or not stat.S_ISREG(before.st_mode):
            raise ResumeStoragePathError("Legacy resume is not a regular file")
        descriptor = os.open(
            path,
            os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0),
        )
        opened = os.fstat(descriptor)
        if not stat.S_ISREG(opened.st_mode) or not os.path.samestat(before, opened):
            os.close(descriptor)
            raise ResumeStoragePathError("Legacy resume changed during authorization")
        return os.fdopen(descriptor, "rb")
    except ResumeStoragePathError:
        raise
    except OSError as exc:
        raise ResumeStoragePathError("Legacy resume is unavailable") from exc


def delete_resume_with_file(
    db: Session,
    history: ResumeHistory,
    upload_dir: Path,
) -> ResumeDeletionResult:
    """Delete an owned resume while keeping database/file failures recoverable."""
    original = _safe_storage_path(upload_dir, history.storage_path)
    staged: Path | None = None

    if original is not None and original.exists():
        staged = original.parent / f".delete-{uuid4().hex}.tmp"
        try:
            original.replace(staged)
        except OSError as exc:
            raise ResumeDeletionError("Unable to stage resume file deletion") from exc

    try:
        db.delete(history)
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        if staged is not None and staged.exists():
            try:
                staged.replace(original)
            except OSError as restore_exc:
                logger.critical(
                    "Resume deletion rollback requires manual file recovery for resume_id=%s",
                    history.id,
                )
                raise ResumeDeletionError(
                    "Resume deletion rollback could not restore the staged file"
                ) from restore_exc
        raise ResumeDeletionError("Unable to delete resume record") from exc

    if staged is not None:
        try:
            _remove_staged_file(staged)
        except OSError:
            # The record is gone and the file has an unguessable staged name.
            # Retain it for reviewed cleanup rather than risk an unsafe delete.
            logger.error(
                "Resume file cleanup pending after record deletion for resume_id=%s",
                history.id,
            )
            return ResumeDeletionResult(cleanup_pending=True)

    return ResumeDeletionResult()


def _managed_storage_key(
    history: ResumeHistory,
    configured_backend: str,
) -> str:
    if history.storage_backend != configured_backend or not history.storage_key:
        raise ResumeDeletionConflict(
            "Resume storage identity is unavailable for safe deletion"
        )
    key = history.storage_key
    if not key.endswith(".pdf"):
        raise ResumeDeletionConflict("Resume storage key is invalid")
    stem = key[:-4]
    try:
        parsed = UUID(hex=stem)
    except (ValueError, AttributeError) as exc:
        raise ResumeDeletionConflict("Resume storage key is invalid") from exc
    if parsed.version != 4 or parsed.hex != stem:
        raise ResumeDeletionConflict("Resume storage key is invalid")
    return key


def delete_managed_resume(
    db: Session,
    storage: ResumeStorage,
    *,
    history_id: int,
    user_id: int,
    configured_backend: str,
    allow_stale_pending: bool = False,
    pending_before: datetime | None = None,
) -> ResumeDeletionResult:
    """Delete one known owned object through a retry-safe lifecycle."""
    try:
        history = (
            db.query(ResumeHistory)
            .filter(
                ResumeHistory.id == history_id,
                ResumeHistory.user_id == user_id,
            )
            .with_for_update()
            .first()
        )
    except SQLAlchemyError as exc:
        db.rollback()
        raise ResumeDeletionError("Unable to lock resume for deletion") from exc

    if history is None:
        raise ResumeDeletionNotFound("Resume history not found")
    if history.storage_state == "LEGACY":
        raise ResumeDeletionConflict("Legacy resume requires legacy deletion")

    key = _managed_storage_key(history, configured_backend)
    if history.storage_state == "PENDING":
        is_stale = (
            allow_stale_pending
            and pending_before is not None
            and history.storage_updated_at is not None
            and history.storage_updated_at <= pending_before
        )
        if not is_stale:
            db.rollback()
            raise ResumeDeletionConflict("Resume upload is still pending")
    elif history.storage_state not in {
        "AVAILABLE",
        "DELETE_PENDING",
        "FAILED",
        "MISSING",
    }:
        db.rollback()
        raise ResumeDeletionConflict("Resume lifecycle cannot be deleted safely")

    if history.storage_state != "DELETE_PENDING":
        history.storage_state = "DELETE_PENDING"
        history.deletion_requested_at = datetime.now(UTC)
        history.storage_updated_at = datetime.now(UTC)
    try:
        # Commit even for a retry so the row lock is never held during an
        # external storage operation.
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        raise ResumeDeletionError(
            "Unable to persist resume deletion request"
        ) from exc

    try:
        storage.delete(
            key,
            version_id=history.storage_version_id,
            expected_sha256=history.content_hash,
            expected_size_bytes=history.storage_size_bytes,
        )
    except ResumeStorageError as exc:
        raise ResumeDeletionError("Resume object deletion failed") from exc

    try:
        pending = (
            db.query(ResumeHistory)
            .filter(
                ResumeHistory.id == history_id,
                ResumeHistory.user_id == user_id,
                ResumeHistory.storage_backend == configured_backend,
                ResumeHistory.storage_key == key,
            )
            .with_for_update()
            .first()
        )
        if pending is None:
            return ResumeDeletionResult()
        if pending.storage_state != "DELETE_PENDING":
            db.rollback()
            raise ResumeDeletionConflict(
                "Resume deletion state changed during processing"
            )
        db.delete(pending)
        db.commit()
    except ResumeDeletionConflict:
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        raise ResumeDeletionError(
            "Resume object is absent but metadata cleanup is pending"
        ) from exc

    return ResumeDeletionResult()


def reconcile_managed_resume_operations(
    db: Session,
    storage: ResumeStorage,
    *,
    configured_backend: str,
    stale_after: timedelta = timedelta(minutes=15),
    limit: int = 100,
    now: datetime | None = None,
) -> ResumeReconciliationResult:
    """Retry only database-known managed operations; never scan storage."""
    current_time = now or datetime.now(UTC)
    pending_before = current_time - stale_after
    candidates = (
        db.query(ResumeHistory.id, ResumeHistory.user_id)
        .filter(
            ResumeHistory.storage_backend == configured_backend,
            or_(
                ResumeHistory.storage_state == "DELETE_PENDING",
                and_(
                    ResumeHistory.storage_state == "FAILED",
                    ResumeHistory.storage_path.is_(None),
                ),
                and_(
                    ResumeHistory.storage_state == "PENDING",
                    ResumeHistory.storage_path.is_(None),
                    ResumeHistory.storage_updated_at.is_not(None),
                    ResumeHistory.storage_updated_at <= pending_before,
                ),
            ),
        )
        .order_by(ResumeHistory.id)
        .limit(max(1, min(limit, 1000)))
        .all()
    )
    deleted = failed = skipped = 0
    for history_id, user_id in candidates:
        if user_id is None:
            skipped += 1
            continue
        try:
            delete_managed_resume(
                db,
                storage,
                history_id=history_id,
                user_id=user_id,
                configured_backend=configured_backend,
                allow_stale_pending=True,
                pending_before=pending_before,
            )
        except (ResumeDeletionConflict, ResumeDeletionNotFound):
            db.rollback()
            skipped += 1
        except ResumeDeletionError:
            db.rollback()
            failed += 1
        else:
            deleted += 1
    return ResumeReconciliationResult(
        deleted=deleted,
        failed=failed,
        skipped=skipped,
    )
