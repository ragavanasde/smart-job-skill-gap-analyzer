"""Add tenant-owned employer job drafts and immutable revision evidence."""

from __future__ import annotations

from sqlalchemy import Connection, inspect, text

from app.db.migrations.runner_types import MigrationSafetyError


VERSION = "20261217_01_employer_job_drafts"
DESCRIPTION = "Add organization-owned job drafts and immutable revisions"

_TABLES = (
    "employer_job_drafts",
    "employer_job_draft_revisions",
    "employer_job_draft_idempotency",
)
_DRAFT_FUNCTION = "enforce_employer_job_draft_update"
_IMMUTABLE_FUNCTION = "enforce_employer_job_draft_evidence_immutable"


def _assessment() -> dict[str, int]:
    return {
        "incompatible_schema": 0,
        "existing_r101_objects": 0,
        "conflicting_r101_routines": 0,
        "invalid_organization_rows": 0,
    }


def _required_schema(connection: Connection) -> bool:
    inspector = inspect(connection)
    tables = set(inspector.get_table_names())
    if not {
        "users",
        "jobs",
        "job_source_records",
        "organizations",
        "organization_memberships",
        "organization_audit_events",
    } <= tables:
        return False
    organization_columns = {
        column["name"] for column in inspector.get_columns("organizations")
    }
    membership_columns = {
        column["name"] for column in inspector.get_columns("organization_memberships")
    }
    return {"id", "public_id", "lifecycle_status"} <= organization_columns and {
        "id",
        "organization_id",
        "user_id",
        "role",
        "status",
    } <= membership_columns


def _routine_count(connection: Connection) -> int:
    return int(
        connection.execute(
            text(
                "SELECT COUNT(*) FROM pg_proc procedure "
                "JOIN pg_namespace namespace ON namespace.oid = procedure.pronamespace "
                "WHERE namespace.nspname = current_schema() "
                "AND procedure.proname IN (:draft_function, :immutable_function)"
            ),
            {
                "draft_function": _DRAFT_FUNCTION,
                "immutable_function": _IMMUTABLE_FUNCTION,
            },
        ).scalar_one()
    )


def preflight(connection: Connection) -> dict[str, int]:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R10.1 employer job draft migration requires PostgreSQL")
    result = _assessment()
    if not _required_schema(connection):
        result["incompatible_schema"] = 1
        return result
    tables = set(inspect(connection).get_table_names())
    result["existing_r101_objects"] = len(tables & set(_TABLES))
    result["conflicting_r101_routines"] = _routine_count(connection)
    result["invalid_organization_rows"] = int(
        connection.execute(
            text(
                "SELECT COUNT(*) FROM organizations "
                "WHERE id <= 0 OR public_id IS NULL OR "
                "lifecycle_status NOT IN ('DRAFT', 'ACTIVE', 'SUSPENDED', 'CLOSED')"
            )
        ).scalar_one()
    )
    return result


def _lock_and_assert_clean(connection: Connection) -> None:
    connection.execute(
        text(
            "LOCK TABLE organizations, organization_memberships "
            "IN SHARE ROW EXCLUSIVE MODE"
        )
    )
    assessment = preflight(connection)
    if any(assessment.values()):
        categories = ", ".join(key for key, value in assessment.items() if value)
        raise MigrationSafetyError(
            f"R10.1 employer job draft migration blocked after lock: {categories}"
        )


