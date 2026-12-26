"""R13.2 privacy export and candidate deletion foundation.

This is an additive, PostgreSQL-only boundary.  It records private artifact
metadata, subject access generations and disposition evidence; application
routes and workers are added only after the schema is verified.
"""

from __future__ import annotations

from sqlalchemy import Connection, inspect, text

from app.db.migrations.runner_types import MigrationSafetyError


VERSION = "20261222_01_r13_privacy_export_deletion"
DESCRIPTION = "Add R13 privacy artifact, subject fencing and disposition evidence"

_TABLES = (
    "r13_privacy_subject_states",
    "r13_privacy_artifacts",
    "r13_privacy_disposition_events",
)
_TRIGGERS = (
    "trg_r13_privacy_subject_identity",
    "trg_r13_privacy_artifact_identity",
    "trg_r13_privacy_disposition_immutable",
    "trg_r13_privacy_task_generation",
    "trg_r13_user_subject_state",
)
_FUNCTIONS = (
    "enforce_r13_privacy_subject_identity",
    "enforce_r13_privacy_artifact_identity",
    "enforce_r13_privacy_disposition_immutable",
    "enforce_r13_privacy_task_generation",
    "ensure_r13_subject_state",
)


def preflight(connection: Connection) -> dict[str, int]:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R13.2 migration requires PostgreSQL")
    tables = set(inspect(connection).get_table_names())
    result = {
        "incompatible_schema": 0,
        "existing_r13_20_objects": len(tables & set(_TABLES)),
        "missing_r13_1_schema": int(
            not {"users", "r13_task_intents", "r13_privacy_requests", "r13_privacy_request_events"}
            <= tables
        ),
        "existing_r13_20_column": 0,
        "invalid_r13_20_idempotency": 0,
        "conflicting_routines": 0,
    }
    if "r13_task_intents" in tables:
        columns = {item["name"] for item in inspect(connection).get_columns("r13_task_intents")}
        result["existing_r13_20_column"] = int("subject_access_generation" in columns)
    if result["missing_r13_1_schema"]:
        result["incompatible_schema"] = 1
    if "r13_privacy_requests" in tables:
        result["invalid_r13_20_idempotency"] = int(connection.execute(text(
            "SELECT COUNT(*) FROM r13_privacy_requests "
            "WHERE idempotency_key !~ '^[A-Za-z0-9][A-Za-z0-9._:-]{7,119}$' "
            "OR idempotency_key <> btrim(idempotency_key)"
        )).scalar_one())
    routine_count = connection.execute(
        text(
            "SELECT COUNT(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
            "WHERE n.nspname=current_schema() AND p.proname IN "
            "('enforce_r13_privacy_subject_identity','enforce_r13_privacy_artifact_identity',"
            "'enforce_r13_privacy_disposition_immutable','enforce_r13_privacy_task_generation',"
            "'ensure_r13_subject_state')"
        )
    ).scalar_one()
    result["conflicting_routines"] = int(routine_count)
    return result


def _lock_and_assert_clean(connection: Connection) -> None:
    connection.execute(
        text("LOCK TABLE users, r13_task_intents, r13_privacy_requests IN SHARE ROW EXCLUSIVE MODE")
    )
    assessment = preflight(connection)
    if any(assessment.values()):
        categories = ", ".join(key for key, value in assessment.items() if value)
        raise MigrationSafetyError(f"R13.2 migration blocked after lock: {categories}")


