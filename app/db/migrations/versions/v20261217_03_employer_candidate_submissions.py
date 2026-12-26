"""Add consented candidate submissions and revocable disclosure evidence."""

from __future__ import annotations

from sqlalchemy import Connection, inspect, text

from app.db.migrations.runner_types import MigrationSafetyError


VERSION = "20261217_03_employer_candidate_submissions"
DESCRIPTION = "Add consented employer candidate submissions"

_TABLES = (
    "employer_job_submissions",
    "employer_job_submission_disclosures",
    "employer_job_submission_events",
    "employer_job_submission_idempotency",
)
_RESUME_KEY = "uq_r103_resume_history_owner_digest"
_SUBMISSION_FUNCTION = "enforce_employer_job_submission_update"
_DISCLOSURE_FUNCTION = "enforce_employer_job_submission_disclosure"
_IMMUTABLE_FUNCTION = "enforce_employer_job_submission_evidence_immutable"


def _assessment() -> dict[str, int]:
    return {
        "incompatible_schema": 0,
        "existing_r103_objects": 0,
        "conflicting_r103_routines": 0,
    }


def _required_schema(connection: Connection) -> bool:
    inspector = inspect(connection)
    tables = set(inspector.get_table_names())
    required = {
        "users",
        "jobs",
        "job_applications",
        "resume_history",
        "organizations",
        "employer_job_publications",
    }
    if not required <= tables:
        return False
    resume_columns = {
        column["name"] for column in inspector.get_columns("resume_history")
    }
    publication_columns = {
        column["name"]
        for column in inspector.get_columns("employer_job_publications")
    }
    return {"id", "user_id", "content_hash", "storage_state"} <= resume_columns and {
        "id",
        "organization_id",
        "draft_id",
        "job_id",
        "lifecycle_status",
        "eligibility_verified_at",
    } <= publication_columns


def _routine_count(connection: Connection) -> int:
    return int(
        connection.execute(
            text(
                "SELECT COUNT(*) FROM pg_proc procedure "
                "JOIN pg_namespace namespace ON namespace.oid = procedure.pronamespace "
                "WHERE namespace.nspname = current_schema() "
                "AND procedure.proname IN "
                "(:submission_function, :disclosure_function, :immutable_function)"
            ),
            {
                "submission_function": _SUBMISSION_FUNCTION,
                "disclosure_function": _DISCLOSURE_FUNCTION,
                "immutable_function": _IMMUTABLE_FUNCTION,
            },
        ).scalar_one()
    )


def preflight(connection: Connection) -> dict[str, int]:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R10.3 candidate submission migration requires PostgreSQL")
    result = _assessment()
    if not _required_schema(connection):
        result["incompatible_schema"] = 1
        return result
    inspector = inspect(connection)
    tables = set(inspector.get_table_names())
    existing_key = any(
        item["name"] == _RESUME_KEY
        for item in inspector.get_unique_constraints("resume_history")
    )
    result["existing_r103_objects"] = len(tables & set(_TABLES)) + int(existing_key)
    result["conflicting_r103_routines"] = _routine_count(connection)
    return result


def _lock_and_assert_clean(connection: Connection) -> None:
    connection.execute(
        text(
            "LOCK TABLE organizations, employer_job_publications, jobs, users, "
            "job_applications, resume_history IN SHARE ROW EXCLUSIVE MODE"
        )
    )
    assessment = preflight(connection)
    if any(assessment.values()):
        categories = ", ".join(key for key, value in assessment.items() if value)
        raise MigrationSafetyError(
            f"R10.3 candidate submission migration blocked after lock: {categories}"
        )


