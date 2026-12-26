from __future__ import annotations

from collections import defaultdict, deque
from datetime import UTC, datetime
from hashlib import sha256
from io import BytesIO
import socket
import sys
from types import ModuleType, SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest

from app.storage import (
    ResumeObjectIntegrityError,
    ResumeObjectRetainedVersionsError,
    ResumeObjectTooLarge,
    ResumeStorageError,
    ResumeStorageSafetyError,
    S3ResumeStorage,
)
from app.storage.s3_resume_storage import create_s3_resume_storage


class ProviderError(Exception):
    def __init__(self, code: str, status: int, sensitive_message: str):
        super().__init__(sensitive_message)
        self.response = {
            "Error": {"Code": code, "Message": sensitive_message},
            "ResponseMetadata": {"HTTPStatusCode": status},
        }


class ScriptedS3Client:
    def __init__(self):
        self.responses = defaultdict(deque)
        self.calls = defaultdict(list)
        self.uploaded_bodies: list[bytes] = []

    def queue(self, operation: str, *responses) -> None:
        self.responses[operation].extend(responses)

    def _response(self, operation: str, kwargs: dict):
        self.calls[operation].append(kwargs)
        if not self.responses[operation]:
            raise AssertionError(f"Unexpected {operation} call")
        response = self.responses[operation].popleft()
        if isinstance(response, Exception):
            raise response
        return response

    def put_object(self, **kwargs):
        body = kwargs["Body"]
        self.uploaded_bodies.append(body.read())
        return self._response("put_object", kwargs)

    def get_object(self, **kwargs):
        return self._response("get_object", kwargs)

    def head_object(self, **kwargs):
        return self._response("head_object", kwargs)

    def delete_object(self, **kwargs):
        return self._response("delete_object", kwargs)

    def list_object_versions(self, **kwargs):
        return self._response("list_object_versions", kwargs)


@pytest.fixture(autouse=True)
def block_external_network(monkeypatch):
    def blocked(*_args, **_kwargs):
        raise AssertionError("external network access is forbidden in S3 tests")

    monkeypatch.setattr(socket, "create_connection", blocked)
    monkeypatch.setattr(socket.socket, "connect", blocked)


def _key() -> str:
    return f"{uuid4().hex}.pdf"


def _head(
    payload: bytes,
    *,
    version_id: str | None = "version-1",
    digest: str | None = None,
) -> dict:
    response = {
        "ContentLength": len(payload),
        "Metadata": {"sha256": digest or sha256(payload).hexdigest()},
        "ServerSideEncryption": "AES256",
        "ETag": '"opaque-etag"',
        "LastModified": datetime(2026, 11, 30, tzinfo=UTC),
    }
    if version_id is not None:
        response["VersionId"] = version_id
    return response


def _storage(
    client: ScriptedS3Client,
    *,
    versioning: str = "enabled",
    sleeper=lambda _delay: None,
) -> S3ResumeStorage:
    return S3ResumeStorage(
        client,
        bucket="private-resumes",
        prefix="tenant/resumes",
        max_object_size_bytes=4096,
        encryption="AES256",
        versioning=versioning,
        retry_attempts=2,
        sleeper=sleeper,
    )


