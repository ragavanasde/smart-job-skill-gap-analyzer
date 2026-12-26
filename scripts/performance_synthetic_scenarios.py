"""Build a bounded, credential-free E6 scenario file for an approved fixture.

The generated JSON contains only relative routes and expected status codes.
Authentication is supplied at run time through ``SJSG_PERF_AUTHORIZATION`` by
the guarded launcher; no passwords, cookies, TOTP values or tokens are ever
written to the artifact.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from uuid import UUID


def _candidate_scenarios() -> list[dict[str, object]]:
    return [
        {"name": "liveness", "path": "/health", "expected_statuses": [200]},
        {"name": "readiness", "path": "/ready", "expected_statuses": [200]},
        {
            "name": "catalog_occupations",
            "path": "/catalog/occupations?page=1&page_size=1",
            "expected_statuses": [200],
            "requires_auth": True,
        },
        {
            "name": "catalog_skills",
            "path": "/catalog/skills?page=1&page_size=1",
            "expected_statuses": [200],
            "requires_auth": True,
        },
        {"name": "candidate_jobs", "path": "/jobs/?page=1&page_size=1", "expected_statuses": [200], "requires_auth": True},
        {"name": "resume_history", "path": "/resume/history", "expected_statuses": [200], "requires_auth": True},
        {"name": "latest_ats_report", "path": "/resume/ats-report/latest", "expected_statuses": [200], "requires_auth": True},
        {"name": "candidate_applications", "path": "/applications", "expected_statuses": [200], "requires_auth": True},
        {"name": "application_dashboard", "path": "/applications/dashboard", "expected_statuses": [200], "requires_auth": True},
        {"name": "active_target", "path": "/targets/active", "expected_statuses": [200], "requires_auth": True},
        {"name": "skill_gap", "path": "/targets/active/skill-gap", "expected_statuses": [200], "requires_auth": True},
        {"name": "analytics_overview", "path": "/analytics/overview", "expected_statuses": [200], "requires_auth": True},
        {
            "name": "learning_recommendations",
            "path": "/learning/recommendations?limit=1&skill_limit=1",
            "expected_statuses": [200],
            "requires_auth": True,
        },
        {"name": "career_gps", "path": "/career-gps", "expected_statuses": [200], "requires_auth": True},
        {
            "name": "subscription_plans",
            "path": "/subscriptions/plans?audience=CANDIDATE",
            "expected_statuses": [200],
            "requires_auth": True,
        },
        {"name": "candidate_entitlement", "path": "/subscriptions/me", "expected_statuses": [200], "requires_auth": True},
        {"name": "notifications", "path": "/notifications?limit=1", "expected_statuses": [200], "requires_auth": True},
    ]


def build(output: Path, *, organization_id: str | None, candidate_only: bool) -> int:
    scenarios = _candidate_scenarios()
    if not candidate_only:
        if not organization_id:
            raise ValueError("organization_id is required unless --candidate-only is selected")
        try:
            organization = UUID(organization_id)
        except ValueError as exc:
            raise ValueError("organization_id must be a UUID") from exc
        org = str(organization)
        scenarios.extend(
            [
                {
                    "name": "employer_drafts",
                    "path": f"/organizations/{org}/job-drafts",
                    "expected_statuses": [200],
                    "requires_auth": True,
                },
                {
                    "name": "employer_publications",
                    "path": f"/organizations/{org}/job-publications",
                    "expected_statuses": [200],
                    "requires_auth": True,
                },
                {
                    "name": "employer_recruitment",
                    "path": f"/organizations/{org}/recruitment/applicants?page_size=1",
                    "expected_statuses": [200],
                    "requires_auth": True,
                },
                {
                    "name": "employer_subscription",
                    "path": f"/organizations/{org}/subscription",
                    "expected_statuses": [200],
                    "requires_auth": True,
                },
            ]
        )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(scenarios, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"performance_scenarios=PASS count={len(scenarios)} authenticated={sum(item.get('requires_auth', False) for item in scenarios)}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--organization-id")
    parser.add_argument("--candidate-only", action="store_true")
    args = parser.parse_args()
    try:
        return build(args.output, organization_id=args.organization_id, candidate_only=args.candidate_only)
    except (OSError, ValueError) as exc:
        print(f"performance_scenarios=BLOCKED reason={type(exc).__name__}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
