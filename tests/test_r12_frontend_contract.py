"""Database-independent R12.4 API-to-frontend contract checks.

These checks complement the guarded browser run: they verify that the single
typed client consumes the existing server contract and that the billing page
does not create a second authority or persist financial material.
"""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend" / "src"


def read(relative: str) -> str:
    return (FRONTEND / relative).read_text(encoding="utf-8")


def test_r124_typed_client_covers_only_existing_server_contract_and_csrf_mutations():
    source = read("api/subscriptionApi.ts")
    for route in (
        '"/subscriptions/plans"',
        '"/subscriptions/me"',
        '"/subscriptions/checkout"',
        "/subscriptions/${encodeURIComponent(subscriptionId)}/cancel",
        "/organizations/${encodeURIComponent(organizationId)}/subscription",
        "/organizations/${encodeURIComponent(organizationId)}/subscription/checkout",
        "/organizations/${encodeURIComponent(organizationId)}/subscription/${encodeURIComponent(subscriptionId)}/cancel",
        "/subscriptions/${encodeURIComponent(subscriptionId)}/razorpay/verify",
        "/organizations/${encodeURIComponent(organizationId)}/subscription/${encodeURIComponent(subscriptionId)}/razorpay/verify",
    ):
        assert route in source
    assert '"X-CSRF-Token"' in source
    assert "AbortSignal" in source
    assert "newSubscriptionCommandKey" in source
    assert "expected_version" in source and "expected_state_version" in source


def test_r124_checkout_callback_contract_is_server_bound_and_waits_for_capture():
    source = read("api/subscriptionApi.ts")
    schema = (ROOT / "app" / "schemas" / "subscription.py").read_text(encoding="utf-8")
    service = (ROOT / "app" / "services" / "razorpay_webhook_service.py").read_text(encoding="utf-8")
    assert "RazorpayCheckoutVerificationPayload" in source
    assert "awaiting_capture" in source and "awaiting_capture" in schema
    assert "expected_subscription_id" in service
    assert "Authorization verified; premium remains unavailable until capture webhook" in schema


def test_r124_billing_surface_is_server_derived_and_offline_disclosed():
    page = read("pages/Subscription.tsx")
    assert "getCandidateEntitlement" in page and "getOrganizationEntitlement" in page
    assert "listOrganizations" in page and "role === \"OWNER\"" in page
    assert "OFFLINE_DISCLOSURE" in page
    assert "no real charge is made" in page
    assert "production payment providers and monetization are disabled" in page
    assert "Premium is granted only after a confirmed entitlement read." in page
    assert "localStorage" not in page and "sessionStorage" not in page
    assert "window.location" not in page


def test_r124_page_covers_fail_closed_entitlement_states_and_free_context():
    page = read("pages/Subscription.tsx")
    for state in ("FREE_BASELINE", "ACTIVE", "PAST_DUE", "CANCEL_AT_PERIOD_END", "EXPIRED", "REVOKED", "RECONCILIATION_REQUIRED"):
        assert state in page
    assert "Free baseline" in page
    assert "premium is unavailable" in page
    assert "No employer billing context" in page
    assert "Only an active, verified organization OWNER" in page


def test_r124_mutations_preserve_payload_keys_and_prevent_duplicate_clicks():
    page = read("pages/Subscription.tsx")
    assert "commandKey.current ?? newSubscriptionCommandKey(operation)" in page
    assert "if (busy || !canMutate" in page
    assert "setBusy(true)" in page and "setBusy(false)" in page
    assert "no automatic retry was made" in read("api/subscriptionApi.ts")
    assert "await load()" in page


def test_r124_tenant_switch_and_logout_use_sensitive_request_abort_scope():
    page = read("pages/Subscription.tsx")
    scope = read("hooks/useSensitiveRequestScope.ts")
    assert "useSensitiveRequestScope" in page
    assert "scopeKey = String(user?.id ?? \"signed-out\")" in page
    assert "clear();" in page
    assert "commandKey.current = null" in page
    assert "request.isCurrent()" in page
    assert "request.signal" in page
    assert "cancel: () => controller.abort()" in scope
    assert "request.cancel();" in page
    assert "setPlans([]);" in page and "setOrganizations([]);" in page
    assert "void load();" in page


