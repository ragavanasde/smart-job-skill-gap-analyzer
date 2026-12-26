import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.api import career_gps_api
from app.core.logging_security import SensitiveRequestPathFilter
from app.main import app


PROJECT_ROOT = Path(__file__).resolve().parents[1]
PUBLIC_FIELDS = {
    "name",
    "readiness_score",
    "learning_progress",
    "top_skills",
    "target_role",
    "target_company",
    "xp",
    "career_path",
}


class _FakeDatabase:
    def get(self, model, user_id):
        return SimpleNamespace(id=user_id, full_name="Candidate Example")


class _FakeCareerGPSService:
    def __init__(self, db):
        self.db = db

    def get_dashboard(self, user_id):
        return {
            "readiness": {"score": 73, "private_component": "not shared"},
            "learning_progress": 40,
            "resume_skills": ["Python", "SQL", "FastAPI", "React", "Git", "Private sixth skill"],
            "goals": {"goal_role": "Backend Engineer", "target_company": "Example Corp"},
            "xp": 120,
            "career_path": "Backend Engineering",
            "email": "must-not-be-shared@example.test",
            "applications": [{"company": "Private application"}],
        }


def test_readiness_response_has_exact_sanitized_allowlist(monkeypatch):
    career_gps_api._share_tokens.clear()
    monkeypatch.setattr(career_gps_api, "CareerGPSService", _FakeCareerGPSService)
    token = "sanitized-token"
    career_gps_api._share_tokens[token] = (42, datetime.now(UTC) + timedelta(minutes=5))

    result = career_gps_api._readiness_card_for_token(token, _FakeDatabase())

    assert set(result) == PUBLIC_FIELDS
    assert result["top_skills"] == ["Python", "SQL", "FastAPI", "React", "Git"]
    assert "email" not in result
    assert "applications" not in result


def test_unknown_and_expired_readiness_tokens_are_indistinguishable():
    career_gps_api._share_tokens.clear()
    expired_token = "expired-token"
    career_gps_api._share_tokens[expired_token] = (
        42,
        datetime.now(UTC) - timedelta(seconds=1),
    )

    failures = []
    for token in (expired_token, "unknown-token"):
        with pytest.raises(HTTPException) as exc_info:
            career_gps_api._readiness_card_for_token(token, None)
        failures.append((exc_info.value.status_code, exc_info.value.detail))

    assert failures[0] == failures[1] == (
        404,
        "Readiness card is unavailable or the link has expired.",
    )


def test_share_token_uses_fixed_browser_path_without_token():
    career_gps_api._share_tokens.clear()
    result = career_gps_api.create_share_token(user=SimpleNamespace(id=77), db=None)

    assert result["url_path"] == "/readiness-card"
    assert result["token"] not in result["url_path"]


def test_legacy_readiness_path_is_redacted_before_log_formatting():
    token = "secret-readiness-token"
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        'GET %s HTTP/1.1',
        (f"/career-gps/readiness-card/{token}",),
        None,
    )

    assert SensitiveRequestPathFilter().filter(record)
    rendered = record.getMessage()
    assert token not in rendered
    assert "/career-gps/readiness-card/[REDACTED]" in rendered


def test_public_readiness_post_is_anonymous_and_legacy_route_stays_protected():
    schema = app.openapi()
    public_operation = schema["paths"]["/career-gps/readiness-card"]["post"]
    legacy_operation = schema["paths"]["/career-gps/readiness-card/{token}"]["get"]

    assert "security" not in public_operation
    assert legacy_operation["security"] == [{"HTTPBearer": []}]
    assert public_operation["responses"]["200"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/PublicReadinessCard",
    }


def test_public_readiness_failure_has_private_cache_and_referrer_headers():
    career_gps_api._share_tokens.clear()
    with TestClient(app) as client:
        response = client.post(
            "/career-gps/readiness-card",
            json={"token": "unknown-token"},
        )

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Readiness card is unavailable or the link has expired.",
    }
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["pragma"] == "no-cache"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["x-robots-tag"] == "noindex, nofollow, noarchive"


def test_workflow_state_is_user_scoped_and_server_target_authoritative():
    source = (PROJECT_ROOT / "frontend/src/contexts/WorkflowContext.tsx").read_text(encoding="utf-8")

    assert 'const LEARNING_PLAN_STORAGE_PREFIX = "learning_plan:user:"' in source
    assert "previousUserId !== currentUserId" in source
    assert "removeStoredLearningPlan(previousUserId)" in source
    assert "currentUserIdRef.current !== requestedUserId" in source
    assert "const target = await getActiveTarget()" in source
    assert "client-only job" in source
    assert "localStorage.setItem(LEGACY_LEARNING_PLAN_STORAGE_KEY" not in source
    assert "localStorage.setItem(LEGACY_SELECTED_JOB_STORAGE_KEY" not in source


def test_readiness_frontend_uses_fragment_and_no_persistent_token_storage():
    page = (PROJECT_ROOT / "frontend/src/pages/ReadinessCard.tsx").read_text(encoding="utf-8")
    share_ui = (PROJECT_ROOT / "frontend/src/pages/CareerGPS.tsx").read_text(encoding="utf-8")
    api = (PROJECT_ROOT / "frontend/src/api/careerGpsApi.ts").read_text(encoding="utf-8")

    assert "window.location.hash.slice(1)" in page
    assert 'window.history.replaceState(null, "", "/readiness-card")' in page
    assert "localStorage" not in page + share_ui
    assert "sessionStorage" not in page + share_ui
    assert "#${encodeURIComponent(token)}" in share_ui
    assert "The temporary link shares only these fields" in share_ui
    assert 'method: "POST"' in api
    assert 'credentials: "omit"' in api
    assert 'referrerPolicy: "no-referrer"' in api
    assert "readiness-card/${token}" not in api


def test_candidate_route_media_and_external_link_contracts():
    routes = (PROJECT_ROOT / "frontend/src/routes/AppRoutes.tsx").read_text(encoding="utf-8")
    career = (PROJECT_ROOT / "frontend/src/pages/CareerGPS.tsx").read_text(encoding="utf-8")
    applications = (PROJECT_ROOT / "frontend/src/pages/ApplicationTracker.tsx").read_text(encoding="utf-8")
    upload = (PROJECT_ROOT / "frontend/src/components/FileUpload.tsx").read_text(encoding="utf-8")
    job_card = (PROJECT_ROOT / "frontend/src/components/RecommendedJobCard.tsx").read_text(encoding="utf-8")
    index = (PROJECT_ROOT / "frontend/index.html").read_text(encoding="utf-8")

    assert '<Route path="/readiness-card" element={<ReadinessCard />} />' in routes
    assert "/mock-interview" not in career + applications
    assert "/interviews" in career + applications
    assert 'accept=".pdf,application/pdf"' in upload
    assert ".doc" not in upload
    assert 'target="_blank"' in job_card
    assert 'rel="noopener noreferrer"' in job_card
    assert "window.open" not in job_card
    assert '<meta name="referrer" content="no-referrer" />' in index
