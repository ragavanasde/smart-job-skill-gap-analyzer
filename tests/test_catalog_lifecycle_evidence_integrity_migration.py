from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app.db.database import SessionLocal, engine
from app.db.migrations.runner import (
    downgrade_latest,
    migration_preflight,
    migration_status,
    upgrade_all as upgrade_latest,
)
from app.db.migrations.runner_types import MigrationSafetyError
from app.db.migrations.versions import (
    v20261211_01_catalog_lifecycle_evidence_integrity as migration,
)
from app.models.company import Company
from app.models.company_intelligence import CompanyPreparation
from app.models.content import CodingQuestion
from app.models.job import Job
from app.models.job_application import (
    ApplicationStageHistory,
    ApplicationTimeline,
    JobApplication,
)
from app.models.mock_interview import (
    AssessmentAttempt,
    CodingAssessment,
    CodingAttempt,
    MockInterview,
    MockInterviewQuestion,
)
from app.models.user import Role, User
from tests.synthetic_identity import SYNTHETIC_PASSWORD_HASH
from tests.migration_test_helpers import upgrade_catalog_history as upgrade_all


PREFIX = "r64-integrity-"


def _is_applied() -> bool:
    return any(
        item.version == migration.VERSION and item.applied
        for item in migration_status(engine)
    )


def _cleanup() -> None:
    with engine.begin() as connection:
        from tests.session_helpers import remove_default_r13_subject_states_by_email

        remove_default_r13_subject_states_by_email(connection, f"{PREFIX}%")
        connection.execute(
            text("DELETE FROM users WHERE email LIKE :prefix"),
            {"prefix": f"{PREFIX}%"},
        )
        connection.execute(
            text("DELETE FROM jobs WHERE greenhouse_job_id LIKE :prefix"),
            {"prefix": f"{PREFIX}%"},
        )
        connection.execute(
            text("DELETE FROM companies WHERE greenhouse_token LIKE :prefix"),
            {"prefix": f"{PREFIX}%"},
        )
        connection.execute(
            text("DELETE FROM coding_questions WHERE title LIKE :prefix"),
            {"prefix": f"{PREFIX}%"},
        )
        connection.execute(
            text("DELETE FROM coding_assessments WHERE title LIKE :prefix"),
            {"prefix": f"{PREFIX}%"},
        )


@pytest.fixture(autouse=True)
def restore_r64_integrity():
    upgrade_all(engine)
    _cleanup()
    try:
        yield
    finally:
        _cleanup()
        upgrade_latest(engine)


def _downgrade() -> None:
    _cleanup()
    if _is_applied():
        assert downgrade_latest(engine) == migration.VERSION
    assert not _is_applied()


def _user(db, suffix: str) -> User:
    row = User(
        full_name="R6.4 Synthetic",
        email=f"{PREFIX}{suffix}-{uuid4().hex}@example.test",
        password_hash=SYNTHETIC_PASSWORD_HASH,
        role=Role.USER,
        is_active=True,
    )
    db.add(row)
    db.flush()
    return row


def _job(db, suffix: str) -> Job:
    row = Job(
        greenhouse_job_id=f"{PREFIX}{suffix}-{uuid4().hex}",
        title="Platform Engineer",
        company="R6.4 Evidence",
        location="Chennai",
        description="Python PostgreSQL",
        url="https://example.test/r64-job",
    )
    db.add(row)
    db.flush()
    return row


def _company(db, suffix: str, *, name: str | None = None) -> Company:
    row = Company(
        name=name or f"R6.4 Company {suffix} {uuid4().hex}",
        greenhouse_token=f"{PREFIX}{suffix}-{uuid4().hex}",
        career_url="https://example.test/careers",
        platform="greenhouse",
    )
    db.add(row)
    db.flush()
    return row


def _question(db, suffix: str) -> CodingQuestion:
    row = CodingQuestion(
        title=f"{PREFIX}{suffix}-{uuid4().hex}",
        description="Solve the deterministic test problem.",
        difficulty="easy",
        category="Arrays",
        topic="Arrays",
        skills=["Arrays"],
        input_format="Input",
        output_format="Output",
        constraints="Bounded",
        examples=[],
        explanation="Deterministic",
        expected_complexity="O(n)",
    )
    db.add(row)
    db.flush()
    return row


