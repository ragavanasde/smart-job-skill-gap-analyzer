from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import hashlib
import os
from pathlib import Path
import stat
from typing import BinaryIO, Callable, Iterator

from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.resume_history import ResumeHistory
from app.models.user import User
from app.storage import (
    ResumeObjectNotFound,
    ResumeStorage,
    ResumeStorageError,
    ResumeStorageMetadata,
    new_resume_storage_key,
)


_CHUNK_SIZE = 64 * 1024


class HistoricalResumeMigrationError(RuntimeError):
    """A historical resume could not be migrated safely."""


class HistoricalResumeMigrationConflict(HistoricalResumeMigrationError):
    """A lifecycle or concurrency conflict prevents migration."""


@dataclass(frozen=True)
class LegacyFileInspection:
    sha256: str
    size_bytes: int


@dataclass(frozen=True)
class HistoricalResumeInventoryItem:
    history_id: int
    status: str
    reason: str
    size_bytes: int | None = None


@dataclass(frozen=True)
class HistoricalResumeInventoryReport:
    total: int
    ready: int
    recoverable: int
    in_progress: int
    migrated: int
    blocked: int
    items: tuple[HistoricalResumeInventoryItem, ...]


@dataclass(frozen=True)
class HistoricalResumeMigrationOutcome:
    history_id: int
    status: str
    reason: str


@dataclass(frozen=True)
class HistoricalResumeMigrationReport:
    dry_run: bool
    inventory: HistoricalResumeInventoryReport
    migrated: int = 0
    already_migrated: int = 0
    in_progress: int = 0
    blocked: int = 0
    failed: int = 0
    outcomes: tuple[HistoricalResumeMigrationOutcome, ...] = ()


def _candidate_path(upload_root: Path, storage_path: str | None) -> Path:
    if not storage_path:
        raise HistoricalResumeMigrationError("missing_path")
    root = Path(os.path.abspath(upload_root))
    if root.is_symlink():
        raise HistoricalResumeMigrationError("unsafe_source_root")
    try:
        resolved_root = root.resolve(strict=True)
    except OSError as exc:
        raise HistoricalResumeMigrationError("unavailable_source_root") from exc
    if not resolved_root.is_dir():
        raise HistoricalResumeMigrationError("unavailable_source_root")

    candidate = Path(storage_path)
    if not candidate.is_absolute():
        candidate = Path(os.path.abspath(candidate))
    if candidate.parent != root:
        raise HistoricalResumeMigrationError("invalid_path")
    if candidate.is_symlink():
        raise HistoricalResumeMigrationError("symlink_file")
    try:
        resolved_parent = candidate.parent.resolve(strict=True)
    except OSError as exc:
        raise HistoricalResumeMigrationError("invalid_path") from exc
    if resolved_parent != resolved_root:
        raise HistoricalResumeMigrationError("invalid_path")
    return candidate


def _inspect_legacy_file(
    upload_root: Path,
    storage_path: str | None,
    *,
    max_size_bytes: int,
) -> LegacyFileInspection:
    path = _candidate_path(upload_root, storage_path)
    try:
        before = path.lstat()
    except FileNotFoundError as exc:
        raise HistoricalResumeMigrationError("missing_file") from exc
    except OSError as exc:
        raise HistoricalResumeMigrationError("unreadable_file") from exc
    if stat.S_ISLNK(before.st_mode):
        raise HistoricalResumeMigrationError("symlink_file")
    if not stat.S_ISREG(before.st_mode):
        raise HistoricalResumeMigrationError("non_regular_file")
    if before.st_size > max_size_bytes:
        raise HistoricalResumeMigrationError("oversized_file")

    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
    flags |= getattr(os, "O_NOFOLLOW", 0)
    descriptor: int | None = None
    digest = hashlib.sha256()
    size = 0
    signature = bytearray()
    try:
        descriptor = os.open(path, flags)
        opened = os.fstat(descriptor)
        if not stat.S_ISREG(opened.st_mode) or not os.path.samestat(before, opened):
            raise HistoricalResumeMigrationError("changed_file")
        with os.fdopen(descriptor, "rb") as source:
            descriptor = None
            while True:
                chunk = source.read(_CHUNK_SIZE)
                if not chunk:
                    break
                size += len(chunk)
                if size > max_size_bytes:
                    raise HistoricalResumeMigrationError("oversized_file")
                if len(signature) < 5:
                    signature.extend(chunk[: 5 - len(signature)])
                digest.update(chunk)
    except HistoricalResumeMigrationError:
        raise
    except FileNotFoundError as exc:
        raise HistoricalResumeMigrationError("missing_file") from exc
    except OSError as exc:
        raise HistoricalResumeMigrationError("unreadable_file") from exc
    finally:
        if descriptor is not None:
            os.close(descriptor)

    if bytes(signature) != b"%PDF-":
        raise HistoricalResumeMigrationError("invalid_pdf")
    return LegacyFileInspection(sha256=digest.hexdigest(), size_bytes=size)


