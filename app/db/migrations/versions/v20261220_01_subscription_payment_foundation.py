"""Add the R12.1 offline subscription and payment evidence foundation.

This migration deliberately contains no provider calls and exposes no payment
mutation API.  It adds only the server-owned plan catalog, subscription
identity/snapshots and the durable evidence/command ledgers needed by later
R12 batches.
"""

from __future__ import annotations

from sqlalchemy import Connection, inspect, text

from app.db.migrations.runner_types import MigrationSafetyError


VERSION = "20261220_01_subscription_payment_foundation"
DESCRIPTION = "Add offline subscription plans, ownership and payment evidence"

_TABLES = (
    "subscription_plans",
    "subscriptions",
    "payment_events",
    "payment_event_processing",
    "payment_reconciliation",
    "subscription_commands",
)
_TRIGGERS = (
    "trg_r121_subscription_plan_immutable",
    "trg_r121_subscription_state_guard",
    "trg_r121_payment_event_immutable",
    "trg_r121_subscription_command_identity",
)
_FUNCTIONS = (
    "enforce_r121_subscription_plan_immutable",
    "enforce_r121_subscription_state",
    "enforce_r121_payment_event_immutable",
    "enforce_r121_subscription_command_identity",
)
_PLAN_SEED = (
    ("00000000-0000-0000-0000-000000000121", "CANDIDATE", "FREE", "MONTH", 0,
     '["CORE_AUTH","RESUME_STORAGE","TARGET_GAP_ANALYSIS","JOB_DISCOVERY","JOB_APPLICATIONS","REQUIRED_ASSESSMENTS","ROADMAP_PROGRESS","CODING_PRACTICE","MOCK_INTERVIEW","LEARNING_RECOMMENDATIONS","CREDENTIAL_TRACKING"]'),
    ("00000000-0000-0000-0000-000000000122", "CANDIDATE", "PREMIUM", "MONTH", 19900,
     '["CORE_AUTH","RESUME_STORAGE","TARGET_GAP_ANALYSIS","JOB_DISCOVERY","JOB_APPLICATIONS","REQUIRED_ASSESSMENTS","ROADMAP_PROGRESS","CODING_PRACTICE","MOCK_INTERVIEW","LEARNING_RECOMMENDATIONS","CREDENTIAL_TRACKING","PREMIUM_HISTORY_VIEW"]'),
    ("00000000-0000-0000-0000-000000000221", "EMPLOYER", "FREE", "MONTH", 0,
     '["ORG_ONBOARDING","ORG_RBAC","JOB_DRAFTS","JOB_PUBLICATION","CONSENTED_RECRUITMENT","HUMAN_REVIEW"]'),
    ("00000000-0000-0000-0000-000000000222", "EMPLOYER", "PREMIUM", "MONTH", 99900,
     '["ORG_ONBOARDING","ORG_RBAC","JOB_DRAFTS","JOB_PUBLICATION","CONSENTED_RECRUITMENT","HUMAN_REVIEW","PREMIUM_OPERATIONAL_SUMMARIES"]'),
)


def _assessment() -> dict[str, int]:
    return {
        "incompatible_schema": 0,
        "existing_r121_objects": 0,
        "conflicting_r121_routines": 0,
    }


def _required_schema(connection: Connection) -> bool:
    tables = set(inspect(connection).get_table_names())
    return {"users", "organizations"} <= tables


def _routine_count(connection: Connection) -> int:
    return int(
        connection.execute(
            text(
                "SELECT COUNT(*) FROM pg_proc p "
                "JOIN pg_namespace n ON n.oid = p.pronamespace "
                "WHERE n.nspname = current_schema() AND p.proname IN "
                "('enforce_r121_subscription_plan_immutable', "
                "'enforce_r121_subscription_state', "
                "'enforce_r121_payment_event_immutable', "
                "'enforce_r121_subscription_command_identity')"
            )
        ).scalar_one()
    )


def preflight(connection: Connection) -> dict[str, int]:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R12.1 subscription migration requires PostgreSQL")
    result = _assessment()
    if not _required_schema(connection):
        result["incompatible_schema"] = 1
        return result
    tables = set(inspect(connection).get_table_names())
    result["existing_r121_objects"] = len(tables & set(_TABLES))
    result["conflicting_r121_routines"] = _routine_count(connection)
    return result


