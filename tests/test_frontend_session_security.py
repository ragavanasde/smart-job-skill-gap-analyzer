from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
API = ROOT / "frontend" / "src" / "api" / "api.ts"
AUTH_CONTEXT = ROOT / "frontend" / "src" / "contexts" / "AuthContext.tsx"
LOGIN = ROOT / "frontend" / "src" / "pages" / "Login.tsx"
PROTECTED_ROUTE = ROOT / "frontend" / "src" / "components" / "ProtectedRoute.tsx"
ROUTES = ROOT / "frontend" / "src" / "routes" / "AppRoutes.tsx"


def _source(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_authentication_credentials_are_memory_only_and_legacy_storage_is_removed():
    api = _source(API)
    auth_context = _source(AUTH_CONTEXT)
    login = _source(LOGIN)

    assert "let accessToken: string | null = null" in api
    assert "localStorage.getItem" not in api
    assert "localStorage.setItem" not in api
    assert "sessionStorage.getItem" not in api
    assert "sessionStorage.setItem" not in api
    assert 'legacyCredentialKeys = ["auth", "access_token", "refresh_token"]' in api
    assert "localStorage.removeItem(key)" in api
    assert "sessionStorage.removeItem(key)" in api
    assert "localStorage" not in auth_context
    assert "sessionStorage" not in auth_context
    assert "localStorage" not in login
    assert "sessionStorage" not in login


def test_cookie_refresh_and_page_reload_restoration_use_the_r42_contract():
    api = _source(API)
    auth_context = _source(AUTH_CONTEXT)

    assert "withCredentials: true" in api
    assert 'sessionClient.get<{ csrf_token: string }>("/auth/csrf")' in api
    assert '"/auth/refresh",\n            null,' in api
    assert '"X-CSRF-Token": csrfResponse.data.csrf_token' in api
    assert "const session = await refreshSession()" in auth_context
    assert "setUser(session.user)" in auth_context
    assert "purgeLegacyAuthenticationStorage()" in auth_context


def test_refresh_is_single_flight_and_cross_tab_serialized_without_broadcasting_secrets():
    api = _source(API)

    assert "if (refreshInFlight) return refreshInFlight" in api
    assert 'navigator.locks.request("sjsg-session-refresh-v1", operation)' in api
    assert 'new BroadcastChannel("sjsg-session-v1")' in api
    broadcast_body = api.split("function broadcast", 1)[1].split("function invalidate", 1)[0]
    assert "accessToken" not in broadcast_body
    assert "csrf" not in broadcast_body.casefold()


def test_predecessor_conflict_has_one_bounded_retry_and_does_not_expire_session():
    api = _source(API)

    assert "error.response?.status === 409" in api
    assert "conflictRetries > 0" in api
    assert "conflictRetries - 1" in api
    assert "Math.min(raw * 1000, 1000)" in api
    assert "refreshError instanceof RefreshConflictError" in api


def test_logout_epoch_prevents_stale_refresh_from_restoring_authentication():
    api = _source(API)

    invalidate_index = api.index('invalidateMemorySession("logout", true)')
    logout_request_index = api.index('allSessions ? "/auth/logout-all" : "/auth/logout"')
    assert invalidate_index < logout_request_index
    assert api.count("ensureCurrentEpoch(expectedEpoch)") >= 3
    assert "accessToken = response.data.access_token" in api


def test_expiration_revocation_password_reset_and_logout_all_clear_auth_context():
    api = _source(API)
    auth_context = _source(AUTH_CONTEXT)

    assert 'dispatchSessionEvent("auth:expired")' in api
    assert 'window.addEventListener("auth:expired", onExpired)' in auth_context
    assert "logoutAll: () => Promise<void>" in auth_context
    assert "await logoutSession(true)" in auth_context


def test_protected_roles_and_email_verification_interfaces_are_preserved():
    auth_context = _source(AUTH_CONTEXT)
    protected_route = _source(PROTECTED_ROUTE)
    routes = _source(ROUTES)

    assert 'role: "admin" | "user"' in _source(API)
    assert "email_verified: boolean" in _source(API)
    assert 'role?: "admin" | "user"' in protected_route
    assert 'ProtectedRoute role="admin"' in routes
    assert 'path="/verify-email"' in routes
    assert 'path="/verify-email/request"' in routes
    assert "refreshUser: () => Promise<void>" in auth_context
