"""Authenticated encryption for recoverable email-verification payloads.

Only opaque verification tokens are encrypted. Recipient and rendered-message
data are deliberately derived later from trusted database rows.
"""

from __future__ import annotations

from base64 import urlsafe_b64decode, urlsafe_b64encode
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field
import json
import re
import secrets
from types import MappingProxyType

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


ENVELOPE_VERSION = 1
ENVELOPE_ALGORITHM = "A256GCM"
VERIFY_EMAIL_PURPOSE = "verify_email"
NONCE_BYTES = 12
AES_256_KEY_BYTES = 32
AUTH_TAG_BYTES = 16
MAX_ENVELOPE_BYTES = 2048
MAX_KEYRING_BYTES = 4096
MAX_KEYS = 16
MAX_KEY_VERSION = 2_147_483_647

_TOKEN = re.compile(r"^[A-Za-z0-9_-]{43}$")
_BASE64URL = re.compile(r"^[A-Za-z0-9_-]+$")
_DECIMAL_VERSION = re.compile(r"^[1-9][0-9]*$")
_ENVELOPE_KEYS = {"v", "alg", "kid", "nonce", "ciphertext"}
_PLAINTEXT_KEYS = {"v", "challenge_id", "token"}


class VerificationPayloadConfigurationError(ValueError):
    """Secret-safe key configuration failure."""


class VerificationPayloadError(ValueError):
    """Secret-safe payload validation or authentication failure."""


def _pairs_without_duplicates(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise VerificationPayloadConfigurationError(
                "Verification payload configuration is invalid"
            )
        result[key] = value
    return result


def _canonical_json(value: Mapping[str, object]) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=True,
        separators=(",", ":"),
    ).encode("ascii")


def _encode_base64url(value: bytes) -> str:
    return urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _decode_base64url(value: object, *, expected_bytes: int | None = None) -> bytes:
    if (
        not isinstance(value, str)
        or not value
        or "=" in value
        or _BASE64URL.fullmatch(value) is None
    ):
        raise VerificationPayloadError("Verification payload is invalid")
    try:
        decoded = urlsafe_b64decode(value + "=" * (-len(value) % 4))
    except (ValueError, TypeError):
        raise VerificationPayloadError("Verification payload is invalid") from None
    if _encode_base64url(decoded) != value:
        raise VerificationPayloadError("Verification payload is invalid")
    if expected_bytes is not None and len(decoded) != expected_bytes:
        raise VerificationPayloadError("Verification payload is invalid")
    return decoded


