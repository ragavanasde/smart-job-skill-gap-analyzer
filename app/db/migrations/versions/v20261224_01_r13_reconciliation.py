"""R13.4 administrative reconciliation and processing-version boundary.

This migration is additive after migration 20.  It gives offline operators an
actor-bound command ledger and immutable decision evidence without reusing the
mutable payment-processing or legacy security-event tables.
"""

from __future__ import annotations

from sqlalchemy import Connection, inspect, text

from app.db.migrations.runner_types import MigrationSafetyError


VERSION = "20261224_01_r13_reconciliation"
DESCRIPTION = "Add actor-bound reconciliation commands and immutable decisions"

_TABLES = ("r13_reconciliation_commands", "r13_reconciliation_events")
_TRIGGERS = (
    "trg_r13_payment_processing_version",
    "trg_r13_reconciliation_command_identity",
    "trg_r13_reconciliation_event_immutable",
)
_FUNCTIONS = (
    "enforce_r13_payment_processing_version",
    "enforce_r13_reconciliation_command_identity",
    "enforce_r13_reconciliation_event_immutable",
)


def preflight(connection: Connection) -> dict[str, int]:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R13.4 migration requires PostgreSQL")
    tables = set(inspect(connection).get_table_names())
    routines = int(
        connection.execute(
            text(
                "SELECT COUNT(*) FROM pg_proc p "
                "JOIN pg_namespace n ON n.oid = p.pronamespace "
                "WHERE n.nspname = current_schema() AND p.proname IN "
                "('enforce_r13_payment_processing_version',"
                "'enforce_r13_reconciliation_command_identity',"
                "'enforce_r13_reconciliation_event_immutable')"
            )
        ).scalar_one()
    )
    return {
        "incompatible_schema": int(
            not {
                "users",
                "organizations",
                "subscriptions",
                "payment_events",
                "payment_event_processing",
                "r13_notifications",
            }
            <= tables
        ),
        "existing_r134_objects": len(tables & set(_TABLES)),
        "conflicting_r134_routines": routines,
    }


def _lock_and_assert_clean(connection: Connection) -> None:
    connection.execute(
        text(
            "LOCK TABLE users, organizations, subscriptions, payment_events, "
            "payment_event_processing, r13_notifications IN SHARE ROW EXCLUSIVE MODE"
        )
    )
    assessment = preflight(connection)
    if any(assessment.values()):
        categories = ", ".join(name for name, count in assessment.items() if count)
        raise MigrationSafetyError(f"R13.4 migration blocked after lock: {categories}")


