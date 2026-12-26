from datetime import UTC, datetime, timedelta
import secrets
from threading import Lock

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.security import require_roles
from app.db.database import get_db
from app.models.user import Role, User
from app.services.career_gps_service import CareerGPSService

router = APIRouter(prefix="/career-gps", tags=["Career GPS"])
public_router = APIRouter(prefix="/career-gps", tags=["Career GPS"])

SHARE_TOKEN_TTL = timedelta(minutes=15)
# Single-process, best-effort sharing only. Tokens are replaced per user and
# expired entries are pruned during issuance to keep this store bounded.
_share_tokens: dict[str, tuple[int, datetime]] = {}
_share_tokens_lock = Lock()


class CareerGoalsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    career_path: str | None = Field(default=None, min_length=1, max_length=80)
    goal_role: str | None = Field(default=None, min_length=1, max_length=160)
    target_company: str | None = Field(default=None, min_length=1, max_length=160)


class ReadinessCardTokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=1, max_length=512)


class PublicReadinessCard(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    readiness_score: int | float | None
    learning_progress: int | float
    top_skills: list[str]
    target_role: str | None
    target_company: str | None
    xp: int
    career_path: str


@router.get("")
def get_career_gps(user: User = Depends(require_roles(Role.USER)), db: Session = Depends(get_db)):
    return CareerGPSService(db).get_dashboard(user.id)


@router.get("/coach")
def get_ai_career_coach(user: User = Depends(require_roles(Role.USER)), db: Session = Depends(get_db)):
    return CareerGPSService(db).get_dashboard(user.id)


@router.patch("/goals")
def update_career_goals(payload: CareerGoalsUpdate, user: User = Depends(require_roles(Role.USER)), db: Session = Depends(get_db)):
    return CareerGPSService(db).update_goals(user.id, payload.model_dump(exclude_unset=True))


@router.post("/share-token")
def create_share_token(user: User = Depends(require_roles(Role.USER)), db: Session = Depends(get_db)):
    """Generate a short-lived, unguessable readiness-card token."""
    now = datetime.now(UTC)
    with _share_tokens_lock:
        for existing_token, (owner_id, expires_at) in list(_share_tokens.items()):
            if expires_at <= now or owner_id == user.id:
                _share_tokens.pop(existing_token, None)
        token = secrets.token_urlsafe(32)
        expires_at = now + SHARE_TOKEN_TTL
        _share_tokens[token] = (user.id, expires_at)
    return {"token": token, "url_path": "/readiness-card", "expires_at": expires_at}


def _readiness_card_for_token(token: str, db: Session) -> dict:
    """Resolve an in-memory token without exposing whether it existed or expired."""
    unavailable_detail = "Readiness card is unavailable or the link has expired."
    with _share_tokens_lock:
        token_record = _share_tokens.get(token)
        if not token_record:
            raise HTTPException(status_code=404, detail=unavailable_detail)
        user_id, expires_at = token_record
        if expires_at <= datetime.now(UTC):
            _share_tokens.pop(token, None)
            raise HTTPException(status_code=404, detail=unavailable_detail)

    data = CareerGPSService(db).get_dashboard(user_id)
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail=unavailable_detail)
    return {
        "name": user.full_name,
        "readiness_score": data.get("readiness", {}).get("score"),
        "learning_progress": data.get("learning_progress", 0),
        "top_skills": data.get("resume_skills", [])[:5],
        "target_role": data.get("goals", {}).get("goal_role"),
        "target_company": data.get("goals", {}).get("target_company"),
        "xp": data.get("xp", 0),
        "career_path": data.get("career_path", ""),
    }


@router.get("/readiness-card/{token}")
def public_readiness_card(token: str, db: Session = Depends(get_db)):
    """Compatibility route; remains protected by the application router."""
    return _readiness_card_for_token(token, db)


@public_router.post("/readiness-card", response_model=PublicReadinessCard)
def public_readiness_card_by_token(
    payload: ReadinessCardTokenRequest,
    db: Session = Depends(get_db),
):
    """Return the explicitly disclosed, sanitized fields for a token holder."""
    return _readiness_card_for_token(payload.token, db)