def _validate_identifier(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise VerificationPayloadError("Verification payload context is invalid")
    return value


def _validate_key_version(value: object) -> int:
    validated = _validate_identifier(value)
    if validated > MAX_KEY_VERSION:
        raise VerificationPayloadError("Verification payload context is invalid")
    return validated


@dataclass(frozen=True)
class VerificationPayloadContext:
    intent_id: int
    challenge_id: int
    account_id: int
    email_identity_id: int
    purpose: str = VERIFY_EMAIL_PURPOSE

    def __post_init__(self) -> None:
        _validate_identifier(self.intent_id)
        _validate_identifier(self.challenge_id)
        _validate_identifier(self.account_id)
        _validate_identifier(self.email_identity_id)
        if self.purpose != VERIFY_EMAIL_PURPOSE:
            raise VerificationPayloadError("Verification payload context is invalid")

    def authenticated_data(self, *, key_version: int) -> bytes:
        _validate_key_version(key_version)
        return (
            "sjsg.email-verification-delivery"
            f"|v={ENVELOPE_VERSION}"
            f"|alg={ENVELOPE_ALGORITHM}"
            f"|kid={key_version}"
            f"|intent_id={self.intent_id}"
            f"|challenge_id={self.challenge_id}"
            f"|account_id={self.account_id}"
            f"|email_identity_id={self.email_identity_id}"
            f"|purpose={self.purpose}"
        ).encode("ascii")


@dataclass(frozen=True)
class DecryptedVerificationPayload:
    challenge_id: int
    token: str = field(repr=False)


@dataclass(frozen=True)
class EncryptedVerificationPayload:
    key_version: int
    envelope: bytes = field(repr=False)


@dataclass(frozen=True)
class VerificationPayloadKeyring:
    """Immutable versioned keyring; key bytes never appear in representations."""

    active_version: int
    keys: Mapping[int, bytes] = field(repr=False)
    revoked_versions: Collection[int] = field(default_factory=frozenset)

    def __post_init__(self) -> None:
        if (
            isinstance(self.active_version, bool)
            or not isinstance(self.active_version, int)
            or self.active_version <= 0
            or self.active_version > MAX_KEY_VERSION
        ):
            raise VerificationPayloadConfigurationError(
                "Verification payload configuration is invalid"
            )
        copied = dict(self.keys)
        revoked = frozenset(self.revoked_versions)
        if not copied or len(copied) > MAX_KEYS:
            raise VerificationPayloadConfigurationError(
                "Verification payload configuration is invalid"
            )
        for version, key in copied.items():
            if (
                isinstance(version, bool)
                or not isinstance(version, int)
                or version <= 0
                or version > MAX_KEY_VERSION
                or not isinstance(key, bytes)
                or len(key) != AES_256_KEY_BYTES
            ):
                raise VerificationPayloadConfigurationError(
                    "Verification payload configuration is invalid"
                )
        if any(
            isinstance(version, bool)
            or not isinstance(version, int)
            or version <= 0
            or version > MAX_KEY_VERSION
            for version in revoked
        ):
            raise VerificationPayloadConfigurationError(
                "Verification payload configuration is invalid"
            )
        if self.active_version not in copied or self.active_version in revoked:
            raise VerificationPayloadConfigurationError(
                "Verification payload configuration is invalid"
            )
        object.__setattr__(self, "keys", MappingProxyType(copied))
        object.__setattr__(self, "revoked_versions", revoked)

    @classmethod
    def from_serialized(
        cls,
        *,
        active_version: object,
        serialized_keys: object,
        revoked_versions: Collection[int] = frozenset(),
    ) -> "VerificationPayloadKeyring":
        try:
            if isinstance(active_version, bool):
                raise ValueError
            if isinstance(active_version, int):
                version = active_version
            elif isinstance(active_version, str) and _DECIMAL_VERSION.fullmatch(active_version):
                version = int(active_version)
            else:
                raise ValueError
            if version <= 0 or version > MAX_KEY_VERSION:
                raise ValueError
            if not isinstance(serialized_keys, str):
                raise ValueError
            if not serialized_keys or len(serialized_keys.encode("utf-8")) > MAX_KEYRING_BYTES:
                raise ValueError
            loaded = json.loads(
                serialized_keys,
                object_pairs_hook=_pairs_without_duplicates,
            )
            if not isinstance(loaded, dict) or not loaded or len(loaded) > MAX_KEYS:
                raise ValueError
            keys: dict[int, bytes] = {}
            for raw_version, encoded_key in loaded.items():
                if _DECIMAL_VERSION.fullmatch(raw_version) is None:
                    raise ValueError
                key_version = int(raw_version)
                try:
                    key = _decode_base64url(
                        encoded_key,
                        expected_bytes=AES_256_KEY_BYTES,
                    )
                except VerificationPayloadError:
                    raise ValueError from None
                keys[key_version] = key
        except (TypeError, ValueError, json.JSONDecodeError):
            raise VerificationPayloadConfigurationError(
                "Verification payload configuration is invalid"
            ) from None
        return cls(
            active_version=version,
            keys=keys,
            revoked_versions=revoked_versions,
        )

    def encryption_key(self) -> bytes:
        return self.keys[self.active_version]

    def decryption_key(self, version: int) -> bytes:
        if version in self.revoked_versions or version not in self.keys:
            raise VerificationPayloadError("Verification payload key is unavailable")
        return self.keys[version]


class VerificationPayloadCipher:
    """AES-256-GCM envelope implementation with injected nonce source for tests."""

    def __init__(
        self,
        keyring: VerificationPayloadKeyring,
        *,
        nonce_source: Callable[[int], bytes] = secrets.token_bytes,
    ) -> None:
        self._keyring = keyring
        self._nonce_source = nonce_source

    def __repr__(self) -> str:
        return (
            "VerificationPayloadCipher("
            f"active_version={self._keyring.active_version}, keys=<redacted>)"
        )

    def encrypt(
        self,
        *,
        context: VerificationPayloadContext,
        token: str,
    ) -> EncryptedVerificationPayload:
        if not isinstance(token, str) or _TOKEN.fullmatch(token) is None:
            raise VerificationPayloadError("Verification payload is invalid")
        nonce = self._nonce_source(NONCE_BYTES)
        if not isinstance(nonce, bytes) or len(nonce) != NONCE_BYTES:
            raise VerificationPayloadError("Verification payload nonce is invalid")
        key_version = self._keyring.active_version
        plaintext = _canonical_json(
            {"v": ENVELOPE_VERSION, "challenge_id": context.challenge_id, "token": token}
        )
        ciphertext = AESGCM(self._keyring.encryption_key()).encrypt(
            nonce,
            plaintext,
            context.authenticated_data(key_version=key_version),
        )
        envelope = _canonical_json(
            {
                "v": ENVELOPE_VERSION,
                "alg": ENVELOPE_ALGORITHM,
                "kid": key_version,
                "nonce": _encode_base64url(nonce),
                "ciphertext": _encode_base64url(ciphertext),
            }
        )
        if len(envelope) > MAX_ENVELOPE_BYTES:
            raise VerificationPayloadError("Verification payload is invalid")
        return EncryptedVerificationPayload(
            key_version=key_version,
            envelope=envelope,
        )

    def decrypt(
        self,
        *,
        context: VerificationPayloadContext,
        envelope: bytes,
        payload_key_version: int,
    ) -> DecryptedVerificationPayload:
        try:
            _validate_key_version(payload_key_version)
            if not isinstance(envelope, bytes) or not (0 < len(envelope) <= MAX_ENVELOPE_BYTES):
                raise VerificationPayloadError("Verification payload is invalid")
            decoded = envelope.decode("ascii")
            parsed = json.loads(decoded, object_pairs_hook=_payload_pairs_without_duplicates)
            if not isinstance(parsed, dict) or set(parsed) != _ENVELOPE_KEYS:
                raise VerificationPayloadError("Verification payload is invalid")
            if _canonical_json(parsed) != envelope:
                raise VerificationPayloadError("Verification payload is invalid")
            if (
                parsed["v"] != ENVELOPE_VERSION
                or isinstance(parsed["v"], bool)
                or parsed["alg"] != ENVELOPE_ALGORITHM
                or isinstance(parsed["kid"], bool)
                or not isinstance(parsed["kid"], int)
                or parsed["kid"] <= 0
                or parsed["kid"] != payload_key_version
            ):
                raise VerificationPayloadError("Verification payload is invalid")
            nonce = _decode_base64url(parsed["nonce"], expected_bytes=NONCE_BYTES)
            ciphertext = _decode_base64url(parsed["ciphertext"])
            if len(ciphertext) < AUTH_TAG_BYTES:
                raise VerificationPayloadError("Verification payload is invalid")
            plaintext = AESGCM(
                self._keyring.decryption_key(payload_key_version)
            ).decrypt(
                nonce,
                ciphertext,
                context.authenticated_data(key_version=payload_key_version),
            )
            parsed_plaintext = json.loads(
                plaintext.decode("ascii"),
                object_pairs_hook=_payload_pairs_without_duplicates,
            )
            if (
                not isinstance(parsed_plaintext, dict)
                or set(parsed_plaintext) != _PLAINTEXT_KEYS
                or _canonical_json(parsed_plaintext) != plaintext
                or parsed_plaintext["v"] != ENVELOPE_VERSION
                or isinstance(parsed_plaintext["v"], bool)
                or parsed_plaintext["challenge_id"] != context.challenge_id
                or isinstance(parsed_plaintext["challenge_id"], bool)
                or not isinstance(parsed_plaintext["token"], str)
                or _TOKEN.fullmatch(parsed_plaintext["token"]) is None
            ):
                raise VerificationPayloadError("Verification payload is invalid")
            return DecryptedVerificationPayload(
                challenge_id=context.challenge_id,
                token=parsed_plaintext["token"],
            )
        except VerificationPayloadError:
            raise
        except (InvalidTag, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
            raise VerificationPayloadError("Verification payload is invalid") from None


def _payload_pairs_without_duplicates(
    pairs: list[tuple[str, object]],
) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise VerificationPayloadError("Verification payload is invalid")
        result[key] = value
    return result
