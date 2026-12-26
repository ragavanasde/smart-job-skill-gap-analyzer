from __future__ import annotations

import pytest


def test_r14_catalog_schema_is_current_and_migration_owned():
    from sqlalchemy import inspect, text

    from tests.disposable_db_guard import open_disposable_session

    db = open_disposable_session()
    from app.db.migrations.runner import MIGRATIONS

    expected = tuple(migration.VERSION for migration in MIGRATIONS)
    assert len(expected) == 22
    assert expected[-1] == "20261225_01_role_skill_catalog"
    try:
        applied = tuple(
            db.execute(text("SELECT version FROM schema_migrations ORDER BY applied_at, version")).scalars()
        )
        assert applied == expected
        tables = set(inspect(db.get_bind()).get_table_names())
        assert {
            "catalog_occupations",
            "catalog_skills",
            "catalog_occupation_aliases",
            "catalog_skill_aliases",
            "catalog_occupation_skills",
            "catalog_import_runs",
        } <= tables
    finally:
        db.rollback()
        db.close()


def test_r14_catalog_import_is_idempotent_and_preserves_stable_ids():
    from tests.disposable_db_guard import open_disposable_session

    db = open_disposable_session()
    from app.models.catalog import CatalogImportRun, CatalogOccupation, CatalogOccupationAlias, CatalogOccupationSkill, CatalogSkill, CatalogSkillAlias
    from app.services.catalog_import_service import CatalogBundle, CatalogImportMetadata, import_catalog

    metadata = CatalogImportMetadata(
        source_key="r14test",
        source_version="fixture-1",
        source_uri="https://example.invalid/r14-catalog-fixture.json",
        source_sha256="0" * 64,
        license_name="Synthetic test fixture",
        attribution="Smart Job Skill Gap Analyzer tests",
    )
    bundle = CatalogBundle(
        occupations=({"external_id": "occupation-1", "preferred_label": "Synthetic analyst", "aliases": ["synthetic analyst"]},),
        skills=({"external_id": "skill-1", "preferred_label": "Synthetic SQL", "skill_type": "TECHNICAL", "aliases": ["synthetic sql"]},),
        relationships=({"occupation_external_id": "occupation-1", "skill_external_id": "skill-1", "relation_type": "REQUIRED", "evidence_level": "DIRECT"},),
    )
    try:
        first = import_catalog(db, metadata, bundle)
        db.commit()
        occupation_id = db.query(CatalogOccupation.id).filter_by(source_key="r14test", external_id="occupation-1").scalar()
        skill_id = db.query(CatalogSkill.id).filter_by(source_key="r14test", external_id="skill-1").scalar()
        second = import_catalog(db, metadata, bundle)
        assert first.status == "COMPLETED"
        assert second.idempotent_replay is True
        assert db.query(CatalogOccupation.id).filter_by(source_key="r14test", external_id="occupation-1").scalar() == occupation_id
        assert db.query(CatalogSkill.id).filter_by(source_key="r14test", external_id="skill-1").scalar() == skill_id
        assert db.query(CatalogOccupationSkill).filter_by(occupation_id=occupation_id, skill_id=skill_id).count() == 1
    finally:
        db.rollback()
        db.query(CatalogOccupationSkill).filter_by(source_key="r14test").delete(synchronize_session=False)
        db.query(CatalogOccupationAlias).filter_by(source_key="r14test").delete(synchronize_session=False)
        db.query(CatalogSkillAlias).filter_by(source_key="r14test").delete(synchronize_session=False)
        db.query(CatalogImportRun).filter_by(source_key="r14test").delete(synchronize_session=False)
        db.query(CatalogOccupation).filter_by(source_key="r14test").delete(synchronize_session=False)
        db.query(CatalogSkill).filter_by(source_key="r14test").delete(synchronize_session=False)
        db.commit()
        db.close()


