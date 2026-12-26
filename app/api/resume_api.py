import logging
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, UploadFile, Query
from fastapi.responses import StreamingResponse
from io import BytesIO
import json
import fitz
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.core.config import settings
from app.core.security import get_current_user
from app.models.resume_history import ResumeHistory
from app.models.user import User
from app.models.user_target import UserTarget
from app.repositories.resume_history_repository import ResumeHistoryRepository
from app.resume.resume_parser import ResumeParseError, ResumeParser
from app.resume.skill_extractor import SkillExtractor
from app.services.job_recommendation_service import JobRecommendationService
from app.services.resume_file_service import (
    ResumeDeletionConflict,
    ResumeDeletionError,
    ResumeDeletionNotFound,
    ResumeStoragePathError,
    delete_managed_resume,
    delete_resume_with_file,
)
from app.services.resume_upload_service import (
    DuplicateResumeUpload,
    InvalidResumePDF,
    ResumeUploadPersistenceError,
    ResumeUploadTooLarge,
    persist_processed_resume,
    stage_pdf_upload,
)
from app.services.ats_resume_service import ats_resume_service
from app.services.job_match_service import JobMatchService
from app.services.job_visibility_service import candidate_visible_job
from app.storage import ResumeStorageConfigurationError, create_resume_storage
from fastapi import HTTPException

router = APIRouter(
    prefix="/resume",
    tags=["Resume"]
)
logger = logging.getLogger(__name__)

# Historical rows retain their original local path.  Resolving the legacy root
# from configuration keeps migration and deletion aligned, but the API must not
# create a local directory at import time when production uses S3 storage.
UPLOAD_DIR = Path(settings.RESUME_LOCAL_STORAGE_ROOT)


def get_resume_storage():
    try:
        return create_resume_storage(settings)
    except ResumeStorageConfigurationError as exc:
        logger.error("Resume storage is unavailable")
        raise HTTPException(
            status_code=503,
            detail="Resume storage is unavailable",
        ) from exc


def validate_resume_filename(value: str | None) -> str:
    filename = (value or "").strip()
    if (
        not filename
        or len(filename) > 255
        or filename in {".", ".."}
        or "/" in filename
        or "\\" in filename
        or any(ord(character) < 32 for character in filename)
    ):
        raise HTTPException(status_code=422, detail="Resume filename is invalid")
    return filename

@router.post("/upload")
async def upload_resume(
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage=Depends(get_resume_storage),
):
    filename = validate_resume_filename(file.filename)
    if file.content_type != "application/pdf" or not filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=415, detail="Only PDF resumes are accepted")

    try:
        async with stage_pdf_upload(
            file,
            max_size_bytes=settings.MAX_RESUME_SIZE_BYTES,
        ) as staged:
            text = ResumeParser().extract_text(str(staged.path))
            resume_skills = SkillExtractor().extract_skills(text, db=db)
            target = db.query(UserTarget).filter_by(user_id=user.id, is_active=True).order_by(UserTarget.updated_at.desc()).first()
            target_job = (
                candidate_visible_job(db, job_id=target.job_id)
                if target and target.job_id
                else None
            )
            refreshed_match = None
            if target:
                refreshed_match = JobMatchService().match_job(resume_skills, target_job) if target_job else JobMatchService().match_text(resume_skills, target.job_description or "", company=target.company, role=target.role_title)
            ats_report = ats_resume_service.analyze(text, resume_skills, target_role=target.role_title if target else None, target_company=target.company if target else None, job_description=target_job.description if target_job else target.job_description if target else None, target_missing_skills=list(refreshed_match["missing_skills"] if refreshed_match else target.missing_skills or []) if target else None)
            ats_score = ats_report.get("overall_score", 0)
            jobs = JobRecommendationService().recommend_jobs(db, resume_skills, ats_score=ats_score)

            def update_target_match() -> None:
                if target is not None and refreshed_match is not None:
                    target.match_percentage = refreshed_match["match_percentage"]
                    target.matched_skills = refreshed_match["matched_skills"]
                    target.missing_skills = refreshed_match["missing_skills"]

            history = persist_processed_resume(
                db,
                storage,
                storage_backend=settings.RESUME_STORAGE_BACKEND,
                staged=staged,
                filename=filename,
                skills=resume_skills,
                recommended_jobs=jobs,
                user_id=user.id,
                ats_analysis=ats_report,
                before_available=update_target_match,
            )
        logger.info("Resume processed successfully for user_id=%s", user.id)
    except ResumeUploadTooLarge as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except InvalidResumePDF as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc
    except DuplicateResumeUpload as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ResumeParseError as exc:
        logger.warning("Resume parsing failed for user_id=%s: %s", user.id, exc)
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ResumeUploadPersistenceError as exc:
        logger.exception("Resume processing failed for user_id=%s", user.id)
        raise HTTPException(status_code=500, detail="Resume could not be processed") from exc
    except Exception:
        logger.exception("Unexpected resume processing failure for user_id=%s", user.id)
        raise

    ats_tier = jobs[0]["ats_tier"] if jobs else "Needs Improvement"

    return {
        "filename": filename,
        "resume_id": history.id,
        "resume_skills": resume_skills,
        "ats_score": ats_score,
        "ats_tier": ats_tier,
        "recommended_jobs": jobs,
        "ats_report": ats_report,
    }


