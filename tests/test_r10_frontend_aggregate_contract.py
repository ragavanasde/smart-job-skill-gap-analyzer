from datetime import UTC, datetime
import os
from pathlib import Path
import re
import shutil
import subprocess
from uuid import uuid4

from app.schemas.employer_job import EmployerApplicantView
from app.services.employer_recruitment_service import ApplicantRelease
from app.api.employer_recruitment_api import _view


ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend" / "src"


def _read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def _frontend(relative: str) -> str:
    return (FRONTEND / relative).read_text(encoding="utf-8")


def test_r105_openapi_adds_only_authenticated_read_compatibility_routes():
    from app.main import app

    paths = app.openapi()["paths"]
    assert "get" in paths["/organizations/{organization_id}/job-publications"]
    assert "get" in paths["/job-submissions"]
    assert "post" in paths["/job-submissions"]
    assert "get" in paths["/job-submissions/{submission_id}/recruitment-status"]
    assert not any(path.startswith("/public/recruitment") for path in paths)


def test_employer_applicant_response_is_an_explicit_safe_allowlist():
    assert set(EmployerApplicantView.model_fields) == {
        "submission_public_id",
        "job_id",
        "job_title",
        "candidate_display_name",
        "contact_email",
        "submitted_at",
        "submission_state",
        "stage",
        "stage_version",
        "interview_at",
        "interview_url",
        "resume_available",
        "history",
    }
    assert not set(EmployerApplicantView.model_fields).intersection(
        {
            "resume_body",
            "resume_url",
            "private_notes",
            "other_applications",
            "premium_status",
            "session",
            "mfa",
            "access_events",
        }
    )


def test_employer_detail_adapter_normalizes_internal_history_tuples():
    occurred_at = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
    release = ApplicantRelease(
        case_cursor=1,
        submission_public_id=uuid4(),
        job_id=42,
        job_title="Synthetic Backend Engineer",
        candidate_display_name="Synthetic Candidate",
        contact_email="candidate@example.test",
        submitted_at=occurred_at,
        submission_state="ACTIVE",
        stage="UNDER_REVIEW",
        stage_version=2,
        interview_at=None,
        interview_url=None,
        resume_available=False,
        history=(("SUBMITTED", occurred_at), ("UNDER_REVIEW", occurred_at)),
    )

    view = _view(release)

    assert [entry.model_dump() for entry in view.history] == [
        {"stage": "SUBMITTED", "occurred_at": occurred_at},
        {"stage": "UNDER_REVIEW", "occurred_at": occurred_at},
    ]


def test_sensitive_frontend_state_is_abortable_generation_bound_and_not_persisted():
    hook = _frontend("hooks/useSensitiveRequestScope.ts")
    pages = "".join(
        _frontend(path)
        for path in (
            "pages/EmployerJobs.tsx",
            "pages/EmployerRecruitment.tsx",
            "components/CandidateSubmissionDialog.tsx",
            "components/CandidateRecruitmentStatusPanel.tsx",
        )
    )
    assert "AbortController" in hook
    assert "requestGeneration === generation.current" in hook
    assert "URL.revokeObjectURL" in hook
    assert "scopeKey, user?.id" in hook
    assert pages.count("request.isCurrent()") >= 10
    assert "revokeObjectUrl(url)" in pages
    assert "localStorage" not in pages + hook
    assert "sessionStorage" not in pages + hook
    assert "if (selectedId) clear();" in _frontend("pages/EmployerJobs.tsx")
    assert "const sequence = ++listRequestSequence.current;" in _frontend("pages/EmployerRecruitment.tsx")
    assert "const sequence = ++detailRequestSequence.current;" in _frontend("pages/EmployerRecruitment.tsx")
    assert "listEmployerApplicants(selectedId, cursor, request.signal)" in _frontend("pages/EmployerRecruitment.tsx")
    assert "if (!append)" in _frontend("pages/EmployerRecruitment.tsx")
    assert "setApplicants([]);" in _frontend("pages/EmployerRecruitment.tsx")


