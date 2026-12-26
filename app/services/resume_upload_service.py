from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
import hashlib
import logging
from pathlib import Path
import tempfile
from typing import AsyncIterator, Callable

from fastapi import UploadFile
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.resume_history import ResumeHistory
from app.storage import (
    ResumeStorage,
    ResumeStorageError,
    ResumeStorageMetadata,
    new_resume_storage_key,
)


logger = logging.getLogger(__name__)
_CHUNK_SIZE = 64 * 1024


class ResumeUploadError(RuntimeError):
    """Base error for a recoverable resume upload failure."""


class ResumeUploadTooLarge(ResumeUploadError):
    """The staged upload exceeded the configured limit."""


class InvalidResumePDF(ResumeUploadError):
    """The staged upload does not have the required PDF signature."""


class DuplicateResumeUpload(ResumeUploadError):
    """The same user already owns a row with this content digest."""


class ResumeUploadPersistenceError(ResumeUploadError):
    """Storage and database state could not be completed consistently."""


@dataclass(frozen=True)
class StagedResume:
    path: Path
    sha256: str
    size_bytes: int


@asynccontextmanager
async def stage_pdf_upload(
    upload: UploadFile,
    *,
    max_size_bytes: int,
) -> AsyncIterator[StagedResume]:
    """Copy an untrusted upload to a private bounded temporary file."""
    path: Path | None = None
    digest = hashlib.sha256()
    size = 0
    signature = bytearray()
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            prefix="sjsg-resume-",
            suffix=".pdf",
            delete=False,
        ) as staged:
            path = Path(staged.name)
            while True:
                chunk = await upload.read(_CHUNK_SIZE)
                if not chunk:
                    break
                size += len(chunk)
                if size > max_size_bytes:
                    raise ResumeUploadTooLarge(
                        "Resume exceeds the maximum allowed size"
                    )
                if len(signature) < 5:
                    signature.extend(chunk[: 5 - len(signature)])
                digest.update(chunk)
                staged.write(chunk)

        if bytes(signature) != b"%PDF-":
            raise InvalidResumePDF("Invalid PDF file")
        yield StagedResume(path=path, sha256=digest.hexdigest(), size_bytes=size)
    finally:
        if path is not None:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                logger.error("Temporary resume cleanup requires operator review")


def _delete_object_best_effort(
    storage: ResumeStorage,
    key: str,
    *,
    version_id: str | None = None,
    expected_sha256: str | None = None,
    expected_size_bytes: int | None = None,
) -> None:
    try:
        storage.delete(
            key,
            version_id=version_id,
            expected_sha256=expected_sha256,
            expected_size_bytes=expected_size_bytes,
        )
    except ResumeStorageError:
        logger.error("Resume object cleanup requires reconciliation")


def _mark_failed_and_cleanup(
    db: Session,
    storage: ResumeStorage,
    *,
    history_id: int,
    storage_key: str,
    expected_sha256: str,
    expected_size_bytes: int,
    metadata: ResumeStorageMetadata | None = None,
) -> None:
    try:
        failed = db.get(ResumeHistory, history_id)
        if failed is not None:
            failed.storage_state = "FAILED"
            failed.storage_updated_at = datetime.now(UTC)
            if metadata is not None:
                failed.storage_size_bytes = metadata.size_bytes
                failed.storage_etag = metadata.etag
                failed.storage_version_id = metadata.version_id
            db.commit()
    except SQLAlchemyError:
        db.rollback()
        logger.critical("Resume upload lifecycle reconciliation is required")
    _delete_object_best_effort(
        storage,
        storage_key,
        version_id=metadata.version_id if metadata is not None else None,
        expected_sha256=expected_sha256,
        expected_size_bytes=expected_size_bytes,
    )


def persist_processed_resume(
    db: Session,
    storage: ResumeStorage,
    *,
    storage_backend: str,
    staged: StagedResume,
    filename: str,
    skills: list[str],
    recommended_jobs: list[dict],
    user_id: int,
    ats_analysis: dict,
    before_available: Callable[[], None] | None = None,
) -> ResumeHistory:
    """Persist an object and move its owned database row PENDING -> AVAILABLE."""
    storage_key = new_resume_storage_key()
    history = ResumeHistory(
        filename=filename,
        extracted_skills=", ".join(skills),
        recommended_jobs=len(recommended_jobs),
        user_id=user_id,
        content_hash=staged.sha256,
        ats_analysis=ats_analysis,
        storage_backend=storage_backend,
        storage_key=storage_key,
        storage_state="PENDING",
        storage_size_bytes=staged.size_bytes,
        storage_updated_at=datetime.now(UTC),
    )
    try:
        db.add(history)
        db.commit()
        db.refresh(history)
    except IntegrityError as exc:
        db.rollback()
        duplicate = (
            db.query(ResumeHistory.id)
            .filter(
                ResumeHistory.user_id == user_id,
                ResumeHistory.content_hash == staged.sha256,
            )
            .first()
        )
        if duplicate is not None:
            raise DuplicateResumeUpload(
                "This resume was already uploaded"
            ) from exc
        raise ResumeUploadPersistenceError(
            "Resume metadata could not be stored"
        ) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise ResumeUploadPersistenceError(
            "Resume upload intent could not be stored"
        ) from exc

    try:
        with staged.path.open("rb") as source:
            metadata = storage.put(
                source,
                expected_sha256=staged.sha256,
                key=storage_key,
                expected_size_bytes=staged.size_bytes,
            )
    except (OSError, ResumeStorageError) as exc:
        _mark_failed_and_cleanup(
            db,
            storage,
            history_id=history.id,
            storage_key=storage_key,
            expected_sha256=staged.sha256,
            expected_size_bytes=staged.size_bytes,
        )
        raise ResumeUploadPersistenceError(
            "Resume object could not be stored"
        ) from exc

    if (
        metadata.key != storage_key
        or metadata.sha256 != staged.sha256
        or metadata.size_bytes != staged.size_bytes
    ):
        _mark_failed_and_cleanup(
            db,
            storage,
            history_id=history.id,
            storage_key=storage_key,
            expected_sha256=staged.sha256,
            expected_size_bytes=staged.size_bytes,
            metadata=metadata,
        )
        raise ResumeUploadPersistenceError(
            "Resume object verification did not match the staged upload"
        )

    try:
        history.storage_size_bytes = metadata.size_bytes
        history.storage_etag = metadata.etag
        history.storage_version_id = metadata.version_id
        history.storage_updated_at = metadata.modified_at
        db.commit()
        db.refresh(history)
    except SQLAlchemyError as exc:
        db.rollback()
        _mark_failed_and_cleanup(
            db,
            storage,
            history_id=history.id,
            storage_key=storage_key,
            expected_sha256=staged.sha256,
            expected_size_bytes=staged.size_bytes,
            metadata=metadata,
        )
        raise ResumeUploadPersistenceError(
            "Resume object metadata could not be stored"
        ) from exc

    try:
        if before_available is not None:
            before_available()
        history.storage_state = "AVAILABLE"
        history.storage_updated_at = datetime.now(UTC)
        db.commit()
        db.refresh(history)
    except Exception as exc:
        db.rollback()
        _mark_failed_and_cleanup(
            db,
            storage,
            history_id=history.id,
            storage_key=storage_key,
            expected_sha256=staged.sha256,
            expected_size_bytes=staged.size_bytes,
            metadata=metadata,
        )
        raise ResumeUploadPersistenceError(
            "Resume upload could not be finalized"
        ) from exc

    return history
