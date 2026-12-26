from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from base64 import urlsafe_b64encode
from datetime import UTC, datetime
import json
from uuid import uuid4

import pytest
from pydantic import SecretStr

from app.core.config import settings
from app.core.email_verification_payload import (
    VerificationPayloadConfigurationError,
    VerificationPayloadContext,
    VerificationPayloadError,
)
from app.core.security import token_digest
from app.db.database import SessionLocal
from app.models.identity import (
    EmailIdentity,
    SecurityEvent,
    VerificationChallenge,
    VerificationDeliveryIntent,
)
from app.models.user import User
from app.services.email_verification_service import (
    consume_email_verification_challenge,
    issue_email_verification_challenge,
)
from tests.synthetic_identity import SYNTHETIC_PASSWORD_HASH
from tests.synthetic_verification import synthetic_payload_cipher


PREFIX = "phase03-b33-"


def _create_account() -> tuple[int, int, str]:
    email = f"{PREFIX}{uuid4().hex}@example.test"
    with SessionLocal() as db:
        user = User(
            full_name="Phase 03 B3.3 Synthetic",
            email=email,
            password_hash=SYNTHETIC_PASSWORD_HASH,
        )
        db.add(user)
        db.flush()
        identity = EmailIdentity(
            user_id=user.id,
            email=email,
            normalized_email=email,
            is_primary=True,
        )
        db.add(identity)
        db.commit()
        return user.id, identity.id, email


def _issue(user_id: int, identity_id: int):
    with SessionLocal() as db:
        issued = issue_email_verification_challenge(
            db,
            user_id=user_id,
            email_identity_id=identity_id,
            payload_cipher=synthetic_payload_cipher(),
        )
        db.commit()
        return issued


@pytest.fixture(autouse=True)
def cleanup_delivery_fixtures():
    yield
    with SessionLocal() as db:
        user_ids = [
            row[0]
            for row in db.query(User.id).filter(User.email.like(f"{PREFIX}%")).all()
        ]
        if user_ids:
            db.query(SecurityEvent).filter(
                SecurityEvent.user_id.in_(user_ids)
                | SecurityEvent.actor_user_id.in_(user_ids)
            ).delete(synchronize_session=False)
            from tests.session_helpers import remove_default_r13_subject_states

            remove_default_r13_subject_states(db.connection(), user_ids)
            db.query(User).filter(User.id.in_(user_ids)).delete(
                synchronize_session=False
            )
        db.commit()


def test_challenge_and_encrypted_intent_are_created_atomically():
    user_id, identity_id, email = _create_account()
    issued = _issue(user_id, identity_id)

    with SessionLocal() as db:
        challenge = db.get(VerificationChallenge, issued.challenge_id)
        intent = db.get(VerificationDeliveryIntent, issued.delivery_intent_id)
        assert challenge is not None
        assert intent is not None
        assert intent.challenge_id == challenge.id
        assert intent.status == "PENDING"
        assert intent.attempt_count == 0
        assert intent.lease_generation == 0
        assert intent.next_attempt_at is not None
        assert intent.protected_payload is not None
        assert intent.payload_key_version == 1
        assert challenge.token_hash == token_digest(issued.token)
        assert issued.token.encode() not in intent.protected_payload
        assert issued.token not in repr(intent)
        assert email not in repr(intent)

        decrypted = synthetic_payload_cipher().decrypt(
            context=VerificationPayloadContext(
                intent_id=intent.id,
                challenge_id=challenge.id,
                account_id=user_id,
                email_identity_id=identity_id,
            ),
            envelope=intent.protected_payload,
            payload_key_version=intent.payload_key_version,
        )
        assert decrypted.token == issued.token


def test_missing_key_configuration_fails_before_any_write(monkeypatch):
    user_id, identity_id, _ = _create_account()
    monkeypatch.setattr(settings, "EMAIL_VERIFICATION_PAYLOAD_ACTIVE_KEY_VERSION", "")
    monkeypatch.setattr(settings, "EMAIL_VERIFICATION_PAYLOAD_KEYS", SecretStr(""))

    with SessionLocal() as db:
        with pytest.raises(VerificationPayloadConfigurationError):
            issue_email_verification_challenge(
                db,
                user_id=user_id,
                email_identity_id=identity_id,
            )
        db.commit()

    with SessionLocal() as db:
        assert db.query(VerificationChallenge).filter_by(user_id=user_id).count() == 0
        assert db.query(VerificationDeliveryIntent).count() == 0


def test_jwt_secret_cannot_be_reused_as_payload_key(monkeypatch):
    user_id, identity_id, _ = _create_account()
    reused_secret = "J" * 32
    encoded = urlsafe_b64encode(reused_secret.encode()).rstrip(b"=").decode("ascii")
    monkeypatch.setattr(settings, "JWT_SECRET_KEY", reused_secret)
    monkeypatch.setattr(settings, "EMAIL_VERIFICATION_PAYLOAD_ACTIVE_KEY_VERSION", "1")
    monkeypatch.setattr(
        settings,
        "EMAIL_VERIFICATION_PAYLOAD_KEYS",
        SecretStr(json.dumps({"1": encoded}, separators=(",", ":"))),
    )

    with SessionLocal() as db:
        with pytest.raises(VerificationPayloadConfigurationError):
            issue_email_verification_challenge(
                db,
                user_id=user_id,
                email_identity_id=identity_id,
            )
        db.commit()

    with SessionLocal() as db:
        assert db.query(VerificationChallenge).filter_by(user_id=user_id).count() == 0


