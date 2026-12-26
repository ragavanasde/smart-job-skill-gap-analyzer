"""Read-only verification for a committed role/skill catalog package.

The verifier is intentionally separate from pytest: starting a pytest session
resets the disposable schema, so running a database-backed test after a real
archive import would erase the records being verified.  This command checks
the exact migration ledger, import-run provenance and scoped PostgreSQL row
counts without mutating the database.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Verify one committed catalog package without mutation")
    parser.add_argument("package", type=Path)
    parser.add_argument("--source-key", required=True)
    parser.add_argument("--source-version", required=True)
    parser.add_argument("--source-uri", required=True)
    parser.add_argument("--license-name", required=True)
    parser.add_argument("--attribution", required=True)
    parser.add_argument("--source-sha256", required=True)
    parser.add_argument("--archive-sha256", required=True)
    return parser


def main() -> int:
    args = _parser().parse_args()
    raw = args.package.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != args.source_sha256:
        raise SystemExit("source_sha256 does not match the supplied package")
    payload = json.loads(raw.decode("utf-8"))
    if not isinstance(payload, dict) or set(payload) != {"occupations", "skills", "relationships"}:
        raise SystemExit("catalog package must contain only occupations, skills and relationships")
    if not all(isinstance(payload[name], list) for name in payload):
        raise SystemExit("catalog package collections must be arrays")

    # This must be the first application-facing operation.  Invalid or stale
    # routing therefore cannot initialize SessionLocal or issue SQL.
    from tests.disposable_db_guard import open_disposable_session

    db = open_disposable_session()

    from sqlalchemy import inspect, text

    from app.db.migrations.runner import MIGRATIONS
    from app.models.catalog import (
        CatalogImportRun,
        CatalogImportStatus,
        CatalogOccupation,
        CatalogOccupationAlias,
        CatalogOccupationSkill,
        CatalogSkill,
        CatalogSkillAlias,
    )
    from app.services.catalog_import_service import CatalogBundle, CatalogImportMetadata, validate_bundle

    metadata = CatalogImportMetadata(
        source_key=args.source_key,
        source_version=args.source_version,
        source_uri=args.source_uri,
        source_sha256=args.source_sha256,
        license_name=args.license_name,
        attribution=args.attribution,
        archive_sha256=args.archive_sha256,
    )
    bundle = CatalogBundle(
        occupations=tuple(payload["occupations"]),
        skills=tuple(payload["skills"]),
        relationships=tuple(payload["relationships"]),
    )
    source_digest, alias_count = validate_bundle(metadata, bundle)
    expected_migrations = tuple(migration.VERSION for migration in MIGRATIONS)
    if len(expected_migrations) != 22 or expected_migrations[-1] != "20261225_01_role_skill_catalog":
        raise SystemExit("migration registry is not at the approved migration-22 boundary")

    try:
        applied = tuple(
            db.execute(text("SELECT version FROM schema_migrations ORDER BY applied_at, version")).scalars()
        )
        if applied != expected_migrations:
            raise SystemExit("disposable database migration ledger is not exactly migration 22")
        tables = set(inspect(db.get_bind()).get_table_names())
        required_tables = {
            "catalog_occupations",
            "catalog_skills",
            "catalog_occupation_aliases",
            "catalog_skill_aliases",
            "catalog_occupation_skills",
            "catalog_import_runs",
        }
        if not required_tables <= tables:
            raise SystemExit("migration 22 catalog tables are incomplete")

        run = (
            db.query(CatalogImportRun)
            .filter_by(
                source_key=metadata.source_key,
                source_version=metadata.source_version,
                source_digest=source_digest,
            )
            .one_or_none()
        )
        if run is None or run.status != CatalogImportStatus.COMPLETED.value or run.completed_at is None:
            raise SystemExit("catalog import provenance is not completed")
        counts = run.counts or {}
        expected_counts = {
            "occupations": len(bundle.occupations),
            "skills": len(bundle.skills),
            "aliases": alias_count,
            "relationships": len(bundle.relationships),
        }
        if any(int(counts.get(name, -1)) != value for name, value in expected_counts.items()):
            raise SystemExit("catalog import provenance counts do not match the package")
        if counts.get("source_sha256") != metadata.source_sha256 or counts.get("archive_sha256") != metadata.archive_sha256:
            raise SystemExit("catalog import provenance checksum mismatch")

        filters = {"source_key": metadata.source_key, "source_version": metadata.source_version}
        actual_counts = {
            "occupations": db.query(CatalogOccupation).filter_by(**filters).count(),
            "skills": db.query(CatalogSkill).filter_by(**filters).count(),
            "occupation_aliases": db.query(CatalogOccupationAlias).filter_by(**filters).count(),
            "skill_aliases": db.query(CatalogSkillAlias).filter_by(**filters).count(),
            "relationships": db.query(CatalogOccupationSkill).filter_by(**filters).count(),
        }
        if actual_counts["occupations"] != expected_counts["occupations"] or actual_counts["skills"] != expected_counts["skills"]:
            raise SystemExit("catalog occupation or skill row counts do not match the package")
        if actual_counts["occupation_aliases"] + actual_counts["skill_aliases"] != expected_counts["aliases"]:
            raise SystemExit("catalog alias row counts do not match the package")
        if actual_counts["relationships"] != expected_counts["relationships"]:
            raise SystemExit("catalog relationship row count does not match the package")
    finally:
        db.rollback()
        db.close()

    print(
        "catalog_import_verify=PASS "
        + json.dumps(
            {
                "source": metadata.source_key,
                "version": metadata.source_version,
                "migration": "22/22",
                **actual_counts,
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
