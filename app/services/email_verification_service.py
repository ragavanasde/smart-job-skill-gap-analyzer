"""Email-verification challenges with atomic encrypted delivery intents."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
import logging
import re
import secrets

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.email_verification_payload import (
    VerificationPayloadCipher,
    VerificationPayloadConfigurationError,
    VerificationPayloadContext,
    VerificationPayloadKeyring,
)
from app.core.security import token_digest
from app.core.identity_normalization import (
    is_valid_identity_email,
    normalize_identity_email,
)
from app.db.database import SessionLocal
from app.models.identity import (
    EmailIdentity,
    SecurityEvent,
    VerificationChallenge,
    VerificationDeliveryIntent,
)
from app.models.user import User


VERIFY_EMAIL_PURPOSE = "verify_email"
CHALLENGE_TTL = timedelta(minutes=30)
ISSUANCE_WINDOW = timedelta(hours=1)
MAX_ISSUED_PER_WINDOW = 5
PUBLIC_RESEND_COOLDOWN = timedelta(seconds=60)
GENERIC_VERIFICATION_REQUEST_MESSAGE = (
    "If an eligible unverified account exists, verification instructions will be sent."
)
_OPAQUE_TOKEN = re.compile(r"^[A-Za-z0-9_-]{43}$")
logger = logging.getLogger(__name__)


class VerificationChallengeError(ValueError):
    """Secret-safe rejection shared by every invalid challenge state."""


class VerificationIssuanceLimitError(VerificationChallengeError):
    """Bounded issuance was exhausted for this identity and time window."""


@dataclass(frozen=True)
class IssuedVerificationChallenge:
    """Internal, redacted handoff to future delivery workers."""

    challenge_id: int
    delivery_intent_id: int
    token: str = field(repr=False)
    expires_at: datetime


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _configured_payload_cipher() -> VerificationPayloadCipher:
    keyring = VerificationPayloadKeyring.from_serialized(
        active_version=settings.EMAIL_VERIFICATION_PAYLOAD_ACTIVE_KEY_VERSION,
        serialized_keys=settings.EMAIL_VERIFICATION_PAYLOAD_KEYS.get_secret_value(),
    )
    jwt_secret = settings.JWT_SECRET_KEY.encode("utf-8")
    if any(secrets.compare_digest(key, jwt_secret) for key in keyring.keys.values()):
        raise VerificationPayloadConfigurationError(
            "Verification payload configuration is invalid"
        )
    return VerificationPayloadCipher(keyring)


def public_email_verification_ready() -> bool:
    """Return readiness without exposing why configuration is unavailable.

    B4 permits only synthetic offline integration. Production validation also
    rejects activation, so a copied test flag cannot enable live issuance.
    """
    if (
        settings.ENVIRONMENT.strip().casefold() != "test"
        or not settings.EMAIL_VERIFICATION_PUBLIC_ISSUANCE_ENABLED
    ):
        return False
    try:
        _configured_payload_cipher()
    except VerificationPayloadConfigurationError:
        return False
    return True


def email_verification_enforcement_ready() -> bool:
    """Fail closed unless both issuance/delivery configuration and policy agree."""
    return (
        settings.EMAIL_VERIFICATION_ENFORCEMENT_ENABLED
        and public_email_verification_ready()
    )


def _cancel_nonterminal_delivery_intents(
    db: Session,
    *,
    challenge_ids: list[int],
    now: datetime,
    reason: str,
) -> None:
    if not challenge_ids:
        return
    intents = (
        db.query(VerificationDeliveryIntent)
        .filter(VerificationDeliveryIntent.challenge_id.in_(challenge_ids))
        .with_for_update()
        .all()
    )
    for intent in intents:
        if intent.status not in {"PENDING", "LEASED", "RETRY_WAIT"}:
            continue
        intent.status = "CANCELLED"
        intent.lease_owner = None
        intent.lease_expires_at = None
        intent.next_attempt_at = None
        intent.protected_payload = None
        intent.payload_key_version = None
        intent.sanitized_failure_class = reason
        intent.sent_at = None
        intent.updated_at = now


def issue_email_verification_challenge(
    db: Session,
    *,
    user_id: int,
    email_identity_id: int,
    now: datetime | None = None,
    payload_cipher: VerificationPayloadCipher | None = None,
    minimum_interval: timedelta | None = None,
) -> IssuedVerificationChallenge:
    """Atomically replace the challenge and create its encrypted delivery intent.

    This remains an internal operation. B4's generic routes may call it only
    through the test-only, fail-closed public integration gate.
    """
    issued_at = _aware(now or datetime.now(UTC))
    cipher = payload_cipher or _configured_payload_cipher()

    # The savepoint guarantees that a caller which catches an encryption or
    # persistence error cannot accidentally commit a challenge without its
    # intent (or commit supersession without the replacement).
    with db.begin_nested():
        user = (
            db.query(User)
            .filter(User.id == user_id)
            .with_for_update()
            .first()
        )
        if user is None or not user.is_active:
            raise VerificationChallengeError("Verification challenge is unavailable")

        identity = (
            db.query(EmailIdentity)
            .filter(
                EmailIdentity.id == email_identity_id,
                EmailIdentity.user_id == user.id,
            )
            .with_for_update()
            .first()
        )
        if identity is None or identity.verified_at is not None:
            raise VerificationChallengeError("Verification challenge is unavailable")

        recent_count = (
            db.query(VerificationChallenge)
            .filter(
                VerificationChallenge.user_id == user.id,
                VerificationChallenge.email_identity_id == identity.id,
                VerificationChallenge.purpose == VERIFY_EMAIL_PURPOSE,
                VerificationChallenge.created_at >= issued_at - ISSUANCE_WINDOW,
            )
            .count()
        )
        if recent_count >= MAX_ISSUED_PER_WINDOW:
            raise VerificationIssuanceLimitError("Verification challenge is unavailable")
        if minimum_interval is not None:
            if minimum_interval <= timedelta(0):
                raise ValueError("Verification issuance interval is invalid")
            latest_created_at = (
                db.query(VerificationChallenge.created_at)
                .filter(
                    VerificationChallenge.user_id == user.id,
                    VerificationChallenge.email_identity_id == identity.id,
                    VerificationChallenge.purpose == VERIFY_EMAIL_PURPOSE,
                )
                .order_by(VerificationChallenge.created_at.desc())
                .limit(1)
                .scalar()
            )
            if (
                latest_created_at is not None
                and _aware(latest_created_at) > issued_at - minimum_interval
            ):
                raise VerificationIssuanceLimitError(
                    "Verification challenge is unavailable"
                )

        outstanding = (
            db.query(VerificationChallenge)
            .filter(
                VerificationChallenge.user_id == user.id,
                VerificationChallenge.email_identity_id == identity.id,
                VerificationChallenge.purpose == VERIFY_EMAIL_PURPOSE,
                VerificationChallenge.used_at.is_(None),
                VerificationChallenge.replaced_at.is_(None),
                VerificationChallenge.cancelled_at.is_(None),
            )
            .with_for_update()
            .all()
        )
        for previous in outstanding:
            previous.replaced_at = issued_at
        _cancel_nonterminal_delivery_intents(
            db,
            challenge_ids=[previous.id for previous in outstanding],
            now=issued_at,
            reason="SUPERSEDED",
        )

        # token_urlsafe(32) draws 32 cryptographically secure random bytes.
        token = secrets.token_urlsafe(32)
        challenge = VerificationChallenge(
            user_id=user.id,
            email_identity_id=identity.id,
            purpose=VERIFY_EMAIL_PURPOSE,
            token_hash=token_digest(token),
            expires_at=issued_at + CHALLENGE_TTL,
            attempt_count=0,
            created_at=issued_at,
        )
        db.add(challenge)
        db.flush()

        # R1 requires every PENDING insert to already have a protected payload,
        # while the intent ID is part of AAD. Allocate the sequence value inside
        # this transaction, encrypt, then insert one constraint-valid row.
        intent_id = db.execute(
            text(
                "SELECT nextval(pg_get_serial_sequence("
                "'verification_delivery_intents', 'id'))"
            )
        ).scalar_one()
        encrypted = cipher.encrypt(
            context=VerificationPayloadContext(
                intent_id=intent_id,
                challenge_id=challenge.id,
                account_id=user.id,
                email_identity_id=identity.id,
                purpose=VERIFY_EMAIL_PURPOSE,
            ),
            token=token,
        )
        intent = VerificationDeliveryIntent(
            id=intent_id,
            challenge_id=challenge.id,
            deduplication_key=f"verify_email:{challenge.id}",
            status="PENDING",
            attempt_count=0,
            lease_owner=None,
            lease_generation=0,
            lease_expires_at=None,
            next_attempt_at=issued_at,
            protected_payload=encrypted.envelope,
            payload_key_version=encrypted.key_version,
            sanitized_failure_class=None,
            sent_at=None,
            created_at=issued_at,
            updated_at=issued_at,
        )
        db.add(intent)
        db.flush()
        result = IssuedVerificationChallenge(
            challenge_id=challenge.id,
            delivery_intent_id=intent.id,
            token=token,
            expires_at=challenge.expires_at,
        )
    return result


def process_public_email_verification_request(email: str) -> None:
    """Best-effort generic issuance after the public response is sent.

    No request-scoped session or account-derived state crosses the background
    boundary. Failures are intentionally reduced to one controlled log line.
    """
    if not public_email_verification_ready():
        return
    normalized_email = normalize_identity_email(email)
    if not is_valid_identity_email(normalized_email):
        return

    db = SessionLocal()
    try:
        binding = (
            db.query(User.id, EmailIdentity.id)
            .join(EmailIdentity, EmailIdentity.user_id == User.id)
            .filter(
                User.email == normalized_email,
                User.is_active.is_(True),
                EmailIdentity.normalized_email == normalized_email,
                EmailIdentity.is_primary.is_(True),
                EmailIdentity.verified_at.is_(None),
            )
            .first()
        )
        if binding is None:
            db.rollback()
            return
        issue_email_verification_challenge(
            db,
            user_id=binding[0],
            email_identity_id=binding[1],
            payload_cipher=_configured_payload_cipher(),
            minimum_interval=PUBLIC_RESEND_COOLDOWN,
        )
        db.commit()
    except VerificationChallengeError:
        db.rollback()
    except Exception:
        db.rollback()
        logger.warning("Background email verification request was not completed")
    finally:
        db.close()


def _record_verification_success(
    db: Session,
    *,
    user_id: int,
    email_identity_id: int,
    now: datetime,
) -> None:
    db.add(
        SecurityEvent(
            user_id=user_id,
            # The bearer challenge proves control of the address but is not an
            # authenticated browser session, so no actor principal is claimed.
            actor_user_id=None,
            event_type="EMAIL_VERIFIED",
            outcome="SUCCESS",
            target_type="email_identity",
            target_identifier=str(email_identity_id),
            redacted_metadata={"purpose": VERIFY_EMAIL_PURPOSE},
            created_at=now,
        )
    )


def consume_email_verification_challenge(
    db: Session,
    token: str,
    *,
    now: datetime | None = None,
) -> int:
    """Consume exactly one valid challenge and stage its identity verification."""
    consumed_at = _aware(now or datetime.now(UTC))
    if not isinstance(token, str) or _OPAQUE_TOKEN.fullmatch(token) is None:
        raise VerificationChallengeError("Verification challenge is invalid")
    digest = token_digest(token)

    # The digest-only lookup discovers the lock owner. It confers no authority;
    # every property is rechecked after acquiring the user row lock.
    identity_hint = (
        db.query(
            VerificationChallenge.id,
            VerificationChallenge.user_id,
        )
        .filter(VerificationChallenge.token_hash == digest)
        .first()
    )
    if identity_hint is None:
        raise VerificationChallengeError("Verification challenge is invalid")

    user = (
        db.query(User)
        .filter(User.id == identity_hint.user_id)
        .with_for_update()
        .first()
    )
    if user is None or not user.is_active:
        raise VerificationChallengeError("Verification challenge is invalid")

    challenge = (
        db.query(VerificationChallenge)
        .filter(
            VerificationChallenge.id == identity_hint.id,
            VerificationChallenge.user_id == user.id,
            VerificationChallenge.token_hash == digest,
        )
        .with_for_update()
        .first()
    )
    if (
        challenge is None
        or challenge.purpose != VERIFY_EMAIL_PURPOSE
        or challenge.used_at is not None
        or challenge.replaced_at is not None
        or challenge.cancelled_at is not None
        or _aware(challenge.expires_at) <= consumed_at
    ):
        raise VerificationChallengeError("Verification challenge is invalid")

    identity = (
        db.query(EmailIdentity)
        .filter(
            EmailIdentity.id == challenge.email_identity_id,
            EmailIdentity.user_id == user.id,
        )
        .with_for_update()
        .first()
    )
    if identity is None or identity.verified_at is not None:
        raise VerificationChallengeError("Verification challenge is invalid")

    challenge.attempt_count += 1
    challenge.used_at = consumed_at
    identity.verified_at = consumed_at
    identity.updated_at = consumed_at

    # Fail closed if unexpected parallel valid challenges exist. They may never
    # verify another address after this identity has been verified.
    parallel = db.query(VerificationChallenge).filter(
        VerificationChallenge.user_id == user.id,
        VerificationChallenge.email_identity_id == identity.id,
        VerificationChallenge.purpose == VERIFY_EMAIL_PURPOSE,
        VerificationChallenge.id != challenge.id,
        VerificationChallenge.used_at.is_(None),
        VerificationChallenge.replaced_at.is_(None),
        VerificationChallenge.cancelled_at.is_(None),
    ).with_for_update().all()
    for other in parallel:
        other.cancelled_at = consumed_at
    _cancel_nonterminal_delivery_intents(
        db,
        challenge_ids=[challenge.id, *(other.id for other in parallel)],
        now=consumed_at,
        reason="CHALLENGE_TERMINAL",
    )
    _record_verification_success(
        db,
        user_id=user.id,
        email_identity_id=identity.id,
        now=consumed_at,
    )
    db.flush()
    return identity.id
