from datetime import UTC, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class EmailIdentity(Base):
    """Canonical email ownership created by the versioned identity migration."""

    __tablename__ = "email_identities"
    __table_args__ = (
        UniqueConstraint("normalized_email", name="uq_email_identities_normalized"),
        UniqueConstraint("id", "user_id", name="uq_email_identities_id_user"),
        Index("ix_email_identities_user_id", "user_id"),
        Index(
            "uq_email_identities_primary_user",
            "user_id",
            unique=True,
            postgresql_where=text("is_primary"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    email: Mapped[str] = mapped_column(String(254), nullable=False)
    normalized_email: Mapped[str] = mapped_column(String(254), nullable=False)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
        nullable=False,
    )


class AuthenticationSession(Base):
    """Migration-owned opaque refresh-session state for the R4 backend."""

    __tablename__ = "authentication_sessions"
    __table_args__ = (
        UniqueConstraint("id", "user_id", name="uq_auth_sessions_id_user"),
        CheckConstraint(
            "security_version >= 0", name="ck_auth_sessions_security_version"
        ),
        CheckConstraint(
            "assurance_level IN ('PASSWORD', 'OAUTH', 'MFA')",
            name="ck_auth_sessions_assurance",
        ),
        CheckConstraint(
            "refresh_token_hash ~ '^[0-9a-f]{64}$'",
            name="ck_auth_sessions_refresh_hash",
        ),
        CheckConstraint(
            "(previous_refresh_token_hash IS NULL AND previous_rotated_at IS NULL) "
            "OR (previous_refresh_token_hash IS NOT NULL "
            "AND previous_rotated_at IS NOT NULL)",
            name="ck_auth_sessions_previous_refresh_pair",
        ),
        CheckConstraint(
            "previous_refresh_token_hash IS NULL OR "
            "previous_refresh_token_hash ~ '^[0-9a-f]{64}$'",
            name="ck_auth_sessions_previous_refresh_hash",
        ),
        CheckConstraint(
            "previous_refresh_token_hash IS NULL OR "
            "previous_refresh_token_hash <> refresh_token_hash",
            name="ck_auth_sessions_refresh_hash_distinct",
        ),
        CheckConstraint(
            "(assurance_level = 'MFA' AND mfa_verified_at IS NOT NULL "
            "AND mfa_proof_type IS NOT NULL) OR "
            "(assurance_level <> 'MFA' AND mfa_verified_at IS NULL "
            "AND mfa_proof_type IS NULL)",
            name="ck_auth_sessions_mfa_assurance",
        ),
        CheckConstraint(
            "mfa_proof_type IS NULL OR "
            "mfa_proof_type IN ('TOTP', 'RECOVERY_CODE', 'LEGACY_UNKNOWN')",
            name="ck_auth_sessions_mfa_proof_type",
        ),
        CheckConstraint(
            "mfa_verified_at IS NULL OR mfa_verified_at >= created_at",
            name="ck_auth_sessions_mfa_verified_timestamp",
        ),
        Index("ix_authentication_sessions_user_id", "user_id"),
        Index(
            "uq_auth_sessions_previous_refresh_hash",
            "previous_refresh_token_hash",
            unique=True,
            postgresql_where=text("previous_refresh_token_hash IS NOT NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    refresh_family_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    refresh_token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    previous_refresh_token_hash: Mapped[str | None] = mapped_column(String(64))
    previous_rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    security_version: Mapped[int] = mapped_column(Integer, nullable=False)
    assurance_level: Mapped[str] = mapped_column(String(20), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reuse_detected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    mfa_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    mfa_proof_type: Mapped[str | None] = mapped_column(String(24))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )


class AuthenticationAbuseBucket(Base):
    """Expiring HMAC-keyed counters; raw account/network data is never stored."""

    __tablename__ = "authentication_abuse_buckets"
    __table_args__ = (
        UniqueConstraint(
            "scope", "action", "identifier_digest", name="uq_auth_abuse_bucket_identity"
        ),
        CheckConstraint(
            "scope IN ('ACCOUNT', 'NETWORK', 'SESSION', 'CHALLENGE')",
            name="ck_auth_abuse_bucket_scope",
        ),
        CheckConstraint(
            "action IN ('LOGIN', 'RECOVERY', 'REFRESH', 'MFA')",
            name="ck_auth_abuse_bucket_action",
        ),
        CheckConstraint(
            "(action IN ('LOGIN', 'RECOVERY') AND scope IN ('ACCOUNT', 'NETWORK')) "
            "OR (action = 'REFRESH' AND scope IN ('SESSION', 'NETWORK')) "
            "OR (action = 'MFA' AND scope IN ('ACCOUNT', 'NETWORK', 'CHALLENGE'))",
            name="ck_auth_abuse_bucket_scope_action",
        ),
        CheckConstraint(
            "identifier_digest ~ '^[0-9a-f]{64}$'",
            name="ck_auth_abuse_bucket_digest",
        ),
        CheckConstraint("attempt_count >= 1", name="ck_auth_abuse_bucket_attempts"),
        CheckConstraint(
            "window_expires_at > window_started_at", name="ck_auth_abuse_bucket_window"
        ),
        CheckConstraint(
            "blocked_until IS NULL OR (blocked_until > window_started_at "
            "AND blocked_until <= window_expires_at)",
            name="ck_auth_abuse_bucket_blocked_until",
        ),
        CheckConstraint(
            "updated_at >= created_at", name="ck_auth_abuse_bucket_timestamps"
        ),
        Index("ix_auth_abuse_buckets_expiration", "window_expires_at", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    scope: Mapped[str] = mapped_column(String(16), nullable=False)
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    identifier_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    window_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    window_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False)
    blocked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )


class MfaFactor(Base):
    """Encrypted TOTP factor with explicit pending/active/disabled lifecycle."""

    __tablename__ = "mfa_factors"
    __table_args__ = (
        UniqueConstraint("id", "user_id", name="uq_mfa_factors_id_user"),
        CheckConstraint("factor_type IN ('TOTP')", name="ck_mfa_factor_type"),
        CheckConstraint(
            "secret_key_version IS NULL OR secret_key_version > 0",
            name="ck_mfa_secret_key_version",
        ),
        CheckConstraint(
            "(protected_secret IS NULL AND secret_key_version IS NULL) OR "
            "(protected_secret IS NOT NULL AND secret_key_version IS NOT NULL "
            "AND secret_key_version > 0)",
            name="ck_mfa_factor_secret_pair",
        ),
        CheckConstraint(
            "(confirmed_at IS NULL AND disabled_at IS NULL "
            "AND enrollment_expires_at IS NOT NULL "
            "AND protected_secret IS NOT NULL AND secret_key_version IS NOT NULL) "
            "OR (confirmed_at IS NOT NULL AND enrollment_expires_at IS NULL AND "
            "((disabled_at IS NULL AND protected_secret IS NOT NULL "
            "AND secret_key_version IS NOT NULL) OR "
            "(disabled_at IS NOT NULL AND protected_secret IS NULL "
            "AND secret_key_version IS NULL)))",
            name="ck_mfa_factor_lifecycle",
        ),
        CheckConstraint(
            "(enrollment_expires_at IS NULL OR enrollment_expires_at > created_at) "
            "AND (confirmed_at IS NULL OR confirmed_at >= created_at) "
            "AND (disabled_at IS NULL OR disabled_at >= confirmed_at)",
            name="ck_mfa_factor_timestamps",
        ),
        CheckConstraint(
            "last_accepted_timestep IS NULL OR "
            "(last_accepted_timestep >= 0 AND confirmed_at IS NOT NULL)",
            name="ck_mfa_factor_last_timestep",
        ),
        Index("ix_mfa_factors_user_id", "user_id"),
        Index(
            "uq_mfa_factors_active_user",
            "user_id",
            unique=True,
            postgresql_where=text("confirmed_at IS NOT NULL AND disabled_at IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    factor_type: Mapped[str] = mapped_column(String(20), nullable=False)
    protected_secret: Mapped[bytes | None] = mapped_column(LargeBinary)
    secret_key_version: Mapped[int | None] = mapped_column(Integer)
    display_label: Mapped[str | None] = mapped_column(String(80))
    enrollment_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    last_accepted_timestep: Mapped[int | None] = mapped_column(BigInteger)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )


class MfaRecoveryCode(Base):
    """Digest-only, single-use recovery code bound to its owning factor."""

    __tablename__ = "mfa_recovery_codes"
    __table_args__ = (
        UniqueConstraint("id", "user_id", name="uq_mfa_recovery_codes_id_user"),
        ForeignKeyConstraint(
            ["factor_id", "user_id"],
            ["mfa_factors.id", "mfa_factors.user_id"],
            name="fk_mfa_recovery_factor_owner",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "code_hash ~ '^[0-9a-f]{64}$'", name="ck_mfa_recovery_hash"
        ),
        CheckConstraint(
            "used_at IS NULL OR used_at >= created_at",
            name="ck_mfa_recovery_timestamps",
        ),
        CheckConstraint(
            "NOT (used_at IS NOT NULL AND revoked_at IS NOT NULL) "
            "AND (used_at IS NULL OR used_at >= created_at) "
            "AND (revoked_at IS NULL OR revoked_at >= created_at)",
            name="ck_mfa_recovery_terminal",
        ),
        Index("ix_mfa_recovery_codes_user_id", "user_id"),
        Index("ix_mfa_recovery_codes_factor_id", "factor_id", "id"),
        Index(
            "ix_mfa_recovery_codes_usable_factor",
            "factor_id",
            "id",
            postgresql_where=text("used_at IS NULL AND revoked_at IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    factor_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    code_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )


class MfaAuthenticationChallenge(Base):
    """Digest-only bounded MFA challenge; the bearer credential is never stored."""

    __tablename__ = "mfa_authentication_challenges"
    __table_args__ = (
        ForeignKeyConstraint(
            ["factor_id", "user_id"],
            ["mfa_factors.id", "mfa_factors.user_id"],
            name="fk_mfa_challenge_factor_owner",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["recovery_code_id", "user_id"],
            ["mfa_recovery_codes.id", "mfa_recovery_codes.user_id"],
            name="fk_mfa_challenge_recovery_code_owner",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["authentication_session_id", "user_id"],
            ["authentication_sessions.id", "authentication_sessions.user_id"],
            name="fk_mfa_challenge_session_owner",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "purpose IN ('LOGIN', 'STEP_UP', 'BOOTSTRAP', 'RECOVERY')",
            name="ck_mfa_challenge_purpose",
        ),
        CheckConstraint(
            "token_hash ~ '^[0-9a-f]{64}$'", name="ck_mfa_challenge_digest"
        ),
        CheckConstraint(
            "attempt_count >= 0 AND attempt_count <= 5",
            name="ck_mfa_challenge_attempts",
        ),
        CheckConstraint(
            "security_version >= 0",
            name="ck_mfa_challenge_security_version",
        ),
        CheckConstraint(
            "expires_at > created_at "
            "AND expires_at <= created_at + INTERVAL '5 minutes'",
            name="ck_mfa_challenge_expiry",
        ),
        CheckConstraint(
            "NOT (consumed_at IS NOT NULL AND invalidated_at IS NOT NULL) "
            "AND (consumed_at IS NULL OR "
            "(consumed_at >= created_at AND consumed_at <= expires_at)) "
            "AND (invalidated_at IS NULL OR invalidated_at >= created_at)",
            name="ck_mfa_challenge_terminal",
        ),
        CheckConstraint(
            "(purpose = 'STEP_UP' AND authentication_session_id IS NOT NULL) "
            "OR (purpose <> 'STEP_UP' AND authentication_session_id IS NULL)",
            name="ck_mfa_challenge_session_purpose",
        ),
        CheckConstraint(
            "(purpose = 'RECOVERY' AND factor_id IS NOT NULL "
            "AND recovery_code_id IS NOT NULL) OR "
            "(purpose <> 'RECOVERY' AND recovery_code_id IS NULL)",
            name="ck_mfa_challenge_recovery_purpose",
        ),
        Index(
            "ix_mfa_challenges_user_expiration", "user_id", "expires_at", "id"
        ),
        Index(
            "ix_mfa_challenges_session",
            "authentication_session_id",
            "id",
            postgresql_where=text("authentication_session_id IS NOT NULL"),
        ),
        Index(
            "uq_mfa_challenges_live_recovery_user",
            "user_id",
            unique=True,
            postgresql_where=text(
                "purpose = 'RECOVERY' AND consumed_at IS NULL "
                "AND invalidated_at IS NULL"
            ),
        ),
        Index(
            "uq_mfa_challenges_live_recovery_code",
            "recovery_code_id",
            unique=True,
            postgresql_where=text(
                "purpose = 'RECOVERY' AND consumed_at IS NULL "
                "AND invalidated_at IS NULL"
            ),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    factor_id: Mapped[int | None] = mapped_column(BigInteger)
    authentication_session_id: Mapped[str | None] = mapped_column(String(64))
    recovery_code_id: Mapped[int | None] = mapped_column(BigInteger)
    purpose: Mapped[str] = mapped_column(String(24), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    security_version: Mapped[int] = mapped_column(Integer, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    invalidated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )


class AdministratorMfaBootstrapCredential(Base):
    """Digest-only, account-bound administrator initial-MFA credential."""

    __tablename__ = "administrator_mfa_bootstrap_credentials"
    __table_args__ = (
        UniqueConstraint(
            "credential_hash", name="uq_admin_mfa_bootstrap_credential_hash"
        ),
        UniqueConstraint("id", "user_id", name="uq_admin_mfa_bootstrap_id_user"),
        ForeignKeyConstraint(
            ["factor_id", "user_id"],
            ["mfa_factors.id", "mfa_factors.user_id"],
            name="fk_admin_mfa_bootstrap_factor_owner",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["replaced_by_id"],
            ["administrator_mfa_bootstrap_credentials.id"],
            name="fk_admin_mfa_bootstrap_replacement",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "credential_hash ~ '^[0-9a-f]{64}$'",
            name="ck_admin_mfa_bootstrap_digest",
        ),
        CheckConstraint(
            "issued_security_version >= 0",
            name="ck_admin_mfa_bootstrap_security_version",
        ),
        CheckConstraint(
            "attempt_count >= 0 AND attempt_count <= 5",
            name="ck_admin_mfa_bootstrap_attempts",
        ),
        CheckConstraint(
            "expires_at > created_at "
            "AND expires_at <= created_at + INTERVAL '10 minutes'",
            name="ck_admin_mfa_bootstrap_expiry",
        ),
        CheckConstraint(
            "NOT (consumed_at IS NOT NULL AND revoked_at IS NOT NULL) "
            "AND (consumed_at IS NULL OR "
            "(consumed_at >= created_at AND consumed_at <= expires_at)) "
            "AND (revoked_at IS NULL OR revoked_at >= created_at)",
            name="ck_admin_mfa_bootstrap_terminal",
        ),
        CheckConstraint(
            "(revoked_at IS NULL AND revocation_reason IS NULL) OR "
            "(revoked_at IS NOT NULL AND revocation_reason IN "
            "('OPERATOR_REVOKED', 'REPLACED', 'SECURITY_VERSION_CHANGED', "
            "'ACCOUNT_INELIGIBLE', 'ATTEMPTS_EXHAUSTED'))",
            name="ck_admin_mfa_bootstrap_revocation",
        ),
        CheckConstraint(
            "replaced_by_id IS NULL OR "
            "(revoked_at IS NOT NULL AND revocation_reason = 'REPLACED' "
            "AND replaced_by_id <> id)",
            name="ck_admin_mfa_bootstrap_replacement",
        ),
        Index(
            "uq_admin_mfa_bootstrap_live_user",
            "user_id",
            unique=True,
            postgresql_where=text("consumed_at IS NULL AND revoked_at IS NULL"),
        ),
        Index(
            "uq_admin_mfa_bootstrap_factor",
            "factor_id",
            unique=True,
            postgresql_where=text("factor_id IS NOT NULL"),
        ),
        Index(
            "ix_admin_mfa_bootstrap_user_expiration",
            "user_id",
            "expires_at",
            "id",
        ),
        Index(
            "ix_admin_mfa_bootstrap_replacement",
            "replaced_by_id",
            postgresql_where=text("replaced_by_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    factor_id: Mapped[int | None] = mapped_column(BigInteger)
    credential_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    issued_security_version: Mapped[int] = mapped_column(Integer, nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revocation_reason: Mapped[str | None] = mapped_column(String(32))
    replaced_by_id: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )


class VerificationChallenge(Base):
    """Digest-only, purpose-bound challenge owned by the identity migration."""

    __tablename__ = "verification_challenges"
    __table_args__ = (
        ForeignKeyConstraint(
            ["email_identity_id", "user_id"],
            ["email_identities.id", "email_identities.user_id"],
            name="fk_verification_challenge_identity_owner",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "token_hash ~ '^[0-9a-f]{64}$'",
            name="ck_verification_challenge_hash",
        ),
        CheckConstraint(
            "attempt_count >= 0",
            name="ck_verification_challenge_attempts",
        ),
        Index("ix_verification_challenges_user_id", "user_id"),
        Index("ix_verification_challenges_email_id", "email_identity_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    email_identity_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    purpose: Mapped[str] = mapped_column(String(40), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    replaced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )


class VerificationDeliveryIntent(Base):
    """Migration-owned durable delivery state; payload writing begins in B3.3."""

    __tablename__ = "verification_delivery_intents"
    __table_args__ = (
        UniqueConstraint(
            "challenge_id", name="uq_verification_delivery_challenge"
        ),
        CheckConstraint(
            "status IN ('PENDING', 'LEASED', 'RETRY_WAIT', 'SENT', "
            "'FAILED_REVIEW', 'CANCELLED')",
            name="ck_verification_delivery_status",
        ),
        CheckConstraint(
            "attempt_count >= 0",
            name="ck_verification_delivery_attempts",
        ),
        CheckConstraint(
            "(protected_payload IS NULL AND payload_key_version IS NULL) OR "
            "(protected_payload IS NOT NULL AND payload_key_version IS NOT NULL "
            "AND payload_key_version > 0)",
            name="ck_verification_delivery_payload_key",
        ),
        CheckConstraint(
            "lease_generation >= 0",
            name="ck_verification_delivery_lease_generation",
        ),
        CheckConstraint(
            "(status = 'LEASED' AND lease_owner IS NOT NULL "
            "AND btrim(lease_owner) <> '' AND lease_generation > 0 "
            "AND lease_expires_at IS NOT NULL) OR "
            "(status <> 'LEASED' AND lease_owner IS NULL "
            "AND lease_expires_at IS NULL)",
            name="ck_verification_delivery_lease_state",
        ),
        CheckConstraint(
            "(status = 'PENDING' AND attempt_count = 0 "
            "AND lease_generation = 0 AND protected_payload IS NOT NULL "
            "AND payload_key_version > 0 AND next_attempt_at IS NOT NULL "
            "AND sent_at IS NULL) OR "
            "(status = 'LEASED' AND attempt_count > 0 "
            "AND protected_payload IS NOT NULL AND payload_key_version > 0 "
            "AND next_attempt_at IS NULL AND sent_at IS NULL) OR "
            "(status = 'RETRY_WAIT' AND attempt_count > 0 "
            "AND lease_generation > 0 AND protected_payload IS NOT NULL "
            "AND payload_key_version > 0 AND next_attempt_at IS NOT NULL "
            "AND sent_at IS NULL) OR "
            "(status = 'SENT' AND protected_payload IS NULL "
            "AND payload_key_version IS NULL AND next_attempt_at IS NULL "
            "AND sent_at IS NOT NULL) OR "
            "(status IN ('FAILED_REVIEW', 'CANCELLED') "
            "AND protected_payload IS NULL AND payload_key_version IS NULL "
            "AND next_attempt_at IS NULL AND sent_at IS NULL)",
            name="ck_verification_delivery_lifecycle",
        ),
        CheckConstraint(
            "btrim(deduplication_key) <> ''",
            name="ck_verification_delivery_deduplication_key",
        ),
        Index(
            "ix_verification_delivery_status_next",
            "status",
            "next_attempt_at",
        ),
        Index(
            "ix_verification_delivery_claim",
            "status",
            "next_attempt_at",
            "id",
        ),
        Index(
            "ix_verification_delivery_lease_expiry",
            "lease_expires_at",
            "id",
            postgresql_where=text("status = 'LEASED'"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    challenge_id: Mapped[int] = mapped_column(
        ForeignKey("verification_challenges.id", ondelete="CASCADE"),
        nullable=False,
    )
    deduplication_key: Mapped[str] = mapped_column(
        String(100), unique=True, nullable=False
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    lease_owner: Mapped[str | None] = mapped_column(String(100))
    lease_generation: Mapped[int] = mapped_column(
        BigInteger, default=0, nullable=False
    )
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    protected_payload: Mapped[bytes | None] = mapped_column(LargeBinary)
    payload_key_version: Mapped[int | None] = mapped_column(Integer)
    sanitized_failure_class: Mapped[str | None] = mapped_column(String(80))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
        nullable=False,
    )


class SecurityEvent(Base):
    """Redacted security audit record owned by the identity migration."""

    __tablename__ = "security_events"
    __table_args__ = (
        CheckConstraint(
            "outcome IN ('SUCCESS', 'DENIED', 'FAILURE')",
            name="ck_security_event_outcome",
        ),
        Index("ix_security_events_user_created", "user_id", "created_at"),
        Index("ix_security_events_actor_created", "actor_user_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    actor_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    outcome: Mapped[str] = mapped_column(String(20), nullable=False)
    target_type: Mapped[str | None] = mapped_column(String(40))
    target_identifier: Mapped[str | None] = mapped_column(String(100))
    redacted_metadata: Mapped[dict] = mapped_column(
        JSONB, default=dict, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )
