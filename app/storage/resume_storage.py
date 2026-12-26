from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import hashlib
import os
from pathlib import Path
import re
import stat
import time
from typing import BinaryIO, Protocol
from uuid import UUID, uuid4


_CHUNK_SIZE = 64 * 1024
_LOCAL_DELETE_MAX_ATTEMPTS = 4
_LOCAL_DELETE_RETRY_BASE_SECONDS = 0.01
_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


class ResumeStorageError(RuntimeError):
    """Base error for resume object storage failures."""


class ResumeStorageConfigurationError(ResumeStorageError):
    """Storage configuration is unavailable or unsafe for the environment."""


class ResumeStorageSafetyError(ResumeStorageError):
    """An object key or filesystem object cannot be handled safely."""


class ResumeObjectNotFound(ResumeStorageError):
    """The requested resume object does not exist."""


class ResumeObjectTooLarge(ResumeStorageError):
    """The object exceeds the configured storage limit."""


class ResumeObjectIntegrityError(ResumeStorageError):
    """The object content does not match its expected SHA-256 digest."""


class ResumeObjectRetainedVersionsError(ResumeStorageError):
    """Deletion could not prove that no stored object versions remain."""


@dataclass(frozen=True)
class ResumeStorageMetadata:
    key: str
    size_bytes: int
    sha256: str
    modified_at: datetime
    etag: str | None = None
    version_id: str | None = None


def new_resume_storage_key() -> str:
    """Return the canonical opaque key used by every resume adapter."""
    return f"{uuid4().hex}.pdf"


def validate_resume_storage_key(key: str) -> str:
    if not isinstance(key, str) or not key.endswith(".pdf"):
        raise ResumeStorageSafetyError("Resume object key is invalid")
    stem = key[:-4]
    try:
        parsed = UUID(hex=stem)
    except (ValueError, AttributeError) as exc:
        raise ResumeStorageSafetyError("Resume object key is invalid") from exc
    if parsed.version != 4 or parsed.hex != stem:
        raise ResumeStorageSafetyError("Resume object key is invalid")
    return key


class ResumeStorage(Protocol):
    """Storage contract. Authorization remains the caller's responsibility."""

    def put(
        self,
        source: BinaryIO,
        *,
        expected_sha256: str,
        key: str | None = None,
        expected_size_bytes: int | None = None,
    ) -> ResumeStorageMetadata:
        """Persist a bounded object under a canonical server-controlled UUID key."""

    def open(self, key: str, *, version_id: str | None = None) -> BinaryIO:
        """Open an existing private object for binary reading."""

    def head(
        self, key: str, *, version_id: str | None = None
    ) -> ResumeStorageMetadata:
        """Return verified metadata for an existing object."""

    def delete(
        self,
        key: str,
        *,
        version_id: str | None = None,
        expected_sha256: str | None = None,
        expected_size_bytes: int | None = None,
    ) -> bool:
        """Delete an object, returning false when it was already absent."""