def test_recruitment_tenant_and_logout_changes_clear_sensitive_views():
    hook = _frontend("hooks/useSensitiveRequestScope.ts")
    page = _frontend("pages/EmployerRecruitment.tsx")
    assert "scopeKey, user?.id" in hook
    assert "for (const controller of controllers.current) controller.abort();" in hook
    assert "for (const url of objectUrls.current) URL.revokeObjectURL(url);" in hook
    assert "if (!append)" in page
    assert "setApplicants([]);" in page
    assert "setSelectedApplicant(null);" in page


def test_candidate_consent_is_explicit_bounded_and_server_derived():
    dialog = _frontend("components/CandidateSubmissionDialog.tsx")
    client = _frontend("api/jobSubmissionsApi.ts")
    assert 'useState(false)' in dialog
    assert 'CONSENT_POLICY_VERSION = "r10.3-v1"' in client
    assert '["identity_contact", "selected_resume"]' in client
    assert '["identity_contact", "bounded_profile"]' in client
    assert "candidate_application_id: null" in client
    request_boundary = client.split("export async function submitCandidateJob", 1)[1].split(
        "export async function withdrawCandidateSubmission", 1
    )[0]
    for forbidden in (
        "candidate_user_id",
        "organization_id",
        "material_digest",
        "consented_at:",
        "premium_status",
        "resume_body",
    ):
        assert forbidden not in dialog + request_boundary


def test_mutation_retries_keep_original_payload_version_and_idempotency_identity():
    jobs = _frontend("pages/EmployerJobs.tsx")
    recruitment = _frontend("pages/EmployerRecruitment.tsx")
    submission = _frontend("components/CandidateSubmissionDialog.tsx")
    withdrawal = _frontend("components/CandidateRecruitmentStatusPanel.tsx")
    assert "execute: () => Promise<void>" in jobs
    assert "if (operation) await runPrivileged(operation)" in jobs
    assert "originalApplicant" in recruitment and "originalCommand" in recruitment
    assert "expected_state_version: applicant.stage_version" in _frontend(
        "api/employerRecruitmentApi.ts"
    )
    assert "pending.current.signature !== signature" in submission
    assert "candidate-submit:${job.employer_publication_id}" in submission
    assert "candidate-withdraw:${pendingWithdrawal.public_id}:v${pendingWithdrawal.state_version}" in withdrawal
    assert "setTimeout" not in jobs + recruitment + submission + withdrawal


def test_recruitment_ui_keeps_backend_authoritative_and_human_controlled():
    page = _frontend("pages/EmployerRecruitment.tsx")
    assert "active TOTP-authenticated organization membership is required" in page
    assert "This app does not make automated hiring decisions" in page
    assert "selectedApplicant.resume_available" in page
    assert 'rel="noopener noreferrer"' in page
    assert "allowedTargets" in page
    assert "premium" not in page.casefold()
    assert "ranking" not in page.casefold()


def test_recruitment_detail_evidence_requires_current_authorized_response():
    page = _frontend("pages/EmployerRecruitment.tsx")
    assert "getEmployerApplicant" in page
    assert "if (request.isCurrent() && sequence === detailRequestSequence.current) setSelectedApplicant(detail);" in page
    assert "{selectedApplicant && (" in page
    assert "Access evidence records authorization and release" in page
    assert "recruitmentError(caught, \"Applicant disclosure is no longer authorized.\")" in page


def test_r105_navigation_and_real_backend_browser_contract_are_present():
    routes = _frontend("routes/AppRoutes.tsx")
    navigation = _frontend("navigation/navigation.ts")
    spec = _read("frontend/e2e/specs/employer-recruitment.spec.ts")
    assert 'path="/employer-jobs"' in routes
    assert 'path="/employer-recruitment"' in routes
    assert 'path: "/employer-jobs"' in navigation
    assert 'path: "/employer-recruitment"' in navigation
    assert 'new URL(response.url()).pathname === "/job-submissions"' in spec
    assert "R10 Synthetic Backend Engineer" in spec
    assert "R10 Synthetic Platform Engineer" in spec
    assert 'getByRole("region", { name: "R10 Synthetic Backend Engineer job draft" })' in spec
    assert 'getByText("Publication: PUBLISHED", { exact: true })' in spec
    assert 'getByRole("region", { name: "R10 Synthetic Backend Engineer" })' in spec
    assert 'getByRole("region", { name: "R10 Synthetic Platform Engineer" })' in spec
    assert 'getByRole("region", { name: "Employer submissions" })' in spec


