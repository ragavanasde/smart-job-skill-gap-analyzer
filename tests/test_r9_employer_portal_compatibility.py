from pathlib import Path
import re

from app.schemas.organization import OrganizationMembershipView, OrganizationSummary


ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend" / "src"


def _frontend(relative: str) -> str:
    return (FRONTEND / relative).read_text(encoding="utf-8")


def test_organization_summary_and_membership_contracts_exclude_legal_identity():
    assert set(OrganizationSummary.model_fields) == {
        "public_id",
        "display_name",
        "lifecycle_status",
        "verification_status",
        "role",
    }
    assert set(OrganizationMembershipView.model_fields) == {
        "id",
        "user_id",
        "role",
        "status",
        "joined_at",
    }
    exposed = set(OrganizationSummary.model_fields) | set(
        OrganizationMembershipView.model_fields
    )
    assert not exposed.intersection(
        {"legal_name", "identifier_value", "masked_identifier", "review_notes"}
    )


def test_employer_client_keeps_backend_authoritative_and_write_requests_csrf_bound():
    source = _frontend("api/organizationApi.ts")

    assert re.search(
        r'api\.get<OrganizationSummary\[\]>\("/organizations",\s*\{\s*signal\s*\}\)'
        r'\.then\(\(\{\s*data\s*\}\)\s*=>\s*data\)',
        source,
    )
    assert '"X-CSRF-Token": await getSessionCsrfToken()' in source
    assert "localStorage" not in source
    assert "sessionStorage" not in source
    assert "identifier_value" not in source
    assert "legal_name" not in source
    assert "invitation_token" not in source
    for forbidden in ("/jobs", "/applicants", "/hiring", "/payments"):
        assert forbidden not in source


def test_portal_presents_safe_loading_empty_denied_and_lifecycle_states():
    source = _frontend("pages/EmployerOrganizations.tsx")

    for contract in (
        "Loading employer organizations",
        "No available employer organization",
        "Tenant operations are disabled",
        "Verification is",
        "EXPIRED",
        "REVOKED",
        "SUSPENDED",
        "CLOSED",
    ):
        assert contract in source
    assert "organizationErrorMessage" in source
    assert "active server-verified membership" in source
    assert "every operation is re-authorized by the backend" in source
    assert "Live email delivery remains disabled" in source
    assert "No live provider was contacted" in source
    for sensitive in ("legal_name", "identifier_value", "masked_identifier"):
        assert sensitive not in source


def test_portal_membership_actions_preserve_server_mfa_and_role_boundaries():
    source = _frontend("pages/EmployerOrganizations.tsx")

    assert "isRecentMfaRequired" in source
    assert "MfaStepUpDialog" in source
    assert 'selected?.role === "OWNER" || selected?.role === "ADMIN"' in source
    assert 'organization.role === "ADMIN"' in source
    assert '["RECRUITER", "VIEWER"].includes(member.role)' in source
    assert 'member.role !== "OWNER"' in source
    assert "transferOrganizationOwnership" in source


def test_employer_route_is_additive_and_candidate_admin_routes_are_retained():
    routes = _frontend("routes/AppRoutes.tsx")
    navigation = _frontend("navigation/navigation.ts")

    assert 'path="/employer-organizations"' in routes
    assert 'path: "/employer-organizations"' in navigation
    for path in ("/", "/jobs", "/applications", "/profile", "/admin"):
        assert f'path="{path}"' in routes
    administrator = navigation.split("const adminNavigationGroups", 1)[1].split(
        "export function getNavigationGroups", 1
    )[0]
    assert 'path: "/admin"' in administrator
    assert 'path: "/employer-organizations"' not in administrator


def test_r9_portal_does_not_enable_live_verification_or_recruitment_capabilities():
    page = _frontend("pages/EmployerOrganizations.tsx")
    client = _frontend("api/organizationApi.ts")
    combined = page + client

    for forbidden in (
        "publish job",
        "applicant",
        "hiring stage",
        "payment",
        "EntityLocker",
        "GSTIN",
        "MCA",
    ):
        assert forbidden.casefold() not in combined.casefold()