class LocalResumeStorage:
    """Private development storage rooted in one non-symlink directory."""

    def __init__(self, root: Path | str, *, max_object_size_bytes: int):
        if max_object_size_bytes < 1:
            raise ResumeStorageConfigurationError(
                "Resume storage size limit must be positive"
            )
        configured_root = Path(root)
        if configured_root.exists() and configured_root.is_symlink():
            raise ResumeStorageConfigurationError(
                "Resume storage root cannot be a symbolic link"
            )
        try:
            configured_root.mkdir(parents=True, exist_ok=True)
            self._root = configured_root.resolve(strict=True)
        except OSError as exc:
            raise ResumeStorageConfigurationError(
                "Resume storage root is unavailable"
            ) from exc
        if not self._root.is_dir() or self._root.is_symlink():
            raise ResumeStorageConfigurationError(
                "Resume storage root must be a regular directory"
            )
        self._max_object_size_bytes = max_object_size_bytes

    @property
    def root(self) -> Path:
        return self._root

    @staticmethod
    def _new_key() -> str:
        return new_resume_storage_key()

    @staticmethod
    def _validate_key(key: str) -> str:
        return validate_resume_storage_key(key)

    def _path_for(self, key: str) -> Path:
        candidate = self._root / self._validate_key(key)
        if candidate.parent != self._root:
            raise ResumeStorageSafetyError("Resume object key escapes storage root")
        return candidate

    @staticmethod
    def _require_regular_file(path: Path) -> os.stat_result:
        try:
            details = path.lstat()
        except FileNotFoundError as exc:
            raise ResumeObjectNotFound("Resume object was not found") from exc
        if stat.S_ISLNK(details.st_mode) or not stat.S_ISREG(details.st_mode):
            raise ResumeStorageSafetyError(
                "Resume object is not a regular non-symlink file"
            )
        return details

    def _open_regular_file(self, path: Path) -> BinaryIO:
        before = self._require_regular_file(path)
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
        flags |= getattr(os, "O_NOFOLLOW", 0)
        try:
            descriptor = os.open(path, flags)
        except FileNotFoundError as exc:
            raise ResumeObjectNotFound("Resume object was not found") from exc
        except OSError as exc:
            raise ResumeStorageSafetyError(
                "Resume object could not be opened without following links"
            ) from exc
        try:
            opened = os.fstat(descriptor)
            if not stat.S_ISREG(opened.st_mode) or not os.path.samestat(before, opened):
                raise ResumeStorageSafetyError(
                    "Resume object changed during the storage operation"
                )
            return os.fdopen(descriptor, "rb")
        except Exception:
            os.close(descriptor)
            raise

    def put(
        self,
        source: BinaryIO,
        *,
        expected_sha256: str,
        key: str | None = None,
        expected_size_bytes: int | None = None,
    ) -> ResumeStorageMetadata:
        expected = expected_sha256.strip().casefold()
        if not _SHA256_PATTERN.fullmatch(expected):
            raise ResumeObjectIntegrityError("Expected SHA-256 digest is invalid")

        supplied_key = key is not None
        key = self._validate_key(key) if supplied_key else self._new_key()
        destination = self._path_for(key)
        while not supplied_key and destination.exists():
            key = self._new_key()
            destination = self._path_for(key)

        temporary = self._root / f".upload-{uuid4().hex}.tmp"
        digest = hashlib.sha256()
        size = 0
        descriptor: int | None = None
        try:
            descriptor = os.open(
                temporary,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                0o600,
            )
            with os.fdopen(descriptor, "wb") as target:
                descriptor = None
                while True:
                    chunk = source.read(_CHUNK_SIZE)
                    if not chunk:
                        break
                    if not isinstance(chunk, (bytes, bytearray, memoryview)):
                        raise ResumeStorageError("Resume source must be binary")
                    size += len(chunk)
                    if size > self._max_object_size_bytes:
                        raise ResumeObjectTooLarge(
                            "Resume object exceeds the configured size limit"
                        )
                    target.write(chunk)
                    digest.update(chunk)
                target.flush()
                os.fsync(target.fileno())

            actual = digest.hexdigest()
            if actual != expected:
                raise ResumeObjectIntegrityError(
                    "Resume object does not match its expected SHA-256 digest"
                )
            if expected_size_bytes is not None and size != expected_size_bytes:
                raise ResumeObjectIntegrityError(
                    "Resume object does not match its expected byte size"
                )
            if destination.exists() or destination.is_symlink():
                raise ResumeStorageSafetyError("Resume object key already exists")
            os.replace(temporary, destination)
            return ResumeStorageMetadata(
                key=key,
                size_bytes=size,
                sha256=actual,
                modified_at=datetime.fromtimestamp(
                    destination.stat().st_mtime,
                    tz=UTC,
                ),
            )
        except ResumeStorageError:
            raise
        except OSError as exc:
            raise ResumeStorageError("Unable to persist resume object") from exc
        finally:
            if descriptor is not None:
                os.close(descriptor)
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass

    def open(self, key: str, *, version_id: str | None = None) -> BinaryIO:
        if version_id is not None:
            raise ResumeStorageSafetyError(
                "Local resume objects do not have version identifiers"
            )
        path = self._path_for(key)
        return self._open_regular_file(path)

    def head(
        self, key: str, *, version_id: str | None = None
    ) -> ResumeStorageMetadata:
        if version_id is not None:
            raise ResumeStorageSafetyError(
                "Local resume objects do not have version identifiers"
            )
        path = self._path_for(key)
        digest = hashlib.sha256()
        try:
            with self._open_regular_file(path) as source:
                details = os.fstat(source.fileno())
                if details.st_size > self._max_object_size_bytes:
                    raise ResumeObjectTooLarge(
                        "Stored resume object exceeds the configured size limit"
                    )
                for chunk in iter(lambda: source.read(_CHUNK_SIZE), b""):
                    digest.update(chunk)
        except ResumeStorageError:
            raise
        except OSError as exc:
            raise ResumeStorageError("Unable to inspect resume object") from exc
        return ResumeStorageMetadata(
            key=key,
            size_bytes=details.st_size,
            sha256=digest.hexdigest(),
            modified_at=datetime.fromtimestamp(details.st_mtime, tz=UTC),
        )

    def delete(
        self,
        key: str,
        *,
        version_id: str | None = None,
        expected_sha256: str | None = None,
        expected_size_bytes: int | None = None,
    ) -> bool:
        if version_id is not None:
            raise ResumeStorageSafetyError(
                "Local resume objects do not have version identifiers"
            )
        path = self._path_for(key)
        for attempt in range(_LOCAL_DELETE_MAX_ATTEMPTS):
            try:
                details = self._require_regular_file(path)
            except ResumeObjectNotFound:
                return False
            if (
                expected_size_bytes is not None
                and details.st_size != expected_size_bytes
            ):
                raise ResumeObjectIntegrityError(
                    "Resume object does not match its expected byte size"
                )
            if expected_sha256 is not None:
                try:
                    actual = self.head(key).sha256
                except ResumeObjectNotFound:
                    try:
                        self._require_regular_file(path)
                    except ResumeObjectNotFound:
                        return False
                    raise ResumeStorageSafetyError(
                        "Resume object changed during deletion verification"
                    )
                if actual != expected_sha256:
                    raise ResumeObjectIntegrityError(
                        "Resume object does not match its expected SHA-256 digest"
                    )

            try:
                current = self._require_regular_file(path)
            except ResumeObjectNotFound:
                return False
            if not os.path.samestat(details, current):
                raise ResumeStorageSafetyError(
                    "Resume object changed during deletion verification"
                )

            try:
                path.unlink()
            except FileNotFoundError:
                try:
                    self._require_regular_file(path)
                except ResumeObjectNotFound:
                    return False
                raise ResumeStorageSafetyError(
                    "Resume object changed during deletion"
                )
            except PermissionError as exc:
                try:
                    retained = self._require_regular_file(path)
                except ResumeObjectNotFound:
                    return False
                if not os.path.samestat(current, retained):
                    raise ResumeStorageSafetyError(
                        "Resume object changed during deletion"
                    ) from exc
                if attempt + 1 == _LOCAL_DELETE_MAX_ATTEMPTS:
                    raise ResumeStorageError(
                        "Unable to delete resume object"
                    ) from exc
                time.sleep(_LOCAL_DELETE_RETRY_BASE_SECONDS * (2**attempt))
                continue
            except OSError as exc:
                raise ResumeStorageError("Unable to delete resume object") from exc

            try:
                self._require_regular_file(path)
            except ResumeObjectNotFound:
                return True
            raise ResumeStorageSafetyError(
                "Resume object reappeared after deletion"
            )

        raise ResumeStorageError("Unable to delete resume object")


def create_resume_storage(configuration: object) -> ResumeStorage:
    """Build the configured adapter without silently falling back in production."""
    environment = str(getattr(configuration, "ENVIRONMENT", "")).strip().casefold()
    backend = str(getattr(configuration, "RESUME_STORAGE_BACKEND", "")).strip().casefold()
    if backend == "local":
        if environment == "production":
            raise ResumeStorageConfigurationError(
                "Local resume storage is unavailable in production"
            )
        return LocalResumeStorage(
            getattr(configuration, "RESUME_LOCAL_STORAGE_ROOT", ""),
            max_object_size_bytes=int(
                getattr(configuration, "MAX_RESUME_SIZE_BYTES", 0)
            ),
        )
    if backend == "s3":
        from app.storage.s3_resume_storage import create_s3_resume_storage

        return create_s3_resume_storage(configuration)
    raise ResumeStorageConfigurationError("Resume storage backend is unavailable")