def test_employer_diagnostics_are_opt_in_sanitized_and_visible_on_failure():
    spec = _read("frontend/e2e/specs/employer-recruitment.spec.ts")
    runner = _read("scripts/run-e2e.ps1")
    assert 'process.env.SJSG_E2E_DIAGNOSTIC !== "1"' in spec
    assert "__SJSG_E2E_DIAGNOSTIC__" in spec
    assert "appendFileSync" in spec
    assert "job_drafts request_not_initiated" in spec
    assert "job_drafts request_failed" in spec
    assert "job_drafts unmatched_response" in spec
    assert "job_drafts request_initiated_without_response" in spec
    assert "recruitment_list request_not_initiated" in spec
    assert "recruitment_detail request_not_initiated" in spec
    assert "intentional_abort" in spec
    assert "transport_failure" in spec
    assert 'failureClass: "browser_network"' in spec
    assert 'failureClass: "browser_timeout"' in spec
    assert "unexpected_cancellation" in spec
    assert "stale_generation_rejection" in spec
    assert "recruitment_list request_initiated_without_response" in spec
    assert "recruitment_detail request_initiated_without_response" in spec
    assert "recruitment_list status=" in spec
    assert "recruitment_detail status=" in spec
    assert "http_failure" in spec
    assert 'parseOutcome: "ok" | "unavailable"' in spec
    assert "parse=${parseOutcome}" in spec
    assert "recruitment unmatched_response" in spec
    assert "organizations status=" in spec
    assert "job_drafts status=" in spec
    assert "Get-Content -LiteralPath $resultPath" in runner
    assert 'if ($env:SJSG_E2E_DIAGNOSTIC -eq "1")' in runner
    assert "[r10.5-diagnostic] job_drafts diagnostics_unavailable" in runner
    diagnostic_gate = runner.index('if ($env:SJSG_E2E_DIAGNOSTIC -eq "1")')
    replay = runner.index("Get-Content -LiteralPath $resultPath", diagnostic_gate)
    fallback = runner.index('[r10.5-diagnostic] job_drafts diagnostics_unavailable', replay)
    assert diagnostic_gate < replay < fallback
    assert "recruitment(?:_list|_detail|)?" in runner
    for forbidden in ("--trace", "screenshot", "video", "response.body", "Authorization"):
        assert forbidden not in spec
    assert "assertNoSeriousAxeViolations" in spec
    assert "toHaveCount(0)" in spec


def test_employer_organization_diagnostics_are_sanitized_and_flushed_on_failure():
    spec = _read("frontend/e2e/specs/employer-organizations.spec.ts")
    runner = _read("scripts/run-e2e.ps1")
    for field in (
        "expected_route_reached=",
        "main_present=",
        "auth_class=",
        "organization_request_initiated=",
        "organization_status=",
        "json_parse=",
        "authorized_organization_count=",
        "ui_branch=",
        "heading_role_present=",
        "expected_heading_text_match=",
        "empty_text_without_heading_role=",
        "alert_count=",
        "alert_ids=",
        "redirected=",
        "request_cancelled=",
    ):
        assert field in spec
    assert "await diagnostics.flush();" in spec
    assert "appendFileSync" in spec
    assert "process.env.SJSG_E2E_DIAGNOSTIC !== \"1\"" in spec
    assert 'Set-Content -LiteralPath $resultPath -Value ""' in runner
    # The diagnostic allowlist includes the E2 organization and generic
    # organization records with other sanitized channels between them; assert
    # both named channels rather than relying on their adjacency in a regex.
    assert "employer_organizations" in runner and "organizations" in runner
    for forbidden in ("response.body", "Authorization", "cookie", "token", "screenshot", "trace", "video"):
        assert forbidden not in spec


