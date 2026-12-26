"""Provision a tiny, deterministic catalog fixture in a unique current-schema E1 DB.

This is deliberately separate from the retained R13 fixture and from the large
ESCO/O*NET import.  The real imports are accepted independently; this fixture
exercises the authenticated API-to-UI contract without mutating retained data.
"""

from __future__ import annotations

import os
import re
import sys
import argparse
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.services.catalog_import_service import (  # noqa: E402
    CatalogBundle,
    CatalogImportMetadata,
    import_catalog,
)
from scripts.dev_database_guard import EXPECTED_MIGRATIONS  # noqa: E402

APPROVAL = "IMPORT-sjsg_e2e_catalog-role-skill"


def _database() -> tuple[str, str]:
    name = os.environ.get("SJSG_E2E_DATABASE_NAME", "").strip()
    raw = os.environ.get("SJSG_E2E_DATABASE_URL", "").strip()
    if not re.fullmatch(r"sjsg_e2e_catalog_[a-z0-9]+", name):
        raise RuntimeError("E1 catalog fixture requires a unique sjsg_e2e_catalog_* database")
    if os.environ.get("SJSG_E2E_CATALOG_APPROVAL") != APPROVAL:
        raise RuntimeError("E1 catalog fixture approval token is missing")
    url = make_url(raw)
    identity = (url.drivername, url.username, url.password, url.host, url.port, url.database, bool(url.query))
    expected = ("postgresql+psycopg2", "sjsg_test", None, "127.0.0.1", 55432, name, False)
    if identity != expected:
        raise RuntimeError("E1 catalog fixture URL is outside the isolated disposable identity")
    return raw, name


def _cleanup() -> int:
    name = os.environ.get("SJSG_E2E_DATABASE_NAME", "").strip()
    if not re.fullmatch(r"sjsg_e2e_catalog_[a-z0-9]+", name):
        raise RuntimeError("E1 catalog cleanup requires a unique sjsg_e2e_catalog_* database")
    if os.environ.get("SJSG_E2E_CATALOG_APPROVAL") != "CLEANUP-sjsg_e2e_catalog":
        raise RuntimeError("E1 catalog cleanup approval token is missing")
    maintenance = create_engine(
        "postgresql+psycopg2://sjsg_test@127.0.0.1:55432/postgres",
        isolation_level="AUTOCOMMIT",
        pool_pre_ping=True,
    )
    try:
        with maintenance.connect() as connection:
            identity = tuple(connection.execute(text("SELECT current_database(), current_user, inet_server_port()")).one())
            if identity != ("postgres", "sjsg_test", 5432):
                raise RuntimeError("E1 cleanup maintenance identity is not the approved disposable PostgreSQL instance")
            connection.execute(text("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = :name AND pid <> pg_backend_pid()"), {"name": name})
            connection.exec_driver_sql(f'DROP DATABASE "{name}"')
            remaining = connection.execute(text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": name}).scalar_one_or_none()
            if remaining is not None:
                raise RuntimeError("E1 disposable cleanup left the catalog database present")
        print(f"e1_catalog_fixture_cleanup=PASS database={name}")
        return 0
    finally:
        maintenance.dispose()


def main() -> int:
    if "--cleanup" in sys.argv[1:]:
        return _cleanup()
    raw, name = _database()
    engine = create_engine(raw, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            connection.exec_driver_sql("SET TRANSACTION READ ONLY")
            identity = tuple(connection.execute(text("SELECT current_database(), current_user, inet_server_port(), current_setting('transaction_read_only')")).one())
            ledger = tuple(connection.execute(text("SELECT version FROM schema_migrations ORDER BY version")).scalars())
            transaction.rollback()
        if identity != (name, "sjsg_test", 5432, "on") or ledger != EXPECTED_MIGRATIONS:
            raise RuntimeError("E1 catalog fixture requires the exact migration-22 ledger")

        parser = argparse.ArgumentParser(add_help=False)
        parser.add_argument("--verify", action="store_true")
        verify_only = parser.parse_args().verify
        if verify_only:
            with engine.connect() as connection:
                occupation_count = connection.execute(text("SELECT count(*) FROM catalog_occupations WHERE source_key = 'esco' AND source_version = '1.2.1' AND lifecycle_status = 'ACTIVE'")).scalar_one()
                relationship_count = connection.execute(text("SELECT count(*) FROM catalog_occupation_skills WHERE source_key = 'esco' AND source_version = '1.2.1'")).scalar_one()
            if int(occupation_count) < 2 or int(relationship_count) < 2:
                raise RuntimeError("E1 catalog fixture rows are incomplete")
            print(f"e1_catalog_fixture_verify=PASS occupations={occupation_count} relationships={relationship_count}")
            return 0

        metadata = CatalogImportMetadata(
            source_key="esco",
            source_version="1.2.1",
            source_uri="https://esco.ec.europa.eu/en/use-esco/download",
            source_sha256="0" * 64,
            license_name="European Commission ESCO synthetic browser fixture",
            attribution="European Commission ESCO synthetic browser fixture",
        )
        bundle = CatalogBundle(
            occupations=(
                {"external_id": "e1:software-developer", "preferred_label": "Software developer", "description": "Builds and maintains software", "aliases": ["software engineer"]},
                {"external_id": "e1:data-analyst", "preferred_label": "Data analyst", "description": "Analyses data for decisions", "aliases": ["business data analyst"]},
            ),
            skills=(
                {"external_id": "e1:python", "preferred_label": "Python", "skill_type": "TECHNICAL", "aliases": ["Python programming"]},
                {"external_id": "e1:sql", "preferred_label": "SQL", "skill_type": "TECHNICAL", "aliases": ["Structured Query Language"]},
            ),
            relationships=(
                {"occupation_external_id": "e1:software-developer", "skill_external_id": "e1:python", "relation_type": "REQUIRED", "evidence_level": "DIRECT"},
                {"occupation_external_id": "e1:data-analyst", "skill_external_id": "e1:sql", "relation_type": "PREFERRED", "evidence_level": "DIRECT"},
            ),
        )
        with Session(engine) as db:
            first = import_catalog(db, metadata, bundle)
            db.commit()
        with Session(engine) as db:
            replay = import_catalog(db, metadata, bundle)
            db.commit()
        if replay.idempotent_replay is not True:
            raise RuntimeError("E1 catalog fixture replay was not idempotent")
        print(f"e1_catalog_fixture=PASS occupations={first.occupations} skills={first.skills} relationships={first.relationships} replay_idempotent=true")
        return 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"e1_catalog_fixture=FAIL reason={exc}", file=sys.stderr)
        raise SystemExit(1) from None
