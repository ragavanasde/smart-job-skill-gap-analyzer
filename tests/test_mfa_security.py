from __future__ import annotations

from base64 import b32decode, urlsafe_b64encode
from datetime import UTC, datetime, timedelta
import json

import pyotp
import pytest

from app.core.config import Settings
from app.core.mfa_security import (
    MFA_ACCOUNT_ATTEMPT_LIMIT,
    MFA_ATTEMPT_WINDOW_SECONDS,
    MFA_CHALLENGE_LIFETIME_SECONDS,
    MFA_CHALLENGE_MAX_ATTEMPTS,
    MFA_ENROLLMENT_LIFETIME_SECONDS,
    MFA_NETWORK_ATTEMPT_LIMIT,
    MFA_RECENT_STEP_UP_SECONDS,
    MfaConfigurationError,
    MfaKeyring,
    MfaSecretCipher,
    MfaSecretContext,
    MfaSecurityError,
    RECOVERY_CODE_BYTES,
    RECOVERY_CODE_COUNT,
    TOTP_DIGITS,
    TOTP_PERIOD_SECONDS,
    TOTP_SECRET_BYTES,
    TOTP_VALID_WINDOW,
    digest_recovery_code,
    generate_recovery_codes,
    generate_totp_secret,
    normalize_recovery_code,
    verify_totp_and_get_timestep,
)
from app.services.authentication_abuse_service import POLICIES


KEY_ONE = b"r5.1-synthetic-key-one-32-bytes!"
KEY_TWO = b"r5.1-synthetic-key-two-32-bytes!"
SECRET = "AEBAGBAFAYDQQCIKBMGA2DQPCAIREEYU"


def _encoded(value: bytes) -> str:
    return urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _serialized_keyring(*pairs: tuple[int, bytes]) -> str:
    return json.dumps({str(version): _encoded(key) for version, key in pairs})


def _keyring(
    *, active: int = 1, revoked: frozenset[int] = frozenset()
) -> MfaKeyring:
    return MfaKeyring.from_serialized(
        active_version=str(active),
        serialized_keys=_serialized_keyring((1, KEY_ONE), (2, KEY_TWO)),
        revoked_versions=revoked,
    )


def test_keyring_is_strict_secret_safe_and_rejects_reuse():
    keyring = _keyring()
    assert "synthetic-key" not in repr(keyring)
    assert keyring.keys[1] == KEY_ONE
    with pytest.raises(MfaConfigurationError, match="independent") as reused:
        keyring.assert_independent(forbidden_key_material=(KEY_ONE,))
    assert KEY_ONE.decode() not in str(reused.value)

    for serialized in (
        '{"1":"%s","1":"%s"}' % (_encoded(KEY_ONE), _encoded(KEY_TWO)),
        '{"01":"%s"}' % _encoded(KEY_ONE),
        '{"1":"not+base64"}',
    ):
        with pytest.raises(MfaConfigurationError, match="configuration is invalid"):
            MfaKeyring.from_serialized(active_version="1", serialized_keys=serialized)
    with pytest.raises(MfaConfigurationError, match="configuration is invalid"):
        MfaKeyring.from_serialized(
            active_version="1",
            serialized_keys=_serialized_keyring((1, KEY_ONE)),
            revoked_versions={1},
        )


def test_aes_gcm_context_tampering_rotation_and_revocation():
    context = MfaSecretContext(account_id=7, factor_id=11)
    old_cipher = MfaSecretCipher(
        _keyring(active=1), nonce_source=lambda size: b"1" * size
    )
    protected = old_cipher.encrypt(context=context, secret=SECRET)
    assert SECRET.encode() not in protected.envelope
    assert SECRET not in repr(protected)

    rotated_cipher = MfaSecretCipher(_keyring(active=2))
    assert (
        rotated_cipher.decrypt(
            context=context,
            envelope=protected.envelope,
            secret_key_version=protected.key_version,
        ).secret
        == SECRET
    )
    current = rotated_cipher.encrypt(context=context, secret=SECRET)
    assert current.key_version == 2

    with pytest.raises(MfaSecurityError, match="invalid"):
        rotated_cipher.decrypt(
            context=MfaSecretContext(account_id=7, factor_id=12),
            envelope=protected.envelope,
            secret_key_version=protected.key_version,
        )
    tampered = protected.envelope[:-1] + bytes([protected.envelope[-1] ^ 1])
    with pytest.raises(MfaSecurityError, match="invalid"):
        rotated_cipher.decrypt(
            context=context,
            envelope=tampered,
            secret_key_version=protected.key_version,
        )
    revoked_cipher = MfaSecretCipher(_keyring(active=2, revoked=frozenset({1})))
    with pytest.raises(MfaSecurityError, match="unavailable") as revoked:
        revoked_cipher.decrypt(
            context=context,
            envelope=protected.envelope,
            secret_key_version=protected.key_version,
        )
    assert SECRET not in str(revoked.value)