def test_axe_diagnostics_are_opt_in_sanitized_and_replayed_after_failure():
    assertions = _read("frontend/e2e/support/assertions.ts")
    runner = _read("scripts/run-e2e.ps1")
    assert 'process.env.SJSG_E2E_DIAGNOSTIC === "1"' in assertions
    assert "[r13-diagnostic] accessibility" in assertions
    for field in (
        "target=",
        "tag=",
        "role=",
        "component=",
        "visible_label=",
        "accessible_name=",
        "accessible_name_source=",
        "visible_text_in_name=",
        "node_count=",
        "navbar_label_present=",
        "aria_labelledby_present=",
        "title_present=",
        "avatar_descendant=",
        "badge_descendant=",
        "tooltip_relation=",
        "checks=",
    ):
        assert field in assertions
    assert "sanitizeA11yTarget" in assertions
    assert "accessibility|employer_organizations" in runner
    diagnostic_start = assertions.index("async function emitAxeNodeDiagnostics")
    diagnostic_end = assertions.index(
        "export async function assertNoSeriousAxeViolations", diagnostic_start
    )
    diagnostic_source = assertions[diagnostic_start:diagnostic_end]
    for forbidden in (
        "outerHTML", "innerHTML", "response.body", "Authorization", "cookie",
        "token", "screenshot", "trace", "video",
    ):
        assert forbidden not in diagnostic_source


def test_employer_security_alerts_are_semantically_scoped_and_exact():
    recruitment = _read("frontend/e2e/specs/employer-recruitment.spec.ts")
    organizations = _read("frontend/e2e/specs/employer-organizations.spec.ts")
    organization_page = _frontend("pages/EmployerOrganizations.tsx")
    assert 'candidatePage.getByRole("main")' in recruitment
    assert 'hasText: /^Recruitment authorization changed\\. Sensitive applicant data was cleared\\.$/' in recruitment
    assert 'hasText: /^Employer authorization is unavailable\\. An active TOTP-authenticated organization membership is required\\.$/' in recruitment
    assert 'hasText: /^This organization is suspended\\. Tenant operations are disabled\\.$/' in organizations
    assert 'hasText: /Employer organization access requires an active TOTP-authenticated session\\./' in organizations
    assert 'response.request().method() === "GET"' in organizations
    assert 'expect((await organizationsResponse).status()).toBe(403);' in organizations
    assert 'hasText: /^Access evidence records authorization and release, not proof that any person viewed this content\\.$/' in recruitment
    assert 'hasText: /^Consented employer submission recorded\\.$/' in recruitment
    assert 'hasText: /^Withdrawal immediately revokes future disclosure and interview-link access after commit\\. Minimal consent and integrity evidence remains\\.$/' in recruitment
    assert 'getByRole("alert").filter({ hasText: /authorization changed|TOTP-authenticated/i })' not in recruitment
    assert 'if (organizations.length === 0)' in organization_page
    assert 'title="No available employer organization"' in organization_page
    assert 'Your account has no active organization membership. Candidate workflows remain available from the main navigation.' in organization_page
    assert 'if (error && organizations.length === 0)' in organization_page


def test_shared_profile_icon_button_name_contains_visible_avatar_initial():
    navbar = _frontend("components/Navbar.tsx")
    assert 'const profileInitial = user?.full_name?.trim().charAt(0).toUpperCase() || "";' in navbar
    assert 'aria-label={`Open profile menu${profileInitial ? ` for ${profileInitial}` : ""}`}' in navbar
    assert '{profileInitial || <PersonIcon />}' in navbar
    auth = _read("frontend/e2e/specs/auth-role-security.spec.ts")
    assert 'name: /^Open profile menu for [A-Z]$/' in auth


