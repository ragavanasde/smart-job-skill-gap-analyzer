"""Explicit, data-minimized administrative export definitions and encoding."""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from typing import Any

from fastapi.encoders import jsonable_encoder
from sqlalchemy.orm import Session

from app.models.company import Company
from app.models.company_intelligence import StartupInformation
from app.models.job import Job
from app.models.user import User


MAX_EXPORT_ROWS = 5_000


@dataclass(frozen=True)
class ExportDefinition:
    model: type
    fields: tuple[str, ...]


EXPORT_DEFINITIONS: dict[str, ExportDefinition] = {
    "users": ExportDefinition(
        model=User,
        fields=(
            "id",
            "full_name",
            "email",
            "role",
            "is_active",
            "last_login",
            "created_at",
        ),
    ),
    "companies": ExportDefinition(
        model=Company,
        fields=(
            "id",
            "name",
            "career_url",
            "is_active",
            "last_scraped_at",
            "created_at",
            "platform",
            "industry",
            "headquarters",
            "country",
            "founded_year",
            "company_size",
            "website_url",
            "public_email",
            "tech_stack",
            "hiring_status",
            "internship_available",
            "freshers_hiring",
            "remote_policy",
            "data_source_url",
            "last_verified_at",
            "verification_status",
        ),
    ),
    "startups": ExportDefinition(
        model=StartupInformation,
        fields=(
            "id",
            "name",
            "industry",
            "location",
            "state",
            "country",
            "funding_stage",
            "latest_funding_amount",
            "funding_date",
            "founded_year",
            "employees",
            "website_url",
            "careers_url",
            "public_email",
            "open_positions",
            "tech_stack",
            "hiring_status",
            "source_url",
            "source_name",
            "last_verified_at",
            "verification_status",
            "last_updated",
        ),
    ),
    "jobs": ExportDefinition(
        model=Job,
        fields=(
            "id",
            "greenhouse_job_id",
            "title",
            "company",
            "location",
            "department",
            "employment_type",
            "url",
            "status",
            "inactive_at",
            "created_at",
        ),
    ),
}


class ExportLimitExceeded(Exception):
    """Raised when a bounded synchronous export would be incomplete."""


def load_export_data(
    db: Session,
    definition: ExportDefinition,
) -> list[dict[str, Any]]:
    """Load a bounded export and serialize only explicitly approved fields."""
    model = definition.model
    approved_columns = tuple(getattr(model, field).label(field) for field in definition.fields)
    rows = (
        db.query(*approved_columns)
        .order_by(model.id)
        .limit(MAX_EXPORT_ROWS + 1)
        .all()
    )
    if len(rows) > MAX_EXPORT_ROWS:
        raise ExportLimitExceeded
    return [
        {
            field: jsonable_encoder(row._mapping[field])
            for field in definition.fields
        }
        for row in rows
    ]


def _safe_csv_value(value: Any) -> Any:
    """Neutralize spreadsheet formulas while preserving non-string values."""
    if value is None:
        return ""
    if not isinstance(value, str):
        return value
    candidate = value.lstrip(" \t\r\n")
    if candidate.startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def render_csv(fields: tuple[str, ...], data: list[dict[str, Any]]) -> str:
    """Render deterministic UTF-8-compatible CSV, including empty headers."""
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=fields, lineterminator="\r\n")
    writer.writeheader()
    for row in data:
        writer.writerow({field: _safe_csv_value(row[field]) for field in fields})
    return output.getvalue()
