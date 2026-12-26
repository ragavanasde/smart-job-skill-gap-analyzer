"""Add the R11 catalog metadata and protected credential evidence boundary."""

from __future__ import annotations

from sqlalchemy import Connection, inspect, text

from app.db.migrations.runner_types import MigrationSafetyError


VERSION = "20261219_01_learning_catalog_credentials"
DESCRIPTION = "Add deterministic learning catalog metadata and credential evidence"

_TABLES = (
    "candidate_credentials",
    "candidate_credential_events",
    "candidate_credential_idempotency",
)
_RESOURCE_COLUMNS = (
    "resource_kind",
    "difficulty",
    "learning_cost",
    "certificate_cost",
    "provider_key",
    "provider_external_key",
    "canonical_url",
    "estimated_hours",
    "credential_outcome",
    "review_status",
    "last_reviewed_at",
)
_CREDENTIAL_FUNCTION = "enforce_r111_credential_transition"
_EVENT_FUNCTION = "enforce_r111_credential_event_continuity"
_IMMUTABLE_FUNCTION = "enforce_r111_credential_evidence_immutable"


def _assessment() -> dict[str, int]:
    return {
        "incompatible_schema": 0,
        "existing_r111_objects": 0,
        "conflicting_r111_columns": 0,
        "conflicting_r111_routines": 0,
    }


def _required_schema(connection: Connection) -> bool:
    tables = set(inspect(connection).get_table_names())
    return {"users", "learning_resources"} <= tables


def _routine_count(connection: Connection) -> int:
    return int(
        connection.execute(
            text(
                "SELECT COUNT(*) FROM pg_proc procedure "
                "JOIN pg_namespace namespace ON namespace.oid = procedure.pronamespace "
                "WHERE namespace.nspname = current_schema() "
                "AND procedure.proname IN (:credential, :event, :immutable)"
            ),
            {
                "credential": _CREDENTIAL_FUNCTION,
                "event": _EVENT_FUNCTION,
                "immutable": _IMMUTABLE_FUNCTION,
            },
        ).scalar_one()
    )


def preflight(connection: Connection) -> dict[str, int]:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R11 catalog migration requires PostgreSQL")
    result = _assessment()
    if not _required_schema(connection):
        result["incompatible_schema"] = 1
        return result
    inspector = inspect(connection)
    tables = set(inspector.get_table_names())
    result["existing_r111_objects"] = len(tables & set(_TABLES))
    resource_columns = {item["name"] for item in inspector.get_columns("learning_resources")}
    result["conflicting_r111_columns"] = len(resource_columns & set(_RESOURCE_COLUMNS))
    result["conflicting_r111_routines"] = _routine_count(connection)
    return result


def _lock_and_assert_clean(connection: Connection) -> None:
    connection.execute(
        text("LOCK TABLE learning_resources, users IN SHARE ROW EXCLUSIVE MODE")
    )
    assessment = preflight(connection)
    if any(assessment.values()):
        categories = ", ".join(key for key, value in assessment.items() if value)
        raise MigrationSafetyError(
            f"R11 catalog migration blocked after lock: {categories}"
        )


