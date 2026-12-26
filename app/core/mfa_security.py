"""Standalone R5.1 cryptographic primitives for TOTP MFA.

This module deliberately has no authentication endpoint or database side effects.
Callers must atomically persist an accepted TOTP timestep before granting access.
"""

from __future__ import annotations

from base64 import b32decode, b32encode, urlsafe_b64decode, urlsafe_b64encode
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field
from datetime import datetime
import hashlib
import json
import re
import secrets
from types import MappingProxyType

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import pyotp


ENVELOPE_VERSION = 1
ENVELOPE_ALGORITHM = "A256GCM"
TOTP_PURPOSE = "totp"
TOTP_DIGITS = 6
TOTP_PERIOD_SECONDS = 30
TOTP_VALID_WINDOW = 1
TOTP_SECRET_BYTES = 20
RECOVERY_CODE_COUNT = 10
RECOVERY_CODE_BYTES = 16
MFA_CHALLENGE_LIFETIME_SECONDS = 5 * 60
MFA_CHALLENGE_MAX_ATTEMPTS = 5
MFA_ACCOUNT_ATTEMPT_LIMIT = 10
MFA_NETWORK_ATTEMPT_LIMIT = 50
MFA_ATTEMPT_WINDOW_SECONDS = 15 * 60
MFA_RECENT_STEP_UP_SECONDS = 10 * 60
MFA_ENROLLMENT_LIFETIME_SECONDS = 5 * 60
MFA_ISSUER = "Smart Job Skill Gap Analyzer"

NONCE_BYTES = 12
AES_256_KEY_BYTES = 32
AUTH_TAG_BYTES = 16
MAX_ENVELOPE_BYTES = 1024
MAX_KEYRING_BYTES = 4096
MAX_KEYS = 16
MAX_KEY_VERSION = 2_147_483_647

_BASE32_SECRET = re.compile(r"^[A-Z2-7]{32}$")
_BASE64URL = re.compile(r"^[A-Za-z0-9_-]+$")
_DECIMAL_VERSION = re.compile(r"^[1-9][0-9]*$")
_TOTP_CODE = re.compile(r"^[0-9]{6}$", flags=re.ASCII)
_RECOVERY_CODE = re.compile(r"^[0-9A-F]{4}(?:-[0-9A-F]{4}){7}$")
_ENVELOPE_KEYS = {"v", "alg", "kid", "nonce", "ciphertext"}
_PLAINTEXT_KEYS = {"v", "secret"}


class MfaConfigurationError(ValueError):
    """Secret-safe MFA key configuration failure."""


class MfaSecurityError(ValueError):
    """Secret-safe MFA primitive validation or authentication failure."""


def _configuration_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise MfaConfigurationError("MFA key configuration is invalid")
        result[key] = value
    return result


def _payload_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise MfaSecurityError("MFA protected secret is invalid")
        result[key] = value
    return result


def _canonical_json(value: Mapping[str, object]) -> bytes:
    return json.dumps(value, ensure_ascii=True, separators=(",", ":")).encode("ascii")


def _encode_base64url(value: bytes) -> str:
    return urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _decode_base64url(value: object, *, expected_bytes: int | None = None) -> bytes:
    if (
        not isinstance(value, str)
        or not value
        or "=" in value
        or _BASE64URL.fullmatch(value) is None
    ):
        raise MfaSecurityError("MFA protected secret is invalid")
    try:
        decoded = urlsafe_b64decode(value + "=" * (-len(value) % 4))
    except (TypeError, ValueError):
        raise MfaSecurityError("MFA protected secret is invalid") from None
    if _encode_base64url(decoded) != value:
        raise MfaSecurityError("MFA protected secret is invalid")
    if expected_bytes is not None and len(decoded) != expected_bytes:
        raise MfaSecurityError("MFA protected secret is invalid")
    return decoded