def test_notification_badge_label_matches_bounded_visible_count():
    notifications = _frontend("components/NotificationCenter.tsx")
    r13_spec = _read("frontend/e2e/specs/r13-privacy-reconciliation.spec.ts")
    assert 'const unreadCountLabel = unreadCount > 99 ? "99+" : String(unreadCount);' in notifications
    assert 'const notificationButtonLabel = `Notifications, ${unreadCountLabel} unread`;' in notifications
    assert 'aria-label={notificationButtonLabel}' in notifications
    assert 'badgeContent={unreadCount}' in notifications
    assert 'max={99}' in notifications
    assert 'name: /^Notifications(?:, .+ unread)?$/' in r13_spec
    assert 'candidatePage.route("**/notifications**"' in r13_spec
    assert 'emitNotificationOverlayDiagnostics(candidatePage, `open_${count}`);' in r13_spec
    assert 'await candidatePage.keyboard.press("Escape");' in r13_spec
    assert 'emitNotificationOverlayDiagnostics(candidatePage, `closed_${count}`);' in r13_spec
    assert 'await expect(notificationsButton).toBeFocused();' in r13_spec
    assert 'getByRole("progressbar", { name: "Loading notifications" })' in r13_spec
    assert 'Notifications could not be loaded.' in r13_spec
    assert 'expect(errorObserved.status()).toBe(503);' in r13_spec
    assert 'candidatePage.waitForResponse' in r13_spec
    assert 'expect(interceptedRequests).toBe(index + 1);' in r13_spec
    assert "toHaveAccessibleName(expectedLabel)" in r13_spec
    for label in (
        "Notifications, 0 unread", "Notifications, 1 unread",
        "Notifications, 10 unread", "Notifications, 99 unread",
        "Notifications, 99+ unread",
    ):
        assert f'"{label}"' in r13_spec


def test_employer_organization_empty_and_denied_states_are_not_conflated():
    page = _frontend("pages/EmployerOrganizations.tsx")
    api = _frontend("api/organizationApi.ts")
    # An empty authorized list is deliberately generic: it can represent a
    # candidate, an employer without a membership, or an inactive/revoked
    # membership. Only the API error path may expose the mapped 403 denial.
    empty_branch = page[page.index('if (organizations.length === 0)'):]
    assert 'Employer organization access requires an active TOTP-authenticated session.' not in empty_branch
    assert 'organizationErrorMessage(caught, "Unable to load employer organizations.")' in page
    assert 'error.response?.status === 403' in api
    assert 'Employer organization access requires an active TOTP-authenticated session.' in api


def test_employer_denial_finalizes_loading_before_sensitive_scope_clear():
    """A 403 must render the non-disclosing alert instead of an infinite spinner."""
    organizations = _frontend("pages/EmployerOrganizations.tsx")
    load_start = organizations.index("const loadOrganizations = useCallback")
    load_end = organizations.index("const loadMembers = useCallback", load_start)
    load = organizations[load_start:load_end]
    assert load.index("setLoading(false);") < load.index("if (isAuthorizationLoss(caught)) clear();")

    recruitment = _frontend("pages/EmployerRecruitment.tsx")
    deny_start = recruitment.index("const denyAndClear")
    deny_end = recruitment.index("useEffect(() =>", deny_start)
    deny = recruitment[deny_start:deny_end]
    assert deny.index("setLoading(false);") < deny.index("clear();")


