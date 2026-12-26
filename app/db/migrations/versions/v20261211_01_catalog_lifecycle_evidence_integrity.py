"""Enforce catalog, lifecycle, query-path, and evidence integrity."""

from __future__ import annotations

from sqlalchemy import Connection, inspect, text

from app.db.migrations.runner_types import MigrationSafetyError


VERSION = "20261211_01_catalog_lifecycle_evidence_integrity"
DESCRIPTION = "Enforce catalog, lifecycle, query, and evidence integrity"

_APPLICATION_STATUSES = (
    "Applied",
    "In Progress",
    "Shortlisted",
    "Interview",
    "Offer",
    "Accepted",
    "Rejected",
    "Withdrawn",
    "Resume Shortlisted",
    "Online Assessment",
    "Assessment Passed",
    "Technical Interview",
    "Technical Round 2",
    "Managerial Interview",
    "HR Interview",
    "Offer Received",
    "Reviewing",
    "Technical Round",
    "HR Round",
)
_STATUS_VALUES = ", ".join(f"'{value}'" for value in _APPLICATION_STATUSES)

_REQUIRED_COLUMNS = {
    "application_stage_history": {
        "id", "application_id", "previous_stage", "new_stage",
        "changed_by_user_id",
    },
    "application_timeline": {"id", "status", "progress_percentage"},
    "assessment_attempts": {
        "id", "user_id", "assessment_id", "status", "started_at",
        "completed_at", "score", "passed", "percentage",
    },
    "coding_assessments": {
        "id", "time_limit_minutes", "question_count", "pass_percentage",
    },
    "coding_attempts": {
        "id", "user_id", "question_id", "status", "runtime_ms",
        "passed_tests", "failed_tests", "total_tests", "submitted_at",
    },
    "companies": {"id", "name"},
    "company_locations": {"id", "company_id", "city", "state", "country"},
    "company_preparation": {"id", "company_role_id", "learning_order"},
    "company_roles": {"id", "company_id", "title"},
    "company_selection_process": {"id", "company_role_id", "round_number"},
    "company_skills": {"id", "company_id", "skill"},
    "job_applications": {
        "id", "user_id", "job_id", "source_type", "status",
        "current_round_number", "custom_company_name", "custom_job_title",
        "applied_at",
    },
    "mock_interview_questions": {"id", "interview_id", "sequence", "score"},
    "mock_interviews": {
        "id", "user_id", "status", "started_at", "completed_at",
        "duration_seconds", "overall_score", "technical_score",
        "communication_score", "problem_solving_score", "confidence_score",
        "hr_score",
    },
    "resume_history": {
        "id", "user_id", "storage_state", "recommended_jobs", "uploaded_at",
    },
    "startup_information": {"id", "name", "open_positions"},
    "startup_roles": {"id", "startup_id", "title"},
    "user_targets": {"id", "user_id", "source_type", "job_id", "match_percentage"},
}

