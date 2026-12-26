from __future__ import annotations

import json
import hashlib
import os
from pathlib import Path
import zipfile
import subprocess
import sys

import pytest

from app.services.catalog_archive_service import CatalogArchiveError, bundle_json, convert_catalog_archive
from app.services.catalog_import_service import (
    CatalogBundle,
    CatalogImportError,
    CatalogImportMetadata,
    catalog_source_profiles,
    normalize_catalog_text,
    validate_bundle,
)


pytestmark = pytest.mark.r14_catalog_contract


def _metadata(**overrides):
    values = {
        "source_key": "esco",
        "source_version": "1.2.1",
        "source_uri": "https://esco.ec.europa.eu/en/use-esco/download",
        "source_sha256": "0" * 64,
        "license_name": "European Commission reuse policy",
        "attribution": "European Commission ESCO",
    }
    values.update(overrides)
    return CatalogImportMetadata(**values)


def _bundle():
    return CatalogBundle(
        occupations=({"external_id": "isco:2512", "preferred_label": "Software developers", "aliases": ["software developer"]},),
        skills=({"external_id": "skill:python", "preferred_label": "Python", "skill_type": "TECHNICAL", "aliases": ["Python 3"]},),
        relationships=({"occupation_external_id": "isco:2512", "skill_external_id": "skill:python", "relation_type": "REQUIRED", "evidence_level": "DIRECT"},),
    )


def test_catalog_normalization_is_unicode_safe_and_deterministic():
    assert normalize_catalog_text("  Data\u00a0 SCIENTIST ") == "data scientist"
    first = validate_bundle(_metadata(), _bundle())[0]
    reordered = CatalogBundle(tuple(reversed(_bundle().occupations)), tuple(reversed(_bundle().skills)), tuple(reversed(_bundle().relationships)))
    assert first == validate_bundle(_metadata(), reordered)[0]


def test_catalog_rejects_ambiguous_aliases_and_unknown_relationships():
    ambiguous = CatalogBundle(
        occupations=(
            {"external_id": "a", "preferred_label": "Analyst", "aliases": ["analyst"]},
            {"external_id": "b", "preferred_label": "Business analyst", "aliases": ["analyst"]},
        ),
        skills=_bundle().skills,
        relationships=(),
    )
    with pytest.raises(CatalogImportError, match="ambiguous occupation alias"):
        validate_bundle(_metadata(), ambiguous)
    unknown = CatalogBundle(_bundle().occupations, _bundle().skills, ({"occupation_external_id": "missing", "skill_external_id": "skill:python", "relation_type": "REQUIRED"},))
    with pytest.raises(CatalogImportError, match="unknown external id"):
        validate_bundle(_metadata(), unknown)


def test_catalog_rejects_unverified_or_unbounded_source_metadata():
    with pytest.raises(CatalogImportError, match="source_sha256"):
        validate_bundle(_metadata(source_sha256="not-a-hash"), _bundle())
    with pytest.raises(CatalogImportError, match="provenance"):
        validate_bundle(_metadata(license_name=""), _bundle())
    with pytest.raises(CatalogImportError, match="approved catalog profile"):
        validate_bundle(_metadata(source_key="unknown", source_uri="https://example.invalid/catalog.json"), _bundle())
    with pytest.raises(CatalogImportError, match="official URL"):
        validate_bundle(_metadata(source_uri="http://esco.ec.europa.eu/en/use-esco/download"), _bundle())
    with pytest.raises(CatalogImportError, match="approved catalog release"):
        validate_bundle(_metadata(source_version="1.2.0"), _bundle())


