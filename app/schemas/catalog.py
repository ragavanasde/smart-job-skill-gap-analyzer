from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class CatalogSkillSummary(BaseModel):
    skill_key: str
    label: str
    skill_type: Literal["TECHNICAL", "SOFT", "TRANSFERABLE", "TOOL", "KNOWLEDGE", "DOMAIN", "OTHER"]
    source_key: str
    source_version: str


class CatalogOccupationSummary(BaseModel):
    occupation_key: str
    label: str
    category_key: str | None = None
    source_key: str
    source_version: str


class CatalogPage(BaseModel):
    items: list[CatalogOccupationSummary | CatalogSkillSummary]
    total: int
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)


class CatalogOccupationSkillLink(BaseModel):
    skill_key: str
    label: str
    relation_type: Literal["REQUIRED", "PREFERRED", "OPTIONAL"]
    evidence_level: Literal["DIRECT", "DERIVED"]


class CatalogSkillOccupationLink(BaseModel):
    occupation_key: str
    label: str
    relation_type: Literal["REQUIRED", "PREFERRED", "OPTIONAL"]
    evidence_level: Literal["DIRECT", "DERIVED"]


class CatalogOccupationDetail(CatalogOccupationSummary):
    description: str | None = None
    aliases: list[str] = Field(default_factory=list)
    skills: list[CatalogOccupationSkillLink] = Field(default_factory=list)


class CatalogSkillDetail(CatalogSkillSummary):
    description: str | None = None
    aliases: list[str] = Field(default_factory=list)
    occupations: list[CatalogSkillOccupationLink] = Field(default_factory=list)
