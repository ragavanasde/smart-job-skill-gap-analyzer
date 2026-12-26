from typing import Any

from sqlalchemy.orm import Session

from app.models.learning_progress import LearningProgress
from app.models.user import User
from app.models.user_target import UserTarget
from app.roadmap.reward_system import XP_RULES
from app.services.gamification_service import GamificationService
from app.services.learning_roadmap_integrity import (
    MISSION_KEYS,
    canonical_progress_items,
    canonical_roadmap,
    project_value,
    roadmap_membership,
    slug,
    topic_value,
)


XP_BY_TYPE = {"topic": XP_RULES["complete_topic"], "project": XP_RULES["complete_project"], "mission": XP_RULES["watch_resource"]}
VALID_TYPES = set(XP_BY_TYPE)
VALID_STATUSES = {"not_started", "in_progress", "completed"}


class LearningProgressService:
    def __init__(self, db: Session):
        self.db = db

    def sync(self, user_id: int, roadmap_id: str, roadmap: list[dict[str, Any]]) -> dict[str, Any]:
        self._lock_user(user_id)
        target = self._owned_target(user_id, roadmap_id, active_only=True, lock=True)
        canonical = canonical_roadmap(target)
        if canonical["roadmap_id"] != roadmap_id:
            raise PermissionError("Roadmap definition changed. Regenerate the active target roadmap.")

        # The client payload is retained for API compatibility only. Membership
        # always comes from the authenticated user's persisted target.
        _ = roadmap
        existing = {
            (item.skill_key, item.item_type, item.item_key)
            for item in self.db.query(LearningProgress).filter_by(user_id=user_id, roadmap_id=roadmap_id).all()
        }
        for skill in canonical["roadmap"]:
            skill_key = str(skill.get("skill_key") or slug(str(skill.get("skill") or "skill")))[:120]
            for index, topic in enumerate(skill.get("topics") or []):
                item_key, _ = topic_value(topic, index)
                self._ensure_item(user_id, roadmap_id, skill_key, "topic", item_key, existing)
            for index, project in enumerate(skill.get("projects") or []):
                item_key, _ = project_value(project, index)
                self._ensure_item(user_id, roadmap_id, skill_key, "project", item_key, existing)
            for item_key in MISSION_KEYS:
                self._ensure_item(user_id, roadmap_id, skill_key, "mission", item_key, existing)
        GamificationService(self.db).process_completion(user_id, roadmap_id, "", False)
        self.db.commit()
        return self._progress_response(user_id, roadmap_id)

    def update(self, user_id: int, roadmap_id: str, skill_key: str, item_type: str, item_key: str, status: str) -> dict[str, Any]:
        if item_type not in VALID_TYPES:
            raise ValueError("Unsupported learning item type")
        if status not in VALID_STATUSES:
            raise ValueError("Unsupported learning status")
        self._lock_user(user_id)
        target = self._owned_target(user_id, roadmap_id, lock=True)
        generated = canonical_roadmap(target)
        if generated["roadmap_id"] != roadmap_id:
            raise PermissionError("Roadmap definition changed. Regenerate the roadmap before updating progress.")
        if (skill_key, item_type, item_key) not in roadmap_membership(generated["roadmap"]):
            raise LookupError("Learning item not found")
        item = (
            self.db.query(LearningProgress)
            .filter_by(
                user_id=user_id,
                roadmap_id=roadmap_id,
                skill_key=skill_key,
                item_type=item_type,
                item_key=item_key,
            )
            .with_for_update()
            .first()
        )
        if item is None:
            raise LookupError("Learning item not found")
        if item_type == "project":
            parts = item_key.split("-", 2)
            if len(parts) > 1 and parts[1].isdigit() and int(parts[1]) > 1:
                previous_key = f"project-{int(parts[1]) - 1}-"
                previous = (
                    self.db.query(LearningProgress)
                    .filter(
                        LearningProgress.user_id == user_id,
                        LearningProgress.roadmap_id == roadmap_id,
                        LearningProgress.skill_key == skill_key,
                        LearningProgress.item_type == "project",
                        LearningProgress.item_key.like(f"{previous_key}%"),
                    )
                    .with_for_update()
                    .first()
                )
                if previous is not None and previous.status != "completed":
                    raise PermissionError("Complete the previous project first")
        if item.status == "completed" and status != "completed":
            raise PermissionError("Completed learning items cannot be reopened")
        became_completed = item.status != "completed" and status == "completed"
        item.status = status
        item.xp_earned = XP_BY_TYPE[item_type] if status == "completed" else 0
        GamificationService(self.db).process_completion(user_id, roadmap_id, skill_key, became_completed)
        self.db.commit()
        return self._progress_response(user_id, roadmap_id)

    def get_progress(self, user_id: int, roadmap_id: str) -> dict[str, Any]:
        self._lock_user(user_id)
        self._owned_target(user_id, roadmap_id)
        GamificationService(self.db).process_completion(user_id, roadmap_id, "", False)
        self.db.commit()
        return self._progress_response(user_id, roadmap_id)

    def _progress_response(self, user_id: int, roadmap_id: str) -> dict[str, Any]:
        items = [item for item in canonical_progress_items(self.db, user_id) if item.roadmap_id == roadmap_id]
        dashboard = GamificationService(self.db).dashboard(user_id)
        return {
            "roadmap_id": roadmap_id,
            "evidence_type": "self_reported_learning",
            "items": [
                {
                    "skill_key": item.skill_key,
                    "item_type": item.item_type,
                    "item_key": item.item_key,
                    "status": item.status,
                    "xp_earned": item.xp_earned,
                }
                for item in items
            ],
            "total_xp": dashboard["total_xp"],
            "current_level": dashboard["current_level"],
            "next_level": dashboard["next_level"],
            "gamification": dashboard,
        }

    def _lock_user(self, user_id: int) -> None:
        if self.db.query(User).filter_by(id=user_id).with_for_update().first() is None:
            raise LookupError("User not found")

    def _owned_target(
        self,
        user_id: int,
        roadmap_id: str,
        *,
        active_only: bool = False,
        lock: bool = False,
    ) -> UserTarget:
        query = self.db.query(UserTarget).filter_by(user_id=user_id, roadmap_id=roadmap_id)
        if active_only:
            query = query.filter(UserTarget.is_active.is_(True))
        query = query.order_by(UserTarget.updated_at.desc())
        if lock:
            query = query.with_for_update()
        target = query.first()
        if target is None:
            raise LookupError("Learning roadmap not found")
        return target

    def _ensure_item(self, user_id: int, roadmap_id: str, skill_key: str, item_type: str, item_key: str, existing: set[tuple[str, str, str]]) -> None:
        item_identity = (skill_key, item_type, item_key)
        if item_identity not in existing:
            self.db.add(LearningProgress(
                user_id=user_id,
                roadmap_id=roadmap_id,
                skill_key=skill_key,
                item_type=item_type,
                item_key=item_key,
            ))
            existing.add(item_identity)
