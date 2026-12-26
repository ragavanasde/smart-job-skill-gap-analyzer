from __future__ import annotations

from hashlib import sha256
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest

from app.storage.resume_storage import (
    LocalResumeStorage,
    ResumeObjectIntegrityError,
    ResumeObjectNotFound,
    ResumeObjectTooLarge,
    ResumeStorageConfigurationError,
    ResumeStorageError,
    ResumeStorageSafetyError,
    create_resume_storage,
)
from app.storage.s3_resume_storage import create_s3_resume_storage


def _digest(payload: bytes) -> str:
    return sha256(payload).hexdigest()


def _configuration(tmp_path: Path, **overrides):
    values = {
        "ENVIRONMENT": "development",
        "RESUME_STORAGE_BACKEND": "local",
        "RESUME_LOCAL_STORAGE_ROOT": str(tmp_path),
        "MAX_RESUME_SIZE_BYTES": 1024,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_put_uses_uuid_key_and_round_trips_verified_content(tmp_path):
    payload = b"%PDF-1.7\nsynthetic private resume"
    storage = LocalResumeStorage(tmp_path, max_object_size_bytes=1024)

    metadata = storage.put(BytesIO(payload), expected_sha256=_digest(payload))

    assert metadata.key.endswith(".pdf")
    assert UUID(hex=metadata.key[:-4]).version == 4
    assert metadata.size_bytes == len(payload)
    assert metadata.sha256 == _digest(payload)
    assert list(tmp_path.glob(".upload-*.tmp")) == []
    with storage.open(metadata.key) as stored:
        assert stored.read() == payload
    assert storage.head(metadata.key).sha256 == metadata.sha256


def test_integrity_failure_leaves_no_object_or_temporary_file(tmp_path):
    storage = LocalResumeStorage(tmp_path, max_object_size_bytes=1024)

    with pytest.raises(ResumeObjectIntegrityError):
        storage.put(BytesIO(b"private"), expected_sha256="0" * 64)

    assert list(tmp_path.iterdir()) == []


def test_size_limit_is_enforced_without_partial_file(tmp_path):
    payload = b"x" * 9
    storage = LocalResumeStorage(tmp_path, max_object_size_bytes=8)

    with pytest.raises(ResumeObjectTooLarge):
        storage.put(BytesIO(payload), expected_sha256=_digest(payload))

    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    "key",
    [
        "../outside.pdf",
        "not-a-uuid.pdf",
        "550e8400-e29b-41d4-a716-446655440000.pdf",
        "550e8400e29b41d4a716446655440000.txt",
    ],
)
def test_keys_that_are_not_canonical_uuid4_pdf_names_are_rejected(tmp_path, key):
    storage = LocalResumeStorage(tmp_path, max_object_size_bytes=1024)

    with pytest.raises(ResumeStorageSafetyError):
        storage.head(key)


def test_symlink_object_is_rejected_without_touching_target(tmp_path):
    storage = LocalResumeStorage(tmp_path / "root", max_object_size_bytes=1024)
    target = tmp_path / "outside.pdf"
    target.write_bytes(b"must remain")
    key = "12345678123442348123456789123456.pdf"
    link = storage.root / key
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("symbolic links are unavailable in this environment")

    with pytest.raises(ResumeStorageSafetyError):
        storage.open(key)
    with pytest.raises(ResumeStorageSafetyError):
        storage.delete(key)
    assert target.read_bytes() == b"must remain"


def test_delete_is_idempotent_and_missing_open_and_head_are_safe(tmp_path):
    payload = b"private"
    storage = LocalResumeStorage(tmp_path, max_object_size_bytes=1024)
    metadata = storage.put(BytesIO(payload), expected_sha256=_digest(payload))

    assert storage.delete(metadata.key) is True
    assert storage.delete(metadata.key) is False
    with pytest.raises(ResumeObjectNotFound):
        storage.open(metadata.key)
    with pytest.raises(ResumeObjectNotFound):
        storage.head(metadata.key)


