from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _frontend_source(relative_path: str) -> str:
    return (ROOT / "frontend" / "src" / relative_path).read_text(encoding="utf-8")


def test_candidate_coding_page_uses_only_safe_rubric_submission_calls():
    source = _frontend_source("pages/CodingPractice.tsx")

    for required in (
        "getAssessments",
        "startAssessment",
        "submitAssessment",
        "getAssessmentHistory",
        "getRecommendedCoding",
    ):
        assert required in source

    for forbidden in (
        "getCodingExecutionHealth",
        "runCoding",
        "runCustomCoding",
        "submitCoding",
        "runner-health",
        "custom-test",
        "submit-code",
        "coding-practice/run",
    ):
        assert forbidden not in source


def test_candidate_execution_controls_are_removed_without_dependency_cleanup():
    source = _frontend_source("pages/CodingPractice.tsx")
    package = (ROOT / "frontend" / "package.json").read_text(encoding="utf-8")

    assert "@monaco-editor/react" not in source
    assert "<Editor" not in source
    assert "Run Tests" not in source
    assert "Submit Hidden Tests" not in source
    assert "Custom input" not in source
    assert "Code is never executed here." in source
    assert '"@monaco-editor/react"' in package


def test_safe_assessments_and_historical_attempt_evidence_remain_visible():
    source = _frontend_source("pages/CodingPractice.tsx")
    api = _frontend_source("api/mockInterviewApi.ts")

    assert "current.examples.map" in source
    assert "current.hints.map" in source
    assert "Why recommended:" in source
    assert "stored deterministic rubric" in source
    assert "Safe-rubric assessment history" in source
    assert "Historical execution attempts" in source
    assert "Preserved as read-only evidence" in source
    assert 'api.get<AssessmentHistoryItem[]>("/assessments/history")' in api
    assert 'api.get<CodingHistoryItem[]>("/coding-practice/history")' in api