def test_schema_and_orm_match_r64_integrity_contract():
    inspector = inspect(engine)
    indexes = {
        item["name"]: item
        for table_name in migration._REQUIRED_COLUMNS
        for item in inspector.get_indexes(table_name)
    }
    assert set(migration._CATALOG_INDEXES) <= indexes.keys()
    assert set(migration._QUERY_INDEXES) <= indexes.keys()
    assert all(indexes[name]["unique"] for name in migration._CATALOG_INDEXES)
    for table_name, checks in migration._CHECKS.items():
        assert set(checks) <= {
            item["name"] for item in inspector.get_check_constraints(table_name)
        }
    for table_name, column_name, referred_table in (
        ("application_stage_history", "changed_by_user_id", "users"),
        ("assessment_attempts", "assessment_id", "coding_assessments"),
        ("coding_attempts", "question_id", "coding_questions"),
    ):
        column = next(
            item
            for item in inspector.get_columns(table_name)
            if item["name"] == column_name
        )
        foreign_key = next(
            item
            for item in inspector.get_foreign_keys(table_name)
            if item["constrained_columns"] == [column_name]
        )
        assert column["nullable"] is True
        assert foreign_key["referred_table"] == referred_table
        assert (foreign_key.get("options") or {}).get("ondelete") == "SET NULL"
    preparation = next(
        item
        for item in inspector.get_columns("company_preparation")
        if item["name"] == "company_role_id"
    )
    assert preparation["nullable"] is False


def test_concurrent_normalized_company_creation_has_one_winner():
    normalized = f"{PREFIX}concurrent-{uuid4().hex}"
    barrier = Barrier(2)

    def insert(name: str, suffix: str) -> bool:
        with SessionLocal() as db:
            db.add(
                Company(
                    name=name,
                    greenhouse_token=f"{PREFIX}{suffix}-{uuid4().hex}",
                    career_url="https://example.test/careers",
                    platform="greenhouse",
                )
            )
            barrier.wait()
            try:
                db.commit()
                return True
            except IntegrityError as exc:
                db.rollback()
                constraint = getattr(
                    getattr(exc.orig, "diag", None), "constraint_name", None
                )
                assert constraint == "uq_companies_normalized_name"
                return False

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(
                lambda values: insert(*values),
                (
                    (normalized, "concurrent-a"),
                    (f"  {normalized.upper()}  ", "concurrent-b"),
                ),
            )
        )

    assert sorted(results) == [False, True]
    with SessionLocal() as db:
        assert (
            db.query(Company)
            .filter(text("lower(btrim(name)) = lower(btrim(:name))"))
            .params(name=normalized)
            .count()
            == 1
        )


def test_normalized_catalog_collision_blocks_without_merging_rows():
    _downgrade()
    normalized = f"{PREFIX}catalog-{uuid4().hex}"
    with SessionLocal() as db:
        first = _company(db, "catalog-a", name=normalized)
        second = _company(db, "catalog-b", name=f"  {normalized.upper()}  ")
        db.commit()
        identifiers = first.id, second.id

    assessment = migration_preflight(engine)[migration.VERSION]
    assert assessment["normalized_catalog_collisions"] == 1
    with pytest.raises(MigrationSafetyError, match="normalized_catalog_collisions"):
        upgrade_all(engine)
    with SessionLocal() as db:
        assert db.query(Company).filter(Company.id.in_(identifiers)).count() == 2


def test_invalid_lifecycle_and_range_rows_block_without_repair():
    _downgrade()
    with SessionLocal() as db:
        owner = _user(db, "invalid-state")
        job = _job(db, "invalid-state")
        application = JobApplication(
            user_id=owner.id,
            job_id=job.id,
            source_type="scraped",
            status="synthetic-invalid",
        )
        db.add(application)
        db.flush()
        timeline = ApplicationTimeline(
            application_id=application.id,
            status="Applied",
            progress_percentage=101,
        )
        db.add(timeline)
        db.commit()
        application_id = application.id
        timeline_id = timeline.id

    assessment = migration_preflight(engine)[migration.VERSION]
    assert assessment["invalid_lifecycle_rows"] == 1
    assert assessment["invalid_range_rows"] == 1
    with pytest.raises(MigrationSafetyError, match="invalid_lifecycle_rows"):
        upgrade_all(engine)
    with SessionLocal() as db:
        assert db.get(JobApplication, application_id).status == "synthetic-invalid"
        assert db.get(ApplicationTimeline, timeline_id).progress_percentage == 101


def test_duplicate_question_sequence_blocks_without_deleting_questions():
    _downgrade()
    with SessionLocal() as db:
        owner = _user(db, "sequence")
        interview = MockInterview(
            user_id=owner.id,
            interview_type="technical",
            experience_level="mid",
            status="in_progress",
        )
        db.add(interview)
        db.flush()
        db.add_all(
            [
                MockInterviewQuestion(
                    interview_id=interview.id,
                    sequence=1,
                    category="technical",
                    question="First deterministic question?",
                ),
                MockInterviewQuestion(
                    interview_id=interview.id,
                    sequence=1,
                    category="technical",
                    question="Second deterministic question?",
                ),
            ]
        )
        db.commit()
        interview_id = interview.id

    assessment = migration_preflight(engine)[migration.VERSION]
    assert assessment["duplicate_interview_sequences"] == 1
    with pytest.raises(MigrationSafetyError, match="duplicate_interview_sequences"):
        upgrade_all(engine)
    with SessionLocal() as db:
        assert db.query(MockInterviewQuestion).filter_by(
            interview_id=interview_id
        ).count() == 2