def upgrade(connection: Connection) -> None:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R13.2 migration requires PostgreSQL")
    _lock_and_assert_clean(connection)
    statements = (
        "ALTER TABLE r13_privacy_requests ADD COLUMN receipt_digest CHAR(64)",
        "ALTER TABLE r13_privacy_requests ADD COLUMN receipt_version INTEGER",
        "ALTER TABLE r13_privacy_requests DROP CONSTRAINT ck_r13_privacy_key",
        "ALTER TABLE r13_privacy_requests ADD CONSTRAINT ck_r13_privacy_key CHECK (idempotency_key = btrim(idempotency_key) AND idempotency_key ~ '^[A-Za-z0-9][A-Za-z0-9._:-]{7,119}$')",
        "ALTER TABLE r13_task_intents ADD COLUMN subject_access_generation BIGINT",
        "ALTER TABLE r13_task_intents DROP CONSTRAINT ck_r13_task_kind",
        "ALTER TABLE r13_task_intents ADD CONSTRAINT ck_r13_task_kind CHECK (task_kind IN ('EMAIL_NOTIFICATION','PRIVACY_EXPORT','RESUME_PURGE','ORGANIZATION_CLOSURE','PAYMENT_RECONCILIATION_REMINDER','DELETE_ACCOUNT'))",
        "ALTER TABLE r13_task_intents ADD CONSTRAINT ck_r13_task_generation CHECK (subject_access_generation IS NULL OR subject_access_generation >= 0)",
        "ALTER TABLE r13_task_intents ADD CONSTRAINT uq_r13_task_id_user UNIQUE (id, user_id)",
        "ALTER TABLE r13_privacy_requests ADD CONSTRAINT uq_r13_privacy_request_id_subject UNIQUE (id, subject_user_id)",
        "ALTER TABLE r13_privacy_requests ADD CONSTRAINT ck_r13_privacy_receipt CHECK ((receipt_digest IS NULL AND receipt_version IS NULL) OR (receipt_digest ~ '^[0-9a-f]{64}$' AND receipt_version >= 1))",
        "ALTER TABLE r13_privacy_requests ADD CONSTRAINT ck_r13_privacy_completed_receipt CHECK (state = 'COMPLETED' OR (receipt_digest IS NULL AND receipt_version IS NULL))",
        """
        CREATE TABLE r13_privacy_subject_states (
            subject_user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE RESTRICT,
            state VARCHAR(28) NOT NULL DEFAULT 'ACTIVE',
            state_version INTEGER NOT NULL DEFAULT 1,
            access_generation BIGINT NOT NULL DEFAULT 0,
            current_request_id BIGINT,
            requested_at TIMESTAMPTZ,
            updated_at TIMESTAMPTZ NOT NULL,
            completed_at TIMESTAMPTZ,
            CONSTRAINT ck_r13_subject_state CHECK (state IN ('ACTIVE','DELETION_REQUESTED','DELETION_PROCESSING','DELETED_RESTRICTED','DELETION_FAILED_REVIEW')),
            CONSTRAINT ck_r13_subject_version CHECK (state_version >= 1 AND access_generation >= 0),
            CONSTRAINT ck_r13_subject_times CHECK (updated_at >= COALESCE(requested_at, updated_at) AND (completed_at IS NULL OR completed_at >= COALESCE(requested_at, updated_at)))
        )
        """,
        """
        CREATE TABLE r13_privacy_artifacts (
            id BIGSERIAL PRIMARY KEY,
            public_id UUID NOT NULL UNIQUE,
            request_id BIGINT NOT NULL,
            subject_user_id INTEGER NOT NULL,
            task_id BIGINT NOT NULL,
            artifact_version INTEGER NOT NULL,
            format VARCHAR(12) NOT NULL,
            storage_backend VARCHAR(24) NOT NULL,
            storage_key VARCHAR(255) NOT NULL,
            content_digest CHAR(64) NOT NULL,
            byte_size INTEGER NOT NULL,
            state VARCHAR(20) NOT NULL DEFAULT 'PENDING_WRITE',
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            expires_at TIMESTAMPTZ NOT NULL,
            cleaned_at TIMESTAMPTZ,
            CONSTRAINT fk_r13_artifact_request_subject FOREIGN KEY (request_id, subject_user_id) REFERENCES r13_privacy_requests(id, subject_user_id) ON DELETE RESTRICT,
            CONSTRAINT fk_r13_artifact_task_subject FOREIGN KEY (task_id, subject_user_id) REFERENCES r13_task_intents(id, user_id) ON DELETE RESTRICT,
            CONSTRAINT ck_r13_artifact_format CHECK (format = 'JSON'),
            CONSTRAINT ck_r13_artifact_backend CHECK (storage_backend IN ('PRIVATE_LOCAL','PRIVATE_S3')),
            CONSTRAINT ck_r13_artifact_state CHECK (state IN ('PENDING_WRITE','READY','CLEANUP_PENDING','CLEANED','FAILED','EXPIRED')),
            CONSTRAINT ck_r13_artifact_digest CHECK (content_digest ~ '^[0-9a-f]{64}$'),
            CONSTRAINT ck_r13_artifact_size CHECK (byte_size BETWEEN 1 AND 10485760),
            CONSTRAINT ck_r13_artifact_key CHECK (btrim(storage_key) <> '' AND length(storage_key) <= 255),
            CONSTRAINT ck_r13_artifact_time CHECK (updated_at >= created_at AND expires_at > created_at AND (cleaned_at IS NULL OR cleaned_at >= created_at))
        )
        """,
        """
        CREATE TABLE r13_privacy_disposition_events (
            id BIGSERIAL PRIMARY KEY,
            request_id BIGINT NOT NULL,
            subject_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            event_version INTEGER NOT NULL,
            component_code VARCHAR(48) NOT NULL,
            disposition VARCHAR(24) NOT NULL,
            evidence_digest CHAR(64),
            row_count INTEGER,
            occurred_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT fk_r13_disposition_request_subject FOREIGN KEY (request_id, subject_user_id) REFERENCES r13_privacy_requests(id, subject_user_id) ON DELETE RESTRICT,
            CONSTRAINT ck_r13_disposition_component CHECK (component_code IN ('USERS','EMAIL_IDENTITIES','SESSIONS_RECOVERY','RESUMES_OBJECTS','LEARNING_PROGRESS','APPLICATIONS','CREDENTIALS','SUBMISSIONS_DISCLOSURES','SUBSCRIPTIONS_PAYMENTS','SECURITY_EVIDENCE','NOTIFICATIONS_TASKS','PRIVACY_REQUESTS')),
            CONSTRAINT ck_r13_disposition_kind CHECK (disposition IN ('DELETED','REVOKED','ANONYMIZED','RETAINED_MINIMAL','BLOCKED_REVIEW')),
            CONSTRAINT ck_r13_disposition_version CHECK (event_version >= 1),
            CONSTRAINT ck_r13_disposition_digest CHECK (evidence_digest IS NULL OR evidence_digest ~ '^[0-9a-f]{64}$'),
            CONSTRAINT ck_r13_disposition_count CHECK (row_count IS NULL OR row_count >= 0),
            CONSTRAINT uq_r13_disposition_event UNIQUE (request_id, event_version, component_code)
        )
        """,
        "CREATE UNIQUE INDEX uq_r13_subject_request ON r13_privacy_subject_states(current_request_id, subject_user_id) WHERE current_request_id IS NOT NULL",
        "CREATE UNIQUE INDEX uq_r13_artifact_request_version ON r13_privacy_artifacts(request_id, artifact_version)",
        "CREATE UNIQUE INDEX uq_r13_artifact_storage_key ON r13_privacy_artifacts(storage_backend, storage_key)",
        "CREATE INDEX ix_r13_artifact_subject_state ON r13_privacy_artifacts(subject_user_id, state, expires_at)",
        "CREATE INDEX ix_r13_disposition_request ON r13_privacy_disposition_events(request_id, event_version)",
        "ALTER TABLE r13_privacy_subject_states ADD CONSTRAINT fk_r13_subject_current_request FOREIGN KEY (current_request_id, subject_user_id) REFERENCES r13_privacy_requests(id, subject_user_id) ON DELETE RESTRICT",
        "ALTER TABLE r13_privacy_request_events ADD CONSTRAINT fk_r13_privacy_event_request_subject FOREIGN KEY (request_id, subject_user_id) REFERENCES r13_privacy_requests(id, subject_user_id) ON DELETE RESTRICT",
    )
    for statement in statements:
        connection.execute(text(statement))
    connection.execute(text("INSERT INTO r13_privacy_subject_states(subject_user_id, state, state_version, access_generation, updated_at) SELECT id, 'ACTIVE', 1, 0, CURRENT_TIMESTAMP FROM users ON CONFLICT (subject_user_id) DO NOTHING"))
    routines = (
        """
        CREATE FUNCTION enforce_r13_privacy_subject_identity() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'R13 subject state cannot be deleted' USING ERRCODE='55000'; END IF;
            IF NEW.subject_user_id IS DISTINCT FROM OLD.subject_user_id THEN RAISE EXCEPTION 'R13 subject identity is immutable' USING ERRCODE='55000'; END IF;
            IF NEW.updated_at <= OLD.updated_at OR NEW.state_version <> OLD.state_version + 1 OR NEW.access_generation < OLD.access_generation THEN RAISE EXCEPTION 'R13 subject state version is stale' USING ERRCODE='40001'; END IF;
            IF (OLD.state = 'ACTIVE' AND NEW.state NOT IN ('ACTIVE','DELETION_PROCESSING','DELETION_FAILED_REVIEW'))
               OR (OLD.state = 'DELETION_PROCESSING' AND NEW.state NOT IN ('DELETION_PROCESSING','DELETED_RESTRICTED','DELETION_FAILED_REVIEW'))
               OR (OLD.state = 'DELETION_FAILED_REVIEW' AND NEW.state <> 'DELETION_FAILED_REVIEW')
               OR (OLD.state = 'DELETED_RESTRICTED' AND NEW.state <> 'DELETED_RESTRICTED')
            THEN RAISE EXCEPTION 'R13 subject state transition is invalid' USING ERRCODE='40001'; END IF;
            IF OLD.state IN ('DELETED_RESTRICTED','DELETION_FAILED_REVIEW') AND NEW.state NOT IN (OLD.state, 'DELETION_FAILED_REVIEW') THEN RAISE EXCEPTION 'R13 deleted subject cannot reactivate' USING ERRCODE='55000'; END IF;
            RETURN NEW;
        END; $$
        """,
        """
        CREATE FUNCTION enforce_r13_privacy_artifact_identity() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'R13 privacy artifact cannot be deleted' USING ERRCODE='55000'; END IF;
            IF NEW.id IS DISTINCT FROM OLD.id OR NEW.public_id IS DISTINCT FROM OLD.public_id OR NEW.request_id IS DISTINCT FROM OLD.request_id OR NEW.subject_user_id IS DISTINCT FROM OLD.subject_user_id OR NEW.task_id IS DISTINCT FROM OLD.task_id OR NEW.artifact_version IS DISTINCT FROM OLD.artifact_version OR NEW.format IS DISTINCT FROM OLD.format OR NEW.storage_backend IS DISTINCT FROM OLD.storage_backend OR NEW.storage_key IS DISTINCT FROM OLD.storage_key OR NEW.content_digest IS DISTINCT FROM OLD.content_digest OR NEW.byte_size IS DISTINCT FROM OLD.byte_size OR NEW.created_at IS DISTINCT FROM OLD.created_at OR NEW.expires_at IS DISTINCT FROM OLD.expires_at THEN RAISE EXCEPTION 'R13 privacy artifact identity is immutable' USING ERRCODE='55000'; END IF;
            IF NEW.updated_at <= OLD.updated_at THEN RAISE EXCEPTION 'R13 privacy artifact timestamp is stale' USING ERRCODE='40001'; END IF;
            IF OLD.state = 'CLEANED' AND NEW.state <> 'CLEANED' THEN RAISE EXCEPTION 'R13 cleaned artifact cannot be restored' USING ERRCODE='55000'; END IF;
            IF OLD.state = 'READY' AND NEW.state NOT IN ('READY','EXPIRED','CLEANUP_PENDING') THEN RAISE EXCEPTION 'R13 artifact transition is invalid' USING ERRCODE='40001'; END IF;
            IF OLD.state = 'PENDING_WRITE' AND NEW.state NOT IN ('PENDING_WRITE','READY','FAILED','CLEANUP_PENDING') THEN RAISE EXCEPTION 'R13 artifact transition is invalid' USING ERRCODE='40001'; END IF;
            IF OLD.state = 'EXPIRED' AND NEW.state NOT IN ('EXPIRED','CLEANUP_PENDING') THEN RAISE EXCEPTION 'R13 artifact transition is invalid' USING ERRCODE='40001'; END IF;
            IF OLD.state = 'FAILED' AND NEW.state NOT IN ('FAILED','PENDING_WRITE','READY','CLEANUP_PENDING') THEN RAISE EXCEPTION 'R13 artifact transition is invalid' USING ERRCODE='40001'; END IF;
            IF OLD.state = 'CLEANUP_PENDING' AND NEW.state NOT IN ('CLEANUP_PENDING','CLEANED','FAILED') THEN RAISE EXCEPTION 'R13 artifact transition is invalid' USING ERRCODE='40001'; END IF;
            RETURN NEW;
        END; $$
        """,
        """
        CREATE FUNCTION enforce_r13_privacy_disposition_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'R13 disposition evidence is immutable' USING ERRCODE='55000'; END; $$
        """,
        """
        CREATE FUNCTION enforce_r13_privacy_task_generation() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.subject_access_generation IS DISTINCT FROM OLD.subject_access_generation THEN RAISE EXCEPTION 'R13 task generation is immutable' USING ERRCODE='55000'; END IF;
            RETURN NEW;
        END; $$
        """,
        """
        CREATE FUNCTION ensure_r13_subject_state() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            INSERT INTO r13_privacy_subject_states(subject_user_id, state, state_version, access_generation, updated_at)
            VALUES (NEW.id, 'ACTIVE', 1, 0, CURRENT_TIMESTAMP) ON CONFLICT (subject_user_id) DO NOTHING;
            RETURN NEW;
        END; $$
        """,
    )
    for routine in routines:
        connection.execute(text(routine))
    for trigger in (
        "CREATE TRIGGER trg_r13_privacy_subject_identity BEFORE UPDATE OR DELETE ON r13_privacy_subject_states FOR EACH ROW EXECUTE FUNCTION enforce_r13_privacy_subject_identity()",
        "CREATE TRIGGER trg_r13_privacy_artifact_identity BEFORE UPDATE OR DELETE ON r13_privacy_artifacts FOR EACH ROW EXECUTE FUNCTION enforce_r13_privacy_artifact_identity()",
        "CREATE TRIGGER trg_r13_privacy_disposition_immutable BEFORE UPDATE OR DELETE ON r13_privacy_disposition_events FOR EACH ROW EXECUTE FUNCTION enforce_r13_privacy_disposition_immutable()",
        "CREATE TRIGGER trg_r13_privacy_task_generation BEFORE UPDATE ON r13_task_intents FOR EACH ROW EXECUTE FUNCTION enforce_r13_privacy_task_generation()",
        "CREATE TRIGGER trg_r13_user_subject_state AFTER INSERT ON users FOR EACH ROW EXECUTE FUNCTION ensure_r13_subject_state()",
    ):
        connection.execute(text(trigger))


