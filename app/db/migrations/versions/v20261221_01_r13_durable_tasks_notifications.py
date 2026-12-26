"""R13.1 durable task and in-app notification foundation.

The migration is deliberately additive.  It stores only bounded digests and
optional caller-encrypted task payloads; it never performs external delivery,
account deletion, export generation or organization closure.
"""

from __future__ import annotations

from sqlalchemy import Connection, inspect, text

from app.db.migrations.runner_types import MigrationSafetyError


VERSION = "20261221_01_r13_durable_tasks_notifications"
DESCRIPTION = "Add R13 durable task and in-app notification foundation"

_TABLES = (
    "r13_task_intents",
    "r13_notifications",
    "r13_privacy_requests",
    "r13_privacy_request_events",
)
_TRIGGERS = (
    "trg_r13_task_identity",
    "trg_r13_notification_identity",
    "trg_r13_privacy_request_identity",
    "trg_r13_privacy_request_event_immutable",
)
_FUNCTIONS = (
    "enforce_r13_task_identity",
    "enforce_r13_notification_identity",
    "enforce_r13_privacy_request_identity",
    "enforce_r13_privacy_request_event_immutable",
)


def _assessment() -> dict[str, int]:
    return {
        "incompatible_schema": 0,
        "existing_r13_objects": 0,
        "conflicting_r13_routines": 0,
    }


def _routine_count(connection: Connection) -> int:
    return int(
        connection.execute(
            text(
                "SELECT COUNT(*) FROM pg_proc p "
                "JOIN pg_namespace n ON n.oid = p.pronamespace "
                "WHERE n.nspname = current_schema() AND p.proname IN "
                "('enforce_r13_task_identity', 'enforce_r13_notification_identity', "
                "'enforce_r13_privacy_request_identity', "
                "'enforce_r13_privacy_request_event_immutable')"
            )
        ).scalar_one()
    )


def preflight(connection: Connection) -> dict[str, int]:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R13.1 migration requires PostgreSQL")
    result = _assessment()
    tables = set(inspect(connection).get_table_names())
    if not {"users", "organizations"} <= tables:
        result["incompatible_schema"] = 1
        return result
    result["existing_r13_objects"] = len(tables & set(_TABLES))
    result["conflicting_r13_routines"] = _routine_count(connection)
    return result


def _lock_and_assert_clean(connection: Connection) -> None:
    connection.execute(text("LOCK TABLE users, organizations IN SHARE ROW EXCLUSIVE MODE"))
    assessment = preflight(connection)
    if any(assessment.values()):
        categories = ", ".join(key for key, value in assessment.items() if value)
        raise MigrationSafetyError(f"R13.1 migration blocked after lock: {categories}")