def test_delete_handles_disappearance_during_integrity_verification(
    tmp_path,
    monkeypatch,
):
    payload = b"private"
    storage = LocalResumeStorage(tmp_path, max_object_size_bytes=1024)
    metadata = storage.put(BytesIO(payload), expected_sha256=_digest(payload))
    original_head = storage.head

    def remove_before_head(key, *, version_id=None):
        (storage.root / key).unlink()
        return original_head(key, version_id=version_id)

    monkeypatch.setattr(storage, "head", remove_before_head)

    assert storage.delete(
        metadata.key,
        expected_sha256=metadata.sha256,
        expected_size_bytes=metadata.size_bytes,
    ) is False
    assert not (storage.root / metadata.key).exists()


def test_delete_retries_transient_permission_failure_after_verification(
    tmp_path,
    monkeypatch,
):
    payload = b"private"
    storage = LocalResumeStorage(tmp_path, max_object_size_bytes=1024)
    metadata = storage.put(BytesIO(payload), expected_sha256=_digest(payload))
    target = storage.root / metadata.key
    original_unlink = Path.unlink
    attempts = 0

    def transient_permission_failure(path, *, missing_ok=False):
        nonlocal attempts
        if path == target:
            attempts += 1
            if attempts == 1:
                raise PermissionError(5, "synthetic sharing violation", str(path))
        return original_unlink(path, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", transient_permission_failure)

    assert storage.delete(
        metadata.key,
        expected_sha256=metadata.sha256,
        expected_size_bytes=metadata.size_bytes,
    ) is True
    assert attempts == 2
    assert not target.exists()


def test_delete_never_treats_persistent_permission_failure_as_success(
    tmp_path,
    monkeypatch,
):
    payload = b"private"
    storage = LocalResumeStorage(tmp_path, max_object_size_bytes=1024)
    metadata = storage.put(BytesIO(payload), expected_sha256=_digest(payload))
    target = storage.root / metadata.key
    original_unlink = Path.unlink
    attempts = 0

    def persistent_permission_failure(path, *, missing_ok=False):
        nonlocal attempts
        if path == target:
            attempts += 1
            raise PermissionError(5, "synthetic permission denial", str(path))
        return original_unlink(path, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", persistent_permission_failure)

    with pytest.raises(ResumeStorageError, match="Unable to delete"):
        storage.delete(
            metadata.key,
            expected_sha256=metadata.sha256,
            expected_size_bytes=metadata.size_bytes,
        )

    assert attempts == 4
    assert target.read_bytes() == payload


def test_factory_builds_local_adapter_only_outside_production(tmp_path):
    storage = create_resume_storage(_configuration(tmp_path))
    assert isinstance(storage, LocalResumeStorage)

    with pytest.raises(ResumeStorageConfigurationError):
        create_resume_storage(_configuration(tmp_path, ENVIRONMENT="production"))
    with pytest.raises(ResumeStorageConfigurationError):
        create_resume_storage(_configuration(tmp_path, RESUME_STORAGE_BACKEND="s3"))


def test_s3_factory_rejects_insecure_endpoint_before_loading_sdk(tmp_path):
    configuration = _configuration(
        tmp_path,
        RESUME_STORAGE_BACKEND="s3",
        RESUME_S3_ENDPOINT_URL="http://user:secret@objects.example.test",
        RESUME_S3_REGION="region-1",
        RESUME_S3_ADDRESSING_STYLE="path",
    )

    with pytest.raises(ResumeStorageConfigurationError, match="HTTPS"):
        create_s3_resume_storage(configuration)


def test_symlink_root_is_rejected(tmp_path):
    real_root = tmp_path / "real"
    real_root.mkdir()
    linked_root = tmp_path / "linked"
    try:
        linked_root.symlink_to(real_root, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symbolic links are unavailable in this environment")

    with pytest.raises(ResumeStorageConfigurationError):
        LocalResumeStorage(linked_root, max_object_size_bytes=1024)