def test_configuration_enforces_key_separation_and_offline_activation_boundary():
    shared = "synthetic-shared-key-material-32!"
    assert len(shared.encode()) == 33
    serialized = _serialized_keyring((1, shared.encode()[:32]))
    jwt_secret = shared[:32]
    with pytest.raises(ValueError, match="MFA key configuration is invalid"):
        Settings(
            DATABASE_URL="postgresql://unused",
            JWT_SECRET_KEY=jwt_secret,
            FRONTEND_URL="http://testserver",
            BACKEND_URL="http://testserver",
            CORS_ORIGINS="http://testserver",
            MFA_TOTP_ACTIVE_KEY_VERSION="1",
            MFA_TOTP_KEYS=serialized,
        )

    independent = Settings(
        DATABASE_URL="postgresql://unused",
        JWT_SECRET_KEY="independent-jwt-signing-material-32!",
        FRONTEND_URL="http://testserver",
        BACKEND_URL="http://testserver",
        CORS_ORIGINS="http://testserver",
        MFA_TOTP_ACTIVE_KEY_VERSION="1",
        MFA_TOTP_KEYS=_serialized_keyring((1, KEY_ONE)),
    )
    assert independent.MFA_AUTHENTICATION_ENABLED is False

    with pytest.raises(ValueError, match="requires session security"):
        Settings(
            DATABASE_URL="postgresql://unused",
            JWT_SECRET_KEY="independent-jwt-signing-material-32!",
            FRONTEND_URL="http://testserver",
            BACKEND_URL="http://testserver",
            CORS_ORIGINS="http://testserver",
            MFA_TOTP_ACTIVE_KEY_VERSION="1",
            MFA_TOTP_KEYS=_serialized_keyring((1, KEY_ONE)),
            MFA_AUTHENTICATION_ENABLED=True,
            AUTH_SESSION_SECURITY_ENABLED=False,
        )

    with pytest.raises(ValueError, match="Production MFA activation is not approved"):
        Settings(
            DATABASE_URL="postgresql://unused",
            ENVIRONMENT="production",
            JWT_SECRET_KEY="independent-jwt-signing-material-32!",
            FRONTEND_URL="https://frontend.example.test",
            BACKEND_URL="https://api.example.test",
            CORS_ORIGINS="https://frontend.example.test",
            MFA_TOTP_ACTIVE_KEY_VERSION="1",
            MFA_TOTP_KEYS=_serialized_keyring((1, KEY_ONE)),
            MFA_AUTHENTICATION_ENABLED=True,
            AUTH_SESSION_SECURITY_ENABLED=True,
            AUTH_ABUSE_HMAC_KEY="independent-abuse-control-material-32!",
        )


def test_totp_generation_window_and_replay_state_are_deterministic():
    generated = generate_totp_secret(
        random_bytes=lambda size: bytes(range(1, size + 1))
    )
    assert generated == SECRET
    assert len(b32decode(generated)) == TOTP_SECRET_BYTES

    at_time = datetime(2026, 12, 3, 12, tzinfo=UTC)
    totp = pyotp.TOTP(
        SECRET, digits=TOTP_DIGITS, interval=TOTP_PERIOD_SECONDS
    )
    previous_code = totp.at(at_time - timedelta(seconds=TOTP_PERIOD_SECONDS))
    matched = verify_totp_and_get_timestep(
        secret=SECRET,
        code=previous_code,
        at_time=at_time,
    )
    assert matched == int(at_time.timestamp()) // TOTP_PERIOD_SECONDS - 1
    assert (
        verify_totp_and_get_timestep(
            secret=SECRET,
            code=previous_code,
            at_time=at_time,
            last_accepted_timestep=matched,
        )
        is None
    )
    assert (
        verify_totp_and_get_timestep(
            secret=SECRET,
            code=totp.at(at_time - timedelta(seconds=60)),
            at_time=at_time,
        )
        is None
    )
    assert (
        verify_totp_and_get_timestep(
            secret=SECRET,
            code="１２３４５６",
            at_time=at_time,
        )
        is None
    )


def test_recovery_codes_are_ten_unique_128_bit_secrets_with_digest_only_contract():
    counter = 0

    def deterministic_random(size: int) -> bytes:
        nonlocal counter
        counter += 1
        return counter.to_bytes(size, "big")

    batch = generate_recovery_codes(random_bytes=deterministic_random)
    assert len(batch.codes) == RECOVERY_CODE_COUNT
    assert len(set(batch.codes)) == RECOVERY_CODE_COUNT
    assert "0000-0000" not in repr(batch)
    for code in batch.codes:
        normalized = normalize_recovery_code(code)
        assert len(bytes.fromhex(normalized)) == RECOVERY_CODE_BYTES
        digest = digest_recovery_code(code)
        assert len(digest) == 64
        assert code not in digest
        assert digest == digest_recovery_code(code.lower())


def test_approved_policy_defaults_are_fixed_and_no_secret_is_logged(caplog):
    assert MFA_CHALLENGE_LIFETIME_SECONDS == 300
    assert MFA_CHALLENGE_MAX_ATTEMPTS == 5
    assert MFA_ENROLLMENT_LIFETIME_SECONDS == 300
    assert MFA_ACCOUNT_ATTEMPT_LIMIT == 10
    assert MFA_NETWORK_ATTEMPT_LIMIT == 50
    assert MFA_ATTEMPT_WINDOW_SECONDS == 900
    assert MFA_RECENT_STEP_UP_SECONDS == 600
    assert TOTP_VALID_WINDOW == 1
    assert POLICIES[("ACCOUNT", "MFA")].limit == 10
    assert POLICIES[("NETWORK", "MFA")].limit == 50
    assert POLICIES[("CHALLENGE", "MFA")].limit == 5

    with pytest.raises(MfaSecurityError) as invalid:
        MfaSecretCipher(_keyring()).encrypt(
            context=MfaSecretContext(account_id=1, factor_id=1),
            secret="SYNTHETIC-SECRET-THAT-MUST-NOT-LEAK",
        )
    assert "SYNTHETIC-SECRET" not in str(invalid.value)
    assert "SYNTHETIC-SECRET" not in caplog.text
