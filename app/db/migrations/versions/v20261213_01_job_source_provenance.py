"""Add source-scoped job identity and immutable provenance history."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime

from sqlalchemy import Connection, inspect, text

from app.db.migrations.runner_types import MigrationSafetyError


VERSION = "20261213_01_job_source_provenance"
DESCRIPTION = "Add source-scoped job identity and immutable version history"

_TABLES = (
    "job_sources",
    "job_ingestion_runs",
    "job_source_records",
    "job_versions",
)
_LEGACY_UNIQUE = "jobs_greenhouse_job_id_key"
_LEGACY_INDEX = "ix_jobs_greenhouse_job_id"
_IMMUTABLE_FUNCTION = "enforce_job_versions_immutable"


def _assessment() -> dict[str, int]:
    return {
        "incompatible_schema": 0,
        "existing_r8_objects": 0,
        "ambiguous_external_identities": 0,
        "invalid_legacy_rows": 0,
    }


def _required_schema(connection: Connection) -> bool:
    inspector = inspect(connection)
    tables = set(inspector.get_table_names())
    if not {"jobs", "job_applications", "user_targets"} <= tables:
        return False
    columns = {item["name"] for item in inspector.get_columns("jobs")}
    return {
        "id",
        "greenhouse_job_id",
        "title",
        "company",
        "location",
        "department",
        "employment_type",
        "description",
        "url",
        "status",
        "inactive_at",
        "created_at",
    } <= columns


def _legacy_unique_name(connection: Connection) -> str | None:
    matches = [
        item
        for item in inspect(connection).get_unique_constraints("jobs")
        if item.get("column_names") == ["greenhouse_job_id"]
    ]
    if len(matches) != 1 or not matches[0].get("name"):
        return None
    return str(matches[0]["name"])


def preflight(connection: Connection) -> dict[str, int]:
    """Reject ambiguous legacy identities without changing any row."""
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R8.1 provenance migration requires PostgreSQL")
    result = _assessment()
    if not _required_schema(connection):
        result["incompatible_schema"] = 1
        return result

    inspector = inspect(connection)
    existing = set(inspector.get_table_names()) & set(_TABLES)
    result["existing_r8_objects"] = len(existing)
    result["incompatible_schema"] = int(_legacy_unique_name(connection) is None)
    result["ambiguous_external_identities"] = int(
        connection.execute(
            text(
                "SELECT COUNT(*) FROM ("
                "SELECT btrim(greenhouse_job_id) FROM jobs "
                "GROUP BY btrim(greenhouse_job_id) HAVING COUNT(*) > 1"
                ") collisions"
            )
        ).scalar_one()
    )
    result["invalid_legacy_rows"] = int(
        connection.execute(
            text(
                "SELECT COUNT(*) FROM jobs WHERE greenhouse_job_id IS NULL "
                "OR btrim(greenhouse_job_id) = '' "
                "OR greenhouse_job_id <> btrim(greenhouse_job_id) "
                "OR title IS NULL OR btrim(title) = '' "
                "OR company IS NULL OR btrim(company) = '' "
                "OR location IS NULL OR btrim(location) = '' "
                "OR description IS NULL OR url IS NULL OR created_at IS NULL"
            )
        ).scalar_one()
    )
    return result


def _snapshot(row: dict[str, object]) -> dict[str, object]:
    inactive_at = row.get("inactive_at")
    return {
        "title": row["title"],
        "company": row["company"],
        "location": row["location"],
        "department": row.get("department"),
        "employment_type": row.get("employment_type"),
        "description": row["description"],
        "url": row["url"],
        "status": row["status"],
        "inactive_at": inactive_at.isoformat() if hasattr(inactive_at, "isoformat") else None,
    }


def _snapshot_payload(row: dict[str, object]) -> tuple[str, str]:
    payload = json.dumps(
        _snapshot(row), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return payload, hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _lock_and_assert_clean(connection: Connection) -> None:
    connection.execute(text("LOCK TABLE jobs IN SHARE ROW EXCLUSIVE MODE"))
    assessment = preflight(connection)
    if any(assessment.values()):
        categories = ", ".join(key for key, value in assessment.items() if value)
        raise MigrationSafetyError(
            f"R8.1 provenance migration blocked after lock: {categories}"
        )


def upgrade(connection: Connection) -> None:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R8.1 provenance migration requires PostgreSQL")
    _lock_and_assert_clean(connection)

    statements = (
        """
        CREATE TABLE job_sources (
            id SERIAL PRIMARY KEY,
            source_key VARCHAR(100) NOT NULL,
            display_name VARCHAR(150) NOT NULL,
            adapter_kind VARCHAR(50) NOT NULL,
            allowed_host VARCHAR(255) NOT NULL,
            attribution_url VARCHAR(500),
            authorization_status VARCHAR(30) NOT NULL,
            enabled BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT uq_job_sources_key UNIQUE (source_key),
            CONSTRAINT ck_r81_job_sources_key CHECK (
                source_key = lower(btrim(source_key)) AND
                source_key ~ '^[a-z0-9][a-z0-9_-]{1,99}$'
            ),
            CONSTRAINT ck_r81_job_sources_text CHECK (
                btrim(display_name) <> '' AND btrim(adapter_kind) <> '' AND
                btrim(allowed_host) <> '' AND btrim(authorization_status) <> ''
            ),
            CONSTRAINT ck_r81_job_sources_time CHECK (updated_at >= created_at)
        )
        """,
        """
        CREATE TABLE job_ingestion_runs (
            id BIGSERIAL PRIMARY KEY,
            source_id INTEGER NOT NULL REFERENCES job_sources(id) ON DELETE RESTRICT,
            scope_key VARCHAR(255) NOT NULL,
            status VARCHAR(20) NOT NULL,
            is_complete BOOLEAN NOT NULL DEFAULT FALSE,
            started_at TIMESTAMP WITH TIME ZONE NOT NULL,
            completed_at TIMESTAMP WITH TIME ZONE,
            observed_count INTEGER NOT NULL DEFAULT 0,
            created_count INTEGER NOT NULL DEFAULT 0,
            updated_count INTEGER NOT NULL DEFAULT 0,
            CONSTRAINT ck_r81_job_runs_scope CHECK (btrim(scope_key) <> ''),
            CONSTRAINT ck_r81_job_runs_status CHECK (
                status IN ('RUNNING', 'COMPLETED', 'FAILED')
            ),
            CONSTRAINT ck_r81_job_runs_lifecycle CHECK (
                (status = 'RUNNING' AND completed_at IS NULL AND is_complete IS FALSE) OR
                (status = 'COMPLETED' AND completed_at IS NOT NULL) OR
                (status = 'FAILED' AND completed_at IS NOT NULL AND is_complete IS FALSE)
            ),
            CONSTRAINT ck_r81_job_runs_time CHECK (
                completed_at IS NULL OR completed_at >= started_at
            ),
            CONSTRAINT ck_r81_job_runs_counts CHECK (
                observed_count >= 0 AND created_count >= 0 AND updated_count >= 0
            )
        )
        """,
        """
        CREATE TABLE job_source_records (
            id BIGSERIAL PRIMARY KEY,
            source_id INTEGER NOT NULL REFERENCES job_sources(id) ON DELETE RESTRICT,
            external_job_id VARCHAR(255) NOT NULL,
            job_id INTEGER REFERENCES jobs(id) ON DELETE SET NULL,
            canonical_url VARCHAR(500),
            payload_hash VARCHAR(64) NOT NULL,
            source_status VARCHAR(20) NOT NULL,
            source_posted_at TIMESTAMP WITH TIME ZONE,
            source_updated_at TIMESTAMP WITH TIME ZONE,
            first_seen_at TIMESTAMP WITH TIME ZONE NOT NULL,
            last_seen_at TIMESTAMP WITH TIME ZONE NOT NULL,
            removed_at TIMESTAMP WITH TIME ZONE,
            is_legacy_backfill BOOLEAN NOT NULL DEFAULT FALSE,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT uq_job_source_records_identity UNIQUE (source_id, external_job_id),
            CONSTRAINT ck_r81_job_source_records_external_id CHECK (
                btrim(external_job_id) <> '' AND external_job_id = btrim(external_job_id)
            ),
            CONSTRAINT ck_r81_job_source_records_hash CHECK (
                payload_hash ~ '^[0-9a-f]{64}$'
            ),
            CONSTRAINT ck_r81_job_source_records_status CHECK (
                source_status IN ('ACTIVE', 'INACTIVE', 'CLOSED', 'EXPIRED', 'REMOVED')
            ),
            CONSTRAINT ck_r81_job_source_records_time CHECK (
                last_seen_at >= first_seen_at AND updated_at >= created_at AND
                (source_updated_at IS NULL OR source_posted_at IS NULL OR
                 source_updated_at >= source_posted_at) AND
                (removed_at IS NULL OR removed_at >= first_seen_at)
            )
        )
        """,
        """
        CREATE TABLE job_versions (
            id BIGSERIAL PRIMARY KEY,
            job_id INTEGER NOT NULL,
            source_record_id BIGINT NOT NULL REFERENCES job_source_records(id) ON DELETE RESTRICT,
            version_number INTEGER NOT NULL,
            content_hash VARCHAR(64) NOT NULL,
            snapshot JSONB NOT NULL,
            observed_at TIMESTAMP WITH TIME ZONE NOT NULL,
            is_legacy_backfill BOOLEAN NOT NULL DEFAULT FALSE,
            CONSTRAINT uq_job_versions_number UNIQUE (source_record_id, version_number),
            CONSTRAINT uq_job_versions_content UNIQUE (source_record_id, content_hash),
            CONSTRAINT ck_r81_job_versions_number CHECK (version_number >= 1),
            CONSTRAINT ck_r81_job_versions_hash CHECK (
                content_hash ~ '^[0-9a-f]{64}$'
            ),
            CONSTRAINT ck_r81_job_versions_snapshot CHECK (
                jsonb_typeof(snapshot) = 'object'
            )
        )
        """,
    )
    for statement in statements:
        connection.execute(text(statement))

    now = datetime.now(UTC)
    source_id = int(
        connection.execute(
            text(
                "INSERT INTO job_sources "
                "(source_key, display_name, adapter_kind, allowed_host, "
                "attribution_url, authorization_status, enabled, created_at, updated_at) "
                "VALUES ('greenhouse', 'Greenhouse Job Board', 'greenhouse', "
                "'boards-api.greenhouse.io', 'https://www.greenhouse.com/', "
                "'LEGACY_APPROVED', TRUE, :now, :now) RETURNING id"
            ),
            {"now": now},
        ).scalar_one()
    )

    rows = connection.execute(
        text(
            "SELECT id, greenhouse_job_id, title, company, location, department, "
            "employment_type, description, url, status, inactive_at, created_at "
            "FROM jobs ORDER BY id"
        )
    ).mappings()
    for result in rows:
        row = dict(result)
        payload, content_hash = _snapshot_payload(row)
        observed_at = row["created_at"]
        canonical_url = str(row["url"]).strip() or None
        record_id = int(
            connection.execute(
                text(
                    "INSERT INTO job_source_records "
                    "(source_id, external_job_id, job_id, canonical_url, payload_hash, "
                    "source_status, first_seen_at, last_seen_at, is_legacy_backfill, "
                    "created_at, updated_at) VALUES "
                    "(:source_id, :external_id, :job_id, :canonical_url, :payload_hash, "
                    ":source_status, :observed_at, :observed_at, TRUE, "
                    ":observed_at, :observed_at) RETURNING id"
                ),
                {
                    "source_id": source_id,
                    "external_id": row["greenhouse_job_id"],
                    "job_id": row["id"],
                    "canonical_url": canonical_url,
                    "payload_hash": content_hash,
                    "source_status": row["status"],
                    "observed_at": observed_at,
                },
            ).scalar_one()
        )
        connection.execute(
            text(
                "INSERT INTO job_versions "
                "(job_id, source_record_id, version_number, content_hash, snapshot, "
                "observed_at, is_legacy_backfill) VALUES "
                "(:job_id, :record_id, 1, :content_hash, CAST(:snapshot AS jsonb), "
                ":observed_at, TRUE)"
            ),
            {
                "job_id": row["id"],
                "record_id": record_id,
                "content_hash": content_hash,
                "snapshot": payload,
                "observed_at": observed_at,
            },
        )

    unique_name = _legacy_unique_name(connection)
    if unique_name is None:
        raise MigrationSafetyError("R8.1 legacy job identity constraint disappeared")
    quoted = connection.dialect.identifier_preparer.quote(unique_name)
    connection.execute(text(f"ALTER TABLE jobs DROP CONSTRAINT {quoted}"))
    connection.execute(text(f"CREATE INDEX {_LEGACY_INDEX} ON jobs (greenhouse_job_id)"))
    index_statements = (
        "CREATE INDEX ix_job_sources_enabled ON job_sources (enabled, source_key)",
        "CREATE INDEX ix_job_runs_source_started ON job_ingestion_runs (source_id, started_at DESC)",
        "CREATE INDEX ix_job_source_records_job ON job_source_records (job_id)",
        "CREATE INDEX ix_job_source_records_source_seen ON job_source_records (source_id, last_seen_at DESC)",
        "CREATE INDEX ix_job_versions_job_observed ON job_versions (job_id, observed_at DESC)",
        "CREATE INDEX ix_job_versions_record_observed ON job_versions (source_record_id, observed_at DESC)",
    )
    for statement in index_statements:
        connection.execute(text(statement))

    connection.execute(
        text(
            f"""
            CREATE FUNCTION {_IMMUTABLE_FUNCTION}() RETURNS trigger
            LANGUAGE plpgsql AS $$
            BEGIN
                RAISE EXCEPTION 'job_versions rows are immutable'
                    USING ERRCODE = '55000';
            END;
            $$
            """
        )
    )
    connection.execute(
        text(
            "CREATE TRIGGER trg_job_versions_immutable "
            "BEFORE UPDATE OR DELETE ON job_versions FOR EACH ROW "
            f"EXECUTE FUNCTION {_IMMUTABLE_FUNCTION}()"
        )
    )


def downgrade(connection: Connection) -> None:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R8.1 provenance migration requires PostgreSQL")
    tables = set(inspect(connection).get_table_names())
    if not set(_TABLES) <= tables:
        raise MigrationSafetyError("R8.1 downgrade blocked by incomplete provenance schema")
    connection.execute(text("LOCK TABLE jobs IN SHARE ROW EXCLUSIVE MODE"))
    unsafe = int(
        connection.execute(
            text(
                "SELECT "
                "(SELECT COUNT(*) FROM job_ingestion_runs) + "
                "(SELECT COUNT(*) FROM job_sources WHERE source_key <> 'greenhouse') + "
                "(SELECT COUNT(*) FROM job_source_records WHERE NOT is_legacy_backfill "
                "OR job_id IS NULL OR last_seen_at <> first_seen_at "
                "OR updated_at <> created_at) + "
                "(SELECT COUNT(*) FROM job_versions WHERE NOT is_legacy_backfill) + "
                "(SELECT abs((SELECT COUNT(*) FROM jobs) - "
                "(SELECT COUNT(*) FROM job_source_records))) + "
                "(SELECT abs((SELECT COUNT(*) FROM job_source_records) - "
                "(SELECT COUNT(*) FROM job_versions))) + "
                "(SELECT COUNT(*) FROM (SELECT greenhouse_job_id FROM jobs "
                "GROUP BY greenhouse_job_id HAVING COUNT(*) > 1) duplicates)"
            )
        ).scalar_one()
    )
    if unsafe:
        raise MigrationSafetyError(
            "R8.1 downgrade blocked because provenance or version history would be lost"
        )

    connection.execute(text(f"DROP INDEX {_LEGACY_INDEX}"))
    connection.execute(
        text(
            f"ALTER TABLE jobs ADD CONSTRAINT {_LEGACY_UNIQUE} "
            "UNIQUE (greenhouse_job_id)"
        )
    )
    connection.execute(text("DROP TABLE job_versions"))
    connection.execute(text("DROP TABLE job_source_records"))
    connection.execute(text("DROP TABLE job_ingestion_runs"))
    connection.execute(text("DROP TABLE job_sources"))
    connection.execute(text(f"DROP FUNCTION {_IMMUTABLE_FUNCTION}()"))
