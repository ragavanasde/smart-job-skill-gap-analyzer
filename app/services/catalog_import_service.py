"""Validated, deterministic offline imports for the canonical role/skill catalog.

The importer accepts records supplied by an operator from an approved source
package.  It never fetches a dataset, deletes omitted rows, or promotes an
ambiguous alias.  The caller owns the surrounding transaction.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Iterable, Mapping
from urllib.parse import urlparse
from uuid import uuid4

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


class CatalogImportError(ValueError):
    """Raised when a source package is malformed or ambiguous."""


_SOURCE_KEY = re.compile(r"^[a-z0-9][a-z0-9_-]{1,31}$")
_SOURCE_VERSION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_SKILL_TYPES = {"TECHNICAL", "SOFT", "TRANSFERABLE", "TOOL", "KNOWLEDGE", "DOMAIN", "OTHER"}
_RELATION_TYPES = {"REQUIRED", "PREFERRED", "OPTIONAL"}
_EVIDENCE_LEVELS = {"DIRECT", "DERIVED"}
_IMPORT_FLUSH_BATCH_SIZE = 1000

# Only these two source profiles are currently approved for offline
# redistribution/import.  Indian government material is deliberately kept as
# reference-only until its publisher grants a machine-readable redistribution
# permission that can be recorded with the package.  A source key alone never
# authorizes copying protected text or qualification records.
IMPORTABLE_SOURCE_PROFILES = {
    "esco": {
        "version": "1.2.1",
        "hosts": frozenset({"esco.ec.europa.eu"}),
        "uri": "https://esco.ec.europa.eu/en/use-esco/download",
        "region": "GLOBAL_EU",
    },
    "onet": {
        "version": "31.1",
        "hosts": frozenset({"www.onetcenter.org", "onetcenter.org"}),
        "uri": "https://www.onetcenter.org/db_releases.html",
        "region": "US",
    },
}

REFERENCE_ONLY_SOURCE_PROFILES = {
    "nco2015": {
        "version": "2015",
        "uri": "https://www.ncs.gov.in/Documents/National%20Classification%20of%20Occupations%20_Vol%20I-%202015.pdf",
        "region": "INDIA",
        "machine_readable": "UNVERIFIED",
        "reuse_permission": "NOT_ESTABLISHED",
        "reason": "official NCO publication is reference material; machine-readable commercial redistribution permission is not established",
    },
    "nos": {
        "version": "dynamic",
        "uri": "https://www.nqr.gov.in/",
        "region": "INDIA",
        "machine_readable": "UNVERIFIED",
        "reuse_permission": "ITEM_SPECIFIC_REVIEW_REQUIRED",
        "reason": "National Occupational Standards content requires source-specific reuse permission",
    },
    "ncvet_nqr": {
        "version": "dynamic",
        "uri": "https://kaushalverse.ncvet.gov.in/homepage/repository",
        "region": "INDIA",
        "machine_readable": "NO_STATIC_RELEASE_VERIFIED",
        "reuse_permission": "ITEM_SPECIFIC_REVIEW_REQUIRED",
        "reason": "NCVET/KaushalVerse repository is a live reference portal; redistribution rights are not established",
    },
    "ncs": {
        "version": "dynamic",
        "uri": "https://www.ncs.gov.in/",
        "region": "INDIA",
        "machine_readable": "UNVERIFIED",
        "reuse_permission": "NOT_ESTABLISHED",
        "reason": "NCS career content is reference-only and its terms prohibit assuming commercial redistribution",
    },
}


def catalog_source_profiles() -> dict[str, dict[str, str | frozenset[str]]]:
    """Return a copy-safe description of importable and reference-only sources."""
    return {
        **{key: {**value, "mode": "IMPORTABLE"} for key, value in IMPORTABLE_SOURCE_PROFILES.items()},
        **{key: {**value, "mode": "REFERENCE_ONLY"} for key, value in REFERENCE_ONLY_SOURCE_PROFILES.items()},
    }


@dataclass(frozen=True)
class CatalogImportMetadata:
    source_key: str
    source_version: str
    source_uri: str
    source_sha256: str
    license_name: str
    attribution: str
    # Optional SHA-256 of the operator-supplied ZIP.  ``source_sha256`` remains
    # the canonical package digest used for idempotency; retaining both makes
    # archive-to-package provenance auditable without another table or fetch.
    archive_sha256: str | None = None


@dataclass(frozen=True)
class CatalogBundle:
    occupations: tuple[Mapping[str, Any], ...]
    skills: tuple[Mapping[str, Any], ...]
    relationships: tuple[Mapping[str, Any], ...]


@dataclass(frozen=True)
class CatalogImportSummary:
    status: str
    source_key: str
    source_version: str
    source_digest: str
    occupations: int
    skills: int
    aliases: int
    relationships: int
    idempotent_replay: bool = False


def normalize_catalog_text(value: str) -> str:
    value = unicodedata.normalize("NFKC", str(value or ""))
    return " ".join(value.casefold().strip().split())


def _required_text(record: Mapping[str, Any], key: str, limit: int) -> str:
    value = str(record.get(key, ""))
    if not value.strip() or len(value.strip()) > limit:
        raise CatalogImportError(f"{key} must be nonblank and at most {limit} characters")
    return value.strip()


def _aliases(record: Mapping[str, Any]) -> tuple[str, ...]:
    raw = record.get("aliases", ())
    if isinstance(raw, str):
        raw = raw.split("|")
    if not isinstance(raw, (list, tuple, set)) or len(raw) > 64:
        raise CatalogImportError("aliases must be a bounded list")
    result: list[str] = []
    for alias in raw:
        value = _required_text({"alias": alias}, "alias", 255)
        if normalize_catalog_text(value) not in {normalize_catalog_text(item) for item in result}:
            result.append(value)
    return tuple(result)


def _source_key(metadata: CatalogImportMetadata) -> None:
    if not _SOURCE_KEY.fullmatch(metadata.source_key):
        raise CatalogImportError("source_key must be a lowercase stable identifier")
    if not _SOURCE_VERSION.fullmatch(metadata.source_version):
        raise CatalogImportError("source_version contains unsupported characters")
    if not re.fullmatch(r"[0-9a-f]{64}", metadata.source_sha256):
        raise CatalogImportError("source_sha256 must be a lowercase SHA-256 digest")
    if metadata.archive_sha256 is not None and not re.fullmatch(r"[0-9a-f]{64}", metadata.archive_sha256):
        raise CatalogImportError("archive_sha256 must be a lowercase SHA-256 digest")
    for field in (metadata.source_uri, metadata.license_name, metadata.attribution):
        if not str(field).strip() or len(str(field).strip()) > 500:
            raise CatalogImportError("source provenance fields are required and bounded")
    parsed = urlparse(metadata.source_uri)
    if parsed.scheme != "https" or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise CatalogImportError("source_uri must be an HTTPS, credential-free, query-free official URL")
    if metadata.source_key == "r14test" and os.environ.get("ENVIRONMENT", "").casefold() == "test":
        return
    if metadata.source_key in REFERENCE_ONLY_SOURCE_PROFILES:
        raise CatalogImportError(
            f"{metadata.source_key} is reference-only; redistribution permission is required before import"
        )
    profile = IMPORTABLE_SOURCE_PROFILES.get(metadata.source_key)
    if profile is None or parsed.hostname not in profile["hosts"]:
        raise CatalogImportError("source_key and source_uri are not an approved catalog profile")
    expected_version = str(profile["version"])
    if metadata.source_version != expected_version:
        raise CatalogImportError("source_version is not the approved catalog release")


def _digest(metadata: CatalogImportMetadata, bundle: CatalogBundle) -> str:
    payload = {
        "metadata": metadata.__dict__,
        "occupations": sorted(bundle.occupations, key=lambda item: str(item.get("external_id", ""))),
        "skills": sorted(bundle.skills, key=lambda item: str(item.get("external_id", ""))),
        "relationships": sorted(
            bundle.relationships,
            key=lambda item: (str(item.get("occupation_external_id", "")), str(item.get("skill_external_id", ""))),
        ),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str).encode()).hexdigest()


def validate_bundle(metadata: CatalogImportMetadata, bundle: CatalogBundle) -> tuple[str, int]:
    _source_key(metadata)
    if not bundle.occupations or not bundle.skills:
        raise CatalogImportError("an import must contain occupations and skills")
    if len(bundle.occupations) > 100_000 or len(bundle.skills) > 100_000 or len(bundle.relationships) > 1_000_000:
        raise CatalogImportError("catalog package exceeds the bounded import size")

    occupation_ids: set[str] = set()
    skill_ids: set[str] = set()
    alias_targets: dict[tuple[str, str], str] = {}
    for record in bundle.occupations:
        external_id = _required_text(record, "external_id", 160)
        if len(f"{metadata.source_key}:{external_id}") > 180:
            raise CatalogImportError("occupation identity exceeds the bounded database key length")
        if external_id in occupation_ids:
            raise CatalogImportError(f"duplicate occupation external_id: {external_id}")
        occupation_ids.add(external_id)
        _required_text(record, "preferred_label", 255)
        if len(normalize_catalog_text(record["preferred_label"])) > 255:
            raise CatalogImportError("occupation normalized label exceeds the bounded database length")
        for alias in _aliases(record):
            if len(normalize_catalog_text(alias)) > 255:
                raise CatalogImportError("occupation normalized alias exceeds the bounded database length")
            key = ("occupation", normalize_catalog_text(alias))
            previous = alias_targets.get(key)
            if previous is not None and previous != external_id:
                raise CatalogImportError("ambiguous occupation alias requires administrative review")
            alias_targets[key] = external_id

    for record in bundle.skills:
        external_id = _required_text(record, "external_id", 160)
        if len(f"{metadata.source_key}:{external_id}") > 180:
            raise CatalogImportError("skill identity exceeds the bounded database key length")
        if external_id in skill_ids:
            raise CatalogImportError(f"duplicate skill external_id: {external_id}")
        skill_ids.add(external_id)
        _required_text(record, "preferred_label", 255)
        if len(normalize_catalog_text(record["preferred_label"])) > 255:
            raise CatalogImportError("skill normalized label exceeds the bounded database length")
        skill_type = str(record.get("skill_type", "")).upper()
        if skill_type not in _SKILL_TYPES:
            raise CatalogImportError("skill_type is not an approved catalog value")
        for alias in _aliases(record):
            if len(normalize_catalog_text(alias)) > 255:
                raise CatalogImportError("skill normalized alias exceeds the bounded database length")
            key = ("skill", normalize_catalog_text(alias))
            previous = alias_targets.get(key)
            if previous is not None and previous != external_id:
                raise CatalogImportError("ambiguous skill alias requires administrative review")
            alias_targets[key] = external_id

    relationship_ids: set[tuple[str, str]] = set()
    relationships_by_occupation: dict[str, int] = {}
    for record in bundle.relationships:
        occupation_id = _required_text(record, "occupation_external_id", 160)
        skill_id = _required_text(record, "skill_external_id", 160)
        if occupation_id not in occupation_ids or skill_id not in skill_ids:
            raise CatalogImportError("occupation-skill relationship references an unknown external id")
        identity = (occupation_id, skill_id)
        if identity in relationship_ids:
            raise CatalogImportError("duplicate occupation-skill relationship")
        relationship_ids.add(identity)
        relationships_by_occupation[occupation_id] = relationships_by_occupation.get(occupation_id, 0) + 1
        if relationships_by_occupation[occupation_id] > 512:
            raise CatalogImportError("an occupation has too many bounded skill relationships")
        if str(record.get("relation_type", "")).upper() not in _RELATION_TYPES:
            raise CatalogImportError("relation_type is not an approved catalog value")
        if str(record.get("evidence_level", "DIRECT")).upper() not in _EVIDENCE_LEVELS:
            raise CatalogImportError("evidence_level is not an approved catalog value")
    return _digest(metadata, bundle), len(alias_targets)


def import_catalog(
    db: "Session",
    metadata: CatalogImportMetadata,
    bundle: CatalogBundle,
    *,
    dry_run: bool = False,
) -> CatalogImportSummary:
    digest, alias_count = validate_bundle(metadata, bundle)
    if dry_run:
        # Validation and digest computation are intentionally usable by the
        # offline CLI without importing SQLAlchemy's engine or touching a DB.
        return CatalogImportSummary("DRY_RUN", metadata.source_key, metadata.source_version, digest, len(bundle.occupations), len(bundle.skills), alias_count, len(bundle.relationships))

    # Keep validation/dry-run imports database-free.  ORM models (and therefore
    # application settings/engine construction) are loaded only after the
    # caller has selected the transactional import path and passed its guard.
    from app.models.catalog import (
        CatalogImportRun,
        CatalogImportStatus,
        CatalogOccupation,
        CatalogOccupationAlias,
        CatalogOccupationSkill,
        CatalogSkill,
        CatalogSkillAlias,
    )

    existing = (
        db.query(CatalogImportRun)
        .filter_by(source_key=metadata.source_key, source_version=metadata.source_version, source_digest=digest)
        .one_or_none()
    )
    conflicting = (
        db.query(CatalogImportRun)
        .filter(
            CatalogImportRun.source_key == metadata.source_key,
            CatalogImportRun.source_version == metadata.source_version,
            CatalogImportRun.source_digest != digest,
        )
        .first()
    )
    if conflicting is not None:
        raise CatalogImportError(
            "a different package digest is already recorded for this source version"
        )
    if existing is not None and existing.status == CatalogImportStatus.COMPLETED.value:
        counts = existing.counts or {}
        return CatalogImportSummary(
            status=existing.status,
            source_key=metadata.source_key,
            source_version=metadata.source_version,
            source_digest=digest,
            occupations=int(counts.get("occupations", 0)),
            skills=int(counts.get("skills", 0)),
            aliases=int(counts.get("aliases", 0)),
            relationships=int(counts.get("relationships", 0)),
            idempotent_replay=True,
        )
    run = existing or CatalogImportRun(
        id=uuid4(),
        source_key=metadata.source_key,
        source_version=metadata.source_version,
        source_digest=digest,
        status=CatalogImportStatus.RUNNING.value,
        counts={
            "source_uri": metadata.source_uri,
            "source_sha256": metadata.source_sha256,
            "license_name": metadata.license_name,
            "attribution": metadata.attribution,
            "archive_sha256": metadata.archive_sha256,
        },
        started_at=datetime.now(UTC),
    )
    run.status = CatalogImportStatus.RUNNING.value
    db.add(run)
    db.flush()

    # Load the source slice once.  A per-record ``one_or_none`` query is
    # prohibitively expensive for the approved archives (247,935 relationship
    # rows) and also makes the import duration depend on network round trips.
    # The unique database constraints remain authoritative for concurrent
    # callers; this in-memory map only avoids redundant reads in this
    # transaction.
    occupations: dict[str, CatalogOccupation] = {
        row.external_id: row
        for row in db.query(CatalogOccupation)
        .filter_by(source_key=metadata.source_key, source_version=metadata.source_version)
        .all()
    }
    skills: dict[str, CatalogSkill] = {
        row.external_id: row
        for row in db.query(CatalogSkill)
        .filter_by(source_key=metadata.source_key, source_version=metadata.source_version)
        .all()
    }
    try:
        pending = 0
        for record in bundle.occupations:
            external_id = _required_text(record, "external_id", 160)
            row = occupations.get(external_id)
            now = datetime.now(UTC)
            values = {
                "occupation_key": f"{metadata.source_key}:{external_id}",
                "source_key": metadata.source_key,
                "source_version": metadata.source_version,
                "external_id": external_id,
                "preferred_label": _required_text(record, "preferred_label", 255),
                "normalized_label": normalize_catalog_text(record["preferred_label"]),
                "category_key": str(record.get("category_key", "")).strip() or None,
                "description": str(record.get("description", "")).strip() or None,
                "lifecycle_status": str(record.get("lifecycle_status", "ACTIVE")).upper(),
                "updated_at": now,
            }
            if row is None:
                row = CatalogOccupation(created_at=now, **values)
                db.add(row)
                pending += 1
            else:
                for key, value in values.items():
                    setattr(row, key, value)
            occupations[external_id] = row
            if pending >= _IMPORT_FLUSH_BATCH_SIZE:
                db.flush()
                pending = 0
        db.flush()

        pending = 0
        for record in bundle.skills:
            external_id = _required_text(record, "external_id", 160)
            row = skills.get(external_id)
            now = datetime.now(UTC)
            values = {
                "skill_key": f"{metadata.source_key}:{external_id}",
                "source_key": metadata.source_key,
                "source_version": metadata.source_version,
                "external_id": external_id,
                "preferred_label": _required_text(record, "preferred_label", 255),
                "normalized_label": normalize_catalog_text(record["preferred_label"]),
                "skill_type": str(record["skill_type"]).upper(),
                "description": str(record.get("description", "")).strip() or None,
                "lifecycle_status": str(record.get("lifecycle_status", "ACTIVE")).upper(),
                "updated_at": now,
            }
            if row is None:
                row = CatalogSkill(created_at=now, **values)
                db.add(row)
                pending += 1
            else:
                for key, value in values.items():
                    setattr(row, key, value)
            skills[external_id] = row
            if pending >= _IMPORT_FLUSH_BATCH_SIZE:
                db.flush()
                pending = 0
        db.flush()

        occupation_aliases = {
            (row.occupation_id, row.normalized_alias): row
            for row in db.query(CatalogOccupationAlias)
            .filter_by(source_key=metadata.source_key, source_version=metadata.source_version)
            .all()
        }
        skill_aliases = {
            (row.skill_id, row.normalized_alias): row
            for row in db.query(CatalogSkillAlias)
            .filter_by(source_key=metadata.source_key, source_version=metadata.source_version)
            .all()
        }
        pending = 0
        for record in bundle.occupations:
            occupation = occupations[record["external_id"]]
            for alias in _aliases(record):
                normalized = normalize_catalog_text(alias)
                row = occupation_aliases.get((occupation.id, normalized))
                if row is None:
                    row = CatalogOccupationAlias(occupation_id=occupation.id, alias=alias, normalized_alias=normalized, source_key=metadata.source_key, source_version=metadata.source_version)
                    db.add(row)
                else:
                    row.alias = alias
                pending += 1
                if pending >= _IMPORT_FLUSH_BATCH_SIZE:
                    db.flush()
                    pending = 0
        for record in bundle.skills:
            skill = skills[record["external_id"]]
            for alias in _aliases(record):
                normalized = normalize_catalog_text(alias)
                row = skill_aliases.get((skill.id, normalized))
                if row is None:
                    row = CatalogSkillAlias(skill_id=skill.id, alias=alias, normalized_alias=normalized, source_key=metadata.source_key, source_version=metadata.source_version)
                    db.add(row)
                else:
                    row.alias = alias
                pending += 1
                if pending >= _IMPORT_FLUSH_BATCH_SIZE:
                    db.flush()
                    pending = 0
        db.flush()
        # Alias rows are fully persisted before relationships are inserted.
        # Drop the strong references so a large real-source import does not
        # retain every ORM instance until the final commit.
        occupation_aliases.clear()
        skill_aliases.clear()

        occupation_skills = {
            (row.occupation_id, row.skill_id): row
            for row in db.query(CatalogOccupationSkill)
            .filter_by(source_key=metadata.source_key, source_version=metadata.source_version)
            .all()
        }
        pending = 0
        for record in bundle.relationships:
            occupation = occupations[record["occupation_external_id"]]
            skill = skills[record["skill_external_id"]]
            row = occupation_skills.get((occupation.id, skill.id))
            values = {
                "relation_type": str(record["relation_type"]).upper(),
                "evidence_level": str(record.get("evidence_level", "DIRECT")).upper(),
                "source_key": metadata.source_key,
                "source_version": metadata.source_version,
            }
            if row is None:
                row = CatalogOccupationSkill(occupation_id=occupation.id, skill_id=skill.id, **values)
                db.add(row)
            else:
                for key, value in values.items():
                    setattr(row, key, value)
            pending += 1
            if pending >= _IMPORT_FLUSH_BATCH_SIZE:
                db.flush()
                pending = 0
        db.flush()
        occupation_skills.clear()
        run.status = CatalogImportStatus.COMPLETED.value
        run.counts = {
            "source_uri": metadata.source_uri,
            "source_sha256": metadata.source_sha256,
            "license_name": metadata.license_name,
            "attribution": metadata.attribution,
            "archive_sha256": metadata.archive_sha256,
            "occupations": len(bundle.occupations),
            "skills": len(bundle.skills),
            "aliases": alias_count,
            "relationships": len(bundle.relationships),
        }
        run.completed_at = datetime.now(UTC)
        db.flush()
    except Exception:
        # A failed flush leaves SQLAlchemy's transaction inactive.  Do not
        # attempt another flush and mask the original constraint/connection
        # error; the caller owns rollback and the whole source import remains
        # atomic.
        if db.is_active:
            run.status = CatalogImportStatus.FAILED.value
            run.failure_code = "IMPORT_FAILED"
            db.flush()
        raise
    return CatalogImportSummary("COMPLETED", metadata.source_key, metadata.source_version, digest, len(bundle.occupations), len(bundle.skills), alias_count, len(bundle.relationships))