def test_factory_uses_low_level_client_with_tls_verification_and_sdk_retries_off():
    created: dict = {}
    fake_client = ScriptedS3Client()
    boto3_module = ModuleType("boto3")
    botocore_module = ModuleType("botocore")
    config_module = ModuleType("botocore.config")

    class FakeConfig:
        def __init__(self, **kwargs):
            created["config"] = kwargs

    def client(service_name, **kwargs):
        created["service_name"] = service_name
        created["client_kwargs"] = kwargs
        return fake_client

    boto3_module.client = client
    config_module.Config = FakeConfig
    configuration = SimpleNamespace(
        RESUME_S3_ENDPOINT_URL="https://objects.example.test",
        RESUME_S3_REGION="region-1",
        RESUME_S3_ADDRESSING_STYLE="path",
        RESUME_S3_CONNECT_TIMEOUT_SECONDS=3,
        RESUME_S3_READ_TIMEOUT_SECONDS=10,
        RESUME_S3_BUCKET="private-resumes",
        RESUME_S3_PREFIX="tenant/resumes",
        MAX_RESUME_SIZE_BYTES=4096,
        RESUME_S3_ENCRYPTION="AES256",
        RESUME_S3_VERSIONING="enabled",
        RESUME_S3_MAX_ATTEMPTS=2,
    )

    with patch.dict(
        sys.modules,
        {
            "boto3": boto3_module,
            "botocore": botocore_module,
            "botocore.config": config_module,
        },
    ):
        storage = create_s3_resume_storage(configuration)

    assert isinstance(storage, S3ResumeStorage)
    assert created["service_name"] == "s3"
    assert created["client_kwargs"]["verify"] is True
    assert created["client_kwargs"]["endpoint_url"].startswith("https://")
    assert "aws_access_key_id" not in created["client_kwargs"]
    assert "aws_secret_access_key" not in created["client_kwargs"]
    assert created["config"]["signature_version"] == "s3v4"
    assert created["config"]["retries"] == {
        "mode": "standard",
        "total_max_attempts": 1,
    }


def test_versioned_put_is_private_encrypted_bounded_and_verified():
    client = ScriptedS3Client()
    payload = b"%PDF-1.7\nprivate"
    key = _key()
    client.queue(
        "put_object",
        {"VersionId": "version-1", "ETag": '"opaque-etag"'},
    )
    client.queue("head_object", _head(payload))

    metadata = _storage(client).put(
        BytesIO(payload),
        expected_sha256=sha256(payload).hexdigest(),
        key=key,
        expected_size_bytes=len(payload),
    )

    assert metadata.key == key
    assert metadata.version_id == "version-1"
    assert metadata.etag == '"opaque-etag"'
    assert metadata.sha256 == sha256(payload).hexdigest()
    assert client.uploaded_bodies == [payload]
    request = client.calls["put_object"][0]
    assert request["Bucket"] == "private-resumes"
    assert request["Key"] == f"tenant/resumes/{key}"
    assert request["ContentLength"] == len(payload)
    assert request["ServerSideEncryption"] == "AES256"
    assert request["Metadata"] == {"sha256": sha256(payload).hexdigest()}
    assert "ACL" not in request


def test_s3_put_requires_pre_recorded_key_and_exact_size():
    client = ScriptedS3Client()
    payload = b"private"
    storage = _storage(client)

    with pytest.raises(ResumeStorageSafetyError, match="pre-recorded"):
        storage.put(BytesIO(payload), expected_sha256=sha256(payload).hexdigest())
    with pytest.raises(ResumeObjectIntegrityError, match="byte size"):
        storage.put(
            BytesIO(payload),
            expected_sha256=sha256(payload).hexdigest(),
            key=_key(),
            expected_size_bytes=len(payload) + 1,
        )
    with pytest.raises(ResumeObjectIntegrityError, match="SHA-256"):
        storage.put(
            BytesIO(payload),
            expected_sha256="0" * 64,
            key=_key(),
            expected_size_bytes=len(payload),
        )
    oversized = b"x" * 4097
    with pytest.raises(ResumeObjectTooLarge):
        storage.put(
            BytesIO(oversized),
            expected_sha256=sha256(oversized).hexdigest(),
            key=_key(),
            expected_size_bytes=len(oversized),
        )
    assert not client.calls


def test_ambiguous_put_is_reconciled_without_repeating_the_write():
    client = ScriptedS3Client()
    payload = b"%PDF-ambiguous"
    key = _key()
    client.queue("put_object", TimeoutError("provider secret must not escape"))
    client.queue("head_object", _head(payload))

    metadata = _storage(client).put(
        BytesIO(payload),
        expected_sha256=sha256(payload).hexdigest(),
        key=key,
        expected_size_bytes=len(payload),
    )

    assert metadata.version_id == "version-1"
    assert len(client.calls["put_object"]) == 1
    assert len(client.calls["head_object"]) == 1


