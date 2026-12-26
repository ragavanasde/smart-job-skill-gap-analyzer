"""Add tenant recruitment cases and immutable human-review evidence."""

from __future__ import annotations

from sqlalchemy import Connection, inspect, text

from app.db.migrations.runner_types import MigrationSafetyError


VERSION = "20261218_01_employer_recruitment_workspace"
DESCRIPTION = "Add tenant recruitment workspace and immutable review evidence"

_TABLES = (
    "employer_recruitment_cases",
    "employer_recruitment_events",
    "employer_recruitment_idempotency",
    "employer_recruitment_access_events",
)
_CASE_FUNCTION = "enforce_employer_recruitment_case_update"
_IMMUTABLE_FUNCTION = "enforce_employer_recruitment_evidence_immutable"


def _assessment() -> dict[str, int]:
    return {
        "incompatible_schema": 0,
        "existing_r104_objects": 0,
        "conflicting_r104_routines": 0,
        "invalid_submission_evidence": 0,
    }


def _required_schema(connection: Connection) -> bool:
    tables = set(inspect(connection).get_table_names())
    return {
        "users",
        "organizations",
        "organization_memberships",
        "employer_job_publications",
        "employer_job_submissions",
        "employer_job_submission_events",
    } <= tables


def _routine_count(connection: Connection) -> int:
    return int(
        connection.execute(
            text(
                "SELECT COUNT(*) FROM pg_proc procedure "
                "JOIN pg_namespace namespace ON namespace.oid = procedure.pronamespace "
                "WHERE namespace.nspname = current_schema() "
                "AND procedure.proname IN (:case_function, :immutable_function)"
            ),
            {
                "case_function": _CASE_FUNCTION,
                "immutable_function": _IMMUTABLE_FUNCTION,
            },
        ).scalar_one()
    )


def preflight(connection: Connection) -> dict[str, int]:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R10.4 recruitment migration requires PostgreSQL")
    result = _assessment()
    if not _required_schema(connection):
        result["incompatible_schema"] = 1
        return result
    tables = set(inspect(connection).get_table_names())
    result["existing_r104_objects"] = len(tables & set(_TABLES))
    result["conflicting_r104_routines"] = _routine_count(connection)
    result["invalid_submission_evidence"] = int(
        connection.execute(
            text(
                """
                SELECT COUNT(*)
                  FROM employer_job_submissions submission
             LEFT JOIN employer_job_submission_events event
                    ON event.submission_id = submission.id
                   AND event.organization_id = submission.organization_id
                   AND event.candidate_user_id = submission.candidate_user_id
                   AND event.event_type = 'CONSENTED'
                   AND event.to_version = 1
                 WHERE event.id IS NULL
                    OR event.actor_user_id <> submission.candidate_user_id
                    OR event.occurred_at <> submission.consented_at
                """
            )
        ).scalar_one()
    )
    return result


def _lock_and_assert_clean(connection: Connection) -> None:
    connection.execute(
        text(
            "LOCK TABLE organizations, organization_memberships, "
            "employer_job_publications, employer_job_submissions, "
            "employer_job_submission_events IN SHARE ROW EXCLUSIVE MODE"
        )
    )
    assessment = preflight(connection)
    if any(assessment.values()):
        categories = ", ".join(key for key, value in assessment.items() if value)
        raise MigrationSafetyError(
            f"R10.4 recruitment migration blocked after lock: {categories}"
        )