def upgrade(connection: Connection) -> None:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R13.4 migration requires PostgreSQL")
    _lock_and_assert_clean(connection)
    statements = (
        "ALTER TABLE payment_events ADD CONSTRAINT uq_r13_payment_event_subscription UNIQUE (id, subscription_id)",
        "ALTER TABLE payment_event_processing ADD COLUMN state_version INTEGER NOT NULL DEFAULT 1",
        "ALTER TABLE payment_event_processing ADD CONSTRAINT ck_r13_processing_state_version CHECK (state_version >= 1)",
        "ALTER TABLE r13_notifications DROP CONSTRAINT ck_r13_notification_template",
        "ALTER TABLE r13_notifications ADD CONSTRAINT ck_r13_notification_template CHECK (template_code IN ('EMAIL_VERIFICATION_READY','PRIVACY_EXPORT_READY','PRIVACY_REQUEST_COMPLETED','ORGANIZATION_CLOSURE_REVIEW','ORGANIZATION_CLOSURE_COMPLETED','PAYMENT_RECONCILIATION_REQUIRED','RECONCILIATION_REVIEWED','SUBSCRIPTION_STATUS_UPDATED','SECURITY_NOTICE'))",
        """
        CREATE TABLE r13_reconciliation_commands (
            id BIGSERIAL PRIMARY KEY,
            public_id UUID NOT NULL UNIQUE,
            actor_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            user_id INTEGER REFERENCES users(id) ON DELETE RESTRICT,
            organization_id BIGINT REFERENCES organizations(id) ON DELETE RESTRICT,
            subscription_id BIGINT NOT NULL REFERENCES subscriptions(id) ON DELETE RESTRICT,
            payment_event_id BIGINT NOT NULL REFERENCES payment_events(id) ON DELETE RESTRICT,
            action_code VARCHAR(32) NOT NULL,
            reason_code VARCHAR(48) NOT NULL,
            expected_processing_state VARCHAR(28) NOT NULL,
            expected_processing_version INTEGER NOT NULL,
            idempotency_key VARCHAR(120) NOT NULL,
            payload_digest CHAR(64) NOT NULL,
            command_state VARCHAR(28) NOT NULL DEFAULT 'PENDING',
            command_version INTEGER NOT NULL DEFAULT 1,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            completed_at TIMESTAMPTZ,
            CONSTRAINT ck_r134_command_owner CHECK ((user_id IS NOT NULL) <> (organization_id IS NOT NULL)),
            CONSTRAINT ck_r134_command_action CHECK (action_code IN ('ACKNOWLEDGE','MARK_REVIEWED','KEEP_RECONCILIATION_REQUIRED','REJECT_EVIDENCE')),
            CONSTRAINT ck_r134_command_reason CHECK (btrim(reason_code) <> '' AND length(reason_code) <= 48),
            CONSTRAINT ck_r134_command_expected_state CHECK (expected_processing_state IN ('UNSEEN','PROCESSING','APPLIED','NOOP_STALE','RECONCILIATION_REQUIRED','REJECTED')),
            CONSTRAINT ck_r134_command_expected_version CHECK (expected_processing_version >= 1),
            CONSTRAINT ck_r134_command_key CHECK (idempotency_key = btrim(idempotency_key) AND idempotency_key ~ '^[A-Za-z0-9][A-Za-z0-9._:-]{7,119}$'),
            CONSTRAINT ck_r134_command_digest CHECK (payload_digest ~ '^[0-9a-f]{64}$'),
            CONSTRAINT ck_r134_command_state CHECK (command_state IN ('PENDING','APPLIED','REJECTED','RECONCILIATION_REQUIRED')),
            CONSTRAINT ck_r134_command_version CHECK (command_version >= 1),
            CONSTRAINT ck_r134_command_time CHECK (updated_at >= created_at AND (completed_at IS NULL OR completed_at >= created_at)),
            CONSTRAINT uq_r134_command_payment_identity UNIQUE (id, payment_event_id),
            CONSTRAINT uq_r134_command_subscription_identity UNIQUE (id, subscription_id),
            CONSTRAINT fk_r134_command_subscription_user FOREIGN KEY (subscription_id, user_id) REFERENCES subscriptions(id, user_id) ON DELETE RESTRICT,
            CONSTRAINT fk_r134_command_subscription_org FOREIGN KEY (subscription_id, organization_id) REFERENCES subscriptions(id, organization_id) ON DELETE RESTRICT,
            CONSTRAINT fk_r134_command_event_subscription FOREIGN KEY (payment_event_id, subscription_id) REFERENCES payment_events(id, subscription_id) ON DELETE RESTRICT
        )
        """,
        """
        CREATE TABLE r13_reconciliation_events (
            id BIGSERIAL PRIMARY KEY,
            command_id BIGINT NOT NULL REFERENCES r13_reconciliation_commands(id) ON DELETE RESTRICT,
            payment_event_id BIGINT NOT NULL REFERENCES payment_events(id) ON DELETE RESTRICT,
            subscription_id BIGINT NOT NULL REFERENCES subscriptions(id) ON DELETE RESTRICT,
            actor_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            event_type VARCHAR(32) NOT NULL,
            from_processing_state VARCHAR(28) NOT NULL,
            to_processing_state VARCHAR(28) NOT NULL,
            from_processing_version INTEGER NOT NULL,
            to_processing_version INTEGER NOT NULL,
            reason_code VARCHAR(48) NOT NULL,
            occurred_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT ck_r134_event_type CHECK (event_type IN ('ACKNOWLEDGED','REVIEWED','KEPT_RECONCILIATION_REQUIRED','EVIDENCE_REJECTED')),
            CONSTRAINT ck_r134_event_versions CHECK (from_processing_version >= 1 AND to_processing_version >= from_processing_version),
            CONSTRAINT uq_r134_event_command_version UNIQUE (command_id, to_processing_version),
            CONSTRAINT fk_r134_event_command_payment FOREIGN KEY (command_id, payment_event_id) REFERENCES r13_reconciliation_commands(id, payment_event_id) ON DELETE RESTRICT,
            CONSTRAINT fk_r134_event_command_subscription FOREIGN KEY (command_id, subscription_id) REFERENCES r13_reconciliation_commands(id, subscription_id) ON DELETE RESTRICT
        )
        """,
        "CREATE UNIQUE INDEX uq_r134_command_actor_key ON r13_reconciliation_commands (actor_user_id, idempotency_key)",
        "CREATE INDEX ix_r134_command_state ON r13_reconciliation_commands (command_state, updated_at, id)",
        "CREATE INDEX ix_r134_command_payment ON r13_reconciliation_commands (payment_event_id, created_at DESC)",
        "CREATE INDEX ix_r134_event_payment ON r13_reconciliation_events (payment_event_id, occurred_at DESC)",
        "CREATE INDEX ix_r134_event_subscription ON r13_reconciliation_events (subscription_id, occurred_at DESC)",
        """
        CREATE FUNCTION enforce_r13_payment_processing_version() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.payment_event_id IS DISTINCT FROM OLD.payment_event_id THEN
                RAISE EXCEPTION 'R13 payment processing identity is immutable' USING ERRCODE='55000';
            END IF;
            IF NEW.state_version <> OLD.state_version + 1 OR NEW.updated_at <= OLD.updated_at THEN
                RAISE EXCEPTION 'R13 payment processing version is stale' USING ERRCODE='40001';
            END IF;
            RETURN NEW;
        END; $$
        """,
        """
        CREATE FUNCTION enforce_r13_reconciliation_command_identity() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'R13 reconciliation command evidence cannot be deleted' USING ERRCODE='55000'; END IF;
            IF NEW.id IS DISTINCT FROM OLD.id OR NEW.public_id IS DISTINCT FROM OLD.public_id OR NEW.actor_user_id IS DISTINCT FROM OLD.actor_user_id OR NEW.user_id IS DISTINCT FROM OLD.user_id OR NEW.organization_id IS DISTINCT FROM OLD.organization_id OR NEW.subscription_id IS DISTINCT FROM OLD.subscription_id OR NEW.payment_event_id IS DISTINCT FROM OLD.payment_event_id OR NEW.action_code IS DISTINCT FROM OLD.action_code OR NEW.reason_code IS DISTINCT FROM OLD.reason_code OR NEW.expected_processing_state IS DISTINCT FROM OLD.expected_processing_state OR NEW.expected_processing_version IS DISTINCT FROM OLD.expected_processing_version OR NEW.idempotency_key IS DISTINCT FROM OLD.idempotency_key OR NEW.payload_digest IS DISTINCT FROM OLD.payload_digest OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
                RAISE EXCEPTION 'R13 reconciliation command identity is immutable' USING ERRCODE='55000';
            END IF;
            IF NEW.command_version <> OLD.command_version + 1 OR NEW.updated_at <= OLD.updated_at THEN
                RAISE EXCEPTION 'R13 reconciliation command version is stale' USING ERRCODE='40001';
            END IF;
            IF OLD.command_state <> 'PENDING' THEN
                RAISE EXCEPTION 'R13 reconciliation command terminal state is immutable' USING ERRCODE='55000';
            END IF;
            RETURN NEW;
        END; $$
        """,
        """
        CREATE FUNCTION enforce_r13_reconciliation_event_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'R13 reconciliation event evidence is immutable' USING ERRCODE='55000'; END; $$
        """,
        "CREATE TRIGGER trg_r13_payment_processing_version BEFORE UPDATE ON payment_event_processing FOR EACH ROW EXECUTE FUNCTION enforce_r13_payment_processing_version()",
        "CREATE TRIGGER trg_r13_reconciliation_command_identity BEFORE UPDATE OR DELETE ON r13_reconciliation_commands FOR EACH ROW EXECUTE FUNCTION enforce_r13_reconciliation_command_identity()",
        "CREATE TRIGGER trg_r13_reconciliation_event_immutable BEFORE UPDATE OR DELETE ON r13_reconciliation_events FOR EACH ROW EXECUTE FUNCTION enforce_r13_reconciliation_event_immutable()",
    )
    for statement in statements:
        connection.execute(text(statement))


