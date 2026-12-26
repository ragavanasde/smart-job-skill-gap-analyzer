"""Canonical learning-roadmap membership derived from persisted user targets."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

from app.models.learning_progress import LearningProgress
from app.models.user_target import UserTarget
from app.services.roadmap_service import roadmap_service


MISSION_KEYS = (
    "watch-course",
    "read-documentation",
    "solve-problems",
    "complete-quiz",
    "build-mini-project",
)


def slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")


def topic_value(topic: Any, index: int) -> tuple[str, str]:
    if isinstance(topic, str):
        return f"topic-{index + 1}-{slug(topic)}", topic
    title = str(topic.get("title") or topic.get("name") or f"Topic {index + 1}")
    return f"topic-{index + 1}-{slug(title)}", title


def project_value(project: Any, index: int) -> tuple[str, str]:
    if isinstance(project, str):
        return f"project-{index + 1}-{slug(project)}", project
    title = str(project.get("title") or project.get("name") or f"Project {index + 1}")
    return f"project-{index + 1}-{slug(title)}", title


def canonical_roadmap(target: UserTarget) -> dict[str, Any]:
    return roadmap_service.generate(
        target.company,
        target.role_title,
        target.match_percentage or 0,
        list(target.matched_skills or []),
        list(target.missing_skills or []),
    )


def roadmap_membership(roadmap: list[dict[str, Any]]) -> set[tuple[str, str, str]]:
    membership: set[tuple[str, str, str]] = set()
    for skill in roadmap:
        skill_key = str(skill.get("skill_key") or slug(str(skill.get("skill") or "skill")))[:120]
        membership.update((skill_key, "topic", topic_value(topic, index)[0]) for index, topic in enumerate(skill.get("topics") or []))
        membership.update((skill_key, "project", project_value(project, index)[0]) for index, project in enumerate(skill.get("projects") or []))
        membership.update((skill_key, "mission", item_key) for item_key in MISSION_KEYS)
    return membership


def canonical_progress_items(db: Session, user_id: int) -> list[LearningProgress]:
    """Return only progress backed by a current canonical target definition."""
    memberships: dict[str, set[tuple[str, str, str]]] = {}
    targets = db.query(UserTarget).filter(UserTarget.user_id == user_id, UserTarget.roadmap_id.is_not(None)).all()
    for target in targets:
        generated = canonical_roadmap(target)
        if generated["roadmap_id"] != target.roadmap_id:
            continue
        memberships.setdefault(target.roadmap_id, set()).update(roadmap_membership(generated["roadmap"]))

    rows = db.query(LearningProgress).filter_by(user_id=user_id).all()
    return [
        item
        for item in rows
        if (item.skill_key, item.item_type, item.item_key) in memberships.get(item.roadmap_id, set())
    ]
