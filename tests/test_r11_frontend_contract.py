from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend" / "src"


def read(relative: str) -> str:
    return (FRONTEND / relative).read_text(encoding="utf-8")


def _relative_luminance(hex_color: str) -> float:
    channels = [int(hex_color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
    linear = [channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4 for channel in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast_ratio(foreground: str, background: str) -> float:
    first, second = _relative_luminance(foreground), _relative_luminance(background)
    return (max(first, second) + 0.05) / (min(first, second) + 0.05)


def test_r11_warning_tokens_meet_normal_text_contrast_in_both_themes():
    theme = read("theme/theme.ts")
    colors = re.findall(r'main: "(#[0-9a-f]{6})", light: "(#[0-9a-f]{6})", dark: "(#[0-9a-f]{6})", contrastText: "(#[0-9a-f]{6})"', theme)
    assert ("#9a3412", "#ffedd5", "#7c2d12", "#ffffff") in colors
    assert ("#ffcc80", "#ffe0b2", "#e65100", "#1f1b16") in colors
    light_main, _, _, light_text = ("#9a3412", "#ffedd5", "#7c2d12", "#ffffff")
    dark_main, _, _, dark_text = ("#ffcc80", "#ffe0b2", "#e65100", "#1f1b16")
    assert _contrast_ratio(light_main, "#ffffff") >= 4.5
    assert _contrast_ratio(light_text, light_main) >= 4.5
    assert _contrast_ratio(dark_main, "#10131a") >= 4.5
    assert _contrast_ratio(dark_text, dark_main) >= 4.5


def test_r11_shared_secondary_and_error_tokens_cover_text_and_filled_controls():
    theme = read("theme/theme.ts")
    assert 'const secondary = { main: light ? "#007a65" : "#5de1c3" };' in theme
    assert 'const error = light' in theme
    assert _contrast_ratio("#007a65", "#ffffff") >= 4.5
    assert _contrast_ratio("#5de1c3", "#10131a") >= 4.5
    assert _contrast_ratio("#d32f2f", "#ffffff") >= 4.5
    assert _contrast_ratio("#ef5350", "#10131a") >= 4.5
    assert _contrast_ratio("#1f1b16", "#ef5350") >= 4.5


def test_r114_learning_recommendations_use_server_contract_and_sensitive_lifecycle():
    api = read("api/learningApi.ts")
    panel = read("components/LearningRecommendationsPanel.tsx")
    assert '"/learning/recommendations"' in api
    assert "next_cursor" in api and "certificate_cost" in api
    assert "useSensitiveRequestScope" in panel
    assert "isAuthorizationLoss" in panel and "setData(null)" in panel
    assert "TARGET_STALE" in panel and "CATALOG_CHANGED" in panel
    assert 'role="status"' in panel
    assert "safeExternalUrl" in panel
    assert 'rel="noopener noreferrer"' in panel


def test_r114_candidate_credentials_are_typed_csrf_mutations_and_memory_only():
    api = read("api/credentialApi.ts")
    page = read("pages/Credentials.tsx")
    assert '"/credentials"' in api
    assert "/request-review" in api and "/withdraw" in api and "/resubmit" in api
    assert "/admin/credentials/" in api and "/lifecycle" in api
    assert '"X-CSRF-Token"' in api
    assert "newCredentialCommandKey" in page
    assert "useSensitiveRequestScope" in page
    assert "isAuthorizationLoss" in page and "setCredentials([])" in page
    assert "VERIFIED_MANUAL" in page and "issuer authenticity is not confirmed" in page
    assert "localStorage" not in page
    assert 'role="alert"' in page and 'role="status"' in page


def test_r114_admin_review_requires_step_up_and_keeps_decisions_server_authoritative():
    panel = read("components/CredentialReviewPanel.tsx")
    dashboard = read("pages/AdminDashboard.tsx")
    assert "MfaStepUpDialog" in panel
    assert "recent TOTP" in panel
    assert "reviewCredential" in panel and "transitionCredentialLifecycle" in panel
    assert "CredentialReviewPanel" in dashboard and "Credential review" in dashboard
    assert "evidence_url" not in panel


def test_r114_learning_and_roadmap_links_have_local_safe_url_guard():
    learning = read("pages/LearningDashboard.tsx")
    roadmap = read("pages/Roadmap.tsx")
    learning_api = read("api/learningApi.ts")
    assert "LearningRecommendationsPanel" in learning and "LearningRecommendationsPanel" in roadmap
    assert 'scopeKey="no-active-target"' in learning and 'scopeKey="no-active-target"' in roadmap
    assert "safeExternalUrl" in roadmap
    assert "safeExternalUrl" in learning_api
    assert "noopener noreferrer" in roadmap
    assert "noopener noreferrer" in read("components/LearningRecommendationsPanel.tsx")


def test_r114_navigation_and_route_expose_candidate_credentials_without_new_storage():
    navigation = read("navigation/navigation.ts")
    routes = read("routes/AppRoutes.tsx")
    assert 'path: "/credentials"' in navigation
    assert 'path="/credentials"' in routes
    assert "localStorage" not in read("api/credentialApi.ts")


def test_r11_recommendation_browser_contract_requires_loaded_metadata_not_transparency_terms():
    spec = (ROOT / "frontend" / "e2e" / "specs" / "r11-learning-credentials.spec.ts").read_text(encoding="utf-8")
    panel = read("components/LearningRecommendationsPanel.tsx")
    assert 'getByTestId("learning-recommendation-item")' in spec
    assert 'toHaveCount(await items.count())' in spec
    assert "Recommendations never use premium, commission or hiring signals" in spec
    assert 'item).not.toContainText(/premium|commission|hiring signal/i)' in spec
    assert 'data-testid="learning-recommendation-item"' in panel
    assert 'expect(panel).not.toContainText(/premium|commission|hiring signal/i)' not in spec


def test_r11_diagnostics_are_opt_in_sanitized_and_replayed_by_guarded_runner():
    diagnostics = (ROOT / "frontend" / "e2e" / "support" / "r11Diagnostics.ts").read_text(encoding="utf-8")
    runner = (ROOT / "scripts" / "run-e2e.ps1").read_text(encoding="utf-8")
    for field in ("request_initiated=", "status=", "target_state=", "json_parse=", "schema_valid=", "schema_rejection=", "group_count=", "rendered_branch=", "response_item_count=", "response_count=", "first_response_item_count=", "ui_rejection=", "metadata_count=", "alert_count=", "navigation_path=", "main_present=", "ui_branch=", "selected_state=", "authorized_action_count=", "rendered_action_count=", "dialog_present=", "dialog_type=", "dialog_submit_present=", "dialog_submit_enabled="):
        assert field in diagnostics
    assert 'SJSG_E2E_DIAGNOSTIC === "1"' in diagnostics
    assert "[r11-diagnostic]" in diagnostics
    assert "recommendations|credentials|admin_credentials" in runner
    for forbidden in ("response.body", "Authorization", "cookie", "token", "evidence_url", "screenshot", "trace", "video"):
        assert forbidden not in diagnostics


def test_r11_credential_dialog_and_admin_tab_contracts_match_rendered_semantics():
    spec = (ROOT / "frontend" / "e2e" / "specs" / "r11-learning-credentials.spec.ts").read_text(encoding="utf-8")
    credentials = read("pages/Credentials.tsx")
    admin = read("pages/AdminDashboard.tsx")
    assert 'getByRole("button", { name: "Save", exact: true })' in spec
    assert 'name: "Save credential"' not in spec
    assert '<DialogTitle>{title}</DialogTitle>' in credentials
    assert 'mode === "create" ? "Add credential claim" : mode === "resubmit" ? "Resubmit credential claim"' in credentials
    assert 'mode === "review" ? "Request manual review" : "Withdraw credential claim"' in credentials
    assert 'mode === "review" ? "Request review" : "Withdraw"' in credentials
    assert '<Button type="submit" variant="contained" disabled={saving}>' in credentials
    assert ': "Save"}</Button>' in credentials
    assert 'role="tabpanel"' in admin and 'aria-labelledby={`admin-tab-${tabKey}`}' in admin
    assert 'getByRole("tabpanel", { name: "Credential review", exact: true })' in spec


def test_r11_admin_browser_contract_matches_all_seven_source_tabs():
    spec = (ROOT / "frontend" / "e2e" / "specs" / "navigation-accessibility.spec.ts").read_text(encoding="utf-8")
    dashboard = read("pages/AdminDashboard.tsx")
    expected = (
        ("Overview", "admin-tab-overview", "admin-tabpanel-overview"),
        ("Users", "admin-tab-users", "admin-tabpanel-users"),
        ("Companies", "admin-tab-companies", "admin-tabpanel-companies"),
        ("Jobs", "admin-tab-jobs", "admin-tabpanel-jobs"),
        ("Credential review", "admin-tab-credential-review", "admin-tabpanel-credential-review"),
        ("Payment reconciliation", "admin-tab-reconciliation", "admin-tabpanel-reconciliation"),
        ("Audit log", "admin-tab-audit-log", "admin-tabpanel-audit-log"),
    )
    assert 'const expectedTabs = [' in spec
    assert 'toHaveCount(expectedTabs.length)' in spec
    assert 'toHaveAccessibleName(expected.name)' in spec
    for label, tab_id, panel_id in expected:
        assert f'<Tab label="{label}" id="{tab_id}" aria-controls="{panel_id}" />' in dashboard
        assert f'{{ name: "{label}", id: "{tab_id}", panel: "{panel_id}" }}' in spec
    assert 'role="tabpanel"' in dashboard
    assert 'aria-labelledby={`admin-tab-${tabKey}`}' in dashboard