def test_r14_catalog_source_import_rolls_back_after_constraint_failure():
    from sqlalchemy.exc import IntegrityError

    from tests.disposable_db_guard import open_disposable_session

    db = open_disposable_session()
    from app.models.catalog import CatalogImportRun, CatalogOccupation, CatalogSkill
    from app.services.catalog_import_service import CatalogBundle, CatalogImportMetadata, import_catalog

    metadata = CatalogImportMetadata(
        source_key="esco",
        source_version="1.2.1",
        source_uri="https://esco.ec.europa.eu/en/use-esco/download",
        source_sha256="1" * 64,
        license_name="Synthetic rollback test",
        attribution="Smart Job Skill Gap Analyzer tests",
    )
    bundle = CatalogBundle(
        occupations=({
            "external_id": "r14-rollback-occupation",
            "preferred_label": "Rollback occupation",
            "lifecycle_status": "INVALID",
        },),
        skills=({
            "external_id": "r14-rollback-skill",
            "preferred_label": "Rollback skill",
            "skill_type": "TECHNICAL",
        },),
        relationships=({
            "occupation_external_id": "r14-rollback-occupation",
            "skill_external_id": "r14-rollback-skill",
            "relation_type": "REQUIRED",
        },),
    )
    try:
        with pytest.raises(IntegrityError):
            import_catalog(db, metadata, bundle)
        db.rollback()
        assert db.query(CatalogOccupation).filter_by(source_key="esco", external_id="r14-rollback-occupation").count() == 0
        assert db.query(CatalogSkill).filter_by(source_key="esco", external_id="r14-rollback-skill").count() == 0
        assert db.query(CatalogImportRun).filter_by(source_key="esco").count() == 0
    finally:
        db.rollback()
        db.close()


def test_r14_catalog_rejects_conflicting_package_for_same_source_version():
    from tests.disposable_db_guard import open_disposable_session

    db = open_disposable_session()
    from app.services.catalog_import_service import CatalogBundle, CatalogImportError, CatalogImportMetadata, import_catalog
    from app.models.catalog import CatalogImportRun, CatalogOccupation, CatalogOccupationAlias, CatalogOccupationSkill, CatalogSkill, CatalogSkillAlias

    bundle = CatalogBundle(
        occupations=({"external_id": "conflict-occupation", "preferred_label": "Conflict occupation"},),
        skills=({"external_id": "conflict-skill", "preferred_label": "Conflict skill", "skill_type": "TECHNICAL"},),
        relationships=({"occupation_external_id": "conflict-occupation", "skill_external_id": "conflict-skill", "relation_type": "REQUIRED"},),
    )
    first = CatalogImportMetadata(
        source_key="r14test",
        source_version="conflict-1",
        source_uri="https://example.invalid/r14-conflict.json",
        source_sha256="0" * 64,
        license_name="Synthetic test fixture",
        attribution="Smart Job Skill Gap Analyzer tests",
    )
    second = CatalogImportMetadata(**{**first.__dict__, "source_sha256": "1" * 64})
    try:
        import_catalog(db, first, bundle)
        db.commit()
        with pytest.raises(CatalogImportError, match="different package digest"):
            import_catalog(db, second, bundle)
        db.rollback()
        assert db.query(CatalogImportRun).filter_by(source_key="r14test", source_version="conflict-1").count() == 1
    finally:
        db.rollback()
        db.query(CatalogOccupationSkill).filter_by(source_key="r14test", source_version="conflict-1").delete(synchronize_session=False)
        db.query(CatalogOccupationAlias).filter_by(source_key="r14test", source_version="conflict-1").delete(synchronize_session=False)
        db.query(CatalogSkillAlias).filter_by(source_key="r14test", source_version="conflict-1").delete(synchronize_session=False)
        db.query(CatalogImportRun).filter_by(source_key="r14test", source_version="conflict-1").delete(synchronize_session=False)
        db.query(CatalogOccupation).filter_by(source_key="r14test", source_version="conflict-1").delete(synchronize_session=False)
        db.query(CatalogSkill).filter_by(source_key="r14test", source_version="conflict-1").delete(synchronize_session=False)
        db.commit()
        db.close()