def upgrade(connection: Connection) -> None:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R10.4 recruitment migration requires PostgreSQL")
    _lock_and_assert_clean(connection)
    statements = (
        """
        CREATE TABLE employer_recruitment_cases (
            id BIGSERIAL PRIMARY KEY,
            public_id UUID NOT NULL,
            organization_id BIGINT NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
            submission_id BIGINT NOT NULL,
            publication_id BIGINT NOT NULL,
            job_id INTEGER NOT NULL,
            candidate_user_id INTEGER NOT NULL,
            current_stage VARCHAR(24) NOT NULL,
            state_version INTEGER NOT NULL,
            interview_at TIMESTAMP WITH TIME ZONE,
            interview_url VARCHAR(1000),
            interview_url_digest VARCHAR(64),
            interview_eligibility_verified_at TIMESTAMP WITH TIME ZONE,
            interview_publication_state_version INTEGER,
            frozen_at TIMESTAMP WITH TIME ZONE,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT fk_r104_cases_submission FOREIGN KEY
                (organization_id, submission_id, publication_id, job_id,
                 candidate_user_id)
                REFERENCES employer_job_submissions
                    (organization_id, id, publication_id, job_id,
                     candidate_user_id) ON DELETE RESTRICT,
            CONSTRAINT uq_r104_cases_public_id UNIQUE (public_id),
            CONSTRAINT uq_r104_cases_submission UNIQUE (submission_id),
            CONSTRAINT uq_r104_cases_org_id UNIQUE (organization_id, id),
            CONSTRAINT uq_r104_cases_org_id_submission UNIQUE
                (organization_id, id, submission_id),
            CONSTRAINT uq_r104_cases_event_identity UNIQUE
                (organization_id, id, submission_id, publication_id, job_id,
                 candidate_user_id),
            CONSTRAINT ck_r104_cases_stage CHECK
                (current_stage IN ('SUBMITTED', 'UNDER_REVIEW', 'SHORTLISTED',
                 'INTERVIEW', 'OFFER', 'HIRED', 'REJECTED')),
            CONSTRAINT ck_r104_cases_version CHECK (state_version >= 1),
            CONSTRAINT ck_r104_cases_interview CHECK
                ((interview_at IS NULL AND interview_url IS NULL AND
                  interview_url_digest IS NULL AND
                  interview_eligibility_verified_at IS NULL AND
                  interview_publication_state_version IS NULL) OR
                 (current_stage = 'INTERVIEW' AND interview_at IS NOT NULL AND
                  interview_eligibility_verified_at IS NOT NULL AND
                  interview_publication_state_version >= 1 AND
                  ((interview_url IS NULL AND interview_url_digest IS NULL) OR
                   (interview_url IS NOT NULL AND
                    interview_url_digest ~ '^[0-9a-f]{64}$')))),
            CONSTRAINT ck_r104_cases_time CHECK
                (updated_at >= created_at AND
                 (frozen_at IS NULL OR
                  (frozen_at >= created_at AND updated_at = frozen_at AND
                   interview_at IS NULL AND interview_url IS NULL AND
                   interview_url_digest IS NULL AND
                   interview_eligibility_verified_at IS NULL AND
                   interview_publication_state_version IS NULL)))
        )
        """,
        """
        CREATE TABLE employer_recruitment_events (
            id BIGSERIAL PRIMARY KEY,
            organization_id BIGINT NOT NULL,
            case_id BIGINT NOT NULL,
            submission_id BIGINT NOT NULL,
            publication_id BIGINT NOT NULL,
            job_id INTEGER NOT NULL,
            candidate_user_id INTEGER NOT NULL,
            actor_kind VARCHAR(20) NOT NULL,
            actor_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            actor_membership_id BIGINT,
            event_type VARCHAR(24) NOT NULL,
            from_stage VARCHAR(24),
            to_stage VARCHAR(24) NOT NULL,
            from_version INTEGER,
            to_version INTEGER NOT NULL,
            from_interview_at TIMESTAMP WITH TIME ZONE,
            to_interview_at TIMESTAMP WITH TIME ZONE,
            from_interview_url_digest VARCHAR(64),
            to_interview_url_digest VARCHAR(64),
            frozen_at TIMESTAMP WITH TIME ZONE,
            payload_hash VARCHAR(64) NOT NULL,
            occurred_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT fk_r104_events_case FOREIGN KEY
                (organization_id, case_id, submission_id, publication_id,
                 job_id, candidate_user_id)
                REFERENCES employer_recruitment_cases
                    (organization_id, id, submission_id, publication_id,
                     job_id, candidate_user_id) ON DELETE RESTRICT,
            CONSTRAINT fk_r104_events_actor_membership FOREIGN KEY
                (organization_id, actor_membership_id, actor_user_id)
                REFERENCES organization_memberships
                    (organization_id, id, user_id) ON DELETE RESTRICT,
            CONSTRAINT uq_r104_events_version UNIQUE (case_id, to_version),
            CONSTRAINT ck_r104_events_type CHECK
                (event_type IN ('SUBMITTED', 'STAGE_CHANGED',
                 'INTERVIEW_UPDATED', 'DISCLOSURE_REVOKED')),
            CONSTRAINT ck_r104_events_stage CHECK
                (to_stage IN ('SUBMITTED', 'UNDER_REVIEW', 'SHORTLISTED',
                 'INTERVIEW', 'OFFER', 'HIRED', 'REJECTED') AND
                 (from_stage IS NULL OR from_stage IN ('SUBMITTED',
                 'UNDER_REVIEW', 'SHORTLISTED', 'INTERVIEW', 'OFFER',
                 'HIRED', 'REJECTED'))),
            CONSTRAINT ck_r104_events_actor CHECK
                ((event_type IN ('SUBMITTED', 'DISCLOSURE_REVOKED') AND
                  actor_kind = 'CANDIDATE' AND actor_membership_id IS NULL AND
                  actor_user_id = candidate_user_id) OR
                 (event_type IN ('STAGE_CHANGED', 'INTERVIEW_UPDATED') AND
                  actor_kind = 'EMPLOYER' AND actor_membership_id IS NOT NULL)),
            CONSTRAINT ck_r104_events_version CHECK
                ((event_type = 'SUBMITTED' AND from_stage IS NULL AND
                  from_version IS NULL AND to_stage = 'SUBMITTED' AND
                  to_version = 1) OR
                 (event_type <> 'SUBMITTED' AND from_stage IS NOT NULL AND
                  from_version >= 1 AND to_version = from_version + 1)),
            CONSTRAINT ck_r104_events_hash CHECK
                (payload_hash ~ '^[0-9a-f]{64}$' AND
                 (from_interview_url_digest IS NULL OR
                  from_interview_url_digest ~ '^[0-9a-f]{64}$') AND
                 (to_interview_url_digest IS NULL OR
                  to_interview_url_digest ~ '^[0-9a-f]{64}$'))
        )
        """,
        """
        CREATE TABLE employer_recruitment_idempotency (
            id BIGSERIAL PRIMARY KEY,
            organization_id BIGINT NOT NULL,
            actor_user_id INTEGER NOT NULL,
            actor_membership_id BIGINT NOT NULL,
            operation VARCHAR(24) NOT NULL,
            idempotency_key VARCHAR(100) NOT NULL,
            payload_hash VARCHAR(64) NOT NULL,
            case_id BIGINT NOT NULL,
            result_stage VARCHAR(24) NOT NULL,
            result_state_version INTEGER NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT fk_r104_idempotency_membership FOREIGN KEY
                (organization_id, actor_membership_id, actor_user_id)
                REFERENCES organization_memberships
                    (organization_id, id, user_id) ON DELETE RESTRICT,
            CONSTRAINT fk_r104_idempotency_case FOREIGN KEY
                (organization_id, case_id)
                REFERENCES employer_recruitment_cases
                    (organization_id, id) ON DELETE RESTRICT,
            CONSTRAINT uq_r104_idempotency_key UNIQUE
                (organization_id, actor_user_id, operation, idempotency_key),
            CONSTRAINT ck_r104_idempotency_operation CHECK
                (operation IN ('TRANSITION', 'SET_INTERVIEW', 'CLEAR_INTERVIEW')),
            CONSTRAINT ck_r104_idempotency_key CHECK
                (idempotency_key = btrim(idempotency_key) AND
                 idempotency_key ~ '^[A-Za-z0-9][A-Za-z0-9._:-]{7,99}$'),
            CONSTRAINT ck_r104_idempotency_hash CHECK
                (payload_hash ~ '^[0-9a-f]{64}$'),
            CONSTRAINT ck_r104_idempotency_version CHECK
                (result_state_version >= 1)
        )
        """,
        """
        CREATE TABLE employer_recruitment_access_events (
            id BIGSERIAL PRIMARY KEY,
            organization_id BIGINT NOT NULL,
            case_id BIGINT NOT NULL,
            submission_id BIGINT NOT NULL,
            actor_user_id INTEGER NOT NULL,
            actor_membership_id BIGINT NOT NULL,
            access_kind VARCHAR(24) NOT NULL,
            request_id UUID NOT NULL,
            allowlist_version VARCHAR(40) NOT NULL,
            field_set_digest VARCHAR(64) NOT NULL,
            disclosure_payload_hash VARCHAR(64) NOT NULL,
            released_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT fk_r104_access_case FOREIGN KEY
                (organization_id, case_id, submission_id)
                REFERENCES employer_recruitment_cases
                    (organization_id, id, submission_id) ON DELETE RESTRICT,
            CONSTRAINT fk_r104_access_membership FOREIGN KEY
                (organization_id, actor_membership_id, actor_user_id)
                REFERENCES organization_memberships
                    (organization_id, id, user_id) ON DELETE RESTRICT,
            CONSTRAINT uq_r104_access_request_case UNIQUE
                (request_id, case_id, access_kind),
            CONSTRAINT ck_r104_access_kind CHECK
                (access_kind IN ('LIST_SUMMARY', 'DETAIL', 'RESUME')),
            CONSTRAINT ck_r104_access_allowlist CHECK
                (allowlist_version = btrim(allowlist_version) AND
                 allowlist_version ~ '^[A-Za-z0-9][A-Za-z0-9._-]{2,39}$'),
            CONSTRAINT ck_r104_access_hashes CHECK
                (field_set_digest ~ '^[0-9a-f]{64}$' AND
                 disclosure_payload_hash ~ '^[0-9a-f]{64}$')
        )
        """,
    )
    for statement in statements:
        connection.execute(text(statement))
    for statement in (
        "CREATE INDEX ix_r104_cases_org_stage ON employer_recruitment_cases "
        "(organization_id, current_stage, id)",
        "CREATE INDEX ix_r104_cases_candidate_time ON employer_recruitment_cases "
        "(candidate_user_id, created_at DESC)",
        "CREATE INDEX ix_r104_events_case_time ON employer_recruitment_events "
        "(case_id, occurred_at)",
        "CREATE INDEX ix_r104_access_org_time ON employer_recruitment_access_events "
        "(organization_id, released_at DESC)",
    ):
        connection.execute(text(statement))

    connection.execute(
        text(
            f"""
            CREATE FUNCTION {_CASE_FUNCTION}() RETURNS trigger
            LANGUAGE plpgsql AS $$
            DECLARE valid_transition BOOLEAN;
            BEGIN
                IF TG_OP = 'DELETE' THEN
                    RAISE EXCEPTION 'employer recruitment cases must be preserved'
                        USING ERRCODE = '55000';
                END IF;
                IF NEW.id IS DISTINCT FROM OLD.id
                   OR NEW.public_id IS DISTINCT FROM OLD.public_id
                   OR NEW.organization_id IS DISTINCT FROM OLD.organization_id
                   OR NEW.submission_id IS DISTINCT FROM OLD.submission_id
                   OR NEW.publication_id IS DISTINCT FROM OLD.publication_id
                   OR NEW.job_id IS DISTINCT FROM OLD.job_id
                   OR NEW.candidate_user_id IS DISTINCT FROM OLD.candidate_user_id
                   OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
                    RAISE EXCEPTION 'employer recruitment case identity is immutable'
                        USING ERRCODE = '55000';
                END IF;
                IF OLD.frozen_at IS NOT NULL
                   OR NEW.state_version <> OLD.state_version + 1
                   OR NEW.updated_at <= OLD.updated_at THEN
                    RAISE EXCEPTION 'invalid employer recruitment case transition'
                        USING ERRCODE = '40001';
                END IF;
                IF NEW.frozen_at IS NOT NULL THEN
                    IF NEW.current_stage <> OLD.current_stage
                       OR NEW.interview_at IS NOT NULL OR NEW.interview_url IS NOT NULL
                       OR NEW.interview_url_digest IS NOT NULL
                       OR NEW.interview_eligibility_verified_at IS NOT NULL
                       OR NEW.interview_publication_state_version IS NOT NULL THEN
                        RAISE EXCEPTION 'invalid recruitment disclosure revocation'
                            USING ERRCODE = '40001';
                    END IF;
                    RETURN NEW;
                END IF;
                valid_transition :=
                    (OLD.current_stage = 'SUBMITTED' AND NEW.current_stage IN
                        ('UNDER_REVIEW', 'SHORTLISTED', 'REJECTED')) OR
                    (OLD.current_stage = 'UNDER_REVIEW' AND NEW.current_stage IN
                        ('SHORTLISTED', 'INTERVIEW', 'REJECTED')) OR
                    (OLD.current_stage = 'SHORTLISTED' AND NEW.current_stage IN
                        ('INTERVIEW', 'OFFER', 'REJECTED')) OR
                    (OLD.current_stage = 'INTERVIEW' AND NEW.current_stage IN
                        ('SHORTLISTED', 'OFFER', 'REJECTED')) OR
                    (OLD.current_stage = 'OFFER' AND NEW.current_stage IN
                        ('HIRED', 'REJECTED')) OR
                    (OLD.current_stage = 'INTERVIEW' AND
                     NEW.current_stage = 'INTERVIEW' AND
                     (NEW.interview_at, NEW.interview_url,
                      NEW.interview_url_digest,
                      NEW.interview_eligibility_verified_at,
                      NEW.interview_publication_state_version) IS DISTINCT FROM
                     (OLD.interview_at, OLD.interview_url,
                      OLD.interview_url_digest,
                      OLD.interview_eligibility_verified_at,
                      OLD.interview_publication_state_version));
                IF NOT valid_transition THEN
                    RAISE EXCEPTION 'invalid employer recruitment stage transition'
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
                RAISE EXCEPTION 'employer recruitment evidence is immutable'
                    USING ERRCODE = '55000';
            END;
            $$
            """
        )
    )
    connection.execute(
        text(
            "CREATE TRIGGER trg_employer_recruitment_cases_preserve "
            "BEFORE UPDATE OR DELETE ON employer_recruitment_cases FOR EACH ROW "
            f"EXECUTE FUNCTION {_CASE_FUNCTION}()"
        )
    )
    for table_name in _TABLES[1:]:
        connection.execute(
            text(
                f"CREATE TRIGGER trg_{table_name}_immutable "
                f"BEFORE UPDATE OR DELETE ON {table_name} FOR EACH ROW "
                f"EXECUTE FUNCTION {_IMMUTABLE_FUNCTION}()"
            )
        )

    connection.execute(
        text(
            """
            INSERT INTO employer_recruitment_cases
                (public_id, organization_id, submission_id, publication_id,
                 job_id, candidate_user_id, current_stage, state_version,
                 frozen_at, created_at, updated_at)
            SELECT md5('r104-case:' || submission.public_id::text)::uuid,
                   submission.organization_id, submission.id,
                   submission.publication_id, submission.job_id,
                   submission.candidate_user_id, 'SUBMITTED', 1,
                   CASE WHEN submission.status = 'WITHDRAWN'
                        THEN submission.withdrawn_at END,
                   submission.consented_at,
                   CASE WHEN submission.status = 'WITHDRAWN'
                        THEN submission.withdrawn_at
                        ELSE submission.consented_at END
              FROM employer_job_submissions submission
             ORDER BY submission.id
            """
        )
    )
    connection.execute(
        text(
            """
            INSERT INTO employer_recruitment_events
                (organization_id, case_id, submission_id, publication_id,
                 job_id, candidate_user_id, actor_kind, actor_user_id,
                 actor_membership_id, event_type, from_stage, to_stage,
                 from_version, to_version, frozen_at, payload_hash, occurred_at)
            SELECT case_row.organization_id, case_row.id, case_row.submission_id,
                   case_row.publication_id, case_row.job_id,
                   case_row.candidate_user_id, 'CANDIDATE',
                   case_row.candidate_user_id, NULL, 'SUBMITTED', NULL,
                   'SUBMITTED', NULL, 1, NULL,
                   consent.payload_hash, case_row.created_at
              FROM employer_recruitment_cases case_row
              JOIN employer_job_submission_events consent
                ON consent.submission_id = case_row.submission_id
               AND consent.event_type = 'CONSENTED'
               AND consent.to_version = 1
             ORDER BY case_row.id
            """
        )
    )