def upgrade(connection: Connection) -> None:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R11 catalog migration requires PostgreSQL")
    _lock_and_assert_clean(connection)

    for statement in (
        "ALTER TABLE learning_resources ADD COLUMN resource_kind VARCHAR(24) NOT NULL DEFAULT 'UNKNOWN'",
        "ALTER TABLE learning_resources ADD COLUMN difficulty VARCHAR(16) NOT NULL DEFAULT 'UNKNOWN'",
        "ALTER TABLE learning_resources ADD COLUMN learning_cost VARCHAR(12) NOT NULL DEFAULT 'UNKNOWN'",
        "ALTER TABLE learning_resources ADD COLUMN certificate_cost VARCHAR(12) NOT NULL DEFAULT 'UNKNOWN'",
        "ALTER TABLE learning_resources ADD COLUMN provider_key VARCHAR(80)",
        "ALTER TABLE learning_resources ADD COLUMN provider_external_key VARCHAR(180)",
        "ALTER TABLE learning_resources ADD COLUMN canonical_url VARCHAR(500)",
        "ALTER TABLE learning_resources ADD COLUMN estimated_hours NUMERIC(6,2)",
        "ALTER TABLE learning_resources ADD COLUMN credential_outcome VARCHAR(120)",
        "ALTER TABLE learning_resources ADD COLUMN review_status VARCHAR(16) NOT NULL DEFAULT 'UNREVIEWED'",
        "ALTER TABLE learning_resources ADD COLUMN last_reviewed_at TIMESTAMP WITH TIME ZONE",
        "ALTER TABLE learning_resources ADD CONSTRAINT ck_r111_learning_resources_kind CHECK (resource_kind IN ('COURSE', 'DOCUMENTATION', 'CREDENTIAL_PREP', 'PRACTICE', 'PROJECT', 'UNKNOWN'))",
        "ALTER TABLE learning_resources ADD CONSTRAINT ck_r111_learning_resources_difficulty CHECK (difficulty IN ('BEGINNER', 'INTERMEDIATE', 'ADVANCED', 'UNKNOWN'))",
        "ALTER TABLE learning_resources ADD CONSTRAINT ck_r111_learning_resources_cost CHECK (learning_cost IN ('FREE', 'PAID', 'UNKNOWN') AND certificate_cost IN ('FREE', 'PAID', 'UNKNOWN'))",
        "ALTER TABLE learning_resources ADD CONSTRAINT ck_r111_learning_resources_review CHECK (review_status IN ('UNREVIEWED', 'APPROVED', 'QUARANTINED', 'RETIRED'))",
        "ALTER TABLE learning_resources ADD CONSTRAINT ck_r111_learning_resources_hours CHECK (estimated_hours IS NULL OR estimated_hours > 0)",
        "ALTER TABLE learning_resources ADD CONSTRAINT ck_r111_learning_resources_review_state CHECK ((review_status = 'APPROVED' AND canonical_url IS NOT NULL AND last_reviewed_at IS NOT NULL) OR (review_status IN ('UNREVIEWED', 'QUARANTINED', 'RETIRED') AND canonical_url IS NULL AND last_reviewed_at IS NULL))",
        "ALTER TABLE learning_resources ADD CONSTRAINT ck_r111_learning_resources_provider_pair CHECK ((provider_key IS NULL AND provider_external_key IS NULL) OR (provider_key IS NOT NULL AND provider_external_key IS NOT NULL))",
        "ALTER TABLE learning_resources ADD CONSTRAINT ck_r111_learning_resources_provider_key CHECK (provider_key IS NULL OR provider_key ~ '^[a-z0-9][a-z0-9._-]{0,79}$')",
        "ALTER TABLE learning_resources ADD CONSTRAINT ck_r111_learning_resources_provider_external_key CHECK (provider_external_key IS NULL OR (btrim(provider_external_key) = provider_external_key AND provider_external_key <> ''))",
    ):
        connection.execute(text(statement))

    # Legacy links remain in ``url`` for evidence and progress compatibility.
    # Only clearly unsafe schemes/query tokens are quarantined; all other rows
    # remain UNREVIEWED until a curator proves the exact host/path policy.
    connection.execute(
        text(
            "UPDATE learning_resources SET review_status = 'QUARANTINED' "
            "WHERE lower(url) !~ '^https://' OR url ~ '[[:space:]]' OR "
            "url ~* '(^|[?&])(token|key|auth|code|secret|password|redirect|next|url|return)='"
        )
    )
    for statement in (
        "CREATE INDEX ix_learning_resources_r11_skill_kind ON learning_resources (skill, resource_kind, review_status)",
        "CREATE INDEX ix_learning_resources_r11_review ON learning_resources (review_status, difficulty, id)",
        "CREATE UNIQUE INDEX uq_learning_resources_r11_provider_identity ON learning_resources (provider_key, provider_external_key) WHERE provider_key IS NOT NULL AND provider_external_key IS NOT NULL",
    ):
        connection.execute(text(statement))

    statements = (
        """
        CREATE TABLE candidate_credentials (
            id BIGSERIAL PRIMARY KEY,
            public_id UUID NOT NULL,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            learning_resource_id INTEGER REFERENCES learning_resources(id) ON DELETE RESTRICT,
            credential_kind VARCHAR(28) NOT NULL,
            title VARCHAR(200) NOT NULL,
            issuer VARCHAR(200) NOT NULL,
            title_normalized VARCHAR(200) NOT NULL,
            issuer_normalized VARCHAR(200) NOT NULL,
            skill_keys JSONB NOT NULL DEFAULT '[]'::jsonb,
            evidence_url VARCHAR(500),
            evidence_url_digest CHAR(64),
            earned_at DATE,
            expires_at DATE,
            status VARCHAR(20) NOT NULL DEFAULT 'SELF_REPORTED',
            verification_mode VARCHAR(24) NOT NULL DEFAULT 'SELF_REPORTED',
            review_code VARCHAR(40),
            state_version INTEGER NOT NULL DEFAULT 1,
            supersedes_id BIGINT,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
            withdrawn_at TIMESTAMP WITH TIME ZONE,
            CONSTRAINT uq_r111_credentials_public_id UNIQUE (public_id),
            CONSTRAINT uq_r111_credentials_id_user UNIQUE (id, user_id),
            CONSTRAINT fk_r111_credentials_supersedes_owner
                FOREIGN KEY (supersedes_id, user_id)
                REFERENCES candidate_credentials(id, user_id) ON DELETE RESTRICT,
            CONSTRAINT ck_r111_credentials_supersedes_not_self CHECK
                (supersedes_id IS NULL OR supersedes_id <> id),
            CONSTRAINT ck_r111_credentials_kind CHECK
                (credential_kind IN ('COURSE_CERTIFICATE', 'PROFESSIONAL_CERTIFICATION', 'PRACTICAL_PROJECT', 'ACADEMIC_CREDENTIAL')),
            CONSTRAINT ck_r111_credentials_texts CHECK
                (btrim(title) = title AND btrim(title) <> '' AND btrim(issuer) = issuer AND btrim(issuer) <> '' AND
                 btrim(title_normalized) = title_normalized AND btrim(title_normalized) <> '' AND
                 btrim(issuer_normalized) = issuer_normalized AND btrim(issuer_normalized) <> ''),
            CONSTRAINT ck_r111_credentials_status CHECK
                (status IN ('SELF_REPORTED', 'PENDING_REVIEW', 'VERIFIED_MANUAL', 'REJECTED', 'EXPIRED', 'REVOKED', 'WITHDRAWN')),
            CONSTRAINT ck_r111_credentials_verification_mode CHECK
                (verification_mode IN ('SELF_REPORTED', 'MANUAL_EVIDENCE_REVIEW')),
            CONSTRAINT ck_r111_credentials_status_mode CHECK
                ((status IN ('SELF_REPORTED', 'PENDING_REVIEW') AND verification_mode = 'SELF_REPORTED') OR
                 (status = 'VERIFIED_MANUAL' AND verification_mode = 'MANUAL_EVIDENCE_REVIEW') OR
                 (status IN ('REJECTED', 'EXPIRED', 'REVOKED', 'WITHDRAWN') AND verification_mode IN ('SELF_REPORTED', 'MANUAL_EVIDENCE_REVIEW'))),
            CONSTRAINT ck_r111_credentials_version CHECK (state_version >= 1),
            CONSTRAINT ck_r111_credentials_dates CHECK (earned_at IS NULL OR expires_at IS NULL OR expires_at >= earned_at),
            CONSTRAINT ck_r111_credentials_evidence_digest CHECK
                ((evidence_url IS NULL AND evidence_url_digest IS NULL) OR
                 (evidence_url IS NOT NULL AND evidence_url_digest ~ '^[0-9a-f]{64}$')),
            CONSTRAINT ck_r111_credentials_skills CHECK
                (jsonb_typeof(skill_keys) = 'array' AND jsonb_array_length(skill_keys) <= 20),
            CONSTRAINT ck_r111_credentials_time CHECK
                (updated_at >= created_at AND
                 ((status = 'WITHDRAWN' AND withdrawn_at IS NOT NULL AND updated_at = withdrawn_at) OR
                  (status <> 'WITHDRAWN' AND withdrawn_at IS NULL)))
        )
        """,
        """
        CREATE TABLE candidate_credential_events (
            id BIGSERIAL PRIMARY KEY,
            credential_id BIGINT NOT NULL,
            user_id INTEGER NOT NULL,
            actor_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            event_type VARCHAR(28) NOT NULL,
            from_status VARCHAR(20),
            to_status VARCHAR(20) NOT NULL,
            from_version INTEGER,
            to_version INTEGER NOT NULL,
            reason_code VARCHAR(40),
            evidence_digest CHAR(64),
            occurred_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT fk_r111_credential_events_owner
                FOREIGN KEY (credential_id, user_id)
                REFERENCES candidate_credentials(id, user_id) ON DELETE RESTRICT,
            CONSTRAINT uq_r111_credential_events_version UNIQUE (credential_id, to_version),
            CONSTRAINT ck_r111_credential_events_version CHECK
                (to_version >= 1 AND (from_version IS NULL OR (from_version >= 1 AND to_version = from_version + 1))),
            CONSTRAINT ck_r111_credential_events_type CHECK
                (event_type IN ('CREATED', 'CORRECTED', 'REVIEW_REQUESTED', 'MANUAL_VERIFIED', 'REJECTED', 'WITHDRAWN', 'EXPIRED', 'REVOKED', 'RESUBMITTED')),
            CONSTRAINT ck_r111_credential_events_status CHECK
                (to_status IN ('SELF_REPORTED', 'PENDING_REVIEW', 'VERIFIED_MANUAL', 'REJECTED', 'EXPIRED', 'REVOKED', 'WITHDRAWN') AND
                 (from_status IS NULL OR from_status IN ('SELF_REPORTED', 'PENDING_REVIEW', 'VERIFIED_MANUAL', 'REJECTED', 'EXPIRED', 'REVOKED', 'WITHDRAWN'))),
            CONSTRAINT ck_r111_credential_events_initial CHECK
                ((from_version IS NULL AND from_status IS NULL AND event_type = 'CREATED' AND to_version = 1) OR
                 (from_version IS NOT NULL AND from_status IS NOT NULL)),
            CONSTRAINT ck_r111_credential_events_digest CHECK
                (evidence_digest IS NULL OR evidence_digest ~ '^[0-9a-f]{64}$')
        )
        """,
        """
        CREATE TABLE candidate_credential_idempotency (
            id BIGSERIAL PRIMARY KEY,
            user_id INTEGER NOT NULL,
            actor_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            operation VARCHAR(20) NOT NULL,
            idempotency_key VARCHAR(120) NOT NULL,
            payload_hash CHAR(64) NOT NULL,
            credential_id BIGINT NOT NULL,
            result_state_version INTEGER NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT fk_r111_credential_idempotency_owner
                FOREIGN KEY (credential_id, user_id)
                REFERENCES candidate_credentials(id, user_id) ON DELETE RESTRICT,
            CONSTRAINT uq_r111_credential_idempotency_actor_key UNIQUE
                (user_id, actor_user_id, operation, idempotency_key),
            CONSTRAINT ck_r111_credential_idempotency_operation CHECK
                (operation IN ('CREATE', 'CORRECT', 'REQUEST_REVIEW', 'REVIEW', 'WITHDRAW', 'RESUBMIT')),
            CONSTRAINT ck_r111_credential_idempotency_key CHECK
                (idempotency_key = btrim(idempotency_key) AND idempotency_key ~ '^[A-Za-z0-9][A-Za-z0-9._:-]{7,119}$'),
            CONSTRAINT ck_r111_credential_idempotency_result CHECK
                (payload_hash ~ '^[0-9a-f]{64}$' AND result_state_version >= 1)
        )
        """,
    )
    for statement in statements:
        connection.execute(text(statement))
    for statement in (
        "CREATE INDEX ix_r111_credentials_owner_status ON candidate_credentials (user_id, status, updated_at)",
        "CREATE UNIQUE INDEX uq_r111_credentials_active_identity ON candidate_credentials (user_id, issuer_normalized, title_normalized, credential_kind) WHERE status NOT IN ('WITHDRAWN', 'REJECTED', 'REVOKED', 'EXPIRED')",
        "CREATE INDEX ix_r111_credential_events_owner_time ON candidate_credential_events (user_id, occurred_at)",
        "CREATE INDEX ix_r111_credential_idempotency_credential ON candidate_credential_idempotency (credential_id, created_at)",
    ):
        connection.execute(text(statement))

    connection.execute(
        text(
            f"""
            CREATE FUNCTION {_CREDENTIAL_FUNCTION}() RETURNS trigger
            LANGUAGE plpgsql AS $$
            DECLARE valid_transition BOOLEAN := FALSE;
            BEGIN
                IF TG_OP = 'DELETE' THEN
                    RAISE EXCEPTION 'candidate credential evidence must be preserved' USING ERRCODE = '55000';
                END IF;
                IF NEW.id IS DISTINCT FROM OLD.id OR NEW.public_id IS DISTINCT FROM OLD.public_id
                   OR NEW.user_id IS DISTINCT FROM OLD.user_id OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
                    RAISE EXCEPTION 'candidate credential identity is immutable' USING ERRCODE = '55000';
                END IF;
                IF NEW.state_version <> OLD.state_version + 1 OR NEW.updated_at <= OLD.updated_at THEN
                    RAISE EXCEPTION 'candidate credential version is stale' USING ERRCODE = '40001';
                END IF;
                IF OLD.status = 'SELF_REPORTED' AND NEW.status IN ('SELF_REPORTED', 'PENDING_REVIEW', 'WITHDRAWN') THEN
                    valid_transition := TRUE;
                ELSIF OLD.status = 'PENDING_REVIEW' AND NEW.status IN ('VERIFIED_MANUAL', 'REJECTED', 'WITHDRAWN') THEN
                    valid_transition := TRUE;
                ELSIF OLD.status = 'VERIFIED_MANUAL' AND NEW.status IN ('EXPIRED', 'REVOKED', 'WITHDRAWN') THEN
                    valid_transition := TRUE;
                END IF;
                IF NOT valid_transition THEN
                    RAISE EXCEPTION 'invalid or disabled candidate credential transition' USING ERRCODE = '40001';
                END IF;
                IF NEW.status = 'WITHDRAWN' AND (NEW.evidence_url IS NOT NULL OR NEW.withdrawn_at IS NULL OR NEW.updated_at <> NEW.withdrawn_at) THEN
                    RAISE EXCEPTION 'withdrawal must remove current credential evidence' USING ERRCODE = '23514';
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
            CREATE FUNCTION {_EVENT_FUNCTION}() RETURNS trigger
            LANGUAGE plpgsql AS $$
            DECLARE current_status VARCHAR(20);
            DECLARE current_version INTEGER;
            DECLARE previous_version INTEGER;
            DECLARE previous_status VARCHAR(20);
            BEGIN
                IF TG_OP <> 'INSERT' THEN
                    RAISE EXCEPTION 'candidate credential events are immutable' USING ERRCODE = '55000';
                END IF;
                SELECT status, state_version INTO current_status, current_version
                  FROM candidate_credentials
                 WHERE id = NEW.credential_id AND user_id = NEW.user_id;
                IF current_status IS NULL OR current_status <> NEW.to_status OR current_version <> NEW.to_version THEN
                    RAISE EXCEPTION 'credential event does not match current state' USING ERRCODE = '23514';
                END IF;
                SELECT to_version, to_status INTO previous_version, previous_status
                  FROM candidate_credential_events
                 WHERE credential_id = NEW.credential_id
                 ORDER BY to_version DESC LIMIT 1;
                IF NEW.from_version IS NULL THEN
                    IF NEW.to_version <> 1 OR previous_version IS NOT NULL OR NEW.from_status IS NOT NULL
                       OR NEW.event_type <> 'CREATED' THEN
                        RAISE EXCEPTION 'credential event history is not continuous' USING ERRCODE = '23514';
                    END IF;
                ELSIF previous_version IS DISTINCT FROM NEW.from_version OR previous_status IS DISTINCT FROM NEW.from_status
                      OR NEW.to_version <> NEW.from_version + 1 THEN
                    RAISE EXCEPTION 'credential event history is not continuous' USING ERRCODE = '23514';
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
                RAISE EXCEPTION 'candidate credential evidence is immutable' USING ERRCODE = '55000';
            END;
            $$
            """
        )
    )
    connection.execute(
        text(
            "CREATE TRIGGER trg_r111_credentials_preserve BEFORE UPDATE OR DELETE "
            f"ON candidate_credentials FOR EACH ROW EXECUTE FUNCTION {_CREDENTIAL_FUNCTION}()"
        )
    )
    connection.execute(
        text(
            "CREATE TRIGGER trg_r111_credential_events_preserve BEFORE INSERT OR UPDATE OR DELETE "
            f"ON candidate_credential_events FOR EACH ROW EXECUTE FUNCTION {_EVENT_FUNCTION}()"
        )
    )
    connection.execute(
        text(
            "CREATE TRIGGER trg_r111_credential_idempotency_immutable BEFORE UPDATE OR DELETE "
            f"ON candidate_credential_idempotency FOR EACH ROW EXECUTE FUNCTION {_IMMUTABLE_FUNCTION}()"
        )
    )


