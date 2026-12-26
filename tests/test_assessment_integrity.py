from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.security import create_token
from tests.session_helpers import create_access_token
from app.db.database import SessionLocal
from app.main import app
from app.models.content import CodingQuestion
from app.models.mock_interview import AssessmentAttempt, CodingAssessment
from app.models.user import Role, User
from app.services.mock_interview_service import mock_interview_service
from tests.synthetic_identity import SYNTHETIC_PASSWORD_HASH


def _headers(user_id: int) -> dict[str, str]:
    token = create_access_token(user_id)
    return {"Authorization": f"Bearer {token}"}


def _question(title: str, difficulty: str, topic: str, keyword: str) -> CodingQuestion:
    return CodingQuestion(
        title=title,
        description=f"Explain {topic}.",
        difficulty=difficulty,
        category="Integrity",
        topic=topic,
        skills=[topic],
        input_format="Text response",
        output_format="Text response",
        constraints="Answer the assigned question.",
        examples=[{"input": topic, "output": keyword}],
        explanation=f"Explain {topic} clearly.",
        expected_complexity="Not applicable",
        expected_space_complexity="Not applicable",
        expected_answer_keywords=[keyword],
        starter_code="# Explain the answer\n",
        function_signature="explain()",
        execution_mode="RUBRIC_MODE",
        test_cases=[],
        hidden_test_cases=[],
        hints=[],
        verified=True,
        active=True,
    )


@pytest.fixture
def assessment_context():
    suffix = uuid4().hex
    difficulty = f"i{suffix[:10]}"
    with SessionLocal() as db:
        owner = User(full_name="Assessment Owner", email=f"assessment-owner-{suffix}@example.test", password_hash=SYNTHETIC_PASSWORD_HASH, role=Role.USER)
        other = User(full_name="Assessment Other", email=f"assessment-other-{suffix}@example.test", password_hash=SYNTHETIC_PASSWORD_HASH, role=Role.USER)
        assessment = CodingAssessment(title=f"Integrity {suffix}", difficulty=difficulty, time_limit_minutes=10, question_count=2, pass_percentage=50, topics=["Alpha", "Beta"])
        questions = [
            _question(f"Alpha {suffix}", difficulty, "Alpha", "alpha-keyword"),
            _question(f"Beta {suffix}", difficulty, "Beta", "beta-keyword"),
            _question(f"Substitute {suffix}", difficulty, "Substitute", "substitute-keyword"),
        ]
        db.add_all([owner, other, assessment, *questions])
        db.commit()
        context = {
            "owner_id": owner.id,
            "other_id": other.id,
            "assessment_id": assessment.id,
            "question_ids": [question.id for question in questions],
        }

    yield context

    with SessionLocal() as db:
        db.query(AssessmentAttempt).filter(AssessmentAttempt.assessment_id == context["assessment_id"]).delete(synchronize_session=False)
        db.query(CodingQuestion).filter(CodingQuestion.id.in_(context["question_ids"])).delete(synchronize_session=False)
        assessment = db.get(CodingAssessment, context["assessment_id"])
        if assessment:
            db.delete(assessment)
        for user_id in (context["owner_id"], context["other_id"]):
            user = db.get(User, user_id)
            if user:
                from tests.session_helpers import remove_default_r13_subject_states

                remove_default_r13_subject_states(db.connection(), [user_id])
                db.delete(user)
        db.commit()


def _start(context: dict) -> dict:
    with TestClient(app) as client:
        response = client.post(
            "/assessments/start",
            json={"assessment_id": context["assessment_id"]},
            headers=_headers(context["owner_id"]),
        )
    assert response.status_code == 200
    return response.json()


def _correct_answers(started: dict) -> dict[str, str]:
    keywords = ["alpha-keyword", "beta-keyword"]
    return {str(question["id"]): keywords[index] for index, question in enumerate(started["questions"])}


def test_start_persists_server_assignment_and_keeps_rubric_private(assessment_context):
    started = _start(assessment_context)
    assigned_ids = [question["id"] for question in started["questions"]]

    assert len(assigned_ids) == 2
    assert all("expected_answer_keywords" not in question for question in started["questions"])
    with SessionLocal() as db:
        attempt = db.get(AssessmentAttempt, started["id"])
        assert [item["id"] for item in attempt.answers["assigned_questions"]] == assigned_ids
        assert attempt.answers["responses"] is None