def downgrade(connection: Connection) -> None:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R10.4 recruitment migration requires PostgreSQL")
    tables = set(inspect(connection).get_table_names())
    if not set(_TABLES) <= tables:
        raise MigrationSafetyError("R10.4 downgrade blocked by incomplete recruitment schema")
    connection.execute(
        text(
            "LOCK TABLE employer_recruitment_cases, employer_recruitment_events, "
            "employer_recruitment_idempotency, employer_recruitment_access_events "
            "IN SHARE ROW EXCLUSIVE MODE"
        )
    )
    populated = sum(
        int(connection.execute(text(f'SELECT COUNT(*) FROM "{table_name}"')).scalar_one())
        for table_name in _TABLES
    )
    if populated:
        raise MigrationSafetyError(
            "R10.4 downgrade blocked because recruitment evidence exists"
        )
    connection.execute(text("DROP TABLE employer_recruitment_access_events"))
    connection.execute(text("DROP TABLE employer_recruitment_idempotency"))
    connection.execute(text("DROP TABLE employer_recruitment_events"))
    connection.execute(text("DROP TABLE employer_recruitment_cases"))
    connection.execute(text(f"DROP FUNCTION {_IMMUTABLE_FUNCTION}()"))
    connection.execute(text(f"DROP FUNCTION {_CASE_FUNCTION}()"))
