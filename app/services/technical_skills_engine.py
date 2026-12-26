"""Cached, lightweight recognition of technical skills."""
import json
import re
import unicodedata
from html import unescape
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.orm import Session
from sqlalchemy import inspect

from app.models.unknown_skill import UnknownSkill
from app.models.catalog import CatalogSkill, CatalogSkillAlias

AUTO_APPROVE_THRESHOLD = 10



class TechnicalSkillsEngine:
    def __init__(self) -> None:
        self._aliases: dict[str, str] = {}
        self._pattern: re.Pattern[str] | None = None
        path = Path(__file__).resolve().parents[1] / "data" / "technical_skills.json"
        with path.open(encoding="utf-8") as file:
            for canonical, aliases in json.load(file).items():
                self.add_skill(canonical, aliases, rebuild=False)
        self._rebuild()

    @staticmethod
    def normalize(value: str) -> str:
        value = unicodedata.normalize("NFKC", unescape(value or "")).casefold().strip()
        # Job boards use harmless punctuation variants for the same skill.
        value = re.sub(r"\s*([/.-])\s*", r"\1", value)
        return re.sub(r"\s+", " ", value)

    def canonicalize(self, value: str) -> str:
        """Return the taxonomy's canonical spelling for a skill or alias."""
        normalized = self.normalize(value or "")
        return self._aliases.get(normalized, " ".join((value or "").strip().split()))

    def _rebuild(self) -> None:
        alternatives = "|".join(re.escape(value) for value in sorted(self._aliases, key=len, reverse=True))
        self._pattern = re.compile(rf"(?<![\w+#.])(?:{alternatives})(?![\w+#.])", re.IGNORECASE) if alternatives else None

    def add_skill(self, canonical: str, aliases: list[str] | None = None, rebuild: bool = True) -> None:
        canonical = canonical.strip()
        self._aliases[self.normalize(canonical)] = canonical
        for alias in aliases or []:
            self._aliases[self.normalize(alias)] = canonical
        if rebuild:
            self._rebuild()

    def load_approved_skills(self, db: Session) -> None:
        approved_skills = (
            db.query(UnknownSkill)
            .filter(
                UnknownSkill.status.in_(
                    ["approved", "auto_approved"]
                )
            )
            .all()
        )

        for skill in approved_skills:
            self.add_skill(skill.skill_name)

        # Migration 22 is additive.  Older schemas continue to use the
        # existing review queue, while current schemas also recognize only
        # active, source-imported catalog identities and aliases.
        bind = db.get_bind()
        if bind is not None and "catalog_skills" in inspect(bind).get_table_names():
            for skill in db.query(CatalogSkill).filter(CatalogSkill.lifecycle_status == "ACTIVE").all():
                self.add_skill(skill.preferred_label)
            for alias in db.query(CatalogSkillAlias).all():
                skill = db.get(CatalogSkill, alias.skill_id)
                if skill is not None and skill.lifecycle_status == "ACTIVE":
                    self.add_skill(skill.preferred_label, [alias.alias])



    def extract(self, text: str, db: Session | None = None, source: str | None = None) -> list[str]:
        # Greenhouse supplies HTML.  Preserve block boundaries so skills in
        # list items and separate paragraphs are all visible to the matcher.
        clean = unescape(text or "")
        clean = re.sub(r"(?is)<(?:br|/p|/li|/div|/h[1-6])\b[^>]*>", "\n", clean)
        clean = re.sub(r"(?is)<[^>]+>", " ", clean)
        clean = re.sub(r"[\t\r\f\v]+", " ", clean)
        if db is not None:
            self.load_approved_skills(db)

        result = (
            {
                self._aliases[self.normalize(match.group())]
                for match in self._pattern.finditer(clean)
            }
            if self._pattern
            else set()
        )
        unknowns = self._unknown_candidates(clean)
        if db is not None and source in {"resume", "job"}:
            self._record_unknowns(unknowns, source, db)
        # Pending candidates deliberately do not affect matching.  They must
        # be approved (or meet the conservative threshold) before they become
        # part of the canonical catalog.
        return sorted(result, key=str.casefold)

    def _unknown_candidates(self, text: str) -> dict[str, str]:
        candidates: dict[str, str] = {}
        for match in re.finditer(r"(?:technical\s+)?(?:skills?|technologies|tools|frameworks?|languages?)\s*[:\-]\s*([^\n]{1,300})", text, re.IGNORECASE):
            for item in re.split(r"[,;|\u2022]", match.group(1)):
                name = re.sub(r"\s+", " ", item).strip(" .:-()[]")
                key = self.normalize(name)
                # A labelled skill list is useful evidence, but retain only
                # token-shaped candidates.  This avoids promoting sentences,
                # company names and ordinary prose into skills.
                if (
                    2 <= len(name) <= 60
                    and key not in self._aliases
                    and re.fullmatch(r"[A-Za-z][A-Za-z0-9+#. -]*", name)
                    and len(name.split()) <= 4
                    and (re.search(r"[+#.]|\d", name) or re.search(r"[A-Z]{2,}", name) or re.search(r"(?:db|sql|api|cloud|script|flow|spark)$", name, re.IGNORECASE))
                ):
                    candidates[key] = name
        return candidates

    def _record_unknowns(self, candidates: dict[str, str], source: str, db: Session) -> None:
        if not candidates:
            return

        now = datetime.now(UTC)
        existing = {
            item.normalized_name: item
            for item in db.query(UnknownSkill).filter(UnknownSkill.normalized_name.in_(candidates)).all()
        }
        existing.update({
            item.normalized_name: item
            for item in db.new
            if isinstance(item, UnknownSkill) and item.normalized_name in candidates
        })
        for key, name in candidates.items():
            skill = existing.get(key)

            if skill:
                skill.frequency += 1
                skill.last_seen = now

                if source not in skill.source.split(","):
                    skill.source = f"{skill.source},{source}"

                if (
                        skill.status == "pending"
                        and skill.frequency >= AUTO_APPROVE_THRESHOLD
                ):
                    skill.status = "auto_approved"
                    skill.auto_approved = True
                    skill.approved_at = now

                    # Add immediately to in-memory dictionary
                    self.add_skill(skill.skill_name)

            else:
                skill = UnknownSkill(
                    skill_name=name,
                    normalized_name=key,
                    source=source,
                    status="pending",
                    frequency=1,
                    auto_approved=False,
                    first_seen=now,
                    last_seen=now,
                )



                db.add(skill)
                existing[key] = skill

skills_engine = TechnicalSkillsEngine()
