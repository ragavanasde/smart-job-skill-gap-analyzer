from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.security import require_roles
from app.db.database import get_db
from app.models.user import Role, User
from app.schemas.roadmap import (
    RoadmapRequest,
    RoadmapResponse,
)
from app.services.target_service import TargetService

router = APIRouter(
    prefix="/roadmap",
    tags=["Roadmap"],
)


@router.post(
    "/generate",
    response_model=RoadmapResponse,
)
def generate_roadmap(
    request: RoadmapRequest,
    user: User = Depends(require_roles(Role.USER)),
    db: Session = Depends(get_db),
):
    # Preserve the existing request contract, but never trust client-authored
    # target, skill-gap, match, or reward inputs as roadmap authority.
    _ = request

    return TargetService(db).generate_roadmap(user.id)