def upgrade(connection: Connection) -> None:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R13.1 migration requires PostgreSQL")
    _lock_and_assert_clean(connection)

    statements = (
        """
        CREATE TABLE r13_task_intents (
            id BIGSERIAL PRIMARY KEY,
            public_id UUID NOT NULL UNIQUE,
            task_kind VARCHAR(40) NOT NULL,
            handler_key VARCHAR(80) NOT NULL,
            deduplication_key VARCHAR(160) NOT NULL,
            side_effect_key VARCHAR(180) NOT NULL,
            aggregate_type VARCHAR(40) NOT NULL,
            aggregate_id VARCHAR(120) NOT NULL,
            user_id INTEGER REFERENCES users(id) ON DELETE RESTRICT,
            organization_id BIGINT REFERENCES organizations(id) ON DELETE RESTRICT,
            state VARCHAR(28) NOT NULL DEFAULT 'QUEUED',
            attempt_count INTEGER NOT NULL DEFAULT 0,
            max_attempts INTEGER NOT NULL DEFAULT 5,
            lease_generation BIGINT NOT NULL DEFAULT 0,
            lease_owner VARCHAR(120),
            lease_expires_at TIMESTAMPTZ,
            next_attempt_at TIMESTAMPTZ NOT NULL,
            payload_ciphertext BYTEA,
            payload_key_version INTEGER,
            payload_digest CHAR(64) NOT NULL,
            result_digest CHAR(64),
            failure_class VARCHAR(48),
            outcome_code VARCHAR(48),
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            terminal_at TIMESTAMPTZ,
            CONSTRAINT ck_r13_task_kind CHECK (task_kind IN ('EMAIL_NOTIFICATION','PRIVACY_EXPORT','RESUME_PURGE','ORGANIZATION_CLOSURE','PAYMENT_RECONCILIATION_REMINDER')),
            CONSTRAINT ck_r13_task_handler CHECK (btrim(handler_key) <> '' AND length(handler_key) <= 80),
            CONSTRAINT ck_r13_task_dedup CHECK (btrim(deduplication_key) <> '' AND length(deduplication_key) <= 160),
            CONSTRAINT ck_r13_task_effect CHECK (btrim(side_effect_key) <> '' AND length(side_effect_key) <= 180),
            CONSTRAINT ck_r13_task_aggregate CHECK (btrim(aggregate_type) <> '' AND btrim(aggregate_id) <> ''),
            CONSTRAINT ck_r13_task_state CHECK (state IN ('QUEUED','LEASED','RETRY_WAIT','SUCCEEDED','FAILED_REVIEW','RECONCILIATION_REQUIRED','CANCELLED')),
            CONSTRAINT ck_r13_task_attempts CHECK (attempt_count >= 0 AND attempt_count <= 10 AND max_attempts BETWEEN 1 AND 10 AND attempt_count <= max_attempts),
            CONSTRAINT ck_r13_task_lease CHECK ((state = 'LEASED' AND lease_owner IS NOT NULL AND lease_expires_at IS NOT NULL) OR (state <> 'LEASED' AND lease_owner IS NULL AND lease_expires_at IS NULL)),
            CONSTRAINT ck_r13_task_digest CHECK (payload_digest ~ '^[0-9a-f]{64}$' AND (result_digest IS NULL OR result_digest ~ '^[0-9a-f]{64}$')),
            CONSTRAINT ck_r13_task_payload_pair CHECK ((payload_ciphertext IS NULL AND payload_key_version IS NULL) OR (payload_ciphertext IS NOT NULL AND payload_key_version > 0)),
            CONSTRAINT ck_r13_task_terminal_erasure CHECK ((state IN ('SUCCEEDED','FAILED_REVIEW','RECONCILIATION_REQUIRED','CANCELLED') AND payload_ciphertext IS NULL AND payload_key_version IS NULL) OR state NOT IN ('SUCCEEDED','FAILED_REVIEW','RECONCILIATION_REQUIRED','CANCELLED')),
            CONSTRAINT ck_r13_task_terminal_time CHECK ((state IN ('SUCCEEDED','FAILED_REVIEW','RECONCILIATION_REQUIRED','CANCELLED') AND terminal_at IS NOT NULL) OR state NOT IN ('SUCCEEDED','FAILED_REVIEW','RECONCILIATION_REQUIRED','CANCELLED')),
            CONSTRAINT ck_r13_task_time CHECK (updated_at >= created_at AND (terminal_at IS NULL OR terminal_at >= created_at)),
            CONSTRAINT uq_r13_task_scope CHECK (NOT (user_id IS NOT NULL AND organization_id IS NOT NULL))
        )
        """,
        """
        CREATE TABLE r13_notifications (
            id BIGSERIAL PRIMARY KEY,
            public_id UUID NOT NULL UNIQUE,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            organization_id BIGINT REFERENCES organizations(id) ON DELETE RESTRICT,
            notification_kind VARCHAR(32) NOT NULL,
            template_code VARCHAR(48) NOT NULL,
            parameters JSONB NOT NULL DEFAULT '{}'::jsonb,
            state VARCHAR(12) NOT NULL DEFAULT 'UNREAD',
            source_task_id BIGINT REFERENCES r13_task_intents(id) ON DELETE RESTRICT,
            created_at TIMESTAMPTZ NOT NULL,
            read_at TIMESTAMPTZ,
            dismissed_at TIMESTAMPTZ,
            expires_at TIMESTAMPTZ,
            CONSTRAINT ck_r13_notification_kind CHECK (notification_kind IN ('SECURITY','ACCOUNT','ORGANIZATION','BILLING','LEARNING','SYSTEM')),
            CONSTRAINT ck_r13_notification_template CHECK (template_code IN ('EMAIL_VERIFICATION_READY','PRIVACY_EXPORT_READY','ORGANIZATION_CLOSURE_REVIEW','PAYMENT_RECONCILIATION_REQUIRED','SECURITY_NOTICE')),
            CONSTRAINT ck_r13_notification_parameters CHECK (jsonb_typeof(parameters) = 'object' AND octet_length(parameters::text) <= 4096),
            CONSTRAINT ck_r13_notification_state CHECK (state IN ('UNREAD','READ','DISMISSED','EXPIRED')),
            CONSTRAINT ck_r13_notification_state_times CHECK ((state = 'UNREAD' AND read_at IS NULL AND dismissed_at IS NULL) OR (state = 'READ' AND read_at IS NOT NULL AND dismissed_at IS NULL) OR (state = 'DISMISSED' AND dismissed_at IS NOT NULL) OR (state = 'EXPIRED' AND expires_at IS NOT NULL)),
            CONSTRAINT ck_r13_notification_expiry CHECK (expires_at IS NULL OR expires_at > created_at)
        )
        """,
        """
        CREATE TABLE r13_privacy_requests (
            id BIGSERIAL PRIMARY KEY,
            public_id UUID NOT NULL UNIQUE,
            subject_user_id INTEGER REFERENCES users(id) ON DELETE RESTRICT,
            organization_id BIGINT REFERENCES organizations(id) ON DELETE RESTRICT,
            request_kind VARCHAR(24) NOT NULL,
            state VARCHAR(28) NOT NULL DEFAULT 'REQUESTED',
            requested_by_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            idempotency_key VARCHAR(120) NOT NULL,
            payload_digest CHAR(64) NOT NULL,
            state_version INTEGER NOT NULL DEFAULT 1,
            reason_code VARCHAR(48),
            result_task_id BIGINT REFERENCES r13_task_intents(id) ON DELETE RESTRICT,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            completed_at TIMESTAMPTZ,
            CONSTRAINT ck_r13_privacy_scope CHECK ((request_kind IN ('EXPORT','DELETE_ACCOUNT') AND subject_user_id IS NOT NULL AND organization_id IS NULL) OR (request_kind = 'CLOSE_ORGANIZATION' AND organization_id IS NOT NULL AND subject_user_id IS NULL)),
            CONSTRAINT ck_r13_privacy_kind CHECK (request_kind IN ('EXPORT','DELETE_ACCOUNT','CLOSE_ORGANIZATION')),
            CONSTRAINT ck_r13_privacy_state CHECK (state IN ('REQUESTED','PROCESSING','COMPLETED','REJECTED','FAILED_REVIEW','CANCELLED')),
            CONSTRAINT ck_r13_privacy_digest CHECK (payload_digest ~ '^[0-9a-f]{64}$'),
            CONSTRAINT ck_r13_privacy_version CHECK (state_version >= 1),
            CONSTRAINT ck_r13_privacy_key CHECK (btrim(idempotency_key) <> '' AND length(idempotency_key) <= 120),
            CONSTRAINT ck_r13_privacy_time CHECK (updated_at >= created_at AND (completed_at IS NULL OR completed_at >= created_at))
        )
        """,
        """
        CREATE TABLE r13_privacy_request_events (
            id BIGSERIAL PRIMARY KEY,
            request_id BIGINT NOT NULL REFERENCES r13_privacy_requests(id) ON DELETE RESTRICT,
            subject_user_id INTEGER REFERENCES users(id) ON DELETE RESTRICT,
            organization_id BIGINT REFERENCES organizations(id) ON DELETE RESTRICT,
            requested_by_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            actor_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            event_type VARCHAR(28) NOT NULL,
            from_state VARCHAR(28),
            to_state VARCHAR(28) NOT NULL,
            from_version INTEGER,
            to_version INTEGER NOT NULL,
            reason_code VARCHAR(40),
            occurred_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_r13_privacy_event_version UNIQUE (request_id, to_version),
            CONSTRAINT ck_r13_privacy_event_version CHECK (to_version >= 1 AND (from_version IS NULL OR from_version >= 1)),
            CONSTRAINT ck_r13_privacy_event_kind CHECK (event_type IN ('REQUESTED','PROCESSING','COMPLETED','REJECTED','FAILED_REVIEW','CANCELLED'))
        )
        """,
    )
    for statement in statements:
        connection.execute(text(statement))

    for statement in (
        "CREATE UNIQUE INDEX uq_r13_task_dedup ON r13_task_intents (task_kind, deduplication_key)",
        "CREATE UNIQUE INDEX uq_r13_task_effect ON r13_task_intents (handler_key, side_effect_key)",
        "CREATE INDEX ix_r13_task_claim ON r13_task_intents (state, next_attempt_at, id)",
        "CREATE INDEX ix_r13_task_lease ON r13_task_intents (lease_expires_at, state)",
        "CREATE INDEX ix_r13_task_owner ON r13_task_intents (user_id, organization_id, state)",
        "CREATE UNIQUE INDEX uq_r13_notification_source_user ON r13_notifications (source_task_id, user_id) WHERE source_task_id IS NOT NULL",
        "CREATE INDEX ix_r13_notification_user_state ON r13_notifications (user_id, state, created_at DESC)",
        "CREATE INDEX ix_r13_notification_org_state ON r13_notifications (organization_id, state, created_at DESC)",
        "CREATE UNIQUE INDEX uq_r13_privacy_request_identity ON r13_privacy_requests (requested_by_user_id, request_kind, idempotency_key)",
        "CREATE UNIQUE INDEX uq_r13_privacy_active_subject_kind ON r13_privacy_requests (subject_user_id, request_kind) WHERE subject_user_id IS NOT NULL AND state IN ('REQUESTED','PROCESSING')",
        "CREATE UNIQUE INDEX uq_r13_privacy_active_org_kind ON r13_privacy_requests (organization_id, request_kind) WHERE organization_id IS NOT NULL AND state IN ('REQUESTED','PROCESSING')",
        "CREATE INDEX ix_r13_privacy_user_state ON r13_privacy_requests (requested_by_user_id, state, updated_at)",
        "CREATE INDEX ix_r13_privacy_events_request ON r13_privacy_request_events (request_id, to_version)",
    ):
        connection.execute(text(statement))

    for statement in (
        """
        CREATE FUNCTION enforce_r13_task_identity() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'R13 task identity is immutable' USING ERRCODE = '55000'; END IF;
            IF NEW.id IS DISTINCT FROM OLD.id OR NEW.public_id IS DISTINCT FROM OLD.public_id OR NEW.task_kind IS DISTINCT FROM OLD.task_kind OR NEW.handler_key IS DISTINCT FROM OLD.handler_key OR NEW.deduplication_key IS DISTINCT FROM OLD.deduplication_key OR NEW.side_effect_key IS DISTINCT FROM OLD.side_effect_key OR NEW.aggregate_type IS DISTINCT FROM OLD.aggregate_type OR NEW.aggregate_id IS DISTINCT FROM OLD.aggregate_id OR NEW.user_id IS DISTINCT FROM OLD.user_id OR NEW.organization_id IS DISTINCT FROM OLD.organization_id OR NEW.created_at IS DISTINCT FROM OLD.created_at OR NEW.payload_digest IS DISTINCT FROM OLD.payload_digest OR NEW.max_attempts IS DISTINCT FROM OLD.max_attempts THEN
                RAISE EXCEPTION 'R13 task identity is immutable' USING ERRCODE = '55000';
            END IF;
            IF (NEW.payload_ciphertext IS DISTINCT FROM OLD.payload_ciphertext OR NEW.payload_key_version IS DISTINCT FROM OLD.payload_key_version) AND NOT (NEW.state IN ('SUCCEEDED','FAILED_REVIEW','RECONCILIATION_REQUIRED','CANCELLED') AND NEW.payload_ciphertext IS NULL AND NEW.payload_key_version IS NULL) THEN
                RAISE EXCEPTION 'R13 task payload is immutable until terminal erasure' USING ERRCODE = '55000';
            END IF;
            IF NEW.updated_at <= OLD.updated_at THEN RAISE EXCEPTION 'R13 task timestamp is stale' USING ERRCODE = '40001'; END IF;
            IF OLD.state IN ('SUCCEEDED','FAILED_REVIEW','RECONCILIATION_REQUIRED','CANCELLED') AND (NEW.result_digest IS DISTINCT FROM OLD.result_digest OR NEW.failure_class IS DISTINCT FROM OLD.failure_class OR NEW.outcome_code IS DISTINCT FROM OLD.outcome_code OR NEW.terminal_at IS DISTINCT FROM OLD.terminal_at) THEN
                RAISE EXCEPTION 'R13 terminal task evidence is immutable' USING ERRCODE = '55000';
            END IF;
            IF NOT (
                (OLD.state = 'QUEUED' AND NEW.state IN ('QUEUED','LEASED','CANCELLED')) OR
                (OLD.state = 'RETRY_WAIT' AND NEW.state IN ('RETRY_WAIT','LEASED','CANCELLED')) OR
                (OLD.state = 'LEASED' AND NEW.state IN ('LEASED','RETRY_WAIT','SUCCEEDED','FAILED_REVIEW','RECONCILIATION_REQUIRED','CANCELLED')) OR
                (OLD.state IN ('SUCCEEDED','FAILED_REVIEW','RECONCILIATION_REQUIRED','CANCELLED') AND NEW.state = OLD.state)
            ) THEN
                RAISE EXCEPTION 'R13 task state transition is invalid' USING ERRCODE = '40001';
            END IF;
            IF NEW.state IN ('SUCCEEDED','FAILED_REVIEW','RECONCILIATION_REQUIRED','CANCELLED') AND NEW.terminal_at IS NULL THEN
                RAISE EXCEPTION 'R13 terminal task requires terminal timestamp' USING ERRCODE = '40001';
            END IF;
            IF NEW.state NOT IN ('SUCCEEDED','FAILED_REVIEW','RECONCILIATION_REQUIRED','CANCELLED') AND NEW.terminal_at IS NOT NULL THEN
                RAISE EXCEPTION 'R13 active task cannot have terminal timestamp' USING ERRCODE = '40001';
            END IF;
            RETURN NEW;
        END; $$
        """,
        """
        CREATE FUNCTION enforce_r13_notification_identity() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'R13 notification evidence cannot be deleted' USING ERRCODE = '55000'; END IF;
            IF NEW.id IS DISTINCT FROM OLD.id OR NEW.public_id IS DISTINCT FROM OLD.public_id OR NEW.user_id IS DISTINCT FROM OLD.user_id OR NEW.organization_id IS DISTINCT FROM OLD.organization_id OR NEW.notification_kind IS DISTINCT FROM OLD.notification_kind OR NEW.template_code IS DISTINCT FROM OLD.template_code OR NEW.parameters IS DISTINCT FROM OLD.parameters OR NEW.source_task_id IS DISTINCT FROM OLD.source_task_id OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
                RAISE EXCEPTION 'R13 notification identity is immutable' USING ERRCODE = '55000';
            END IF;
            RETURN NEW;
        END; $$
        """,
        """
        CREATE FUNCTION enforce_r13_privacy_request_identity() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'R13 privacy request evidence cannot be deleted' USING ERRCODE = '55000'; END IF;
            IF NEW.id IS DISTINCT FROM OLD.id OR NEW.public_id IS DISTINCT FROM OLD.public_id OR NEW.subject_user_id IS DISTINCT FROM OLD.subject_user_id OR NEW.organization_id IS DISTINCT FROM OLD.organization_id OR NEW.request_kind IS DISTINCT FROM OLD.request_kind OR NEW.requested_by_user_id IS DISTINCT FROM OLD.requested_by_user_id OR NEW.idempotency_key IS DISTINCT FROM OLD.idempotency_key OR NEW.payload_digest IS DISTINCT FROM OLD.payload_digest OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
                RAISE EXCEPTION 'R13 privacy request identity is immutable' USING ERRCODE = '55000';
            END IF;
            IF NEW.updated_at <= OLD.updated_at OR NEW.state_version <> OLD.state_version + 1 THEN RAISE EXCEPTION 'R13 privacy request version is stale' USING ERRCODE = '40001'; END IF;
            RETURN NEW;
        END; $$
        """,
        """
        CREATE FUNCTION enforce_r13_privacy_request_event_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'R13 privacy request events are immutable' USING ERRCODE = '55000'; END; $$
        """,
    ):
        connection.execute(text(statement))
    for statement in (
        "CREATE TRIGGER trg_r13_task_identity BEFORE UPDATE OR DELETE ON r13_task_intents FOR EACH ROW EXECUTE FUNCTION enforce_r13_task_identity()",
        "CREATE TRIGGER trg_r13_notification_identity BEFORE UPDATE OR DELETE ON r13_notifications FOR EACH ROW EXECUTE FUNCTION enforce_r13_notification_identity()",
        "CREATE TRIGGER trg_r13_privacy_request_identity BEFORE UPDATE OR DELETE ON r13_privacy_requests FOR EACH ROW EXECUTE FUNCTION enforce_r13_privacy_request_identity()",
        "CREATE TRIGGER trg_r13_privacy_request_event_immutable BEFORE UPDATE OR DELETE ON r13_privacy_request_events FOR EACH ROW EXECUTE FUNCTION enforce_r13_privacy_request_event_immutable()",
    ):
        connection.execute(text(statement))


