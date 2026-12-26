from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
FRONTEND = PROJECT_ROOT / "frontend" / "src"


def _source(relative_path: str) -> str:
    return (FRONTEND / relative_path).read_text(encoding="utf-8")


def test_candidate_navigation_is_grouped_by_the_approved_workflow():
    source = _source("navigation/navigation.ts")
    candidate = source.split("const candidateNavigationGroups", 1)[1].split(
        "const adminNavigationGroups", 1
    )[0]

    for group in (
        "Overview",
        "Resume",
        "Discover",
        "Plan & Learn",
        "Practice",
        "Track",
        "Account",
    ):
        assert f'label: "{group}"' in candidate

    for path in (
        "/",
        "/dashboard",
        "/upload",
        "/history",
        "/jobs",
        "/companies",
        "/roadmap",
        "/learning",
        "/career-gps",
        "/analytics",
        "/interviews",
        "/coding-practice",
        "/applications",
        "/profile",
        "/security/mfa",
        "/employer-organizations",
    ):
        assert f'"{path}"' in candidate


def test_candidate_and_administrator_navigation_remain_separate():
    source = _source("navigation/navigation.ts")
    candidate = source.split("const candidateNavigationGroups", 1)[1].split(
        "const adminNavigationGroups", 1
    )[0]
    administrator = source.split("const adminNavigationGroups", 1)[1].split(
        "export function getNavigationGroups", 1
    )[0]

    assert 'path: "/admin"' not in candidate
    assert 'path: "/admin"' in administrator
    for candidate_only_path in ("/jobs", "/applications", "/interviews", "/career-gps"):
        assert f'path: "{candidate_only_path}"' not in administrator
    assert 'role === "admin" ? adminNavigationGroups : candidateNavigationGroups' in source


def test_desktop_and_mobile_render_the_same_navigation_component():
    sidebar = _source("components/Sidebar.tsx")
    navbar = _source("components/Navbar.tsx")
    shared = _source("components/NavigationList.tsx")

    assert '<NavigationList role={role} ariaLabel="Desktop destinations" />' in sidebar
    assert "<NavigationList" in navbar
    assert 'ariaLabel="Mobile destinations"' in navbar
    assert "getNavigationGroups(role).map" in shared
    assert "aria-current={active ? \"page\" : undefined}" in shared
    assert "userMenuItems" not in sidebar + navbar
    assert "mobileItems" not in sidebar + navbar


def test_dashboard_alias_and_nested_routes_have_deterministic_active_state():
    source = _source("navigation/navigation.ts")

    assert 'aliases: ["/dashboard"]' in source
    assert 'pathname === path || pathname.startsWith(`${path}/`)' in source
    assert 'path === "/"' in source
    assert 'pathname === "/"' in source


def test_every_existing_candidate_bookmark_remains_registered():
    routes = _source("routes/AppRoutes.tsx")

    for path in (
        "/",
        "/dashboard",
        "/upload",
        "/jobs",
        "/companies",
        "/applications",
        "/interviews",
        "/coding-practice",
        "/roadmap",
        "/learning",
        "/career-gps",
        "/history",
        "/analytics",
        "/profile",
        "/security/mfa",
        "/employer-organizations",
        "/admin",
    ):
        assert f'path="{path}"' in routes


def test_shell_has_skip_link_main_landmark_focus_and_route_announcement():
    layout = _source("layouts/MainLayout.tsx")

    assert 'href="#main-content"' in layout
    assert "Skip to main content" in layout
    assert 'component="main"' in layout
    assert 'id="main-content"' in layout
    assert "tabIndex={-1}" in layout
    assert "previousPathRef.current === location.pathname" in layout
    assert "mainRef.current?.focus({ preventScroll: true })" in layout
    assert 'role="status"' in layout
    assert 'aria-live="polite"' in layout
    assert "{pageLabel} page loaded" in layout


def test_mobile_navigation_exposes_keyboard_and_active_page_contracts():
    navbar = _source("components/Navbar.tsx")
    navigation_list = _source("components/NavigationList.tsx")

    assert 'aria-controls="mobile-navigation"' in navbar
    assert "aria-expanded={mobileNavigationOpen}" in navbar
    assert "onClose={() => setMobileNavigationOpen(false)}" in navbar
    assert "onNavigate={() => setMobileNavigationOpen(false)}" in navbar
    assert 'component={Link}' in navigation_list
    assert 'selected={active}' in navigation_list
    assert 'minHeight: 44' in navigation_list


def test_loading_and_responsive_shell_contracts_are_labelled_and_bounded():
    loading = _source("components/PageLoading.tsx")
    protected_route = _source("components/ProtectedRoute.tsx")
    routes = _source("routes/AppRoutes.tsx")
    navbar = _source("components/Navbar.tsx")
    sidebar = _source("components/Sidebar.tsx")
    layout = _source("layouts/MainLayout.tsx")

    assert 'role="status"' in loading
    assert 'aria-live="polite"' in loading
    assert "{label}" in loading
    assert '<PageLoading label="Restoring your secure session" />' in protected_route
    assert '<Suspense fallback={<PageLoading />}>' in routes
    assert 'width: "min(88vw, 320px)"' in navbar
    assert 'display: { xs: "inline-flex", md: "none" }' in navbar
    assert 'display: { xs: "none", md: "block" }' in sidebar
    assert 'overflowX: "hidden"' in sidebar + navbar
    assert 'maxWidth: { xs: "100%", md: `calc(100% - ${drawerWidth}px)` }' in layout
    assert 'p: { xs: 1.5, sm: 3, lg: 4 }' in layout
