"""Offline role/skill catalog importer.

The command consumes operator-provided JSON and never performs network access.
The JSON shape is ``{"occupations": [...], "skills": [...],
"relationships": [...]}``; see ``docs/ROLE_SKILL_CATALOG.md``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Import a verified role/skill catalog package without network access")
    parser.add_argument("package", type=Path)
    parser.add_argument("--source-key", required=True)
    parser.add_argument("--source-version", required=True)
    parser.add_argument("--source-uri", required=True)
    parser.add_argument("--license-name", required=True)
    parser.add_argument("--attribution", required=True)
    parser.add_argument("--source-sha256", required=True)
    parser.add_argument("--archive-sha256", default=None)
    parser.add_argument("--dry-run", action="store_true")
    return parser


def main() -> int:
    args = _parser().parse_args()
    raw = args.package.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != args.source_sha256:
        raise SystemExit("source_sha256 does not match the supplied package")
    payload = json.loads(raw.decode("utf-8"))
    if not isinstance(payload, dict):
        raise SystemExit("catalog package must be a JSON object")
    unknown_keys = sorted(set(payload) - {"occupations", "skills", "relationships"})
    if unknown_keys:
        raise SystemExit("catalog package contains unsupported top-level fields")
    raw_collections = tuple(payload.get(name, ()) for name in ("occupations", "skills", "relationships"))
    if not all(isinstance(value, list) for value in raw_collections):
        raise SystemExit("catalog package collections must be arrays")
    occupations, skills, relationships = (tuple(value) for value in raw_collections)

    try:
        if args.dry_run:
            from app.services.catalog_import_service import CatalogBundle, CatalogImportError, CatalogImportMetadata, import_catalog

            bundle = CatalogBundle(occupations=occupations, skills=skills, relationships=relationships)
            metadata = CatalogImportMetadata(
                source_key=args.source_key,
                source_version=args.source_version,
                source_uri=args.source_uri,
                source_sha256=args.source_sha256,
                license_name=args.license_name,
                attribution=args.attribution,
                archive_sha256=args.archive_sha256,
            )
            result = import_catalog(None, metadata, bundle, dry_run=True)  # type: ignore[arg-type]
        else:
            from tests.disposable_db_guard import open_disposable_session
            # Import the application engine only after the disposable guard has
            # accepted the exact owner, endpoint and reset authority.  Dry-run
            # validation remains completely database-free, and an invalid
            # environment cannot initialize SessionLocal as a side effect.
            from app.services.catalog_import_service import CatalogBundle, CatalogImportError, CatalogImportMetadata, import_catalog

            bundle = CatalogBundle(occupations=occupations, skills=skills, relationships=relationships)
            metadata = CatalogImportMetadata(
                source_key=args.source_key,
                source_version=args.source_version,
                source_uri=args.source_uri,
                source_sha256=args.source_sha256,
                license_name=args.license_name,
                attribution=args.attribution,
                archive_sha256=args.archive_sha256,
            )

            with open_disposable_session() as db:
                result = import_catalog(db, metadata, bundle)
                db.commit()
    except Exception as exc:
        if exc.__class__.__name__ == "CatalogImportError":
            raise SystemExit(f"catalog_import=FAIL reason={exc}") from None
        raise
    print(
        "catalog_import=PASS "
        + json.dumps(
            {
                "status": result.status,
                "source": result.source_key,
                "version": result.source_version,
                "occupations": result.occupations,
                "skills": result.skills,
                "aliases": result.aliases,
                "relationships": result.relationships,
                "idempotent_replay": result.idempotent_replay,
                "archive_sha256": args.archive_sha256,
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