_CATALOG_INDEXES = (
    "uq_companies_normalized_name",
    "uq_startup_information_normalized_name",
    "uq_company_roles_company_normalized_title",
    "uq_company_selection_role_round",
    "uq_company_skills_company_normalized_skill",
    "uq_company_locations_company_normalized_location",
    "uq_startup_roles_startup_normalized_title",
    "uq_mock_interview_questions_interview_sequence",
)
_QUERY_INDEXES = (
    "ix_resume_history_user_state_uploaded",
    "ix_job_applications_user_applied",
    "ix_job_applications_user_status",
    "ix_mock_interviews_user_started",
    "ix_assessment_attempts_user_started",
    "ix_coding_attempts_user_submitted",
)
_CHECKS = {
    "job_applications": {
        "ck_r64_job_applications_source_shape": (
            "source_type IN ('scraped', 'custom') AND "
            "(source_type <> 'custom' OR "
            "(job_id IS NULL AND custom_company_name IS NOT NULL "
            "AND btrim(custom_company_name) <> '' "
            "AND custom_job_title IS NOT NULL "
            "AND btrim(custom_job_title) <> ''))"
        ),
        "ck_r64_job_applications_status": f"status IN ({_STATUS_VALUES})",
        "ck_r64_job_applications_round": (
            "current_round_number IS NULL OR current_round_number >= 1"
        ),
    },
    "application_timeline": {
        "ck_r64_application_timeline_status": f"status IN ({_STATUS_VALUES})",
        "ck_r64_application_timeline_progress": (
            "progress_percentage BETWEEN 0 AND 100"
        ),
    },
    "application_stage_history": {
        "ck_r64_application_history_previous_status": (
            f"previous_stage IS NULL OR previous_stage IN ({_STATUS_VALUES})"
        ),
        "ck_r64_application_history_new_status": (
            f"new_stage IN ({_STATUS_VALUES})"
        ),
    },
    "user_targets": {
        "ck_r64_user_targets_source_shape": (
            "source_type <> 'CUSTOM' OR job_id IS NULL"
        ),
        "ck_r64_user_targets_match_percentage": (
            "match_percentage BETWEEN 0 AND 100"
        ),
    },
    "mock_interviews": {
        "ck_r64_mock_interviews_lifecycle": (
            "(status = 'in_progress' AND completed_at IS NULL) OR "
            "(status = 'completed' AND completed_at IS NOT NULL "
            "AND completed_at >= started_at)"
        ),
        "ck_r64_mock_interviews_duration": (
            "duration_seconds IS NULL OR duration_seconds >= 0"
        ),
        "ck_r64_mock_interviews_scores": (
            "(overall_score IS NULL OR overall_score BETWEEN 0 AND 100) AND "
            "(technical_score IS NULL OR technical_score BETWEEN 0 AND 100) AND "
            "(communication_score IS NULL OR communication_score BETWEEN 0 AND 100) AND "
            "(problem_solving_score IS NULL OR problem_solving_score BETWEEN 0 AND 100) AND "
            "(confidence_score IS NULL OR confidence_score BETWEEN 0 AND 100) AND "
            "(hr_score IS NULL OR hr_score BETWEEN 0 AND 100)"
        ),
    },
    "mock_interview_questions": {
        "ck_r64_mock_questions_sequence": "sequence >= 1",
        "ck_r64_mock_questions_score": "score IS NULL OR score BETWEEN 0 AND 100",
    },
    "coding_assessments": {
        "ck_r64_coding_assessments_limits": (
            "time_limit_minutes > 0 AND question_count > 0 "
            "AND pass_percentage BETWEEN 0 AND 100"
        ),
    },
    "assessment_attempts": {
        "ck_r64_assessment_attempts_lifecycle": (
            "(status = 'in_progress' AND completed_at IS NULL AND score IS NULL "
            "AND passed IS NULL AND percentage IS NULL) OR "
            "(status = 'expired' AND completed_at IS NOT NULL AND score IS NULL "
            "AND passed IS NULL AND percentage IS NULL "
            "AND completed_at >= started_at) OR "
            "(status = 'completed' AND completed_at IS NOT NULL AND score IS NOT NULL "
            "AND passed IS NOT NULL AND percentage IS NOT NULL "
            "AND completed_at >= started_at)"
        ),
        "ck_r64_assessment_attempts_results": (
            "(score IS NULL OR score >= 0) AND "
            "(percentage IS NULL OR percentage BETWEEN 0 AND 100)"
        ),
    },
    "coding_attempts": {
        "ck_r64_coding_attempts_status": (
            "status IN ('ACCEPTED', 'WRONG_ANSWER', 'TIME_LIMIT_EXCEEDED', "
            "'COMPILATION_ERROR', 'RUNTIME_ERROR', 'INVALID_REQUEST')"
        ),
        "ck_r64_coding_attempts_counters": (
            "(runtime_ms IS NULL OR runtime_ms >= 0) AND passed_tests >= 0 "
            "AND failed_tests >= 0 AND total_tests >= 0 "
            "AND passed_tests + failed_tests = total_tests"
        ),
    },
    "resume_history": {
        "ck_r64_resume_history_recommended_jobs": "recommended_jobs >= 0",
    },
    "companies": {
        "ck_r64_companies_name_nonblank": "btrim(name) <> ''",
    },
    "startup_information": {
        "ck_r64_startups_name_nonblank": "btrim(name) <> ''",
        "ck_r64_startups_open_positions": (
            "open_positions IS NULL OR open_positions >= 0"
        ),
    },
    "company_roles": {
        "ck_r64_company_roles_title_nonblank": "btrim(title) <> ''",
    },
    "company_selection_process": {
        "ck_r64_company_selection_round": "round_number >= 1",
    },
    "company_skills": {
        "ck_r64_company_skills_skill_nonblank": "btrim(skill) <> ''",
    },
    "company_locations": {
        "ck_r64_company_locations_nonblank": (
            "btrim(city) <> '' AND btrim(country) <> ''"
        ),
    },
    "company_preparation": {
        "ck_r64_company_preparation_order": "learning_order >= 1",
    },
    "startup_roles": {
        "ck_r64_startup_roles_title_nonblank": "btrim(title) <> ''",
    },
}

