from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api import coding_practice_api
from app.models.content import CodingQuestion
from app.models.mock_interview import AssessmentAttempt, CodingAttempt
from app.services.execution_service import EXECUTION_UNAVAILABLE_STATUS, execution_service


class _Query:
    def __init__(self, rows):
        self.rows = list(rows)

    def filter(self, *_):
        return self

    def filter_by(self, **values):
        self.rows = [
            row for row in self.rows
            if all(getattr(row, name, None) == value for name, value in values.items())
        ]
        return self

    def order_by(self, *_):
        return self

    def limit(self, count):
        self.rows = self.rows[:count]
        return self

    def all(self):
        return self.rows

    def first(self):
        return self.rows[0] if self.rows else None


class _DB:
    def __init__(self, question=None, *, attempts=None, assessments=None):
        self.question = question
        self.attempts = attempts or []
        self.assessments = assessments or []
        self.added = []
        self.commits = 0

    def query(self, model):
        if model is CodingQuestion:
            return _Query([self.question] if self.question else [])
        if model is CodingAttempt:
            return _Query(self.attempts)
        if model is AssessmentAttempt:
            return _Query(self.assessments)
        raise AssertionError(f"Unexpected model: {model}")

    def add(self, value):
        self.added.append(value)

    def commit(self):
        self.commits += 1


def _question(question_id=7):
    return SimpleNamespace(
        id=question_id,
        active=True,
        verified=True,
        title="Largest value",
        difficulty="easy",
        category="Arrays",
        topic="Arrays",
        skill="Arrays",
        skills=["Arrays"],
        tags=[],
        source="Curated educational content",
        source_type="CURATED",
        description="Find the largest value.",
        input_format="Array",
        output_format="Integer",
        constraints="At least one item",
        examples=[{"input": "[1, 2]", "output": "2"}],
        explanation="Scan the values.",
        expected_complexity="O(n)",
        expected_space_complexity="O(1)",
        starter_code="def find_largest(arr):\n    pass",
        function_signature="find_largest(arr)",
        execution_mode="function",
        test_cases=[{"input": "[1, 2]", "expected": "2"}],
        hidden_test_cases=[{"input": "[-1]", "expected": "-1"}],
        hints=[],
    )


def _payload(question_id=7):
    return coding_practice_api.CodeRequest(
        question_id=question_id,
        code="def find_largest(arr):\n    return max(arr)",
        language="python",
    )


def test_run_custom_test_and_submit_are_all_fail_closed_without_attempt_records(monkeypatch):
    monkeypatch.setattr(
        execution_service,
        "execute",
        lambda **_: {
            "status": EXECUTION_UNAVAILABLE_STATUS,
            "message": "Code execution is unavailable in this environment.",
        },
    )
    user = SimpleNamespace(id=41)

    for endpoint in (coding_practice_api.run, coding_practice_api.custom_test, coding_practice_api.submit_code):
        db = _DB(_question())
        with pytest.raises(HTTPException) as exc_info:
            endpoint(_payload(), user=user, db=db)
        assert exc_info.value.status_code == 503
        assert exc_info.value.detail["status"] == EXECUTION_UNAVAILABLE_STATUS
        assert db.added == []
        assert db.commits == 0


def test_runner_health_uses_stable_503_status(monkeypatch):
    monkeypatch.setattr(
        execution_service,
        "health",
        lambda: {"status": EXECUTION_UNAVAILABLE_STATUS, "available": False, "message": "Unavailable"},
    )
    with pytest.raises(HTTPException) as exc_info:
        coding_practice_api.runner_health(SimpleNamespace(id=41))
    assert exc_info.value.status_code == 503
    assert exc_info.value.detail == {
        "status": EXECUTION_UNAVAILABLE_STATUS,
        "message": "Code execution is unavailable in this environment.",
    }


def test_eligible_question_is_required_before_runner_dispatch(monkeypatch):
    called = False

    def execute(**_):
        nonlocal called
        called = True
        return {}

    monkeypatch.setattr(execution_service, "execute", execute)
    with pytest.raises(HTTPException) as exc_info:
        coding_practice_api.run(_payload(question_id=999), user=SimpleNamespace(id=41), db=_DB())
    assert exc_info.value.status_code == 404
    assert not called


@pytest.mark.parametrize(("active", "verified"), [(False, True), (True, False)])
def test_inactive_or_unverified_questions_are_ineligible(monkeypatch, active, verified):
    question = _question()
    question.active = active
    question.verified = verified
    monkeypatch.setattr(execution_service, "execute", lambda **_: pytest.fail("execution should not be called"))
    with pytest.raises(HTTPException) as exc_info:
        coding_practice_api.run(_payload(), user=SimpleNamespace(id=41), db=_DB(question))
    assert exc_info.value.status_code == 404


def test_run_and_submit_forward_current_code_and_question_without_a_database(monkeypatch):
    captured = []
    monkeypatch.setattr(
        execution_service,
        "execute",
        lambda **kwargs: captured.append(kwargs) or {
            "status": "ACCEPTED",
            "message": "All tests passed.",
            "passed_tests": 1,
            "failed_tests": 0,
            "total_tests": 1,
            "runtime_ms": 1,
            "output": "2",
        },
    )
    question = _question()
    user = SimpleNamespace(id=41)
    run_db = _DB(question)
    submit_db = _DB(question)

    assert coding_practice_api.run(_payload(), user=user, db=run_db)["status"] == "ACCEPTED"
    assert coding_practice_api.submit_code(_payload(), user=user, db=submit_db)["status"] == "ACCEPTED"
    assert [item["function_signature"] for item in captured] == [question.function_signature] * 2
    assert [item["include_hidden"] for item in captured] == [False, True]
    assert run_db.added == []
    assert len(submit_db.added) == 1


def test_question_browsing_remains_available_without_execution(monkeypatch):
    monkeypatch.setattr(execution_service, "execute", lambda **_: pytest.fail("execution should not be called"))
    result = coding_practice_api.questions(
        difficulty=None,
        topic=None,
        skill=None,
        db=_DB(_question()),
        _=SimpleNamespace(id=41),
    )
    assert [item["title"] for item in result] == ["Largest value"]


def test_coding_history_is_filtered_to_its_owner():
    owned = SimpleNamespace(
        id=1,
        user_id=41,
        question_id=7,
        language="python",
        passed_tests=1,
        failed_tests=0,
        total_tests=1,
        status="ACCEPTED",
        runtime_ms=1,
        submitted_at=datetime.now(UTC),
    )
    other = SimpleNamespace(**{**owned.__dict__, "id": 2, "user_id": 99})
    result = coding_practice_api.history(
        user=SimpleNamespace(id=41),
        db=_DB(_question(), attempts=[owned, other]),
    )
    assert len(result) == 1
    assert result[0]["id"] == owned.id