def downgrade(connection: Connection) -> None:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R13.1 migration requires PostgreSQL")
    tables = set(inspect(connection).get_table_names())
    if not set(_TABLES) <= tables:
        raise MigrationSafetyError("R13.1 downgrade blocked by incomplete schema")
    connection.execute(text("LOCK TABLE r13_task_intents, r13_notifications, r13_privacy_requests, r13_privacy_request_events IN SHARE ROW EXCLUSIVE MODE"))
    counts = [
        int(connection.execute(text(f'SELECT COUNT(*) FROM "{table}"')).scalar_one())
        for table in _TABLES
    ]
    if any(counts):
        raise MigrationSafetyError("R13.1 downgrade blocked because durable task, notification or privacy evidence exists")
    for statement in (
        "DROP TRIGGER trg_r13_privacy_request_event_immutable ON r13_privacy_request_events",
        "DROP TRIGGER trg_r13_privacy_request_identity ON r13_privacy_requests",
        "DROP TRIGGER trg_r13_notification_identity ON r13_notifications",
        "DROP TRIGGER trg_r13_task_identity ON r13_task_intents",
        "DROP FUNCTION enforce_r13_privacy_request_event_immutable()",
        "DROP FUNCTION enforce_r13_privacy_request_identity()",
        "DROP FUNCTION enforce_r13_notification_identity()",
        "DROP FUNCTION enforce_r13_task_identity()",
        "DROP TABLE r13_privacy_request_events",
        "DROP TABLE r13_privacy_requests",
        "DROP TABLE r13_notifications",
        "DROP TABLE r13_task_intents",
    ):
        connection.execute(text(statement))