def test_mui_alert_semantics_require_visible_text_filter_not_accessible_name():
    script = """
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import Alert from "@mui/material/Alert";

const text = "Employer organization access requires an active TOTP-authenticated session.";
const explicit = renderToStaticMarkup(React.createElement(Alert, { severity: "error", role: "alert" }, text));
const implicit = renderToStaticMarkup(React.createElement(Alert, { severity: "warning" }, "This organization is suspended. Tenant operations are disabled."));
if (!explicit.includes('role="alert"') || !implicit.includes('role="alert"')) throw new Error("MUI Alert role missing");
if (/aria-label=/.test(explicit) || /aria-label=/.test(implicit)) throw new Error("fixture unexpectedly supplies an alert accessible name");
if (!explicit.includes(text) || !implicit.includes("Tenant operations are disabled.")) throw new Error("MUI Alert visible text missing");
"""
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=ROOT / "frontend",
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_browser_suite_specs_match_runner_allowlist_and_have_no_named_mui_alert_assumptions(tmp_path):
    specs = sorted((ROOT / "frontend" / "e2e" / "specs").glob("*.spec.ts"))
    case_count = sum(
        len(re.findall(r"^\s*test\(\s*['\"]", spec.read_text(encoding="utf-8"), flags=re.MULTILINE))
        for spec in specs
    )
    # The aggregate contains the original R7-R10 workflows, the R11-R13
    # acceptance suites, the four isolated E1 catalog tests and the two E2
    # employer/catalog cases. Keep the
    # count explicit so a newly added spec cannot silently fall outside the
    # runner contract.
    assert case_count == 36
    runner = _read("scripts/run-e2e.ps1")
    validate_sets = re.findall(r'ValidateSet\(([^)]*)\)', runner, flags=re.DOTALL)
    spec_allowlist = next(value for value in validate_sets if ".spec.ts" in value)
    allowlist = set(spec_allowlist.replace('"', '').split(", "))
    assert allowlist == {spec.name for spec in specs}
    assert "r11-learning-credentials.spec.ts" in runner
    for spec in specs:
        source = spec.read_text(encoding="utf-8")
        assert 'getByRole("alert", { name:' not in source
    # Exercise the same direct Node CLI transport used by run-e2e.ps1. The
    # Windows .cmd shim reparses `%*`; an alternation in `--grep-invert`
    # previously became a command separator. A disposable fake browser path
    # is sufficient for `--list`, so this never starts a browser or database.
    node = shutil.which("node")
    assert node, "Node.js is required for the Playwright transport contract"
    cli = ROOT / "frontend" / "node_modules" / "@playwright" / "test" / "cli.js"
    assert cli.is_file()
    fake_browser = tmp_path / "msedge.exe"
    fake_browser.write_text("", encoding="utf-8")
    run_root = tmp_path / "run-root"
    run_root.mkdir()
    result = subprocess.run(
        [
            node,
            str(cli),
            "test",
            "--config=playwright.config.ts",
            "--grep-invert",
            "@e1|@e2",
            "--list",
        ],
        cwd=ROOT / "frontend",
        env={**os.environ, "SJSG_E2E_RUN_ROOT": str(run_root), "SJSG_E2E_BROWSER_PATH": str(fake_browser)},
        capture_output=True,
        text=True,
        check=False,
    )
    output = f"{result.stdout}\n{result.stderr}"
    assert result.returncode == 0, output
    assert "30 tests" in output
    assert "'e2' is not recognized" not in output
    assert 'node_modules\\@playwright\\test\\cli.js' in runner
    assert '$nodeExecutable $playwrightCli test' in runner
    assert 'node_modules\\.bin\\playwright.cmd' not in runner
    assert '"--grep-invert", "@e1|@e2"' in runner


def test_fixture_upgrade_is_additive_approval_bound_and_backup_verified():
    provisioner = _read("scripts/provision_isolated_e2e.py")
    backup = _read("scripts/backup-retained-e2e.ps1")
    assert "PRE_R10_MIGRATIONS = EXPECTED_MIGRATIONS[:12]" in provisioner
    assert "UPGRADE-sjsg_e2e_r7_isolated-12-to-16" in provisioner
    assert "verify_upgrade_backup_manifest()" in provisioner
    assert "apply_migrations(raw_url, E2E_DATABASE)" in provisioner
    assert "R10 Synthetic Backend Engineer" in provisioner
    assert "R10 Synthetic Platform Engineer" in provisioner
    assert "pg_dump" in backup and "pg_restore -l" in backup
    assert "Resume-Hashes" in backup
    assert "DROP DATABASE" not in backup
    assert "upgrade-retained" not in backup