def upgrade(connection: Connection) -> None:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R10.1 employer job draft migration requires PostgreSQL")
    _lock_and_assert_clean(connection)

    statements = (
        """
        CREATE TABLE employer_job_drafts (
            id BIGSERIAL PRIMARY KEY,
            public_id UUID NOT NULL,
            organization_id BIGINT NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
            created_by_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            current_version INTEGER NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT uq_employer_job_drafts_public_id UNIQUE (public_id),
            CONSTRAINT uq_employer_job_drafts_org_id UNIQUE (organization_id, id),
            CONSTRAINT ck_r101_employer_job_drafts_version CHECK (current_version >= 1),
            CONSTRAINT ck_r101_employer_job_drafts_time CHECK (updated_at >= created_at)
        )
        """,
        """
        CREATE TABLE employer_job_draft_revisions (
            id BIGSERIAL PRIMARY KEY,
            organization_id BIGINT NOT NULL,
            draft_id BIGINT NOT NULL,
            version_number INTEGER NOT NULL,
            content_hash VARCHAR(64) NOT NULL,
            snapshot JSONB NOT NULL,
            created_by_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT fk_employer_job_draft_revisions_draft FOREIGN KEY
                (organization_id, draft_id)
                REFERENCES employer_job_drafts (organization_id, id) ON DELETE RESTRICT,
            CONSTRAINT uq_employer_job_draft_revisions_version UNIQUE
                (draft_id, version_number),
            CONSTRAINT uq_employer_job_draft_revisions_org_id UNIQUE
                (organization_id, id),
            CONSTRAINT ck_r101_employer_job_draft_revisions_version CHECK
                (version_number >= 1),
            CONSTRAINT ck_r101_employer_job_draft_revisions_hash CHECK
                (content_hash ~ '^[0-9a-f]{64}$'),
            CONSTRAINT ck_r101_employer_job_draft_revisions_snapshot CHECK
                (jsonb_typeof(snapshot) = 'object' AND
                 octet_length(snapshot::text) <= 131072)
        )
        """,
        """
        CREATE TABLE employer_job_draft_idempotency (
            id BIGSERIAL PRIMARY KEY,
            organization_id BIGINT NOT NULL,
            actor_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            operation VARCHAR(20) NOT NULL,
            idempotency_key VARCHAR(100) NOT NULL,
            payload_hash VARCHAR(64) NOT NULL,
            draft_id BIGINT NOT NULL,
            result_version INTEGER NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT fk_employer_job_draft_idempotency_draft FOREIGN KEY
                (organization_id, draft_id)
                REFERENCES employer_job_drafts (organization_id, id) ON DELETE RESTRICT,
            CONSTRAINT uq_employer_job_draft_idempotency_key UNIQUE
                (organization_id, actor_user_id, operation, idempotency_key),
            CONSTRAINT ck_r101_employer_job_draft_idempotency_operation CHECK
                (operation IN ('CREATE', 'UPDATE')),
            CONSTRAINT ck_r101_employer_job_draft_idempotency_key CHECK
                (idempotency_key = btrim(idempotency_key) AND
                 idempotency_key ~ '^[A-Za-z0-9][A-Za-z0-9._:-]{7,99}$'),
            CONSTRAINT ck_r101_employer_job_draft_idempotency_hash CHECK
                (payload_hash ~ '^[0-9a-f]{64}$'),
            CONSTRAINT ck_r101_employer_job_draft_idempotency_version CHECK
                (result_version >= 1)
        )
        """,
    )
    for statement in statements:
        connection.execute(text(statement))

    for statement in (
        "CREATE INDEX ix_employer_job_drafts_org_updated "
        "ON employer_job_drafts (organization_id, updated_at DESC)",
        "CREATE INDEX ix_employer_job_draft_revisions_draft_created "
        "ON employer_job_draft_revisions (draft_id, created_at DESC)",
        "CREATE INDEX ix_employer_job_draft_idempotency_draft "
        "ON employer_job_draft_idempotency (draft_id, created_at DESC)",
    ):
        connection.execute(text(statement))

    connection.execute(
        text(
            f"""
            CREATE FUNCTION {_DRAFT_FUNCTION}() RETURNS trigger
            LANGUAGE plpgsql AS $$
            BEGIN
                IF TG_OP = 'DELETE' THEN
                    RAISE EXCEPTION 'employer job draft identity must be preserved'
                        USING ERRCODE = '55000';
                END IF;
                IF NEW.id IS DISTINCT FROM OLD.id
                   OR NEW.public_id IS DISTINCT FROM OLD.public_id
                   OR NEW.organization_id IS DISTINCT FROM OLD.organization_id
                   OR NEW.created_by_user_id IS DISTINCT FROM OLD.created_by_user_id
                   OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
                    RAISE EXCEPTION 'employer job draft identity is immutable'
                        USING ERRCODE = '55000';
                END IF;
                IF NEW.current_version <> OLD.current_version + 1
                   OR NEW.updated_at <= OLD.updated_at THEN
                    RAISE EXCEPTION 'employer job draft update must advance version and time'
                        USING ERRCODE = '40001';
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
                RAISE EXCEPTION 'employer job draft evidence is immutable'
                    USING ERRCODE = '55000';
            END;
            $$
            """
        )
    )
    connection.execute(
        text(
            "CREATE TRIGGER trg_employer_job_drafts_preserve "
            "BEFORE UPDATE OR DELETE ON employer_job_drafts FOR EACH ROW "
            f"EXECUTE FUNCTION {_DRAFT_FUNCTION}()"
        )
    )
    for table_name in (
        "employer_job_draft_revisions",
        "employer_job_draft_idempotency",
    ):
        connection.execute(
            text(
                f"CREATE TRIGGER trg_{table_name}_immutable "
                f"BEFORE UPDATE OR DELETE ON {table_name} FOR EACH ROW "
                f"EXECUTE FUNCTION {_IMMUTABLE_FUNCTION}()"
            )
        )


def downgrade(connection: Connection) -> None:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R10.1 employer job draft migration requires PostgreSQL")
    tables = set(inspect(connection).get_table_names())
    if not set(_TABLES) <= tables:
        raise MigrationSafetyError("R10.1 downgrade blocked by incomplete draft schema")
    connection.execute(text("LOCK TABLE employer_job_drafts IN SHARE ROW EXCLUSIVE MODE"))
    populated = sum(
        int(connection.execute(text(f'SELECT COUNT(*) FROM "{table_name}"')).scalar_one())
        for table_name in _TABLES
    )
    if populated:
        raise MigrationSafetyError(
            "R10.1 downgrade blocked because employer draft evidence exists"
        )
    connection.execute(text("DROP TABLE employer_job_draft_idempotency"))
    connection.execute(text("DROP TABLE employer_job_draft_revisions"))
    connection.execute(text("DROP TABLE employer_job_drafts"))
    connection.execute(text(f"DROP FUNCTION {_IMMUTABLE_FUNCTION}()"))
    connection.execute(text(f"DROP FUNCTION {_DRAFT_FUNCTION}()"))