_LOCK_TABLES = tuple(sorted({
    *_REQUIRED_COLUMNS,
    "coding_questions",
    "users",
}))


def _empty_assessment() -> dict[str, int]:
    return {
        "incompatible_schema": 0,
        "normalized_catalog_collisions": 0,
        "duplicate_interview_sequences": 0,
        "invalid_catalog_rows": 0,
        "invalid_lifecycle_rows": 0,
        "invalid_range_rows": 0,
        "unsafe_evidence_references": 0,
    }


def _scalar_count(connection: Connection, statement: str) -> int:
    return int(connection.execute(text(statement)).scalar_one())


def _foreign_key(
    connection: Connection,
    table_name: str,
    columns: tuple[str, ...],
) -> dict | None:
    matches = [
        item
        for item in inspect(connection).get_foreign_keys(table_name)
        if tuple(item.get("constrained_columns") or ()) == columns
    ]
    return matches[0] if len(matches) == 1 else None


def _ondelete(foreign_key: dict | None) -> str:
    if foreign_key is None:
        return ""
    return str((foreign_key.get("options") or {}).get("ondelete", "")).upper()


def _quote(connection: Connection, identifier: str) -> str:
    return connection.dialect.identifier_preparer.quote(identifier)


def _required_shape_available(connection: Connection) -> bool:
    inspector = inspect(connection)
    tables = set(inspector.get_table_names())
    return all(
        table_name in tables
        and columns <= {item["name"] for item in inspector.get_columns(table_name)}
        for table_name, columns in _REQUIRED_COLUMNS.items()
    )


def _count_incompatible_schema(connection: Connection) -> int:
    inspector = inspect(connection)
    tables = set(inspector.get_table_names())
    count = sum(
        1
        for table_name, columns in _REQUIRED_COLUMNS.items()
        if table_name not in tables
        or not columns <= {item["name"] for item in inspector.get_columns(table_name)}
    )
    if count:
        return count

    predecessor_fks = (
        ("application_stage_history", ("changed_by_user_id",), "users"),
        ("assessment_attempts", ("assessment_id",), "coding_assessments"),
        ("coding_attempts", ("question_id",), "coding_questions"),
    )
    for table_name, columns, referred_table in predecessor_fks:
        foreign_key = _foreign_key(connection, table_name, columns)
        count += int(
            foreign_key is None
            or foreign_key.get("referred_table") != referred_table
            or _ondelete(foreign_key) != "CASCADE"
        )
        column = next(
            item
            for item in inspector.get_columns(table_name)
            if item["name"] == columns[0]
        )
        count += int(column["nullable"] is True)

    preparation_column = next(
        item
        for item in inspector.get_columns("company_preparation")
        if item["name"] == "company_role_id"
    )
    count += int(preparation_column["nullable"] is False)

    expected_names = set(_CATALOG_INDEXES) | set(_QUERY_INDEXES)
    expected_names.update(name for checks in _CHECKS.values() for name in checks)
    for table_name in _REQUIRED_COLUMNS:
        count += len(
            expected_names
            & {
                item["name"]
                for item in inspector.get_indexes(table_name)
                + inspector.get_check_constraints(table_name)
            }
        )
    return count


