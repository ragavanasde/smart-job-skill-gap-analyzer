from __future__ import annotations

from base64 import urlsafe_b64encode
from dataclasses import replace
import json

import pytest

from app.core.email_verification_payload import (
    EncryptedVerificationPayload,
    VerificationPayloadCipher,
    VerificationPayloadConfigurationError,
    VerificationPayloadContext,
    VerificationPayloadError,
    VerificationPayloadKeyring,
)
from tests.synthetic_verification import SYNTHETIC_KEY_V1, SYNTHETIC_KEY_V2


TOKEN = "A" * 43
CONTEXT = VerificationPayloadContext(
    intent_id=101,
    challenge_id=202,
    account_id=303,
    email_identity_id=404,
)


def _encoded(key: bytes) -> str:
    return urlsafe_b64encode(key).rstrip(b"=").decode("ascii")


def _keyring(
    *,
    active: int = 1,
    keys: dict[int, bytes] | None = None,
    revoked: frozenset[int] = frozenset(),
) -> VerificationPayloadKeyring:
    return VerificationPayloadKeyring(
        active_version=active,
        keys=keys or {1: SYNTHETIC_KEY_V1},
        revoked_versions=revoked,
    )


def test_aes_gcm_round_trip_and_nonce_uniqueness():
    cipher = VerificationPayloadCipher(_keyring())

    first = cipher.encrypt(context=CONTEXT, token=TOKEN)
    second = cipher.encrypt(context=CONTEXT, token=TOKEN)

    assert first.envelope != second.envelope
    assert json.loads(first.envelope)["nonce"] != json.loads(second.envelope)["nonce"]
    decrypted = cipher.decrypt(
        context=CONTEXT,
        envelope=first.envelope,
        payload_key_version=first.key_version,
    )
    assert decrypted.challenge_id == CONTEXT.challenge_id
    assert decrypted.token == TOKEN
    assert TOKEN not in repr(decrypted)
    assert TOKEN.encode() not in first.envelope


def test_ciphertext_tampering_fails_closed():
    cipher = VerificationPayloadCipher(_keyring())
    encrypted = cipher.encrypt(context=CONTEXT, token=TOKEN)
    parsed = json.loads(encrypted.envelope)
    parsed["ciphertext"] = (
        ("A" if parsed["ciphertext"][0] != "A" else "B")
        + parsed["ciphertext"][1:]
    )
    tampered = json.dumps(parsed, separators=(",", ":")).encode("ascii")

    with pytest.raises(VerificationPayloadError, match="Verification payload is invalid"):
        cipher.decrypt(
            context=CONTEXT,
            envelope=tampered,
            payload_key_version=encrypted.key_version,
        )


@pytest.mark.parametrize(
    "changed_context",
    [
        replace(CONTEXT, intent_id=102),
        replace(CONTEXT, challenge_id=203),
        replace(CONTEXT, account_id=304),
        replace(CONTEXT, email_identity_id=405),
    ],
)
def test_authenticated_context_mismatch_fails_closed(changed_context):
    cipher = VerificationPayloadCipher(_keyring())
    encrypted = cipher.encrypt(context=CONTEXT, token=TOKEN)

    with pytest.raises(VerificationPayloadError, match="Verification payload is invalid"):
        cipher.decrypt(
            context=changed_context,
            envelope=encrypted.envelope,
            payload_key_version=encrypted.key_version,
        )

    with pytest.raises(VerificationPayloadError, match="context is invalid"):
        VerificationPayloadContext(
            intent_id=101,
            challenge_id=202,
            account_id=303,
            email_identity_id=404,
            purpose="password_reset",
        )


@pytest.mark.parametrize(
    ("active", "serialized"),
    [
        ("", "{}"),
        ("1", "{}"),
        ("1", '{"1":"short"}'),
        ("1", '{"01":"AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"}'),
        ("1", '{"1":"AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA","1":"AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"}'),
    ],
)
def test_missing_invalid_and_duplicate_key_configuration_is_rejected(active, serialized):
    with pytest.raises(VerificationPayloadConfigurationError) as caught:
        VerificationPayloadKeyring.from_serialized(
            active_version=active,
            serialized_keys=serialized,
        )
    assert TOKEN not in str(caught.value)


def test_serialized_keyring_is_strict_and_redacted():
    serialized = json.dumps({"1": _encoded(SYNTHETIC_KEY_V1)}, separators=(",", ":"))
    keyring = VerificationPayloadKeyring.from_serialized(
        active_version="1",
        serialized_keys=serialized,
    )
    cipher = VerificationPayloadCipher(keyring)

    assert keyring.active_version == 1
    assert _encoded(SYNTHETIC_KEY_V1) not in repr(keyring)
    assert _encoded(SYNTHETIC_KEY_V1) not in repr(cipher)


def test_key_rotation_retains_old_decryption_and_revocation_fails_closed():
    old_cipher = VerificationPayloadCipher(_keyring())
    encrypted = old_cipher.encrypt(context=CONTEXT, token=TOKEN)
    rotated = VerificationPayloadCipher(
        _keyring(active=2, keys={1: SYNTHETIC_KEY_V1, 2: SYNTHETIC_KEY_V2})
    )

    assert rotated.decrypt(
        context=CONTEXT,
        envelope=encrypted.envelope,
        payload_key_version=1,
    ).token == TOKEN
    revoked = VerificationPayloadCipher(
        _keyring(
            active=2,
            keys={1: SYNTHETIC_KEY_V1, 2: SYNTHETIC_KEY_V2},
            revoked=frozenset({1}),
        )
    )
    with pytest.raises(VerificationPayloadError, match="key is unavailable"):
        revoked.decrypt(
            context=CONTEXT,
            envelope=encrypted.envelope,
            payload_key_version=1,
        )


def test_unknown_key_and_key_id_mismatch_fail_closed():
    cipher = VerificationPayloadCipher(_keyring())
    encrypted = cipher.encrypt(context=CONTEXT, token=TOKEN)

    with pytest.raises(VerificationPayloadError):
        cipher.decrypt(
            context=CONTEXT,
            envelope=encrypted.envelope,
            payload_key_version=2,
        )

    unknown = VerificationPayloadCipher(_keyring(active=2, keys={2: SYNTHETIC_KEY_V2}))
    with pytest.raises(VerificationPayloadError):
        unknown.decrypt(
            context=CONTEXT,
            envelope=encrypted.envelope,
            payload_key_version=1,
        )


def test_encrypted_wrapper_never_reveals_envelope():
    wrapped = EncryptedVerificationPayload(key_version=1, envelope=TOKEN.encode())
    assert TOKEN not in repr(wrapped)
