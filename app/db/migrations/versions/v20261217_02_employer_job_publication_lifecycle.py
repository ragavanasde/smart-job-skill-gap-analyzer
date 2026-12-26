"""Add verified employer publication identity and immutable lifecycle evidence."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Connection, inspect, text

from app.db.migrations.runner_types import MigrationSafetyError


VERSION = "20261217_02_employer_job_publication_lifecycle"
DESCRIPTION = "Add employer job publication and lifecycle evidence"

_TABLES = (
    "employer_job_publications",
    "employer_job_publication_events",
    "employer_job_publication_idempotency",
)
_REVISION_KEY = "uq_r102_draft_revisions_tenant_draft_id"
_PUBLICATION_FUNCTION = "enforce_employer_job_publication_update"
_IMMUTABLE_FUNCTION = "enforce_employer_job_publication_evidence_immutable"
_SOURCE_KEY = "employer_portal"


def _assessment() -> dict[str, int]:
    return {
        "incompatible_schema": 0,
        "existing_r102_objects": 0,
        "conflicting_r102_routines": 0,
        "conflicting_source_definition": 0,
    }


def _required_schema(connection: Connection) -> bool:
    inspector = inspect(connection)
    tables = set(inspector.get_table_names())
    required = {
        "users",
        "jobs",
        "job_sources",
        "job_source_records",
        "job_versions",
        "organizations",
        "organization_memberships",
        "organization_audit_events",
        "employer_job_drafts",
        "employer_job_draft_revisions",
    }
    if not required <= tables:
        return False
    revision_columns = {
        column["name"]
        for column in inspector.get_columns("employer_job_draft_revisions")
    }
    organization_columns = {
        column["name"] for column in inspector.get_columns("organizations")
    }
    return {
        "id",
        "organization_id",
        "draft_id",
        "version_number",
        "content_hash",
    } <= revision_columns and {
        "id",
        "lifecycle_status",
        "verification_status",
        "verification_changed_at",
    } <= organization_columns


def _routine_count(connection: Connection) -> int:
    return int(
        connection.execute(
            text(
                "SELECT COUNT(*) FROM pg_proc procedure "
                "JOIN pg_namespace namespace ON namespace.oid = procedure.pronamespace "
                "WHERE namespace.nspname = current_schema() "
                "AND procedure.proname IN (:publication_function, :immutable_function)"
            ),
            {
                "publication_function": _PUBLICATION_FUNCTION,
                "immutable_function": _IMMUTABLE_FUNCTION,
            },
        ).scalar_one()
    )


def _source_conflicts(connection: Connection) -> int:
    return int(
        connection.execute(
            text(
                "SELECT COUNT(*) FROM job_sources WHERE source_key = :source_key "
                "AND NOT (display_name = 'Employer Portal' "
                "AND adapter_kind = 'first_party_employer' "
                "AND allowed_host = 'internal.invalid' "
                "AND attribution_url IS NULL "
                "AND authorization_status = 'FIRST_PARTY' "
                "AND enabled IS TRUE)"
            ),
            {"source_key": _SOURCE_KEY},
        ).scalar_one()
    )


def preflight(connection: Connection) -> dict[str, int]:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R10.2 employer publication migration requires PostgreSQL")
    result = _assessment()
    if not _required_schema(connection):
        result["incompatible_schema"] = 1
        return result
    inspector = inspect(connection)
    tables = set(inspector.get_table_names())
    existing_constraint = any(
        item["name"] == _REVISION_KEY
        for item in inspector.get_unique_constraints("employer_job_draft_revisions")
    )
    result["existing_r102_objects"] = len(tables & set(_TABLES)) + int(
        existing_constraint
    )
    result["conflicting_r102_routines"] = _routine_count(connection)
    result["conflicting_source_definition"] = _source_conflicts(connection)
    return result


def _lock_and_assert_clean(connection: Connection) -> None:
    connection.execute(
        text(
            "LOCK TABLE organizations, employer_job_drafts, "
            "employer_job_draft_revisions, jobs, job_sources, "
            "job_source_records IN SHARE ROW EXCLUSIVE MODE"
        )
    )
    assessment = preflight(connection)
    if any(assessment.values()):
        categories = ", ".join(key for key, value in assessment.items() if value)
        raise MigrationSafetyError(
            f"R10.2 employer publication migration blocked after lock: {categories}"
        )


def upgrade(connection: Connection) -> None:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R10.2 employer publication migration requires PostgreSQL")
    _lock_and_assert_clean(connection)
    connection.execute(
        text(
            "ALTER TABLE employer_job_draft_revisions "
            f"ADD CONSTRAINT {_REVISION_KEY} UNIQUE (organization_id, draft_id, id)"
        )
    )
    statements = (
        """
        CREATE TABLE employer_job_publications (
            id BIGSERIAL PRIMARY KEY,
            public_id UUID NOT NULL,
            organization_id BIGINT NOT NULL,
            draft_id BIGINT NOT NULL,
            job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE RESTRICT,
            current_revision_id BIGINT NOT NULL,
            lifecycle_status VARCHAR(32) NOT NULL,
            state_version INTEGER NOT NULL,
            eligibility_verified_at TIMESTAMP WITH TIME ZONE NOT NULL,
            created_by_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            updated_by_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            published_at TIMESTAMP WITH TIME ZONE NOT NULL,
            closed_at TIMESTAMP WITH TIME ZONE,
            eligibility_withheld_at TIMESTAMP WITH TIME ZONE,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT fk_r102_publications_draft FOREIGN KEY
                (organization_id, draft_id)
                REFERENCES employer_job_drafts (organization_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_r102_publications_revision FOREIGN KEY
                (organization_id, draft_id, current_revision_id)
                REFERENCES employer_job_draft_revisions
                    (organization_id, draft_id, id) ON DELETE RESTRICT,
            CONSTRAINT uq_r102_publications_public_id UNIQUE (public_id),
            CONSTRAINT uq_r102_publications_job UNIQUE (job_id),
            CONSTRAINT uq_r102_publications_org_draft UNIQUE (organization_id, draft_id),
            CONSTRAINT uq_r102_publications_org_id UNIQUE (organization_id, id),
            CONSTRAINT uq_r102_publications_event_identity UNIQUE
                (organization_id, id, draft_id, job_id),
            CONSTRAINT ck_r102_publications_status CHECK
                (lifecycle_status IN ('PUBLISHED', 'CLOSED', 'ELIGIBILITY_WITHHELD')),
            CONSTRAINT ck_r102_publications_version CHECK (state_version >= 1),
            CONSTRAINT ck_r102_publications_time CHECK
                (updated_at >= created_at AND published_at >= created_at AND
                 eligibility_verified_at <= updated_at AND
                 (closed_at IS NULL OR closed_at >= published_at) AND
                 (eligibility_withheld_at IS NULL OR
                    eligibility_withheld_at >= published_at)),
            CONSTRAINT ck_r102_publications_state_time CHECK
                ((lifecycle_status = 'PUBLISHED' AND closed_at IS NULL AND
                    eligibility_withheld_at IS NULL) OR
                 (lifecycle_status = 'CLOSED' AND closed_at IS NOT NULL AND
                    eligibility_withheld_at IS NULL) OR
                 (lifecycle_status = 'ELIGIBILITY_WITHHELD' AND closed_at IS NULL AND
                    eligibility_withheld_at IS NOT NULL))
        )
        """,
        """
        CREATE TABLE employer_job_publication_events (
            id BIGSERIAL PRIMARY KEY,
            organization_id BIGINT NOT NULL,
            publication_id BIGINT NOT NULL,
            draft_id BIGINT NOT NULL,
            job_id INTEGER NOT NULL,
            revision_id BIGINT NOT NULL,
            actor_user_id INTEGER REFERENCES users(id) ON DELETE RESTRICT,
            event_type VARCHAR(32) NOT NULL,
            from_status VARCHAR(32),
            to_status VARCHAR(32) NOT NULL,
            from_version INTEGER,
            to_version INTEGER NOT NULL,
            reason_code VARCHAR(80),
            payload_hash VARCHAR(64) NOT NULL,
            occurred_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT fk_r102_events_publication FOREIGN KEY
                (organization_id, publication_id, draft_id, job_id)
                REFERENCES employer_job_publications
                    (organization_id, id, draft_id, job_id)
                ON DELETE RESTRICT,
            CONSTRAINT fk_r102_events_revision FOREIGN KEY
                (organization_id, draft_id, revision_id)
                REFERENCES employer_job_draft_revisions
                    (organization_id, draft_id, id) ON DELETE RESTRICT,
            CONSTRAINT fk_r102_events_job FOREIGN KEY (job_id)
                REFERENCES jobs(id) ON DELETE RESTRICT,
            CONSTRAINT uq_r102_events_version UNIQUE (publication_id, to_version),
            CONSTRAINT ck_r102_events_type CHECK
                (event_type IN ('PUBLISHED', 'CONTENT_UPDATED', 'CLOSED',
                    'ELIGIBILITY_WITHHELD', 'REACTIVATED')),
            CONSTRAINT ck_r102_events_status CHECK
                (to_status IN ('PUBLISHED', 'CLOSED', 'ELIGIBILITY_WITHHELD') AND
                 (from_status IS NULL OR from_status IN
                    ('PUBLISHED', 'CLOSED', 'ELIGIBILITY_WITHHELD'))),
            CONSTRAINT ck_r102_events_version CHECK
                ((from_version IS NULL AND to_version = 1 AND
                    from_status IS NULL AND event_type = 'PUBLISHED') OR
                 (from_version IS NOT NULL AND from_version >= 1 AND
                    to_version = from_version + 1 AND from_status IS NOT NULL)),
            CONSTRAINT ck_r102_events_reason CHECK
                (reason_code IS NULL OR
                 (reason_code = btrim(reason_code) AND
                  reason_code ~ '^[A-Z][A-Z0-9_]{1,79}$')),
            CONSTRAINT ck_r102_events_hash CHECK
                (payload_hash ~ '^[0-9a-f]{64}$')
        )
        """,
        """
        CREATE TABLE employer_job_publication_idempotency (
            id BIGSERIAL PRIMARY KEY,
            organization_id BIGINT NOT NULL,
            actor_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            operation VARCHAR(20) NOT NULL,
            idempotency_key VARCHAR(100) NOT NULL,
            payload_hash VARCHAR(64) NOT NULL,
            publication_id BIGINT NOT NULL,
            result_state_version INTEGER NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT fk_r102_idempotency_publication FOREIGN KEY
                (organization_id, publication_id)
                REFERENCES employer_job_publications (organization_id, id)
                ON DELETE RESTRICT,
            CONSTRAINT uq_r102_idempotency_key UNIQUE
                (organization_id, actor_user_id, operation, idempotency_key),
            CONSTRAINT ck_r102_idempotency_operation CHECK
                (operation IN ('PUBLISH', 'CONTENT_UPDATE', 'CLOSE', 'REACTIVATE')),
            CONSTRAINT ck_r102_idempotency_key CHECK
                (idempotency_key = btrim(idempotency_key) AND
                 idempotency_key ~ '^[A-Za-z0-9][A-Za-z0-9._:-]{7,99}$'),
            CONSTRAINT ck_r102_idempotency_hash CHECK
                (payload_hash ~ '^[0-9a-f]{64}$'),
            CONSTRAINT ck_r102_idempotency_version CHECK
                (result_state_version >= 1)
        )
        """,
    )
    for statement in statements:
        connection.execute(text(statement))
    for statement in (
        "CREATE INDEX ix_r102_publications_org_status "
        "ON employer_job_publications (organization_id, lifecycle_status, id)",
        "CREATE INDEX ix_r102_publication_events_time "
        "ON employer_job_publication_events (publication_id, occurred_at)",
        "CREATE INDEX ix_r102_publication_idempotency_publication "
        "ON employer_job_publication_idempotency (publication_id, created_at)",
    ):
        connection.execute(text(statement))

    connection.execute(
        text(
            f"""
            CREATE FUNCTION {_PUBLICATION_FUNCTION}() RETURNS trigger
            LANGUAGE plpgsql AS $$
            BEGIN
                IF TG_OP = 'DELETE' THEN
                    RAISE EXCEPTION 'employer job publication identity must be preserved'
                        USING ERRCODE = '55000';
                END IF;
                IF NEW.id IS DISTINCT FROM OLD.id
                   OR NEW.public_id IS DISTINCT FROM OLD.public_id
                   OR NEW.organization_id IS DISTINCT FROM OLD.organization_id
                   OR NEW.draft_id IS DISTINCT FROM OLD.draft_id
                   OR NEW.job_id IS DISTINCT FROM OLD.job_id
                   OR NEW.created_by_user_id IS DISTINCT FROM OLD.created_by_user_id
                   OR NEW.published_at IS DISTINCT FROM OLD.published_at
                   OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
                    RAISE EXCEPTION 'employer job publication identity is immutable'
                        USING ERRCODE = '55000';
                END IF;
                IF NEW.state_version <> OLD.state_version + 1
                   OR NEW.updated_at <= OLD.updated_at THEN
                    RAISE EXCEPTION 'employer job publication update must advance version and time'
                        USING ERRCODE = '40001';
                END IF;
                IF NOT (
                    (OLD.lifecycle_status = 'PUBLISHED' AND
                        NEW.lifecycle_status IN
                            ('PUBLISHED', 'CLOSED', 'ELIGIBILITY_WITHHELD')) OR
                    (OLD.lifecycle_status = 'CLOSED' AND
                        NEW.lifecycle_status = 'PUBLISHED') OR
                    (OLD.lifecycle_status = 'ELIGIBILITY_WITHHELD' AND
                        NEW.lifecycle_status IN ('PUBLISHED', 'CLOSED'))
                ) THEN
                    RAISE EXCEPTION 'invalid employer job publication transition'
                        USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            END;
            $$
            """
        )
    )
    connection.execute(
        text(
            f"""
            CREATE FUNCTION {_IMMUTABLE_FUNCTION}() RETURNS trigger
            LANGUAGE plpgsql AS $$
            BEGIN
                RAISE EXCEPTION 'employer job publication evidence is immutable'
                    USING ERRCODE = '55000';
            END;
            $$
            """
        )
    )
    connection.execute(
        text(
            "CREATE TRIGGER trg_employer_job_publications_preserve "
            "BEFORE UPDATE OR DELETE ON employer_job_publications FOR EACH ROW "
            f"EXECUTE FUNCTION {_PUBLICATION_FUNCTION}()"
        )
    )
    for table_name in (
        "employer_job_publication_events",
        "employer_job_publication_idempotency",
    ):
        connection.execute(
            text(
                f"CREATE TRIGGER trg_{table_name}_immutable "
                f"BEFORE UPDATE OR DELETE ON {table_name} FOR EACH ROW "
                f"EXECUTE FUNCTION {_IMMUTABLE_FUNCTION}()"
            )
        )
    now = datetime.now(UTC)
    connection.execute(
        text(
            "INSERT INTO job_sources "
            "(source_key, display_name, adapter_kind, allowed_host, attribution_url, "
            "authorization_status, enabled, created_at, updated_at) "
            "SELECT :source_key, 'Employer Portal', 'first_party_employer', "
            "'internal.invalid', NULL, 'FIRST_PARTY', TRUE, :now, :now "
            "WHERE NOT EXISTS "
            "(SELECT 1 FROM job_sources WHERE source_key = :source_key)"
        ),
        {"source_key": _SOURCE_KEY, "now": now},
    )


def downgrade(connection: Connection) -> None:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R10.2 employer publication migration requires PostgreSQL")
    inspector = inspect(connection)
    tables = set(inspector.get_table_names())
    if not set(_TABLES) <= tables:
        raise MigrationSafetyError("R10.2 downgrade blocked by incomplete publication schema")
    connection.execute(
        text(
            "LOCK TABLE employer_job_publications, employer_job_publication_events, "
            "employer_job_publication_idempotency, job_sources, job_source_records "
            "IN SHARE ROW EXCLUSIVE MODE"
        )
    )
    populated = sum(
        int(connection.execute(text(f'SELECT COUNT(*) FROM "{table_name}"')).scalar_one())
        for table_name in _TABLES
    )
    source_records = int(
        connection.execute(
            text(
                "SELECT COUNT(*) FROM job_source_records record "
                "JOIN job_sources source ON source.id = record.source_id "
                "WHERE source.source_key = :source_key"
            ),
            {"source_key": _SOURCE_KEY},
        ).scalar_one()
    )
    if populated or source_records:
        raise MigrationSafetyError(
            "R10.2 downgrade blocked because employer publication evidence exists"
        )
    connection.execute(text("DROP TABLE employer_job_publication_idempotency"))
    connection.execute(text("DROP TABLE employer_job_publication_events"))
    connection.execute(text("DROP TABLE employer_job_publications"))
    connection.execute(
        text(
            "ALTER TABLE employer_job_draft_revisions "
            f"DROP CONSTRAINT {_REVISION_KEY}"
        )
    )
    connection.execute(text(f"DROP FUNCTION {_IMMUTABLE_FUNCTION}()"))
    connection.execute(text(f"DROP FUNCTION {_PUBLICATION_FUNCTION}()"))
    connection.execute(
        text("DELETE FROM job_sources WHERE source_key = :source_key"),
        {"source_key": _SOURCE_KEY},
    )
