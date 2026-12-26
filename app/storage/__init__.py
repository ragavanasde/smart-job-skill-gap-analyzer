"""Provider-independent storage primitives for private resume objects."""

from app.storage.resume_storage import (
    LocalResumeStorage,
    ResumeObjectIntegrityError,
    ResumeObjectNotFound,
    ResumeObjectRetainedVersionsError,
    ResumeObjectTooLarge,
    ResumeStorage,
    ResumeStorageConfigurationError,
    ResumeStorageError,
    ResumeStorageMetadata,
    ResumeStorageSafetyError,
    create_resume_storage,
    new_resume_storage_key,
    validate_resume_storage_key,
)
from app.storage.s3_resume_storage import S3ResumeStorage

__all__ = [
    "LocalResumeStorage",
    "ResumeObjectIntegrityError",
    "ResumeObjectNotFound",
    "ResumeObjectRetainedVersionsError",
    "ResumeObjectTooLarge",
    "ResumeStorage",
    "ResumeStorageConfigurationError",
    "ResumeStorageError",
    "ResumeStorageMetadata",
    "ResumeStorageSafetyError",
    "S3ResumeStorage",
    "create_resume_storage",
    "new_resume_storage_key",
    "validate_resume_storage_key",
]
