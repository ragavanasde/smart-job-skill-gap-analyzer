from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.auth_api import GENERIC_VERIFICATION_FAILURE
from app.core.security import token_digest
from app.db.database import SessionLocal
from app.main import app
from app.models.identity import EmailIdentity, SecurityEvent, VerificationChallenge
from app.models.user import Role, User
from app.services import email_verification_service
from app.services.email_verification_service import (
    CHALLENGE_TTL,
    MAX_ISSUED_PER_WINDOW,
    VerificationChallengeError,
    VerificationIssuanceLimitError,
    consume_email_verification_challenge,
    issue_email_verification_challenge,
)
from tests.synthetic_identity import SYNTHETIC_PASSWORD_HASH
from tests.synthetic_verification import synthetic_payload_cipher


PREFIX = "phase03-b2-"


def _create_account(*, role: Role = Role.USER) -> tuple[int, int, str]:
    email = f"{PREFIX}{uuid4().hex}@example.test"
    with SessionLocal() as db:
        user = User(
            full_name="Phase 03 B2 Synthetic",
            email=email,
            password_hash=SYNTHETIC_PASSWORD_HASH,
            role=role,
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


def _issue(user_id: int, identity_id: int, *, now: datetime | None = None):
    with SessionLocal() as db:
        issued = issue_email_verification_challenge(
            db,
            user_id=user_id,
            email_identity_id=identity_id,
            now=now,
            payload_cipher=synthetic_payload_cipher(),
        )
        db.commit()
        return issued


@pytest.fixture(autouse=True)
def cleanup_verification_fixtures():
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


def test_valid_challenge_is_digest_only_single_use_and_bound_to_identity():
    user_id, identity_id, email = _create_account()
    issued = _issue(user_id, identity_id)

    with SessionLocal() as db:
        stored = db.query(VerificationChallenge).filter_by(id=issued.challenge_id).one()
        assert stored.token_hash == token_digest(issued.token)
        assert issued.token != stored.token_hash
        assert issued.token not in repr(issued)
        assert stored.purpose == "verify_email"
        assert stored.user_id == user_id
        assert stored.email_identity_id == identity_id

    with TestClient(app) as client:
        response = client.post("/auth/verify-email", json={"token": issued.token})
    assert response.status_code == 200
    assert response.json() == {"message": "Email verified."}
    assert issued.token not in response.text
    assert email not in response.text

    with SessionLocal() as db:
        identity = db.get(EmailIdentity, identity_id)
        challenge = db.get(VerificationChallenge, issued.challenge_id)
        event = db.query(SecurityEvent).filter_by(
            user_id=user_id,
            event_type="EMAIL_VERIFIED",
        ).one()
        assert identity is not None and identity.verified_at is not None
        assert challenge is not None and challenge.used_at is not None
        assert challenge.attempt_count == 1
        serialized_event = repr(
            (event.target_identifier, event.redacted_metadata)
        )
        assert issued.token not in serialized_event
        assert email not in serialized_event


def test_expired_and_replayed_challenges_are_rejected_generically():
    user_id, identity_id, _ = _create_account()
    issued = _issue(
        user_id,
        identity_id,
        now=datetime.now(UTC) - CHALLENGE_TTL - timedelta(seconds=1),
    )
    with TestClient(app) as client:
        expired = client.post("/auth/verify-email", json={"token": issued.token})
    assert expired.status_code == 400
    assert expired.json() == {"detail": GENERIC_VERIFICATION_FAILURE}
    assert issued.token not in expired.text

    fresh = _issue(user_id, identity_id)
    with TestClient(app) as client:
        assert client.post(
            "/auth/verify-email", json={"token": fresh.token}
        ).status_code == 200
        replay = client.post("/auth/verify-email", json={"token": fresh.token})
    assert replay.status_code == 400
    assert replay.json() == {"detail": GENERIC_VERIFICATION_FAILURE}
    assert fresh.token not in replay.text


def test_concurrent_consumption_has_exactly_one_winner():
    user_id, identity_id, _ = _create_account()
    issued = _issue(user_id, identity_id)

    def consume() -> bool:
        with SessionLocal() as db:
            try:
                consume_email_verification_challenge(db, issued.token)
                db.commit()
                return True
            except VerificationChallengeError:
                db.rollback()
                return False

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: consume(), range(2)))
    assert sorted(results) == [False, True]

    with SessionLocal() as db:
        assert db.get(EmailIdentity, identity_id).verified_at is not None
        assert db.query(SecurityEvent).filter_by(
            user_id=user_id,
            event_type="EMAIL_VERIFIED",
        ).count() == 1