@contextmanager
def _open_verified_legacy_source(
    upload_root: Path,
    storage_path: str | None,
    *,
    expected: LegacyFileInspection,
) -> Iterator[BinaryIO]:
    path = _candidate_path(upload_root, storage_path)
    try:
        before = path.lstat()
    except FileNotFoundError as exc:
        raise HistoricalResumeMigrationError("missing_file") from exc
    except OSError as exc:
        raise HistoricalResumeMigrationError("unreadable_file") from exc
    if stat.S_ISLNK(before.st_mode) or not stat.S_ISREG(before.st_mode):
        raise HistoricalResumeMigrationError("unsafe_source_file")
    if before.st_size != expected.size_bytes:
        raise HistoricalResumeMigrationError("changed_file")

    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
    flags |= getattr(os, "O_NOFOLLOW", 0)
    descriptor: int | None = None
    try:
        descriptor = os.open(path, flags)
        opened = os.fstat(descriptor)
        if (
            not stat.S_ISREG(opened.st_mode)
            or not os.path.samestat(before, opened)
            or opened.st_size != expected.size_bytes
        ):
            raise HistoricalResumeMigrationError("changed_file")
        with os.fdopen(descriptor, "rb") as source:
            descriptor = None
            yield source
    except HistoricalResumeMigrationError:
        raise
    except FileNotFoundError as exc:
        raise HistoricalResumeMigrationError("missing_file") from exc
    except OSError as exc:
        raise HistoricalResumeMigrationError("unreadable_file") from exc
    finally:
        if descriptor is not None:
            os.close(descriptor)


def _inventory_status(
    row: ResumeHistory,
    *,
    pending_before: datetime,
) -> tuple[str, str]:
    if row.storage_state == "AVAILABLE":
        if row.storage_backend and row.storage_key:
            return "MIGRATED", "already_migrated"
        return "BLOCKED", "invalid_lifecycle"
    if row.storage_state == "LEGACY":
        if row.storage_backend or row.storage_key:
            return "BLOCKED", "invalid_lifecycle"
        return "READY", "ready"
    if row.storage_state == "PENDING" and row.storage_path:
        if not row.storage_backend or not row.storage_key:
            return "BLOCKED", "invalid_lifecycle"
        updated_at = row.storage_updated_at
        if updated_at is not None and updated_at > pending_before:
            return "IN_PROGRESS", "active_migration"
        return "RECOVERABLE", "interrupted_migration"
    return "BLOCKED", "lifecycle_conflict"


