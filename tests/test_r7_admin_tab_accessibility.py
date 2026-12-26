from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
ADMIN_DASHBOARD = (
    PROJECT_ROOT / "frontend" / "src" / "pages" / "AdminDashboard.tsx"
)


def _source() -> str:
    return ADMIN_DASHBOARD.read_text(encoding="utf-8")


def test_administrator_tabs_have_named_responsive_keyboard_contract():
    source = _source()

    assert 'aria-label="Administrator dashboard sections"' in source
    assert 'variant="scrollable"' in source
    assert 'scrollButtons="auto"' in source
    assert "allowScrollButtonsMobile" in source
    assert 'sx={{ maxWidth: "100%" }}' in source


def test_every_administrator_tab_has_unique_associated_panel():
    source = _source()
    tabs = {
        "overview": "Overview",
        "users": "Users",
        "companies": "Companies",
        "jobs": "Jobs",
        "credential-review": "Credential review",
        "reconciliation": "Payment reconciliation",
        "audit-log": "Audit log",
    }
    assert len(tabs) == 7
    assert source.count('<Tab label="') == len(tabs)

    assert 'role="tabpanel"' in source
    assert 'id={`admin-tabpanel-${tabKey}`}' in source
    assert 'aria-labelledby={`admin-tab-${tabKey}`}' in source
    assert "tabIndex={0}" in source

    for key, label in tabs.items():
        assert (
            f'<Tab label="{label}" id="admin-tab-{key}" '
            f'aria-controls="admin-tabpanel-{key}" />'
        ) in source
        assert f'<AdminTabPanel tabKey="{key}">' in source