def test_test_all_covers_every_r105_aggregate_gate():
    command = _read("test-all.cmd")
    runner = _read("scripts/run-e2e.ps1")
    assert "-VerifyLauncherRestart -RunStatic -RunPytest" in command
    for contract in (
        "Immutable migration hashes",
        "Retained synthetic fixture evidence",
        "Isolated pytest database guard",
        "E2E TypeScript",
        "Frontend lint",
        "Frontend build",
        "Python compilation",
        "Application OpenAPI import",
        "Full pytest regression",
        "Launcher shutdown/restart",
        "Invoke-BrowserSuite",
    ):
        assert contract in runner


def test_runner_enforces_fixture_guard_then_owned_start_readiness_and_restart_order():
    runner = _read("scripts/run-e2e.ps1")
    fixture_guard = runner.index("    Assert-BrowserDatabase")
    restart_gate = runner.index("if ($VerifyLauncherRestart)")
    browser = runner.index("    Invoke-BrowserSuite")
    assert fixture_guard < restart_gate < browser
    restart = runner[runner.index("function Restart-Launcher"):runner.index("function Invoke-FrontendStatic")]
    launcher_start = runner[runner.index("function Start-LauncherAndWait"):runner.index("function Assert-Environment")]
    assert launcher_start.index('"start-dev.cmd"') < launcher_start.index("Assert-LauncherReady $label")
    assert restart.index('Start-LauncherAndWait "Initial launcher start"') < restart.index('"stop-dev.cmd"')
    assert restart.index('"stop-dev.cmd"') < restart.index('Start-LauncherAndWait "Launcher restart"')
    assert "launcherStatePath" in runner
    assert "readiness_diagnostic label=" in runner
    assert "backend_listener=" in runner and "frontend_listener=" in runner


def test_runner_readiness_and_cleanup_fail_closed_without_unrelated_process_control():
    runner = _read("scripts/run-e2e.ps1")
    assert 'Fail "$label has no launcher-owned service state after startup."' in runner
    assert 'Fail "$label is not ready at its verified loopback URL."' in runner
    assert "Remove-RunRoot" in runner and "Restore-Environment" in runner
    assert "Stop-Process" not in runner
    launcher = _read("scripts/dev-launcher.ps1")
    assert "Write-SanitizedStartupDiagnostics" in launcher
    assert "Stop-StartedService" in launcher
    assert "no unrelated process was stopped" in launcher


def test_runner_starts_owned_launcher_after_stopped_fixture_before_non_restart_browser_path():
    runner = _read("scripts/run-e2e.ps1")
    ensure = runner[runner.index("function Ensure-LauncherReady"):runner.index("function Assert-Environment")]
    assert 'Test-Path -LiteralPath $launcherStatePath -PathType Leaf' in ensure
    assert 'Assert-LauncherReady $label' in ensure
    assert 'Start-LauncherAndWait $label' in ensure
    startup = runner[runner.index("function Start-LauncherAndWait"):runner.index("function Ensure-LauncherReady")]
    assert 'Write-ReadinessDiagnostics "$label startup failure"' in startup
    # The main execution block now performs the R12/R11 spec guard before
    # assigning the secret scope. Anchor at the top-level try block rather than
    # depending on that incidental statement adjacency.
    main_start = runner.index("try {", runner.index("function Remove-RunRoot"))
    main = runner[main_start:]
    assert 'Ensure-LauncherReady "Launcher startup"' in main
    assert main.index('Ensure-LauncherReady "Launcher startup"') < main.index('Invoke-BrowserSuite')


def test_all_browser_entrypoints_share_guard_then_readiness_lifecycle():
    runner = _read("scripts/run-e2e.ps1")
    smoke = _read("test-e2e-smoke.cmd")
    focused = _read("test-e2e.cmd")
    aggregate = _read("test-all.cmd")
    assert "-Suite Smoke" in smoke
    assert "-Suite Full -VerifyLauncherRestart" in focused
    assert "-VerifyLauncherRestart -RunStatic -RunPytest" in aggregate
    assert "Assert-BrowserDatabase" in runner
    assert "Ensure-LauncherReady \"Launcher startup\"" in runner
    assert "Invoke-BrowserSuite" in runner