def inventory_historical_resumes(
    db: Session,
    *,
    upload_root: Path,
    max_size_bytes: int,
    stale_after: timedelta = timedelta(minutes=15),
    now: datetime | None = None,
) -> HistoricalResumeInventoryReport:
    """Inspect legacy rows and files without mutating database or storage."""
    if max_size_bytes < 1:
        raise HistoricalResumeMigrationError("invalid_size_limit")
    if stale_after < timedelta(minutes=1):
        raise HistoricalResumeMigrationError("invalid_stale_interval")
    current_time = now or datetime.now(UTC)
    pending_before = current_time - stale_after
    rows = (
        db.query(ResumeHistory)
        .filter(ResumeHistory.storage_path.is_not(None))
        .order_by(ResumeHistory.id)
        .all()
    )
    owner_ids = {row.user_id for row in rows if row.user_id is not None}
    valid_owner_ids = {
        owner_id
        for (owner_id,) in db.query(User.id).filter(User.id.in_(owner_ids)).all()
    } if owner_ids else set()

    normalized_paths: dict[str, list[int]] = {}
    for row in rows:
        if row.storage_path:
            normalized = os.path.normcase(os.path.abspath(row.storage_path))
            normalized_paths.setdefault(normalized, []).append(row.id)
    duplicate_path_ids = {
        history_id
        for history_ids in normalized_paths.values()
        if len(history_ids) > 1
        for history_id in history_ids
    }

    preliminary: dict[int, HistoricalResumeInventoryItem] = {}
    inspections: dict[int, LegacyFileInspection] = {}
    for row in rows:
        status, reason = _inventory_status(
            row,
            pending_before=pending_before,
        )
        if status in {"MIGRATED", "BLOCKED"}:
            preliminary[row.id] = HistoricalResumeInventoryItem(
                history_id=row.id,
                status=status,
                reason=reason,
            )
            continue
        if row.user_id is None or row.user_id not in valid_owner_ids:
            preliminary[row.id] = HistoricalResumeInventoryItem(
                history_id=row.id,
                status="BLOCKED",
                reason="invalid_owner",
            )
            continue
        if row.id in duplicate_path_ids:
            preliminary[row.id] = HistoricalResumeInventoryItem(
                history_id=row.id,
                status="BLOCKED",
                reason="duplicate_path",
            )
            continue
        try:
            inspection = _inspect_legacy_file(
                upload_root,
                row.storage_path,
                max_size_bytes=max_size_bytes,
            )
        except HistoricalResumeMigrationError as exc:
            preliminary[row.id] = HistoricalResumeInventoryItem(
                history_id=row.id,
                status="BLOCKED",
                reason=str(exc),
            )
            continue
        inspections[row.id] = inspection
        if row.content_hash is not None and row.content_hash != inspection.sha256:
            preliminary[row.id] = HistoricalResumeInventoryItem(
                history_id=row.id,
                status="BLOCKED",
                reason="integrity_mismatch",
                size_bytes=inspection.size_bytes,
            )
            continue
        if (
            row.storage_size_bytes is not None
            and row.storage_size_bytes != inspection.size_bytes
        ):
            preliminary[row.id] = HistoricalResumeInventoryItem(
                history_id=row.id,
                status="BLOCKED",
                reason="integrity_mismatch",
                size_bytes=inspection.size_bytes,
            )
            continue
        preliminary[row.id] = HistoricalResumeInventoryItem(
            history_id=row.id,
            status=status,
            reason=reason,
            size_bytes=inspection.size_bytes,
        )

    content_owners: dict[tuple[int, str], set[int]] = {}
    for row in db.query(
        ResumeHistory.id,
        ResumeHistory.user_id,
        ResumeHistory.content_hash,
    ).all():
        digest = (
            inspections[row.id].sha256
            if row.id in inspections
            else row.content_hash
        )
        if row.user_id is not None and digest:
            content_owners.setdefault((row.user_id, digest), set()).add(row.id)
    duplicate_content_ids = {
        history_id
        for history_ids in content_owners.values()
        if len(history_ids) > 1
        for history_id in history_ids
    }
    for history_id in duplicate_content_ids:
        item = preliminary.get(history_id)
        if item is not None and item.status in {"READY", "RECOVERABLE"}:
            preliminary[history_id] = HistoricalResumeInventoryItem(
                history_id=history_id,
                status="BLOCKED",
                reason="duplicate_content",
                size_bytes=item.size_bytes,
            )

    items = tuple(preliminary[row.id] for row in rows)
    return HistoricalResumeInventoryReport(
        total=len(items),
        ready=sum(item.status == "READY" for item in items),
        recoverable=sum(item.status == "RECOVERABLE" for item in items),
        in_progress=sum(item.status == "IN_PROGRESS" for item in items),
        migrated=sum(item.status == "MIGRATED" for item in items),
        blocked=sum(item.status == "BLOCKED" for item in items),
        items=items,
    )


