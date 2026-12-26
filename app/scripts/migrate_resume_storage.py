"""Inventory or migrate historical resume files with redacted reporting."""

from __future__ import annotations

import argparse
from dataclasses import asdict
from datetime import timedelta
import json
import os
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.services.resume_storage_migration_service import (
    HistoricalResumeMigrationError,
    run_historical_resume_migration,
)
from app.storage import create_resume_storage


_APPLY_CONFIRMATION = "MIGRATE-HISTORICAL-RESUMES"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Inventory or migrate database-known historical resumes"
    )
    parser.add_argument(
        "--source-root",
        type=Path,
        default=Path(settings.RESUME_LOCAL_STORAGE_ROOT),
        help="Legacy upload root; paths and filenames are never printed",
    )
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--confirm", default="")
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--stale-after-seconds", type=int, default=900)
    return parser


def main() -> int:
    args = _parser().parse_args()
    database_url = os.environ.get("RESUME_MIGRATION_DATABASE_URL", "").strip()
    if not database_url:
        raise SystemExit("RESUME_MIGRATION_DATABASE_URL is required")
    if args.limit < 1 or args.limit > 1000:
        raise SystemExit("--limit must be between 1 and 1000")
    if args.stale_after_seconds < 60:
        raise SystemExit("--stale-after-seconds must be at least 60")
    if args.apply and args.confirm != _APPLY_CONFIRMATION:
        raise SystemExit(
            f"--apply requires --confirm {_APPLY_CONFIRMATION}"
        )

    try:
        migration_engine = create_engine(database_url, pool_pre_ping=True)
        migration_session = sessionmaker(
            autoflush=False,
            autocommit=False,
            bind=migration_engine,
        )
        storage = create_resume_storage(settings) if args.apply else None
    except Exception:
        raise SystemExit("Migration configuration is unavailable") from None
    try:
        with migration_session() as db:
            report = run_historical_resume_migration(
                db,
                storage,
                upload_root=args.source_root,
                storage_backend=settings.RESUME_STORAGE_BACKEND,
                max_size_bytes=settings.MAX_RESUME_SIZE_BYTES,
                dry_run=not args.apply,
                stale_after=timedelta(seconds=args.stale_after_seconds),
                limit=args.limit,
            )
    except HistoricalResumeMigrationError as exc:
        raise SystemExit(f"Historical resume migration failed: {exc}") from None
    except Exception:
        raise SystemExit("Historical resume migration failed") from None
    finally:
        migration_engine.dispose()

    print(json.dumps(asdict(report), sort_keys=True))
    return 0 if report.failed == 0 and report.blocked == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
