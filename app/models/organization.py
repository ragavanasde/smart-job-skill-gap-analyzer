from __future__ import annotations

from datetime import UTC, datetime
from enum import Enum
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
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


class OrganizationLifecycle(str, Enum):
    DRAFT = "DRAFT"
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"
    CLOSED = "CLOSED"


class OrganizationVerificationStatus(str, Enum):
    UNVERIFIED = "UNVERIFIED"
    PENDING = "PENDING"
    VERIFIED = "VERIFIED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
    REVOKED = "REVOKED"


class OrganizationRole(str, Enum):
    OWNER = "OWNER"
    ADMIN = "ADMIN"
    RECRUITER = "RECRUITER"
    VIEWER = "VIEWER"


class OrganizationMembershipStatus(str, Enum):
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"
    REMOVED = "REMOVED"


class Organization(Base):
    __tablename__ = "organizations"
    __table_args__ = (
        CheckConstraint(
            "btrim(legal_name) <> '' AND legal_name = btrim(legal_name) AND "
            "btrim(display_name) <> '' AND display_name = btrim(display_name)",
            name="ck_r91_organizations_names",
        ),
        CheckConstraint(
            "jurisdiction = upper(btrim(jurisdiction)) AND "
            "jurisdiction ~ '^[A-Z]{2}$'",
            name="ck_r91_organizations_jurisdiction",
        ).ddl_if(dialect="postgresql"),
        CheckConstraint(
            "entity_type = upper(btrim(entity_type)) AND "
            "entity_type ~ '^[A-Z][A-Z0-9_]{1,49}$'",
            name="ck_r91_organizations_entity_type",
        ).ddl_if(dialect="postgresql"),
        CheckConstraint(
            "lifecycle_status IN ('DRAFT', 'ACTIVE', 'SUSPENDED', 'CLOSED')",
            name="ck_r91_organizations_lifecycle",
        ),
        CheckConstraint(
            "verification_status IN "
            "('UNVERIFIED', 'PENDING', 'VERIFIED', 'REJECTED', 'EXPIRED', 'REVOKED')",
            name="ck_r91_organizations_verification",
        ),
        CheckConstraint(
            "updated_at >= created_at AND lifecycle_changed_at >= created_at "
            "AND verification_changed_at >= created_at",
            name="ck_r91_organizations_time",
        ),
        UniqueConstraint("public_id", name="uq_organizations_public_id"),
        Index(
            "ix_organizations_lifecycle_verification",
            "lifecycle_status",
            "verification_status",
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    public_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), nullable=False, default=uuid4
    )
    legal_name: Mapped[str] = mapped_column(String(200), nullable=False)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    jurisdiction: Mapped[str] = mapped_column(String(2), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(50), nullable=False)
    lifecycle_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=OrganizationLifecycle.DRAFT.value
    )
    verification_status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=OrganizationVerificationStatus.UNVERIFIED.value,
    )
    created_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    lifecycle_changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    verification_changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )

    legal_identifiers: Mapped[list["OrganizationLegalIdentifier"]] = relationship(
        back_populates="organization", passive_deletes=True
    )
    memberships: Mapped[list["OrganizationMembership"]] = relationship(
        back_populates="organization", passive_deletes=True
    )
    invitations: Mapped[list["OrganizationInvitation"]] = relationship(
        back_populates="organization", passive_deletes=True
    )
    job_drafts: Mapped[list["EmployerJobDraft"]] = relationship(
        back_populates="organization", passive_deletes=True
    )