def test_india_sources_are_explicit_reference_only_until_redistribution_is_verified():
    profiles = catalog_source_profiles()
    assert profiles["esco"]["mode"] == "IMPORTABLE"
    assert profiles["onet"]["mode"] == "IMPORTABLE"
    for source_key in ("nco2015", "nos", "ncvet_nqr", "ncs"):
        assert profiles[source_key]["mode"] == "REFERENCE_ONLY"
        assert profiles[source_key]["machine_readable"] in {"UNVERIFIED", "NO_STATIC_RELEASE_VERIFIED"}
        assert profiles[source_key]["reuse_permission"] in {"NOT_ESTABLISHED", "ITEM_SPECIFIC_REVIEW_REQUIRED"}
        with pytest.raises(CatalogImportError, match="reference-only"):
            validate_bundle(
                _metadata(
                    source_key=source_key,
                    source_version=str(profiles[source_key]["version"]),
                    source_uri=str(profiles[source_key]["uri"]),
                ),
                _bundle(),
            )


def test_catalog_rejects_invalid_relation_and_skill_type():
    bad_skill = CatalogBundle(_bundle().occupations, ({"external_id": "s", "preferred_label": "Python", "skill_type": "MADE_UP"},), ())
    with pytest.raises(CatalogImportError, match="skill_type"):
        validate_bundle(_metadata(), bad_skill)
    bad_relation = CatalogBundle(_bundle().occupations, _bundle().skills, ({"occupation_external_id": "isco:2512", "skill_external_id": "skill:python", "relation_type": "UNKNOWN"},))
    with pytest.raises(CatalogImportError, match="relation_type"):
        validate_bundle(_metadata(), bad_relation)


def test_catalog_rejects_normalized_text_overflow_before_import():
    oversized_label = "İ" * 200
    with pytest.raises(CatalogImportError, match="normalized label"):
        validate_bundle(
            _metadata(),
            CatalogBundle(
                occupations=({"external_id": "occupation-1", "preferred_label": oversized_label},),
                skills=_bundle().skills,
                relationships=(),
            ),
        )

    oversized_alias = "İ" * 200
    with pytest.raises(CatalogImportError, match="normalized alias"):
        validate_bundle(
            _metadata(),
            CatalogBundle(
                occupations=({"external_id": "occ", "preferred_label": "Developer", "aliases": [oversized_alias]},),
                skills=_bundle().skills,
                relationships=(),
            ),
        )


def test_catalog_dry_run_validates_without_a_database_session():
    from app.services.catalog_import_service import import_catalog

    result = import_catalog(None, _metadata(), _bundle(), dry_run=True)  # type: ignore[arg-type]
    assert result.status == "DRY_RUN"
    assert result.occupations == 1
    assert result.skills == 1
    assert result.relationships == 1


def test_catalog_routes_are_authenticated_and_bounded():
    from app.main import app

    paths = app.openapi()["paths"]
    for path in ("/catalog/occupations", "/catalog/occupations/{occupation_key}", "/catalog/skills", "/catalog/skills/{skill_key}"):
        assert path in paths
        operation = paths[path]["get"]
        assert operation.get("security")
    assert "/targets/catalog-occupation" in paths
    assert paths["/targets/catalog-occupation"]["post"].get("security")
    page_parameters = paths["/catalog/occupations"]["get"]["parameters"]
    page_size = next(item for item in page_parameters if item["name"] == "page_size")
    assert page_size["schema"]["maximum"] == 100


