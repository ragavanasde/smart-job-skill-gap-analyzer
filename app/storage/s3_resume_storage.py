from __future__ import annotations

import base64
from datetime import UTC, datetime
import hashlib
import re
import tempfile
import time
from typing import Any, BinaryIO, Callable, Protocol
from urllib.parse import urlsplit

from app.storage.resume_storage import (
    ResumeObjectIntegrityError,
    ResumeObjectNotFound,
    ResumeObjectRetainedVersionsError,
    ResumeObjectTooLarge,
    ResumeStorageConfigurationError,
    ResumeStorageError,
    ResumeStorageMetadata,
    ResumeStorageSafetyError,
    validate_resume_storage_key,
)


_CHUNK_SIZE = 64 * 1024
_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
_MISSING_CODES = {"404", "NoSuchKey", "NoSuchVersion", "NotFound"}
_RETRYABLE_CODES = {
    "408",
    "429",
    "500",
    "502",
    "503",
    "504",
    "InternalError",
    "RequestTimeout",
    "RequestTimeoutException",
    "SlowDown",
    "Throttling",
    "ThrottlingException",
}


class S3Client(Protocol):
    def put_object(self, **kwargs: Any) -> dict[str, Any]: ...

    def get_object(self, **kwargs: Any) -> dict[str, Any]: ...

    def head_object(self, **kwargs: Any) -> dict[str, Any]: ...

    def delete_object(self, **kwargs: Any) -> dict[str, Any]: ...

    def list_object_versions(self, **kwargs: Any) -> dict[str, Any]: ...


def _error_details(exc: Exception) -> tuple[str, int | None]:
    response = getattr(exc, "response", None)
    if not isinstance(response, dict):
        return "", None
    error = response.get("Error")
    metadata = response.get("ResponseMetadata")
    code = str(error.get("Code", "")) if isinstance(error, dict) else ""
    status = metadata.get("HTTPStatusCode") if isinstance(metadata, dict) else None
    return code, status if isinstance(status, int) else None


def _is_missing(exc: Exception) -> bool:
    code, status = _error_details(exc)
    return code in _MISSING_CODES or status == 404


def _is_retryable(exc: Exception) -> bool:
    code, status = _error_details(exc)
    if code in _RETRYABLE_CODES or status in {408, 429, 500, 502, 503, 504}:
        return True
    return isinstance(exc, (ConnectionError, TimeoutError, OSError))


