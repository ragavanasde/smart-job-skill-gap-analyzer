from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.database import get_db
from app.models.user import User
from app.schemas.catalog import CatalogOccupationDetail, CatalogPage, CatalogSkillDetail
from app.services.catalog_service import CatalogService


router = APIRouter(prefix="/catalog", tags=["Role and Skill Catalog"])


@router.get("/occupations", response_model=CatalogPage)
def occupations(
    search: str | None = Query(default=None, max_length=120),
    category: str | None = Query(default=None, max_length=80),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return CatalogService(db).search_occupations(search=search, category=category, page=page, page_size=page_size)


@router.get("/occupations/{occupation_key}", response_model=CatalogOccupationDetail)
def occupation(occupation_key: str, _: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return CatalogService(db).occupation(occupation_key)


@router.get("/skills", response_model=CatalogPage)
def skills(
    search: str | None = Query(default=None, max_length=120),
    skill_type: str | None = Query(default=None, max_length=24),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return CatalogService(db).search_skills(search=search, skill_type=skill_type, page=page, page_size=page_size)


@router.get("/skills/{skill_key}", response_model=CatalogSkillDetail)
def skill(skill_key: str, _: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return CatalogService(db).skill(skill_key)
