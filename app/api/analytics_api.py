from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from io import BytesIO
import json
import fitz
from typing import Literal
from sqlalchemy.orm import Session

from app.core.security import require_roles
from app.db.database import get_db
from app.models.user import Role, User
from app.services.analytics_service import AnalyticsService

router = APIRouter(
    prefix="/analytics",
    tags=["Analytics"]
)


@router.get("/top-skills")
def top_skills(
    _: User = Depends(require_roles(Role.USER)),
    db: Session = Depends(get_db),
):
    return AnalyticsService(db).get_top_skills()


@router.get("/overview")
def analytics_overview(
    user: User = Depends(require_roles(Role.USER)),
    db: Session = Depends(get_db),
):
    return AnalyticsService(db).get_overview(user.id)


@router.get("/dashboard")
def analytics_dashboard(
    company: str | None = Query(default=None),
    role: str | None = Query(default=None),
    skill: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    user: User = Depends(require_roles(Role.USER)),
    db: Session = Depends(get_db),
):
    return AnalyticsService(db).get_dashboard(
        user.id, company, role, skill, date_from, date_to
    )


@router.get("/placement")
def placement_analytics(
    user: User = Depends(require_roles(Role.USER)),
    db: Session = Depends(get_db),
):
    return AnalyticsService(db).get_placement_analytics(user.id)


@router.get("/notifications")
def analytics_notifications(
    user: User = Depends(require_roles(Role.USER)),
    db: Session = Depends(get_db),
):
    return AnalyticsService(db).get_notifications(user.id)


@router.get("/placement/report")
def placement_report(
    report_type: Literal[
        "placement", "skill", "application", "interview", "learning", "dashboard"
    ] = Query(default="placement"),
    user: User = Depends(require_roles(Role.USER)),
    db: Session = Depends(get_db),
):
    report = AnalyticsService(db).get_placement_analytics(user.id)
    key_map = {
        "skill": "skills",
        "application": "applications",
        "interview": "interviews",
        "learning": "readiness",
        "dashboard": "readiness",
    }
    body = report.get(key_map.get(report_type, "readiness"), report)
    document = fitz.open()
    page = document.new_page()
    page.insert_text(
        (45, 55),
        f"Placement Analytics Report\n\n{json.dumps(body, indent=2, default=str)[:9000]}",
        fontsize=9,
    )
    payload = document.tobytes()
    document.close()
    return StreamingResponse(
        BytesIO(payload),
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={report_type}-report.pdf"},
    )
