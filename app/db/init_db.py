"""Explicit migration-managed development schema initialization."""

from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.db.database import engine
from app.db.migrations.runner import upgrade_active_baseline
from app.db.migrations.runner_types import MigrationSafetyError


def ensure_skill_tables() -> None:
    """Verify ingestion tables; workers must never mutate schema at runtime."""
    required = {
        "jobs",
        "job_skills",
        "unknown_skills",
        "job_sources",
        "job_source_records",
        "job_versions",
    }
    present = set(inspect(engine).get_table_names())
    missing = sorted(required - present)
    if missing:
        raise MigrationSafetyError(
            "Job ingestion schema is not migration-ready; missing tables: "
            f"{', '.join(missing)}"
        )


def create_schema() -> None:
    """Apply the migration-managed active baseline and seed reference content."""
    upgrade_active_baseline(engine)

    from app.models.content_seed import seed_content

    with Session(engine) as session:
        seed_content(session)