def test_submission_rejects_substituted_and_incomplete_question_sets(assessment_context):
    started = _start(assessment_context)
    assigned_ids = [question["id"] for question in started["questions"]]
    substitute_id = next(item for item in assessment_context["question_ids"] if item not in assigned_ids)
    headers = _headers(assessment_context["owner_id"])

    with TestClient(app) as client:
        substituted = client.post(
            f"/assessments/{started['id']}/submit",
            json={"answers": {str(assigned_ids[0]): "alpha-keyword", str(substitute_id): "substitute-keyword"}},
            headers=headers,
        )
        incomplete = client.post(
            f"/assessments/{started['id']}/submit",
            json={"answers": {str(assigned_ids[0]): "alpha-keyword"}},
            headers=headers,
        )

    assert substituted.status_code == 422
    assert incomplete.status_code == 422
    with SessionLocal() as db:
        assert db.get(AssessmentAttempt, started["id"]).status == "in_progress"


def test_submission_enforces_attempt_ownership(assessment_context):
    started = _start(assessment_context)
    with TestClient(app) as client:
        response = client.post(
            f"/assessments/{started['id']}/submit",
            json={"answers": _correct_answers(started)},
            headers=_headers(assessment_context["other_id"]),
        )
    assert response.status_code == 404


def test_scoring_uses_persisted_server_rubric_not_mutated_question_rows(assessment_context):
    started = _start(assessment_context)
    with SessionLocal() as db:
        for question_id in [question["id"] for question in started["questions"]]:
            db.get(CodingQuestion, question_id).expected_answer_keywords = ["changed-after-start"]
        db.commit()

    with TestClient(app) as client:
        response = client.post(
            f"/assessments/{started['id']}/submit",
            json={"answers": _correct_answers(started)},
            headers=_headers(assessment_context["owner_id"]),
        )
    assert response.status_code == 200
    assert response.json()["percentage"] == 100


def test_identical_submission_replay_is_idempotent_and_changed_replay_conflicts(assessment_context):
    started = _start(assessment_context)
    answers = _correct_answers(started)
    headers = _headers(assessment_context["owner_id"])
    with TestClient(app) as client:
        first = client.post(f"/assessments/{started['id']}/submit", json={"answers": answers}, headers=headers)
        replay = client.post(f"/assessments/{started['id']}/submit", json={"answers": answers}, headers=headers)
        changed = client.post(
            f"/assessments/{started['id']}/submit",
            json={"answers": {key: f"changed {value}" for key, value in answers.items()}},
            headers=headers,
        )

    assert first.status_code == replay.status_code == 200
    assert first.json() == replay.json()
    assert changed.status_code == 409


def test_concurrent_changed_submissions_complete_once(assessment_context):
    started = _start(assessment_context)
    first_answers = _correct_answers(started)
    second_answers = {key: f"different {value}" for key, value in first_answers.items()}
    barrier = Barrier(2)

    def submit(answers: dict[str, str]) -> int:
        with SessionLocal() as db:
            barrier.wait()
            try:
                mock_interview_service.submit_assessment(db, assessment_context["owner_id"], started["id"], answers)
                return 200
            except HTTPException as exc:
                db.rollback()
                return exc.status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        statuses = sorted(executor.map(submit, (first_answers, second_answers)))

    assert statuses == [200, 409]


def test_submission_enforces_assessment_time_limit(assessment_context):
    started = _start(assessment_context)
    with SessionLocal() as db:
        attempt = db.get(AssessmentAttempt, started["id"])
        attempt.started_at = datetime.now(UTC) - timedelta(minutes=11)
        db.commit()

    with TestClient(app) as client:
        response = client.post(
            f"/assessments/{started['id']}/submit",
            json={"answers": _correct_answers(started)},
            headers=_headers(assessment_context["owner_id"]),
        )

    assert response.status_code == 409
    assert response.json()["detail"] == "Assessment time limit has expired."
    with SessionLocal() as db:
        assert db.get(AssessmentAttempt, started["id"]).status == "expired"


def test_legacy_attempt_without_persisted_assignment_fails_closed(assessment_context):
    with SessionLocal() as db:
        attempt = AssessmentAttempt(
            user_id=assessment_context["owner_id"],
            assessment_id=assessment_context["assessment_id"],
            answers={},
        )
        db.add(attempt)
        db.commit()
        attempt_id = attempt.id

    with TestClient(app) as client:
        response = client.post(
            f"/assessments/{attempt_id}/submit",
            json={"answers": {str(assessment_context['question_ids'][0]): "alpha-keyword"}},
            headers=_headers(assessment_context["owner_id"]),
        )
    assert response.status_code == 409
    assert "Start a new assessment" in response.json()["detail"]