def test_r124_subscription_initial_load_is_not_cancelled_by_employer_context_effect():
    page = read("pages/Subscription.tsx")
    diagnostics = (ROOT / "frontend" / "e2e" / "support" / "r12Diagnostics.ts").read_text(encoding="utf-8")
    # The context effect must only clear when the audience actually changes;
    # an unconditional clear on its initial candidate run aborts the page-load
    # requests and leaves the billing surface in a permanent loading state.
    assert "if (previousAudience.current !== audience) clear();" in page
    assert "return () => {\n            request.cancel();" in page
    assert "subscription_ui" in diagnostics
    assert "schema=${observation?.schema" in diagnostics


def test_r124_entitlement_client_exposes_command_identity_without_provider_secrets():
    source = read("api/subscriptionApi.ts")
    assert "command_public_id" in source and "provider_reference" in source
    for forbidden in ("card_number", "cvv", "upi", "secret", "Authorization:"):
        assert forbidden not in source


def test_r124_server_has_one_central_feature_gate_that_fails_closed():
    source = (ROOT / "app" / "services" / "subscription_service.py").read_text(encoding="utf-8")
    assert "def entitlement_allows_feature" in source
    assert "def require_entitled_feature" in source
    assert 'entitlement.state in {"ACTIVE", "CANCEL_AT_PERIOD_END"}' in source
    assert "normalized in entitlement.features" in source
    assert "HTTP_403_FORBIDDEN" in source


def test_r124_navigation_and_route_are_one_billing_surface():
    navigation = read("navigation/navigation.ts")
    routes = read("routes/AppRoutes.tsx")
    assert 'label: "Subscription & Billing"' in navigation
    assert 'path: "/subscription"' in navigation
    assert 'path="/subscription"' in routes
    assert 'const Subscription = lazy(() => import("../pages/Subscription"));' in routes


def test_r124_subscription_region_uses_a_real_accessible_name_contract():
    page = read("pages/Subscription.tsx")
    assert '<Stack component="section" aria-labelledby="subscription-heading"' in page
    assert 'id="subscription-heading"' in page
    assert 'component="h1">Subscription and billing</Typography>' in page


def test_r124_browser_plan_assertion_counts_direct_cards_and_checks_server_metadata():
    spec = (ROOT / "frontend" / "e2e" / "specs" / "r12-subscription.spec.ts").read_text(encoding="utf-8")
    page = read("pages/Subscription.tsx")
    assert 'variant="h5" component="p"' in page
    assert ':scope > [role="listitem"]' in spec
    assert 'getByRole("heading", { name: "Free", exact: true })' in spec
    assert 'getByRole("heading", { name: "Premium", exact: true })' in spec
    assert 'locator("p").filter({ hasText: /^Free$/ })' in spec
    assert 'locator("p").filter({ hasText: /^INR 199\\s*\\/\\s*month$/i })' in spec
    assert 'getByText("MONTH", { exact: true })' in spec
    assert 'await expect(context).toHaveText("Employer organization")' in spec
    assert 'getByRole("combobox", { name: "Organization" })' in spec


def test_r124_diagnostics_use_implicit_region_semantics_and_page_local_errors():
    diagnostics = (ROOT / "frontend" / "e2e" / "support" / "r12Diagnostics.ts").read_text(encoding="utf-8")
    assert 'section[aria-labelledby="subscription-heading"]' in diagnostics
    assert "pageAlertCount" in diagnostics and "globalAlertCount" in diagnostics
    assert "directPlanCount" in diagnostics
    assert "page_alert_count=${ui.page_alert_count}" in diagnostics
    assert "candidate_item_count=${observation?.candidateItemCount" in diagnostics


def test_r124_browser_spec_and_runner_registration_are_strictly_aligned():
    spec = (ROOT / "frontend" / "e2e" / "specs" / "r12-subscription.spec.ts").read_text(encoding="utf-8")
    runner = (ROOT / "scripts" / "run-e2e.ps1").read_text(encoding="utf-8")
    diagnostics = (ROOT / "frontend" / "e2e" / "support" / "r12Diagnostics.ts").read_text(encoding="utf-8")
    assert 'r12-subscription.spec.ts' in runner
    assert 'R12 offline subscription and entitlement acceptance' in spec
    assert 'offline checkout' in spec
    assert 'assertNoSeriousAxeViolations' in spec
    assert "[r12-diagnostic]" in diagnostics
    assert 'Diagnostic mode: collecting all independent browser scenarios.' in runner
    assert '$diagnosticAll = $Fixture -eq "E1"' in runner
    assert '$env:SJSG_E2E_DIAGNOSTIC -eq "1"' in runner
    assert '$maxFailuresArgument = @()' in runner
    for forbidden in ("response.body", "Authorization", "cookie", "token", "evidence_url", "screenshot", "trace", "video"):
        assert forbidden not in diagnostics