def test_e2_employer_role_suggestion_is_tenant_authorized_and_deterministic(monkeypatch):
    from app.services import employer_job_draft_service as drafts

    detail = {
        "occupation_key": "esco:software-developer",
        "label": "Software developer",
        "source_key": "esco",
        "source_version": "1.2.1",
        "skills": [
            {"skill_key": "esco:python", "label": "Python", "relation_type": "REQUIRED"},
            {"skill_key": "esco:testing", "label": "Software testing", "relation_type": "PREFERRED"},
        ],
    }
    calls = []
    monkeypatch.setattr(drafts, "authorize_organization", lambda *args, **kwargs: calls.append(kwargs))
    monkeypatch.setattr(drafts.CatalogService, "occupation", lambda self, key: detail)
    result = drafts.suggest_catalog_draft(
        object(), actor=type("Actor", (), {"id": 7})(), organization_public_id="org",
        occupation_key=detail["occupation_key"], custom_skills=["Accessibility"],
    )
    assert calls[0]["permission"].value == "READ_JOB_DRAFTS"
    assert result["required_skill_keys"] == ["esco:python"]
    assert result["preferred_skill_keys"] == ["esco:testing"]
    assert result["suggested_required_skill_labels"] == ["Python"]
    assert result["suggested_preferred_skill_labels"] == ["Software testing"]
    assert "Required skills:\n- Python" in result["description"]
    assert "Additional employer skills:\n- Accessibility" in result["description"]
    assert "does not automate hiring decisions" in result["description"]


def test_e2_catalog_metadata_is_bounded_and_reproducible_in_draft_snapshot(monkeypatch):
    from app.services import employer_job_draft_service as drafts

    monkeypatch.setattr(drafts.CatalogService, "occupation", lambda self, key: {
        "occupation_key": key, "source_key": "onet", "source_version": "31.1", "skills": [
            {"skill_key": "onet:sql", "label": "SQL", "relation_type": "REQUIRED"},
        ],
    })
    first, first_hash = drafts._snapshot(
        title="Data analyst", location="Remote", description="Role profile",
        department=None, employment_type=None, catalog_occupation_key="onet:data-analyst",
        catalog_source_key="onet", catalog_source_version="31.1",
        required_skill_keys=["onet:sql"], custom_skills=["SQL", "Data quality"],
    )
    second, second_hash = drafts._snapshot(
        title="Data analyst", location="Remote", description="Role profile",
        department=None, employment_type=None, catalog_occupation_key="onet:data-analyst",
        catalog_source_key="onet", catalog_source_version="31.1",
        required_skill_keys=["onet:sql"], custom_skills=["Data quality", "SQL"],
    )
    assert first == second
    assert first_hash == second_hash
    assert first["custom_skills"] == ["Data quality", "SQL"]


def test_e2_employer_suggestion_route_is_authenticated_and_never_a_public_write():
    from app.main import app

    operation = app.openapi()["paths"]["/organizations/{organization_id}/job-draft-suggestions"]["post"]
    assert operation.get("security")
    assert operation["responses"]["200"]["content"]["application/json"]["schema"]


def _write_zip(path, members):
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in members.items():
            archive.writestr(name, content)


def test_esco_archive_conversion_preserves_external_ids_and_is_deterministic(tmp_path):
    archive_path = tmp_path / "esco.zip"
    _write_zip(
        archive_path,
        {
            "occupations_en.csv": "conceptUri,preferredLabel,description,altLabels,code\nurn:esco:occ,Software developer,Builds software,Developer|Programmer,2512\n",
            "skills_en.csv": "conceptUri,preferredLabel,description,altLabels\nurn:esco:skill,Python,Programming language,Python 3\n",
            "occupationSkillRelations_en.csv": "occupationUri,skillUri,relationType\nurn:esco:occ,urn:esco:skill,required\n",
            "LICENSE.txt": "official licence notice",
        },
    )
    first = convert_catalog_archive(archive_path, "esco")
    second = convert_catalog_archive(archive_path, "esco")
    assert first.archive_sha256 == second.archive_sha256
    assert bundle_json(first.bundle) == bundle_json(second.bundle)
    assert first.bundle.occupations[0]["external_id"] == "urn:esco:occ"
    assert first.bundle.skills[0]["external_id"] == "urn:esco:skill"
    assert first.bundle.relationships[0]["relation_type"] == "REQUIRED"
    assert first.inspection.license_entries == ("LICENSE.txt",)


