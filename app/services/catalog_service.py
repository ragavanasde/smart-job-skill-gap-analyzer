"""Authenticated, bounded reads over the canonical role/skill catalog."""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models.catalog import CatalogOccupation, CatalogOccupationAlias, CatalogOccupationSkill, CatalogSkill, CatalogSkillAlias
from app.services.catalog_import_service import normalize_catalog_text


def _term(value: str | None) -> str | None:
    if value is None:
        return None
    value = normalize_catalog_text(value)
    if not value:
        return None
    if len(value) > 120:
        raise HTTPException(422, "Search text is too long")
    return value


class CatalogService:
    def __init__(self, db: Session):
        self.db = db

    def search_occupations(self, *, search: str | None, category: str | None, page: int, page_size: int) -> dict:
        term = _term(search)
        query = self.db.query(CatalogOccupation).filter(CatalogOccupation.lifecycle_status == "ACTIVE")
        if category:
            query = query.filter(CatalogOccupation.category_key == category.strip())
        if term:
            pattern = f"%{term}%"
            query = query.outerjoin(CatalogOccupationAlias).filter(
                or_(CatalogOccupation.normalized_label.ilike(pattern), CatalogOccupationAlias.normalized_alias.ilike(pattern))
            ).distinct()
        total = query.count()
        rows = query.order_by(CatalogOccupation.normalized_label, CatalogOccupation.id).offset((page - 1) * page_size).limit(page_size).all()
        return {"items": [self._occupation_summary(row) for row in rows], "total": total, "page": page, "page_size": page_size}

    def search_skills(self, *, search: str | None, skill_type: str | None, page: int, page_size: int) -> dict:
        term = _term(search)
        query = self.db.query(CatalogSkill).filter(CatalogSkill.lifecycle_status == "ACTIVE")
        if skill_type:
            query = query.filter(CatalogSkill.skill_type == skill_type.strip().upper())
        if term:
            pattern = f"%{term}%"
            query = query.outerjoin(CatalogSkillAlias).filter(
                or_(CatalogSkill.normalized_label.ilike(pattern), CatalogSkillAlias.normalized_alias.ilike(pattern))
            ).distinct()
        total = query.count()
        rows = query.order_by(CatalogSkill.normalized_label, CatalogSkill.id).offset((page - 1) * page_size).limit(page_size).all()
        return {"items": [self._skill_summary(row) for row in rows], "total": total, "page": page, "page_size": page_size}

    def occupation(self, occupation_key: str) -> dict:
        row = self.db.query(CatalogOccupation).filter_by(occupation_key=occupation_key, lifecycle_status="ACTIVE").one_or_none()
        if row is None:
            raise HTTPException(404, "Occupation not found")
        return {
            **self._occupation_summary(row),
            "description": row.description,
            "aliases": [item.alias for item in sorted(row.aliases, key=lambda item: item.normalized_alias)],
            "skills": [
                {"skill_key": link.skill.skill_key, "label": link.skill.preferred_label, "relation_type": link.relation_type, "evidence_level": link.evidence_level}
                for link in sorted(row.skill_links, key=lambda item: (item.relation_type, item.skill.normalized_label, item.skill.id))
                if link.skill.lifecycle_status == "ACTIVE"
            ],
        }

    def skill(self, skill_key: str) -> dict:
        row = self.db.query(CatalogSkill).filter_by(skill_key=skill_key, lifecycle_status="ACTIVE").one_or_none()
        if row is None:
            raise HTTPException(404, "Skill not found")
        return {
            **self._skill_summary(row),
            "description": row.description,
            "aliases": [item.alias for item in sorted(row.aliases, key=lambda item: item.normalized_alias)],
            "occupations": [
                {"occupation_key": link.occupation.occupation_key, "label": link.occupation.preferred_label, "relation_type": link.relation_type, "evidence_level": link.evidence_level}
                for link in sorted(row.occupation_links, key=lambda item: (item.relation_type, item.occupation.normalized_label, item.occupation.id))
                if link.occupation.lifecycle_status == "ACTIVE"
            ],
        }

    @staticmethod
    def _occupation_summary(row: CatalogOccupation) -> dict:
        return {"occupation_key": row.occupation_key, "label": row.preferred_label, "category_key": row.category_key, "source_key": row.source_key, "source_version": row.source_version}

    @staticmethod
    def _skill_summary(row: CatalogSkill) -> dict:
        return {"skill_key": row.skill_key, "label": row.preferred_label, "skill_type": row.skill_type, "source_key": row.source_key, "source_version": row.source_version}