@router.get("/compare")
def compare_resumes(
    a: int = Query(..., description="First resume history ID"),
    b: int = Query(..., description="Second resume history ID"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    item_a = db.query(ResumeHistory).filter(ResumeHistory.id == a, ResumeHistory.user_id == user.id, ResumeHistory.available()).first()
    item_b = db.query(ResumeHistory).filter(ResumeHistory.id == b, ResumeHistory.user_id == user.id, ResumeHistory.available()).first()
    if not item_a or not item_b:
        raise HTTPException(status_code=404, detail="One or both resume history entries not found.")

    def _summary(item: ResumeHistory) -> dict:
        report = item.ats_analysis or {}
        skills = [s for s in item.extracted_skills.split(", ") if s]
        return {
            "id": item.id,
            "filename": item.filename,
            "uploaded_at": item.uploaded_at,
            "ats_score": report.get("overall_score", 0),
            "skills": skills,
            "skill_count": len(skills),
            "sections": report.get("sections", {}),
            "missing_sections": report.get("missing_sections", []),
            "keywords_matched": report.get("keywords", {}).get("matched", []),
            "keywords_missing": report.get("keywords", {}).get("missing", []),
            "components": report.get("components", {}),
        }

    summary_a = _summary(item_a)
    summary_b = _summary(item_b)

    skills_a = set(summary_a["skills"])
    skills_b = set(summary_b["skills"])

    return {
        "resume_a": summary_a,
        "resume_b": summary_b,
        "diff": {
            "ats_score_change": summary_b["ats_score"] - summary_a["ats_score"],
            "skills_added": sorted(skills_b - skills_a),
            "skills_removed": sorted(skills_a - skills_b),
            "skills_kept": sorted(skills_a & skills_b),
            "keywords_gained": sorted(set(summary_b["keywords_matched"]) - set(summary_a["keywords_matched"])),
            "keywords_lost": sorted(set(summary_a["keywords_matched"]) - set(summary_b["keywords_matched"])),
            "sections_added": [s for s in summary_b["sections"] if summary_b["sections"].get(s) and not summary_a["sections"].get(s)],
            "sections_removed": [s for s in summary_a["sections"] if summary_a["sections"].get(s) and not summary_b["sections"].get(s)],
        },
    }


@router.get("/ats-report/latest")
def latest_ats_report(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    item = db.query(ResumeHistory).filter(ResumeHistory.user_id == user.id, ResumeHistory.available()).order_by(ResumeHistory.uploaded_at.desc()).first()
    if item is None or not item.ats_analysis:
        raise HTTPException(status_code=404, detail="No ATS report is available. Upload a resume first.")
    return {"resume_id": item.id, "filename": item.filename, "uploaded_at": item.uploaded_at, "ats_report": item.ats_analysis}


@router.get("/ats-report/{history_id}")
def ats_report(history_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    item = db.query(ResumeHistory).filter(ResumeHistory.id == history_id, ResumeHistory.user_id == user.id, ResumeHistory.available()).first()
    if item is None or not item.ats_analysis:
        raise HTTPException(status_code=404, detail="ATS report not found.")
    return {"resume_id": item.id, "filename": item.filename, "uploaded_at": item.uploaded_at, "ats_report": item.ats_analysis}


@router.get("/ats-report/{history_id}/export")
def export_ats_report(history_id: int, report_type: Literal["ats", "skill-gap", "preparation", "feedback"] = Query(default="ats"), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    item = db.query(ResumeHistory).filter(ResumeHistory.id == history_id, ResumeHistory.user_id == user.id, ResumeHistory.available()).first()
    if item is None or not item.ats_analysis:
        raise HTTPException(status_code=404, detail="ATS report not found.")
    report = item.ats_analysis
    sections = {"ats": ("ATS Resume Report", report), "skill-gap": ("Skill Gap Report", report.get("skill_gap", {})), "preparation": ("Preparation Report", report.get("improvements", {})), "feedback": ("Resume Feedback", report.get("improvements", {}))}
    title, body = sections[report_type]
    document = fitz.open()
    page = document.new_page()
    text = f"{title}\n\nResume: {item.filename}\nOverall Score: {report.get('overall_score', 'Not Available')}/100\n\n{json.dumps(body, indent=2, default=str)}"
    page.insert_text((50, 60), text[:8000], fontsize=9)
    payload = document.tobytes()
    document.close()
    return StreamingResponse(BytesIO(payload), media_type="application/pdf", headers={"Content-Disposition": f"attachment; filename={report_type}-{item.id}.pdf"})


@router.get("/history")
def get_resume_history(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    repository = ResumeHistoryRepository(db)
    try:
        history = repository.get_all_for_user(user.id)
    except SQLAlchemyError as exc:
        logger.exception("Unable to load resume history for user_id=%s", user.id)
        raise HTTPException(status_code=500, detail="Unable to load resume history") from exc

    return [
        {
            "id": item.id,
            "filename": item.filename,
            "skills": [skill for skill in item.extracted_skills.split(", ") if skill],
            "recommended_jobs": item.recommended_jobs,
            "uploaded_at": item.uploaded_at
        }
        for item in history
    ]


@router.delete("/history/{history_id}")
def delete_resume_history(history_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):

    repository = ResumeHistoryRepository(db)
    history = repository.get_by_id_for_user_for_deletion(history_id, user.id)

    if history is None:
        raise HTTPException(status_code=404, detail="Resume history not found")

    try:
        if history.storage_state == "LEGACY":
            delete_resume_with_file(db, history, UPLOAD_DIR)
        else:
            delete_managed_resume(
                db,
                get_resume_storage(),
                history_id=history_id,
                user_id=user.id,
                configured_backend=settings.RESUME_STORAGE_BACKEND,
            )
    except ResumeDeletionNotFound as exc:
        raise HTTPException(status_code=404, detail="Resume history not found") from exc
    except ResumeDeletionConflict as exc:
        raise HTTPException(
            status_code=409,
            detail="Resume cannot be safely deleted in its current state",
        ) from exc
    except ResumeStoragePathError as exc:
        raise HTTPException(
            status_code=409,
            detail="Resume file cannot be safely deleted",
        ) from exc
    except ResumeDeletionError as exc:
        logger.exception("Resume deletion failed for user_id=%s", user.id)
        raise HTTPException(status_code=503, detail="Resume deletion is pending retry") from exc

    return {"status": "deleted"}