def test_onet_archive_conversion_keeps_source_identity_and_rejects_unsupported_source(tmp_path):
    archive_path = tmp_path / "onet.zip"
    _write_zip(
        archive_path,
        {
            "Occupation Data.txt": "O*NET-SOC Code\tTitle\tDescription\n11-1011.00\tChief Executives\tDirect operations\n",
            "Alternate Titles.txt": "O*NET-SOC Code\tAlternate Title\n11-1011.00\tExecutive\n",
            "Skills.txt": "O*NET-SOC Code\tElement ID\tElement Name\n11-1011.00\t2.A.1.a\tOral Comprehension\n",
            "Read Me.txt": "O*NET release notice",
        },
    )
    converted = convert_catalog_archive(archive_path, "onet")
    assert converted.bundle.occupations[0]["external_id"] == "11-1011.00"
    assert converted.bundle.occupations[0]["aliases"] == ["Executive"]
    assert converted.bundle.skills[0]["external_id"] == "tool:2.A.1.a"
    assert converted.bundle.relationships[0]["relation_type"] == "OPTIONAL"
    assert "Read Me.txt" in converted.inspection.license_entries
    with pytest.raises(ValueError, match=r"only approved ESCO and O\*NET"):
        convert_catalog_archive(archive_path, "nco2015")


def test_archive_rejects_unsafe_member_paths_before_conversion(tmp_path):
    archive_path = tmp_path / "unsafe.zip"
    _write_zip(
        archive_path,
        {
            "../occupations_en.csv": "conceptUri,preferredLabel\nunsafe,Unsafe\n",
        },
    )
    with pytest.raises(CatalogArchiveError, match="unsafe member path"):
        convert_catalog_archive(archive_path, "esco")


def test_esco_duplicate_identity_requires_matching_content_and_ambiguous_aliases_are_dropped(tmp_path):
    archive_path = tmp_path / "esco-duplicates.zip"
    _write_zip(
        archive_path,
        {
            "occupations_en.csv": (
                "conceptUri,preferredLabel,description,altLabels,modifiedDate\n"
                "urn:esco:occ,Developer,Builds software,Programmer,2024-01-01\n"
                "urn:esco:occ,Developer,Builds software,Programmer,2024-02-01\n"
                "urn:esco:other,Engineer,Builds systems,Programmer,2024-01-01\n"
            ),
            "skills_en.csv": "conceptUri,preferredLabel\nurn:esco:skill,Python\n",
            "occupationSkillRelations_en.csv": (
                "occupationUri,skillUri,relationType\n"
                "urn:esco:occ,urn:esco:skill,required\n"
                "urn:esco:other,urn:esco:skill,preferred\n"
            ),
        },
    )
    converted = convert_catalog_archive(archive_path, "esco")
    assert len(converted.bundle.occupations) == 2
    assert converted.bundle.occupations[0]["aliases"] == []
    assert converted.dropped_ambiguous_aliases == 2
    assert converted.bundle.occupations[0]["description"] == "Builds software"

    conflicting = tmp_path / "esco-conflicting.zip"
    _write_zip(
        conflicting,
        {
            "occupations_en.csv": (
                "conceptUri,preferredLabel,description\n"
                "urn:esco:occ,Developer,First\n"
                "urn:esco:occ,Developer,Second\n"
            ),
            "skills_en.csv": "conceptUri,preferredLabel\nurn:esco:skill,Python\n",
            "occupationSkillRelations_en.csv": "occupationUri,skillUri,relationType\n",
        },
    )
    with pytest.raises(CatalogArchiveError, match="conflicting duplicate ESCO occupation identifier"):
        convert_catalog_archive(conflicting, "esco")


