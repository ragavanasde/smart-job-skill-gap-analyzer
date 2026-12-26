"""Deterministic, candidate-owned learning recommendations.

The service deliberately has no provider, subscription, commission or employer
inputs.  Cursor state contains only opaque hashes and catalog identities so a
cursor cannot disclose target text or candidate data.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.content import LearningResource
from app.models.resume_history import ResumeHistory
from app.models.user_target import UserTarget
from app.services.learning_resource_policy import canonical_learning_url
from app.services.skill_gap_service import skill_gap_service


_PRIORITY_ORDER = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
_COST_ORDER = {"FREE": 0, "PAID": 1, "UNKNOWN": 2}
_DIFFICULTY_ORDER = {"BEGINNER": 0, "INTERMEDIATE": 1, "ADVANCED": 2, "UNKNOWN": 3}
_CURSOR_VERSION = 1


@dataclass(frozen=True)
class RecommendationGroup:
    skill: str
    skill_key: str
    priority: str
    reason: str
    items: tuple[dict[str, Any], ...]


def _json_default(value: Any) -> str:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    return str(value)


def _digest(payload: Any) -> str:
    encoded = json.dumps(
        payload,
        default=_json_default,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _encode_cursor(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode_cursor(value: str) -> dict[str, Any]:
    if not value or len(value) > 2048:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Malformed recommendation cursor")
    try:
        padded = value + "=" * (-len(value) % 4)
        decoded = base64.urlsafe_b64decode(padded.encode("ascii"))
        payload = json.loads(decoded.decode("utf-8"))
    except (binascii.Error, ValueError, UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Malformed recommendation cursor") from None
    required = {"v", "user_id", "target_id", "target_fingerprint", "catalog_fingerprint", "limit", "skill_limit", "skill_key", "resource_id"}
    if not isinstance(payload, dict) or set(payload) != required:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Malformed recommendation cursor")
    if (
        payload["v"] != _CURSOR_VERSION
        or not isinstance(payload["user_id"], int)
        or not isinstance(payload["target_id"], int)
        or not isinstance(payload["limit"], int)
        or not isinstance(payload["skill_limit"], int)
        or not isinstance(payload["skill_key"], str)
        or not isinstance(payload["resource_id"], int)
        or payload["resource_id"] < 0
        or not all(isinstance(payload[key], str) and len(payload[key]) == 64 for key in ("target_fingerprint", "catalog_fingerprint"))
    ):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Malformed recommendation cursor")
    return payload


def _safe_value(value: Any, fallback: str = "UNKNOWN") -> str:
    return value if isinstance(value, str) and value else fallback


def _resource_sort_key(row: Any, *, target_text: str) -> tuple[Any, ...]:
    skill_key = skill_gap_service._key(getattr(row, "skill", ""))
    title_topic = " ".join(
        str(getattr(row, field, "") or "") for field in ("title", "topic", "description")
    ).casefold()
    relevant = 0 if skill_key in target_text or any(
        token and token in target_text for token in title_topic.split() if len(token) > 3
    ) else 1
    cost = _safe_value(getattr(row, "learning_cost", None))
    difficulty = _safe_value(getattr(row, "difficulty", None))
    return (
        relevant,
        _COST_ORDER.get(cost, _COST_ORDER["UNKNOWN"]),
        _DIFFICULTY_ORDER.get(difficulty, _DIFFICULTY_ORDER["UNKNOWN"]),
        _safe_value(getattr(row, "provider_key", None)),
        _safe_value(getattr(row, "provider_external_key", None)),
        int(getattr(row, "id", 0)),
    )


def _serialize_resource(row: Any, *, safe_url: str, skill_key: str, target_text: str) -> dict[str, Any]:
    learning_cost = _safe_value(getattr(row, "learning_cost", None))
    difficulty = _safe_value(getattr(row, "difficulty", None))
    provider = _safe_value(getattr(row, "provider_key", None))
    return {
        "resource_id": int(row.id),
        "title": row.title,
        "resource_kind": _safe_value(getattr(row, "resource_kind", None)),
        "provider": provider,
        "skill": row.skill,
        "skill_key": skill_key,
        "learning_cost": learning_cost,
        "certificate_cost": _safe_value(getattr(row, "certificate_cost", None)),
        "difficulty": difficulty,
        "estimated_hours": float(row.estimated_hours) if row.estimated_hours is not None else None,
        "safe_url": safe_url,
        "credential_outcome": row.credential_outcome,
        "rank_explanation": {
            "skill_match": "CANONICAL_SKILL",
            "target_relevance": "RELEVANT" if _resource_sort_key(row, target_text=target_text)[0] == 0 else "GENERAL",
            "learning_access": learning_cost,
            "difficulty": difficulty,
        },
    }


def rank_learning_resources(resources: Iterable[Any], *, skill_key: str, target_text: str) -> list[dict[str, Any]]:
    """Pure deterministic ranking used by the service and unit tests.

    The free reservation is explicit: the first eligible free resource is
    placed first, then the remaining resources follow the stable ranking key.
    This makes a bounded page retain a free alternative without creating a
    cursor gap when the page size is one.
    """
    ranked: list[tuple[Any, str]] = []
    for row in resources:
        if not getattr(row, "active", False) or not getattr(row, "verified", False):
            continue
        if getattr(row, "review_status", None) != "APPROVED":
            continue
        safe_url = canonical_learning_url(getattr(row, "canonical_url", None))
        if safe_url is None or skill_gap_service._key(getattr(row, "skill", "")) != skill_key:
            continue
        ranked.append((row, safe_url))
    ranked.sort(key=lambda pair: _resource_sort_key(pair[0], target_text=target_text))
    free = next((pair for pair in ranked if _safe_value(getattr(pair[0], "learning_cost", None)) == "FREE"), None)
    if free is not None:
        ranked = [free, *(pair for pair in ranked if pair is not free)]
    return [
        _serialize_resource(row, safe_url=url, skill_key=skill_key, target_text=target_text)
        for row, url in ranked
    ]


def paginate_recommendation_groups(
    groups: list[RecommendationGroup],
    *,
    limit: int,
    skill_limit: int,
    start_skill_key: str | None = None,
    start_resource_id: int = 0,
) -> tuple[list[dict[str, Any]], RecommendationGroup | None, bool]:
    """Page already-ranked groups without changing their order or identities."""
    start_index = 0
    if start_skill_key is not None:
        matching = next((index for index, group in enumerate(groups) if group.skill_key == start_skill_key), None)
        if matching is None:
            raise ValueError("Unknown recommendation cursor skill")
        start_index = matching
    selected: list[dict[str, Any]] = []
    last_group: RecommendationGroup | None = None
    has_more = False
    for index in range(start_index, len(groups)):
        group = groups[index]
        items = list(group.items)
        if start_skill_key is not None and index == start_index and not items and start_resource_id == 0:
            # A zero resource cursor represents an emitted empty group; move
            # past it rather than returning the same empty page forever.
            continue
        if start_skill_key is not None and index == start_index and start_resource_id:
            position = next((pos for pos, item in enumerate(items) if item["resource_id"] == start_resource_id), None)
            if position is None:
                raise ValueError("Unknown recommendation cursor resource")
            items = items[position + 1 :]
            if not items:
                # An exhausted cursor group should not consume the next page's
                # bounded group allowance; continue directly to later skills.
                continue
        page_items = items[:limit]
        selected.append({"skill": group.skill, "skill_key": group.skill_key, "priority": group.priority, "reason": group.reason, "items": page_items})
        last_group = group
        # A truncated skill group must be the final group on this page.  If a
        # later group were emitted as well, a single cursor could not resume
        # both positions without skipping resources.  A later group creates a
        # continuation only when the bounded skill-group limit stops us.
        if len(items) > len(page_items):
            has_more = True
            break
        if len(selected) >= skill_limit:
            has_more = index + 1 < len(groups)
            break
    return selected, last_group, has_more


class LearningRecommendationService:
    def __init__(self, db: Session):
        self.db = db

    def recommend(self, user_id: int, *, limit: int = 5, skill_limit: int = 20, cursor: str | None = None) -> dict[str, Any]:
        target = (
            self.db.query(UserTarget)
            .filter(UserTarget.user_id == user_id, UserTarget.is_active.is_(True))
            .order_by(UserTarget.updated_at.desc(), UserTarget.id.desc())
            .first()
        )
        if target is None:
            return {"target": None, "groups": [], "next_cursor": None, "reason": "NO_ACTIVE_TARGET"}

        analysis, resume = self._server_analysis(user_id, target)
        missing_details = {
            skill_gap_service._key(item["skill"]): item
            for item in analysis["missing_skill_details"]
        }
        missing = [
            (item["skill"], skill_gap_service._key(item["skill"]))
            for item in analysis["missing_skill_details"]
        ]
        target_fingerprint = self._target_fingerprint(target, analysis, resume)
        catalog_rows = self.db.query(LearningResource).all()
        catalog_fingerprint = self._catalog_fingerprint(catalog_rows, {key for _, key in missing})
        decoded = _decode_cursor(cursor) if cursor else None
        if decoded:
            if decoded["user_id"] != user_id or decoded["target_id"] != target.id or decoded["limit"] != limit or decoded["skill_limit"] != skill_limit:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="TARGET_STALE")
            if decoded["target_fingerprint"] != target_fingerprint:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="TARGET_STALE")
            if decoded["catalog_fingerprint"] != catalog_fingerprint:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="CATALOG_CHANGED")

        if not missing:
            return {
                "target": self._target_payload(target),
                "groups": [],
                "next_cursor": None,
                "reason": "NO_MISSING_SKILLS",
            }

        target_text = " ".join((target.role_title or "", target.job_description or "")).casefold()
        groups: list[RecommendationGroup] = []
        for skill, skill_key in missing:
            ranked = rank_learning_resources(catalog_rows, skill_key=skill_key, target_text=target_text)
            detail = missing_details[skill_key]
            groups.append(
                RecommendationGroup(
                    skill=skill,
                    skill_key=skill_key,
                    priority=detail["priority"],
                    reason=detail["reason"] if ranked else "NO_APPROVED_RESOURCE",
                    items=tuple(ranked),
                )
            )
        groups.sort(key=lambda item: (_PRIORITY_ORDER.get(item.priority, 99), item.skill_key))

        try:
            selected, last_group, has_more = paginate_recommendation_groups(
                groups,
                limit=limit,
                skill_limit=skill_limit,
                start_skill_key=decoded["skill_key"] if decoded else None,
                start_resource_id=decoded["resource_id"] if decoded else 0,
            )
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="CATALOG_CHANGED") from exc

        next_cursor = None
        if has_more and last_group is not None:
            last_items = selected[-1]["items"]
            last_id = last_items[-1]["resource_id"] if last_items else 0
            next_cursor = _encode_cursor(
                {
                    "v": _CURSOR_VERSION,
                    "user_id": user_id,
                    "target_id": target.id,
                    "target_fingerprint": target_fingerprint,
                    "catalog_fingerprint": catalog_fingerprint,
                    "limit": limit,
                    "skill_limit": skill_limit,
                    "skill_key": last_group.skill_key,
                    "resource_id": last_id,
                }
            )
        return {
            "target": self._target_payload(target),
            "groups": selected,
            "next_cursor": next_cursor,
            "reason": None,
        }

    def _server_analysis(self, user_id: int, target: UserTarget) -> tuple[dict[str, Any], ResumeHistory | None]:
        resume = (
            self.db.query(ResumeHistory)
            .filter(ResumeHistory.user_id == user_id, ResumeHistory.available())
            .order_by(ResumeHistory.uploaded_at.desc(), ResumeHistory.id.desc())
            .first()
        )
        resume_skills = [item.strip() for item in (resume.extracted_skills if resume else "").split(",") if item.strip()]
        target_skills = skill_gap_service.extract_target_skills(target.role_title, target.job_description)
        target_skills = skill_gap_service.normalize_skills(target_skills + list(target.matched_skills or []) + list(target.missing_skills or []))
        analysis = skill_gap_service.analyze(
            resume_skills,
            target_skills,
            role=target.role_title,
            job_description=target.job_description,
        )
        stored_missing = {
            skill_gap_service._key(item)
            for item in (target.missing_skills or [])
            if skill_gap_service._key(item)
        }
        computed_missing = {
            skill_gap_service._key(item)
            for item in analysis["missing_skills"]
            if skill_gap_service._key(item)
        }
        stored_matched = {
            skill_gap_service._key(item)
            for item in (target.matched_skills or [])
            if skill_gap_service._key(item)
        }
        computed_matched = {
            skill_gap_service._key(item)
            for item in analysis["matched_skills"]
            if skill_gap_service._key(item)
        }
        if stored_missing != computed_missing or stored_matched != computed_matched:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="TARGET_STALE")
        return analysis, resume

    @staticmethod
    def _target_payload(target: UserTarget) -> dict[str, Any]:
        return {
            "target_id": target.id,
            "company": target.company,
            "role": target.role_title,
            "source_type": target.source_type.value if hasattr(target.source_type, "value") else str(target.source_type),
            "roadmap_id": target.roadmap_id,
        }

    @staticmethod
    def _target_fingerprint(target: UserTarget, analysis: dict[str, Any], resume: ResumeHistory | None) -> str:
        return _digest(
            {
                "target_id": target.id,
                "updated_at": target.updated_at,
                "company": target.company,
                "role": target.role_title,
                "description": target.job_description,
                "matched": analysis["matched_skills"],
                "missing": analysis["missing_skills"],
                "resume_id": resume.id if resume else None,
                "resume_uploaded_at": resume.uploaded_at if resume else None,
                "resume_skills": resume.extracted_skills if resume else None,
            }
        )

    @staticmethod
    def _catalog_fingerprint(rows: Iterable[LearningResource], skill_keys: set[str]) -> str:
        state = []
        for row in rows:
            if skill_gap_service._key(getattr(row, "skill", "")) not in skill_keys:
                continue
            state.append(
                {
                    "id": row.id,
                    "title": row.title,
                    "topic": row.topic,
                    "description": row.description,
                    "skill": row.skill,
                    "resource_kind": row.resource_kind,
                    "active": row.active,
                    "verified": row.verified,
                    "review_status": row.review_status,
                    "canonical_url": row.canonical_url,
                    "learning_cost": row.learning_cost,
                    "certificate_cost": row.certificate_cost,
                    "difficulty": row.difficulty,
                    "provider_key": row.provider_key,
                    "provider_external_key": row.provider_external_key,
                    "estimated_hours": row.estimated_hours,
                    "credential_outcome": row.credential_outcome,
                }
            )
        return _digest(sorted(state, key=lambda item: item["id"]))