def preflight(connection: Connection) -> dict[str, int]:
    """Return read-only blocking counts without changing historical rows."""
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R6.4 integrity migration requires PostgreSQL")
    assessment = _empty_assessment()
    assessment["incompatible_schema"] = _count_incompatible_schema(connection)
    if not _required_shape_available(connection):
        return assessment

    assessment["normalized_catalog_collisions"] = _scalar_count(
        connection,
        "SELECT "
        "(SELECT COUNT(*) FROM (SELECT lower(btrim(name)) FROM companies "
        "GROUP BY lower(btrim(name)) HAVING COUNT(*) > 1) rows) + "
        "(SELECT COUNT(*) FROM (SELECT lower(btrim(name)) FROM startup_information "
        "GROUP BY lower(btrim(name)) HAVING COUNT(*) > 1) rows) + "
        "(SELECT COUNT(*) FROM (SELECT company_id, lower(btrim(title)) FROM company_roles "
        "GROUP BY company_id, lower(btrim(title)) HAVING COUNT(*) > 1) rows) + "
        "(SELECT COUNT(*) FROM (SELECT company_role_id, round_number "
        "FROM company_selection_process GROUP BY company_role_id, round_number "
        "HAVING COUNT(*) > 1) rows) + "
        "(SELECT COUNT(*) FROM (SELECT company_id, lower(btrim(skill)) FROM company_skills "
        "GROUP BY company_id, lower(btrim(skill)) HAVING COUNT(*) > 1) rows) + "
        "(SELECT COUNT(*) FROM (SELECT company_id, lower(btrim(city)), "
        "lower(btrim(COALESCE(state, ''))), lower(btrim(country)) "
        "FROM company_locations GROUP BY company_id, lower(btrim(city)), "
        "lower(btrim(COALESCE(state, ''))), lower(btrim(country)) "
        "HAVING COUNT(*) > 1) rows) + "
        "(SELECT COUNT(*) FROM (SELECT startup_id, lower(btrim(title)) FROM startup_roles "
        "GROUP BY startup_id, lower(btrim(title)) HAVING COUNT(*) > 1) rows)",
    )
    assessment["duplicate_interview_sequences"] = _scalar_count(
        connection,
        "SELECT COUNT(*) FROM (SELECT interview_id, sequence "
        "FROM mock_interview_questions GROUP BY interview_id, sequence "
        "HAVING COUNT(*) > 1) rows",
    )
    assessment["invalid_catalog_rows"] = _scalar_count(
        connection,
        "SELECT "
        "(SELECT COUNT(*) FROM companies WHERE btrim(name) = '') + "
        "(SELECT COUNT(*) FROM startup_information WHERE btrim(name) = '' "
        "OR (open_positions IS NOT NULL AND open_positions < 0)) + "
        "(SELECT COUNT(*) FROM company_roles WHERE btrim(title) = '') + "
        "(SELECT COUNT(*) FROM company_selection_process WHERE round_number < 1) + "
        "(SELECT COUNT(*) FROM company_skills WHERE btrim(skill) = '') + "
        "(SELECT COUNT(*) FROM company_locations WHERE btrim(city) = '' "
        "OR btrim(country) = '') + "
        "(SELECT COUNT(*) FROM company_preparation WHERE company_role_id IS NULL "
        "OR learning_order < 1) + "
        "(SELECT COUNT(*) FROM startup_roles WHERE btrim(title) = '')",
    )
    assessment["invalid_lifecycle_rows"] = _scalar_count(
        connection,
        "SELECT "
        f"(SELECT COUNT(*) FROM job_applications WHERE status NOT IN ({_STATUS_VALUES}) "
        "OR source_type NOT IN ('scraped', 'custom') OR (source_type = 'custom' AND "
        "(job_id IS NOT NULL OR custom_company_name IS NULL OR btrim(custom_company_name) = '' "
        "OR custom_job_title IS NULL OR btrim(custom_job_title) = ''))) + "
        f"(SELECT COUNT(*) FROM application_timeline WHERE status NOT IN ({_STATUS_VALUES})) + "
        f"(SELECT COUNT(*) FROM application_stage_history WHERE new_stage NOT IN ({_STATUS_VALUES}) "
        f"OR (previous_stage IS NOT NULL AND previous_stage NOT IN ({_STATUS_VALUES}))) + "
        "(SELECT COUNT(*) FROM user_targets WHERE source_type = 'CUSTOM' "
        "AND job_id IS NOT NULL) + "
        "(SELECT COUNT(*) FROM mock_interviews WHERE NOT "
        "((status = 'in_progress' AND completed_at IS NULL) OR "
        "(status = 'completed' AND completed_at IS NOT NULL "
        "AND completed_at >= started_at))) + "
        "(SELECT COUNT(*) FROM assessment_attempts WHERE NOT "
        "((status = 'in_progress' AND completed_at IS NULL AND score IS NULL "
        "AND passed IS NULL AND percentage IS NULL) OR "
        "(status = 'expired' AND completed_at IS NOT NULL AND score IS NULL "
        "AND passed IS NULL AND percentage IS NULL "
        "AND completed_at >= started_at) OR "
        "(status = 'completed' AND completed_at IS NOT NULL AND score IS NOT NULL "
        "AND passed IS NOT NULL AND percentage IS NOT NULL "
        "AND completed_at >= started_at))) + "
        "(SELECT COUNT(*) FROM coding_attempts WHERE status NOT IN "
        "('ACCEPTED', 'WRONG_ANSWER', 'TIME_LIMIT_EXCEEDED', "
        "'COMPILATION_ERROR', 'RUNTIME_ERROR', 'INVALID_REQUEST'))",
    )
    assessment["invalid_range_rows"] = _scalar_count(
        connection,
        "SELECT "
        "(SELECT COUNT(*) FROM job_applications WHERE current_round_number IS NOT NULL "
        "AND current_round_number < 1) + "
        "(SELECT COUNT(*) FROM application_timeline WHERE progress_percentage < 0 "
        "OR progress_percentage > 100) + "
        "(SELECT COUNT(*) FROM user_targets WHERE match_percentage < 0 "
        "OR match_percentage > 100) + "
        "(SELECT COUNT(*) FROM mock_interviews WHERE "
        "(duration_seconds IS NOT NULL AND duration_seconds < 0) OR "
        "(overall_score IS NOT NULL AND (overall_score < 0 OR overall_score > 100)) OR "
        "(technical_score IS NOT NULL AND (technical_score < 0 OR technical_score > 100)) OR "
        "(communication_score IS NOT NULL AND (communication_score < 0 OR communication_score > 100)) OR "
        "(problem_solving_score IS NOT NULL AND (problem_solving_score < 0 OR problem_solving_score > 100)) OR "
        "(confidence_score IS NOT NULL AND (confidence_score < 0 OR confidence_score > 100)) OR "
        "(hr_score IS NOT NULL AND (hr_score < 0 OR hr_score > 100))) + "
        "(SELECT COUNT(*) FROM mock_interview_questions WHERE sequence < 1 "
        "OR (score IS NOT NULL AND (score < 0 OR score > 100))) + "
        "(SELECT COUNT(*) FROM coding_assessments WHERE time_limit_minutes <= 0 "
        "OR question_count <= 0 OR pass_percentage < 0 OR pass_percentage > 100) + "
        "(SELECT COUNT(*) FROM assessment_attempts WHERE (score IS NOT NULL AND score < 0) "
        "OR (percentage IS NOT NULL AND (percentage < 0 OR percentage > 100))) + "
        "(SELECT COUNT(*) FROM coding_attempts WHERE "
        "(runtime_ms IS NOT NULL AND runtime_ms < 0) OR passed_tests < 0 "
        "OR failed_tests < 0 OR total_tests < 0 "
        "OR passed_tests + failed_tests <> total_tests) + "
        "(SELECT COUNT(*) FROM resume_history WHERE recommended_jobs < 0)",
    )
    assessment["unsafe_evidence_references"] = _scalar_count(
        connection,
        "SELECT "
        "(SELECT COUNT(*) FROM application_stage_history child LEFT JOIN users parent "
        "ON parent.id = child.changed_by_user_id WHERE parent.id IS NULL) + "
        "(SELECT COUNT(*) FROM assessment_attempts child LEFT JOIN coding_assessments parent "
        "ON parent.id = child.assessment_id WHERE parent.id IS NULL) + "
        "(SELECT COUNT(*) FROM coding_attempts child LEFT JOIN coding_questions parent "
        "ON parent.id = child.question_id WHERE parent.id IS NULL)",
    )
    return assessment


