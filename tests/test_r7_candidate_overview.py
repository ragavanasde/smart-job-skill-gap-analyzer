from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
FRONTEND = PROJECT_ROOT / "frontend" / "src"


def _source(relative_path: str) -> str:
    return (FRONTEND / relative_path).read_text(encoding="utf-8")


def test_dashboard_is_a_concise_overview_without_duplicate_drill_down_requests():
    dashboard = _source("pages/Dashboard.tsx")

    assert "Candidate overview" in dashboard
    assert "dashboardService.getDashboard()" in dashboard
    assert "getCareerGPS" not in dashboard
    assert 'to="/analytics"' in dashboard
    assert 'to="/career-gps"' in dashboard
    assert "ApplicationStatusChart" not in dashboard
    assert "TopSkillsChart" not in dashboard


def test_candidate_workflow_exposes_the_approved_order_and_server_authority():
    workflow = _source("components/CandidateWorkflow.tsx")

    assert "Resume → Target → Roadmap → Learning" in workflow
    assert 'path: "/upload"' in workflow
    assert 'path: "/jobs"' in workflow
    assert 'path: "/roadmap"' in workflow
    assert 'path: "/learning"' in workflow
    assert "active target stored by the server" in workflow
    assert "Learning progress" in workflow


def test_workflow_presentation_is_shared_across_overview_roadmap_and_learning():
    dashboard = _source("pages/Dashboard.tsx")
    roadmap = _source("pages/Roadmap.tsx")
    learning = _source("pages/LearningDashboard.tsx")

    assert "<CandidateWorkflow" in dashboard
    assert "<CandidateWorkflow" in roadmap
    assert "<CandidateWorkflow" in learning


def test_active_target_summary_is_shared_and_never_infers_a_target():
    summary = _source("components/ActiveTargetSummary.tsx")
    dashboard = _source("pages/Dashboard.tsx")
    target_company = _source("pages/TargetCompany.tsx")
    career_gps = _source("pages/CareerGPS.tsx")

    assert "if (!target)" in summary
    assert 'to="/jobs"' in summary
    assert "target.role_title" in summary
    assert "target.company" in summary
    assert "<ActiveTargetSummary" in dashboard
    assert "<ActiveTargetSummary" in target_company
    assert "<ActiveTargetSummary" in career_gps


def test_learning_progress_is_restored_from_the_owned_server_record():
    context = _source("contexts/WorkflowContext.tsx")
    learning = _source("pages/LearningDashboard.tsx")

    assert "await getLearningProgress(storedPlan.roadmap_id)" in context
    assert "currentUserIdRef.current !== requestedUserId" in context
    assert 'item.item_type === "topic"' in context
    assert "setRoadmapProgress(totalTopics" in learning
    assert "await updateLearningProgress(learningPlan.roadmap_id, item)" in learning


def test_applications_remain_the_only_mutation_and_history_surface():
    dashboard = _source("pages/Dashboard.tsx")
    applications = _source("pages/ApplicationTracker.tsx")

    assert 'to="/applications"' in dashboard
    assert "Status changes, notes and complete history remain in Application Progress." in dashboard
    assert "createCustomApplication" not in dashboard
    assert "updateApplication" not in dashboard
    assert "applicationService.createCustomApplication" in applications
    assert "applicationService.updateApplication" in applications


def test_shared_page_states_distinguish_loading_error_and_empty_content():
    states = _source("components/PageState.tsx")
    applications = _source("pages/ApplicationTracker.tsx")
    target = _source("pages/TargetCompany.tsx")

    assert "export function LoadingState" in states
    assert "export function ErrorState" in states
    assert "export function EmptyState" in states
    assert 'role="alert"' in states
    assert 'label="Loading application history"' in applications
    assert "!loading && !error && applications.length === 0" in applications
    assert 'label="Loading target preparation"' in target
    assert "onRetry={load}" in target


def test_every_analytics_chart_has_a_text_table_alternative():
    charts = _source("components/ProfessionalAnalyticsCharts.tsx")

    assert charts.count("<Chart title=") == 10
    assert charts.count("summary=") >= 10
    assert 'aria-hidden="true"' in charts
    assert 'component="table"' in charts
    assert '<caption style={{ textAlign: "left" }}>{title} chart data</caption>' in charts
    assert '<th scope="col">Category</th>' in charts
    assert '<th scope="row">{item.name}</th>' in charts