def _verified_remote_metadata(
    storage: ResumeStorage,
    *,
    key: str,
    upload_root: Path,
    storage_path: str | None,
    expected: LegacyFileInspection,
    allow_existing: bool,
) -> ResumeStorageMetadata:
    try:
        metadata = storage.head(key)
    except ResumeObjectNotFound:
        try:
            with _open_verified_legacy_source(
                upload_root,
                storage_path,
                expected=expected,
            ) as source:
                metadata = storage.put(
                    source,
                    expected_sha256=expected.sha256,
                    key=key,
                    expected_size_bytes=expected.size_bytes,
                )
        except HistoricalResumeMigrationError:
            raise
        except (OSError, ResumeStorageError) as exc:
            raise HistoricalResumeMigrationError("remote_write_failed") from exc
    except ResumeStorageError as exc:
        raise HistoricalResumeMigrationError("remote_inspection_failed") from exc
    else:
        if not allow_existing:
            raise HistoricalResumeMigrationError("remote_key_conflict")

    if (
        metadata.key != key
        or metadata.sha256 != expected.sha256
        or metadata.size_bytes != expected.size_bytes
    ):
        raise HistoricalResumeMigrationError("remote_integrity_mismatch")
    try:
        verified = storage.head(key, version_id=metadata.version_id)
    except ResumeStorageError as exc:
        raise HistoricalResumeMigrationError("remote_verification_failed") from exc
    if (
        verified.key != key
        or verified.sha256 != expected.sha256
        or verified.size_bytes != expected.size_bytes
        or verified.version_id != metadata.version_id
    ):
        raise HistoricalResumeMigrationError("remote_integrity_mismatch")
    return verified


def _migrate_historical_resume(
    db: Session,
    storage: ResumeStorage,
    *,
    history_id: int,
    upload_root: Path,
    storage_backend: str,
    max_size_bytes: int,
    stale_after: timedelta,
    now: datetime,
    after_intent: Callable[[], None] | None = None,
) -> None:
    pending_before = now - stale_after
    try:
        row = (
            db.query(ResumeHistory)
            .filter(ResumeHistory.id == history_id)
            .with_for_update()
            .one_or_none()
        )
    except SQLAlchemyError as exc:
        db.rollback()
        raise HistoricalResumeMigrationError("database_lock_failed") from exc
    if row is None:
        raise HistoricalResumeMigrationConflict("record_missing")
    if row.storage_state == "AVAILABLE" and row.storage_backend and row.storage_key:
        return
    if row.user_id is None or db.get(User, row.user_id) is None:
        db.rollback()
        raise HistoricalResumeMigrationError("invalid_owner")

    recovering = row.storage_state == "PENDING" and row.storage_path is not None
    if recovering:
        if (
            row.storage_backend != storage_backend
            or not row.storage_key
            or (
                row.storage_updated_at is not None
                and row.storage_updated_at > pending_before
            )
        ):
            db.rollback()
            raise HistoricalResumeMigrationConflict("active_migration")
    elif row.storage_state != "LEGACY" or row.storage_backend or row.storage_key:
        db.rollback()
        raise HistoricalResumeMigrationConflict("lifecycle_conflict")

    inspection = _inspect_legacy_file(
        upload_root,
        row.storage_path,
        max_size_bytes=max_size_bytes,
    )
    if row.content_hash is not None and row.content_hash != inspection.sha256:
        db.rollback()
        raise HistoricalResumeMigrationError("integrity_mismatch")
    if (
        row.storage_size_bytes is not None
        and row.storage_size_bytes != inspection.size_bytes
    ):
        db.rollback()
        raise HistoricalResumeMigrationError("integrity_mismatch")

    key = row.storage_key if recovering else new_resume_storage_key()
    owner_id = row.user_id
    legacy_storage_path = row.storage_path
    row.content_hash = inspection.sha256
    row.storage_backend = storage_backend
    row.storage_key = key
    row.storage_state = "PENDING"
    row.storage_size_bytes = inspection.size_bytes
    row.storage_updated_at = now
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HistoricalResumeMigrationConflict("duplicate_record") from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HistoricalResumeMigrationError("intent_persistence_failed") from exc

    if after_intent is not None:
        after_intent()

    metadata = _verified_remote_metadata(
        storage,
        key=key,
        upload_root=upload_root,
        storage_path=legacy_storage_path,
        expected=inspection,
        allow_existing=recovering,
    )

    try:
        pending = (
            db.query(ResumeHistory)
            .filter(
                ResumeHistory.id == history_id,
                ResumeHistory.user_id == owner_id,
                ResumeHistory.storage_state == "PENDING",
                ResumeHistory.storage_backend == storage_backend,
                ResumeHistory.storage_key == key,
                ResumeHistory.storage_path == legacy_storage_path,
            )
            .with_for_update()
            .one_or_none()
        )
        if pending is None:
            db.rollback()
            raise HistoricalResumeMigrationConflict("lifecycle_changed")
        pending.storage_state = "AVAILABLE"
        pending.storage_size_bytes = metadata.size_bytes
        pending.storage_etag = metadata.etag
        pending.storage_version_id = metadata.version_id
        pending.storage_updated_at = metadata.modified_at
        db.commit()
    except HistoricalResumeMigrationConflict:
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        raise HistoricalResumeMigrationError("finalization_failed") from exc


