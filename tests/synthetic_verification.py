"""Synthetic-only verification payload keys for offline regression tests."""

from app.core.email_verification_payload import (
    VerificationPayloadCipher,
    VerificationPayloadKeyring,
)


SYNTHETIC_KEY_V1 = bytes(range(32))
SYNTHETIC_KEY_V2 = bytes(reversed(range(32)))


def synthetic_payload_cipher(
    *,
    active_version: int = 1,
    include_versions: tuple[int, ...] = (1,),
    revoked_versions: frozenset[int] = frozenset(),
) -> VerificationPayloadCipher:
    source = {1: SYNTHETIC_KEY_V1, 2: SYNTHETIC_KEY_V2}
    return VerificationPayloadCipher(
        VerificationPayloadKeyring(
            active_version=active_version,
            keys={version: source[version] for version in include_versions},
            revoked_versions=revoked_versions,
        )
    )
