"""Secret-strength checks that never expose the supplied secret value."""

from __future__ import annotations


MIN_JWT_SECRET_LENGTH = 32
_PLACEHOLDER_SECRETS = {
    "changeme",
    "development-secret",
    "example-secret",
    "password",
    "secret",
    "test-secret",
}


def is_strong_jwt_secret(value: str) -> bool:
    """Reject blank, predictable and low-diversity production JWT secrets."""
    secret = value.strip()
    normalized = secret.casefold()
    if len(secret) < MIN_JWT_SECRET_LENGTH:
        return False
    if normalized in _PLACEHOLDER_SECRETS:
        return False
    if normalized.startswith(("replace-", "replace_", "your-", "your_")):
        return False
    return len(set(secret)) >= 12