def test_provider_errors_are_redacted_and_not_retried_when_not_retryable():
    client = ScriptedS3Client()
    payload = b"%PDF-denied"
    client.queue(
        "put_object",
        ProviderError("AccessDenied", 403, "credential=super-secret provider detail"),
    )

    with pytest.raises(ResumeStorageError) as captured:
        _storage(client).put(
            BytesIO(payload),
            expected_sha256=sha256(payload).hexdigest(),
            key=_key(),
            expected_size_bytes=len(payload),
        )

    assert "super-secret" not in str(captured.value)
    assert captured.value.__suppress_context__ is True
    assert len(client.calls["put_object"]) == 1
    assert not client.calls["head_object"]


def test_exact_version_delete_confirms_no_retained_versions():
    client = ScriptedS3Client()
    payload = b"private"
    key = _key()
    client.queue(
        "head_object",
        _head(payload),
        ProviderError("NoSuchVersion", 404, "absent"),
    )
    client.queue("delete_object", {"VersionId": "version-1"})
    client.queue("list_object_versions", {"Versions": [], "DeleteMarkers": []})

    deleted = _storage(client).delete(
        key,
        version_id="version-1",
        expected_sha256=sha256(payload).hexdigest(),
        expected_size_bytes=len(payload),
    )

    assert deleted is True
    assert client.calls["delete_object"] == [
        {
            "Bucket": "private-resumes",
            "Key": f"tenant/resumes/{key}",
            "VersionId": "version-1",
        }
    ]


def test_delete_fails_closed_when_an_older_version_is_retained():
    client = ScriptedS3Client()
    payload = b"private"
    key = _key()
    full_key = f"tenant/resumes/{key}"
    client.queue(
        "head_object",
        _head(payload),
        ProviderError("NoSuchVersion", 404, "absent"),
    )
    client.queue("delete_object", {"VersionId": "version-1"})
    client.queue(
        "list_object_versions",
        {"Versions": [{"Key": full_key, "VersionId": "older-version"}]},
    )

    with pytest.raises(ResumeObjectRetainedVersionsError, match="retained"):
        _storage(client).delete(
            key,
            version_id="version-1",
            expected_sha256=sha256(payload).hexdigest(),
            expected_size_bytes=len(payload),
        )


def test_unversioned_delete_never_uses_or_accepts_version_metadata():
    client = ScriptedS3Client()
    payload = b"private"
    key = _key()
    client.queue(
        "head_object",
        _head(payload, version_id=None),
        ProviderError("NoSuchKey", 404, "absent"),
    )
    client.queue("delete_object", {})
    client.queue("list_object_versions", {"Versions": [], "DeleteMarkers": []})
    storage = _storage(client, versioning="disabled")

    assert storage.delete(
        key,
        expected_sha256=sha256(payload).hexdigest(),
        expected_size_bytes=len(payload),
    )
    assert "VersionId" not in client.calls["delete_object"][0]
    with pytest.raises(ResumeStorageSafetyError):
        storage.delete(key, version_id="unexpected")


def test_open_downloads_to_private_temporary_stream_and_verifies_digest():
    client = ScriptedS3Client()
    payload = b"%PDF-verified-download"
    key = _key()
    client.queue("head_object", _head(payload))
    body = BytesIO(payload)
    client.queue("get_object", {"Body": body})

    with _storage(client).open(key, version_id="version-1") as opened:
        assert opened.read() == payload
    assert body.closed


def test_download_stream_errors_are_redacted():
    client = ScriptedS3Client()
    payload = b"private"
    key = _key()

    class SensitiveBody:
        def read(self, _size):
            raise RuntimeError("credential=download-secret")

        def close(self):
            pass

    client.queue("head_object", _head(payload))
    client.queue("get_object", {"Body": SensitiveBody()})

    with pytest.raises(ResumeStorageError) as captured:
        _storage(client).open(key, version_id="version-1")

    assert "download-secret" not in str(captured.value)
    assert captured.value.__suppress_context__ is True


def test_head_retries_only_bounded_retryable_failures():
    client = ScriptedS3Client()
    payload = b"private"
    delays: list[float] = []
    client.queue(
        "head_object",
        ProviderError("SlowDown", 503, "sensitive provider detail"),
        _head(payload),
    )

    metadata = _storage(client, sleeper=delays.append).head(_key())

    assert metadata.size_bytes == len(payload)
    assert len(client.calls["head_object"]) == 2
    assert delays == [0.25]