def _lock_and_assert_clean(connection: Connection) -> None:
    connection.execute(text("LOCK TABLE users, organizations IN SHARE ROW EXCLUSIVE MODE"))
    assessment = preflight(connection)
    if any(assessment.values()):
        categories = ", ".join(key for key, value in assessment.items() if value)
        raise MigrationSafetyError(f"R12.1 migration blocked after lock: {categories}")


def upgrade(connection: Connection) -> None:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R12.1 subscription migration requires PostgreSQL")
    _lock_and_assert_clean(connection)

    statements = (
        """
        CREATE TABLE subscription_plans (
            id BIGSERIAL PRIMARY KEY,
            public_id UUID NOT NULL UNIQUE,
            audience VARCHAR(12) NOT NULL,
            tier VARCHAR(12) NOT NULL,
            "interval" VARCHAR(10) NOT NULL,
            currency CHAR(3) NOT NULL DEFAULT 'INR',
            amount_minor BIGINT NOT NULL,
            version INTEGER NOT NULL DEFAULT 1,
            feature_keys JSONB NOT NULL DEFAULT '[]'::jsonb,
            active BOOLEAN NOT NULL DEFAULT TRUE,
            effective_from TIMESTAMPTZ NOT NULL,
            effective_until TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_r121_plan_identity UNIQUE (audience, tier, "interval", currency, version),
            CONSTRAINT uq_r121_plan_id_audience UNIQUE (id, audience),
            CONSTRAINT ck_r121_plan_audience CHECK (audience IN ('CANDIDATE', 'EMPLOYER')),
            CONSTRAINT ck_r121_plan_tier CHECK (tier IN ('FREE', 'PREMIUM')),
            CONSTRAINT ck_r121_plan_interval CHECK ("interval" IN ('MONTH', 'YEAR')),
            CONSTRAINT ck_r121_plan_currency CHECK (currency = 'INR'),
            CONSTRAINT ck_r121_plan_amount CHECK (amount_minor >= 0),
            CONSTRAINT ck_r121_plan_free_price CHECK (tier <> 'FREE' OR amount_minor = 0),
            CONSTRAINT ck_r121_plan_version CHECK (version >= 1),
            CONSTRAINT ck_r121_plan_features CHECK (jsonb_typeof(feature_keys) = 'array' AND jsonb_array_length(feature_keys) BETWEEN 1 AND 40),
            CONSTRAINT ck_r121_plan_time CHECK (updated_at >= created_at AND (effective_until IS NULL OR effective_until > effective_from))
        )
        """,
        """
        CREATE TABLE subscriptions (
            id BIGSERIAL PRIMARY KEY,
            public_id UUID NOT NULL UNIQUE,
            audience VARCHAR(12) NOT NULL,
            user_id INTEGER REFERENCES users(id) ON DELETE RESTRICT,
            organization_id BIGINT REFERENCES organizations(id) ON DELETE RESTRICT,
            plan_id BIGINT NOT NULL,
            plan_version INTEGER NOT NULL,
            currency CHAR(3) NOT NULL,
            amount_minor BIGINT NOT NULL,
            "interval" VARCHAR(10) NOT NULL,
            status VARCHAR(28) NOT NULL DEFAULT 'PENDING',
            provider_key VARCHAR(40),
            provider_subscription_id VARCHAR(180),
            provider_checkout_id VARCHAR(180),
            period_start TIMESTAMPTZ,
            period_end TIMESTAMPTZ,
            cancel_at_period_end BOOLEAN NOT NULL DEFAULT FALSE,
            state_version INTEGER NOT NULL DEFAULT 1,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_r121_subscription_id_user UNIQUE (id, user_id),
            CONSTRAINT uq_r121_subscription_id_org UNIQUE (id, organization_id),
            CONSTRAINT fk_r121_subscription_plan_audience FOREIGN KEY (plan_id, audience)
                REFERENCES subscription_plans(id, audience) ON DELETE RESTRICT,
            CONSTRAINT ck_r121_subscription_audience CHECK (audience IN ('CANDIDATE', 'EMPLOYER')),
            CONSTRAINT ck_r121_subscription_owner CHECK ((audience = 'CANDIDATE' AND user_id IS NOT NULL AND organization_id IS NULL) OR (audience = 'EMPLOYER' AND organization_id IS NOT NULL AND user_id IS NULL)),
            CONSTRAINT ck_r121_subscription_status CHECK (status IN ('PENDING','ACTIVE','PAST_DUE','CANCEL_AT_PERIOD_END','EXPIRED','REVOKED','RECONCILIATION_REQUIRED')),
            CONSTRAINT ck_r121_subscription_snapshot CHECK (plan_version >= 1 AND currency = 'INR' AND amount_minor >= 0 AND "interval" IN ('MONTH','YEAR')),
            CONSTRAINT ck_r121_subscription_period CHECK ((period_start IS NULL AND period_end IS NULL) OR (period_start IS NOT NULL AND period_end IS NOT NULL AND period_end > period_start)),
            CONSTRAINT ck_r121_subscription_time CHECK (updated_at >= created_at)
        )
        """,
        """
        CREATE TABLE payment_events (
            id BIGSERIAL PRIMARY KEY,
            provider_key VARCHAR(40) NOT NULL,
            provider_event_id VARCHAR(180) NOT NULL,
            provider_checkout_id VARCHAR(180),
            provider_payment_id VARCHAR(180),
            provider_subscription_id VARCHAR(180),
            subscription_id BIGINT REFERENCES subscriptions(id) ON DELETE RESTRICT,
            event_kind VARCHAR(28) NOT NULL,
            payload_digest CHAR(64) NOT NULL,
            causal_parent_event_id BIGINT REFERENCES payment_events(id) ON DELETE RESTRICT,
            provider_revision BIGINT,
            amount_minor BIGINT,
            currency CHAR(3),
            occurred_at TIMESTAMPTZ NOT NULL,
            received_at TIMESTAMPTZ NOT NULL,
            verification_state VARCHAR(16) NOT NULL,
            CONSTRAINT uq_r121_payment_event UNIQUE (provider_key, provider_event_id),
            CONSTRAINT ck_r121_payment_event_kind CHECK (event_kind IN ('CHECKOUT_CREATED','AUTHORIZED','CAPTURED','FAILED','REVERSED','REFUND_PARTIAL','REFUND_FULL','CHARGEBACK_PENDING','CHARGEBACK_CONFIRMED')),
            CONSTRAINT ck_r121_payment_event_digest CHECK (payload_digest ~ '^[0-9a-f]{64}$'),
            CONSTRAINT ck_r121_payment_event_amount CHECK (amount_minor IS NULL OR amount_minor >= 0),
            CONSTRAINT ck_r121_payment_event_revision CHECK (provider_revision IS NULL OR provider_revision >= 0),
            CONSTRAINT ck_r121_payment_event_currency CHECK (currency IS NULL OR currency = 'INR'),
            CONSTRAINT ck_r121_payment_event_state CHECK (verification_state IN ('VERIFIED','REJECTED','CONFLICT'))
        )
        """,
        """
        CREATE TABLE payment_event_processing (
            payment_event_id BIGINT PRIMARY KEY REFERENCES payment_events(id) ON DELETE RESTRICT,
            state VARCHAR(28) NOT NULL DEFAULT 'UNSEEN',
            attempt_count INTEGER NOT NULL DEFAULT 0,
            last_error_code VARCHAR(80),
            applied_state_version INTEGER,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT ck_r121_processing_state CHECK (state IN ('UNSEEN','PROCESSING','APPLIED','NOOP_STALE','RECONCILIATION_REQUIRED','REJECTED')),
            CONSTRAINT ck_r121_processing_attempts CHECK (attempt_count >= 0),
            CONSTRAINT ck_r121_processing_version CHECK (applied_state_version IS NULL OR applied_state_version >= 1),
            CONSTRAINT ck_r121_processing_time CHECK (updated_at >= created_at)
        )
        """,
        """
        CREATE TABLE payment_reconciliation (
            id BIGSERIAL PRIMARY KEY,
            payment_event_id BIGINT NOT NULL REFERENCES payment_events(id) ON DELETE RESTRICT,
            provider_key VARCHAR(40) NOT NULL,
            provider_payment_id VARCHAR(180) NOT NULL,
            captured_minor BIGINT NOT NULL DEFAULT 0,
            refunded_minor BIGINT NOT NULL DEFAULT 0,
            reversed_minor BIGINT NOT NULL DEFAULT 0,
            currency CHAR(3) NOT NULL DEFAULT 'INR',
            payment_state VARCHAR(28) NOT NULL,
            last_causal_sequence BIGINT NOT NULL DEFAULT 0,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_r121_reconciliation_payment UNIQUE (provider_key, provider_payment_id),
            CONSTRAINT uq_r121_reconciliation_event UNIQUE (payment_event_id),
            CONSTRAINT ck_r121_reconciliation_amounts CHECK (captured_minor >= 0 AND refunded_minor >= 0 AND reversed_minor >= 0 AND refunded_minor + reversed_minor <= captured_minor),
            CONSTRAINT ck_r121_reconciliation_currency CHECK (currency = 'INR'),
            CONSTRAINT ck_r121_reconciliation_state CHECK (payment_state IN ('CAPTURED','PARTIALLY_REFUNDED','REFUNDED','REVERSED','CHARGEBACK_PENDING','CHARGEBACK_CONFIRMED','RECONCILIATION_REQUIRED')),
            CONSTRAINT ck_r121_reconciliation_sequence CHECK (last_causal_sequence >= 0),
            CONSTRAINT ck_r121_reconciliation_time CHECK (updated_at >= created_at)
        )
        """,
        """
        CREATE TABLE subscription_commands (
            id BIGSERIAL PRIMARY KEY,
            public_id UUID NOT NULL UNIQUE,
            user_id INTEGER REFERENCES users(id) ON DELETE RESTRICT,
            organization_id BIGINT REFERENCES organizations(id) ON DELETE RESTRICT,
            actor_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            operation VARCHAR(16) NOT NULL,
            idempotency_key VARCHAR(120) NOT NULL,
            payload_hash CHAR(64) NOT NULL,
            subscription_id BIGINT REFERENCES subscriptions(id) ON DELETE RESTRICT,
            provider_reference VARCHAR(180),
            command_state VARCHAR(24) NOT NULL DEFAULT 'CREATED',
            result_state_version INTEGER,
            created_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT fk_r121_command_candidate_subscription FOREIGN KEY (subscription_id, user_id)
                REFERENCES subscriptions(id, user_id) ON DELETE RESTRICT,
            CONSTRAINT fk_r121_command_employer_subscription FOREIGN KEY (subscription_id, organization_id)
                REFERENCES subscriptions(id, organization_id) ON DELETE RESTRICT,
            CONSTRAINT ck_r121_command_owner CHECK ((user_id IS NOT NULL AND organization_id IS NULL) OR (user_id IS NULL AND organization_id IS NOT NULL)),
            CONSTRAINT ck_r121_command_operation CHECK (operation IN ('CHECKOUT','CANCEL','RESUME','REFUND')),
            CONSTRAINT ck_r121_command_key CHECK (idempotency_key = btrim(idempotency_key) AND idempotency_key ~ '^[A-Za-z0-9][A-Za-z0-9._:-]{7,119}$'),
            CONSTRAINT ck_r121_command_hash CHECK (payload_hash ~ '^[0-9a-f]{64}$'),
            CONSTRAINT ck_r121_command_state CHECK (command_state IN ('CREATED','PROVIDER_REQUESTED','SUCCEEDED','FAILED','UNKNOWN')),
            CONSTRAINT ck_r121_command_result CHECK (result_state_version IS NULL OR result_state_version >= 1),
            CONSTRAINT ck_r121_command_time CHECK (updated_at >= created_at)
        )
        """,
    )
    for statement in statements:
        connection.execute(text(statement))

    for statement in (
        "CREATE UNIQUE INDEX uq_r121_subscription_current_user ON subscriptions (user_id) WHERE user_id IS NOT NULL AND status IN ('PENDING','ACTIVE','PAST_DUE','CANCEL_AT_PERIOD_END','RECONCILIATION_REQUIRED')",
        "CREATE UNIQUE INDEX uq_r121_subscription_current_org ON subscriptions (organization_id) WHERE organization_id IS NOT NULL AND status IN ('PENDING','ACTIVE','PAST_DUE','CANCEL_AT_PERIOD_END','RECONCILIATION_REQUIRED')",
        "CREATE UNIQUE INDEX uq_r121_subscription_provider_subscription ON subscriptions (provider_key, provider_subscription_id) WHERE provider_key IS NOT NULL AND provider_subscription_id IS NOT NULL",
        "CREATE UNIQUE INDEX uq_r121_subscription_provider_checkout ON subscriptions (provider_key, provider_checkout_id) WHERE provider_key IS NOT NULL AND provider_checkout_id IS NOT NULL",
        "CREATE UNIQUE INDEX uq_r121_payment_checkout_identity ON payment_events (provider_key, provider_checkout_id) WHERE provider_checkout_id IS NOT NULL",
        "CREATE UNIQUE INDEX uq_r121_payment_payment_identity ON payment_events (provider_key, provider_payment_id) WHERE provider_payment_id IS NOT NULL",
        "CREATE UNIQUE INDEX uq_r121_payment_subscription_identity ON payment_events (provider_key, provider_subscription_id) WHERE provider_subscription_id IS NOT NULL",
        "CREATE UNIQUE INDEX uq_r121_command_user_key ON subscription_commands (user_id, actor_user_id, operation, idempotency_key) WHERE user_id IS NOT NULL",
        "CREATE UNIQUE INDEX uq_r121_command_org_key ON subscription_commands (organization_id, actor_user_id, operation, idempotency_key) WHERE organization_id IS NOT NULL",
        "CREATE INDEX ix_r121_subscription_owner_status ON subscriptions (user_id, status, period_end)",
        "CREATE INDEX ix_r121_subscription_org_status ON subscriptions (organization_id, status, period_end)",
        "CREATE INDEX ix_r121_payment_events_subscription ON payment_events (subscription_id, received_at)",
    ):
        connection.execute(text(statement))

    for statement in (
        f"""
        CREATE FUNCTION enforce_r121_subscription_plan_immutable() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'subscription plans are immutable; create a new version' USING ERRCODE = '55000';
            END IF;
            IF NEW IS DISTINCT FROM OLD THEN
                RAISE EXCEPTION 'subscription plans are immutable; create a new version' USING ERRCODE = '55000';
            END IF;
            RETURN NEW;
        END;
        $$
        """,
        """
        CREATE FUNCTION enforce_r121_subscription_state() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'subscription evidence cannot be deleted' USING ERRCODE = '55000';
            END IF;
            IF NEW.id IS DISTINCT FROM OLD.id OR NEW.public_id IS DISTINCT FROM OLD.public_id
               OR NEW.audience IS DISTINCT FROM OLD.audience OR NEW.user_id IS DISTINCT FROM OLD.user_id
               OR NEW.organization_id IS DISTINCT FROM OLD.organization_id OR NEW.plan_id IS DISTINCT FROM OLD.plan_id
               OR NEW.plan_version IS DISTINCT FROM OLD.plan_version OR NEW.currency IS DISTINCT FROM OLD.currency
               OR NEW.amount_minor IS DISTINCT FROM OLD.amount_minor OR NEW."interval" IS DISTINCT FROM OLD."interval"
               OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
                RAISE EXCEPTION 'subscription ownership and price snapshot are immutable' USING ERRCODE = '55000';
            END IF;
            IF OLD.status IN ('EXPIRED','REVOKED') AND NEW.status IS DISTINCT FROM OLD.status THEN
                RAISE EXCEPTION 'terminal subscription state cannot change' USING ERRCODE = '40001';
            END IF;
            IF NEW.state_version <> OLD.state_version + 1 OR NEW.updated_at <= OLD.updated_at THEN
                RAISE EXCEPTION 'subscription version is stale' USING ERRCODE = '40001';
            END IF;
            RETURN NEW;
        END;
        $$
        """,
        """
        CREATE FUNCTION enforce_r121_payment_event_immutable() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'payment evidence is immutable' USING ERRCODE = '55000';
        END;
        $$
        """,
        """
        CREATE FUNCTION enforce_r121_subscription_command_identity() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.id IS DISTINCT FROM OLD.id OR NEW.public_id IS DISTINCT FROM OLD.public_id
               OR NEW.user_id IS DISTINCT FROM OLD.user_id OR NEW.organization_id IS DISTINCT FROM OLD.organization_id
               OR NEW.actor_user_id IS DISTINCT FROM OLD.actor_user_id OR NEW.operation IS DISTINCT FROM OLD.operation
               OR NEW.idempotency_key IS DISTINCT FROM OLD.idempotency_key OR NEW.payload_hash IS DISTINCT FROM OLD.payload_hash
               OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
                RAISE EXCEPTION 'subscription command identity is immutable' USING ERRCODE = '55000';
            END IF;
            IF NEW.updated_at <= OLD.updated_at THEN
                RAISE EXCEPTION 'subscription command update timestamp is stale' USING ERRCODE = '40001';
            END IF;
            RETURN NEW;
        END;
        $$
        """,
    ):
        connection.execute(text(statement))

    for statement in (
        "CREATE TRIGGER trg_r121_subscription_plan_immutable BEFORE UPDATE OR DELETE ON subscription_plans FOR EACH ROW EXECUTE FUNCTION enforce_r121_subscription_plan_immutable()",
        "CREATE TRIGGER trg_r121_subscription_state_guard BEFORE UPDATE OR DELETE ON subscriptions FOR EACH ROW EXECUTE FUNCTION enforce_r121_subscription_state()",
        "CREATE TRIGGER trg_r121_payment_event_immutable BEFORE UPDATE OR DELETE ON payment_events FOR EACH ROW EXECUTE FUNCTION enforce_r121_payment_event_immutable()",
        "CREATE TRIGGER trg_r121_subscription_command_identity BEFORE UPDATE OR DELETE ON subscription_commands FOR EACH ROW EXECUTE FUNCTION enforce_r121_subscription_command_identity()",
    ):
        connection.execute(text(statement))

    now = connection.execute(text("SELECT CURRENT_TIMESTAMP")).scalar_one()
    for public_id, audience, tier, interval, amount, features in _PLAN_SEED:
        connection.execute(
            text(
                "INSERT INTO subscription_plans "
                "(public_id, audience, tier, \"interval\", currency, amount_minor, version, feature_keys, active, effective_from, created_at, updated_at) "
                "VALUES (:public_id, :audience, :tier, :interval, 'INR', :amount, 1, CAST(:features AS jsonb), TRUE, :now, :now, :now)"
            ),
            {"public_id": public_id, "audience": audience, "tier": tier, "interval": interval, "amount": amount, "features": features, "now": now},
        )