def test_archive_preparation_cli_is_offline_and_writes_canonical_package(tmp_path):
    archive_path = tmp_path / "esco-cli.zip"
    package_path = tmp_path / "catalog.json"
    _write_zip(
        archive_path,
        {
            "occupations_en.csv": "conceptUri,preferredLabel\nurn:esco:occ,Developer\n",
            "skills_en.csv": "conceptUri,preferredLabel\nurn:esco:skill,Python\n",
            "occupationSkillRelations_en.csv": "occupationUri,skillUri,relationType\nurn:esco:occ,urn:esco:skill,preferred\n",
            "LICENSE.txt": "official licence notice",
        },
    )
    import hashlib

    archive_sha = hashlib.sha256(archive_path.read_bytes()).hexdigest()
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "scripts.prepare_role_skill_catalog",
            str(archive_path),
            "--source-key",
            "esco",
            "--expected-archive-sha256",
            archive_sha,
            "--output",
            str(package_path),
        ],
        cwd=str(Path(__file__).resolve().parents[1]),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "catalog_archive_prepare=PASS" in result.stdout
    payload = json.loads(package_path.read_text(encoding="utf-8"))
    assert payload["occupations"][0]["external_id"] == "urn:esco:occ"


def test_catalog_import_cli_rejects_digest_mismatch_without_false_pass(tmp_path):
    package_path = tmp_path / "catalog.json"
    package_path.write_text('{"occupations": [], "skills": [], "relationships": []}\n', encoding="utf-8")
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "scripts.import_role_skill_catalog",
            str(package_path),
            "--source-key",
            "esco",
            "--source-version",
            "1.2.1",
            "--source-uri",
            "https://esco.ec.europa.eu/en/use-esco/download",
            "--license-name",
            "European Commission ESCO reuse policy",
            "--attribution",
            "European Commission ESCO v1.2.1",
            "--source-sha256",
            "0" * 64,
            "--dry-run",
        ],
        cwd=str(Path(__file__).resolve().parents[1]),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "catalog_import=PASS" not in result.stdout

    valid_digest = hashlib.sha256(package_path.read_bytes()).hexdigest()
    child_environment = dict(os.environ)
    for name in (
        "DATABASE_URL",
        "TEST_DATABASE_URL",
        "ALLOW_DISPOSABLE_DATABASE_RESET",
        "SJSG_PYTEST_DATABASE_URL",
        "SJSG_PYTEST_DATABASE_NAME",
    ):
        child_environment.pop(name, None)
    missing_authority = subprocess.run(
        [
            sys.executable,
            "-m",
            "scripts.import_role_skill_catalog",
            str(package_path),
            "--source-key",
            "esco",
            "--source-version",
            "1.2.1",
            "--source-uri",
            "https://esco.ec.europa.eu/en/use-esco/download",
            "--license-name",
            "European Commission ESCO reuse policy",
            "--attribution",
            "European Commission ESCO v1.2.1",
            "--source-sha256",
            valid_digest,
        ],
        cwd=str(Path(__file__).resolve().parents[1]),
        env=child_environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert missing_authority.returncode != 0
    assert "TEST_DATABASE_URL" in (missing_authority.stdout + missing_authority.stderr)
    assert "catalog_import=PASS" not in missing_authority.stdout

    conflicting_environment = dict(child_environment)
    conflicting_environment.update(
        {
            "TEST_DATABASE_URL": "postgresql+psycopg2://sjsg_test@127.0.0.1:55432/sjsg_pytest_catalog_guard",
            "SJSG_PYTEST_DATABASE_NAME": "sjsg_pytest_catalog_guard",
            "ALLOW_DISPOSABLE_DATABASE_RESET": "sjsg_pytest_catalog_guard@127.0.0.1:55432",
            "DATABASE_URL": "postgresql+psycopg2://sjsg_test@127.0.0.1:55432/not_the_approved_database",
        }
    )
    conflicting_configuration = subprocess.run(
        missing_authority.args,
        cwd=str(Path(__file__).resolve().parents[1]),
        env=conflicting_environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert conflicting_configuration.returncode != 0
    assert "conflicting DATABASE_URL" in (
        conflicting_configuration.stdout + conflicting_configuration.stderr
    )
    assert "catalog_import=PASS" not in conflicting_configuration.stdout