def _lock_tables(connection: Connection) -> None:
    connection.execute(text("SET LOCAL lock_timeout = '5s'"))
    connection.execute(
        text("LOCK TABLE " + ", ".join(_LOCK_TABLES) + " IN SHARE MODE")
    )


def _assert_clean_after_lock(connection: Connection) -> None:
    assessment = preflight(connection)
    if any(assessment.values()):
        categories = ", ".join(name for name, count in assessment.items() if count)
        raise MigrationSafetyError(
            "R6.4 integrity migration blocked after table locking: " + categories
        )


def _replace_evidence_foreign_key(
    connection: Connection,
    table_name: str,
    column_name: str,
    referred_table: str,
) -> None:
    foreign_key = _foreign_key(connection, table_name, (column_name,))
    if foreign_key is None or not foreign_key.get("name"):
        raise MigrationSafetyError(f"R6.4 evidence constraint missing for {table_name}")
    connection.execute(
        text(
            f"ALTER TABLE {table_name} DROP CONSTRAINT "
            + _quote(connection, str(foreign_key["name"]))
        )
    )
    connection.execute(
        text(f"ALTER TABLE {table_name} ALTER COLUMN {column_name} DROP NOT NULL")
    )
    connection.execute(
        text(
            f"ALTER TABLE {table_name} ADD CONSTRAINT "
            f"fk_r64_{table_name}_{column_name} FOREIGN KEY ({column_name}) "
            f"REFERENCES {referred_table}(id) ON DELETE SET NULL"
        )
    )