def test_unowned_company_preparation_blocks_without_inference():
    _downgrade()
    with engine.begin() as connection:
        preparation_id = connection.execute(
            text(
                "INSERT INTO company_preparation "
                "(company_role_id, topic, category, learning_order) "
                "VALUES (NULL, 'R6.4 topic', 'technical', 1) RETURNING id"
            )
        ).scalar_one()
    try:
        assessment = migration_preflight(engine)[migration.VERSION]
        assert assessment["invalid_catalog_rows"] == 1
        with pytest.raises(MigrationSafetyError, match="invalid_catalog_rows"):
            upgrade_all(engine)
        with SessionLocal() as db:
            assert db.get(CompanyPreparation, preparation_id).company_role_id is None
    finally:
        with engine.begin() as connection:
            connection.execute(
                text("DELETE FROM company_preparation WHERE id = :identifier"),
                {"identifier": preparation_id},
            )


def test_database_constraints_reject_invalid_active_writes():
    with SessionLocal() as db:
        owner = _user(db, "database-checks")
        db.commit()
        owner_id = owner.id
    connection = engine.connect()
    transaction = connection.begin()
    try:
        with pytest.raises(IntegrityError):
            connection.execute(
                text(
                    "INSERT INTO user_targets "
                    "(user_id, source_type, company, role_title, match_percentage, "
                    "matched_skills, missing_skills, is_active, created_at, updated_at) "
                    "VALUES (:owner, 'CUSTOM', 'R6.4', 'Engineer', 101, "
                    "'[]', '[]', FALSE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                ),
                {"owner": owner_id},
            )
    finally:
        transaction.rollback()
        connection.close()


def test_parent_deletion_preserves_application_and_assessment_evidence():
    with SessionLocal() as db:
        owner = _user(db, "evidence-owner")
        actor = _user(db, "evidence-actor")
        job = _job(db, "evidence")
        application = JobApplication(
            user_id=owner.id,
            job_id=job.id,
            source_type="scraped",
            status="Applied",
        )
        question = _question(db, "evidence")
        assessment = CodingAssessment(
            title=f"{PREFIX}assessment-{uuid4().hex}",
            difficulty="easy",
            time_limit_minutes=30,
            question_count=1,
            pass_percentage=60,
            topics=["Arrays"],
        )
        db.add_all((application, assessment))
        db.flush()
        history = ApplicationStageHistory(
            application_id=application.id,
            previous_stage=None,
            new_stage="Applied",
            changed_by_user_id=actor.id,
        )
        coding_attempt = CodingAttempt(
            user_id=owner.id,
            question_id=question.id,
            language="python",
            code="print('evidence')",
            status="ACCEPTED",
            runtime_ms=1,
            passed_tests=1,
            failed_tests=0,
            total_tests=1,
            is_submission=True,
        )
        assessment_attempt = AssessmentAttempt(
            user_id=owner.id,
            assessment_id=assessment.id,
            status="in_progress",
        )
        db.add_all((history, coding_attempt, assessment_attempt))
        db.commit()
        identifiers = history.id, coding_attempt.id, assessment_attempt.id
        db.delete(actor)
        db.delete(question)
        db.delete(assessment)
        db.commit()

    with SessionLocal() as db:
        history = db.get(ApplicationStageHistory, identifiers[0])
        coding_attempt = db.get(CodingAttempt, identifiers[1])
        assessment_attempt = db.get(AssessmentAttempt, identifiers[2])
        assert history is not None and history.changed_by_user_id is None
        assert coding_attempt is not None and coding_attempt.question_id is None
        assert assessment_attempt is not None and assessment_attempt.assessment_id is None

    with pytest.raises(MigrationSafetyError, match="historical evidence relies"):
        downgrade_latest(engine)
    assert _is_applied()


def test_upgrade_transaction_rollback_and_downgrade_shape_guard():
    _downgrade()
    connection = engine.connect()
    transaction = connection.begin()
    try:
        assert not any(migration.preflight(connection).values())
        migration.upgrade(connection)
        assert "ix_job_applications_user_status" in {
            item["name"] for item in inspect(connection).get_indexes("job_applications")
        }
    finally:
        transaction.rollback()
        connection.close()
    assert "ix_job_applications_user_status" not in {
        item["name"] for item in inspect(engine).get_indexes("job_applications")
    }

    upgrade_all(engine)
    with engine.connect() as connection:
        transaction = connection.begin()
        connection.execute(text("DROP INDEX ix_job_applications_user_status"))
        with pytest.raises(MigrationSafetyError, match="missing indexes"):
            migration.downgrade(connection)
        transaction.rollback()
    assert _is_applied()