def downgrade(connection: Connection) -> None:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R11 catalog migration requires PostgreSQL")
    tables = set(inspect(connection).get_table_names())
    if not set(_TABLES) <= tables or "learning_resources" not in tables:
        raise MigrationSafetyError("R11 downgrade blocked by incomplete schema")
    connection.execute(
        text(
            "LOCK TABLE candidate_credentials, candidate_credential_events, "
            "candidate_credential_idempotency, learning_resources "
            "IN SHARE ROW EXCLUSIVE MODE"
        )
    )
    populated = sum(
        int(connection.execute(text(f'SELECT COUNT(*) FROM "{table}"')).scalar_one())
        for table in _TABLES
    )
    meaningful = int(
        connection.execute(
            text(
                "SELECT COUNT(*) FROM learning_resources WHERE resource_kind <> 'UNKNOWN' "
                "OR difficulty <> 'UNKNOWN' OR learning_cost <> 'UNKNOWN' "
                "OR certificate_cost <> 'UNKNOWN' OR provider_key IS NOT NULL "
                "OR provider_external_key IS NOT NULL OR canonical_url IS NOT NULL "
                "OR estimated_hours IS NOT NULL OR credential_outcome IS NOT NULL "
                "OR review_status <> 'UNREVIEWED' OR last_reviewed_at IS NOT NULL"
            )
        ).scalar_one()
    )
    if populated or meaningful:
        raise MigrationSafetyError(
            "R11 downgrade blocked because catalog metadata or credential evidence exists"
        )
    for statement in (
        "DROP TABLE candidate_credential_idempotency",
        "DROP TABLE candidate_credential_events",
        "DROP TABLE candidate_credentials",
        f"DROP FUNCTION {_IMMUTABLE_FUNCTION}()",
        f"DROP FUNCTION {_EVENT_FUNCTION}()",
        f"DROP FUNCTION {_CREDENTIAL_FUNCTION}()",
        "DROP INDEX IF EXISTS uq_learning_resources_r11_provider_identity",
        "DROP INDEX IF EXISTS ix_learning_resources_r11_review",
        "DROP INDEX IF EXISTS ix_learning_resources_r11_skill_kind",
        "ALTER TABLE learning_resources DROP CONSTRAINT ck_r111_learning_resources_provider_pair",
        "ALTER TABLE learning_resources DROP CONSTRAINT ck_r111_learning_resources_review_state",
        "ALTER TABLE learning_resources DROP CONSTRAINT ck_r111_learning_resources_hours",
        "ALTER TABLE learning_resources DROP CONSTRAINT ck_r111_learning_resources_review",
        "ALTER TABLE learning_resources DROP CONSTRAINT ck_r111_learning_resources_cost",
        "ALTER TABLE learning_resources DROP CONSTRAINT ck_r111_learning_resources_difficulty",
        "ALTER TABLE learning_resources DROP CONSTRAINT ck_r111_learning_resources_kind",
        "ALTER TABLE learning_resources DROP CONSTRAINT ck_r111_learning_resources_provider_external_key",
        "ALTER TABLE learning_resources DROP CONSTRAINT ck_r111_learning_resources_provider_key",
        "ALTER TABLE learning_resources DROP COLUMN last_reviewed_at",
        "ALTER TABLE learning_resources DROP COLUMN review_status",
        "ALTER TABLE learning_resources DROP COLUMN credential_outcome",
        "ALTER TABLE learning_resources DROP COLUMN estimated_hours",
        "ALTER TABLE learning_resources DROP COLUMN canonical_url",
        "ALTER TABLE learning_resources DROP COLUMN provider_external_key",
        "ALTER TABLE learning_resources DROP COLUMN provider_key",
        "ALTER TABLE learning_resources DROP COLUMN certificate_cost",
        "ALTER TABLE learning_resources DROP COLUMN learning_cost",
        "ALTER TABLE learning_resources DROP COLUMN difficulty",
        "ALTER TABLE learning_resources DROP COLUMN resource_kind",
    ):
        connection.execute(text(statement))