def upgrade(connection: Connection) -> None:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R6.4 integrity migration requires PostgreSQL")
    _lock_tables(connection)
    _assert_clean_after_lock(connection)

    _replace_evidence_foreign_key(
        connection, "application_stage_history", "changed_by_user_id", "users"
    )
    _replace_evidence_foreign_key(
        connection, "assessment_attempts", "assessment_id", "coding_assessments"
    )
    _replace_evidence_foreign_key(
        connection, "coding_attempts", "question_id", "coding_questions"
    )
    connection.execute(
        text(
            "ALTER TABLE company_preparation ALTER COLUMN company_role_id SET NOT NULL"
        )
    )

    for table_name, checks in _CHECKS.items():
        for constraint_name, expression in checks.items():
            connection.execute(
                text(
                    f"ALTER TABLE {table_name} ADD CONSTRAINT {constraint_name} "
                    f"CHECK ({expression})"
                )
            )

    index_statements = (
        "CREATE UNIQUE INDEX uq_companies_normalized_name "
        "ON companies (lower(btrim(name)))",
        "CREATE UNIQUE INDEX uq_startup_information_normalized_name "
        "ON startup_information (lower(btrim(name)))",
        "CREATE UNIQUE INDEX uq_company_roles_company_normalized_title "
        "ON company_roles (company_id, lower(btrim(title)))",
        "CREATE UNIQUE INDEX uq_company_selection_role_round "
        "ON company_selection_process (company_role_id, round_number)",
        "CREATE UNIQUE INDEX uq_company_skills_company_normalized_skill "
        "ON company_skills (company_id, lower(btrim(skill)))",
        "CREATE UNIQUE INDEX uq_company_locations_company_normalized_location "
        "ON company_locations (company_id, lower(btrim(city)), "
        "lower(btrim(COALESCE(state, ''))), lower(btrim(country)))",
        "CREATE UNIQUE INDEX uq_startup_roles_startup_normalized_title "
        "ON startup_roles (startup_id, lower(btrim(title)))",
        "CREATE UNIQUE INDEX uq_mock_interview_questions_interview_sequence "
        "ON mock_interview_questions (interview_id, sequence)",
        "CREATE INDEX ix_resume_history_user_state_uploaded "
        "ON resume_history (user_id, storage_state, uploaded_at DESC)",
        "CREATE INDEX ix_job_applications_user_applied "
        "ON job_applications (user_id, applied_at DESC)",
        "CREATE INDEX ix_job_applications_user_status "
        "ON job_applications (user_id, status)",
        "CREATE INDEX ix_mock_interviews_user_started "
        "ON mock_interviews (user_id, started_at DESC)",
        "CREATE INDEX ix_assessment_attempts_user_started "
        "ON assessment_attempts (user_id, started_at DESC)",
        "CREATE INDEX ix_coding_attempts_user_submitted "
        "ON coding_attempts (user_id, submitted_at DESC)",
    )
    for statement in index_statements:
        connection.execute(text(statement))


