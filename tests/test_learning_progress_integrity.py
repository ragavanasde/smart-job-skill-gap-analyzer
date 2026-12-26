from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.security import create_token
from tests.session_helpers import create_access_token
from app.db.database import SessionLocal
from app.main import app
from app.models.gamification import Achievement, GamificationEvent, UserBadge, UserGamification
from app.models.learning_progress import LearningProgress
from app.models.user import Role, User
from app.models.user_target import TargetSourceType, UserTarget
from app.services.gamification_service import GamificationService
from app.services.learning_progress_service import LearningProgressService
from app.services.roadmap_service import roadmap_service
from tests.synthetic_identity import SYNTHETIC_PASSWORD_HASH


def _headers(user_id: int) -> dict[str, str]:
    token = create_access_token(user_id)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def learning_context():
    suffix = uuid4().hex
    with SessionLocal() as db:
        owner = User(full_name="Learning Owner", email=f"learning-owner-{suffix}@example.test", password_hash=SYNTHETIC_PASSWORD_HASH, role=Role.USER)
        other = User(full_name="Learning Other", email=f"learning-other-{suffix}@example.test", password_hash=SYNTHETIC_PASSWORD_HASH, role=Role.USER)
        db.add_all([owner, other])
        db.flush()

        owner_roadmap = roadmap_service.generate(f"Owner {suffix}", "Backend Engineer", 25, [], ["Python"])
        other_roadmap = roadmap_service.generate(f"Other {suffix}", "Platform Engineer", 10, [], ["Docker"])
        owner_target = UserTarget(
            user_id=owner.id,
            source_type=TargetSourceType.CUSTOM,
            company=f"Owner {suffix}",
            role_title="Backend Engineer",
            job_description="Python backend engineering",
            match_percentage=25,
            matched_skills=[],
            missing_skills=["Python"],
            roadmap_id=owner_roadmap["roadmap_id"],
            is_active=True,
        )
        other_target = UserTarget(
            user_id=other.id,
            source_type=TargetSourceType.CUSTOM,
            company=f"Other {suffix}",
            role_title="Platform Engineer",
            job_description="Docker platform engineering",
            match_percentage=10,
            matched_skills=[],
            missing_skills=["Docker"],
            roadmap_id=other_roadmap["roadmap_id"],
            is_active=True,
        )
        db.add_all([owner_target, other_target])
        db.commit()
        context = {
            "owner_id": owner.id,
            "other_id": other.id,
            "owner_roadmap_id": owner_roadmap["roadmap_id"],
            "other_roadmap_id": other_roadmap["roadmap_id"],
            "owner_company": owner_target.company,
        }

    yield context

    with SessionLocal() as db:
        for user_id in (context["owner_id"], context["other_id"]):
            user = db.get(User, user_id)
            if user:
                from tests.session_helpers import remove_default_r13_subject_states

                remove_default_r13_subject_states(db.connection(), [user_id])
                db.delete(user)
        db.commit()


def _sync(context: dict, roadmap: list[dict] | None = None) -> dict:
    with TestClient(app) as client:
        response = client.post(
            "/learning/progress/sync",
            json={"roadmap_id": context["owner_roadmap_id"], "roadmap": roadmap or []},
            headers=_headers(context["owner_id"]),
        )
    assert response.status_code == 200
    return response.json()


def _item(progress: dict, item_type: str) -> dict:
    return next(item for item in progress["items"] if item["item_type"] == item_type)


