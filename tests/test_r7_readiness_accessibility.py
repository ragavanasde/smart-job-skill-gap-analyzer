from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend" / "src"


def _source(relative_path: str) -> str:
    return (FRONTEND / relative_path).read_text(encoding="utf-8")


def test_safe_rubric_page_requires_complete_written_answers_and_preserves_retry_input():
    source = _source("pages/CodingPractice.tsx")

    assert "answeredCount === attempt.questions.length" in source
    assert "!allAnswered || submitting || Boolean(result)" in source
    assert "Your written answers remain on this page so you can retry." in source
    assert "maxLength: 10000" in source
    assert "submitAssessment(attempt.id, answers)" in source


def test_coding_assessment_forms_tabs_and_question_navigation_are_labelled():
    source = _source("pages/CodingPractice.tsx")

    assert 'aria-label="Coding assessment views"' in source
    assert 'role="tabpanel"' in source
    assert 'labelId="assessment-difficulty-label"' in source
    assert 'aria-label="Assessment question navigation"' in source
    assert 'aria-current={index === questionIndex ? "step" : undefined}' in source
    assert "Written solution for question" in source


def test_coding_assessment_layout_stacks_actions_at_narrow_widths():
    source = _source("pages/CodingPractice.tsx")

    assert source.count('direction={{ xs: "column", sm: "row" }}') >= 4
    assert 'p: { xs: 2, sm: 3 }' in source
    assert 'flexWrap="wrap"' in source
    assert 'overflowWrap: "anywhere"' in source


def test_mock_interview_selects_have_visible_programmatic_labels():
    source = _source("pages/MockInterview.tsx")

    assert '<InputLabel id="interview-type-label">Interview type</InputLabel>' in source
    assert 'labelId="interview-type-label"' in source
    assert '<InputLabel id="experience-level-label">Experience level</InputLabel>' in source
    assert 'labelId="experience-level-label"' in source
    assert 'aria-label="Mock interview views"' in source


def test_interview_trend_has_text_direction_and_does_not_depend_on_color():
    source = _source("pages/MockInterview.tsx")

    assert "improved by" in source
    assert "declined by" in source
    assert '"unchanged"' in source
    assert 'aria-hidden="true"' in source
    assert "color is supplementary" in source


def test_gamification_is_secondary_and_preserved_without_hiring_influence():
    learning = _source("pages/LearningDashboard.tsx")
    analytics = _source("pages/Analytics.tsx")
    career = _source("pages/CareerGPS.tsx")

    assert "Optional milestones and achievements" in learning
    assert "Progress completion remains the primary learning measure" in learning
    assert "These personal milestones do not affect hiring suitability" in learning
    assert "Optional personal milestones" in analytics
    assert "do not affect hiring suitability" in analytics
    assert 'title="Optional Milestones"' in career
    assert "never affect hiring suitability" in career
    assert "gamification.badges.map" in learning


def test_analytics_loading_and_chart_alternatives_are_accessibly_labelled():
    analytics = _source("pages/Analytics.tsx")
    charts = _source("components/ProfessionalAnalyticsCharts.tsx")

    assert '<LoadingState label="Loading detailed analytics" />' in analytics
    assert '<LoadingState label="Loading accessible chart details" />' in analytics
    assert charts.count("<Chart title=") == 10
    assert 'component="table"' in charts
    assert '<th scope="row">{item.name}</th>' in charts


def test_backend_execution_boundary_remains_present_and_fail_closed():
    api = (ROOT / "app" / "api" / "coding_practice_api.py").read_text(encoding="utf-8")
    service = (ROOT / "app" / "services" / "execution_service.py").read_text(encoding="utf-8")

    for route in ('@router.get("/runner-health")', '@router.post("/run")', '@router.post("/custom-test")', '@router.post("/submit-code")'):
        assert route in api
    assert "settings.execution_configuration_status().available" in service
    assert 'EXECUTION_UNAVAILABLE_STATUS = "RUNNER_UNAVAILABLE"' in service
    assert "if not self._configuration_available():" in service
