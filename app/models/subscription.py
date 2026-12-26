"""R12.1 server-owned subscription and payment evidence models.

These models intentionally expose no payment-provider mutation behavior.  They
mirror the migration-18 constraints so later services cannot accidentally
invent a second billing identity or entitlement store.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    String,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


_Json = JSON().with_variant(JSONB, "postgresql")


class SubscriptionPlan(Base):
    __tablename__ = "subscription_plans"
    __table_args__ = (
        UniqueConstraint("public_id", name="uq_subscription_plans_public_id"),
        UniqueConstraint("audience", "tier", "interval", "currency", "version", name="uq_r121_plan_identity"),
        UniqueConstraint("id", "audience", name="uq_r121_plan_id_audience"),
        CheckConstraint("audience IN ('CANDIDATE', 'EMPLOYER')", name="ck_r121_plan_audience"),
        CheckConstraint("tier IN ('FREE', 'PREMIUM')", name="ck_r121_plan_tier"),
        CheckConstraint('"interval" IN (\'MONTH\', \'YEAR\')', name="ck_r121_plan_interval"),
        CheckConstraint("currency = 'INR'", name="ck_r121_plan_currency"),
        CheckConstraint("amount_minor >= 0", name="ck_r121_plan_amount"),
        CheckConstraint("tier <> 'FREE' OR amount_minor = 0", name="ck_r121_plan_free_price"),
        CheckConstraint("version >= 1", name="ck_r121_plan_version"),
        CheckConstraint("jsonb_typeof(feature_keys) = 'array' AND jsonb_array_length(feature_keys) BETWEEN 1 AND 40", name="ck_r121_plan_features").ddl_if(dialect="postgresql"),
        CheckConstraint("updated_at >= created_at AND (effective_until IS NULL OR effective_until > effective_from)", name="ck_r121_plan_time"),
        Index("ix_r121_plan_active_audience", "audience", "active", "version"),
    )

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    public_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, default=uuid4)
    audience: Mapped[str] = mapped_column(String(12), nullable=False)
    tier: Mapped[str] = mapped_column(String(12), nullable=False)
    interval: Mapped[str] = mapped_column(String(10), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    feature_keys: Mapped[list[str]] = mapped_column(_Json, nullable=False, default=list)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    effective_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    effective_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Subscription(Base):
    __tablename__ = "subscriptions"
    __table_args__ = (
        UniqueConstraint("public_id", name="uq_subscriptions_public_id"),
        UniqueConstraint("id", "user_id", name="uq_r121_subscription_id_user"),
        UniqueConstraint("id", "organization_id", name="uq_r121_subscription_id_org"),
        ForeignKeyConstraint(["plan_id", "audience"], ["subscription_plans.id", "subscription_plans.audience"], name="fk_r121_subscription_plan_audience", ondelete="RESTRICT"),
        CheckConstraint("audience IN ('CANDIDATE', 'EMPLOYER')", name="ck_r121_subscription_audience"),
        CheckConstraint("(audience = 'CANDIDATE' AND user_id IS NOT NULL AND organization_id IS NULL) OR (audience = 'EMPLOYER' AND organization_id IS NOT NULL AND user_id IS NULL)", name="ck_r121_subscription_owner"),
        CheckConstraint("status IN ('PENDING','ACTIVE','PAST_DUE','CANCEL_AT_PERIOD_END','EXPIRED','REVOKED','RECONCILIATION_REQUIRED')", name="ck_r121_subscription_status"),
        CheckConstraint('"interval" IN (\'MONTH\',\'YEAR\') AND plan_version >= 1 AND currency = \'INR\' AND amount_minor >= 0', name="ck_r121_subscription_snapshot"),
        CheckConstraint("(period_start IS NULL AND period_end IS NULL) OR (period_start IS NOT NULL AND period_end IS NOT NULL AND period_end > period_start)", name="ck_r121_subscription_period"),
        CheckConstraint("updated_at >= created_at", name="ck_r121_subscription_time"),
        Index("uq_r121_subscription_current_user", "user_id", unique=True, postgresql_where=text("user_id IS NOT NULL AND status IN ('PENDING','ACTIVE','PAST_DUE','CANCEL_AT_PERIOD_END','RECONCILIATION_REQUIRED')")),
        Index("uq_r121_subscription_current_org", "organization_id", unique=True, postgresql_where=text("organization_id IS NOT NULL AND status IN ('PENDING','ACTIVE','PAST_DUE','CANCEL_AT_PERIOD_END','RECONCILIATION_REQUIRED')")),
        Index("uq_r121_subscription_provider_subscription", "provider_key", "provider_subscription_id", unique=True, postgresql_where=text("provider_key IS NOT NULL AND provider_subscription_id IS NOT NULL")),
        Index("uq_r121_subscription_provider_checkout", "provider_key", "provider_checkout_id", unique=True, postgresql_where=text("provider_key IS NOT NULL AND provider_checkout_id IS NOT NULL")),
    )

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    public_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, default=uuid4)
    audience: Mapped[str] = mapped_column(String(12), nullable=False)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    organization_id: Mapped[int | None] = mapped_column(ForeignKey("organizations.id", ondelete="RESTRICT"))
    plan_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    plan_version: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    interval: Mapped[str] = mapped_column(String(10), nullable=False)
    status: Mapped[str] = mapped_column(String(28), nullable=False, default="PENDING")
    provider_key: Mapped[str | None] = mapped_column(String(40))
    provider_subscription_id: Mapped[str | None] = mapped_column(String(180))
    provider_checkout_id: Mapped[str | None] = mapped_column(String(180))
    period_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_at_period_end: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    state_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class PaymentEvent(Base):
    __tablename__ = "payment_events"
    __table_args__ = (
        UniqueConstraint("provider_key", "provider_event_id", name="uq_r121_payment_event"),
        CheckConstraint("event_kind IN ('CHECKOUT_CREATED','AUTHORIZED','CAPTURED','FAILED','REVERSED','REFUND_PARTIAL','REFUND_FULL','CHARGEBACK_PENDING','CHARGEBACK_CONFIRMED')", name="ck_r121_payment_event_kind"),
        CheckConstraint("payload_digest ~ '^[0-9a-f]{64}$'", name="ck_r121_payment_event_digest").ddl_if(dialect="postgresql"),
        CheckConstraint("amount_minor IS NULL OR amount_minor >= 0", name="ck_r121_payment_event_amount"),
        CheckConstraint("provider_revision IS NULL OR provider_revision >= 0", name="ck_r121_payment_event_revision"),
        CheckConstraint("currency IS NULL OR currency = 'INR'", name="ck_r121_payment_event_currency"),
        CheckConstraint("verification_state IN ('VERIFIED','REJECTED','CONFLICT')", name="ck_r121_payment_event_state"),
        Index("uq_r121_payment_checkout_identity", "provider_key", "provider_checkout_id", unique=True, postgresql_where=text("provider_checkout_id IS NOT NULL")),
        Index("uq_r121_payment_payment_identity", "provider_key", "provider_payment_id", unique=True, postgresql_where=text("provider_payment_id IS NOT NULL")),
        Index("uq_r121_payment_subscription_identity", "provider_key", "provider_subscription_id", unique=True, postgresql_where=text("provider_subscription_id IS NOT NULL")),
        Index("ix_r121_payment_events_subscription", "subscription_id", "received_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    provider_key: Mapped[str] = mapped_column(String(40), nullable=False)
    provider_event_id: Mapped[str] = mapped_column(String(180), nullable=False)
    provider_checkout_id: Mapped[str | None] = mapped_column(String(180))
    provider_payment_id: Mapped[str | None] = mapped_column(String(180))
    provider_subscription_id: Mapped[str | None] = mapped_column(String(180))
    subscription_id: Mapped[int | None] = mapped_column(ForeignKey("subscriptions.id", ondelete="RESTRICT"))
    event_kind: Mapped[str] = mapped_column(String(28), nullable=False)
    payload_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    causal_parent_event_id: Mapped[int | None] = mapped_column(ForeignKey("payment_events.id", ondelete="RESTRICT"))
    provider_revision: Mapped[int | None] = mapped_column(BigInteger)
    amount_minor: Mapped[int | None] = mapped_column(BigInteger)
    currency: Mapped[str | None] = mapped_column(String(3))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    verification_state: Mapped[str] = mapped_column(String(16), nullable=False)


class PaymentEventProcessing(Base):
    __tablename__ = "payment_event_processing"
    __table_args__ = (
        CheckConstraint("state IN ('UNSEEN','PROCESSING','APPLIED','NOOP_STALE','RECONCILIATION_REQUIRED','REJECTED')", name="ck_r121_processing_state"),
        CheckConstraint("attempt_count >= 0", name="ck_r121_processing_attempts"),
        CheckConstraint("applied_state_version IS NULL OR applied_state_version >= 1", name="ck_r121_processing_version"),
        CheckConstraint("state_version >= 1", name="ck_r13_processing_state_version"),
        CheckConstraint("updated_at >= created_at", name="ck_r121_processing_time"),
    )

    payment_event_id: Mapped[int] = mapped_column(ForeignKey("payment_events.id", ondelete="RESTRICT"), primary_key=True)
    state: Mapped[str] = mapped_column(String(28), nullable=False, default="UNSEEN")
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error_code: Mapped[str | None] = mapped_column(String(80))
    applied_state_version: Mapped[int | None] = mapped_column(Integer)
    state_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class PaymentReconciliation(Base):
    __tablename__ = "payment_reconciliation"
    __table_args__ = (
        UniqueConstraint("provider_key", "provider_payment_id", name="uq_r121_reconciliation_payment"),
        UniqueConstraint("payment_event_id", name="uq_r121_reconciliation_event"),
        CheckConstraint("captured_minor >= 0 AND refunded_minor >= 0 AND reversed_minor >= 0 AND refunded_minor + reversed_minor <= captured_minor", name="ck_r121_reconciliation_amounts"),
        CheckConstraint("currency = 'INR'", name="ck_r121_reconciliation_currency"),
        CheckConstraint("payment_state IN ('CAPTURED','PARTIALLY_REFUNDED','REFUNDED','REVERSED','CHARGEBACK_PENDING','CHARGEBACK_CONFIRMED','RECONCILIATION_REQUIRED')", name="ck_r121_reconciliation_state"),
        CheckConstraint("last_causal_sequence >= 0", name="ck_r121_reconciliation_sequence"),
        CheckConstraint("updated_at >= created_at", name="ck_r121_reconciliation_time"),
    )

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    payment_event_id: Mapped[int] = mapped_column(ForeignKey("payment_events.id", ondelete="RESTRICT"), nullable=False)
    provider_key: Mapped[str] = mapped_column(String(40), nullable=False)
    provider_payment_id: Mapped[str] = mapped_column(String(180), nullable=False)
    captured_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    refunded_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    reversed_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    payment_state: Mapped[str] = mapped_column(String(28), nullable=False)
    last_causal_sequence: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class SubscriptionCommand(Base):
    __tablename__ = "subscription_commands"
    __table_args__ = (
        CheckConstraint("(user_id IS NOT NULL AND organization_id IS NULL) OR (user_id IS NULL AND organization_id IS NOT NULL)", name="ck_r121_command_owner"),
        CheckConstraint("operation IN ('CHECKOUT','CANCEL','RESUME','REFUND')", name="ck_r121_command_operation"),
        CheckConstraint("idempotency_key = btrim(idempotency_key) AND idempotency_key ~ '^[A-Za-z0-9][A-Za-z0-9._:-]{7,119}$'", name="ck_r121_command_key").ddl_if(dialect="postgresql"),
        CheckConstraint("payload_hash ~ '^[0-9a-f]{64}$'", name="ck_r121_command_hash").ddl_if(dialect="postgresql"),
        CheckConstraint("command_state IN ('CREATED','PROVIDER_REQUESTED','SUCCEEDED','FAILED','UNKNOWN')", name="ck_r121_command_state"),
        CheckConstraint("result_state_version IS NULL OR result_state_version >= 1", name="ck_r121_command_result"),
        ForeignKeyConstraint(["subscription_id", "user_id"], ["subscriptions.id", "subscriptions.user_id"], name="fk_r121_command_candidate_subscription", ondelete="RESTRICT"),
        ForeignKeyConstraint(["subscription_id", "organization_id"], ["subscriptions.id", "subscriptions.organization_id"], name="fk_r121_command_employer_subscription", ondelete="RESTRICT"),
        Index("uq_r121_command_user_key", "user_id", "actor_user_id", "operation", "idempotency_key", unique=True, postgresql_where=text("user_id IS NOT NULL")),
        Index("uq_r121_command_org_key", "organization_id", "actor_user_id", "operation", "idempotency_key", unique=True, postgresql_where=text("organization_id IS NOT NULL")),
    )

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    public_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, default=uuid4)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    organization_id: Mapped[int | None] = mapped_column(ForeignKey("organizations.id", ondelete="RESTRICT"))
    actor_user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    operation: Mapped[str] = mapped_column(String(16), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(120), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    subscription_id: Mapped[int | None] = mapped_column(ForeignKey("subscriptions.id", ondelete="RESTRICT"))
    provider_reference: Mapped[str | None] = mapped_column(String(180))
    command_state: Mapped[str] = mapped_column(String(24), nullable=False, default="CREATED")
    result_state_version: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