def downgrade(connection: Connection) -> None:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R12.1 subscription migration requires PostgreSQL")
    tables = set(inspect(connection).get_table_names())
    if not set(_TABLES) <= tables:
        raise MigrationSafetyError("R12.1 downgrade blocked by incomplete schema")
    connection.execute(text("LOCK TABLE subscription_plans, subscriptions, payment_events, payment_event_processing, payment_reconciliation, subscription_commands IN SHARE ROW EXCLUSIVE MODE"))
    counts = {
        table: int(connection.execute(text(f'SELECT COUNT(*) FROM "{table}"')).scalar_one())
        for table in _TABLES
    }
    expected = {(audience, tier, interval, amount) for _, audience, tier, interval, amount, _ in _PLAN_SEED}
    actual = {
        tuple(row)
        for row in connection.execute(
            text('SELECT audience, tier, "interval", amount_minor FROM subscription_plans')
        ).all()
    }
    if any(counts[table] for table in _TABLES[1:]) or actual != expected:
        raise MigrationSafetyError("R12.1 downgrade blocked because subscription evidence or catalog changes exist")
    for statement in (
        "DROP TRIGGER trg_r121_subscription_command_identity ON subscription_commands",
        "DROP TRIGGER trg_r121_payment_event_immutable ON payment_events",
        "DROP TRIGGER trg_r121_subscription_state_guard ON subscriptions",
        "DROP TRIGGER trg_r121_subscription_plan_immutable ON subscription_plans",
        "DROP FUNCTION enforce_r121_subscription_command_identity()",
        "DROP FUNCTION enforce_r121_payment_event_immutable()",
        "DROP FUNCTION enforce_r121_subscription_state()",
        "DROP FUNCTION enforce_r121_subscription_plan_immutable()",
        "DROP TABLE subscription_commands",
        "DROP TABLE payment_reconciliation",
        "DROP TABLE payment_event_processing",
        "DROP TABLE payment_events",
        "DROP TABLE subscriptions",
        "DROP TABLE subscription_plans",
    ):
        connection.execute(text(statement))