def test_roadmap_generation_uses_authenticated_active_target(learning_context):
    with TestClient(app) as client:
        response = client.post(
            "/roadmap/generate",
            json={
                "company": "Attacker Controlled",
                "role": "Forged Role",
                "match_percentage": 100,
                "matched_skills": ["everything"],
                "missing_skills": ["forged-skill"],
            },
            headers=_headers(learning_context["owner_id"]),
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["company"] == learning_context["owner_company"]
    assert payload["roadmap_id"] == learning_context["owner_roadmap_id"]
    assert payload["missing_skills"] == ["Python"]


def test_sync_ignores_client_roadmap_and_persists_only_canonical_membership(learning_context):
    forged = [{"skill_key": "forged", "skill": "Forged", "topics": ["Free XP"], "projects": ["Fake Project"]}]
    with SessionLocal() as db:
        historical = LearningProgress(
            user_id=learning_context["owner_id"],
            roadmap_id=learning_context["owner_roadmap_id"],
            skill_key="forged",
            item_type="project",
            item_key="project-1-free-xp",
            status="completed",
            xp_earned=999999,
        )
        db.add(historical)
        db.commit()
        historical_id = historical.id
    progress = _sync(learning_context, forged)

    assert progress["items"]
    assert all(item["skill_key"] != "forged" for item in progress["items"])
    assert progress["total_xp"] == 0
    assert progress["gamification"]["daily_goal"]["progress"] == 0
    assert progress["gamification"]["weekly_goal"]["progress"] == 0
    assert progress["gamification"]["badges"] == []
    assert progress["gamification"]["achievements"] == []
    assert progress["evidence_type"] == "self_reported_learning"
    with SessionLocal() as db:
        forged_rows = db.query(LearningProgress).filter_by(
            user_id=learning_context["owner_id"],
            roadmap_id=learning_context["owner_roadmap_id"],
            skill_key="forged",
        ).all()
        assert len(forged_rows) == 1
        assert forged_rows[0].id == historical_id
        assert forged_rows[0].item_key == "project-1-free-xp"
        assert forged_rows[0].status == "completed"
        assert forged_rows[0].xp_earned == 999999
        state = db.query(UserGamification).filter_by(user_id=learning_context["owner_id"]).one()
        assert state.total_xp == 0
        assert db.query(GamificationEvent).filter_by(user_id=learning_context["owner_id"]).count() == 0


def test_progress_reads_syncs_and_updates_enforce_roadmap_ownership(learning_context):
    progress = _sync(learning_context)
    item = progress["items"][0]
    other_headers = _headers(learning_context["other_id"])

    with TestClient(app) as client:
        read = client.get(f"/learning/progress/{learning_context['owner_roadmap_id']}", headers=other_headers)
        sync = client.post(
            "/learning/progress/sync",
            json={"roadmap_id": learning_context["owner_roadmap_id"], "roadmap": []},
            headers=other_headers,
        )
        update = client.patch(
            f"/learning/progress/{learning_context['owner_roadmap_id']}",
            json={**item, "status": "completed"},
            headers=other_headers,
        )

    assert read.status_code == sync.status_code == update.status_code == 404
    with SessionLocal() as db:
        assert db.query(LearningProgress).filter_by(user_id=learning_context["other_id"], roadmap_id=learning_context["owner_roadmap_id"]).count() == 0


def test_server_calculates_xp_and_identical_replay_does_not_repeat_rewards(learning_context):
    progress = _sync(learning_context)
    mission = _item(progress, "mission")
    request = {**mission, "status": "completed", "xp_earned": 999999}
    headers = _headers(learning_context["owner_id"])

    with TestClient(app) as client:
        first = client.patch(f"/learning/progress/{learning_context['owner_roadmap_id']}", json=request, headers=headers)
        replay = client.patch(f"/learning/progress/{learning_context['owner_roadmap_id']}", json=request, headers=headers)

    assert first.status_code == replay.status_code == 200
    first_payload = first.json()
    replay_payload = replay.json()
    completed = next(item for item in first_payload["items"] if item["item_key"] == mission["item_key"])
    assert completed["xp_earned"] == 10
    assert replay_payload["total_xp"] == first_payload["total_xp"]
    assert replay_payload["gamification"]["daily_goal"]["progress"] == 1
    assert replay_payload["gamification"]["weekly_goal"]["progress"] == 1
    with SessionLocal() as db:
        assert db.query(GamificationEvent).filter_by(user_id=learning_context["owner_id"], event_type="daily_goal").count() == 1


def test_completed_items_cannot_be_reopened_for_reward_replay(learning_context):
    progress = _sync(learning_context)
    mission = _item(progress, "mission")
    headers = _headers(learning_context["owner_id"])
    with TestClient(app) as client:
        completed = client.patch(
            f"/learning/progress/{learning_context['owner_roadmap_id']}",
            json={**mission, "status": "completed"},
            headers=headers,
        )
        reopened = client.patch(
            f"/learning/progress/{learning_context['owner_roadmap_id']}",
            json={**mission, "status": "not_started"},
            headers=headers,
        )

    assert completed.status_code == 200
    assert reopened.status_code == 409
    with SessionLocal() as db:
        row = db.query(LearningProgress).filter_by(
            user_id=learning_context["owner_id"],
            roadmap_id=learning_context["owner_roadmap_id"],
            item_key=mission["item_key"],
        ).one()
        assert row.status == "completed"
        assert row.xp_earned == 10


def test_concurrent_project_completion_awards_goals_badge_and_achievement_once(learning_context):
    progress = _sync(learning_context)
    project = _item(progress, "project")
    barrier = Barrier(2)

    def complete() -> int:
        with SessionLocal() as db:
            barrier.wait()
            result = LearningProgressService(db).update(
                learning_context["owner_id"],
                learning_context["owner_roadmap_id"],
                project["skill_key"],
                project["item_type"],
                project["item_key"],
                "completed",
            )
            return result["total_xp"]

    with ThreadPoolExecutor(max_workers=2) as executor:
        totals = list(executor.map(lambda _: complete(), range(2)))

    assert totals[0] == totals[1]
    with SessionLocal() as db:
        state = db.query(UserGamification).filter_by(user_id=learning_context["owner_id"]).one()
        assert state.daily_goal_progress == 1
        assert state.weekly_goal_progress == 1
        assert db.query(UserBadge).filter_by(user_id=learning_context["owner_id"], badge_key="first-project").count() == 1
        assert db.query(Achievement).filter_by(user_id=learning_context["owner_id"], achievement_key="first-project").count() == 1


def test_progress_and_rewards_roll_back_together_on_reward_failure(learning_context, monkeypatch):
    progress = _sync(learning_context)
    mission = _item(progress, "mission")

    def fail_reward(*_args, **_kwargs):
        raise RuntimeError("simulated reward failure")

    monkeypatch.setattr(GamificationService, "process_completion", fail_reward)
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.patch(
            f"/learning/progress/{learning_context['owner_roadmap_id']}",
            json={**mission, "status": "completed"},
            headers=_headers(learning_context["owner_id"]),
        )

    assert response.status_code == 500
    with SessionLocal() as db:
        row = db.query(LearningProgress).filter_by(
            user_id=learning_context["owner_id"],
            roadmap_id=learning_context["owner_roadmap_id"],
            item_key=mission["item_key"],
        ).one()
        state = db.query(UserGamification).filter_by(user_id=learning_context["owner_id"]).one()
        assert row.status == "not_started"
        assert row.xp_earned == 0
        assert state.daily_goal_progress == 0


def test_sync_requires_regeneration_when_canonical_roadmap_version_changes(learning_context):
    with SessionLocal() as db:
        target = db.query(UserTarget).filter_by(user_id=learning_context["owner_id"], is_active=True).one()
        target.missing_skills = ["Python", "Docker"]
        db.commit()

    with TestClient(app) as client:
        response = client.post(
            "/learning/progress/sync",
            json={"roadmap_id": learning_context["owner_roadmap_id"], "roadmap": []},
            headers=_headers(learning_context["owner_id"]),
        )

    assert response.status_code == 409
    assert "Regenerate" in response.json()["detail"]
