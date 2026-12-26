from sqlalchemy.orm import Session

from app.jobs.job_skill_extractor import JobSkillExtractor
from app.roadmap.roadmap_generator import RoadmapGenerator
from app.models.job import JobStatus
from app.repositories.resume_history_repository import ResumeHistoryRepository
from app.services.skill_gap_service import SkillGapService
from app.services.job_visibility_service import candidate_visible_job


class LearningService:
    """Learning plan service.

    The caller owns the database session and its lifecycle.  This service
    never opens or closes a session; it uses only the session passed in.
    """

    def __init__(self) -> None:
        self.job_extractor = JobSkillExtractor()
        self.skill_gap_service = SkillGapService()
        self.roadmap_generator = RoadmapGenerator()

    def generate_learning_plan(
        self, db: Session, job_id: int, user_id: int
    ) -> dict:
        resume_repository = ResumeHistoryRepository(db)

        job = candidate_visible_job(db, job_id=job_id)
        if job is None or job.status != JobStatus.ACTIVE:
            return {"error": "Job not found"}

        # User-specific plans must never fall back to another account's resume.
        resume = resume_repository.get_latest_for_user(user_id)
        if resume is None:
            return {"error": "No resume uploaded"}

        if isinstance(resume.extracted_skills, str):
            resume_skills = [
                skill.strip().lower()
                for skill in resume.extracted_skills.split(",")
                if skill.strip()
            ]
        else:
            resume_skills = resume.extracted_skills

        job_skills = self.job_extractor.extract_skills(job.description)
        missing_skills = self.skill_gap_service.find_missing_skills(
            resume_skills, job_skills
        )
        matched_skills = sorted(list(set(job_skills) - set(missing_skills)))

        if len(job_skills) == 0:
            percentage = 0
        else:
            percentage = round(
                (len(matched_skills) / len(job_skills)) * 100, 2
            )

        roadmap = self.roadmap_generator.generate(missing_skills)
        total_days = sum(item["estimated_days"] for item in roadmap)

        return {
            "job_title": job.title,
            "company": job.company,
            "resume_skills": sorted(resume_skills),
            "job_skills": sorted(job_skills),
            "matched_skills": matched_skills,
            "missing_skills": sorted(missing_skills),
            "match_percentage": percentage,
            "total_missing_skills": len(missing_skills),
            "estimated_completion_days": total_days,
            "learning_roadmap": roadmap,
        }
