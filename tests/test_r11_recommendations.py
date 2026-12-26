from __future__ import annotations

from types import SimpleNamespace
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException

from app.main import app
from app.services.learning_recommendation_service import (
    LearningRecommendationService,
    RecommendationGroup,
    _decode_cursor,
    paginate_recommendation_groups,
    rank_learning_resources,
)
from app.models.user_target import TargetSourceType, UserTarget


def _resource(resource_id: int, *, cost: str = "UNKNOWN", title: str | None = None, url: str = "https://docs.python.org/3/"):
    return SimpleNamespace(
        id=resource_id,
        title=title or f"Python resource {resource_id}",
        description="Python backend fundamentals",
        topic="Python",
        skill="Python",
        resource_kind="DOCUMENTATION",
        learning_cost=cost,
        certificate_cost="UNKNOWN",
        difficulty="UNKNOWN",
        provider_key=None,
        provider_external_key=None,
        estimated_hours=None,
        credential_outcome=None,
        canonical_url=url,
        review_status="APPROVED",
        active=True,
        verified=True,
    )


class _FakeQuery:
    def __init__(self, model, database):
        self.model = model
        self.database = database

    def filter(self, *args, **kwargs):
        return self

    def order_by(self, *args, **kwargs):
        return self

    def first(self):
        return self.database.target if self.model is UserTarget else self.database.resume

    def all(self):
        return self.database.resources


class _FakeRecommendationDb:
    def __init__(self):
        now = datetime.now(UTC)
        self.target = SimpleNamespace(
            id=7, user_id=42, source_type=TargetSourceType.CUSTOM,
            company="Example", role_title="Python Engineer", job_description="Python",
            matched_skills=[], missing_skills=["Python"], roadmap_id=None,
            updated_at=now,
        )
        self.resume = SimpleNamespace(id=8, uploaded_at=now, extracted_skills="")
        self.resources = [_resource(1, cost="FREE"), _resource(2, cost="PAID")]

    def query(self, model):
        return _FakeQuery(model, self)


def test_r112_ranking_is_insertion_order_independent_and_reserves_free_access():
    rows = [_resource(3), _resource(1, cost="PAID"), _resource(2, cost="FREE")]
    first = rank_learning_resources(rows, skill_key="python", target_text="backend python")
    second = rank_learning_resources(list(reversed(rows)), skill_key="python", target_text="backend python")
    assert [item["resource_id"] for item in first] == [2, 1, 3]
    assert [item["resource_id"] for item in second] == [2, 1, 3]
    assert first[0]["learning_cost"] == "FREE"
    assert first[0]["certificate_cost"] == "UNKNOWN"


def test_r112_unknown_metadata_is_explicit_and_unsafe_or_unapproved_rows_are_excluded():
    rows = [
        _resource(1),
        _resource(2, url="http://docs.python.org/3/"),
        _resource(3),
        _resource(4),
    ]
    rows[2].review_status = "QUARANTINED"
    rows[3].active = False
    result = rank_learning_resources(rows, skill_key="python", target_text="python")
    assert [item["resource_id"] for item in result] == [1]
    assert result[0]["difficulty"] == "UNKNOWN"
    assert result[0]["learning_cost"] == "UNKNOWN"
    assert result[0]["provider"] == "UNKNOWN"
    assert result[0]["safe_url"] == "https://docs.python.org/3/"


def test_r112_pagination_has_no_duplicates_or_skipped_items():
    groups = [
        RecommendationGroup(
            skill="Python", skill_key="python", priority="HIGH", reason="gap",
            items=tuple({"resource_id": item} for item in (1, 2, 3)),
        ),
        RecommendationGroup(
            skill="Docker", skill_key="docker", priority="LOW", reason="gap",
            items=tuple({"resource_id": item} for item in (4, 5)),
        ),
    ]
    page_one, last, more = paginate_recommendation_groups(groups, limit=2, skill_limit=1)
    page_two, last_two, more_two = paginate_recommendation_groups(
        groups, limit=2, skill_limit=1,
        start_skill_key=last.skill_key, start_resource_id=page_one[-1]["items"][-1]["resource_id"],
    )
    page_three, _, more_three = paginate_recommendation_groups(
        groups, limit=2, skill_limit=2,
        start_skill_key=last_two.skill_key, start_resource_id=page_two[-1]["items"][-1]["resource_id"],
    )
    assert more and more_two and not more_three
    assert [item["resource_id"] for item in page_one[0]["items"]] == [1, 2]
    assert [item["resource_id"] for item in page_two[0]["items"]] == [3]
    assert [item["resource_id"] for group in page_three for item in group["items"]] == [4, 5]


def test_r112_complete_first_page_has_no_empty_continuation_cursor():
    groups = [
        RecommendationGroup(
            skill="Docker", skill_key="docker", priority="HIGH", reason="gap",
            items=({"resource_id": 1},),
        ),
        RecommendationGroup(
            skill="REST API", skill_key="rest api", priority="MEDIUM", reason="gap",
            items=({"resource_id": 2},),
        ),
    ]
    page, last, more = paginate_recommendation_groups(groups, limit=5, skill_limit=20)
    assert [item["skill_key"] for item in page] == ["docker", "rest api"]
    assert last is not None and last.skill_key == "rest api"
    assert more is False