def run_historical_resume_migration(
    db: Session,
    storage: ResumeStorage | None,
    *,
    upload_root: Path,
    storage_backend: str,
    max_size_bytes: int,
    dry_run: bool = True,
    stale_after: timedelta = timedelta(minutes=15),
    limit: int = 100,
    now: datetime | None = None,
    after_intent: Callable[[], None] | None = None,
) -> HistoricalResumeMigrationReport:
    """Inventory or migrate only known historical rows; never delete sources."""
    if storage_backend not in {"local", "s3"}:
        raise HistoricalResumeMigrationError("invalid_storage_backend")
    if limit < 1 or limit > 1000:
        raise HistoricalResumeMigrationError("invalid_limit")
    current_time = now or datetime.now(UTC)
    inventory = inventory_historical_resumes(
        db,
        upload_root=upload_root,
        max_size_bytes=max_size_bytes,
        stale_after=stale_after,
        now=current_time,
    )
    if dry_run:
        return HistoricalResumeMigrationReport(
            dry_run=True,
            inventory=inventory,
            already_migrated=inventory.migrated,
            in_progress=inventory.in_progress,
            blocked=inventory.blocked,
        )
    if storage is None:
        raise HistoricalResumeMigrationError("storage_unavailable")

    candidates = [
        item.history_id
        for item in inventory.items
        if item.status in {"READY", "RECOVERABLE"}
    ][:limit]
    migrated = failed = 0
    outcomes: list[HistoricalResumeMigrationOutcome] = []
    for history_id in candidates:
        try:
            _migrate_historical_resume(
                db,
                storage,
                history_id=history_id,
                upload_root=upload_root,
                storage_backend=storage_backend,
                max_size_bytes=max_size_bytes,
                stale_after=stale_after,
                now=current_time,
                after_intent=after_intent,
            )
        except HistoricalResumeMigrationError as exc:
            db.rollback()
            failed += 1
            outcomes.append(
                HistoricalResumeMigrationOutcome(
                    history_id=history_id,
                    status="FAILED",
                    reason=str(exc),
                )
            )
        else:
            migrated += 1
            outcomes.append(
                HistoricalResumeMigrationOutcome(
                    history_id=history_id,
                    status="MIGRATED",
                    reason="verified",
                )
            )
    return HistoricalResumeMigrationReport(
        dry_run=False,
        inventory=inventory,
        migrated=migrated,
        already_migrated=inventory.migrated,
        in_progress=inventory.in_progress,
        blocked=inventory.blocked,
        failed=failed,
        outcomes=tuple(outcomes),
    )
