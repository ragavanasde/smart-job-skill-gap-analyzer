from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend" / "src"
API = FRONTEND / "api" / "api.ts"
MFA_API = FRONTEND / "api" / "mfaApi.ts"
AUTH_CONTEXT = FRONTEND / "contexts" / "AuthContext.tsx"
LOGIN = FRONTEND / "pages" / "Login.tsx"
SETTINGS = FRONTEND / "pages" / "MfaSettings.tsx"
RECOVERY = FRONTEND / "pages" / "MfaRecovery.tsx"
BOOTSTRAP = FRONTEND / "pages" / "MfaBootstrap.tsx"
STEP_UP = FRONTEND / "components" / "MfaStepUpDialog.tsx"
ENROLLMENT = FRONTEND / "components" / "TotpEnrollmentPanel.tsx"
RECOVERY_CODES = FRONTEND / "components" / "RecoveryCodesPanel.tsx"
PROFILE = FRONTEND / "pages" / "Profile.tsx"
ADMIN = FRONTEND / "pages" / "AdminDashboard.tsx"
ROUTES = FRONTEND / "routes" / "AppRoutes.tsx"


def _source(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_mfa_api_uses_verified_endpoints_and_separates_csrf_authority():
    source = _source(MFA_API)

    for endpoint in (
        "/auth/mfa/verify",
        "/auth/mfa",
        "/auth/mfa/enrollment",
        "/auth/mfa/enrollment/confirm",
        "/auth/mfa/recovery-codes/replace",
        "/auth/mfa/step-up",
        "/auth/mfa/step-up/verify",
        "/auth/mfa/recovery",
        "/auth/mfa/recovery/confirm",
        "/auth/mfa/bootstrap",
        "/auth/mfa/bootstrap/confirm",
    ):
        assert f'"{endpoint}"' in source
    assert "getSessionCsrfToken()" in source
    assert '{ "X-CSRF-Token": csrfToken }' in source
    assert "headers: challengeHeaders(csrfToken)" in source
    assert "/auth/mfa/bootstrap/issue" not in source
    assert "/auth/mfa/bootstrap/replace" not in source
    assert "/auth/mfa/bootstrap/revoke" not in source


def test_password_login_creates_no_frontend_session_until_mfa_completes():
    context = _source(AUTH_CONTEXT)
    login = _source(LOGIN)
    api = _source(API)

    challenge_branch = context.split('if ("mfa_required" in data)', 1)[1].split(
        "const authenticatedUser = acceptLoginSession(data)", 1
    )[0]
    assert "acceptLoginSession" not in challenge_branch
    assert "setUser" not in challenge_branch
    assert "await verifyMfaLogin(proof, csrfToken)" in context
    login_body = context.split("const login =", 1)[1].split("const completeMfaLogin", 1)[0]
    assert login_body.index("expireMemorySession()") < login_body.index(
        'api.post<LoginStartResponse>("/auth/login"'
    )
    assert context.index("await verifyMfaLogin(proof, csrfToken)") < context.index(
        "acceptLoginSession(session)"
    )
    assert '{ recovery_code: proof }' in login
    assert "challenge.deadline <= Date.now()" in login
    assert "completeMfaLogin(mfaProof, challenge.csrfToken)" in login
    for endpoint in (
        "/auth/mfa/verify",
        "/auth/mfa/recovery",
        "/auth/mfa/recovery/confirm",
        "/auth/mfa/bootstrap",
        "/auth/mfa/bootstrap/confirm",
    ):
        assert f'"{endpoint}"' in api


def test_mfa_secrets_and_capabilities_are_never_persisted_logged_or_broadcast():
    sources = "\n".join(
        _source(path)
        for path in (
            MFA_API,
            AUTH_CONTEXT,
            LOGIN,
            SETTINGS,
            RECOVERY,
            BOOTSTRAP,
            STEP_UP,
            ENROLLMENT,
            RECOVERY_CODES,
        )
    )

    for forbidden in (
        "localStorage",
        "sessionStorage",
        "indexedDB",
        "console.log",
        "console.info",
        "console.debug",
        "navigator.clipboard",
        "URLSearchParams",
    ):
        assert forbidden not in sources
    broadcast_body = _source(API).split("function broadcast", 1)[1].split(
        "function invalidate", 1
    )[0]
    for secret_name in ("secret", "recovery", "credential", "csrf", "accessToken"):
        assert secret_name.casefold() not in broadcast_body.casefold()


def test_enrollment_and_recovery_codes_have_expiry_and_one_time_display_controls():
    enrollment = _source(ENROLLMENT)
    codes = _source(RECOVERY_CODES)
    settings = _source(SETTINGS)

    assert "material.expires_at" in enrollment
    assert "deadline <= Date.now()" in enrollment
    assert "The secret is held only on this screen" in enrollment
    assert "provisioning_uri" not in enrollment
    assert "shown once" in codes
    assert 'aria-label="One-time recovery codes"' in codes
    assert "disabled={!acknowledged}" in codes
    assert "clipboard" not in codes.casefold()
    assert "download" not in codes.casefold()
    assert "setRecoveryCodes(null)" in settings
    assert "expireSession()" in settings
    assert "Fresh password and MFA authentication is required" in settings


def test_lost_factor_recovery_requires_both_proofs_and_remains_restricted():
    source = _source(RECOVERY)

    assert "current_password: password" in source
    assert "recovery_code: recoveryCode" in source
    assert 'setPassword("")' in source
    assert 'setRecoveryCode("")' in source
    assert "expireSession()" in source
    assert "cannot be cancelled or converted into a login" in source
    assert "restricted recovery capability expired" in source
    assert "fresh" in source.casefold()
    assert "acceptLoginSession" not in source
    assert "access_token" not in source


def test_administrator_bootstrap_ui_can_only_redeem_offline_credentials():
    source = _source(BOOTSTRAP)

    assert "const submittedCredential = credential" in source
    assert source.index('setCredential("")') < source.index(
        "beginAdministratorBootstrap(submittedCredential)"
    )
    assert "trusted offline operator" in source
    assert "cannot issue, replace, or revoke bootstrap credentials" in source
    assert "never creates a session or administrator access" in source
    assert "expireSession()" in source
    assert "acceptLoginSession" not in source
    assert "issueAdministrator" not in source


def test_recent_mfa_step_up_is_totp_only_and_wraps_sensitive_frontend_actions():
    step_up = _source(STEP_UP)
    profile = _source(PROFILE)
    admin = _source(ADMIN)

    assert "beginStepUp()" in step_up
    assert "verifyStepUp(totpCode, csrfToken)" in step_up
    assert "Recovery codes cannot authorize this operation" in step_up
    assert "recovery_code" not in step_up
    assert "MfaExpiryNotice" in step_up
    assert "additional-authentication challenge expired" in step_up
    assert "MfaStepUpDialog" in profile
    assert "await logoutAll()" in profile
    assert "MfaStepUpDialog" in admin
    assert "pendingUserUpdate" in admin
    assert "await updateAdminUser" in admin


def test_factor_management_fails_closed_and_preserves_independent_proofs():
    source = _source(SETTINGS)

    for operation in (
        "beginMfaEnrollment(factorProof())",
        "confirmMfaEnrollment(totpCode)",
        "replaceRecoveryCodes(factorProof())",
        "removeMfaFactor(factorProof())",
    ):
        assert operation in source
    assert "MFA settings are unavailable. No security changes can be made." in source
    assert "Recent TOTP verification succeeded" in source
    assert "separate current-factor proof" in source
    assert 'setCurrentProof("")' in source
    assert "pending server record expires automatically" in source
    assert "All sessions were revoked; sign in again" in source


def test_mfa_routes_preserve_public_recovery_and_protected_management_boundaries():
    routes = _source(ROUTES)

    protected_start = routes.index("<Route element={<ProtectedRoute />}>")
    recovery_index = routes.index('path="/mfa/recovery"')
    bootstrap_index = routes.index('path="/mfa/bootstrap"')
    settings_index = routes.index('path="/security/mfa"')
    assert recovery_index < protected_start
    assert bootstrap_index < protected_start
    assert settings_index > protected_start
    assert 'ProtectedRoute role="admin"' in routes
    assert 'path="/admin"' in routes