def downgrade(connection: Connection) -> None:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R13.2 migration requires PostgreSQL")
    tables = set(inspect(connection).get_table_names())
    if not set(_TABLES) <= tables:
        raise MigrationSafetyError("R13.2 downgrade blocked by incomplete schema")
    connection.execute(text("LOCK TABLE users, r13_task_intents, r13_privacy_requests, r13_privacy_subject_states, r13_privacy_artifacts, r13_privacy_disposition_events IN SHARE ROW EXCLUSIVE MODE"))
    # Subject rows are deterministically backfilled for every existing user,
    # so their mere presence is not evidence.  Default ACTIVE/generation-0
    # rows may be removed on an empty/default-only downgrade; artifacts and
    # disposition events are always meaningful evidence.
    evidence_counts = [
        int(connection.execute(text("SELECT COUNT(*) FROM r13_privacy_artifacts")).scalar_one()),
        int(connection.execute(text("SELECT COUNT(*) FROM r13_privacy_disposition_events")).scalar_one()),
    ]
    meaningful_subjects = int(connection.execute(text("SELECT COUNT(*) FROM r13_privacy_subject_states WHERE state <> 'ACTIVE' OR state_version <> 1 OR access_generation <> 0 OR current_request_id IS NOT NULL OR requested_at IS NOT NULL OR completed_at IS NOT NULL")).scalar_one())
    meaningful_tasks = int(connection.execute(text("SELECT COUNT(*) FROM r13_task_intents WHERE subject_access_generation IS NOT NULL")).scalar_one())
    meaningful_receipts = int(connection.execute(text("SELECT COUNT(*) FROM r13_privacy_requests WHERE receipt_digest IS NOT NULL OR receipt_version IS NOT NULL")).scalar_one())
    if any(evidence_counts) or meaningful_subjects or meaningful_tasks or meaningful_receipts:
        raise MigrationSafetyError("R13.2 downgrade blocked because privacy artifacts, states, receipts or task generations exist")
    for statement in (
        "DROP TRIGGER trg_r13_user_subject_state ON users",
        "DROP TRIGGER trg_r13_privacy_task_generation ON r13_task_intents",
        "DROP TRIGGER trg_r13_privacy_disposition_immutable ON r13_privacy_disposition_events",
        "DROP TRIGGER trg_r13_privacy_artifact_identity ON r13_privacy_artifacts",
        "DROP TRIGGER trg_r13_privacy_subject_identity ON r13_privacy_subject_states",
        "ALTER TABLE r13_privacy_request_events DROP CONSTRAINT fk_r13_privacy_event_request_subject",
        "DROP FUNCTION ensure_r13_subject_state()",
        "DROP FUNCTION enforce_r13_privacy_task_generation()",
        "DROP FUNCTION enforce_r13_privacy_disposition_immutable()",
        "DROP FUNCTION enforce_r13_privacy_artifact_identity()",
        "DROP FUNCTION enforce_r13_privacy_subject_identity()",
        "ALTER TABLE r13_privacy_subject_states DROP CONSTRAINT fk_r13_subject_current_request",
        "DROP TABLE r13_privacy_disposition_events",
        "DROP TABLE r13_privacy_artifacts",
        "DROP TABLE r13_privacy_subject_states",
        "ALTER TABLE r13_privacy_requests DROP CONSTRAINT ck_r13_privacy_completed_receipt",
        "ALTER TABLE r13_privacy_requests DROP CONSTRAINT ck_r13_privacy_receipt",
        "ALTER TABLE r13_privacy_requests DROP CONSTRAINT uq_r13_privacy_request_id_subject",
        "ALTER TABLE r13_privacy_requests DROP CONSTRAINT ck_r13_privacy_key",
        "ALTER TABLE r13_privacy_requests ADD CONSTRAINT ck_r13_privacy_key CHECK (btrim(idempotency_key) <> '' AND length(idempotency_key) <= 120)",
        "ALTER TABLE r13_privacy_requests DROP COLUMN receipt_version",
        "ALTER TABLE r13_privacy_requests DROP COLUMN receipt_digest",
        "ALTER TABLE r13_task_intents DROP CONSTRAINT uq_r13_task_id_user",
        "ALTER TABLE r13_task_intents DROP CONSTRAINT ck_r13_task_generation",
        "ALTER TABLE r13_task_intents DROP COLUMN subject_access_generation",
        "ALTER TABLE r13_task_intents DROP CONSTRAINT ck_r13_task_kind",
        "ALTER TABLE r13_task_intents ADD CONSTRAINT ck_r13_task_kind CHECK (task_kind IN ('EMAIL_NOTIFICATION','PRIVACY_EXPORT','RESUME_PURGE','ORGANIZATION_CLOSURE','PAYMENT_RECONCILIATION_REMINDER'))",
    ):
        connection.execute(text(statement))