def downgrade(connection: Connection) -> None:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R6.4 integrity migration requires PostgreSQL")
    _lock_tables(connection)
    inspector = inspect(connection)
    expected_indexes = set(_CATALOG_INDEXES) | set(_QUERY_INDEXES)
    actual_indexes = {
        item["name"]
        for table_name in _REQUIRED_COLUMNS
        for item in inspector.get_indexes(table_name)
    }
    if not expected_indexes <= actual_indexes:
        raise MigrationSafetyError("R6.4 downgrade blocked by missing indexes")

    for table_name, checks in _CHECKS.items():
        actual_checks = {
            item["name"] for item in inspector.get_check_constraints(table_name)
        }
        if not set(checks) <= actual_checks:
            raise MigrationSafetyError(
                f"R6.4 downgrade blocked by missing {table_name} checks"
            )

    evidence = (
        ("application_stage_history", "changed_by_user_id", "users"),
        ("assessment_attempts", "assessment_id", "coding_assessments"),
        ("coding_attempts", "question_id", "coding_questions"),
    )
    for table_name, column_name, referred_table in evidence:
        foreign_key = _foreign_key(connection, table_name, (column_name,))
        if (
            foreign_key is None
            or not foreign_key.get("name")
            or foreign_key.get("referred_table") != referred_table
            or _ondelete(foreign_key) != "SET NULL"
        ):
            raise MigrationSafetyError(
                f"R6.4 downgrade blocked by incompatible {table_name} evidence FK"
            )
        if _scalar_count(
            connection,
            f"SELECT COUNT(*) FROM {table_name} WHERE {column_name} IS NULL",
        ):
            raise MigrationSafetyError(
                "R6.4 downgrade blocked because historical evidence relies on "
                f"nullable {table_name}.{column_name}"
            )

    for index_name in reversed((*_CATALOG_INDEXES, *_QUERY_INDEXES)):
        connection.execute(text(f"DROP INDEX {index_name}"))
    for table_name, checks in reversed(tuple(_CHECKS.items())):
        for constraint_name in reversed(tuple(checks)):
            connection.execute(
                text(f"ALTER TABLE {table_name} DROP CONSTRAINT {constraint_name}")
            )
    connection.execute(
        text(
            "ALTER TABLE company_preparation ALTER COLUMN company_role_id DROP NOT NULL"
        )
    )
    for table_name, column_name, referred_table in evidence:
        foreign_key = _foreign_key(connection, table_name, (column_name,))
        connection.execute(
            text(
                f"ALTER TABLE {table_name} DROP CONSTRAINT "
                + _quote(connection, str(foreign_key["name"]))
            )
        )
        connection.execute(
            text(f"ALTER TABLE {table_name} ALTER COLUMN {column_name} SET NOT NULL")
        )
        connection.execute(
            text(
                f"ALTER TABLE {table_name} ADD CONSTRAINT "
                f"fk_{table_name}_{column_name} FOREIGN KEY ({column_name}) "
                f"REFERENCES {referred_table}(id) ON DELETE CASCADE"
            )
        )