def test_encryption_failure_rolls_back_replacement_and_new_rows():
    user_id, identity_id, _ = _create_account()
    first = _issue(user_id, identity_id)

    class FailingCipher:
        def encrypt(self, **_kwargs):
            raise VerificationPayloadError("synthetic controlled failure")

    with SessionLocal() as db:
        with pytest.raises(VerificationPayloadError, match="controlled failure"):
            issue_email_verification_challenge(
                db,
                user_id=user_id,
                email_identity_id=identity_id,
                payload_cipher=FailingCipher(),
            )
        # Committing after the caught failure proves the service savepoint did
        # not leave partial replacement state in the outer transaction.
        db.commit()

    with SessionLocal() as db:
        challenges = db.query(VerificationChallenge).filter_by(user_id=user_id).all()
        assert [challenge.id for challenge in challenges] == [first.challenge_id]
        assert challenges[0].replaced_at is None
        intent = db.get(VerificationDeliveryIntent, first.delivery_intent_id)
        assert intent is not None and intent.status == "PENDING"
        assert intent.protected_payload is not None


def test_intent_persistence_failure_rolls_back_challenge(monkeypatch):
    user_id, identity_id, _ = _create_account()

    with SessionLocal() as db:
        original_flush = db.flush

        def fail_intent_flush(*args, **kwargs):
            if any(isinstance(value, VerificationDeliveryIntent) for value in db.new):
                raise RuntimeError("synthetic intent persistence failure")
            return original_flush(*args, **kwargs)

        monkeypatch.setattr(db, "flush", fail_intent_flush)
        with pytest.raises(RuntimeError, match="synthetic intent persistence failure"):
            issue_email_verification_challenge(
                db,
                user_id=user_id,
                email_identity_id=identity_id,
                payload_cipher=synthetic_payload_cipher(),
            )
        monkeypatch.setattr(db, "flush", original_flush)
        db.commit()

    with SessionLocal() as db:
        assert db.query(VerificationChallenge).filter_by(user_id=user_id).count() == 0
        assert db.query(VerificationDeliveryIntent).count() == 0


def test_supersession_cancels_and_erases_previous_intent():
    user_id, identity_id, _ = _create_account()
    first = _issue(user_id, identity_id)
    second = _issue(user_id, identity_id)

    with SessionLocal() as db:
        old_challenge = db.get(VerificationChallenge, first.challenge_id)
        old_intent = db.get(VerificationDeliveryIntent, first.delivery_intent_id)
        new_intent = db.get(VerificationDeliveryIntent, second.delivery_intent_id)
        assert old_challenge is not None and old_challenge.replaced_at is not None
        assert old_intent is not None and old_intent.status == "CANCELLED"
        assert old_intent.protected_payload is None
        assert old_intent.payload_key_version is None
        assert old_intent.next_attempt_at is None
        assert old_intent.sanitized_failure_class == "SUPERSEDED"
        assert new_intent is not None and new_intent.status == "PENDING"
        assert new_intent.protected_payload is not None


def test_consumption_cancels_pending_intent_and_erases_payload():
    user_id, identity_id, _ = _create_account()
    issued = _issue(user_id, identity_id)

    with SessionLocal() as db:
        assert consume_email_verification_challenge(db, issued.token) == identity_id
        db.commit()

    with SessionLocal() as db:
        intent = db.get(VerificationDeliveryIntent, issued.delivery_intent_id)
        assert intent is not None and intent.status == "CANCELLED"
        assert intent.protected_payload is None
        assert intent.payload_key_version is None
        assert intent.sanitized_failure_class == "CHALLENGE_TERMINAL"


def test_concurrent_issuance_preserves_single_active_challenge_and_intent():
    user_id, identity_id, _ = _create_account()

    def issue_once():
        return _issue(user_id, identity_id)

    with ThreadPoolExecutor(max_workers=2) as executor:
        issued = list(executor.map(lambda _: issue_once(), range(2)))

    with SessionLocal() as db:
        challenges = (
            db.query(VerificationChallenge)
            .filter_by(user_id=user_id, email_identity_id=identity_id)
            .all()
        )
        intents = (
            db.query(VerificationDeliveryIntent)
            .join(VerificationChallenge)
            .filter(VerificationChallenge.user_id == user_id)
            .all()
        )
        assert len(issued) == len(challenges) == len(intents) == 2
        assert sum(challenge.replaced_at is None for challenge in challenges) == 1
        assert sum(intent.status == "PENDING" for intent in intents) == 1
        assert sum(intent.status == "CANCELLED" for intent in intents) == 1
        cancelled = next(intent for intent in intents if intent.status == "CANCELLED")
        assert cancelled.protected_payload is None


def test_token_key_and_payload_are_absent_from_errors_and_logs(caplog):
    cipher = synthetic_payload_cipher()
    context = VerificationPayloadContext(
        intent_id=901,
        challenge_id=902,
        account_id=903,
        email_identity_id=904,
    )
    token = "Z" * 43
    encrypted = cipher.encrypt(context=context, token=token)

    with pytest.raises(VerificationPayloadError) as caught:
        cipher.decrypt(
            context=VerificationPayloadContext(
                intent_id=905,
                challenge_id=902,
                account_id=903,
                email_identity_id=904,
            ),
            envelope=encrypted.envelope,
            payload_key_version=encrypted.key_version,
        )
    combined = f"{caught.value!s}\n{caplog.text}\n{cipher!r}"
    assert token not in combined
    assert encrypted.envelope.decode("ascii") not in combined
    assert bytes(range(32)).hex() not in combined