def test_replacement_invalidates_previous_challenge_and_newest_succeeds():
    user_id, identity_id, _ = _create_account()
    first = _issue(user_id, identity_id)
    second = _issue(user_id, identity_id)

    with SessionLocal() as db:
        replaced = db.get(VerificationChallenge, first.challenge_id)
        assert replaced is not None and replaced.replaced_at is not None
        with pytest.raises(VerificationChallengeError):
            consume_email_verification_challenge(db, first.token)
        db.rollback()

    with SessionLocal() as db:
        assert consume_email_verification_challenge(db, second.token) == identity_id
        db.commit()


def test_issuance_is_bounded_and_public_request_is_generic():
    user_id, identity_id, _ = _create_account()
    for _ in range(MAX_ISSUED_PER_WINDOW):
        _issue(user_id, identity_id)

    with SessionLocal() as db:
        with pytest.raises(VerificationIssuanceLimitError):
            issue_email_verification_challenge(
                db,
                user_id=user_id,
                email_identity_id=identity_id,
                payload_cipher=synthetic_payload_cipher(),
            )
        db.rollback()

    public_posts = {
        path
        for path, operations in app.openapi()["paths"].items()
        if "post" in operations
    }
    assert "/auth/verify-email" in public_posts
    assert "/auth/request-email-verification" in public_posts
    assert "/auth/resend-email-verification" in public_posts
    with TestClient(app) as client:
        response = client.post(
            "/auth/request-email-verification",
            json={"email": "absent@example.test"},
        )
    assert response.status_code == 202
    assert set(response.json()) == {"message"}


def test_challenge_cannot_verify_another_account_or_change_privilege():
    first_user_id, first_identity_id, _ = _create_account(role=Role.ADMIN)
    second_user_id, second_identity_id, _ = _create_account()
    issued = _issue(first_user_id, first_identity_id)

    with SessionLocal() as db:
        assert consume_email_verification_challenge(db, issued.token) == first_identity_id
        db.commit()

    with SessionLocal() as db:
        assert db.get(EmailIdentity, first_identity_id).verified_at is not None
        assert db.get(EmailIdentity, second_identity_id).verified_at is None
        assert db.get(User, first_user_id).role == Role.ADMIN
        assert db.get(User, second_user_id).role == Role.USER


@pytest.mark.parametrize("invalid_state", ["cancelled", "purpose", "malformed"])
def test_revoked_mismatched_and_malformed_challenges_fail_closed(invalid_state: str):
    user_id, identity_id, _ = _create_account()
    issued = _issue(user_id, identity_id)
    supplied = issued.token
    with SessionLocal() as db:
        challenge = db.get(VerificationChallenge, issued.challenge_id)
        if invalid_state == "cancelled":
            challenge.cancelled_at = datetime.now(UTC)
        elif invalid_state == "purpose":
            challenge.purpose = "password_reset"
        else:
            supplied = "not-an-opaque-token"
        db.commit()

    with TestClient(app) as client:
        response = client.post("/auth/verify-email", json={"token": supplied})
    assert response.status_code == 400
    assert response.json() == {"detail": GENERIC_VERIFICATION_FAILURE}
    assert supplied not in response.text
    with SessionLocal() as db:
        assert db.get(EmailIdentity, identity_id).verified_at is None


def test_consumption_failure_rolls_back_identity_challenge_and_audit(monkeypatch):
    user_id, identity_id, _ = _create_account()
    issued = _issue(user_id, identity_id)

    def fail_audit(*_args, **_kwargs):
        raise RuntimeError("synthetic audit persistence failure")

    monkeypatch.setattr(
        email_verification_service,
        "_record_verification_success",
        fail_audit,
    )
    with SessionLocal() as db:
        with pytest.raises(RuntimeError, match="synthetic audit persistence failure"):
            consume_email_verification_challenge(db, issued.token)
        db.rollback()

    with SessionLocal() as db:
        identity = db.get(EmailIdentity, identity_id)
        challenge = db.get(VerificationChallenge, issued.challenge_id)
        assert identity is not None and identity.verified_at is None
        assert challenge is not None and challenge.used_at is None
        assert challenge.attempt_count == 0
        assert db.query(SecurityEvent).filter_by(user_id=user_id).count() == 0
