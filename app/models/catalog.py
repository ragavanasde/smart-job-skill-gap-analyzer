"""Canonical role and skill catalog ORM ownership for the R14 catalog boundary."""

from datetime import UTC, datetime
from enum import Enum
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


class CatalogLifecycle(str, Enum):
    ACTIVE = "ACTIVE"
    DEPRECATED = "DEPRECATED"


class CatalogSkillType(str, Enum):
    TECHNICAL = "TECHNICAL"
    SOFT = "SOFT"
    TRANSFERABLE = "TRANSFERABLE"
    TOOL = "TOOL"
    KNOWLEDGE = "KNOWLEDGE"
    DOMAIN = "DOMAIN"
    OTHER = "OTHER"


class CatalogRelationType(str, Enum):
    REQUIRED = "REQUIRED"
    PREFERRED = "PREFERRED"
    OPTIONAL = "OPTIONAL"


class CatalogEvidenceLevel(str, Enum):
    DIRECT = "DIRECT"
    DERIVED = "DERIVED"


class CatalogImportStatus(str, Enum):
    DRY_RUN = "DRY_RUN"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class CatalogOccupation(Base):
    __tablename__ = "catalog_occupations"
    __table_args__ = (
        UniqueConstraint("source_key", "source_version", "external_id", name="uq_r14_occupation_source_identity"),
        Index("ix_r14_occupations_search", "normalized_label", "lifecycle_status", "id"),
        Index("ix_r14_occupations_category", "category_key", "lifecycle_status", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    occupation_key: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)
    source_key: Mapped[str] = mapped_column(String(32), nullable=False)
    source_version: Mapped[str] = mapped_column(String(64), nullable=False)
    external_id: Mapped[str] = mapped_column(String(160), nullable=False)
    preferred_label: Mapped[str] = mapped_column(String(255), nullable=False)
    normalized_label: Mapped[str] = mapped_column(String(255), nullable=False)
    category_key: Mapped[str | None] = mapped_column(String(80))
    description: Mapped[str | None] = mapped_column(Text)
    lifecycle_status: Mapped[str] = mapped_column(String(16), nullable=False, default=CatalogLifecycle.ACTIVE.value)
    replacement_id: Mapped[int | None] = mapped_column(ForeignKey("catalog_occupations.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC))
    aliases: Mapped[list["CatalogOccupationAlias"]] = relationship(back_populates="occupation", passive_deletes=True)
    skill_links: Mapped[list["CatalogOccupationSkill"]] = relationship(back_populates="occupation", passive_deletes=True)


class CatalogSkill(Base):
    __tablename__ = "catalog_skills"
    __table_args__ = (
        UniqueConstraint("source_key", "source_version", "external_id", name="uq_r14_skill_source_identity"),
        Index("ix_r14_skills_search", "normalized_label", "lifecycle_status", "id"),
        Index("ix_r14_skills_type", "skill_type", "lifecycle_status", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    skill_key: Mapped[str] = mapped_column(String(180), unique=True, nullable=False)
    source_key: Mapped[str] = mapped_column(String(32), nullable=False)
    source_version: Mapped[str] = mapped_column(String(64), nullable=False)
    external_id: Mapped[str] = mapped_column(String(160), nullable=False)
    preferred_label: Mapped[str] = mapped_column(String(255), nullable=False)
    normalized_label: Mapped[str] = mapped_column(String(255), nullable=False)
    skill_type: Mapped[str] = mapped_column(String(24), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    lifecycle_status: Mapped[str] = mapped_column(String(16), nullable=False, default=CatalogLifecycle.ACTIVE.value)
    replacement_id: Mapped[int | None] = mapped_column(ForeignKey("catalog_skills.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC), onupdate=lambda: datetime.now(UTC))
    aliases: Mapped[list["CatalogSkillAlias"]] = relationship(back_populates="skill", passive_deletes=True)
    occupation_links: Mapped[list["CatalogOccupationSkill"]] = relationship(back_populates="skill", passive_deletes=True)


class CatalogOccupationAlias(Base):
    __tablename__ = "catalog_occupation_aliases"
    __table_args__ = (
        UniqueConstraint("occupation_id", "normalized_alias", name="uq_r14_occupation_alias_target"),
        Index("ix_r14_occupation_alias_search", "normalized_alias", "occupation_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    occupation_id: Mapped[int] = mapped_column(ForeignKey("catalog_occupations.id", ondelete="RESTRICT"), nullable=False)
    alias: Mapped[str] = mapped_column(String(255), nullable=False)
    normalized_alias: Mapped[str] = mapped_column(String(255), nullable=False)
    source_key: Mapped[str] = mapped_column(String(32), nullable=False)
    source_version: Mapped[str] = mapped_column(String(64), nullable=False)
    occupation: Mapped[CatalogOccupation] = relationship(back_populates="aliases")


class CatalogSkillAlias(Base):
    __tablename__ = "catalog_skill_aliases"
    __table_args__ = (
        UniqueConstraint("skill_id", "normalized_alias", name="uq_r14_skill_alias_target"),
        Index("ix_r14_skill_alias_search", "normalized_alias", "skill_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    skill_id: Mapped[int] = mapped_column(ForeignKey("catalog_skills.id", ondelete="RESTRICT"), nullable=False)
    alias: Mapped[str] = mapped_column(String(255), nullable=False)
    normalized_alias: Mapped[str] = mapped_column(String(255), nullable=False)
    source_key: Mapped[str] = mapped_column(String(32), nullable=False)
    source_version: Mapped[str] = mapped_column(String(64), nullable=False)
    skill: Mapped[CatalogSkill] = relationship(back_populates="aliases")


class CatalogOccupationSkill(Base):
    __tablename__ = "catalog_occupation_skills"
    __table_args__ = (
        UniqueConstraint("occupation_id", "skill_id", name="uq_r14_occupation_skill"),
        Index("ix_r14_occupation_skills_skill", "skill_id", "relation_type", "occupation_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    occupation_id: Mapped[int] = mapped_column(ForeignKey("catalog_occupations.id", ondelete="RESTRICT"), nullable=False)
    skill_id: Mapped[int] = mapped_column(ForeignKey("catalog_skills.id", ondelete="RESTRICT"), nullable=False)
    relation_type: Mapped[str] = mapped_column(String(16), nullable=False)
    evidence_level: Mapped[str] = mapped_column(String(16), nullable=False, default=CatalogEvidenceLevel.DIRECT.value)
    source_key: Mapped[str] = mapped_column(String(32), nullable=False)
    source_version: Mapped[str] = mapped_column(String(64), nullable=False)
    occupation: Mapped[CatalogOccupation] = relationship(back_populates="skill_links")
    skill: Mapped[CatalogSkill] = relationship(back_populates="occupation_links")


class CatalogImportRun(Base):
    __tablename__ = "catalog_import_runs"
    __table_args__ = (Index("ix_r14_import_runs_status", "status", "started_at", "id"),)

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    source_key: Mapped[str] = mapped_column(String(32), nullable=False)
    source_version: Mapped[str] = mapped_column(String(64), nullable=False)
    source_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    counts: Mapped[dict] = mapped_column(JSON().with_variant(JSONB, "postgresql"), nullable=False, default=dict)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failure_code: Mapped[str | None] = mapped_column(String(64))
