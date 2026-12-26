"""R14 role and skill intelligence catalog foundation.

This is an additive, source-provenance-aware catalog boundary.  It deliberately
does not bundle or silently invent external occupational requirements: official
ESCO/O*NET packages are imported through the validated offline importer after
their version, licence and checksum have been recorded.
"""

from __future__ import annotations

from sqlalchemy import Connection, inspect, text

from app.db.migrations.runner_types import MigrationSafetyError


VERSION = "20261225_01_role_skill_catalog"
DESCRIPTION = "Add canonical occupation and skill catalog import boundary"

_TABLES = (
    "catalog_occupations",
    "catalog_skills",
    "catalog_occupation_aliases",
    "catalog_skill_aliases",
    "catalog_occupation_skills",
    "catalog_import_runs",
)


def preflight(connection: Connection) -> dict[str, int]:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R14 catalog migration requires PostgreSQL")
    tables = set(inspect(connection).get_table_names())
    return {
        "incompatible_schema": int(not {"users", "schema_migrations"} <= tables),
        "existing_r14_catalog_objects": len(tables & set(_TABLES)),
    }


def upgrade(connection: Connection) -> None:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R14 catalog migration requires PostgreSQL")
    assessment = preflight(connection)
    if any(assessment.values()):
        categories = ", ".join(name for name, count in assessment.items() if count)
        raise MigrationSafetyError(f"R14 catalog migration blocked: {categories}")

    statements = (
        """
        CREATE TABLE catalog_occupations (
            id BIGSERIAL PRIMARY KEY,
            occupation_key VARCHAR(180) NOT NULL UNIQUE,
            source_key VARCHAR(32) NOT NULL,
            source_version VARCHAR(64) NOT NULL,
            external_id VARCHAR(160) NOT NULL,
            preferred_label VARCHAR(255) NOT NULL,
            normalized_label VARCHAR(255) NOT NULL,
            category_key VARCHAR(80),
            description TEXT,
            lifecycle_status VARCHAR(16) NOT NULL DEFAULT 'ACTIVE',
            replacement_id BIGINT REFERENCES catalog_occupations(id) ON DELETE RESTRICT,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_r14_occupation_source_identity UNIQUE (source_key, source_version, external_id),
            CONSTRAINT ck_r14_occupation_key CHECK (occupation_key = btrim(occupation_key) AND occupation_key <> ''),
            CONSTRAINT ck_r14_occupation_label CHECK (btrim(preferred_label) <> '' AND preferred_label = btrim(preferred_label)),
            CONSTRAINT ck_r14_occupation_normalized CHECK (normalized_label = lower(btrim(normalized_label)) AND normalized_label <> ''),
            CONSTRAINT ck_r14_occupation_status CHECK (lifecycle_status IN ('ACTIVE', 'DEPRECATED')),
            CONSTRAINT ck_r14_occupation_time CHECK (updated_at >= created_at)
        )
        """,
        """
        CREATE TABLE catalog_skills (
            id BIGSERIAL PRIMARY KEY,
            skill_key VARCHAR(180) NOT NULL UNIQUE,
            source_key VARCHAR(32) NOT NULL,
            source_version VARCHAR(64) NOT NULL,
            external_id VARCHAR(160) NOT NULL,
            preferred_label VARCHAR(255) NOT NULL,
            normalized_label VARCHAR(255) NOT NULL,
            skill_type VARCHAR(24) NOT NULL,
            description TEXT,
            lifecycle_status VARCHAR(16) NOT NULL DEFAULT 'ACTIVE',
            replacement_id BIGINT REFERENCES catalog_skills(id) ON DELETE RESTRICT,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_r14_skill_source_identity UNIQUE (source_key, source_version, external_id),
            CONSTRAINT ck_r14_skill_key CHECK (skill_key = btrim(skill_key) AND skill_key <> ''),
            CONSTRAINT ck_r14_skill_label CHECK (btrim(preferred_label) <> '' AND preferred_label = btrim(preferred_label)),
            CONSTRAINT ck_r14_skill_normalized CHECK (normalized_label = lower(btrim(normalized_label)) AND normalized_label <> ''),
            CONSTRAINT ck_r14_skill_type CHECK (skill_type IN ('TECHNICAL', 'SOFT', 'TRANSFERABLE', 'TOOL', 'KNOWLEDGE', 'DOMAIN', 'OTHER')),
            CONSTRAINT ck_r14_skill_status CHECK (lifecycle_status IN ('ACTIVE', 'DEPRECATED')),
            CONSTRAINT ck_r14_skill_time CHECK (updated_at >= created_at)
        )
        """,
        """
        CREATE TABLE catalog_occupation_aliases (
            id BIGSERIAL PRIMARY KEY,
            occupation_id BIGINT NOT NULL REFERENCES catalog_occupations(id) ON DELETE RESTRICT,
            alias VARCHAR(255) NOT NULL,
            normalized_alias VARCHAR(255) NOT NULL,
            source_key VARCHAR(32) NOT NULL,
            source_version VARCHAR(64) NOT NULL,
            CONSTRAINT uq_r14_occupation_alias_target UNIQUE (occupation_id, normalized_alias),
            CONSTRAINT ck_r14_occupation_alias CHECK (btrim(alias) <> '' AND normalized_alias = lower(btrim(normalized_alias)))
        )
        """,
        """
        CREATE TABLE catalog_skill_aliases (
            id BIGSERIAL PRIMARY KEY,
            skill_id BIGINT NOT NULL REFERENCES catalog_skills(id) ON DELETE RESTRICT,
            alias VARCHAR(255) NOT NULL,
            normalized_alias VARCHAR(255) NOT NULL,
            source_key VARCHAR(32) NOT NULL,
            source_version VARCHAR(64) NOT NULL,
            CONSTRAINT uq_r14_skill_alias_target UNIQUE (skill_id, normalized_alias),
            CONSTRAINT ck_r14_skill_alias CHECK (btrim(alias) <> '' AND normalized_alias = lower(btrim(normalized_alias)))
        )
        """,
        """
        CREATE TABLE catalog_occupation_skills (
            id BIGSERIAL PRIMARY KEY,
            occupation_id BIGINT NOT NULL REFERENCES catalog_occupations(id) ON DELETE RESTRICT,
            skill_id BIGINT NOT NULL REFERENCES catalog_skills(id) ON DELETE RESTRICT,
            relation_type VARCHAR(16) NOT NULL,
            evidence_level VARCHAR(16) NOT NULL DEFAULT 'DIRECT',
            source_key VARCHAR(32) NOT NULL,
            source_version VARCHAR(64) NOT NULL,
            CONSTRAINT uq_r14_occupation_skill UNIQUE (occupation_id, skill_id),
            CONSTRAINT ck_r14_occupation_skill_relation CHECK (relation_type IN ('REQUIRED', 'PREFERRED', 'OPTIONAL')),
            CONSTRAINT ck_r14_occupation_skill_evidence CHECK (evidence_level IN ('DIRECT', 'DERIVED'))
        )
        """,
        """
        CREATE TABLE catalog_import_runs (
            id UUID PRIMARY KEY,
            source_key VARCHAR(32) NOT NULL,
            source_version VARCHAR(64) NOT NULL,
            source_digest CHAR(64) NOT NULL,
            status VARCHAR(16) NOT NULL,
            counts JSONB NOT NULL DEFAULT '{}'::jsonb,
            started_at TIMESTAMPTZ NOT NULL,
            completed_at TIMESTAMPTZ,
            failure_code VARCHAR(64),
            CONSTRAINT uq_r14_catalog_import_identity UNIQUE (source_key, source_version, source_digest),
            CONSTRAINT ck_r14_catalog_import_status CHECK (status IN ('DRY_RUN', 'RUNNING', 'COMPLETED', 'FAILED')),
            CONSTRAINT ck_r14_catalog_import_counts CHECK (jsonb_typeof(counts) = 'object' AND octet_length(counts::text) <= 16384),
            CONSTRAINT ck_r14_catalog_import_time CHECK (completed_at IS NULL OR completed_at >= started_at)
        )
        """,
        "CREATE INDEX ix_r14_occupations_search ON catalog_occupations (normalized_label, lifecycle_status, id)",
        "CREATE INDEX ix_r14_occupations_category ON catalog_occupations (category_key, lifecycle_status, id)",
        "CREATE INDEX ix_r14_skills_search ON catalog_skills (normalized_label, lifecycle_status, id)",
        "CREATE INDEX ix_r14_skills_type ON catalog_skills (skill_type, lifecycle_status, id)",
        "CREATE INDEX ix_r14_occupation_alias_search ON catalog_occupation_aliases (normalized_alias, occupation_id)",
        "CREATE INDEX ix_r14_skill_alias_search ON catalog_skill_aliases (normalized_alias, skill_id)",
        "CREATE INDEX ix_r14_occupation_skills_skill ON catalog_occupation_skills (skill_id, relation_type, occupation_id)",
        "CREATE INDEX ix_r14_import_runs_status ON catalog_import_runs (status, started_at, id)",
    )
    for statement in statements:
        connection.execute(text(statement))


def downgrade(connection: Connection) -> None:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R14 catalog migration requires PostgreSQL")
    tables = set(inspect(connection).get_table_names())
    if not set(_TABLES) <= tables:
        raise MigrationSafetyError("R14 catalog downgrade blocked by incomplete schema")
    counts = [
        int(connection.execute(text(f'SELECT COUNT(*) FROM "{table}"')).scalar_one())
        for table in _TABLES
    ]
    if any(counts):
        raise MigrationSafetyError(
            "R14 catalog downgrade blocked because catalog metadata or import evidence exists"
        )
    for table in reversed(_TABLES):
        connection.execute(text(f'DROP TABLE "{table}"'))