def downgrade(connection: Connection) -> None:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R13.4 migration requires PostgreSQL")
    tables = set(inspect(connection).get_table_names())
    if not set(_TABLES) <= tables:
        raise MigrationSafetyError("R13.4 downgrade blocked by incomplete schema")
    connection.execute(text("LOCK TABLE r13_reconciliation_events, r13_reconciliation_commands, payment_event_processing, payment_events, r13_notifications IN SHARE ROW EXCLUSIVE MODE"))
    counts = [int(connection.execute(text(f'SELECT COUNT(*) FROM "{table}"')).scalar_one()) for table in _TABLES]
    processing_changes = int(connection.execute(text("SELECT COUNT(*) FROM payment_event_processing WHERE state_version <> 1")).scalar_one())
    if any(counts) or processing_changes:
        raise MigrationSafetyError("R13.4 downgrade blocked because reconciliation evidence or processing versions exist")
    for statement in (
        "DROP TRIGGER trg_r13_reconciliation_event_immutable ON r13_reconciliation_events",
        "DROP TRIGGER trg_r13_reconciliation_command_identity ON r13_reconciliation_commands",
        "DROP TRIGGER trg_r13_payment_processing_version ON payment_event_processing",
        "DROP FUNCTION enforce_r13_reconciliation_event_immutable()",
        "DROP FUNCTION enforce_r13_reconciliation_command_identity()",
        "DROP FUNCTION enforce_r13_payment_processing_version()",
        "DROP TABLE r13_reconciliation_events",
        "DROP TABLE r13_reconciliation_commands",
        "ALTER TABLE r13_notifications DROP CONSTRAINT ck_r13_notification_template",
        "ALTER TABLE r13_notifications ADD CONSTRAINT ck_r13_notification_template CHECK (template_code IN ('EMAIL_VERIFICATION_READY','PRIVACY_EXPORT_READY','ORGANIZATION_CLOSURE_REVIEW','PAYMENT_RECONCILIATION_REQUIRED','SECURITY_NOTICE'))",
        "ALTER TABLE payment_event_processing DROP CONSTRAINT ck_r13_processing_state_version",
        "ALTER TABLE payment_event_processing DROP COLUMN state_version",
        "ALTER TABLE payment_events DROP CONSTRAINT uq_r13_payment_event_subscription",
    ):
        connection.execute(text(statement))