class S3ResumeStorage:
    """Private S3-compatible resume storage using an injected low-level client."""

    def __init__(
        self,
        client: S3Client,
        *,
        bucket: str,
        prefix: str,
        max_object_size_bytes: int,
        encryption: str = "AES256",
        versioning: str,
        retry_attempts: int = 2,
        sleeper: Callable[[float], None] = time.sleep,
    ):
        if not bucket or not bucket.strip():
            raise ResumeStorageConfigurationError("S3 resume bucket is required")
        if max_object_size_bytes < 1:
            raise ResumeStorageConfigurationError(
                "Resume storage size limit must be positive"
            )
        normalized_prefix = prefix.strip().strip("/")
        if (
            not normalized_prefix
            or "\\" in normalized_prefix
            or any(part in {"", ".", ".."} for part in normalized_prefix.split("/"))
        ):
            raise ResumeStorageConfigurationError("S3 resume prefix is unsafe")
        if encryption != "AES256":
            raise ResumeStorageConfigurationError(
                "Only approved provider-managed AES256 encryption is supported"
            )
        if versioning not in {"enabled", "disabled"}:
            raise ResumeStorageConfigurationError(
                "S3 resume versioning expectation must be explicit"
            )
        if retry_attempts < 1 or retry_attempts > 3:
            raise ResumeStorageConfigurationError(
                "S3 resume retry attempts must be between 1 and 3"
            )
        self._client = client
        self._bucket = bucket.strip()
        self._prefix = f"{normalized_prefix}/"
        self._max_object_size_bytes = max_object_size_bytes
        self._encryption = encryption
        self._versioning = versioning
        self._retry_attempts = retry_attempts
        self._sleeper = sleeper

    @property
    def versioning(self) -> str:
        return self._versioning

    def _object_key(self, key: str) -> str:
        return f"{self._prefix}{validate_resume_storage_key(key)}"

    def _call_with_retries(
        self, operation: Callable[..., dict[str, Any]], **kwargs: Any
    ) -> dict[str, Any]:
        for attempt in range(self._retry_attempts):
            try:
                return operation(**kwargs)
            except Exception as exc:
                if attempt + 1 >= self._retry_attempts or not _is_retryable(exc):
                    raise ResumeStorageError(
                        "S3 resume storage operation failed"
                    ) from None
                self._sleeper(min(0.25 * (2**attempt), 1.0))
        raise ResumeStorageError("S3 resume storage operation failed")

    def _head_response(
        self,
        key: str,
        *,
        version_id: str | None = None,
        allow_missing: bool = False,
    ) -> dict[str, Any] | None:
        kwargs: dict[str, Any] = {
            "Bucket": self._bucket,
            "Key": self._object_key(key),
        }
        if version_id is not None:
            kwargs["VersionId"] = version_id
        for attempt in range(self._retry_attempts):
            try:
                return self._client.head_object(**kwargs)
            except Exception as exc:
                if _is_missing(exc):
                    if allow_missing:
                        return None
                    raise ResumeObjectNotFound(
                        "Resume object was not found"
                    ) from None
                if attempt + 1 >= self._retry_attempts or not _is_retryable(exc):
                    raise ResumeStorageError(
                        "Unable to inspect S3 resume object"
                    ) from None
                self._sleeper(min(0.25 * (2**attempt), 1.0))
        raise ResumeStorageError("Unable to inspect S3 resume object")

    def _metadata_from_head(
        self,
        key: str,
        response: dict[str, Any],
        *,
        requested_version_id: str | None = None,
    ) -> ResumeStorageMetadata:
        size = response.get("ContentLength")
        if not isinstance(size, int) or size < 0:
            raise ResumeObjectIntegrityError("S3 resume byte size is invalid")
        if size > self._max_object_size_bytes:
            raise ResumeObjectTooLarge(
                "Stored resume object exceeds the configured size limit"
            )
        custom_metadata = response.get("Metadata")
        digest = (
            str(custom_metadata.get("sha256", "")).strip().casefold()
            if isinstance(custom_metadata, dict)
            else ""
        )
        if not _SHA256_PATTERN.fullmatch(digest):
            raise ResumeObjectIntegrityError(
                "S3 resume SHA-256 metadata is missing or invalid"
            )
        if response.get("ServerSideEncryption") != self._encryption:
            raise ResumeObjectIntegrityError(
                "S3 resume encryption could not be verified"
            )
        version_id = response.get("VersionId")
        if version_id is not None:
            version_id = str(version_id).strip() or None
        if self._versioning == "enabled" and version_id is None:
            raise ResumeObjectIntegrityError(
                "S3 resume version identifier is required"
            )
        if self._versioning == "disabled" and version_id is not None:
            raise ResumeObjectIntegrityError(
                "S3 resume versioning differs from configuration"
            )
        if requested_version_id is not None and version_id != requested_version_id:
            raise ResumeObjectIntegrityError(
                "S3 resume version identifier did not match"
            )
        modified_at = response.get("LastModified")
        if not isinstance(modified_at, datetime):
            modified_at = datetime.now(UTC)
        elif modified_at.tzinfo is None:
            modified_at = modified_at.replace(tzinfo=UTC)
        etag = response.get("ETag")
        if etag is None or not str(etag).strip():
            raise ResumeObjectIntegrityError(
                "S3 resume object identity metadata is missing"
            )
        return ResumeStorageMetadata(
            key=key,
            size_bytes=size,
            sha256=digest,
            modified_at=modified_at,
            etag=str(etag),
            version_id=version_id,
        )

    @staticmethod
    def _verify_expected(
        metadata: ResumeStorageMetadata,
        *,
        expected_sha256: str | None,
        expected_size_bytes: int | None,
    ) -> None:
        if expected_sha256 is not None and metadata.sha256 != expected_sha256:
            raise ResumeObjectIntegrityError(
                "S3 resume object does not match its expected SHA-256 digest"
            )
        if (
            expected_size_bytes is not None
            and metadata.size_bytes != expected_size_bytes
        ):
            raise ResumeObjectIntegrityError(
                "S3 resume object does not match its expected byte size"
            )

    def _verified_head(
        self,
        key: str,
        *,
        version_id: str | None = None,
        expected_sha256: str | None = None,
        expected_size_bytes: int | None = None,
        allow_missing: bool = False,
    ) -> ResumeStorageMetadata | None:
        response = self._head_response(
            key, version_id=version_id, allow_missing=allow_missing
        )
        if response is None:
            return None
        metadata = self._metadata_from_head(
            key, response, requested_version_id=version_id
        )
        self._verify_expected(
            metadata,
            expected_sha256=expected_sha256,
            expected_size_bytes=expected_size_bytes,
        )
        return metadata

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
        if key is None:
            raise ResumeStorageSafetyError(
                "S3 resume writes require a pre-recorded object key"
            )
        object_key = self._object_key(key)
        digest = hashlib.sha256()
        size = 0
        with tempfile.TemporaryFile(mode="w+b") as verified_source:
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
                digest.update(chunk)
                verified_source.write(chunk)
            actual = digest.hexdigest()
            if actual != expected:
                raise ResumeObjectIntegrityError(
                    "Resume object does not match its expected SHA-256 digest"
                )
            if expected_size_bytes is not None and size != expected_size_bytes:
                raise ResumeObjectIntegrityError(
                    "Resume object does not match its expected byte size"
                )
            verified_source.seek(0)
            checksum = base64.b64encode(bytes.fromhex(actual)).decode("ascii")
            try:
                response = self._client.put_object(
                    Bucket=self._bucket,
                    Key=object_key,
                    Body=verified_source,
                    ContentLength=size,
                    ContentType="application/pdf",
                    Metadata={"sha256": actual},
                    ChecksumSHA256=checksum,
                    ServerSideEncryption=self._encryption,
                )
            except Exception as exc:
                if not _is_retryable(exc):
                    raise ResumeStorageError(
                        "Unable to persist S3 resume object"
                    ) from None
                reconciled = self._verified_head(
                    key,
                    expected_sha256=actual,
                    expected_size_bytes=size,
                    allow_missing=True,
                )
                if reconciled is None:
                    raise ResumeStorageError(
                        "S3 resume upload outcome could not be confirmed"
                    ) from None
                return reconciled

        try:
            metadata = self._verified_head(
                key,
                expected_sha256=actual,
                expected_size_bytes=size,
            )
            assert metadata is not None
            response_version = response.get("VersionId")
            if response_version is not None and str(response_version) != metadata.version_id:
                raise ResumeObjectIntegrityError(
                    "S3 resume upload version did not match verification"
                )
            response_etag = response.get("ETag")
            if (
                response_etag is not None
                and metadata.etag is not None
                and str(response_etag) != metadata.etag
            ):
                raise ResumeObjectIntegrityError(
                    "S3 resume upload identity did not match verification"
                )
            return metadata
        except ResumeStorageError:
            try:
                self.delete(
                    key,
                    version_id=(
                        str(response.get("VersionId"))
                        if response.get("VersionId") is not None
                        else None
                    ),
                    expected_sha256=actual,
                    expected_size_bytes=size,
                )
            except ResumeStorageError:
                pass
            raise

    def open(self, key: str, *, version_id: str | None = None) -> BinaryIO:
        expected = self._verified_head(key, version_id=version_id)
        assert expected is not None
        kwargs: dict[str, Any] = {
            "Bucket": self._bucket,
            "Key": self._object_key(key),
        }
        if version_id is not None:
            kwargs["VersionId"] = version_id
        try:
            response = self._call_with_retries(self._client.get_object, **kwargs)
        except ResumeStorageError:
            raise
        body = response.get("Body")
        if body is None or not hasattr(body, "read"):
            raise ResumeStorageError("S3 resume response body is unavailable")
        verified = tempfile.TemporaryFile(mode="w+b")
        digest = hashlib.sha256()
        size = 0
        try:
            while True:
                chunk = body.read(_CHUNK_SIZE)
                if not chunk:
                    break
                if not isinstance(chunk, (bytes, bytearray, memoryview)):
                    raise ResumeStorageError("S3 resume response must be binary")
                size += len(chunk)
                if size > self._max_object_size_bytes:
                    raise ResumeObjectTooLarge(
                        "Stored resume object exceeds the configured size limit"
                    )
                digest.update(chunk)
                verified.write(chunk)
            if size != expected.size_bytes or digest.hexdigest() != expected.sha256:
                raise ResumeObjectIntegrityError(
                    "Downloaded resume object failed integrity verification"
                )
            verified.seek(0)
            return verified
        except ResumeStorageError:
            verified.close()
            raise
        except Exception:
            verified.close()
            raise ResumeStorageError(
                "Unable to read S3 resume object"
            ) from None
        finally:
            close = getattr(body, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:
                    pass

    def head(
        self, key: str, *, version_id: str | None = None
    ) -> ResumeStorageMetadata:
        metadata = self._verified_head(key, version_id=version_id)
        assert metadata is not None
        return metadata

    def _assert_no_retained_versions(self, key: str) -> None:
        response = self._call_with_retries(
            self._client.list_object_versions,
            Bucket=self._bucket,
            Prefix=self._object_key(key),
            MaxKeys=2,
        )
        exact_key = self._object_key(key)
        retained = [
            item
            for group in ("Versions", "DeleteMarkers")
            for item in response.get(group, [])
            if isinstance(item, dict) and item.get("Key") == exact_key
        ]
        if retained or response.get("IsTruncated") is True:
            raise ResumeObjectRetainedVersionsError(
                "S3 resume deletion left retained object versions"
            )

    def delete(
        self,
        key: str,
        *,
        version_id: str | None = None,
        expected_sha256: str | None = None,
        expected_size_bytes: int | None = None,
    ) -> bool:
        validate_resume_storage_key(key)
        if self._versioning == "disabled" and version_id is not None:
            raise ResumeStorageSafetyError(
                "Unversioned S3 resume storage cannot delete by version"
            )

        resolved_version = version_id
        existing = self._verified_head(
            key,
            version_id=resolved_version,
            expected_sha256=expected_sha256,
            expected_size_bytes=expected_size_bytes,
            allow_missing=True,
        )
        if existing is None:
            self._assert_no_retained_versions(key)
            return False
        if self._versioning == "enabled":
            resolved_version = existing.version_id
            if resolved_version is None:
                raise ResumeStorageSafetyError(
                    "Versioned S3 resume deletion requires an exact version"
                )

        kwargs: dict[str, Any] = {
            "Bucket": self._bucket,
            "Key": self._object_key(key),
        }
        if resolved_version is not None:
            kwargs["VersionId"] = resolved_version
        response = self._call_with_retries(self._client.delete_object, **kwargs)
        response_version = response.get("VersionId")
        if (
            self._versioning == "enabled"
            and response_version is not None
            and str(response_version) != resolved_version
        ):
            raise ResumeObjectRetainedVersionsError(
                "S3 resume deletion returned a different object version"
            )
        if self._versioning == "enabled" and response.get("DeleteMarker") is True:
            raise ResumeObjectRetainedVersionsError(
                "S3 resume deletion created or targeted a delete marker"
            )
        if self._versioning == "disabled" and response.get("VersionId") is not None:
            raise ResumeObjectRetainedVersionsError(
                "S3 resume deletion returned an unexpected object version"
            )
        if self._head_response(
            key, version_id=resolved_version, allow_missing=True
        ) is not None:
            raise ResumeObjectRetainedVersionsError(
                "S3 resume deletion could not confirm object absence"
            )
        self._assert_no_retained_versions(key)
        return True


def create_s3_resume_storage(configuration: object) -> S3ResumeStorage:
    """Build a fail-closed S3 adapter without exposing provider errors."""
    endpoint_url = str(
        getattr(configuration, "RESUME_S3_ENDPOINT_URL", "")
    ).strip()
    endpoint = urlsplit(endpoint_url)
    region = str(getattr(configuration, "RESUME_S3_REGION", "")).strip()
    addressing_style = str(
        getattr(configuration, "RESUME_S3_ADDRESSING_STYLE", "")
    ).strip()
    if (
        endpoint.scheme != "https"
        or not endpoint.hostname
        or endpoint.username
        or endpoint.password
        or endpoint.query
        or endpoint.fragment
    ):
        raise ResumeStorageConfigurationError(
            "S3 resume storage requires a credential-free HTTPS endpoint"
        )
    if not region:
        raise ResumeStorageConfigurationError("S3 resume storage region is required")
    if addressing_style not in {"path", "virtual"}:
        raise ResumeStorageConfigurationError(
            "S3 resume addressing style is invalid"
        )
    try:
        import boto3
        from botocore.config import Config
    except ImportError:
        raise ResumeStorageConfigurationError(
            "The configured S3 resume storage SDK is unavailable"
        ) from None

    try:
        client = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            region_name=region,
            verify=True,
            config=Config(
                signature_version="s3v4",
                connect_timeout=float(
                    getattr(configuration, "RESUME_S3_CONNECT_TIMEOUT_SECONDS")
                ),
                read_timeout=float(
                    getattr(configuration, "RESUME_S3_READ_TIMEOUT_SECONDS")
                ),
                retries={"mode": "standard", "total_max_attempts": 1},
                s3={
                    "addressing_style": addressing_style
                },
            ),
        )
    except Exception:
        raise ResumeStorageConfigurationError(
            "Unable to initialize configured S3 resume storage"
        ) from None

    return S3ResumeStorage(
        client,
        bucket=getattr(configuration, "RESUME_S3_BUCKET"),
        prefix=getattr(configuration, "RESUME_S3_PREFIX"),
        max_object_size_bytes=int(
            getattr(configuration, "MAX_RESUME_SIZE_BYTES")
        ),
        encryption=getattr(configuration, "RESUME_S3_ENCRYPTION"),
        versioning=getattr(configuration, "RESUME_S3_VERSIONING"),
        retry_attempts=int(getattr(configuration, "RESUME_S3_MAX_ATTEMPTS")),
    )