def test_r112_authenticated_response_shape_contains_populated_groups_without_bogus_page():
    database = _FakeRecommendationDb()
    database.target.role_title = "Backend Engineer"
    database.target.job_description = "Docker REST API"
    database.target.missing_skills = ["Docker", "REST API"]
    database.target.matched_skills = []
    docker = _resource(10, title="Docker guide", url="https://docs.docker.com/get-started/")
    docker.skill = "Docker"
    docker.topic = "Docker"
    rest = _resource(11, title="REST guide", url="https://developer.mozilla.org/en-US/docs/Glossary/REST")
    rest.skill = "REST API"
    rest.topic = "REST API"
    database.resources = [docker, rest]
    response = LearningRecommendationService(database).recommend(42, limit=5, skill_limit=20)
    assert response["reason"] is None
    assert response["next_cursor"] is None
    assert [group["skill_key"] for group in response["groups"]] == ["docker", "rest api"]
    assert all(len(group["items"]) == 1 for group in response["groups"])
    assert all(
        set(group["items"][0]) == {
            "resource_id", "title", "resource_kind", "provider", "skill", "skill_key",
            "learning_cost", "certificate_cost", "difficulty", "estimated_hours",
            "safe_url", "credential_outcome", "rank_explanation",
        }
        for group in response["groups"]
    )


def test_r112_empty_group_cursor_advances_to_later_skills():
    groups = [
        RecommendationGroup(skill="Python", skill_key="python", priority="HIGH", reason="gap", items=()),
        RecommendationGroup(skill="Docker", skill_key="docker", priority="LOW", reason="gap", items=({"resource_id": 9},)),
    ]
    first, last, more = paginate_recommendation_groups(groups, limit=1, skill_limit=1)
    second, _, second_more = paginate_recommendation_groups(
        groups, limit=1, skill_limit=1, start_skill_key=last.skill_key,
        start_resource_id=first[-1]["items"][-1]["resource_id"] if first[-1]["items"] else 0,
    )
    assert more and not second_more
    assert first[0]["items"] == []
    assert second[0]["skill_key"] == "docker"


def test_r112_cursor_rejects_target_and_relevant_catalog_changes():
    database = _FakeRecommendationDb()
    service = LearningRecommendationService(database)
    first = service.recommend(42, limit=1, skill_limit=1)
    assert first["next_cursor"]

    database.resources[1].title = "Changed catalog title"
    with pytest.raises(HTTPException) as catalog_error:
        service.recommend(42, limit=1, skill_limit=1, cursor=first["next_cursor"])
    assert catalog_error.value.status_code == 409
    assert catalog_error.value.detail == "CATALOG_CHANGED"

    database.resources[1].title = "Python resource 2"
    database.target.updated_at += timedelta(seconds=1)
    with pytest.raises(HTTPException) as target_error:
        service.recommend(42, limit=1, skill_limit=1, cursor=first["next_cursor"])
    assert target_error.value.status_code == 409
    assert target_error.value.detail == "TARGET_STALE"


def test_r112_missing_approved_resource_is_explicit_without_fabricating_links():
    database = _FakeRecommendationDb()
    database.resources = []
    result = LearningRecommendationService(database).recommend(42)
    assert result["groups"][0]["reason"] == "NO_APPROVED_RESOURCE"
    assert result["groups"][0]["items"] == []


def test_r112_malformed_cursor_fails_closed_without_decoding_input_as_state():
    with pytest.raises(HTTPException) as exc_info:
        _decode_cursor("not-a-valid-recommendation-cursor")
    assert exc_info.value.status_code == 400


def test_r112_recommendation_route_is_candidate_read_only_and_bounded():
    route = app.openapi()["paths"]["/learning/recommendations"]["get"]
    parameters = {item["name"]: item for item in route["parameters"]}
    assert {"limit", "skill_limit", "cursor"} <= parameters.keys()
    assert parameters["limit"]["schema"]["minimum"] == 1
    assert parameters["limit"]["schema"]["maximum"] == 10
    assert parameters["skill_limit"]["schema"]["maximum"] == 20
    assert "requestBody" not in route


def test_r112_endpoint_derives_identity_and_returns_allowlisted_items():
    from app.api.learning_api import learning_recommendations

    database = _FakeRecommendationDb()
    response = learning_recommendations(
        limit=1,
        skill_limit=1,
        cursor=None,
        user=SimpleNamespace(id=42),
        db=database,
    )
    assert response["target"]["target_id"] == 7
    assert set(response["groups"][0]["items"][0]) == {
        "resource_id", "title", "resource_kind", "provider", "skill", "skill_key",
        "learning_cost", "certificate_cost", "difficulty", "estimated_hours",
        "safe_url", "credential_outcome", "rank_explanation",
    }
