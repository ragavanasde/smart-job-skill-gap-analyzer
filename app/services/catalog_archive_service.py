"""Deterministic, offline adapters for approved role/skill ZIP archives.

This module only reads an operator-supplied archive.  It does not fetch data,
open a database, infer cross-source mappings or merge records by label.  ESCO
and O*NET identifiers remain distinct in the canonical package; any future
crosswalk must be a separately reviewed package.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping

from app.services.catalog_import_service import CatalogBundle, normalize_catalog_text


class CatalogArchiveError(ValueError):
    """Raised when an archive is unsafe or does not match its source schema."""


@dataclass(frozen=True)
class CatalogArchiveInspection:
    source_key: str
    archive_sha256: str
    entries: tuple[str, ...]
    total_uncompressed_bytes: int
    license_entries: tuple[str, ...]
    detected_data_entries: tuple[str, ...]


@dataclass(frozen=True)
class CatalogArchiveConversion:
    source_key: str
    archive_sha256: str
    bundle: CatalogBundle
    inspection: CatalogArchiveInspection
    dropped_ambiguous_aliases: int = 0


_MAX_ENTRIES = 20_000
_MAX_UNCOMPRESSED_BYTES = 2_000_000_000
_SAFE_MEMBER = re.compile(r"^[^/\\][^/\\]*(?:/[^/\\][^/\\]*)*$")


def _safe_member(name: str) -> bool:
    return bool(
        name
        and not name.startswith(("/", "\\"))
        and ".." not in name.replace("\\", "/").split("/")
        and _SAFE_MEMBER.fullmatch(name.replace("\\", "/"))
    )


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _open_archive(path: Path) -> tuple[zipfile.ZipFile, str]:
    if not path.is_file():
        raise CatalogArchiveError("catalog archive path is not a regular file")
    archive_digest = _sha256(path)
    try:
        archive = zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile) as exc:
        raise CatalogArchiveError("catalog archive is not a valid ZIP") from exc
    infos = archive.infolist()
    if len(infos) > _MAX_ENTRIES:
        archive.close()
        raise CatalogArchiveError("catalog archive contains too many entries")
    total = 0
    for info in infos:
        if info.is_dir():
            continue
        if not _safe_member(info.filename):
            archive.close()
            raise CatalogArchiveError("catalog archive contains an unsafe member path")
        if info.file_size < 0:
            archive.close()
            raise CatalogArchiveError("catalog archive contains an invalid member size")
        total += info.file_size
        if total > _MAX_UNCOMPRESSED_BYTES:
            archive.close()
            raise CatalogArchiveError("catalog archive exceeds the bounded unpacked size")
    return archive, archive_digest


def _entry_names(archive: zipfile.ZipFile) -> tuple[str, ...]:
    return tuple(sorted(info.filename for info in archive.infolist() if not info.is_dir()))


def _find_entry(names: Iterable[str], *candidates: str, contains: tuple[str, ...] = ()) -> str:
    normalized = {name.casefold().replace("\\", "/"): name for name in names}
    for candidate in candidates:
        match = normalized.get(candidate.casefold())
        if match:
            return match
    candidate_basenames = {candidate.casefold().replace("\\", "/").rsplit("/", 1)[-1] for candidate in candidates}
    for name in names:
        if name.casefold().replace("\\", "/").rsplit("/", 1)[-1] in candidate_basenames:
            return name
    for name in names:
        lowered = name.casefold().replace("\\", "/")
        basename = lowered.rsplit("/", 1)[-1]
        if all(token.casefold() in basename for token in contains):
            return name
    raise CatalogArchiveError(f"required catalog archive member is missing: {candidates or contains}")


def _read_member(archive: zipfile.ZipFile, name: str) -> str:
    try:
        data = archive.read(name)
        return data.decode("utf-8-sig")
    except (KeyError, UnicodeDecodeError, zipfile.BadZipFile) as exc:
        raise CatalogArchiveError(f"catalog archive member is not valid UTF-8: {name}") from exc


def _read_csv(archive: zipfile.ZipFile, name: str, *, delimiter: str | None = None) -> list[dict[str, str]]:
    text = _read_member(archive, name)
    if delimiter is None:
        sample = text[:4096]
        try:
            delimiter = csv.Sniffer().sniff(sample, delimiters=",\t;").delimiter
        except csv.Error:
            delimiter = ","
    rows = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    if not rows.fieldnames:
        raise CatalogArchiveError(f"catalog archive member has no header: {name}")
    normalized_names = {str(field).strip().casefold(): field for field in rows.fieldnames if field is not None}
    result: list[dict[str, str]] = []
    for raw in rows:
        result.append({key: str(raw.get(field, "") or "").strip() for key, field in normalized_names.items()})
    return result


def _column(row: Mapping[str, str], *names: str, required: bool = True) -> str:
    for name in names:
        value = row.get(name.casefold(), "")
        if value:
            return value
    if required:
        raise CatalogArchiveError(f"catalog archive schema is missing a required field: {names[0]}")
    return ""


def _aliases(value: str) -> list[str]:
    if not value:
        return []
    values = re.split(r"[|;\n\r]+", value)
    result: list[str] = []
    seen: set[str] = set()
    for item in values:
        label = " ".join(item.split()).strip()
        key = normalize_catalog_text(label)
        if label and key not in seen:
            seen.add(key)
            result.append(label)
    return result[:64]


def _deduplicate_source_rows(rows: list[dict[str, str]], identifier: str, source_name: str) -> list[dict[str, str]]:
    """Collapse repeated source records only when identity and content agree.

    ESCO releases can retain two identical concept rows with different
    ``modifiedDate`` values.  We select the lexicographically latest ISO date;
    any other same-identifier disagreement is rejected rather than merged by
    label or silently discarded.
    """
    grouped: dict[str, list[dict[str, str]]] = {}
    for row in rows:
        external_id = _column(row, identifier)
        grouped.setdefault(external_id, []).append(row)
    result: list[dict[str, str]] = []
    for external_id in sorted(grouped):
        candidates = grouped[external_id]
        comparable = [
            {key: value for key, value in row.items() if key != "modifieddate"}
            for row in candidates
        ]
        if any(candidate != comparable[0] for candidate in comparable[1:]):
            raise CatalogArchiveError(f"conflicting duplicate {source_name} identifier: {external_id}")
        result.append(max(candidates, key=lambda row: row.get("modifieddate", "")))
    return result


def _drop_ambiguous_aliases(records: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    targets: dict[str, set[str]] = {}
    for record in records:
        external_id = str(record["external_id"])
        for alias in record.get("aliases", ()):
            targets.setdefault(normalize_catalog_text(alias), set()).add(external_id)
    ambiguous = {alias for alias, owners in targets.items() if len(owners) > 1}
    if not ambiguous:
        return records, 0
    dropped = 0
    cleaned: list[dict[str, Any]] = []
    for record in records:
        aliases = list(record.get("aliases", ()))
        kept = [alias for alias in aliases if normalize_catalog_text(alias) not in ambiguous]
        dropped += len(aliases) - len(kept)
        cleaned.append({**record, "aliases": kept})
    return cleaned, dropped


def _bundle_from_esco(archive: zipfile.ZipFile, names: tuple[str, ...]) -> CatalogBundle:
    occupations_name = _find_entry(names, "occupations_en.csv", contains=("occupations", "en"))
    skills_name = _find_entry(names, "skills_en.csv", contains=("skills", "en"))
    relation_name = _find_entry(
        names,
        "occupationSkillRelations_en.csv",
        contains=("occupationskillrelations", "en"),
    )
    occupation_rows = _deduplicate_source_rows(_read_csv(archive, occupations_name), "concepturi", "ESCO occupation")
    skill_rows = _deduplicate_source_rows(_read_csv(archive, skills_name), "concepturi", "ESCO skill")
    relation_rows = _read_csv(archive, relation_name)
    occupations: list[dict[str, Any]] = []
    skills: list[dict[str, Any]] = []
    occupation_ids: set[str] = set()
    skill_ids: set[str] = set()
    for row in occupation_rows:
        external_id = _column(row, "concepturi", "uri", "concept uri")
        label = _column(row, "preferredlabel", "preferred label")
        if external_id in occupation_ids:
            raise CatalogArchiveError(f"duplicate ESCO occupation identifier: {external_id}")
        occupation_ids.add(external_id)
        occupations.append({
            "external_id": external_id,
            "preferred_label": label,
            "category_key": _column(row, "code", required=False) or None,
            "description": _column(row, "description", required=False) or None,
            "aliases": _aliases(_column(row, "altlabels", "alternative labels", required=False)),
        })
    for row in skill_rows:
        external_id = _column(row, "concepturi", "uri", "concept uri")
        label = _column(row, "preferredlabel", "preferred label")
        if external_id in skill_ids:
            raise CatalogArchiveError(f"duplicate ESCO skill identifier: {external_id}")
        skill_ids.add(external_id)
        skills.append({
            "external_id": external_id,
            "preferred_label": label,
            "skill_type": "TECHNICAL",
            "description": _column(row, "description", required=False) or None,
            "aliases": _aliases(_column(row, "altlabels", "alternative labels", required=False)),
        })
    relationships: list[dict[str, str]] = []
    for row in relation_rows:
        occupation_id = _column(row, "occupationuri", "occupation uri")
        skill_id = _column(row, "skilluri", "skill uri")
        if occupation_id not in occupation_ids or skill_id not in skill_ids:
            raise CatalogArchiveError("ESCO relationship references an unknown identifier")
        relation = normalize_catalog_text(_column(row, "relationtype", "relation type", required=False))
        relation_type = "REQUIRED" if relation in {"required", "essential"} else "PREFERRED" if relation == "preferred" else "OPTIONAL"
        relationships.append({
            "occupation_external_id": occupation_id,
            "skill_external_id": skill_id,
            "relation_type": relation_type,
            "evidence_level": "DIRECT",
        })
    return CatalogBundle(tuple(occupations), tuple(skills), tuple(relationships))


def _bundle_from_onet(archive: zipfile.ZipFile, names: tuple[str, ...]) -> CatalogBundle:
    occupation_name = _find_entry(names, "occupation_data.csv", contains=("occupation", "data"))
    alternate_name = _find_entry(
        names,
        "job_titles.csv",
        "alternate_titles.txt",
        "Alternate Titles.txt",
        contains=("job", "title"),
    )
    occupation_rows = _read_csv(archive, occupation_name)
    alternate_rows = _read_csv(archive, alternate_name)
    occupations: list[dict[str, Any]] = []
    occupation_ids: set[str] = set()
    aliases_by_occupation: dict[str, list[str]] = {}
    for row in alternate_rows:
        code = _column(row, "o*net-soc code", "onet-soc code")
        aliases_by_occupation.setdefault(code, []).extend(
            value for value in (
                _column(row, "job title", required=False),
                _column(row, "short title", required=False),
                _column(row, "alternate title", "alternate_title", required=False),
            ) if value
        )
    for row in occupation_rows:
        code = _column(row, "o*net-soc code", "onet-soc code")
        label = _column(row, "title")
        if code in occupation_ids:
            raise CatalogArchiveError(f"duplicate O*NET occupation identifier: {code}")
        occupation_ids.add(code)
        occupations.append({
            "external_id": code,
            "preferred_label": label,
            "description": _column(row, "description", required=False) or None,
            "aliases": _aliases("\n".join(aliases_by_occupation.get(code, []))),
        })

    skill_rows_by_type: tuple[tuple[str, str], ...] = (
        ("software_skills.csv", "TOOL"),
        ("essential_skills.csv", "TRANSFERABLE"),
        ("transferable_skills.csv", "TRANSFERABLE"),
        ("knowledge.csv", "KNOWLEDGE"),
        ("abilities.csv", "TRANSFERABLE"),
    )
    skills_by_id: dict[str, dict[str, Any]] = {}
    relationships: set[tuple[str, str]] = set()
    for filename, skill_type in skill_rows_by_type:
        try:
            entry = _find_entry(
                names,
                filename,
                "Skills.txt" if filename == "software_skills.csv" else filename,
                contains=(filename.rsplit(".", 1)[0].casefold(),)
                if filename != "software_skills.csv"
                else ("skill",),
            )
        except CatalogArchiveError:
            continue
        for row in _read_csv(archive, entry):
            occupation_id = _column(row, "o*net-soc code", "onet-soc code")
            element_id = _column(row, "element id", "element_id")
            label = _column(row, "element name", "element_name")
            if occupation_id not in occupation_ids:
                continue
            external_id = f"{skill_type.casefold()}:{element_id}"
            skills_by_id.setdefault(external_id, {
                "external_id": external_id,
                "preferred_label": label,
                "skill_type": skill_type,
                "aliases": [],
            })
            relationships.add((occupation_id, external_id))
    education: dict[str, list[str]] = {}
    try:
        education_name = _find_entry(names, "education.csv", contains=("education",))
        for row in _read_csv(archive, education_name):
            occupation_id = _column(row, "o*net-soc code", "onet-soc code")
            if occupation_id in occupation_ids:
                label = _column(row, "element name", "element_name", required=False)
                category = _column(row, "category", required=False)
                if label or category:
                    education.setdefault(occupation_id, []).append(" — ".join(item for item in (label, category) if item))
    except CatalogArchiveError:
        pass
    tasks: dict[str, list[str]] = {}
    try:
        task_name = _find_entry(names, "task_statements.csv", contains=("task", "statement"))
        for row in _read_csv(archive, task_name):
            occupation_id = _column(row, "o*net-soc code", "onet-soc code")
            task = _column(row, "task", required=False)
            if occupation_id in occupation_ids and task:
                tasks.setdefault(occupation_id, []).append(task)
    except CatalogArchiveError:
        pass
    emerging: dict[str, list[str]] = {}
    try:
        emerging_name = _find_entry(names, "emerging_tasks.csv", contains=("emerging", "task"))
        for row in _read_csv(archive, emerging_name):
            occupation_id = _column(row, "o*net-soc code", "onet-soc code")
            task = _column(row, "task", required=False)
            if occupation_id in occupation_ids and task:
                emerging.setdefault(occupation_id, []).append(task)
    except CatalogArchiveError:
        pass
    related: dict[str, list[str]] = {}
    try:
        related_name = _find_entry(names, "related_occupations.csv", contains=("related", "occupation"))
        for row in _read_csv(archive, related_name):
            occupation_id = _column(row, "o*net-soc code", "onet-soc code")
            title = _column(row, "related title", required=False)
            code = _column(row, "related o*net-soc code", "related onet-soc code", required=False)
            if occupation_id in occupation_ids and (title or code):
                related.setdefault(occupation_id, []).append(" — ".join(item for item in (title, code) if item))
    except CatalogArchiveError:
        pass
    for occupation in occupations:
        occupation_id = occupation["external_id"]
        sections = [occupation.get("description") or ""]
        for heading, values in (
            ("Education indicators", education.get(occupation_id, [])),
            ("Occupational tasks", tasks.get(occupation_id, [])),
            ("Emerging tasks", emerging.get(occupation_id, [])),
            ("Related occupations", related.get(occupation_id, [])),
        ):
            unique_values = sorted({" ".join(value.split()) for value in values if value})[:16]
            if unique_values:
                sections.append(f"{heading}: " + "; ".join(unique_values))
        occupation["description"] = "\n".join(section for section in sections if section)[:12000] or None
    if not skills_by_id or not relationships:
        raise CatalogArchiveError("O*NET archive has no supported occupation-skill rows")
    return CatalogBundle(
        tuple(occupations),
        tuple(skills_by_id.values()),
        tuple({
            "occupation_external_id": occupation_id,
            "skill_external_id": skill_id,
            # O*NET reports association but not a universal required/preferred
            # classification in these files; OPTIONAL is conservative.
            "relation_type": "OPTIONAL",
            "evidence_level": "DIRECT",
        } for occupation_id, skill_id in sorted(relationships)),
    )


def inspect_catalog_archive(path: str | Path, source_key: str) -> CatalogArchiveInspection:
    archive, archive_digest = _open_archive(Path(path))
    try:
        names = _entry_names(archive)
        lowered = [name.casefold() for name in names]
        license_entries = tuple(
            name
            for name, lower in zip(names, lowered)
            if any(
                token in re.sub(r"[\s_-]+", "", lower.rsplit("/", 1)[-1])
                for token in ("license", "licence", "readme", "terms", "copyright")
            )
        )
        detected = tuple(
            name for name in names
            if name.casefold().endswith((".csv", ".txt"))
            and any(token in name.casefold() for token in ("occupation", "skill", "knowledge", "ability", "alternate", "relation"))
        )
        total = sum(info.file_size for info in archive.infolist())
        return CatalogArchiveInspection(source_key, archive_digest, names, total, license_entries, detected)
    finally:
        archive.close()


def convert_catalog_archive(path: str | Path, source_key: str) -> CatalogArchiveConversion:
    if source_key not in {"esco", "onet"}:
        raise CatalogArchiveError("only approved ESCO and O*NET archives can be converted")
    archive, archive_digest = _open_archive(Path(path))
    try:
        names = _entry_names(archive)
        bundle = _bundle_from_esco(archive, names) if source_key == "esco" else _bundle_from_onet(archive, names)
        occupations, dropped_occupation_aliases = _drop_ambiguous_aliases(list(bundle.occupations))
        skills, dropped_skill_aliases = _drop_ambiguous_aliases(list(bundle.skills))
        bundle = CatalogBundle(tuple(occupations), tuple(skills), bundle.relationships)
        inspection = inspect_catalog_archive(path, source_key)
        return CatalogArchiveConversion(
            source_key,
            archive_digest,
            bundle,
            inspection,
            dropped_occupation_aliases + dropped_skill_aliases,
        )
    finally:
        archive.close()


def bundle_json(bundle: CatalogBundle) -> bytes:
    payload = {
        "occupations": sorted(bundle.occupations, key=lambda row: str(row.get("external_id", ""))),
        "skills": sorted(bundle.skills, key=lambda row: str(row.get("external_id", ""))),
        "relationships": sorted(
            bundle.relationships,
            key=lambda row: (str(row.get("occupation_external_id", "")), str(row.get("skill_external_id", ""))),
        ),
    }
    return (json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