def _validate_positive_identifier(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise MfaSecurityError("MFA protected secret context is invalid")
    return value


def _validate_key_version(value: object) -> int:
    version = _validate_positive_identifier(value)
    if version > MAX_KEY_VERSION:
        raise MfaSecurityError("MFA protected secret context is invalid")
    return version


def _validate_totp_secret(secret: object) -> str:
    if not isinstance(secret, str) or _BASE32_SECRET.fullmatch(secret) is None:
        raise MfaSecurityError("MFA TOTP secret is invalid")
    try:
        decoded = b32decode(secret, casefold=False)
    except ValueError:
        raise MfaSecurityError("MFA TOTP secret is invalid") from None
    if len(decoded) != TOTP_SECRET_BYTES or b32encode(decoded).decode("ascii") != secret:
        raise MfaSecurityError("MFA TOTP secret is invalid")
    return secret


@dataclass(frozen=True)
class MfaSecretContext:
    account_id: int
    factor_id: int
    purpose: str = TOTP_PURPOSE

    def __post_init__(self) -> None:
        _validate_positive_identifier(self.account_id)
        _validate_positive_identifier(self.factor_id)
        if self.purpose != TOTP_PURPOSE:
            raise MfaSecurityError("MFA protected secret context is invalid")

    def authenticated_data(self, *, key_version: int) -> bytes:
        _validate_key_version(key_version)
        return (
            "sjsg.mfa-factor-secret"
            f"|v={ENVELOPE_VERSION}"
            f"|alg={ENVELOPE_ALGORITHM}"
            f"|kid={key_version}"
            f"|account_id={self.account_id}"
            f"|factor_id={self.factor_id}"
            f"|purpose={self.purpose}"
        ).encode("ascii")


@dataclass(frozen=True)
class EncryptedMfaSecret:
    key_version: int
    envelope: bytes = field(repr=False)


@dataclass(frozen=True)
class DecryptedMfaSecret:
    secret: str = field(repr=False)


@dataclass(frozen=True)
class RecoveryCodeBatch:
    codes: tuple[str, ...] = field(repr=False)


@dataclass(frozen=True)
class TotpEnrollmentMaterial:
    secret: str = field(repr=False)
    provisioning_uri: str = field(repr=False)


@dataclass(frozen=True)
class MfaKeyring:
    """Immutable versioned AES-256 keyring with explicit revocation."""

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
            raise MfaConfigurationError("MFA key configuration is invalid")
        copied = dict(self.keys)
        revoked = frozenset(self.revoked_versions)
        if not copied or len(copied) > MAX_KEYS:
            raise MfaConfigurationError("MFA key configuration is invalid")
        for version, key in copied.items():
            if (
                isinstance(version, bool)
                or not isinstance(version, int)
                or version <= 0
                or version > MAX_KEY_VERSION
                or not isinstance(key, bytes)
                or len(key) != AES_256_KEY_BYTES
            ):
                raise MfaConfigurationError("MFA key configuration is invalid")
        if any(
            isinstance(version, bool)
            or not isinstance(version, int)
            or version <= 0
            or version > MAX_KEY_VERSION
            for version in revoked
        ):
            raise MfaConfigurationError("MFA key configuration is invalid")
        if self.active_version not in copied or self.active_version in revoked:
            raise MfaConfigurationError("MFA key configuration is invalid")
        object.__setattr__(self, "keys", MappingProxyType(copied))
        object.__setattr__(self, "revoked_versions", revoked)

    @classmethod
    def from_serialized(
        cls,
        *,
        active_version: object,
        serialized_keys: object,
        revoked_versions: Collection[int] = frozenset(),
    ) -> "MfaKeyring":
        try:
            if isinstance(active_version, bool):
                raise ValueError
            if isinstance(active_version, int):
                version = active_version
            elif isinstance(active_version, str) and _DECIMAL_VERSION.fullmatch(
                active_version
            ):
                version = int(active_version)
            else:
                raise ValueError
            if not isinstance(serialized_keys, str) or not serialized_keys:
                raise ValueError
            if len(serialized_keys.encode("utf-8")) > MAX_KEYRING_BYTES:
                raise ValueError
            loaded = json.loads(
                serialized_keys, object_pairs_hook=_configuration_pairs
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
                        encoded_key, expected_bytes=AES_256_KEY_BYTES
                    )
                except MfaSecurityError:
                    raise ValueError from None
                keys[key_version] = key
        except (TypeError, ValueError, json.JSONDecodeError):
            raise MfaConfigurationError("MFA key configuration is invalid") from None
        return cls(
            active_version=version,
            keys=keys,
            revoked_versions=revoked_versions,
        )

    def encryption_key(self) -> bytes:
        return self.keys[self.active_version]

    def decryption_key(self, version: int) -> bytes:
        if version in self.revoked_versions or version not in self.keys:
            raise MfaSecurityError("MFA encryption key is unavailable")
        return self.keys[version]

    def assert_independent(
        self, *, forbidden_key_material: Collection[bytes]
    ) -> None:
        forbidden = tuple(forbidden_key_material)
        if any(not isinstance(value, bytes) or not value for value in forbidden):
            raise MfaConfigurationError("MFA key separation configuration is invalid")
        if any(key == candidate for key in self.keys.values() for candidate in forbidden):
            raise MfaConfigurationError("MFA keys must use independent key material")


class MfaSecretCipher:
    """AES-256-GCM envelope with domain- and factor-bound authenticated data."""

    def __init__(
        self,
        keyring: MfaKeyring,
        *,
        nonce_source: Callable[[int], bytes] = secrets.token_bytes,
    ) -> None:
        self._keyring = keyring
        self._nonce_source = nonce_source

    def __repr__(self) -> str:
        return (
            "MfaSecretCipher("
            f"active_version={self._keyring.active_version}, keys=<redacted>)"
        )

    def encrypt(
        self, *, context: MfaSecretContext, secret: str
    ) -> EncryptedMfaSecret:
        secret = _validate_totp_secret(secret)
        nonce = self._nonce_source(NONCE_BYTES)
        if not isinstance(nonce, bytes) or len(nonce) != NONCE_BYTES:
            raise MfaSecurityError("MFA encryption nonce is invalid")
        key_version = self._keyring.active_version
        plaintext = _canonical_json({"v": ENVELOPE_VERSION, "secret": secret})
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
            raise MfaSecurityError("MFA protected secret is invalid")
        return EncryptedMfaSecret(key_version=key_version, envelope=envelope)

    def decrypt(
        self,
        *,
        context: MfaSecretContext,
        envelope: bytes,
        secret_key_version: int,
    ) -> DecryptedMfaSecret:
        try:
            _validate_key_version(secret_key_version)
            if not isinstance(envelope, bytes) or not (
                0 < len(envelope) <= MAX_ENVELOPE_BYTES
            ):
                raise MfaSecurityError("MFA protected secret is invalid")
            parsed = json.loads(
                envelope.decode("ascii"), object_pairs_hook=_payload_pairs
            )
            if (
                not isinstance(parsed, dict)
                or set(parsed) != _ENVELOPE_KEYS
                or _canonical_json(parsed) != envelope
                or parsed["v"] != ENVELOPE_VERSION
                or isinstance(parsed["v"], bool)
                or parsed["alg"] != ENVELOPE_ALGORITHM
                or parsed["kid"] != secret_key_version
                or isinstance(parsed["kid"], bool)
            ):
                raise MfaSecurityError("MFA protected secret is invalid")
            nonce = _decode_base64url(parsed["nonce"], expected_bytes=NONCE_BYTES)
            ciphertext = _decode_base64url(parsed["ciphertext"])
            if len(ciphertext) < AUTH_TAG_BYTES:
                raise MfaSecurityError("MFA protected secret is invalid")
            plaintext = AESGCM(
                self._keyring.decryption_key(secret_key_version)
            ).decrypt(
                nonce,
                ciphertext,
                context.authenticated_data(key_version=secret_key_version),
            )
            decoded = json.loads(
                plaintext.decode("ascii"), object_pairs_hook=_payload_pairs
            )
            if (
                not isinstance(decoded, dict)
                or set(decoded) != _PLAINTEXT_KEYS
                or _canonical_json(decoded) != plaintext
                or decoded["v"] != ENVELOPE_VERSION
                or isinstance(decoded["v"], bool)
            ):
                raise MfaSecurityError("MFA protected secret is invalid")
            return DecryptedMfaSecret(secret=_validate_totp_secret(decoded["secret"]))
        except MfaSecurityError:
            raise
        except (InvalidTag, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
            raise MfaSecurityError("MFA protected secret is invalid") from None


def generate_totp_secret(
    *, random_bytes: Callable[[int], bytes] = secrets.token_bytes
) -> str:
    value = random_bytes(TOTP_SECRET_BYTES)
    if not isinstance(value, bytes) or len(value) != TOTP_SECRET_BYTES:
        raise MfaSecurityError("MFA random source is invalid")
    return _validate_totp_secret(b32encode(value).decode("ascii"))


def build_totp_enrollment_material(
    *, secret: str, account_name: str
) -> TotpEnrollmentMaterial:
    """Create client-visible enrollment material without retaining it in reprs."""
    secret = _validate_totp_secret(secret)
    if (
        not isinstance(account_name, str)
        or not account_name.strip()
        or len(account_name) > 254
        or any(ord(character) < 32 for character in account_name)
    ):
        raise MfaSecurityError("MFA enrollment identity is invalid")
    uri = pyotp.TOTP(
        secret,
        digits=TOTP_DIGITS,
        digest=hashlib.sha1,
        interval=TOTP_PERIOD_SECONDS,
    ).provisioning_uri(name=account_name.strip(), issuer_name=MFA_ISSUER)
    return TotpEnrollmentMaterial(secret=secret, provisioning_uri=uri)


def verify_totp_and_get_timestep(
    *,
    secret: str,
    code: str,
    at_time: datetime | int | float,
    last_accepted_timestep: int | None = None,
) -> int | None:
    """Return a new matching timestep, or ``None`` for invalid/replayed input.

    Acceptance is not complete until a caller atomically stores the returned
    timestep with ``last_accepted_timestep < returned_timestep``.
    """
    secret = _validate_totp_secret(secret)
    if not isinstance(code, str) or _TOTP_CODE.fullmatch(code) is None:
        return None
    if last_accepted_timestep is not None and (
        isinstance(last_accepted_timestep, bool)
        or not isinstance(last_accepted_timestep, int)
        or last_accepted_timestep < 0
    ):
        raise MfaSecurityError("MFA replay state is invalid")
    totp = pyotp.TOTP(
        secret,
        digits=TOTP_DIGITS,
        digest=hashlib.sha1,
        interval=TOTP_PERIOD_SECONDS,
    )
    try:
        timestep = int(
            totp.verify_and_get_timecode(
                code, for_time=at_time, valid_window=TOTP_VALID_WINDOW
            )
        )
    except (pyotp.OTPVerificationError, TypeError, ValueError, OverflowError):
        return None
    if last_accepted_timestep is not None and timestep <= last_accepted_timestep:
        return None
    return timestep


def generate_recovery_codes(
    *,
    count: int = RECOVERY_CODE_COUNT,
    random_bytes: Callable[[int], bytes] = secrets.token_bytes,
) -> RecoveryCodeBatch:
    if count != RECOVERY_CODE_COUNT:
        raise MfaSecurityError("MFA recovery-code policy is invalid")
    codes: set[str] = set()
    attempts = 0
    while len(codes) < count:
        attempts += 1
        if attempts > count * 4:
            raise MfaSecurityError("MFA random source is invalid")
        value = random_bytes(RECOVERY_CODE_BYTES)
        if not isinstance(value, bytes) or len(value) != RECOVERY_CODE_BYTES:
            raise MfaSecurityError("MFA random source is invalid")
        encoded = value.hex().upper()
        codes.add("-".join(encoded[index : index + 4] for index in range(0, 32, 4)))
    return RecoveryCodeBatch(codes=tuple(sorted(codes)))


def normalize_recovery_code(code: object) -> str:
    if not isinstance(code, str):
        raise MfaSecurityError("MFA recovery code is invalid")
    normalized = code.strip().upper()
    if _RECOVERY_CODE.fullmatch(normalized) is None:
        raise MfaSecurityError("MFA recovery code is invalid")
    return normalized.replace("-", "")


def digest_recovery_code(code: object) -> str:
    normalized = normalize_recovery_code(code)
    return hashlib.sha256(
        b"sjsg.mfa-recovery-code|v=1\x00" + normalized.encode("ascii")
    ).hexdigest()