class OrganizationLegalIdentifier(Base):
    __tablename__ = "organization_legal_identifiers"
    __table_args__ = (
        UniqueConstraint(
            "jurisdiction",
            "identifier_type",
            "normalized_value",
            name="uq_org_legal_identifiers_exact",
        ),
        UniqueConstraint(
            "organization_id", "id", name="uq_org_legal_identifiers_org_id"
        ),
        CheckConstraint(
            "jurisdiction = upper(btrim(jurisdiction)) AND "
            "jurisdiction ~ '^[A-Z]{2}$'",
            name="ck_r91_org_legal_identifiers_jurisdiction",
        ).ddl_if(dialect="postgresql"),
        CheckConstraint(
            "identifier_type = upper(btrim(identifier_type)) AND "
            "identifier_type ~ '^[A-Z][A-Z0-9_]{1,39}$'",
            name="ck_r91_org_legal_identifiers_type",
        ).ddl_if(dialect="postgresql"),
        CheckConstraint(
            "normalized_value = upper(btrim(normalized_value)) AND "
            "normalized_value ~ '^[A-Z0-9][A-Z0-9._/-]{1,99}$'",
            name="ck_r91_org_legal_identifiers_value",
        ).ddl_if(dialect="postgresql"),
        CheckConstraint(
            "btrim(masked_value) <> '' AND masked_value = btrim(masked_value)",
            name="ck_r91_org_legal_identifiers_masked",
        ),
        Index("ix_org_legal_identifiers_org", "organization_id"),
        Index(
            "uq_org_legal_identifiers_primary",
            "organization_id",
            unique=True,
            postgresql_where=text("is_primary IS TRUE"),
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    jurisdiction: Mapped[str] = mapped_column(String(2), nullable=False)
    identifier_type: Mapped[str] = mapped_column(String(40), nullable=False)
    normalized_value: Mapped[str] = mapped_column(String(100), nullable=False)
    masked_value: Mapped[str] = mapped_column(String(100), nullable=False)
    is_primary: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    created_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )

    organization: Mapped[Organization] = relationship(
        back_populates="legal_identifiers"
    )


class OrganizationMembership(Base):
    __tablename__ = "organization_memberships"
    __table_args__ = (
        UniqueConstraint(
            "organization_id", "user_id", name="uq_org_memberships_org_user"
        ),
        UniqueConstraint(
            "organization_id", "id", name="uq_org_memberships_org_id"
        ),
        UniqueConstraint(
            "organization_id",
            "id",
            "user_id",
            name="uq_org_memberships_org_id_user",
        ),
        CheckConstraint(
            "role IN ('OWNER', 'ADMIN', 'RECRUITER', 'VIEWER')",
            name="ck_r91_org_memberships_role",
        ),
        CheckConstraint(
            "status IN ('ACTIVE', 'SUSPENDED', 'REMOVED')",
            name="ck_r91_org_memberships_status",
        ),
        CheckConstraint(
            "(status = 'ACTIVE' AND suspended_at IS NULL AND removed_at IS NULL) OR "
            "(status = 'SUSPENDED' AND suspended_at IS NOT NULL AND removed_at IS NULL) OR "
            "(status = 'REMOVED' AND removed_at IS NOT NULL)",
            name="ck_r91_org_memberships_lifecycle",
        ),
        CheckConstraint(
            "updated_at >= created_at AND joined_at >= created_at AND "
            "(suspended_at IS NULL OR suspended_at >= joined_at) AND "
            "(removed_at IS NULL OR removed_at >= joined_at)",
            name="ck_r91_org_memberships_time",
        ),
        Index("ix_org_memberships_user_status", "user_id", "status"),
        Index("ix_org_memberships_org_role_status", "organization_id", "role", "status"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=OrganizationMembershipStatus.ACTIVE.value
    )
    created_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    suspended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    organization: Mapped[Organization] = relationship(back_populates="memberships")


class OrganizationInvitation(Base):
    __tablename__ = "organization_invitations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "accepted_membership_id", "accepted_by_user_id"],
            [
                "organization_memberships.organization_id",
                "organization_memberships.id",
                "organization_memberships.user_id",
            ],
            name="fk_org_invitations_accepted_membership",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("token_digest", name="uq_org_invitations_token_digest"),
        CheckConstraint(
            "normalized_email = lower(btrim(normalized_email)) AND "
            "position('@' in normalized_email) > 1",
            name="ck_r91_org_invitations_email",
        ),
        CheckConstraint(
            "role IN ('ADMIN', 'RECRUITER', 'VIEWER')",
            name="ck_r91_org_invitations_role",
        ),
        CheckConstraint(
            "token_digest ~ '^[0-9a-f]{64}$'",
            name="ck_r91_org_invitations_digest",
        ).ddl_if(dialect="postgresql"),
        CheckConstraint(
            "expires_at > created_at AND "
            "((accepted_at IS NULL AND accepted_by_user_id IS NULL AND "
            "accepted_membership_id IS NULL) OR "
            "(accepted_at IS NOT NULL AND accepted_by_user_id IS NOT NULL AND "
            "accepted_membership_id IS NOT NULL AND accepted_at >= created_at AND "
            "accepted_at <= expires_at)) AND "
            "NOT (accepted_at IS NOT NULL AND revoked_at IS NOT NULL) AND "
            "(revoked_at IS NULL OR revoked_at >= created_at)",
            name="ck_r91_org_invitations_lifecycle",
        ),
        Index("ix_org_invitations_org_expires", "organization_id", "expires_at"),
        Index(
            "uq_org_invitations_live_email",
            "organization_id",
            "normalized_email",
            unique=True,
            postgresql_where=text("accepted_at IS NULL AND revoked_at IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    normalized_email: Mapped[str] = mapped_column(String(254), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    token_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    invited_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    accepted_by_user_id: Mapped[int | None] = mapped_column(Integer)
    accepted_membership_id: Mapped[int | None] = mapped_column(BigInteger)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    organization: Mapped[Organization] = relationship(back_populates="invitations")


class OrganizationVerificationEvent(Base):
    __tablename__ = "organization_verification_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "legal_identifier_id"],
            [
                "organization_legal_identifiers.organization_id",
                "organization_legal_identifiers.id",
            ],
            name="fk_org_verification_events_identifier",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "event_type IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'EXPIRED', 'REVOKED')",
            name="ck_r91_org_verification_events_type",
        ),
        CheckConstraint(
            "from_status IN "
            "('UNVERIFIED', 'PENDING', 'VERIFIED', 'REJECTED', 'EXPIRED', 'REVOKED') "
            "AND to_status IN "
            "('UNVERIFIED', 'PENDING', 'VERIFIED', 'REJECTED', 'EXPIRED', 'REVOKED') "
            "AND from_status <> to_status",
            name="ck_r91_org_verification_events_transition",
        ),
        CheckConstraint(
            "source_type IN ('MANUAL', 'PROVIDER', 'SYSTEM')",
            name="ck_r91_org_verification_events_source",
        ),
        CheckConstraint(
            "reason_code IS NULL OR (btrim(reason_code) <> '' AND reason_code = btrim(reason_code))",
            name="ck_r91_org_verification_events_reason",
        ),
        CheckConstraint(
            "jsonb_typeof(redacted_metadata) = 'object' AND "
            "octet_length(redacted_metadata::text) <= 8192",
            name="ck_r91_org_verification_events_metadata",
        ).ddl_if(dialect="postgresql"),
        Index("ix_org_verification_events_org_time", "organization_id", "occurred_at"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    legal_identifier_id: Mapped[int | None] = mapped_column(BigInteger)
    actor_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    event_type: Mapped[str] = mapped_column(String(20), nullable=False)
    from_status: Mapped[str] = mapped_column(String(20), nullable=False)
    to_status: Mapped[str] = mapped_column(String(20), nullable=False)
    source_type: Mapped[str] = mapped_column(String(20), nullable=False)
    reason_code: Mapped[str | None] = mapped_column(String(80))
    redacted_metadata: Mapped[dict] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False, default=dict
    )
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class OrganizationAuditEvent(Base):
    __tablename__ = "organization_audit_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "subject_membership_id", "subject_user_id"],
            [
                "organization_memberships.organization_id",
                "organization_memberships.id",
                "organization_memberships.user_id",
            ],
            name="fk_org_audit_events_subject_membership",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "btrim(event_type) <> '' AND event_type = btrim(event_type)",
            name="ck_r91_org_audit_events_type",
        ),
        CheckConstraint(
            "outcome IN ('SUCCESS', 'DENIED', 'FAILURE')",
            name="ck_r91_org_audit_events_outcome",
        ),
        CheckConstraint(
            "(subject_membership_id IS NULL AND subject_user_id IS NULL) OR "
            "(subject_membership_id IS NOT NULL AND subject_user_id IS NOT NULL)",
            name="ck_r91_org_audit_events_subject",
        ),
        CheckConstraint(
            "jsonb_typeof(redacted_metadata) = 'object' AND "
            "octet_length(redacted_metadata::text) <= 8192",
            name="ck_r91_org_audit_events_metadata",
        ).ddl_if(dialect="postgresql"),
        Index("ix_org_audit_events_org_time", "organization_id", "occurred_at"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True
    )
    organization_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False
    )
    actor_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    subject_membership_id: Mapped[int | None] = mapped_column(BigInteger)
    subject_user_id: Mapped[int | None] = mapped_column(Integer)
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    outcome: Mapped[str] = mapped_column(String(20), nullable=False)
    redacted_metadata: Mapped[dict] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False, default=dict
    )
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
