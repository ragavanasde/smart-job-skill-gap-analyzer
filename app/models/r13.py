"""R13.1 durable task and in-app notification ORM ownership."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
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


class R13TaskIntent(Base):
    __tablename__ = "r13_task_intents"
    __table_args__ = (
        CheckConstraint("task_kind IN ('EMAIL_NOTIFICATION','PRIVACY_EXPORT','RESUME_PURGE','ORGANIZATION_CLOSURE','PAYMENT_RECONCILIATION_REMINDER','DELETE_ACCOUNT')", name="ck_r13_task_kind"),
        CheckConstraint("state IN ('QUEUED','LEASED','RETRY_WAIT','SUCCEEDED','FAILED_REVIEW','RECONCILIATION_REQUIRED','CANCELLED')", name="ck_r13_task_state"),
        CheckConstraint("btrim(handler_key) <> '' AND length(handler_key) <= 80", name="ck_r13_task_handler"),
        CheckConstraint("btrim(deduplication_key) <> '' AND length(deduplication_key) <= 160", name="ck_r13_task_dedup"),
        CheckConstraint("btrim(side_effect_key) <> '' AND length(side_effect_key) <= 180", name="ck_r13_task_effect"),
        CheckConstraint("btrim(aggregate_type) <> '' AND btrim(aggregate_id) <> ''", name="ck_r13_task_aggregate"),
        CheckConstraint("attempt_count >= 0 AND attempt_count <= 10 AND max_attempts BETWEEN 1 AND 10 AND attempt_count <= max_attempts", name="ck_r13_task_attempts"),
        CheckConstraint("(state = 'LEASED' AND lease_owner IS NOT NULL AND lease_expires_at IS NOT NULL) OR (state <> 'LEASED' AND lease_owner IS NULL AND lease_expires_at IS NULL)", name="ck_r13_task_lease"),
        CheckConstraint("payload_digest ~ '^[0-9a-f]{64}$' AND (result_digest IS NULL OR result_digest ~ '^[0-9a-f]{64}$')", name="ck_r13_task_digest").ddl_if(dialect="postgresql"),
        CheckConstraint("(payload_ciphertext IS NULL AND payload_key_version IS NULL) OR (payload_ciphertext IS NOT NULL AND payload_key_version > 0)", name="ck_r13_task_payload_pair"),
        CheckConstraint("NOT (user_id IS NOT NULL AND organization_id IS NOT NULL)", name="ck_r13_task_scope"),
        Index("uq_r13_task_dedup", "task_kind", "deduplication_key", unique=True),
        Index("uq_r13_task_effect", "handler_key", "side_effect_key", unique=True),
        Index("ix_r13_task_claim", "state", "next_attempt_at", "id"),
        Index("ix_r13_task_lease", "lease_expires_at", "state"),
        Index("ix_r13_task_owner", "user_id", "organization_id", "state"),
    )

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    public_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, default=uuid4)
    task_kind: Mapped[str] = mapped_column(String(40), nullable=False)
    handler_key: Mapped[str] = mapped_column(String(80), nullable=False)
    deduplication_key: Mapped[str] = mapped_column(String(160), nullable=False)
    side_effect_key: Mapped[str] = mapped_column(String(180), nullable=False)
    aggregate_type: Mapped[str] = mapped_column(String(40), nullable=False)
    aggregate_id: Mapped[str] = mapped_column(String(120), nullable=False)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    organization_id: Mapped[int | None] = mapped_column(ForeignKey("organizations.id", ondelete="RESTRICT"))
    state: Mapped[str] = mapped_column(String(28), nullable=False, default="QUEUED")
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    lease_generation: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    lease_owner: Mapped[str | None] = mapped_column(String(120))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payload_ciphertext: Mapped[bytes | None] = mapped_column(nullable=True)
    payload_key_version: Mapped[int | None] = mapped_column(Integer)
    payload_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    result_digest: Mapped[str | None] = mapped_column(String(64))
    failure_class: Mapped[str | None] = mapped_column(String(48))
    outcome_code: Mapped[str | None] = mapped_column(String(48))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    terminal_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    subject_access_generation: Mapped[int | None] = mapped_column(BigInteger)


class R13Notification(Base):
    __tablename__ = "r13_notifications"
    __table_args__ = (
        CheckConstraint("notification_kind IN ('SECURITY','ACCOUNT','ORGANIZATION','BILLING','LEARNING','SYSTEM')", name="ck_r13_notification_kind"),
        CheckConstraint("template_code IN ('EMAIL_VERIFICATION_READY','PRIVACY_EXPORT_READY','PRIVACY_REQUEST_COMPLETED','ORGANIZATION_CLOSURE_REVIEW','ORGANIZATION_CLOSURE_COMPLETED','PAYMENT_RECONCILIATION_REQUIRED','RECONCILIATION_REVIEWED','SUBSCRIPTION_STATUS_UPDATED','SECURITY_NOTICE')", name="ck_r13_notification_template"),
        CheckConstraint("jsonb_typeof(parameters) = 'object' AND octet_length(parameters::text) <= 4096", name="ck_r13_notification_parameters").ddl_if(dialect="postgresql"),
        CheckConstraint("state IN ('UNREAD','READ','DISMISSED','EXPIRED')", name="ck_r13_notification_state"),
        Index("uq_r13_notification_source_user", "source_task_id", "user_id", unique=True, postgresql_where=text("source_task_id IS NOT NULL")),
        Index("ix_r13_notification_user_state", "user_id", "state", "created_at"),
        Index("ix_r13_notification_org_state", "organization_id", "state", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    public_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, default=uuid4)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    organization_id: Mapped[int | None] = mapped_column(ForeignKey("organizations.id", ondelete="RESTRICT"))
    notification_kind: Mapped[str] = mapped_column(String(32), nullable=False)
    template_code: Mapped[str] = mapped_column(String(48), nullable=False)
    parameters: Mapped[dict] = mapped_column(_Json, nullable=False, default=dict)
    state: Mapped[str] = mapped_column(String(12), nullable=False, default="UNREAD")
    source_task_id: Mapped[int | None] = mapped_column(ForeignKey("r13_task_intents.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    dismissed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class R13PrivacyRequest(Base):
    __tablename__ = "r13_privacy_requests"
    __table_args__ = (
        CheckConstraint("request_kind IN ('EXPORT','DELETE_ACCOUNT','CLOSE_ORGANIZATION')", name="ck_r13_privacy_kind"),
        CheckConstraint("state IN ('REQUESTED','PROCESSING','COMPLETED','REJECTED','FAILED_REVIEW','CANCELLED')", name="ck_r13_privacy_state"),
        CheckConstraint("((request_kind IN ('EXPORT','DELETE_ACCOUNT') AND subject_user_id IS NOT NULL AND organization_id IS NULL) OR (request_kind = 'CLOSE_ORGANIZATION' AND organization_id IS NOT NULL AND subject_user_id IS NULL))", name="ck_r13_privacy_scope"),
        CheckConstraint("payload_digest ~ '^[0-9a-f]{64}$'", name="ck_r13_privacy_digest").ddl_if(dialect="postgresql"),
        CheckConstraint("idempotency_key = btrim(idempotency_key) AND idempotency_key ~ '^[A-Za-z0-9][A-Za-z0-9._:-]{7,119}$'", name="ck_r13_privacy_key").ddl_if(dialect="postgresql"),
        CheckConstraint("(receipt_digest IS NULL AND receipt_version IS NULL) OR (receipt_digest ~ '^[0-9a-f]{64}$' AND receipt_version >= 1)", name="ck_r13_privacy_receipt").ddl_if(dialect="postgresql"),
        CheckConstraint("state = 'COMPLETED' OR (receipt_digest IS NULL AND receipt_version IS NULL)", name="ck_r13_privacy_completed_receipt").ddl_if(dialect="postgresql"),
        Index("uq_r13_privacy_request_identity", "requested_by_user_id", "request_kind", "idempotency_key", unique=True),
        Index("uq_r13_privacy_active_subject_kind", "subject_user_id", "request_kind", unique=True, postgresql_where=text("subject_user_id IS NOT NULL AND state IN ('REQUESTED','PROCESSING')")),
        Index("uq_r13_privacy_active_org_kind", "organization_id", "request_kind", unique=True, postgresql_where=text("organization_id IS NOT NULL AND state IN ('REQUESTED','PROCESSING')")),
        Index("ix_r13_privacy_user_state", "requested_by_user_id", "state", "updated_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    public_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, default=uuid4)
    subject_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    organization_id: Mapped[int | None] = mapped_column(ForeignKey("organizations.id", ondelete="RESTRICT"))
    request_kind: Mapped[str] = mapped_column(String(24), nullable=False)
    state: Mapped[str] = mapped_column(String(28), nullable=False, default="REQUESTED")
    requested_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(120), nullable=False)
    payload_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    state_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    reason_code: Mapped[str | None] = mapped_column(String(48))
    result_task_id: Mapped[int | None] = mapped_column(ForeignKey("r13_task_intents.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    receipt_digest: Mapped[str | None] = mapped_column(String(64))
    receipt_version: Mapped[int | None] = mapped_column(Integer)


class R13PrivacyRequestEvent(Base):
    __tablename__ = "r13_privacy_request_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["request_id", "subject_user_id"],
            ["r13_privacy_requests.id", "r13_privacy_requests.subject_user_id"],
            name="fk_r13_privacy_event_request_subject",
            ondelete="RESTRICT",
        ),
        CheckConstraint("event_type IN ('REQUESTED','PROCESSING','COMPLETED','REJECTED','FAILED_REVIEW','CANCELLED')", name="ck_r13_privacy_event_kind"),
        CheckConstraint("to_version >= 1 AND (from_version IS NULL OR from_version >= 1)", name="ck_r13_privacy_event_version"),
        Index("uq_r13_privacy_event_version", "request_id", "to_version", unique=True),
        Index("ix_r13_privacy_events_request", "request_id", "to_version"),
    )

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    request_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    subject_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    organization_id: Mapped[int | None] = mapped_column(ForeignKey("organizations.id", ondelete="RESTRICT"))
    requested_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    actor_user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    event_type: Mapped[str] = mapped_column(String(28), nullable=False)
    from_state: Mapped[str | None] = mapped_column(String(28))
    to_state: Mapped[str] = mapped_column(String(28), nullable=False)
    from_version: Mapped[int | None] = mapped_column(Integer)
    to_version: Mapped[int] = mapped_column(Integer, nullable=False)
    reason_code: Mapped[str | None] = mapped_column(String(40))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class R13PrivacySubjectState(Base):
    __tablename__ = "r13_privacy_subject_states"
    __table_args__ = (
        CheckConstraint("state IN ('ACTIVE','DELETION_REQUESTED','DELETION_PROCESSING','DELETED_RESTRICTED','DELETION_FAILED_REVIEW')", name="ck_r13_subject_state"),
        CheckConstraint("state_version >= 1 AND access_generation >= 0", name="ck_r13_subject_version"),
        ForeignKeyConstraint(
            ["current_request_id", "subject_user_id"],
            ["r13_privacy_requests.id", "r13_privacy_requests.subject_user_id"],
            name="fk_r13_subject_current_request",
            ondelete="RESTRICT",
        ),
        Index("uq_r13_subject_request", "current_request_id", "subject_user_id", unique=True, postgresql_where=text("current_request_id IS NOT NULL")),
    )

    subject_user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), primary_key=True)
    state: Mapped[str] = mapped_column(String(28), nullable=False, default="ACTIVE")
    state_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    access_generation: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    current_request_id: Mapped[int | None] = mapped_column(BigInteger)
    requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class R13PrivacyArtifact(Base):
    __tablename__ = "r13_privacy_artifacts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["request_id", "subject_user_id"],
            ["r13_privacy_requests.id", "r13_privacy_requests.subject_user_id"],
            name="fk_r13_artifact_request_subject",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["task_id", "subject_user_id"],
            ["r13_task_intents.id", "r13_task_intents.user_id"],
            name="fk_r13_artifact_task_subject",
            ondelete="RESTRICT",
        ),
        CheckConstraint("format = 'JSON'", name="ck_r13_artifact_format"),
        CheckConstraint("storage_backend IN ('PRIVATE_LOCAL','PRIVATE_S3')", name="ck_r13_artifact_backend"),
        CheckConstraint("state IN ('PENDING_WRITE','READY','CLEANUP_PENDING','CLEANED','FAILED','EXPIRED')", name="ck_r13_artifact_state"),
        CheckConstraint("byte_size BETWEEN 1 AND 10485760", name="ck_r13_artifact_size"),
        CheckConstraint("content_digest ~ '^[0-9a-f]{64}$'", name="ck_r13_artifact_digest").ddl_if(dialect="postgresql"),
        CheckConstraint("btrim(storage_key) <> '' AND length(storage_key) <= 255", name="ck_r13_artifact_key"),
        CheckConstraint("updated_at >= created_at AND expires_at > created_at AND (cleaned_at IS NULL OR cleaned_at >= created_at)", name="ck_r13_artifact_time"),
        Index("uq_r13_artifact_request_version", "request_id", "artifact_version", unique=True),
        Index("uq_r13_artifact_storage_key", "storage_backend", "storage_key", unique=True),
        Index("ix_r13_artifact_subject_state", "subject_user_id", "state", "expires_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    public_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, default=uuid4)
    request_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    subject_user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    task_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    artifact_version: Mapped[int] = mapped_column(Integer, nullable=False)
    format: Mapped[str] = mapped_column(String(12), nullable=False, default="JSON")
    storage_backend: Mapped[str] = mapped_column(String(24), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(255), nullable=False)
    content_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False)
    state: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING_WRITE")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    cleaned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class R13PrivacyDispositionEvent(Base):
    __tablename__ = "r13_privacy_disposition_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["request_id", "subject_user_id"],
            ["r13_privacy_requests.id", "r13_privacy_requests.subject_user_id"],
            name="fk_r13_disposition_request_subject",
            ondelete="RESTRICT",
        ),
        CheckConstraint("component_code IN ('USERS','EMAIL_IDENTITIES','SESSIONS_RECOVERY','RESUMES_OBJECTS','LEARNING_PROGRESS','APPLICATIONS','CREDENTIALS','SUBMISSIONS_DISCLOSURES','SUBSCRIPTIONS_PAYMENTS','SECURITY_EVIDENCE','NOTIFICATIONS_TASKS','PRIVACY_REQUESTS')", name="ck_r13_disposition_component"),
        CheckConstraint("disposition IN ('DELETED','REVOKED','ANONYMIZED','RETAINED_MINIMAL','BLOCKED_REVIEW')", name="ck_r13_disposition_kind"),
        CheckConstraint("event_version >= 1", name="ck_r13_disposition_version"),
        CheckConstraint("evidence_digest IS NULL OR evidence_digest ~ '^[0-9a-f]{64}$'", name="ck_r13_disposition_digest").ddl_if(dialect="postgresql"),
        CheckConstraint("row_count IS NULL OR row_count >= 0", name="ck_r13_disposition_count"),
        Index("uq_r13_disposition_event", "request_id", "event_version", "component_code", unique=True),
        Index("ix_r13_disposition_request", "request_id", "event_version"),
    )

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    request_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    subject_user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    event_version: Mapped[int] = mapped_column(Integer, nullable=False)
    component_code: Mapped[str] = mapped_column(String(48), nullable=False)
    disposition: Mapped[str] = mapped_column(String(24), nullable=False)
    evidence_digest: Mapped[str | None] = mapped_column(String(64))
    row_count: Mapped[int | None] = mapped_column(Integer)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class R13ReconciliationCommand(Base):
    __tablename__ = "r13_reconciliation_commands"
    __table_args__ = (
        CheckConstraint("(user_id IS NOT NULL) <> (organization_id IS NOT NULL)", name="ck_r134_command_owner"),
        CheckConstraint("action_code IN ('ACKNOWLEDGE','MARK_REVIEWED','KEEP_RECONCILIATION_REQUIRED','REJECT_EVIDENCE')", name="ck_r134_command_action"),
        CheckConstraint("expected_processing_state IN ('UNSEEN','PROCESSING','APPLIED','NOOP_STALE','RECONCILIATION_REQUIRED','REJECTED')", name="ck_r134_command_expected_state"),
        CheckConstraint("expected_processing_version >= 1 AND command_version >= 1", name="ck_r134_command_versions"),
        ForeignKeyConstraint(["subscription_id", "user_id"], ["subscriptions.id", "subscriptions.user_id"], name="fk_r134_command_subscription_user", ondelete="RESTRICT"),
        ForeignKeyConstraint(["subscription_id", "organization_id"], ["subscriptions.id", "subscriptions.organization_id"], name="fk_r134_command_subscription_org", ondelete="RESTRICT"),
        ForeignKeyConstraint(["payment_event_id", "subscription_id"], ["payment_events.id", "payment_events.subscription_id"], name="fk_r134_command_event_subscription", ondelete="RESTRICT"),
        UniqueConstraint("id", "payment_event_id", name="uq_r134_command_payment_identity"),
        UniqueConstraint("id", "subscription_id", name="uq_r134_command_subscription_identity"),
        Index("uq_r134_command_actor_key", "actor_user_id", "idempotency_key", unique=True),
        Index("ix_r134_command_state", "command_state", "updated_at", "id"),
        Index("ix_r134_command_payment", "payment_event_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    public_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, default=uuid4)
    actor_user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    organization_id: Mapped[int | None] = mapped_column(ForeignKey("organizations.id", ondelete="RESTRICT"))
    subscription_id: Mapped[int] = mapped_column(ForeignKey("subscriptions.id", ondelete="RESTRICT"), nullable=False)
    payment_event_id: Mapped[int] = mapped_column(ForeignKey("payment_events.id", ondelete="RESTRICT"), nullable=False)
    action_code: Mapped[str] = mapped_column(String(32), nullable=False)
    reason_code: Mapped[str] = mapped_column(String(48), nullable=False)
    expected_processing_state: Mapped[str] = mapped_column(String(28), nullable=False)
    expected_processing_version: Mapped[int] = mapped_column(Integer, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(120), nullable=False)
    payload_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    command_state: Mapped[str] = mapped_column(String(28), nullable=False, default="PENDING")
    command_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class R13ReconciliationEvent(Base):
    __tablename__ = "r13_reconciliation_events"
    __table_args__ = (
        CheckConstraint("event_type IN ('ACKNOWLEDGED','REVIEWED','KEPT_RECONCILIATION_REQUIRED','EVIDENCE_REJECTED')", name="ck_r134_event_type"),
        CheckConstraint("from_processing_version >= 1 AND to_processing_version >= from_processing_version", name="ck_r134_event_versions"),
        ForeignKeyConstraint(["command_id", "payment_event_id"], ["r13_reconciliation_commands.id", "r13_reconciliation_commands.payment_event_id"], name="fk_r134_event_command_payment", ondelete="RESTRICT"),
        ForeignKeyConstraint(["command_id", "subscription_id"], ["r13_reconciliation_commands.id", "r13_reconciliation_commands.subscription_id"], name="fk_r134_event_command_subscription", ondelete="RESTRICT"),
        Index("uq_r134_event_command_version", "command_id", "to_processing_version", unique=True),
        Index("ix_r134_event_payment", "payment_event_id", "occurred_at"),
        Index("ix_r134_event_subscription", "subscription_id", "occurred_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    command_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    payment_event_id: Mapped[int] = mapped_column(ForeignKey("payment_events.id", ondelete="RESTRICT"), nullable=False)
    subscription_id: Mapped[int] = mapped_column(ForeignKey("subscriptions.id", ondelete="RESTRICT"), nullable=False)
    actor_user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    from_processing_state: Mapped[str] = mapped_column(String(28), nullable=False)
    to_processing_state: Mapped[str] = mapped_column(String(28), nullable=False)
    from_processing_version: Mapped[int] = mapped_column(Integer, nullable=False)
    to_processing_version: Mapped[int] = mapped_column(Integer, nullable=False)
    reason_code: Mapped[str] = mapped_column(String(48), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