def upgrade(connection: Connection) -> None:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R10.3 candidate submission migration requires PostgreSQL")
    _lock_and_assert_clean(connection)
    connection.execute(
        text(
            "ALTER TABLE resume_history ADD CONSTRAINT "
            f"{_RESUME_KEY} UNIQUE (id, user_id, content_hash)"
        )
    )
    statements = (
        """
        CREATE TABLE employer_job_submissions (
            id BIGSERIAL PRIMARY KEY,
            public_id UUID NOT NULL,
            organization_id BIGINT NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
            publication_id BIGINT NOT NULL,
            draft_id BIGINT NOT NULL,
            job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE RESTRICT,
            candidate_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            status VARCHAR(20) NOT NULL,
            state_version INTEGER NOT NULL,
            consent_policy_version VARCHAR(40) NOT NULL,
            consent_scopes JSONB NOT NULL,
            material_kind VARCHAR(24) NOT NULL,
            selected_resume_history_id_at_consent INTEGER,
            material_digest VARCHAR(64) NOT NULL,
            candidate_application_id_at_consent INTEGER,
            consented_at TIMESTAMP WITH TIME ZONE NOT NULL,
            withdrawn_at TIMESTAMP WITH TIME ZONE,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT fk_r103_submissions_publication FOREIGN KEY
                (organization_id, publication_id, draft_id, job_id)
                REFERENCES employer_job_publications
                    (organization_id, id, draft_id, job_id) ON DELETE RESTRICT,
            CONSTRAINT uq_r103_submissions_public_id UNIQUE (public_id),
            CONSTRAINT uq_r103_submissions_identity UNIQUE
                (organization_id, publication_id, candidate_user_id),
            CONSTRAINT uq_r103_submissions_job_candidate UNIQUE
                (organization_id, job_id, candidate_user_id),
            CONSTRAINT uq_r103_submissions_org_id_candidate UNIQUE
                (organization_id, id, candidate_user_id),
            CONSTRAINT uq_r103_submissions_event_identity UNIQUE
                (organization_id, id, publication_id, job_id, candidate_user_id),
            CONSTRAINT ck_r103_submissions_status CHECK
                (status IN ('ACTIVE', 'WITHDRAWN')),
            CONSTRAINT ck_r103_submissions_version CHECK (state_version >= 1),
            CONSTRAINT ck_r103_submissions_policy CHECK
                (consent_policy_version = btrim(consent_policy_version) AND
                 consent_policy_version ~ '^[A-Za-z0-9][A-Za-z0-9._-]{2,39}$'),
            CONSTRAINT ck_r103_submissions_scopes CHECK
                (jsonb_typeof(consent_scopes) = 'array' AND
                 ((material_kind = 'SELECTED_RESUME' AND
                    consent_scopes =
                        '["identity_contact", "selected_resume"]'::jsonb) OR
                  (material_kind = 'BOUNDED_PROFILE' AND
                    consent_scopes =
                        '["identity_contact", "bounded_profile"]'::jsonb))),
            CONSTRAINT ck_r103_submissions_material CHECK
                (((material_kind = 'SELECTED_RESUME') =
                    (selected_resume_history_id_at_consent IS NOT NULL)) AND
                 material_digest ~ '^[0-9a-f]{64}$'),
            CONSTRAINT ck_r103_submissions_state_time CHECK
                (updated_at >= created_at AND consented_at = created_at AND
                 ((status = 'ACTIVE' AND withdrawn_at IS NULL) OR
                  (status = 'WITHDRAWN' AND withdrawn_at IS NOT NULL AND
                    withdrawn_at >= consented_at AND updated_at = withdrawn_at)))
        )
        """,
        """
        CREATE TABLE employer_job_submission_disclosures (
            id BIGSERIAL PRIMARY KEY,
            organization_id BIGINT NOT NULL,
            submission_id BIGINT NOT NULL,
            candidate_user_id INTEGER NOT NULL,
            disclosure_payload JSONB NOT NULL,
            material_kind VARCHAR(24) NOT NULL,
            resume_history_id INTEGER,
            resume_content_hash VARCHAR(64),
            payload_hash VARCHAR(64) NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT fk_r103_disclosures_submission FOREIGN KEY
                (organization_id, submission_id, candidate_user_id)
                REFERENCES employer_job_submissions
                    (organization_id, id, candidate_user_id) ON DELETE RESTRICT,
            CONSTRAINT fk_r103_disclosures_resume FOREIGN KEY
                (resume_history_id, candidate_user_id, resume_content_hash)
                REFERENCES resume_history (id, user_id, content_hash)
                ON DELETE CASCADE,
            CONSTRAINT uq_r103_disclosures_submission UNIQUE (submission_id),
            CONSTRAINT ck_r103_disclosures_payload CHECK
                (jsonb_typeof(disclosure_payload) = 'object' AND
                 octet_length(disclosure_payload::text) <= 32768 AND
                 disclosure_payload ? 'display_name' AND
                 disclosure_payload ? 'contact_email' AND
                 (disclosure_payload - ARRAY['display_name', 'contact_email',
                    'headline', 'skills']::text[]) = '{}'::jsonb AND
                 jsonb_typeof(disclosure_payload -> 'display_name') = 'string' AND
                 jsonb_typeof(disclosure_payload -> 'contact_email') = 'string' AND
                 length(disclosure_payload ->> 'display_name') BETWEEN 1 AND 120 AND
                 length(disclosure_payload ->> 'contact_email') BETWEEN 3 AND 254 AND
                 (NOT (disclosure_payload ? 'headline') OR
                    (jsonb_typeof(disclosure_payload -> 'headline') = 'string' AND
                     length(disclosure_payload ->> 'headline') BETWEEN 1 AND 160)) AND
                 (NOT (disclosure_payload ? 'skills') OR
                    (jsonb_typeof(disclosure_payload -> 'skills') = 'array' AND
                     jsonb_array_length(disclosure_payload -> 'skills') <= 50))),
            CONSTRAINT ck_r103_disclosures_material CHECK
                ((material_kind = 'SELECTED_RESUME' AND
                    resume_history_id IS NOT NULL AND
                    resume_content_hash ~ '^[0-9a-f]{64}$') OR
                 (material_kind = 'BOUNDED_PROFILE' AND
                    resume_history_id IS NULL AND resume_content_hash IS NULL)),
            CONSTRAINT ck_r103_disclosures_hash CHECK
                (payload_hash ~ '^[0-9a-f]{64}$')
        )
        """,
        """
        CREATE TABLE employer_job_submission_events (
            id BIGSERIAL PRIMARY KEY,
            organization_id BIGINT NOT NULL,
            submission_id BIGINT NOT NULL,
            publication_id BIGINT NOT NULL,
            job_id INTEGER NOT NULL,
            candidate_user_id INTEGER NOT NULL,
            actor_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            event_type VARCHAR(20) NOT NULL,
            from_status VARCHAR(20),
            to_status VARCHAR(20) NOT NULL,
            from_version INTEGER,
            to_version INTEGER NOT NULL,
            consent_policy_version VARCHAR(40) NOT NULL,
            consent_scopes JSONB NOT NULL,
            material_kind VARCHAR(24) NOT NULL,
            selected_resume_history_id_at_consent INTEGER,
            material_digest VARCHAR(64) NOT NULL,
            candidate_application_id_at_consent INTEGER,
            payload_hash VARCHAR(64) NOT NULL,
            occurred_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT fk_r103_events_submission FOREIGN KEY
                (organization_id, submission_id, publication_id, job_id,
                    candidate_user_id)
                REFERENCES employer_job_submissions
                    (organization_id, id, publication_id, job_id,
                     candidate_user_id) ON DELETE RESTRICT,
            CONSTRAINT uq_r103_events_version UNIQUE (submission_id, to_version),
            CONSTRAINT ck_r103_events_type CHECK
                (event_type IN ('CONSENTED', 'WITHDRAWN')),
            CONSTRAINT ck_r103_events_status CHECK
                (to_status IN ('ACTIVE', 'WITHDRAWN') AND
                 (from_status IS NULL OR from_status = 'ACTIVE')),
            CONSTRAINT ck_r103_events_version CHECK
                ((event_type = 'CONSENTED' AND from_status IS NULL AND
                    from_version IS NULL AND to_status = 'ACTIVE' AND
                    to_version = 1) OR
                 (event_type = 'WITHDRAWN' AND from_status = 'ACTIVE' AND
                    from_version >= 1 AND to_status = 'WITHDRAWN' AND
                    to_version = from_version + 1)),
            CONSTRAINT ck_r103_events_hashes CHECK
                (material_digest ~ '^[0-9a-f]{64}$' AND
                 payload_hash ~ '^[0-9a-f]{64}$')
        )
        """,
        """
        CREATE TABLE employer_job_submission_idempotency (
            id BIGSERIAL PRIMARY KEY,
            organization_id BIGINT NOT NULL,
            candidate_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            operation VARCHAR(20) NOT NULL,
            idempotency_key VARCHAR(100) NOT NULL,
            payload_hash VARCHAR(64) NOT NULL,
            submission_id BIGINT NOT NULL,
            result_state_version INTEGER NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT fk_r103_idempotency_submission FOREIGN KEY
                (organization_id, submission_id, candidate_user_id)
                REFERENCES employer_job_submissions
                    (organization_id, id, candidate_user_id) ON DELETE RESTRICT,
            CONSTRAINT uq_r103_idempotency_key UNIQUE
                (organization_id, candidate_user_id, operation, idempotency_key),
            CONSTRAINT ck_r103_idempotency_operation CHECK
                (operation IN ('SUBMIT', 'WITHDRAW')),
            CONSTRAINT ck_r103_idempotency_key CHECK
                (idempotency_key = btrim(idempotency_key) AND
                 idempotency_key ~ '^[A-Za-z0-9][A-Za-z0-9._:-]{7,99}$'),
            CONSTRAINT ck_r103_idempotency_hash CHECK
                (payload_hash ~ '^[0-9a-f]{64}$'),
            CONSTRAINT ck_r103_idempotency_version CHECK
                (result_state_version >= 1)
        )
        """,
    )
    for statement in statements:
        connection.execute(text(statement))
    for statement in (
        "CREATE INDEX ix_r103_submissions_candidate_time "
        "ON employer_job_submissions (candidate_user_id, created_at DESC)",
        "CREATE INDEX ix_r103_submissions_org_status "
        "ON employer_job_submissions (organization_id, status, id)",
        "CREATE INDEX ix_r103_events_submission_time "
        "ON employer_job_submission_events (submission_id, occurred_at)",
        "CREATE INDEX ix_r103_idempotency_submission "
        "ON employer_job_submission_idempotency (submission_id, created_at)",
    ):
        connection.execute(text(statement))

    connection.execute(
        text(
            f"""
            CREATE FUNCTION {_SUBMISSION_FUNCTION}() RETURNS trigger
            LANGUAGE plpgsql AS $$
            BEGIN
                IF TG_OP = 'DELETE' THEN
                    RAISE EXCEPTION 'employer job submission evidence must be preserved'
                        USING ERRCODE = '55000';
                END IF;
                IF NEW.id IS DISTINCT FROM OLD.id
                   OR NEW.public_id IS DISTINCT FROM OLD.public_id
                   OR NEW.organization_id IS DISTINCT FROM OLD.organization_id
                   OR NEW.publication_id IS DISTINCT FROM OLD.publication_id
                   OR NEW.draft_id IS DISTINCT FROM OLD.draft_id
                   OR NEW.job_id IS DISTINCT FROM OLD.job_id
                   OR NEW.candidate_user_id IS DISTINCT FROM OLD.candidate_user_id
                   OR NEW.consent_policy_version IS DISTINCT FROM OLD.consent_policy_version
                   OR NEW.consent_scopes IS DISTINCT FROM OLD.consent_scopes
                   OR NEW.material_kind IS DISTINCT FROM OLD.material_kind
                   OR NEW.selected_resume_history_id_at_consent IS DISTINCT FROM
                        OLD.selected_resume_history_id_at_consent
                   OR NEW.material_digest IS DISTINCT FROM OLD.material_digest
                   OR NEW.candidate_application_id_at_consent IS DISTINCT FROM
                        OLD.candidate_application_id_at_consent
                   OR NEW.consented_at IS DISTINCT FROM OLD.consented_at
                   OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
                    RAISE EXCEPTION 'employer job submission identity is immutable'
                        USING ERRCODE = '55000';
                END IF;
                IF OLD.status <> 'ACTIVE' OR NEW.status <> 'WITHDRAWN'
                   OR NEW.state_version <> OLD.state_version + 1
                   OR OLD.withdrawn_at IS NOT NULL OR NEW.withdrawn_at IS NULL
                   OR NEW.updated_at <> NEW.withdrawn_at
                   OR NEW.updated_at <= OLD.updated_at THEN
                    RAISE EXCEPTION 'invalid employer job submission transition'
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
            CREATE FUNCTION {_DISCLOSURE_FUNCTION}() RETURNS trigger
            LANGUAGE plpgsql AS $$
            DECLARE parent_status VARCHAR(20);
            DECLARE parent_kind VARCHAR(24);
            DECLARE parent_digest VARCHAR(64);
            DECLARE skill JSONB;
            BEGIN
                IF TG_OP = 'UPDATE' THEN
                    RAISE EXCEPTION 'employer job disclosure is immutable'
                        USING ERRCODE = '55000';
                END IF;
                IF TG_OP = 'INSERT' THEN
                    IF NEW.disclosure_payload ? 'skills' THEN
                        FOR skill IN
                            SELECT value FROM jsonb_array_elements(
                                NEW.disclosure_payload -> 'skills'
                            )
                        LOOP
                            IF jsonb_typeof(skill) IS DISTINCT FROM 'string'
                               OR length(skill #>> '{{}}') NOT BETWEEN 1 AND 80
                               OR skill #>> '{{}}' IS DISTINCT FROM
                                    btrim(skill #>> '{{}}') THEN
                                RAISE EXCEPTION 'invalid disclosure skills payload'
                                    USING ERRCODE = '23514';
                            END IF;
                        END LOOP;
                    END IF;
                    SELECT status, material_kind, material_digest
                      INTO parent_status, parent_kind, parent_digest
                      FROM employer_job_submissions
                     WHERE id = NEW.submission_id
                       AND organization_id = NEW.organization_id
                       AND candidate_user_id = NEW.candidate_user_id;
                    IF parent_status IS DISTINCT FROM 'ACTIVE'
                       OR parent_kind IS DISTINCT FROM NEW.material_kind
                       OR (NEW.material_kind = 'SELECTED_RESUME' AND
                           parent_digest IS DISTINCT FROM NEW.resume_content_hash)
                       OR (NEW.material_kind = 'BOUNDED_PROFILE' AND
                           parent_digest IS DISTINCT FROM NEW.payload_hash) THEN
                        RAISE EXCEPTION 'disclosure does not match active consent'
                            USING ERRCODE = '23514';
                    END IF;
                END IF;
                IF TG_OP = 'DELETE' THEN
                    RETURN OLD;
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
                RAISE EXCEPTION 'employer job submission evidence is immutable'
                    USING ERRCODE = '55000';
            END;
            $$
            """
        )
    )
    connection.execute(
        text(
            "CREATE TRIGGER trg_employer_job_submissions_preserve "
            "BEFORE UPDATE OR DELETE ON employer_job_submissions FOR EACH ROW "
            f"EXECUTE FUNCTION {_SUBMISSION_FUNCTION}()"
        )
    )
    connection.execute(
        text(
            "CREATE TRIGGER trg_employer_job_submission_disclosures_preserve "
            "BEFORE INSERT OR UPDATE OR DELETE ON employer_job_submission_disclosures "
            f"FOR EACH ROW EXECUTE FUNCTION {_DISCLOSURE_FUNCTION}()"
        )
    )
    for table_name in (
        "employer_job_submission_events",
        "employer_job_submission_idempotency",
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
        raise MigrationSafetyError("R10.3 candidate submission migration requires PostgreSQL")
    inspector = inspect(connection)
    tables = set(inspector.get_table_names())
    if not set(_TABLES) <= tables:
        raise MigrationSafetyError("R10.3 downgrade blocked by incomplete submission schema")
    connection.execute(
        text(
            "LOCK TABLE employer_job_submissions, employer_job_submission_disclosures, "
            "employer_job_submission_events, employer_job_submission_idempotency, "
            "resume_history IN SHARE ROW EXCLUSIVE MODE"
        )
    )
    populated = sum(
        int(connection.execute(text(f'SELECT COUNT(*) FROM "{table_name}"')).scalar_one())
        for table_name in _TABLES
    )
    if populated:
        raise MigrationSafetyError(
            "R10.3 downgrade blocked because candidate submission evidence exists"
        )
    connection.execute(text("DROP TABLE employer_job_submission_idempotency"))
    connection.execute(text("DROP TABLE employer_job_submission_events"))
    connection.execute(text("DROP TABLE employer_job_submission_disclosures"))
    connection.execute(text("DROP TABLE employer_job_submissions"))
    connection.execute(
        text(f"ALTER TABLE resume_history DROP CONSTRAINT {_RESUME_KEY}")
    )
    connection.execute(text(f"DROP FUNCTION {_IMMUTABLE_FUNCTION}()"))
    connection.execute(text(f"DROP FUNCTION {_DISCLOSURE_FUNCTION}()"))
    connection.execute(text(f"DROP FUNCTION {_SUBMISSION_FUNCTION}()"))
